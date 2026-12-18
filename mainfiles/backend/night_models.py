"""night_models.py — P48-NIGHT: overnight queue + morning report tables, light.

One ``night_items`` row per task the user explicitly queued for the
night (REQ-I-06 pin/queue, REQ-I-01/02 envelope+caps, REQ-I-16
morning report): a deterministic no-AI task (briefing / backup /
chat message) or an agent task inside an explicit per-item budget
cap. One ``night_reports`` row per user per night: the morning
summary Sangam tells him about. The engine in ``backend.night`` owns
queueing rules, caps, the exactly-once claim, execution (through the
existing automation executor) and report composition; this module
only holds the tables so registration at startup stays cheap (the
telling_models precedent).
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
    return uuid.uuid4().hex[:16]


def _now() -> datetime:
    # Naive UTC, the house convention for stored instants.
    return datetime.now(UTC).replace(tzinfo=None)


class NightItem(Base):
    """One queued night task.

    Status flow: ``queued`` → ``running`` (exactly-once conditional
    claim) → ``done`` / ``failed`` / ``needs_you``. ``cancelled`` is
    the user's own stop before it starts; ``interrupted`` is a run
    whose process died — never silently re-run, because re-running
    could spend twice. ``budget_usd_cap`` is the explicit ceiling
    the user approved for an agent item (0 for deterministic kinds,
    which make no model call); it is a cap checked before the model
    call by the automation executor, not a claim about actual spend.
    """

    __tablename__ = "night_items"
    __table_args__ = (
        Index("ix_night_items_user_status", "user_id", "status"),
        Index("ix_night_items_user_night", "user_id", "night_date"),
        Index("ix_night_items_due", "status", "run_after"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    # agent | briefing | backup | chat
    kind: Mapped[str] = mapped_column(String(16), default="agent", index=True)
    title: Mapped[str] = mapped_column(String(200))
    # Agent task text, or the chat message to deliver. Empty for the
    # deterministic briefing/backup kinds.
    task: Mapped[str] = mapped_column(Text, default="")
    # Optional provider::model id for agent items; empty = default.
    model: Mapped[str] = mapped_column(String(200), default="")
    budget_usd_cap: Mapped[float] = mapped_column(Float, default=0.0)
    # queued | running | done | failed | needs_you | cancelled | interrupted
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    # Local evening date this item belongs to (YYYY-MM-DD in the
    # telling timezone); the morning report groups by it.
    night_date: Mapped[str] = mapped_column(String(10), index=True)
    # Earliest start (naive UTC). Default: tonight's quiet-hours
    # start; an explicit user time is honoured as given.
    run_after: Mapped[datetime] = mapped_column(DateTime, default=_now)
    run_after_explicit: Mapped[bool] = mapped_column(Boolean, default=False)
    # Optional idempotency key (owner-prefixed by the engine): queueing
    # the same key twice returns the first item instead of a duplicate.
    dedupe_key: Mapped[str | None] = mapped_column(
        String(200), nullable=True, unique=True, index=True)
    # The one-shot automation row that executed this item (run history
    # + budget gate + notifications live there, not duplicated here).
    automation_id: Mapped[str] = mapped_column(String(32), default="")
    claim_token: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    model_invoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now)


class NightReport(Base):
    """The morning report for one night: done / failed / needs-you,
    regenerated from the items (never hand-edited), told through the
    telling queue once quiet hours end."""

    __tablename__ = "night_reports"
    __table_args__ = (
        Index("ix_night_reports_user_night", "user_id", "night_date",
              unique=True),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    night_date: Mapped[str] = mapped_column(String(10), index=True)
    summary_json: Mapped[str] = mapped_column(Text, default="{}")
    told_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now)
