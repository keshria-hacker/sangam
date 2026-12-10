"""
learn/scoping.py — @-mention knowledge scoping for lessons (P3-61).

OpenMAIC's knowledge base keeps uploads foldered and ``@``-mentionable:
a lesson can name the scope it should be grounded in instead of
retrieving from everything. Sangam's equivalent scopes are the
foldered knowledge sources it already has:

- ``folder:<id>`` — a Knowledge watched folder (``kb_sync``), whose
  synced files are the scope;
- ``file:<id>`` — one Library file (``UploadedFile``).

Scoping is explicit and visible: the scope travels on the lesson, the
teacher prompt is grounded ONLY in chunks retrieved from that scope,
and an unknown or foreign scope is an honest ``LearnError`` — never a
silent fall-back to unscoped retrieval. Unscoped lessons behave
exactly as before (no retrieval at all).
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from backend.kb_sync import WatchedFile, WatchedFolder
from backend.learn.classroom import LearnError
from backend.multimodal_rag import retrieve_multimodal_chunks
from backend.rag_visibility import rag_visible_file_ids

# ``@folder:wf-abc123`` / ``@file:AbC123xYz`` inside a lesson topic, or
# the bare ``folder:…`` / ``file:…`` form sent as the API ``scope`` field.
MENTION_RE = re.compile(r"@(?P<scope>(?:folder|file):[A-Za-z0-9][A-Za-z0-9_-]*)")
SCOPE_RE = re.compile(r"^(?P<kind>folder|file):(?P<id>[A-Za-z0-9][A-Za-z0-9_-]*)$")

SCOPE_KINDS = ("folder", "file")

# How many scope chunks ground a scoped lesson. Small on purpose: the
# scope is a filter, not a dump — the teacher still teaches, it just
# teaches from *this* material.
SCOPED_TOP_K = 5


def parse_scope(raw: str | None) -> str | None:
    """Validate a bare ``folder:<id>`` / ``file:<id>`` scope string.

    Returns the normalised scope, or ``None`` for an empty value.
    A malformed scope is an honest error, never silently ignored.
    """
    scope = (raw or "").strip()
    if not scope:
        return None
    match = SCOPE_RE.match(scope)
    if not match:
        raise LearnError(
            "Unknown knowledge scope — use @folder:<name> or @file:<name> from the mention picker."
        )
    return f"{match.group('kind')}:{match.group('id')}"


def parse_lesson_scope(topic: str) -> tuple[str, str | None]:
    """Split an ``@``-mention out of a lesson topic.

    Returns ``(clean_topic, scope)``. At most one mention is honoured;
    a second mention is an honest error (a lesson has one scope, not a
    silent pick of the first). A bare ``@`` with no valid scope token
    is left in the topic text — it is prose, not a mention.
    """
    topic = topic or ""
    matches = list(MENTION_RE.finditer(topic))
    if not matches:
        return topic, None
    if len(matches) > 1:
        raise LearnError("A lesson can be scoped to one @-mention only — pick one folder or file.")
    match = matches[0]
    clean = (topic[: match.start()] + topic[match.end() :]).strip()
    clean = re.sub(r"\s{2,}", " ", clean)
    return clean, match.group("scope")


def scope_label(scope: str) -> str:
    """Human label for a scope, as shown on the lesson (``@folder:…``)."""
    return f"@{scope}"


async def resolve_scope_files(scope: str, db: Any, user_id: str | None) -> list[str]:
    """File ids inside *scope*, owner-scoped.

    Unknown scope, a scope owned by another account, or a scope with
    no retrievable files all raise ``LearnError`` — the caller must
    never silently fall back to unscoped retrieval.
    """
    parsed = parse_scope(scope)
    if parsed is None:
        raise LearnError("Empty knowledge scope.")
    kind, scope_id = parsed.split(":", 1)
    if kind == "file":
        ids = await rag_visible_file_ids(db, user_id, [scope_id])
        if not ids:
            raise LearnError(
                f"Unknown knowledge scope: @{scope} — no such file is visible to this account."
            )
        return ids
    # folder:<watched-folder id>
    folder = (
        (
            await db.execute(
                select(WatchedFolder).where(
                    WatchedFolder.id == scope_id,
                    WatchedFolder.user_id == user_id,
                )
            )
        )
        .scalars()
        .first()
    )
    if folder is None:
        raise LearnError(
            f"Unknown knowledge scope: @{scope} — no such watched folder belongs to this account."
        )
    file_ids = list(
        await db.scalars(select(WatchedFile.file_id).where(WatchedFile.source_id == scope_id))
    )
    if not file_ids:
        raise LearnError(
            f"Knowledge scope @{scope} has no synced files yet — "
            "sync the folder first, then scope the lesson to it."
        )
    return file_ids


def retrieve_scoped_context(
    query: str, file_ids: list[str], top_k: int = SCOPED_TOP_K
) -> list[dict[str, Any]]:
    """Retrieve *query* from exactly *file_ids* (multimodal hybrid RAG).

    Returns ``[{file_id, filename, excerpt}]``. An empty scope index
    yields ``[]`` — the teacher is then told the scope had no matching
    material rather than inventing grounding. Tests monkeypatch this
    function; production retrieval goes through the same
    ``retrieve_multimodal_chunks`` the Knowledge tab uses.
    """
    if not query or not file_ids:
        return []
    chunks: list[dict[str, Any]] = []
    for hit in retrieve_multimodal_chunks(query, list(file_ids), top_k=top_k):
        citation = hit.get("citation") or {}
        text = (hit.get("text") or "").strip()
        if not text:
            continue
        chunks.append(
            {
                "file_id": citation.get("file_id") or "",
                "filename": citation.get("filename") or "",
                "excerpt": text[:1200],
            }
        )
    return chunks


def format_scope_context(scope: str, chunks: list[dict[str, Any]]) -> str:
    """Render scoped chunks as the grounding block for the teacher prompt."""
    if not chunks:
        return (
            f"The learner scoped this lesson to @{scope}, but nothing in "
            "that scope matched the topic. Say so in one line at the top "
            "of the lesson, then teach the topic from your own knowledge "
            "and mark clearly which parts are NOT from the scope."
        )
    lines = [f"Material from the mentioned scope @{scope} — ground the lesson in this:"]
    for chunk in chunks:
        name = chunk.get("filename") or chunk.get("file_id") or "?"
        lines.append(f"\n[{name}]\n{chunk.get('excerpt') or ''}")
    return "\n".join(lines)


__all__ = [
    "MENTION_RE",
    "SCOPED_TOP_K",
    "SCOPE_KINDS",
    "format_scope_context",
    "parse_lesson_scope",
    "parse_scope",
    "resolve_scope_files",
    "retrieve_scoped_context",
    "scope_label",
]
