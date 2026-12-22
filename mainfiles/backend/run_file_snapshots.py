"""run_file_snapshots.py — Phase 4 P4-E1 (G-04): per-run file snapshots
for the code-agent file-restore rewind.

The code agent could already review with a diff, map the repo and stop
at approval gates, but there was no way back after a run edited files.
This module closes that gap: before a run's first edit of a file, the
file's pre-run bytes (plus its content hash) are stored in the run's
snapshot record, and a later restore puts every touched file back to
exactly those bytes.

Storage (D-P4-E1-1): one ``run_file_snapshots`` row per (run_id, path),
defined here on the shared Base (the P3-59 ``durable_conversations``
precedent) and registered in ``database.init_db`` / ``reset_db``. The
table is NOT the run's ``steps_json`` (50k cap, wrong shape for bytes)
and NOT a new ``AgentRun`` column (same migration cost, worse fit). An
Alembic revision ships with the batch because the pinned
``test_alembic_chain`` equivalence test fails when ``create_all`` gains
a table the chain lacks.

Scope (D-P4-E1-2): snapshots are taken by ``run_agent`` immediately
before the first ``write_file`` / ``edit_file`` execution for a path.
First edit wins — later edits never overwrite the pre-run bytes.
Shell (``run_bash``) edits are NOT snapshotted: the shell is a general
command and the files it will touch cannot be known before it runs;
the restore response says so honestly. Caps: 1 MiB per file, 10 MiB
per run; over-cap files get a row with hash + ``too_large`` and restore
skips them with a per-file reason. Snapshots are content-based and
never need git — a non-git workspace works identically; when the
workspace is inside a git repo the current HEAD is recorded
best-effort (D-P4-E1-5), informational only.

Restore (D-P4-E1-3): modified → pre-run bytes back; created by the run
→ deleted; deleted after the snapshot → recreated with the pre-run
bytes; already equal to the snapshot → no write; too-large → skipped.
Every path is resolved inside the workspace root; a path resolving
outside is refused, never written. Restore is repeatable and
idempotent; snapshot rows are kept after a restore.

Conversation half (D-P4-E1-4): the conversation rewind reuses the
P3-59 durable conversation checkpoint — deleting it returns the
conversation to "before this run" (no checkpointed conversation). A
code-agent run has no other conversation state (it is not attached to
a chat), so deletion is the honest conversation half, not a rebuild.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import subprocess
from contextlib import suppress
from pathlib import Path
from typing import Any

from sqlalchemy import (
    func,
    select,
)

from .config import settings
from .durable_conversations import delete_conversation_checkpoint
from .json_store import atomic_write_bytes
from .python_child import no_window_kwargs

# P40-PERF: tables live in the light run_snapshot_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .run_snapshot_models import (  # noqa: F401,E402
    RunFileSnapshot,
)

logger = logging.getLogger("sangam.run_file_snapshots")

# Caps: a snapshot is a safety net, not an archive — one row cannot
# grow without bound. A file over the per-file cap still gets a row
# (hash + too_large) so the restore can report it honestly instead of
# pretending the file was never touched.
MAX_FILE_BYTES = 1_048_576  # 1 MiB per file
MAX_RUN_BYTES = 10_485_760  # 10 MiB per run
_HASH_CHUNK = 65536


def _workspace_root(override: Any = None) -> Path:
    """The workspace root the file tools resolve against."""
    if override is not None:
        return Path(override).resolve()
    return Path(settings.WORKSPACE_ROOT).resolve()


def _resolve_in_workspace(path: str, workspace_root: Path) -> Path | None:
    """Resolve ``path`` exactly as the file tools do, or None when it
    lands outside the workspace root (absolute or relative — the
    tools accept both, and the same containment rule applies)."""
    if not isinstance(path, str) or not path.strip():
        return None
    raw = Path(path)
    target = raw.resolve() if raw.is_absolute() else (workspace_root / raw).resolve()
    try:
        target.relative_to(workspace_root)
    except ValueError:
        return None
    return target


def _git_head(workspace_root: Path) -> str | None:
    """The workspace HEAD commit id, or None (not a repo / git missing /
    any failure). Best-effort and informational only — never raises."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
             **no_window_kwargs(),
         )
    except (OSError, subprocess.SubprocessError):
        return None
    head = (proc.stdout or "").strip()
    if proc.returncode != 0 or len(head) != 40:
        return None
    return head


def _hash_file(target: Path) -> tuple[str, int]:
    """SHA-256 + size of a file, streamed (a too-large file is hashed
    without ever holding its bytes)."""
    digest = hashlib.sha256()
    size = 0
    with target.open("rb") as handle:
        while True:
            chunk = handle.read(_HASH_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


async def _run_snapshot_bytes(db: Any, *, run_id: str) -> int:
    """Bytes already snapshotted for this run (the run-total cap)."""
    total = (
        await db.execute(
            select(func.coalesce(func.sum(RunFileSnapshot.size_bytes), 0)).where(
                RunFileSnapshot.run_id == run_id, RunFileSnapshot.content.is_not(None)
            )
        )
    ).scalar() or 0
    return int(total)


def _read_snapshot_file(target: Path, root: Path) -> dict:
    """Sync half of snapshot prep (run in a worker thread).

    FIX12-PERF/REL: the old path hashed the whole file however
    large it had grown, ran ``git rev-parse`` (5 s timeout), then
    ``read_bytes()`` a second time — all on the event loop, and
    the second read was unbounded and could disagree with the
    hash if the file grew between reads (content over the cap,
    hash of different bytes). One streamed pass now: hash every
    byte, retain only up to the per-file cap, so content and
    hash always describe the same bytes.
    """
    git_head = _git_head(root)
    source = target
    if target.is_symlink():
        # A symlink is not a file the run can edit in place — the
        # tools write through it, so the snapshot records the link
        # target's bytes only when the link stays inside the
        # workspace; otherwise the file is out of restore scope.
        resolved = target.resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            return {"kind": "refused", "reason": "symlink points outside workspace"}
        source = resolved
    if source.is_file():
        digest = hashlib.sha256()
        size = 0
        retained = bytearray()
        with source.open("rb") as handle:
            while True:
                chunk = handle.read(_HASH_CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
                size += len(chunk)
                if size <= MAX_FILE_BYTES:
                    retained.extend(chunk)
        return {
            "kind": "file", "sha256": digest.hexdigest(), "size": size,
            "content": bytes(retained) if size <= MAX_FILE_BYTES else None,
            "git_head": git_head,
        }
    if target.exists() or source.exists():
        # Not a regular file (directory, device, ...): the file tools
        # cannot edit it in place either.
        return {"kind": "refused", "reason": "not a regular file"}
    return {"kind": "missing", "git_head": git_head}


async def _prepare_snapshot_row(  # noqa: PLR0913 — one row-build needs db + ids + path + root; splitting it would scatter the row construction
    db: Any,
    *,
    run_id: str,
    user_id: str,
    rel: str,
    target: Path,
    root: Path,
) -> tuple[RunFileSnapshot | None, str | None]:
    """Build the snapshot row for one path, or ``(None, reason)`` when
    the path cannot be snapshotted (not a regular file, or a symlink
    pointing outside the workspace). A missing file yields an
    existed=False row — the run is about to create it."""
    read = await asyncio.to_thread(_read_snapshot_file, target, root)
    if read["kind"] == "refused":
        return None, read["reason"]
    if read["kind"] == "missing":
        return RunFileSnapshot(
            run_id=run_id, user_id=user_id, path=rel, sha256=None,
            existed=False, size_bytes=0, content=None, too_large=False,
            git_head=read["git_head"],
        ), None
    size = read["size"]
    # FIX12-REL: the run-total cap now applies to symlink targets
    # too (the old symlink branch checked only the per-file cap,
    # so a run could snapshot past MAX_RUN_BYTES through links).
    over_total = await _run_snapshot_bytes(db, run_id=run_id) + size > MAX_RUN_BYTES
    too_large = size > MAX_FILE_BYTES or over_total
    return RunFileSnapshot(
        run_id=run_id, user_id=user_id, path=rel,
        sha256=read["sha256"], existed=True, size_bytes=size,
        content=None if too_large else read["content"],
        too_large=too_large, git_head=read["git_head"],
    ), None


async def snapshot_before_edit(
    db: Any, *, run_id: str, user_id: str, path: str, workspace_root: Any = None
) -> dict:
    """Snapshot a file's pre-run state before its first edit in a run.

    First edit wins: an existing row for (run_id, path) is returned
    untouched. Returns a summary dict (``snapshotted`` True/False +
    ``reason`` when not). Best-effort for the caller — a snapshot
    failure is logged and reported, never raised — but the row commit
    itself follows the tool-call journal precedent (commit on the
    passed session immediately, so a crash after the snapshot still
    leaves the row behind).
    """
    if not run_id or not user_id or db is None:
        return {"snapshotted": False, "reason": "no run context"}
    root = _workspace_root(workspace_root)
    target = _resolve_in_workspace(path, root)
    if target is None:
        return {"snapshotted": False, "reason": "path outside workspace"}
    rel = target.relative_to(root).as_posix()
    try:
        existing = (
            (
                await db.execute(
                    select(RunFileSnapshot).where(
                        RunFileSnapshot.run_id == run_id, RunFileSnapshot.path == rel
                    )
                )
            )
            .scalars()
            .first()
        )
        if existing is not None:
            return {
                "snapshotted": True,
                "path": rel,
                "reason": "already snapshotted (first edit wins)",
                "existed": existing.existed,
            }
        row, reason = await _prepare_snapshot_row(
            db, run_id=run_id, user_id=user_id, rel=rel, target=target, root=root
        )
        if row is None:
            return {"snapshotted": False, "reason": reason}
        db.add(row)
        await db.commit()
    except Exception as exc:  # noqa: BLE001 — snapshot never breaks a run
        with suppress(Exception):  # rollback is best-effort too
            await db.rollback()
        logger.warning(
            "file snapshot failed for run %s path %s: %s", run_id, path, exc, exc_info=True
        )
        return {"snapshotted": False, "reason": f"snapshot failed: {exc}"}
    return {
        "snapshotted": True,
        "path": rel,
        "existed": row.existed,
        "size_bytes": row.size_bytes,
        "too_large": row.too_large,
        "sha256": row.sha256,
    }


async def list_snapshots(db: Any, *, run_id: str, user_id: str) -> list[dict]:
    """Snapshot metadata for a run (no bytes) — what GET /runs/{id}
    reports so the UI knows whether a restore is possible."""
    if not run_id or not user_id or db is None:
        return []
    # FIX12-PERF: metadata only — the old select loaded every
    # snapshot's content bytes (up to 10 MiB per run) to list them.
    rows = (
        await db.execute(
            select(
                RunFileSnapshot.path, RunFileSnapshot.existed,
                RunFileSnapshot.size_bytes, RunFileSnapshot.too_large,
                RunFileSnapshot.sha256, RunFileSnapshot.git_head,
            )
            .where(RunFileSnapshot.run_id == run_id, RunFileSnapshot.user_id == user_id)
            .order_by(RunFileSnapshot.path)
        )
    ).all()
    return [
        {
            "path": r.path,
            "existed": r.existed,
            "size_bytes": r.size_bytes,
            "too_large": r.too_large,
            "sha256": r.sha256,
            "git_head": r.git_head,
        }
        for r in rows
    ]


async def restore_run_files(
    db: Any, *, run_id: str, user_id: str, workspace_root: Any = None
) -> dict:
    """Restore every snapshotted file of a run to its pre-run bytes.

    Returns ``{"restored": [...], "skipped": [...]}`` with one entry
    per snapshotted file: ``{"path", "action", "detail"}``. Actions:
    ``restored`` (modified → pre-run bytes), ``recreated`` (deleted
    after the snapshot → pre-run bytes), ``deleted`` (created by the
    run → removed), ``already_at_snapshot`` / ``already_gone``
    (no-op), ``skipped_too_large``, ``refused_outside_workspace``.
    A per-file failure is reported in ``skipped`` with action
    ``error`` — one bad file never aborts the rest. Idempotent: a
    second restore reports the same files as already-at-snapshot /
    already-gone.
    """
    root = _workspace_root(workspace_root)
    restored: list[dict] = []
    skipped: list[dict] = []
    if not run_id or not user_id or db is None:
        return {
            "restored": restored,
            "skipped": [{"path": "", "action": "error", "detail": "no run context"}],
        }
    rows = (
        (
            await db.execute(
                select(RunFileSnapshot)
                .where(RunFileSnapshot.run_id == run_id, RunFileSnapshot.user_id == user_id)
                .order_by(RunFileSnapshot.path)
            )
        )
        .scalars()
        .all()
    )
    for row in rows:
        target = _resolve_in_workspace(row.path, root)
        if target is None:
            skipped.append(
                {
                    "path": row.path,
                    "action": "refused_outside_workspace",
                    "detail": "path resolves outside the workspace; never written",
                }
            )
            continue
        try:
            if row.too_large or (row.content is None and row.existed):
                skipped.append(
                    {
                        "path": row.path,
                        "action": "skipped_too_large",
                        "detail": "file was over the snapshot cap "
                        f"({row.size_bytes} bytes); no "
                        "pre-run bytes were stored",
                    }
                )
                continue
            if not row.existed:
                if target.is_symlink() or target.is_file():
                    await asyncio.to_thread(target.unlink)
                    restored.append(
                        {
                            "path": row.path,
                            "action": "deleted",
                            "detail": "file created by the run was removed",
                        }
                    )
                elif target.exists():
                    skipped.append(
                        {
                            "path": row.path,
                            "action": "error",
                            "detail": "created path is not a regular file; left alone",
                        }
                    )
                else:
                    restored.append(
                        {
                            "path": row.path,
                            "action": "already_gone",
                            "detail": "file created by the run is already gone",
                        }
                    )
                continue
            was_present = target.is_file() and not target.is_symlink()
            if was_present:
                # FIX12-PERF: hashing however-large current file +
                # atomic write were on the event loop.
                current_hash, _ = await asyncio.to_thread(_hash_file, target)
                if current_hash == row.sha256:
                    restored.append(
                        {
                            "path": row.path,
                            "action": "already_at_snapshot",
                            "detail": "file already matches its pre-run bytes",
                        }
                    )
                    continue
            elif target.exists():
                skipped.append(
                    {
                        "path": row.path,
                        "action": "error",
                        "detail": "path is not a regular file now; left alone",
                    }
                )
                continue
            await asyncio.to_thread(
                target.parent.mkdir, parents=True, exist_ok=True)
            # Atomic (P18-STRESS): restore is the recovery path — a
            # disk-full during it must leave the current file intact,
            # not truncate it to a torn half-restore.
            await asyncio.to_thread(
                atomic_write_bytes, target, row.content or b"")
            restored.append(
                {
                    "path": row.path,
                    "action": "restored" if was_present else "recreated",
                    "detail": "file restored to its pre-run bytes",
                }
            )
        except OSError as exc:
            skipped.append(
                {"path": row.path, "action": "error", "detail": f"restore failed: {exc}"}
            )
    return {"restored": restored, "skipped": skipped}


async def restore_run(
    db: Any, *, run_id: str, user_id: str, scope: str, workspace_root: Any = None
) -> dict:
    """Rewind one run (D-P4-E1-4): ``code`` restores files, ``conversation``
    deletes the run's P3-59 durable conversation checkpoint (the
    conversation returns to "before this run"), ``both`` does both.
    Raises ValueError on an unknown scope. Never raises for a missing
    snapshot / checkpoint — that is reported, not an error.
    """
    scope = (scope or "").strip().lower()
    if scope not in ("code", "conversation", "both"):
        raise ValueError(f"Unknown restore scope: {scope!r}")
    files: dict = {"restored": [], "skipped": []}
    conversation_restored = False
    conversation_note = ""
    if scope in ("code", "both"):
        files = await restore_run_files(
            db, run_id=run_id, user_id=user_id, workspace_root=workspace_root
        )
    if scope in ("conversation", "both"):
        conversation_restored = await delete_conversation_checkpoint(
            db, run_id=run_id, user_id=user_id
        )
        conversation_note = (
            "conversation checkpoint deleted — the conversation is back to before this run"
            if conversation_restored
            else "no conversation checkpoint for this run — nothing to rewind"
        )
    total = len(files["restored"])
    return {
        "scope": scope,
        "files": files,
        "files_restored": total,
        "conversation_restored": conversation_restored,
        "conversation_note": conversation_note,
        "note": (
            "Shell edits are not snapshotted, so files a run changed "
            "through the shell are not restored by this action."
        )
        if scope in ("code", "both")
        else "",
    }
