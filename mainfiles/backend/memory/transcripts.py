"""
memory/transcripts.py — Batch 4: verbatim transcript storage (Sangam-native).

Unlike extracted memories (capped at 2000 chars in store.py), a
transcript keeps the FULL message text — no cap. Transcripts are the
verbatim record; extraction reads from them but never replaces them.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession


# P40-PERF: tables live in the light transcript_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .transcript_models import (  # noqa: F401,E402
    MemoryTranscript,
)


def _now() -> datetime:
    return datetime.now(UTC)


def transcript_out(row: MemoryTranscript) -> dict:
    return {
        "id": row.id, "chat_id": row.chat_id, "role": row.role,
        "text": row.text,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def save_transcript(
    db: AsyncSession, user_id: str, chat_id: str, role: str, text: str
) -> MemoryTranscript:
    row = MemoryTranscript(
        id=f"tr-{uuid.uuid4().hex[:12]}", user_id=user_id,
        chat_id=chat_id, role=role, text=text)
    db.add(row)
    await db.flush()
    return row


async def list_transcript_previews(
    db: AsyncSession, user_id: str, chat_id: str = "", limit: int = 50
) -> list[dict]:
    """FIX42-E light list: the screen shows text[:300], but every
    row shipped its uncapped verbatim text whole (50 rows in the
    bench: 1.01 MB). text is the 301-char preview in SQL (+1
    keeps the ellipsis decision exact), text_truncated says when
    it is not the whole message; the detail route returns it
    whole. Storage stays uncapped."""
    stmt = select(
        MemoryTranscript.id, MemoryTranscript.chat_id,
        MemoryTranscript.role,
        func.substr(MemoryTranscript.text, 1, 301).label("text"),
        (func.length(func.coalesce(MemoryTranscript.text, "")) > 300)
        .label("text_truncated"),
        MemoryTranscript.created_at).where(
        MemoryTranscript.user_id == user_id)
    if chat_id:
        stmt = stmt.where(MemoryTranscript.chat_id == chat_id)
    stmt = stmt.order_by(desc(MemoryTranscript.created_at),
                         desc(MemoryTranscript.id))
    stmt = stmt.limit(min(max(1, limit), 200))
    rows = (await db.execute(stmt)).all()
    return [{
        "id": r.id, "chat_id": r.chat_id, "role": r.role,
        "text": r.text or "",
        "text_truncated": bool(r.text_truncated),
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]


async def list_transcripts(
    db: AsyncSession, user_id: str, chat_id: str = "", limit: int = 50
) -> list[MemoryTranscript]:
    stmt = select(MemoryTranscript).where(MemoryTranscript.user_id == user_id)
    if chat_id:
        stmt = stmt.where(MemoryTranscript.chat_id == chat_id)
    stmt = stmt.order_by(desc(MemoryTranscript.created_at), desc(MemoryTranscript.id))
    stmt = stmt.limit(min(max(1, limit), 200))
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows)
