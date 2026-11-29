"""Visibility shared by saved-memory reads and individual operations."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..memory import MemoryRecord, get_memory
from ..models import Chat
from .common import visible_chat_scope


async def visible_memory_filters(db: AsyncSession, user_id: str, *, include_installation: bool = True) -> dict:
    outside = set(await db.scalars(select(Chat.id).where(~visible_chat_scope(user_id))))
    return {"user_id": user_id, "include_installation": include_installation, "exclude_chat_ids": outside}


async def require_visible_memory(db: AsyncSession, user_id: str, memory_id: str) -> MemoryRecord:
    record = await get_memory(memory_id)
    if record is None or record.user_id not in {"", user_id}:
        raise HTTPException(status_code=404, detail="Memory not found")
    if record.chat_id and await db.scalar(select(Chat.id).where(
        Chat.id == record.chat_id, ~visible_chat_scope(user_id),
    )):
        raise HTTPException(status_code=404, detail="Memory not found")
    return record
