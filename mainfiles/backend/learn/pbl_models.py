"""pbl_models.py — P40-PERF: the pbl tables, light.

These 1 table(s) were defined in ``backend.learn.pbl``
(15 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.learn.pbl`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from ..tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


class PBLSession(Base):
    """One project-based learning session, owned by one account.

    ``milestones_json`` is the milestone list:
    ``[{id, title, check, status, submission, tutor_note}]`` — the
    whole session is one row because a PBL session is small (≤5
    milestones) and is always read and written as a unit.
    """

    __tablename__ = "pbl_sessions"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    topic: Mapped[str] = mapped_column(Text, default="")
    goal: Mapped[str] = mapped_column(Text, default="")
    deliverables_json: Mapped[str] = mapped_column(Text, default="[]")
    milestones_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )
