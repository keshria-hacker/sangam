"""
api_routes/memory_routes.py — long-term memory management API.

Sangam-native: typed memories (episodic/semantic/procedural) with
importance-ranked recall, user-curated via these endpoints.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Literal

from fastapi import Depends, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..auth import get_current_user
from ..database import get_db
from ..memory import (
    MemoryKind,
    MemoryRecord,
    consolidate,
    delete_memory,
    list_memories,
    memory_stats,
    recall,
    save_memory,
)
from ..memory.store import memory_export_pages, update_memory
from .common import router
from .memory_access import require_visible_memory, visible_memory_filters


class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    kind: Literal["episodic", "semantic", "procedural"] = "semantic"
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    room: str = Field(default="default", max_length=64)
    drawer: str = Field(default="general", max_length=64)


class MemoryOut(BaseModel):
    id: str
    content: str
    kind: str
    importance: float
    chat_id: str = ""
    access_count: int = 0
    created_at: str = ""
    score: float | None = None
    room: str = "default"
    drawer: str = "general"

    @classmethod
    def from_record(cls, record: MemoryRecord, with_score: bool = False) -> "MemoryOut":
        return cls(
            id=record.id,
            content=record.content,
            kind=record.kind.value,
            importance=round(record.importance, 3),
            chat_id=record.chat_id,
            access_count=record.access_count,
            created_at=record.created_at.isoformat(),
            score=round(record.score, 4) if with_score else None,
            room=record.room,
            drawer=record.drawer,
        )


@router.get("/memory", response_model=list[MemoryOut])
async def search_memories(
    q: str = "",
    kind: Literal["episodic", "semantic", "procedural"] | None = None,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Search memories (q) or list recent ones. Ranked best-first on search."""
    limit = min(max(1, limit), 100)
    kinds = [MemoryKind(kind)] if kind else None
    scope = await visible_memory_filters(db, user.id)
    if q.strip():
        records = await recall(q, top_k=limit, kinds=kinds, touch=False, **scope)
        return [MemoryOut.from_record(r, with_score=True) for r in records]
    records = await list_memories(kind=MemoryKind(kind) if kind else None, limit=limit, **scope)
    return [MemoryOut.from_record(r) for r in records]


@router.post("/memory", response_model=MemoryOut, status_code=201)
async def create_memory(payload: MemoryIn, user=Depends(get_current_user)):
    """Explicitly save a memory (the user telling Sangam to remember)."""
    record = await save_memory(
        payload.content,
        user_id=user.id,
        kind=MemoryKind(payload.kind),
        importance=payload.importance if payload.importance is not None else 0.9,
        room=payload.room,
        drawer=payload.drawer,
    )
    if record is None:
        raise HTTPException(status_code=500, detail="Could not save memory")
    return MemoryOut.from_record(record)


def _memory_export_row(record: MemoryRecord) -> dict:
    return {
        "id": record.id,
        "content": record.content,
        "kind": record.kind.value,
        "importance": round(record.importance, 3),
        "room": record.room,
        "drawer": record.drawer,
        "chat_id": record.chat_id,
        "access_count": record.access_count,
        "created_at": record.created_at.isoformat(),
    }


def _stream_memory_export(pages: Iterator[list[MemoryRecord]]) -> Iterator[bytes]:
    yield b"["
    sep = b""
    for page in pages:
        if page:
            payload = ",".join(json.dumps(_memory_export_row(record), ensure_ascii=False) for record in page)
            yield sep + payload.encode("utf-8")
            sep = b","
    yield b"]"


@router.get("/memory/export")
async def export_memories(
    kind: Literal["episodic", "semantic", "procedural"] | None = None,
    all_records: bool = Query(default=False, alias="all"),
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """Return a bounded export by default and stream the visible inventory on request."""
    scope = await visible_memory_filters(db, user.id)
    memory_kind = MemoryKind(kind) if kind else None
    headers = {
        "Content-Disposition": "attachment; filename=sangam-memories.json",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    try:
        if all_records:
            pages = await run_in_threadpool(memory_export_pages, memory_kind, **scope)
            return StreamingResponse(_stream_memory_export(pages), media_type="application/json", headers=headers)
        records = await list_memories(kind=memory_kind, limit=200, strict=True, **scope)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Saved memories are temporarily unavailable.") from exc
    return JSONResponse(content=[_memory_export_row(record) for record in records], headers=headers)


class MemoryForgetIn(BaseModel):
    kind: Literal["episodic", "semantic", "procedural"] | None = None
    room: str | None = Field(default=None, max_length=64)
    older_than_days: int | None = Field(default=None, ge=1)
    confirm: bool = False


@router.post("/memory/forget")
async def forget_memories(payload: MemoryForgetIn, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Bulk forget by filter. Two guards against accidents: at least
    one filter must be given (no wipe-all), and ``confirm: true`` is
    required. Returns the deleted count and ids."""
    from datetime import datetime, timedelta, timezone

    if not payload.confirm:
        raise HTTPException(status_code=422, detail="confirm must be true to bulk-forget memories")
    if payload.kind is None and payload.room is None and payload.older_than_days is None:
        raise HTTPException(status_code=422, detail="At least one filter (kind, room, older_than_days) is required")
    cutoff = None
    if payload.older_than_days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=payload.older_than_days)
    scope = await visible_memory_filters(db, user.id)
    records = await list_memories(kind=MemoryKind(payload.kind) if payload.kind else None, limit=200, **scope)
    deleted: list[str] = []
    for r in records:
        if payload.room is not None and (r.room or "default") != payload.room:
            continue
        if cutoff is not None:
            created = r.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if created >= cutoff:
                continue
        if await delete_memory(r.id):
            deleted.append(r.id)
    return {"deleted": len(deleted), "ids": deleted}


@router.get("/memory/stats")
async def get_memory_stats(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Totals by kind for the settings UI."""
    return await memory_stats(**await visible_memory_filters(db, user.id))


@router.delete("/memory/{memory_id}")
async def remove_memory(memory_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Forget one memory by id."""
    await require_visible_memory(db, user.id, memory_id)
    if not await delete_memory(memory_id):
        raise HTTPException(status_code=500, detail="Could not delete memory")
    return {"deleted": memory_id}


@router.post("/memory/consolidate")
async def run_consolidation(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Decay stale memories and prune dead ones. Safe to run on a schedule."""
    return await consolidate(**await visible_memory_filters(db, user.id))


class MemoryMoveIn(BaseModel):
    room: str = Field(min_length=1, max_length=64)
    drawer: str = Field(min_length=1, max_length=64)


@router.get("/memory/rooms")
async def get_memory_rooms(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Get the rooms/drawers hierarchy with memory counts.

    Returns: {rooms: [{name, drawers: [{name, count}], total}]}
    """
    records = await list_memories(limit=200, **await visible_memory_filters(db, user.id))
    rooms: dict[str, dict[str, int]] = {}
    for r in records:
        room = r.room or "default"
        drawer = r.drawer or "general"
        if room not in rooms:
            rooms[room] = {}
        rooms[room][drawer] = rooms[room].get(drawer, 0) + 1

    result = []
    for room_name in sorted(rooms.keys()):
        drawers = [
            {"name": d, "count": c}
            for d, c in sorted(rooms[room_name].items())
        ]
        result.append({
            "name": room_name,
            "drawers": drawers,
            "total": sum(rooms[room_name].values()),
        })
    return {"rooms": result}


@router.get("/memory/rooms/{room}/{drawer}")
async def get_drawer_memories(room: str, drawer: str, limit: int = 50,
                              db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """List memories in a specific room/drawer."""
    records = await list_memories(limit=200, **await visible_memory_filters(db, user.id))
    filtered = [r for r in records if (r.room or "default") == room and (r.drawer or "general") == drawer]
    filtered = filtered[: min(max(1, limit), 200)]
    return [MemoryOut.from_record(r) for r in filtered]


@router.put("/memory/{memory_id}/move")
async def move_memory(memory_id: str, payload: MemoryMoveIn,
                      db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Move a memory to a different room/drawer."""
    await require_visible_memory(db, user.id, memory_id)
    updated = await update_memory(memory_id, room=payload.room, drawer=payload.drawer)
    if not updated:
        raise HTTPException(status_code=500, detail="Could not move memory")
    return MemoryOut.from_record(updated)
