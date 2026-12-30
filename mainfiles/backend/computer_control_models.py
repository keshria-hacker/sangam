"""computer_control_models.py — RAA-F computer controller tables, light.

Three tables, kept light for startup registration (the
folder_grant_models precedent):

- ``computer_control_state``: one row per account. No row = born
  OFF. ``enabled`` only ever turns on by the owner's deliberate
  Settings action; ``session_expires_at`` is the expiring
  per-session approval scope; ``generation`` bumps on every stop
  so queued actions and pending approvals from before the stop
  can never run after it.
- ``computer_control_pending``: one per-action approval waiting
  for the owner. Stores a hash of the exact action (the agent
  must retry with identical arguments) plus a plain summary for
  the owner to read. Typed text is never stored whole — only a
  bounded preview in the summary, deleted with the row.
- ``computer_control_audit``: every action Sangam attempted,
  refused, asked about or did. No typed text, no screenshot
  bytes — action, plain summary, decision and outcome only.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantBoolean, TolerantInteger
from .tolerant_types import TolerantDateTime as DateTime
from .tolerant_types import TolerantString as String
from .tolerant_types import TolerantText as Text


class _ControlEnabled(TolerantBoolean):
    """Only an explicit true value can enable control in a restored store."""
    cache_ok = True

    def result_processor(self, dialect, coltype):
        def process(value):
            return value == 1 or value == "1"

        return process


def _new_id() -> str:
    return uuid.uuid4().hex[:16]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class ComputerControlState(Base):
    __tablename__ = "computer_control_state"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(_ControlEnabled, default=False)
    # "per_action" (ask before every click/type) or "per_session"
    # (owner grants an expiring scope; floor actions still ask).
    approval_mode: Mapped[str] = mapped_column(
        String(16), default="per_action")
    session_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True)
    session_granted_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True)
    generation: Mapped[int] = mapped_column(TolerantInteger, default=0)
    steps_since_approval: Mapped[int] = mapped_column(
        TolerantInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now)


class ComputerControlPending(Base):
    __tablename__ = "computer_control_pending"
    __table_args__ = (
        Index("ix_cc_pending_user_status", "user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True,
                                    default=_new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(32))
    action_hash: Mapped[str] = mapped_column(String(64))
    summary: Mapped[str] = mapped_column(Text, default="")
    floor_kind: Mapped[str] = mapped_column(String(16), default="")
    generation: Mapped[int] = mapped_column(TolerantInteger, default=0)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True)


class ComputerControlAudit(Base):
    __tablename__ = "computer_control_audit"
    __table_args__ = (
        Index("ix_cc_audit_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True,
                                    default=_new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(Text, default="")
    decision: Mapped[str] = mapped_column(String(32), default="")
    outcome: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
