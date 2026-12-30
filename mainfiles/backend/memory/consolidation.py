"""
memory/consolidation.py — periodic memory maintenance.

Decay: untouched memories fade slowly. Prune: only memories that are
unimportant AND old AND never recalled are deleted. Conservative by design:
losing a memory is worse than keeping a stale one. Never raises.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from .entities import prune_entity_links_for_memory
from .models import MemoryRecord
from .scoring import decayed_importance, should_prune
from .store import _get_collection, delete_memory, memory_scope_filters, update_importance

logger = logging.getLogger(__name__)


async def consolidate(
    user_id: str = "", limit: int = 500, *, include_installation: bool = False, exclude_chat_ids: set[str] | None = None,
    db: AsyncSession | None = None,
) -> dict[str, int]:
    """Run one consolidation pass. Returns counts {decayed, pruned, kept}.

    When ``db`` is given, entity links for each pruned memory are
    removed too (P4-B2, P2-9) and committed once at the end; without
    it the pass is Chroma-only, as before.
    """
    result = {"decayed": 0, "pruned": 0, "kept": 0}
    try:
        col = _get_collection()
        filters = memory_scope_filters(user_id, include_installation=include_installation, exclude_chat_ids=exclude_chat_ids)
        where = {"$and": filters} if len(filters) > 1 else filters[0] if filters else None
        fetched = col.get(
            where=where,
            limit=limit,
            include=["documents", "metadatas"],
        )
        ids = fetched.get("ids") or []
        docs = fetched.get("documents") or []
        metas = fetched.get("metadatas") or []
        now = datetime.now(UTC)
        for i, d, m in zip(ids, docs, metas):
            record = MemoryRecord.from_chroma(i, d, m)
            # P8-MEM-1: quarantined/rejected records are the user's
            # review queue — consolidation never decays or prunes them.
            if record.status != "active":
                result["kept"] += 1
                continue
            if should_prune(record, now):
                if await delete_memory(record.id):
                    result["pruned"] += 1
                    if db is not None:
                        await prune_entity_links_for_memory(db, record.id)
                continue
            new_importance = decayed_importance(record, now)
            if new_importance < record.importance - 1e-9:
                if await update_importance(record.id, new_importance):
                    result["decayed"] += 1
                    continue
            result["kept"] += 1
        if db is not None:
            await db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("consolidate failed: %s", exc)
    return result
