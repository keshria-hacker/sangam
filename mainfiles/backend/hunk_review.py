"""hunk_review.py — Phase D P3-69 (D-P3-69-1): hunk-by-hunk review of a
finished run's file edits.

The code agent applies edits as it goes and the run log shows each diff
read-only; P4-E1 added the whole-run rewind (restore every snapshotted
file to its pre-run bytes). The missing middle is per-hunk review: keep
most of a run's change, undo one piece of it. This module computes the
hunks between a run's pre-run snapshot (``run_file_snapshots``, P4-E1)
and the file as it stands now, and splices a single rejected hunk back
to its pre-run lines while every other hunk stays.

Honesty rules:
- A hunk id hashes the path + the hunk's old/new segment content, never
  line positions — an unrelated edit elsewhere in the file does not
  stale a review decision, but a hunk whose own content changed since
  the review was rendered is not found on re-computation and the reject
  is refused as stale (409 at the route), never spliced blind.
- Binary, too-large (no snapshot bytes), and currently-missing files
  list with a stated reason and no hunks — no fabricated diff.
- Rejecting the only hunk of a run-created file leaves an empty file;
  deleting it is the whole-run restore's job, and the UI says so.
- Decisions are recorded by the route as ``kind="hunk_review"`` steps
  on the run (the P4-E1 restore-step precedent); this module only
  computes and splices. No new table.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .json_store import atomic_write_text
from .line_diff import grouped_opcodes, line_opcodes
from .run_file_snapshots import RunFileSnapshot, _resolve_in_workspace, _workspace_root

CONTEXT_LINES = 3
MAX_HUNKS_PER_FILE = 50
MAX_LINES_PER_HUNK = 200
# P27-PERF: the snapshot side is capped at 1 MiB, but the current
# file was read whole however large the agent/user grew it — an
# OOM/hang on the run-detail endpoint. Beyond this, the file
# reports the existing honest too_large state instead.
MAX_CURRENT_BYTES = 8 * 1024 * 1024


def _hunk_id(path: str, old_segment: list[str], new_segment: list[str],
             occurrence: int) -> str:
    digest = hashlib.sha256()
    digest.update(path.encode("utf-8"))
    digest.update(b"\0")
    digest.update("\n".join(old_segment).encode("utf-8"))
    digest.update(b"\0")
    digest.update("\n".join(new_segment).encode("utf-8"))
    return f"{digest.hexdigest()[:16]}-{occurrence}"


def _iter_hunks(old_text: str, new_text: str,
                path: str) -> Iterator[dict]:
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    # P27-PERF: difflib alone is quadratic on alternating edits
    # (40k lines inside the snapshot cap extrapolated past 100 s);
    # line_diff is exact difflib for ordinary files and patience
    # diff beyond that, so hunk ids are unchanged for small files.
    seen: dict[str, int] = {}
    for group in grouped_opcodes(line_opcodes(old_lines, new_lines),
                                 CONTEXT_LINES):
        first, last = group[0], group[-1]
        old_start, old_end = first[1], last[2]
        new_start, new_end = first[3], last[4]
        old_segment = old_lines[old_start:old_end]
        new_segment = new_lines[new_start:new_end]
        base_id = _hunk_id(path, old_segment, new_segment, 0)
        occurrence = seen.get(base_id, 0)
        seen[base_id] = occurrence + 1
        # FIX27-B: only MAX_LINES_PER_HUNK display lines are ever
        # shown, but a dict was materialised for every line of a
        # huge hunk first (60k-line hunk: 120k dicts for 200 shown).
        # Count all, keep the shown prefix — output identical.
        lines: list[dict] = []
        total_lines = 0
        for tag, i1, i2, j1, j2 in group:
            spans = []
            if tag == "equal":
                spans.append(("context", old_lines, i1, i2))
            else:
                if tag in ("replace", "delete"):
                    spans.append(("del", old_lines, i1, i2))
                if tag in ("replace", "insert"):
                    spans.append(("add", new_lines, j1, j2))
            for kind, source, lo, hi in spans:
                total_lines += hi - lo
                room = MAX_LINES_PER_HUNK - len(lines)
                if room > 0:
                    lines += [{"type": kind, "text": t}
                              for t in source[lo:min(hi, lo + room)]]
        yield {
            "id": (base_id if occurrence == 0 else
                   f"{base_id.rsplit('-', 1)[0]}-{occurrence}"),
            "header": (f"@@ -{old_start + 1},{len(old_segment)} "
                       f"+{new_start + 1},{len(new_segment)} @@"),
            "old_start": old_start + 1,
            "new_start": new_start + 1,
            "lines": lines,
            "lines_truncated": total_lines > MAX_LINES_PER_HUNK,
            "_old_segment": old_segment,
            "_new_segment": new_segment,
            "_new_start0": new_start,
        }


def compute_hunks(old_text: str, new_text: str, path: str,
                  *, max_hunks: int | None = None) -> list[dict]:
    """Unified-diff hunks (3 context lines) between two texts.

    Each hunk: ``id``, ``header`` (``@@ -a,b +c,d @@``), 1-based
    ``old_start``/``new_start``, ``lines`` (``{type, text}`` with type
    context/add/del, capped for display with ``lines_truncated``), and
    the private splice fields ``_old_segment``/``_new_segment`` (the
    exact line slices a reject swaps) — stripped before serialising.

    ``max_hunks`` stops after that many hunks (FIX27-B: the list
    surface shows 50, so it asks for 51 to learn truncation without
    building thousands of hunks it discards).
    """
    hunks: list[dict] = []
    for hunk in _iter_hunks(old_text, new_text, path):
        hunks.append(hunk)
        if max_hunks is not None and len(hunks) >= max_hunks:
            break
    return hunks


def public_hunk(hunk: dict, decision: str | None = None) -> dict:
    """A hunk as the API/UI sees it (splice internals stripped)."""
    return {
        "id": hunk["id"],
        "header": hunk["header"],
        "old_start": hunk["old_start"],
        "new_start": hunk["new_start"],
        "lines": hunk["lines"],
        "lines_truncated": hunk["lines_truncated"],
        "decision": decision,
    }


def reject_hunk_text(old_text: str, current_text: str, path: str,
                     hunk_id: str) -> str | None:
    """Current text with one hunk reverted to its pre-run lines.

    Returns None when the hunk is not found in a fresh old-vs-current
    computation (its content changed since review — stale), so the
    caller refuses instead of splicing the wrong lines.
    """
    # FIX27-B: stop at the matching hunk instead of building all.
    for hunk in _iter_hunks(old_text, current_text, path):
        if hunk["id"] == hunk_id:
            current_lines = current_text.splitlines()
            start = hunk["_new_start0"]
            spliced = (current_lines[:start] + hunk["_old_segment"]
                       + current_lines[start + len(hunk["_new_segment"]):])
            text = "\n".join(spliced)
            if spliced and (current_text.endswith("\n") or old_text.endswith("\n")):
                text += "\n"
            return text
    return None


def _decode(data: bytes | None) -> str | None:
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


async def _snapshot_rows(db: Any, *, run_id: str, user_id: str) -> list[RunFileSnapshot]:
    return list((
        await db.execute(
            select(RunFileSnapshot)
            .where(RunFileSnapshot.run_id == run_id,
                   RunFileSnapshot.user_id == user_id)
            .order_by(RunFileSnapshot.path)
        )
    ).scalars().all())


def _file_state(row: RunFileSnapshot, root: Path) -> tuple[str, str, str]:  # noqa: PLR0911 — one return per honest state
    """(state, old_text, current_text); state 'ok' means hunks compute."""
    if row.too_large or (row.existed and row.content is None):
        return "too_large", "", ""
    old_text = _decode(row.content) if row.existed else ""
    if old_text is None:
        return "binary", "", ""
    target = _resolve_in_workspace(row.path, root)
    if target is None:
        return "outside_workspace", "", ""
    if not target.is_file() or target.is_symlink():
        return "missing", "", ""
    try:
        if target.stat().st_size > MAX_CURRENT_BYTES:
            return "too_large", "", ""
        current_text = _decode(target.read_bytes())
    except OSError:
        return "missing", "", ""
    if current_text is None:
        return "binary", "", ""
    return "ok", old_text, current_text


_STATE_REASONS = {
    "too_large": "file was over the snapshot cap; no pre-run bytes to diff against",
    "binary": "not UTF-8 text; hunk review is for text files",
    "missing": "file is not present now; nothing to review against",
    "outside_workspace": "path resolves outside the workspace; never read or written",
}


def _plain_rows(rows: list) -> list[tuple]:
    """Snapshot rows as plain tuples, safe to hand to a worker
    thread (no ORM state crosses threads)."""
    return [(row.path, row.too_large, row.existed, row.content)
            for row in rows]


class _SnapshotView:
    __slots__ = ("path", "too_large", "existed", "content")

    def __init__(self, plain: tuple) -> None:
        (self.path, self.too_large,
         self.existed, self.content) = plain


def _list_run_hunks_sync(plain_rows: list[tuple], root: Path,
                         decisions: dict) -> list[dict]:
    files: list[dict] = []
    for plain in plain_rows:
        row = _SnapshotView(plain)
        state, old_text, current_text = _file_state(row, root)
        if state != "ok":
            files.append({"path": row.path, "state": state,
                          "reason": _STATE_REASONS[state], "hunks": []})
            continue
        hunks = compute_hunks(old_text, current_text, row.path,
                              max_hunks=MAX_HUNKS_PER_FILE + 1)
        files.append({
            "path": row.path,
            "state": "ok",
            "reason": "",
            "hunks": [public_hunk(h, decisions.get((row.path, h["id"])))
                      for h in hunks[:MAX_HUNKS_PER_FILE]],
            "hunks_truncated": len(hunks) > MAX_HUNKS_PER_FILE,
        })
    return files


async def list_run_hunks(db: Any, *, run_id: str, user_id: str,
                         decisions: dict[tuple[str, str], str] | None = None,
                         workspace_root: Any = None) -> list[dict]:
    """Per-file hunks for a run: snapshot (pre-run) vs current file.

    ``decisions`` maps (path, hunk_id) to the latest recorded decision
    ("accepted"/"rejected") so the UI shows what was already decided.
    """
    if not run_id or not user_id or db is None:
        return []
    root = _workspace_root(workspace_root)
    decisions = decisions or {}
    rows = await _snapshot_rows(db, run_id=run_id, user_id=user_id)
    # FIX27-B: reading every current file (up to 8 MiB each) and
    # diffing ran on the event loop on every run-detail load,
    # freezing chats/polls. Worker thread, same output.
    return await asyncio.to_thread(
        _list_run_hunks_sync, _plain_rows(rows), root, decisions)


def _apply_hunk_reject_sync(plain: tuple, root: Path, path: str,
                            hunk_id: str) -> dict:
    row = _SnapshotView(plain)
    state, old_text, current_text = _file_state(row, root)
    if state != "ok":
        return {"ok": False, "stale": False,
                "error": f"Cannot review hunks for {path}: {_STATE_REASONS[state]}."}
    new_text = reject_hunk_text(old_text, current_text, path, hunk_id)
    if new_text is None:
        return {"ok": False, "stale": True,
                "error": ("That hunk no longer matches the file as it stands "
                          "(it changed since the review was loaded). Reload "
                          "the run detail and review the current hunks.")}
    target = _resolve_in_workspace(row.path, root)
    if target is None:  # _file_state already refused this; belt and braces
        return {"ok": False, "stale": False,
                "error": f"Cannot review hunks for {path}: {_STATE_REASONS['outside_workspace']}."}
    try:
        # Atomic (P18-STRESS): a disk-full mid-reject must not truncate
        # the user's current file.
        atomic_write_text(target, new_text)
    except OSError as exc:
        return {"ok": False, "stale": False, "error": f"Write failed: {exc}"}
    remaining = len(compute_hunks(old_text, new_text, path))
    return {"ok": True, "path": path, "hunk_id": hunk_id,
            "remaining_hunks": remaining}


async def apply_hunk_reject(db: Any, *, run_id: str, user_id: str, path: str,  # noqa: PLR0913 — keyword-only identity of one hunk
                            hunk_id: str, workspace_root: Any = None) -> dict:
    """Revert one hunk of one snapshotted file to its pre-run lines.

    Returns ``{"ok": True, ...}`` after writing, or ``{"ok": False,
    "error": ..., "stale": bool}`` — stale means the hunk no longer
    matches the file as it stands (changed since review).
    """
    root = _workspace_root(workspace_root)
    rows = await _snapshot_rows(db, run_id=run_id, user_id=user_id)
    row = next((r for r in rows if r.path == path), None)
    if row is None:
        return {"ok": False, "stale": False,
                "error": f"No snapshot for {path!r} in this run."}
    # FIX27-B: read + diff + write + recount off the event loop.
    return await asyncio.to_thread(
        _apply_hunk_reject_sync, _plain_rows([row])[0], root, path,
        hunk_id)
