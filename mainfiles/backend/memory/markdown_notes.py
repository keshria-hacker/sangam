"""
memory/markdown_notes.py — Batch 9: Memory-as-Markdown contract
(iwe-inspired: agent memory as human-readable, human-correctable
Markdown, not an opaque store).

Rule: every agent/skill memory write that goes through this module
also produces a dated, typed Markdown note under ONE browsable
directory, so a user can read and correct memory in plain files:

  <notes_dir>/YYYY-MM-DD-<slug>.md

Frontmatter (typed, iwe-style schema):

  ---
  type: fact | decision | preference | correction | note
  title: <title>
  created: YYYY-MM-DD
  source: <free-text source id, e.g. memory id or chat id>
  ---

``normalize`` merges duplicates (same type + normalized title):
bodies are concatenated under dated headings, the earliest file
survives, the rest are deleted, and a report is returned — nothing
is silently dropped.

The notes directory defaults to ``<workspace>/sangam-memory-notes``
and is overridable with ``SANGAM_MEMORY_NOTES_DIR`` (tests point it
at tmp). Writes run the retain-time defense scan: a blocked write
raises ValueError and stores nothing.
"""
from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path

from ..json_store import atomic_write_text
from .defense import scan_text

NOTE_TYPES = ("fact", "decision", "preference", "correction", "note")


def notes_dir() -> Path:
    override = os.environ.get("SANGAM_MEMORY_NOTES_DIR", "").strip()
    if override:
        return Path(override)
    try:
        from ..config import settings
        base = Path(settings.WORKSPACE_ROOT)
    except Exception:  # noqa: BLE001 — fall back to cwd-adjacent dir
        base = Path.cwd()
    return base / "sangam-memory-notes"


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "note").strip().lower()).strip("-")
    return slug or "note"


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


def _visible(fields: dict, owner_id: str | None) -> bool:
    """FIX19-BACKEND: a note stamped with an owner is that account's
    memory — other accounts neither list, read nor search it.
    Unstamped notes are legacy (pre-owner files in the shared
    directory) and stay readable, the single-owner-legacy rule;
    reads never claim them."""
    owner = (fields.get("owner") or "").strip()
    return not owner or owner_id is None or owner == owner_id


def _one_line(value: str) -> str:
    # Frontmatter is line-based: a newline in title/source could
    # inject fields (including a forged owner) into the header.
    return " ".join(str(value or "").split())


def write_memory_note(
    kind: str, title: str, body: str, source: str = "",
    created: datetime | None = None, owner_id: str | None = None,
) -> dict:
    """Write one dated, typed note. Returns {path, title, type,
    redacted, findings}. Blocked (secret-bearing) writes raise
    ValueError and store nothing."""
    kind = kind if kind in NOTE_TYPES else "note"
    scan = scan_text(body or "")
    if scan["action"] == "block":
        raise ValueError(
            "Note refused: text looks like it contains a credential or "
            "private key; remove it and try again.")
    text = scan["redacted_text"]
    day = (created or datetime.now(UTC)).strftime("%Y-%m-%d")
    directory = notes_dir()
    directory.mkdir(parents=True, exist_ok=True)
    slug = slugify(title)
    path = directory / f"{day}-{slug}.md"
    n = 2
    while path.exists():
        path = directory / f"{day}-{slug}-{n}.md"
        n += 1
    clean_title = _one_line(title) or "Untitled"
    owner_line = f"owner: {_one_line(owner_id)}\n" if owner_id else ""
    content = (
        f"---\ntype: {kind}\ntitle: {clean_title}\n"
        f"created: {day}\nsource: {_one_line(source)}\n"
        f"{owner_line}---\n\n{text.strip()}\n"
    )
    atomic_write_text(path, content)
    return {"path": str(path), "filename": path.name, "type": kind,
            "title": clean_title,
            "redacted": scan["action"] == "redact",
            "findings": scan["findings"]}


_NOTE_HEAD_CAP = 262_144


def _read_note_head(path: Path) -> str:
    """The bounded head list_memory_notes needs, read in chunks.

    FIX49-D: the list read a flat 262,144 chars per note for a
    300-char preview (100 notes x 200 KB in the bench: 20 MB
    read, ~104 ms, on the event loop). Reading stops as soon
    as the answer is determined — frontmatter closed (or
    absent) and 300 stripped body chars in hand — which for an
    ordinary note is the first 8 KB chunk. The cap and the
    result are unchanged: a note whose frontmatter never
    closes, or whose body is mostly leading whitespace, still
    reads to the same cap, because its preview is not decided
    until then.
    """
    chunks: list[str] = []
    total = 0
    with path.open(encoding="utf-8", errors="replace") as fh:
        while total < _NOTE_HEAD_CAP:
            chunk = fh.read(min(8192, _NOTE_HEAD_CAP - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            text = "".join(chunks)
            if len(text) < 4:
                continue
            if not text.startswith("---\n"):
                if len(text.strip()) >= 300:
                    break
                continue
            end = text.find("\n---", 4)
            if end != -1 and len(text[end + 4:].strip()) >= 300:
                break
    return "".join(chunks)


def list_memory_notes(owner_id: str | None = None) -> list[dict]:
    """All notes in the directory, newest first, with frontmatter.

    Only a bounded head of each note is read (P18-PERF/STRESS):
    frontmatter + a 300-char preview never need the whole file, and
    one huge/corrupt note in the directory must not blow up memory
    or take the listing (and knowledge search) down — undecodable
    bytes degrade to replacement characters for that note only."""
    directory = notes_dir()
    if not directory.exists():
        return []
    notes = []
    for path in sorted(directory.glob("*.md"), reverse=True):
        try:
            text = _read_note_head(path)
        except OSError:
            continue
        fields, body = _frontmatter(text)
        if not _visible(fields, owner_id):
            continue
        notes.append({
            "filename": path.name, "path": str(path),
            "type": fields.get("type", "note"),
            "title": fields.get("title", path.stem),
            "created": fields.get("created", ""),
            "source": fields.get("source", ""),
            "preview": body.strip()[:300],
        })
    return notes


def read_memory_note(filename: str,
                     owner_id: str | None = None) -> dict | None:
    """Read one note by filename. Refuses path traversal."""
    if "/" in filename or "\\" in filename or filename.startswith("."):
        return None
    path = notes_dir() / filename
    if not path.exists() or path.suffix != ".md":
        return None
    text = path.read_text(encoding="utf-8")
    fields, body = _frontmatter(text)
    if not _visible(fields, owner_id):
        return None  # another account's note: same 404 as missing
    return {"filename": path.name, "type": fields.get("type", "note"),
            "title": fields.get("title", path.stem),
            "created": fields.get("created", ""),
            "source": fields.get("source", ""),
            "content": body.strip()}


def search_memory_notes(query: str, limit: int, *, fuzzy: bool = False,
                        note_type: str = "", tag: str = "",
                        score=None, owner_id: str | None = None) -> list[dict]:
    """Knowledge-search note lane: one read per note (FIX7-SPEED).

    The route used to read every note three times per search
    (``list_memory_notes`` bounded head, ``read_memory_note`` full,
    then a raw re-read for tags) synchronously on the event loop —
    200 seeded notes measured ~103 ms median for a miss, blocking
    every other request (phone polls included) for the duration.
    This reads each file once, checks the match before parsing
    frontmatter for the filter/result, and is called through a
    threadpool by the route. Order (newest filename first), title
    fallback, field merging, filter and limit semantics are the
    route's previous ones; an undecodable note now degrades to
    replacement characters (the listing's rule) instead of raising
    from the strict full read.
    """
    from ..search_depth import (frontmatter_matches, fuzzy_matches,
                                match_snippet, parse_frontmatter,
                                split_search)

    directory = notes_dir()
    if not directory.exists():
        return []
    # RJ-F: every searched word must appear (quoted = one phrase),
    # the shared split_search rule — not the whole typed string.
    q_terms = [t.lower() for t in split_search(query)]
    notes: list[dict] = []
    for path in sorted(directory.glob("*.md"), reverse=True):
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        # Title/type/created/source come from the bounded head, as
        # list_memory_notes read them; content is the full body.
        head_fields, _ = _frontmatter(raw[:262_144])
        if not _visible(head_fields, owner_id):
            continue
        title = head_fields.get("title", path.stem)
        _fields, body = _frontmatter(raw)
        haystack = f"{title} {body.strip()}".lower()
        if not all(t in haystack for t in q_terms) and not (
                fuzzy and fuzzy_matches(title, query)):
            continue
        fields = {"type": head_fields.get("type", "note"),
                  "title": title,
                  "created": head_fields.get("created", ""),
                  "source": head_fields.get("source", "")}
        parsed, _b = parse_frontmatter(
            "---\n" + "\n".join(
                f"{k}: {v}" for k, v in fields.items() if v) + "\n---\n")
        fields = {**parsed, **{k: v for k, v in fields.items() if v}}
        # Tags live only in the file frontmatter.
        raw_fields, _rb = parse_frontmatter(raw)
        fields.update(raw_fields)
        fields.pop("owner", None)
        if not frontmatter_matches(fields, note_type=note_type, tag=tag):
            continue
        # RK-A: note results carried no snippet, so a body-only
        # match (e.g. CAFÉ deep in the note) showed a bare title
        # while documents/chats/memories explained themselves.
        snippet = match_snippet(body, split_search(query))
        if snippet and snippet.strip("…") in (title or ""):
            snippet = None
        notes.append({
            "type": "note", "id": path.name,
            "label": title or path.name,
            "score": score(title or "") if score else 0,
            "snippet": snippet,
            "frontmatter": fields})
        if len(notes) >= limit:
            break
    return notes


def normalize_memory_notes(owner_id: str | None = None) -> dict:
    """Merge duplicates (same type + normalized title). The earliest
    file keeps the merged body; later duplicates are deleted. Returns
    {merged_groups, removed_files, kept_files} — never silent."""
    directory = notes_dir()
    if not directory.exists():
        return {"merged_groups": 0, "removed_files": [], "kept_files": []}
    groups: dict[tuple[str, str], list[Path]] = {}
    for path in sorted(directory.glob("*.md")):
        try:
            fields, _ = _frontmatter(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue  # unreadable/corrupt: left alone, never merged away
        # FIX19-BACKEND: normalize deletes duplicates, so with a
        # caller it merges only that account's own stamped notes —
        # never another account's, and never legacy files (merging
        # a legacy note into an owned keeper would claim it).
        if owner_id is not None and \
                (fields.get("owner") or "").strip() != owner_id:
            continue
        key = (fields.get("type", "note"),
               re.sub(r"\s+", " ", fields.get("title", path.stem)).strip().lower())
        groups.setdefault(key, []).append(path)
    removed: list[str] = []
    kept: list[str] = []
    merged_groups = 0
    for paths in groups.values():
        if len(paths) < 2:
            continue
        merged_groups += 1
        keeper = paths[0]  # sorted() => earliest dated filename first
        bodies: list[str] = []
        for path in paths:
            fields, body = _frontmatter(path.read_text(encoding="utf-8"))
            bodies.append(f"### From {path.name}\n\n{body.strip()}")
        keeper_text = keeper.read_text(encoding="utf-8")
        fields, _ = _frontmatter(keeper_text)
        owner_line = (f"owner: {fields['owner']}\n"
                      if fields.get("owner") else "")
        header = (
            f"---\ntype: {fields.get('type', 'note')}\n"
            f"title: {fields.get('title', keeper.stem)}\n"
            f"created: {fields.get('created', '')}\n"
            f"source: {fields.get('source', '')}\n"
            f"{owner_line}---\n\n"
        )
        # Atomic (P18-STRESS): duplicates are deleted right after this
        # write, so a torn keeper write would lose every copy.
        atomic_write_text(keeper, header + "\n\n".join(bodies) + "\n")
        kept.append(keeper.name)
        for extra in paths[1:]:
            extra.unlink()
            removed.append(extra.name)
    return {"merged_groups": merged_groups, "removed_files": removed,
            "kept_files": kept}
