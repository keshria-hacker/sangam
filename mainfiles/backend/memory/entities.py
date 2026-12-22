"""
memory/entities.py — Phase 3 batch P3-2 (mem0-style entity linking).

mem0 extracts entities, embeds them and links them across memories
for retrieval boosting. Sangam already upserts entities into the
temporal graph (``graph.upsert_entity``) and boosts retrieval by
graph entity names (``retrieval.entity_boosts``), but nothing linked
a *memory record* to the entities it mentions — the link existed
only as a name appearing in text. This module closes that gap:

- ``extract_entities`` — deterministic, no LLM: capitalised phrases
  (``Ada Lovelace``, ``Berlin``) plus any already-known graph entity
  name appearing in the text (case-insensitive). Deterministic
  extraction keeps the append path offline and testable; the LLM
  extraction path (``extract_llm.py``) already exists for turns.
- ``link_memory_entities`` — upserts each entity and records the
  (memory, entity) link in ``memory_entity_links`` (idempotent:
  re-linking the same pair is a no-op).
- ``entities_for_memory`` — the link read side.

Honest limits: this is string-based extraction, not embedding-based
entity resolution — "Paris" the city and "Paris" the person are the
same string here, and a lowercase-only mention is missed unless the
name is already known to the graph.
"""
from __future__ import annotations

import logging
import re
import uuid

from sqlalchemy import delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .graph import MemoryEntity, canonical_name

# P40-PERF: tables live in the light entity_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .entity_models import (  # noqa: F401,E402
    MemoryEntityLink,
)

# Words that are capitalised by position/grammar, not because they
# name an entity. Single capitalised words on this list never become
# entities; multi-word phrases containing them still can ("The
# Hague" is caught by the phrase rule, "The" alone is not).
_STOPWORDS = {
    "i", "my", "the", "a", "an", "and", "or", "but", "in", "on", "at",
    "to", "of", "for", "with", "by", "from", "is", "are", "was", "were",
    "it", "its", "this", "that", "these", "those", "we", "you", "he",
    "she", "they", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday", "january", "february", "march",
    "april", "may", "june", "july", "august", "september", "october",
    "november", "december",
}

# A capitalised phrase: one or more words starting with an uppercase
# letter (allowing internal capitals, e.g. "McDonald"), joined by
# single spaces. All-caps acronyms of length >= 2 also match.
_PHRASE = re.compile(r"\b(?:[A-Z][a-z]+|[A-Z]{2,})(?:\s+(?:[A-Z][a-z]+|[A-Z]{2,}))*\b")

MAX_ENTITIES = 20


def extract_entities(text: str, known_names: tuple[str, ...] = ()) -> list[str]:
    """Deterministic entity-name extraction (pure function).

    Returns display names in first-seen order, de-duplicated
    case-insensitively. Known graph names win verbatim (their
    canonical casing) when they appear in the text, even in
    lowercase; anything else must be a capitalised phrase of at
    least two characters that is not a stopword.
    """
    found: list[str] = []
    seen: set[str] = set()

    def _add(name: str) -> None:
        name = canonical_name(name)
        if not name or len(name) < 2:
            return
        key = name.lower()
        if key in seen:
            return
        seen.add(key)
        found.append(name)

    # Known names first (their canonical casing is authoritative).
    lowered = (text or "").lower()
    for known in known_names:
        name = canonical_name(known)
        if name and name.lower() in lowered:
            _add(name)
    # Capitalised phrases from the text itself.
    for match in _PHRASE.finditer(text or ""):
        phrase = match.group(0)
        words = phrase.split()
        # Drop leading stopwords ("The Hague" -> "Hague" is wrong, so
        # keep the phrase when it has >1 word; drop it only when the
        # whole phrase is a single stopword).
        if len(words) == 1 and words[0].lower() in _STOPWORDS:
            continue
        _add(phrase)
        if len(found) >= MAX_ENTITIES:
            break
    return found[:MAX_ENTITIES]


async def link_memory_entities(
    db: AsyncSession, user_id: str, memory_id: str, content: str,
) -> list[MemoryEntity]:
    """Extract entities from ``content``, upsert them into the
    temporal graph, and record the memory↔entity links. Returns the
    linked entities. Re-linking is a no-op for pairs already stored.
    Commits once; raises only on DB failure (callers treat it as
    best-effort).

    FIX11-PERF: batched. This runs on every memory append; before,
    it loaded ALL of the user's entities (full rows) for the known
    names, then paid up to three find queries + a flush + a link
    query per extracted entity (~61 SQL for 10 names). Now: names
    only, one exact/lower/alias resolution pass, one existing-link
    read, one flush, one commit. Resolution order per name is
    unchanged (exact, then case-insensitive, then alias)."""
    from .graph import MemoryEntityAlias

    known = list((await db.execute(
        select(MemoryEntity.name).where(
            MemoryEntity.user_id == user_id)
        .order_by(desc(MemoryEntity.last_seen)))).scalars().all())
    names = extract_entities(content, tuple(known))
    if not names:
        return []
    canonical = [canonical_name(n) for n in names]
    norms = [n.lower() for n in canonical]
    by_exact: dict[str, MemoryEntity] = {}
    by_lower: dict[str, MemoryEntity] = {}
    for entity in (await db.execute(
            select(MemoryEntity).where(
                MemoryEntity.user_id == user_id,
                func.lower(MemoryEntity.name).in_(norms),
            ))).scalars().all():
        by_exact.setdefault(entity.name, entity)
        by_lower.setdefault(entity.name.lower(), entity)
    # Alias resolution only for names the direct passes missed.
    unresolved = [n for n, norm in zip(canonical, norms, strict=True)
                  if n not in by_exact and norm not in by_lower]
    by_alias: dict[str, MemoryEntity] = {}
    if unresolved:
        alias_rows = (await db.execute(
            select(MemoryEntityAlias.alias_norm,
                   MemoryEntityAlias.entity_id).where(
                MemoryEntityAlias.user_id == user_id,
                MemoryEntityAlias.alias_norm.in_(
                    [n.lower() for n in unresolved]),
            ))).all()
        if alias_rows:
            alias_entities = {
                e.id: e for e in (await db.execute(
                    select(MemoryEntity).where(
                        MemoryEntity.id.in_(
                            [r.entity_id for r in alias_rows]),
                    ))).scalars().all()}
            for row in alias_rows:
                entity = alias_entities.get(row.entity_id)
                if entity is not None:
                    by_alias.setdefault(row.alias_norm, entity)
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    linked: list[MemoryEntity] = []
    for name, norm in zip(canonical, norms, strict=True):
        entity = (by_exact.get(name) or by_lower.get(norm)
                  or by_alias.get(norm))
        if entity is None:
            entity = MemoryEntity(
                id=f"ent-{uuid.uuid4().hex[:12]}", user_id=user_id,
                name=name, kind="other")
            db.add(entity)
            by_exact[name] = entity
            by_lower[norm] = entity
        else:
            entity.last_seen = now
        linked.append(entity)
    await db.flush()
    existing_links = set((await db.execute(
        select(MemoryEntityLink.entity_id).where(
            MemoryEntityLink.memory_id == memory_id,
            MemoryEntityLink.entity_id.in_([e.id for e in linked]),
        ))).scalars().all())
    for entity in linked:
        if entity.id not in existing_links:
            db.add(MemoryEntityLink(
                id=f"lnk-{uuid.uuid4().hex[:12]}",
                user_id=user_id, memory_id=memory_id,
                entity_id=entity.id))
            existing_links.add(entity.id)
    await db.commit()
    return linked


async def entities_for_memory(
    db: AsyncSession, memory_id: str,
) -> list[MemoryEntity]:
    """Entities linked to one memory, in link order.

    FIX11-PERF: two queries total (was one db.get per link)."""
    entity_ids = list((await db.execute(
        select(MemoryEntityLink.entity_id).where(
            MemoryEntityLink.memory_id == memory_id)
    )).scalars().all())
    if not entity_ids:
        return []
    by_id = {e.id: e for e in (await db.execute(
        select(MemoryEntity).where(
            MemoryEntity.id.in_(entity_ids)))).scalars().all()}
    return [by_id[eid] for eid in entity_ids if eid in by_id]


logger = logging.getLogger(__name__)


async def prune_entity_links_for_memory(db: AsyncSession, memory_id: str) -> int:
    """Delete every (memory, entity) link for one memory (P4-B2, P2-9).

    Called when the memory itself is deleted, so links cannot
    accumulate for memories that no longer exist. Deletes only —
    never commits (the caller commits once, after its own writes)
    and never raises: a prune failure must not fail a delete the
    user already confirmed. Returns the number of rows removed.
    Links whose *entity* is deleted are left alone by design: the
    reference is soft, and the entity row may be re-created.
    """
    try:
        result = await db.execute(
            delete(MemoryEntityLink).where(MemoryEntityLink.memory_id == memory_id)
        )
        return result.rowcount or 0
    except Exception as exc:  # noqa: BLE001 — prune is best-effort
        logger.warning("Entity-link prune failed for %s: %s", memory_id, exc)
        return 0


__all__ = [
    "MAX_ENTITIES",
    "MemoryEntityLink",
    "entities_for_memory",
    "extract_entities",
    "link_memory_entities",
    "prune_entity_links_for_memory",
]
