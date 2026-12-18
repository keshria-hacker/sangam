"""gotify_models.py — P40-PERF: the gotify tables, light.

These 2 table(s) were defined in ``backend.gotify``
(23 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.gotify`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import LargeBinary
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .provider_keys import mask_key
from .security import decrypt_field, encrypt_field

EVENT_TYPES = (
    "run_finished", "run_failed", "agent_needs_input",
    "backup_succeeded", "backup_failed",
    "scheduled_task_done", "system_alert", "calendar_reminder",
)


CHANNEL_FAILURE_LIMIT = 3


DEFAULT_PRIORITY = 5


URGENT_PRIORITY = 8


def priority_for_event(event_type: str) -> int:
    """Failed runs and attention events are urgent; the rest are normal."""
    return (
        URGENT_PRIORITY
        if event_type in ("run_failed", "agent_needs_input", "backup_failed", "system_alert")
        else DEFAULT_PRIORITY
    )


class GotifyChannel(Base):
    """One user's Gotify channel configuration (owner-scoped, one row).

    ``token_encrypted`` holds the application token encrypted with the
    ProviderKey Fernet pattern — never plaintext. Toggles default OFF:
    configuring a server + token alone sends nothing; the user toggles
    each event type on explicitly (D-P66-1).
    """

    __tablename__ = "gotify_channels"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    server_url: Mapped[str] = mapped_column(Text)
    token_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    notify_run_finished: Mapped[bool] = mapped_column(default=False)
    notify_run_failed: Mapped[bool] = mapped_column(default=False)
    notify_agent_needs_input: Mapped[bool] = mapped_column(default=False)
    notify_scheduled_task_done: Mapped[bool] = mapped_column(default=False)
    notify_backup_succeeded: Mapped[bool] = mapped_column(default=False)
    notify_backup_failed: Mapped[bool] = mapped_column(default=False)
    notify_system_alert: Mapped[bool] = mapped_column(default=False)
    # P3-74 failure hygiene (D-P3-74-4).
    # P8-CHAT-2 per-event priority override: {"run_failed": 9, ...}
    # values 0-10 (Gotify scale); absent event = priority_for_event.
    priority_overrides_json: Mapped[str] = mapped_column(Text, default="{}")
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    auto_disabled: Mapped[bool] = mapped_column(default=False)
    disabled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )

    def set_token(self, token: str) -> None:
        """Store the application token encrypted."""
        self.token_encrypted = encrypt_field(token)

    def get_token(self) -> str:
        """Decrypt the stored token (empty when none is set).

        Raises EncryptionError when the stored bytes cannot be
        decrypted — the caller treats that as a failed delivery, never
        logs the value.
        """
        if not self.token_encrypted:
            return ""
        return decrypt_field(self.token_encrypted)

    def token_masked(self) -> str:
        """Masked token for display — the full token never leaves here."""
        try:
            return mask_key(self.get_token())
        except Exception:  # noqa: BLE001 — an undecryptable token masks as a stub
            return "···"

    _TOGGLE_ATTRS = {
        "run_finished": "notify_run_finished",
        "run_failed": "notify_run_failed",
        "agent_needs_input": "notify_agent_needs_input",
        "scheduled_task_done": "notify_scheduled_task_done",
        "backup_succeeded": "notify_backup_succeeded",
        "backup_failed": "notify_backup_failed",
        "system_alert": "notify_system_alert",
    }

    def priority_for(self, event_type: str) -> int:
        """Per-event override when set, else the default priority."""
        try:
            overrides = json.loads(self.priority_overrides_json or "{}")
        except (ValueError, TypeError, RecursionError):
            overrides = {}
        value = overrides.get(event_type) if isinstance(overrides, dict) else None
        if isinstance(value, int) and not isinstance(value, bool) \
                and 0 <= value <= 10:
            return value
        return priority_for_event(event_type)

    def toggle_for(self, event_type: str) -> bool:
        """Whether ``event_type`` is toggled on for this channel."""
        attr = self._TOGGLE_ATTRS.get(event_type)
        return bool(getattr(self, attr)) if attr else False

    def set_toggle(self, event_type: str, value: bool) -> None:
        """Set one event toggle; raises KeyError for unknown types."""
        attr = self._TOGGLE_ATTRS.get(event_type)
        if attr is None:
            raise KeyError(event_type)
        setattr(self, attr, bool(value))

    def events_out(self) -> dict[str, bool]:
        """The toggles as a plain dict for API responses."""
        return {event: self.toggle_for(event) for event in EVENT_TYPES}

    def note_delivery_outcome(self, ok: bool) -> None:
        """Failure hygiene (P3-74 D-P3-74-4): 3 failures in a row
        auto-disables the channel; any success resets and re-enables."""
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


class GotifyDeliveryAttempt(Base):
    """One Gotify delivery attempt for one user.

    ``event_type`` is one of the four event types, or ``"test"`` for a
    test-action attempt. ``error_summary`` is sanitised (URLs stripped,
    500 chars) — it must never carry the token or the server URL with
    its token query. No token and no server URL are stored here.
    """

    __tablename__ = "gotify_delivery_attempts"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    event_type: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[int] = mapped_column(default=DEFAULT_PRIORITY)
    status: Mapped[str] = mapped_column(Text, default="failed")  # sent | failed
    http_status: Mapped[int | None] = mapped_column(nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempted_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
