"""standing_models.py — P40-PERF: the standing tables, light.

These 1 table(s) were defined in ``backend.memory.standing``
(9 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.memory.standing`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from ..tolerant_types import TolerantString as String  # FIX4-REL
from ..tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base
from ..tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from ..tolerant_types import TolerantInteger as Integer  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC)


class StandingAnswer(Base):
    """A standing answer to a fixed question. ``revision`` 0 means
    defined but never refreshed (no answer stored yet)."""

    __tablename__ = "standing_answers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    question: Mapped[str] = mapped_column(Text)
    question_norm: Mapped[str] = mapped_column(Text, index=True)
    answer: Mapped[str] = mapped_column(Text, default="")
    source_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    revision: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
