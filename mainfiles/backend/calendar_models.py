"""calendar_models.py — P41-PERF: the calendar_events tables, light.

These 2 table(s) were defined in ``backend.calendar_events``
(48 KB), so table registration at startup compiled and executed
that whole module before the app could answer — and the lifespan
imported it again for its scheduler/reconcile work. The tables now
live here (the P38/P39/P40-PERF precedent); ``backend.calendar_events``
re-exports the identical classes, so existing importers are
unchanged, and the heavy module loads in the deferred-startup
background task / on first use instead of before first paint.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey, Index, LargeBinary, UniqueConstraint
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


class CalendarEvent(Base):
    __tablename__ = "calendar_events"
    __table_args__ = (
        UniqueConstraint("user_id", "external_uid",
                         name="uq_calendar_events_user_external_uid"),
        Index("ix_calendar_events_user_starts", "user_id", "starts_at"),
    )

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[str] = mapped_column(String(200), default="")
    # Naive UTC instants (house convention) + the wall-clock zone.
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime] = mapped_column(DateTime)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    color: Mapped[str] = mapped_column(String(16), default="")
    recurrence_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    reminder_minutes_json: Mapped[str] = mapped_column(Text, default="[]")
    source: Mapped[str] = mapped_column(String(16), default="manual")
    external_uid: Mapped[str | None] = mapped_column(String(200), nullable=True)
    subscription_id: Mapped[str | None] = mapped_column(
        ForeignKey("calendar_subscriptions.id", ondelete="CASCADE"),
        nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None),
        onupdate=lambda: datetime.now(UTC).replace(tzinfo=None))


class CalendarSubscription(Base):
    __tablename__ = "calendar_subscriptions"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    # Private iCal links carry a secret in the path/query: encrypted at
    # rest, never returned (only the host is shown).
    url_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    url_host: Mapped[str] = mapped_column(String(200), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None),
        onupdate=lambda: datetime.now(UTC).replace(tzinfo=None))

    def url(self) -> str:
        from .security import decrypt_field  # noqa: PLC0415 — call-time: keeps this module light

        return decrypt_field(self.url_encrypted)
