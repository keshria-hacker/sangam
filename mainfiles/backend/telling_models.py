"""telling_models.py — P47-TELLING: the proactive telling queue table, light.

One row per thing Sangam decided is worth telling the user about
(REQ-C-V5 / REQ-I-16): a job that finished or failed, an approval
waiting, a reminder due, a calendar event soon, an automation result,
a budget warning. The engine in ``backend.telling`` owns importance,
quiet hours, dedupe, acknowledgement and the one re-tell; this module
only holds the table so registration at startup stays cheap (the
notify_models / P40-PERF precedent).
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
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:16]


def _now() -> datetime:
    # Naive UTC, the house convention for stored instants.
    return datetime.now(UTC).replace(tzinfo=None)


class TellingEvent(Base):
    """One queued telling. ``dedupe_key`` is unique per user in
    practice (the engine prefixes the owner), so the same job /
    reminder / approval can never be told twice, and an acknowledged
    event is never re-created by a later scan."""

    __tablename__ = "telling_events"
    __table_args__ = (
        Index("ix_telling_events_user_status", "user_id", "status"),
        Index("ix_telling_events_user_deliver", "user_id", "deliver_after"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    # job | approval | reminder | calendar | automation | budget
    source: Mapped[str] = mapped_column(String(16), index=True)
    # info | needs-you | urgent
    importance: Mapped[str] = mapped_column(String(16), default="info", index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    # Where "Open" goes in the app (a surface id, never a raw URL from
    # a producer): chat | work | calendar | life | settings | approvals
    surface: Mapped[str] = mapped_column(String(32), default="")
    # pending | acknowledged
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    # Quiet hours hold info/needs-you until this instant; urgent is
    # deliverable at once. Naive UTC.
    deliver_after: Mapped[datetime] = mapped_column(DateTime, default=_now)
    repeat_count: Mapped[int] = mapped_column(Integer, default=1)
    shown_count: Mapped[int] = mapped_column(Integer, default=0)
    spoken: Mapped[bool] = mapped_column(Boolean, default=False)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # strip | digest | tool | resolved | settings — how it was closed.
    ack_via: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now)
