"""notify_models.py — P40-PERF: the notify_channels tables, light.

These 2 table(s) were defined in ``backend.notify_channels``
(26 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.notify_channels`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import LargeBinary
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .gotify_models import CHANNEL_FAILURE_LIMIT, EVENT_TYPES
from .provider_keys import mask_key
from .security import decrypt_field, encrypt_field


class NotifyChannel(Base):
    """One user's configuration for one external channel."""

    __tablename__ = "notify_channels"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    channel: Mapped[str] = mapped_column(Text, primary_key=True)
    # Non-secret destination: telegram chat id / email recipient.
    target: Mapped[str] = mapped_column(Text, default="")
    secret_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    # Non-secret per-channel config (telegram api_base; email host/port/from).
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    events_json: Mapped[str] = mapped_column(Text, default="{}")
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    auto_disabled: Mapped[bool] = mapped_column(default=False)
    disabled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )

    def set_secret(self, secret: str) -> None:
        self.secret_encrypted = encrypt_field(secret)

    def get_secret(self) -> str:
        if not self.secret_encrypted:
            return ""
        return decrypt_field(self.secret_encrypted)

    def secret_masked(self) -> str:
        try:
            return mask_key(self.get_secret())
        except Exception:  # noqa: BLE001 — undecryptable secret masks as a stub
            return "···"

    @property
    def config(self) -> dict:
        try:
            value = json.loads(self.config_json or "{}")
        except (ValueError, TypeError, RecursionError):
            return {}
        return value if isinstance(value, dict) else {}

    def events_out(self) -> dict[str, bool]:
        try:
            stored = json.loads(self.events_json or "{}")
        except (ValueError, TypeError, RecursionError):
            stored = {}
        if not isinstance(stored, dict):
            stored = {}
        return {event: bool(stored.get(event, False)) for event in EVENT_TYPES}

    def toggle_for(self, event_type: str) -> bool:
        return self.events_out().get(event_type, False)

    def set_events(self, events: dict[str, bool]) -> None:
        merged = self.events_out()
        for event, value in events.items():
            if event in EVENT_TYPES:
                merged[event] = bool(value)
        self.events_json = json.dumps(merged)

    def note_delivery_outcome(self, ok: bool) -> None:
        """3 failures in a row auto-disables; any success re-enables."""
        if ok:
            self.consecutive_failures = 0
            self.auto_disabled = False
            self.disabled_reason = None
            return
        self.consecutive_failures = (self.consecutive_failures or 0) + 1
        if self.consecutive_failures >= CHANNEL_FAILURE_LIMIT:
            self.auto_disabled = True
            self.disabled_reason = (
                f"Auto-disabled after {self.consecutive_failures} failed "
                "deliveries in a row. Fix the channel, then save settings "
                "or send a successful test to re-enable it."
            )


class NotifyDeliveryAttempt(Base):
    """One delivery attempt on one channel. No secret, no webhook URL."""

    __tablename__ = "notify_delivery_attempts"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    channel: Mapped[str] = mapped_column(Text, index=True)
    event_type: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(Text, default="failed")  # sent | failed
    http_status: Mapped[int | None] = mapped_column(nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
