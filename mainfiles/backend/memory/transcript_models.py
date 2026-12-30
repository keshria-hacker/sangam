"""transcript_models.py — P40-PERF: the transcripts tables, light.

These 1 table(s) were defined in ``backend.memory.transcripts``
(2 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.memory.transcripts`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from ..tolerant_types import TolerantString as String  # FIX4-REL
from ..tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base
from ..tolerant_types import TolerantDateTime as DateTime  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC)


class MemoryTranscript(Base):
    """One verbatim chat message, full text, newest-first listing."""
    __tablename__ = "memory_transcripts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    chat_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))  # "user" | "assistant"
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
