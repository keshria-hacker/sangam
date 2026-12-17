"""life_models.py — P39-PERF: the life_data tables, light.

These 1 table(s) were defined in ``backend.life_data``
(8 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.life_data`` re-exports the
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
from .tolerant_types import TolerantFloat as Float  # FIX3-REL
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class LifeEntry(Base):
    __tablename__ = "life_entries"
    __table_args__ = (
        Index("ix_life_entries_user_kind", "user_id", "kind"),
        Index("ix_life_entries_user_due", "user_id", "due_at"),
    )

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(60), default="")
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="")
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
