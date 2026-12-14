"""Memory visibility — which saved memories a caller may see (P4-B2, P2-12).

Moved from ``api_routes/memory_access.py``: ``memory/pinned.py`` imported
that route-module helper lazily with an explicit "circular at module
import" comment. The helpers live here now, in the memory package, so
no memory module imports a route module any more. ``memory_access.py``
remains as a thin re-export shim so existing route importers keep
working.
"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Chat
from .store import MemoryRecord, get_memory


async def visible_memory_filters(db: AsyncSession, user_id: str, *, include_installation: bool = True) -> dict:
    outside = set(await db.scalars(select(Chat.id).where(~Chat.visible_to(user_id))))
    return {"user_id": user_id, "include_installation": include_installation, "exclude_chat_ids": outside}


async def require_visible_memory(db: AsyncSession, user_id: str, memory_id: str) -> MemoryRecord:
    record = await get_memory(memory_id)
    if record is None or record.user_id not in {"", user_id}:
        raise HTTPException(status_code=404, detail="Memory not found")
    if record.chat_id and await db.scalar(select(Chat.id).where(
        Chat.id == record.chat_id, ~Chat.visible_to(user_id),
    )):
        raise HTTPException(status_code=404, detail="Memory not found")
    return record
