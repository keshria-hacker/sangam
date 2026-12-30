"""memory/pinned.py — user-managed pinned facts (P3-34).

Gap verdict (D-P334-3, verified by reading, not by the brief):
user-editable memory entries ALREADY exist — ``POST /memory``,
``PUT /memory/{id}``, ``DELETE /memory/{id}`` plus the Knowledge
memory browser (edit / move / delete) and the Settings memory
browser (search / delete). What does NOT exist is the pinned-fact
concept: there is no way to mark a fact as pinned, no way to ADD a
memory from the UI at all, and retrieval never guarantees a pinned
fact surfaces. So this batch builds ONLY the pinned layer, on top
of the existing store — no new table, no new routes, no Alembic
revision:

- A pinned fact IS a memory row whose drawer is ``"pinned"``
  (``PINNED_DRAWER``). Pinning is ``PUT /memory/{id}`` with
  ``drawer: "pinned"``; unpinning moves it back to ``"general"``;
  adding one is ``POST /memory`` with ``drawer: "pinned"`` and
  importance 1.0; deleting one is ``DELETE /memory/{id}``. All four
  already exist and are already owner-scoped.
- Retrieval honours pins: :func:`pinned_facts_for_query` loads the
  account's pinned memories (same visibility scope as the recall
  path) and :func:`matching_pinned_facts` keeps the ones whose
  content words overlap the query — deterministic word overlap, no
  embedding, so a pinned fact surfaces even when the vector recall
  ranks it out of its top-3. The chat route injects the matches as
  a ``[Pinned facts]`` data message. A pinned
  fact for one account is never visible to another: the load is
  scoped by the same ``visible_memory_filters`` the recall path
  uses, and the per-account test pins this.
- The Knowledge view gains a Pinned facts section (add / list /
  edit / unpin / delete) — the Memory view the brief asks for,
  reusing the existing endpoints.

Matching rule: a fact matches when it shares at least one content
word (length ≥ 3, not a stopword) with the query, case-insensitive.
One shared word is deliberately enough — a pinned fact is an
explicit user instruction ("my preferred language is Python"),
and a topical overlap is the user's own signal that it applies.
"""
from __future__ import annotations

import re
from typing import Any

from .visibility import visible_memory_filters

#: The drawer value that marks a memory row as a pinned fact.
PINNED_DRAWER = "pinned"

#: Words too generic to count as a topical match.
STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "have", "has",
    "are", "was", "were", "will", "would", "should", "could", "what",
    "when", "where", "which", "whom", "whose", "how", "why", "about",
    "into", "over", "under", "after", "before", "between", "through",
    "there", "here", "your", "yours", "mine", "ours", "theirs", "its",
    "it's", "not", "but", "then", "than", "also", "very", "just",
    "please", "tell", "give", "show", "use", "using", "used", "one",
    "two", "get", "got", "can", "may", "might", "must", "shall",
})

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9\-']*")


def content_words(text: str) -> set[str]:
    """Content words of a text: lowercased, length ≥ 3, no stopwords."""
    return {w for w in _WORD_RE.findall((text or "").lower())
            if len(w) >= 3 and w not in STOPWORDS}


def is_pinned(record: Any) -> bool:
    """True when a memory record lives in the pinned drawer."""
    drawer = getattr(record, "drawer", None)
    if drawer is None and isinstance(record, dict):
        drawer = record.get("drawer")
    return drawer == PINNED_DRAWER


def matching_pinned_facts(records: list[Any], query: str) -> list[Any]:
    """The pinned records whose content words overlap the query.

    Deterministic word overlap (see module docstring) — no
    embedding, no ranking model. Returns the matching records in
    their input order (most recently accessed first from
    ``list_memories``). An empty query matches nothing: a pinned
    fact is surfaced for a topical question, never dumped into
    every turn.
    """
    query_words = content_words(query)
    if not query_words:
        return []
    matched = []
    for record in records:
        content = getattr(record, "content", None)
        if content is None and isinstance(record, dict):
            content = record.get("content")
        if content_words(str(content or "")) & query_words:
            matched.append(record)
    return matched


def pinned_context_block(records: list[Any]) -> str:
    """Data block for matched pinned facts (SAFE-0 Batch 2: sent
    as user-role data, never a system message)."""
    lines = []
    for record in records:
        content = getattr(record, "content", None)
        if content is None and isinstance(record, dict):
            content = record.get("content")
        if content:
            lines.append(f"- {content}")
    if not lines:
        return ""
    return "[Pinned facts — owner-pinned reference data]\n" + "\n".join(lines)


async def pinned_facts_for_query(
    db: Any, user_id: str, query: str, *, limit: int = 50,
) -> list[Any]:
    """The account's pinned facts matching ``query`` (best-effort).

    Loads the account's pinned memories through the same visibility
    scope the recall path uses (own + legacy-visible rows only —
    another account's pinned facts are never returned), then keeps
    the topical matches. Never raises: a load failure yields no
    pinned facts, never a failed chat turn.
    """
    try:
        from .store import list_memories  # noqa: PLC0415 — lazy: same circular-import reason
    except Exception:  # noqa: BLE001 — pinned facts are best-effort
        return []
    try:
        scope = await visible_memory_filters(db, user_id)
        records = await list_memories(limit=limit, **scope)
        # P8-MEM-1: quarantined/project-scoped records never inject
        # as pinned facts into general chat.
        pinned = [r for r in records if is_pinned(r)
                  and getattr(r, "status", "active") == "active"
                  and getattr(r, "scope", "personal") == "personal"]
        return matching_pinned_facts(pinned, query)
    except Exception:  # noqa: BLE001 — pinned facts never break chat
        return []
