"""quick_note_models.py — P40-PERF: the quick_notes tables, light.

These 1 table(s) were defined in ``backend.quick_notes``
(5 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.quick_notes`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import Index
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class QuickNote(Base):
    __tablename__ = "quick_notes"
    __table_args__ = (Index("ix_quick_notes_user_updated", "user_id", "updated_at"),)

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    share_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    share_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # SB-08: the shared page serves this snapshot taken at share
    # time, never the live note — later edits stay private until
    # the owner shares again.
    share_snapshot_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    share_snapshot_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
