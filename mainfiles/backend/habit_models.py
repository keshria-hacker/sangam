"""habit_models.py — P37-PERF: the Habit/HabitCheckin tables, light.

These two tables were defined in ``backend.everyday`` (348 KB of
deterministic everyday tools), so table registration at startup
(``backend.api`` + ``database._register_models``) compiled and
executed that whole module before the app could answer — even
though its only route module is lazy and its tools are call-time
imports. The tables now live here (the goal_models/media_store
precedent); ``backend.everyday`` re-exports the identical classes,
so existing importers and patch points are unchanged, and the
table definitions (names, columns, indexes, defaults) are
byte-for-byte the ones everyday defined.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import Index, UniqueConstraint
from .tolerant_types import TolerantString as String  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantDate as Date  # FIX3-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Habit(Base):
    __tablename__ = "habits"
    __table_args__ = (Index("ix_habits_user", "user_id"),)

    id: Mapped[str] = mapped_column(String(12), primary_key=True,
                                    default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class HabitCheckin(Base):
    __tablename__ = "habit_checkins"
    __table_args__ = (
        UniqueConstraint("habit_id", "day", name="uq_habit_checkin_day"),
        Index("ix_habit_checkins_habit", "habit_id"),
    )

    id: Mapped[str] = mapped_column(String(12), primary_key=True,
                                    default=_new_id)
    habit_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    day: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
