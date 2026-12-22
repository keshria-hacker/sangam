"""
learnings.py — Phase 3 batch P3-15: learnings-as-files + blast radius +
decision guard (Trail-Code idea-level adaptation, MIT, ADOPT P0).

What a session works out is saved as a *learning* — a durable,
human-readable Markdown file, not an opaque row — and the next session
starts from it. Three scopes (personal / project / team), exactly the
source's model; the next run's context is injected with the applicable
learnings, the blast radius of an edited file is shown right after the
edit, and a change that contradicts a recorded decision is held until
an override is recorded.

Storage shape (D-P315-1): files under ``<workspace>/sangam-learnings/``
(``SANGAM_LEARNINGS_DIR`` overrides, same pattern as Batch 9's
``SANGAM_MEMORY_NOTES_DIR``), one file per learning:

  <dir>/YYYY-MM-DD-<slug>.md

Frontmatter (typed, Batch-9-notes style):

  ---
  type: learning | override
  kind: decision | gotcha | ruled-out
  scope: personal | project | team
  scope_id: <owner user id | project id | team id>
  title: <title>
  decided_by: <user id>
  decided_at: YYYY-MM-DD
  applies_to: <comma-separated file globs / symbol names>
  contradicts: <comma-separated keywords>
  reason: <why this decision, one line>
  supersedes: <filename of the learning this replaces, or empty>
  ---

  <decision text>

Why files and not the P3-2 memory log: learnings are *normative*
decisions (scope + applicability + contradiction + named decider +
reason), not episodic facts for similarity retrieval. The memory log
(Chroma + SQLite audit) stays the memory store; learnings are not
memories. Files keep them human-readable, hand-correctable, portable,
and need no Alembic revision (D-P315-1).

Append-only by construction (D-P315-2): no function here edits a file
in place. A supersede writes a NEW file whose ``supersedes`` names the
old one; "superseded" is derived at read time. Overrides are files
too (D-P315-4): ``type: override``, keyed by learning + run id, and a
decision check for that run skips overridden learnings.

The decision check (D-P315-3) is deterministic matching, no LLM: a
change conflicts with a learning iff an ``applies_to`` pattern matches
a touched file (glob) or a symbol name from ``applies_to`` appears in
the change summary, AND a ``contradicts`` keyword appears in the
summary or the touched-file list. A learning with no ``contradicts``
keywords never blocks; it surfaces as "relevant". Every write runs the
retain-time defense scan (D-P315-9): a secret-bearing learning is
refused, a redacted one is stored redacted and flagged.

Blast radius (D-P315-5) reuses the existing graph:
``research.code_memory.change_impact`` over the cached code graph.
"""
from __future__ import annotations

import fnmatch
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from .json_store import atomic_write_text
from .memory.defense import scan_text

LEARNING_KINDS = ("decision", "gotcha", "ruled-out")
LEARNING_SCOPES = ("personal", "project", "team")


def learnings_dir() -> Path:
    """Learnings directory (env override first, workspace default)."""
    override = os.environ.get("SANGAM_LEARNINGS_DIR", "").strip()
    if override:
        return Path(override)
    try:
        from .config import settings  # noqa: PLC0415 — lazy: settings import at call time keeps this module importable without the app config
        base = Path(settings.WORKSPACE_ROOT)
    except Exception:  # noqa: BLE001 — fall back to cwd-adjacent dir
        base = Path.cwd()
    return base / "sangam-learnings"


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "learning").strip().lower()).strip("-")
    return slug or "learning"


def _frontmatter(body: str) -> tuple[dict, str]:
    """Parse the typed frontmatter; returns (fields, body_without)."""
    if not body.startswith("---\n"):
        return {}, body
    end = body.find("\n---", 4)
    if end == -1:
        return {}, body
    fields: dict[str, str] = {}
    for line in body[4:end].strip().splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip()
    return fields, body[end + 4:].lstrip("\n")


def _split_list(value: str) -> list[str]:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def _safe_filename(learning_id: str) -> str | None:
    """Refuse path traversal; returns the bare filename or None."""
    if not learning_id or "/" in learning_id or "\\" in learning_id:
        return None
    if learning_id.startswith("."):
        return None
    name = learning_id if learning_id.endswith(".md") else learning_id + ".md"
    return name


def _learning_out(path: Path, fields: dict, body: str,
                  superseded: bool = False) -> dict:
    return {
        "id": path.name,
        "filename": path.name,
        "path": str(path),
        "type": fields.get("type", "learning"),
        "kind": fields.get("kind", "decision"),
        "scope": fields.get("scope", "personal"),
        "scope_id": fields.get("scope_id", ""),
        "title": fields.get("title", path.stem),
        "decided_by": fields.get("decided_by", ""),
        "decided_at": fields.get("decided_at", ""),
        "applies_to": _split_list(fields.get("applies_to", "")),
        "contradicts": _split_list(fields.get("contradicts", "")),
        "reason": fields.get("reason", ""),
        "supersedes": fields.get("supersedes", ""),
        "superseded": superseded,
        "source": fields.get("source", ""),
        "content": body.strip(),
    }


def _read_all() -> list[dict]:
    """All learning/override files in the directory, newest first."""
    directory = learnings_dir()
    if not directory.exists():
        return []
    rows: list[dict] = []
    for path in sorted(directory.glob("*.md"), reverse=True):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        fields, body = _frontmatter(text)
        if fields.get("type") not in ("learning", "override"):
            continue
        row = _learning_out(path, fields, body)
        if fields.get("type") == "override":
            # FIX29-B: carry the override's own frontmatter fields
            # from this read — list_overrides used to re-read every
            # override file a second time to recover them. Private
            # key: list_overrides pops it into the public fields,
            # learning rows never carry it.
            row["_override"] = (fields.get("learning", ""),
                                fields.get("run_id", ""),
                                fields.get("change_summary", ""))
        rows.append(row)
    superseded_by = {r["supersedes"] for r in rows
                     if r["type"] == "learning" and r.get("supersedes")}
    for row in rows:
        if row["type"] == "learning":
            row["superseded"] = row["filename"] in superseded_by
    return rows


def save_learning(title: str, body: str, kind: str = "decision",  # noqa: PLR0913, PLR0917 — a learning carries twelve frontmatter fields; callers pass them by keyword
                  scope: str = "personal", scope_id: str = "",
                  decided_by: str = "", applies_to: list[str] | None = None,
                  contradicts: list[str] | None = None, reason: str = "",
                  supersedes: str = "", source: str = "",
                  created: datetime | None = None) -> dict:
    """Save one learning as a dated Markdown file.

    Returns the learning dict. A blocked (secret-bearing) body raises
    ValueError and stores nothing; a redacted body is stored redacted
    and flagged (``redacted: True``)."""
    kind = kind if kind in LEARNING_KINDS else "decision"
    scope = scope if scope in LEARNING_SCOPES else "personal"
    scan = scan_text(body or "")
    if scan["action"] == "block":
        raise ValueError(
            "Learning refused: text looks like it contains a credential "
            "or private key; remove it and try again.")
    text = scan["redacted_text"]
    day = (created or datetime.now(UTC)).strftime("%Y-%m-%d")
    directory = learnings_dir()
    directory.mkdir(parents=True, exist_ok=True)
    slug = slugify(title)
    path = directory / f"{day}-{slug}.md"
    n = 2
    while path.exists():
        path = directory / f"{day}-{slug}-{n}.md"
        n += 1
    header = (
        f"---\ntype: learning\nkind: {kind}\nscope: {scope}\n"
        f"scope_id: {(scope_id or decided_by or '').strip()}\n"
        f"title: {title.strip() or 'Untitled learning'}\n"
        f"decided_by: {decided_by.strip()}\ndecided_at: {day}\n"
        f"applies_to: {', '.join(applies_to or [])}\n"
        f"contradicts: {', '.join(contradicts or [])}\n"
        f"reason: {reason.strip()}\n"
        f"supersedes: {supersedes.strip()}\nsource: {source.strip()}\n---\n\n"
    )
    atomic_write_text(path, header + text.strip() + "\n")
    fields, body_text = _frontmatter(path.read_text(encoding="utf-8"))
    out = _learning_out(path, fields, body_text)
    out["redacted"] = scan["action"] == "redact"
    out["findings"] = scan["findings"]
    return out


def list_learnings(user_id: str = "", scope: str | None = None,
                   scope_id: str | None = None,
                   kind: str | None = None,
                   include_superseded: bool = False) -> list[dict]:
    """Active learnings, newest first.

    Personal-scoped learnings are owner-only: with a ``user_id`` given,
    a personal learning whose ``scope_id`` is another account is never
    returned (its ``scope_id`` is the owner's id, set at save time).
    Project/team learnings are listed by scope id."""
    rows = [r for r in _read_all() if r["type"] == "learning"]
    if not include_superseded:
        rows = [r for r in rows if not r["superseded"]]
    if scope:
        rows = [r for r in rows if r["scope"] == scope]
    if scope_id:
        rows = [r for r in rows if r["scope_id"] == scope_id]
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    if user_id:
        rows = [r for r in rows
                if r["scope"] != "personal" or not r["scope_id"]
                or r["scope_id"] == user_id]
    return rows


def read_learning(learning_id: str) -> dict | None:
    """Read one learning by filename. Refuses path traversal."""
    name = _safe_filename(learning_id)
    if name is None:
        return None
    path = learnings_dir() / name
    if not path.exists():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    fields, body = _frontmatter(text)
    if fields.get("type") != "learning":
        return None
    superseded_by = {r["supersedes"] for r in _read_all()
                     if r["type"] == "learning" and r.get("supersedes")}
    return _learning_out(path, fields, body,
                         superseded=name in superseded_by)


def supersede_learning(learning_id: str, title: str, body: str,
                       decided_by: str = "", **kwargs) -> dict:
    """Supersede a learning: writes a NEW file naming the old one.

    The old file is never edited (D-P315-2); readers derive its
    superseded status from this file's ``supersedes``. Raises
    ValueError when the old learning does not exist."""
    old = read_learning(learning_id)
    if old is None:
        raise ValueError("Learning not found")
    return save_learning(
        title, body, decided_by=decided_by or old["decided_by"],
        kind=kwargs.get("kind") or old["kind"],
        scope=kwargs.get("scope") or old["scope"],
        scope_id=kwargs.get("scope_id") or old["scope_id"],
        applies_to=kwargs.get("applies_to") or old["applies_to"],
        contradicts=kwargs.get("contradicts") or old["contradicts"],
        reason=kwargs.get("reason") or old["reason"],
        supersedes=old["filename"],
        source=kwargs.get("source") or old["source"])


def applicable_learnings(user_id: str = "", project_id: str | None = None,
                         team_id: str | None = None) -> list[dict]:
    """Active learnings that apply to a run: the caller's personal
    learnings plus the project and team learnings for this run."""
    rows = list_learnings(user_id=user_id)
    out = []
    for row in rows:
        if (row["scope"] == "personal"
                or (row["scope"] == "project" and project_id
                    and row["scope_id"] == project_id)
                or (row["scope"] == "team" and team_id
                    and row["scope_id"] == team_id)):
            out.append(row)
    return out


def learnings_context(user_id: str = "", project_id: str | None = None,
                      team_id: str | None = None) -> str:
    """Applicable learnings rendered for the next run's system prompt.

    Empty string when nothing applies, so injection never changes a
    prompt that has no learnings behind it."""
    rows = applicable_learnings(user_id, project_id, team_id)
    if not rows:
        return ""
    lines = ["Recorded learnings from earlier sessions — follow them "
             "unless the user explicitly overrides one:"]
    for row in rows:
        line = (f"- [{row['kind']}, {row['scope']}] {row['title']}: "
                f"{row['content']}")
        if row["reason"]:
            line += f" (Why: {row['reason']})"
        if row["applies_to"]:
            line += f" [applies to: {', '.join(row['applies_to'])}]"
        if row["decided_by"]:
            line += f" — decided by {row['decided_by']}"
        lines.append(line)
    return "\n".join(lines)


# ------------------------------------------------------------------ overrides
def record_override(learning_id: str, run_id: str, change_summary: str,
                    reason: str, user_id: str = "") -> dict:
    """Record an explicit override of a learning for one run.

    A file, like the learning itself (D-P315-4): the override is never
    silent — it carries the change, the reason, the author, and the run
    id, and it is listed in the UI. Raises ValueError when the learning
    does not exist or the override is missing a run id / reason."""
    learning = read_learning(learning_id)
    if learning is None:
        raise ValueError("Learning not found")
    if not (run_id or "").strip():
        raise ValueError("an override needs a run id")
    if not (reason or "").strip():
        raise ValueError("an override needs a reason")
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    directory = learnings_dir()
    directory.mkdir(parents=True, exist_ok=True)
    slug = slugify(learning["title"])
    path = directory / f"{day}-override-{slug}-{uuid.uuid4().hex[:8]}.md"
    header = (
        f"---\ntype: override\nkind: {learning['kind']}\n"
        f"scope: {learning['scope']}\nscope_id: {learning['scope_id']}\n"
        f"title: Override of {learning['title']}\n"
        f"decided_by: {user_id.strip()}\ndecided_at: {day}\n"
        f"learning: {learning['filename']}\nrun_id: {run_id.strip()}\n"
        f"change_summary: {(change_summary or '').strip()}\n"
        f"reason: {reason.strip()}\n---\n\n"
    )
    body = (f"Override of learning {learning['filename']} "
            f"({learning['title']}) for run {run_id.strip()}.\n\n"
            f"Change: {(change_summary or '').strip()}\n\n"
            f"Reason: {reason.strip()}\n")
    atomic_write_text(path, header + body)
    fields, body_text = _frontmatter(path.read_text(encoding="utf-8"))
    out = _learning_out(path, fields, body_text)
    out["learning_id"] = fields.get("learning", "")
    out["run_id"] = fields.get("run_id", "")
    return out


def list_overrides(run_id: str | None = None,
                   user_id: str = "") -> list[dict]:
    """Override files, newest first, optionally for one run."""
    rows = [r for r in _read_all() if r["type"] == "override"]
    out = []
    for row in rows:
        (row["learning_id"], row["run_id"],
         row["change_summary"]) = row.pop("_override", ("", "", ""))
        if run_id and row["run_id"] != run_id:
            continue
        if user_id and row["decided_by"] not in ("", user_id):
            continue
        out.append(row)
    return out


def overridden_learning_ids(run_id: str) -> set[str]:
    """Learning filenames overridden for this run (empty when none)."""
    if not run_id:
        return set()
    return {r["learning_id"] for r in list_overrides(run_id=run_id)
            if r.get("learning_id")}


# ------------------------------------------------------------- decision check
def _applies_to_match(applies_to: list[str], files: list[str],
                      summary: str) -> list[str]:
    """Which applies_to patterns match this change.

    A pattern with glob characters matches a touched file path (or its
    basename); a plain token matches a symbol name appearing in the
    change summary (whole-word, case-insensitive). Returns the matched
    patterns."""
    matched: list[str] = []
    summary_text = summary or ""
    for pattern in applies_to or []:
        pat = (pattern or "").strip()
        if not pat:
            continue
        if any(ch in pat for ch in "*?["):
            for f in files or []:
                if fnmatch.fnmatch(f, pat) \
                        or fnmatch.fnmatch(Path(f).name, pat):
                    matched.append(pat)
                    break
        elif (re.search(rf"\b{re.escape(pat)}\b", summary_text,
                        flags=re.IGNORECASE)
              or pat in (files or [])):
            matched.append(pat)
    return matched


def check_change(files: list[str], summary: str, user_id: str = "",  # noqa: PLR0913, PLR0917 — files + summary + the four scoping ids; all callers pass them by keyword
                 project_id: str | None = None,
                 team_id: str | None = None,
                 run_id: str | None = None) -> dict:
    """Decision guard (D-P315-3): does this change contradict a
    recorded learning?

    Returns ``{"blocked": bool, "conflicts": [...], "relevant": [...]}``.
    A conflict quotes the original decision + reason + decider, and the
    matched patterns/keywords, so the user can judge it. A learning
    overridden for this run never blocks it. A change matching no
    learning, or matching only on scope with no contradicting keyword,
    passes silently (``blocked: False``, ``conflicts: []``)."""
    files = [str(f) for f in (files or [])]
    summary = summary or ""
    haystack = (summary + "\n" + "\n".join(files)).lower()
    overridden = overridden_learning_ids(run_id or "")
    conflicts: list[dict] = []
    relevant: list[dict] = []
    for row in applicable_learnings(user_id, project_id, team_id):
        if row["filename"] in overridden:
            continue
        matched_patterns = _applies_to_match(row["applies_to"], files, summary)
        if not matched_patterns:
            continue
        matched_keywords = [kw for kw in row["contradicts"]
                            if kw.lower() in haystack]
        entry = {
            "learning_id": row["filename"],
            "title": row["title"],
            "kind": row["kind"],
            "scope": row["scope"],
            "decision": row["content"],
            "reason": row["reason"],
            "decided_by": row["decided_by"],
            "decided_at": row["decided_at"],
            "matched_applies_to": matched_patterns,
            "matched_keywords": matched_keywords,
        }
        if row["contradicts"] and matched_keywords:
            conflicts.append(entry)
        else:
            relevant.append(entry)
    return {"blocked": bool(conflicts), "conflicts": conflicts,
            "relevant": relevant}


def format_conflicts(conflicts: list[dict]) -> str:
    """Render conflicts as the text of a `decision_conflict` step."""
    lines = ["Decision check: this change contradicts recorded "
             "learning(s) — held until an override is recorded:"]
    for c in conflicts:
        lines.append(
            f"- {c['title']} ({c['kind']}, {c['scope']}) — "
            f"decided by {c['decided_by'] or 'unknown'}"
            + (f" on {c['decided_at']}" if c.get("decided_at") else "")
            + f": {c['decision']}")
        if c.get("reason"):
            lines.append(f"  Why: {c['reason']}")
        lines.append(
            f"  Matched: applies_to {', '.join(c['matched_applies_to'])}; "
            f"contradicts {', '.join(c['matched_keywords'])} "
            f"(learning {c['learning_id']})")
    return "\n".join(lines)


# -------------------------------------------------------------- blast radius
def blast_radius_for_file(path: str, root: Path | str | None = None) -> dict:
    """What depends on this file, from the existing code graph.

    Reuses Batch 9's ``change_impact`` (callers, tests, layers) and
    adds the distinct caller files. Cached graph only (D-P315-5): when
    no graph has been built yet there is nothing honest to report, so
    ``found`` is False with an ``error`` note instead of a build that
    would stall the caller. The ``/api/code-graph/blast-radius``
    endpoint uses the fresh-graph path instead."""
    from .code_graph import _workspace, cached_graph  # noqa: PLC0415 — lazy: graph is heavy
    from .research.code_memory import change_impact  # noqa: PLC0415 — lazy: research import

    base = Path(root) if root is not None else _workspace()
    graph = cached_graph(base)
    if graph is None:
        return {"found": False, "file": path, "callers": [],
                "caller_files": [], "tests": [], "layers": [],
                "error": "no cached code graph"}
    out = change_impact(path, graph)
    symbols = graph.get("symbols") or {}
    caller_files = sorted({(symbols.get(c) or {}).get("file", "")
                           for c in out.get("callers", [])} - {""})
    return {"found": out.get("found", False), "file": path,
            "callers": out.get("callers", []),
            "caller_files": caller_files,
            "tests": out.get("tests", []),
            "layers": out.get("layers", []),
            "error": None}


def format_blast_radius(result: dict) -> str:
    """Render a blast-radius result as one step's text ('' when none)."""
    if not result.get("found"):
        return ""
    callers = result.get("callers", [])
    files = result.get("caller_files", [])
    lines = [f"Blast radius for {result['file']}: "
             f"{len(callers)} dependent function(s) in {len(files)} file(s)."]
    if files:
        lines.append("Dependent files: " + ", ".join(files))
    if callers:
        lines.append("Callers: " + ", ".join(callers[:20])
                     + (" …" if len(callers) > 20 else ""))
    if result.get("tests"):
        lines.append("Tests covering it: " + ", ".join(result["tests"]))
    if result.get("layers"):
        lines.append("Layers touched: " + ", ".join(result["layers"]))
    return "\n".join(lines)


__all__ = [
    "LEARNING_KINDS",
    "LEARNING_SCOPES",
    "applicable_learnings",
    "blast_radius_for_file",
    "check_change",
    "format_blast_radius",
    "format_conflicts",
    "learnings_context",
    "learnings_dir",
    "list_learnings",
    "list_overrides",
    "overridden_learning_ids",
    "read_learning",
    "record_override",
    "save_learning",
    "slugify",
    "supersede_learning",
]
