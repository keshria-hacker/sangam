"""gotify.py — opt-in push notifications to the user's own Gotify server (P3-66).

Pattern source: gotify/server (https://github.com/gotify/server) — the
self-hosted push pattern (REST in, per-application tokens). NO gotify code
is reused: this is a small outbound REST client written fresh in Sangam's
own code, speaking Gotify's documented API:
``POST {server}/message?token={token}`` with ``{title, message, priority}``.
No gotify names/branding in Sangam.

Design (D-P66-1–D-P66-5):

* Opt-in, in-app stays default. Nothing is sent until the user configures
  a server URL + application token AND toggles an event type on. The four
  toggles are ``run_finished``, ``run_failed``, ``agent_needs_input``,
  ``scheduled_task_done``; unknown event types are rejected (422) at the
  settings route.
* Token secrecy (D-P66-4): the token is stored encrypted with the
  ProviderKey Fernet pattern (``security.encrypt_field``), masked on every
  read with ``provider_keys.mask_key``, and never written into the
  delivery log, an error message, or a log line. Error strings have URLs
  stripped (a Gotify URL carries the token in its query string).
* Delivery failure never breaks the run or the in-app notification
  (D-P66-3): the hook in ``notifications.record_notification`` calls here
  after the in-app record is flushed, in the CALLER's session and
  transaction — the attempt row commits atomically with the
  notification, and every failure path is swallowed: a failed delivery
  is a ``failed`` attempt row, visible in the delivery log, never an
  exception. A separate session was tried first and dropped: SQLite
  has a single writer, so the hook's own session blocked on the
  caller's open write transaction (30 s busy timeout, then a lost
  attempt row). The POST still happens while the caller's transaction
  is open — bounded at 10 s, only when the channel is configured and
  the event type is toggled on.
* One channel, done well (D-P66-5): no Telegram/Discord/Slack, no server
  inside Sangam, no WebSocket receiving. The REST→WebSocket fan-out
  pattern itself was considered for Sangam's own run-event stream and
  NOT built: the current event plumbing (SSE via ``response_events``)
  was verified to not need a simpler shape — reworking live event
  plumbing is out of scope for this batch.

Tables live in this module on the shared ``Base`` metadata (the
``automation_integrations.py`` / ``quality_loop.py`` precedent), so
``Base.metadata.create_all`` creates them once this module is imported;
the coordinator adds the Alembic revision afterwards.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode, urlparse

from .http_client import async_client
from sqlalchemy import LargeBinary, Text, delete, desc, select
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .provider_keys import mask_key
from .security import decrypt_field, encrypt_field

logger = logging.getLogger("sangam.gotify")

# The event types (D-P66-2, extended P3-74 D-P3-74-3 to a per-channel
# matrix grouped by area). Exactly these; anything else is a 422.
EVENT_TYPES = (
    "run_finished", "run_failed", "agent_needs_input",
    "backup_succeeded", "backup_failed",
    "scheduled_task_done", "system_alert", "calendar_reminder",
)
EVENT_LABELS = {
    "run_finished": "Run finished",
    "run_failed": "Run failed",
    "agent_needs_input": "Agent needs input",
    "backup_succeeded": "Backup succeeded",
    "backup_failed": "Backup failed",
    "scheduled_task_done": "Scheduled task done",
    "system_alert": "System alert",
    "calendar_reminder": "Calendar reminder",
}
EVENT_GROUPS = {
    "runs": ("run_finished", "run_failed", "agent_needs_input"),
    "backups": ("backup_succeeded", "backup_failed"),
    "scheduled_tasks": ("scheduled_task_done", "calendar_reminder"),
    "system": ("system_alert",),
}
# P3-74 D-P3-74-4: a channel is auto-disabled after this many failed
# deliveries in a row; any success (or saving settings) re-enables it.
CHANNEL_FAILURE_LIMIT = 3
# The test action is not an event toggle; its attempts are logged under
# this marker so the delivery log shows the test honestly.
TEST_EVENT_TYPE = "test"

# Notification kind -> Gotify event type. The hook in
# ``notifications.record_notification`` maps the in-app kind through
# this table; kinds not listed here (unknown / future kinds) deliver
# nothing rather than guessing. Automation runs ARE the scheduled tasks,
# so both automation outcomes map to ``scheduled_task_done``; a
# backfilled ``automation_attention`` is an attention event.
KIND_TO_EVENT = {
    "workflow_completed": "run_finished",
    "workflow_failed": "run_failed",
    "workflow_attention": "agent_needs_input",
    "automation_completed": "scheduled_task_done",
    "automation_failed": "scheduled_task_done",
    "automation_changed": "scheduled_task_done",
    "automation_attention": "agent_needs_input",
    "backup_completed": "backup_succeeded",
    "backup_failed": "backup_failed",
    "system_alert": "system_alert",
    "calendar_reminder": "calendar_reminder",
}

# D-P66-5: one honest attempt, 10 s total timeout, no retries.
GOTIFY_TIMEOUT_SECONDS = 10.0
# D-P66-3: last 100 attempts per user; oldest pruned on insert.
DELIVERY_RETENTION = 100
MAX_ERROR_CHARS = 500
DEFAULT_PRIORITY = 5
URGENT_PRIORITY = 8

# A URL in an error string is a leak vector: the Gotify message URL
# carries the token in its query string, and httpx errors embed the
# request URL. Strip any URL from anything stored or logged about a
# delivery attempt (the automation_integrations.py precedent).
_URL_RE = re.compile(r"https?://\S+")


# ---------------------------------------------------------------------------
# Tables (Base.metadata.create_all — the automation_integrations precedent)
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_server_url(server_url: str | None) -> str | None:
    """Return an error message or None when the server URL is valid."""
    url = (server_url or "").strip()
    if not url:
        return "A Gotify server URL is required."
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return "Server URL must start with http:// or https://."
    if not parsed.netloc:
        return "Server URL must include a host."
    if parsed.username or parsed.password:
        return "Server URL must not embed credentials."
    return None


def validate_events(events: Any) -> str | None:
    """Return an error message or None when the toggles payload is valid."""
    if events is None:
        return None
    if not isinstance(events, dict):
        return "Event toggles must be an object keyed by event type."
    for key, value in events.items():
        if key not in EVENT_TYPES:
            return f"Unknown event type: {key}. Use: {', '.join(EVENT_TYPES)}."
        if not isinstance(value, bool):
            return f"Event toggle {key} must be true or false."
    return None


def event_type_for_kind(kind: str | None) -> str | None:
    """Map an in-app notification kind to a Gotify event type (None: no delivery)."""
    return KIND_TO_EVENT.get(kind or "")


def validate_priority_overrides(raw: Any) -> dict[str, int]:
    """Validate a per-event priority map; raises ValueError honestly."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("priority_overrides must be an object.")
    out: dict[str, int] = {}
    for key, value in raw.items():
        if key not in EVENT_TYPES:
            raise ValueError(f"Unknown event type: {key}")
        if not isinstance(value, int) or isinstance(value, bool) \
                or not 0 <= value <= 10:
            raise ValueError(
                f"Priority for {key} must be an integer from 0 to 10.")
        out[key] = value
    return out


def priority_for_event(event_type: str) -> int:
    """Failed runs and attention events are urgent; the rest are normal."""
    return (
        URGENT_PRIORITY
        if event_type in ("run_failed", "agent_needs_input", "backup_failed", "system_alert")
        else DEFAULT_PRIORITY
    )


def _sanitise_error(text: str | None) -> str | None:
    """Strip URLs (a Gotify URL carries the token) and cap length."""
    if not text:
        return None
    return _URL_RE.sub("[redacted-url]", text)[:MAX_ERROR_CHARS] or None


# ---------------------------------------------------------------------------
# Outbound client (fresh Sangam code; no gotify client library)
# ---------------------------------------------------------------------------


def _message_url(server_url: str, token: str) -> str:
    """``{server}/message?token={token}`` — the token lives only here.

    The returned URL is never logged or stored: it carries the token in
    its query string.
    """
    base = server_url.rstrip("/")
    return f"{base}/message?{urlencode({'token': token})}"


async def _http_post_default(url: str, json_body: dict) -> tuple[int, str]:
    """POST JSON with a bounded timeout; returns (status, body text).

    Raises on transport failure (the caller converts that into a
    failed attempt). The URL is never logged here — for Gotify it
    carries the token.
    """
    async with async_client(timeout=GOTIFY_TIMEOUT_SECONDS) as client:
        response = await client.post(url, json=json_body)
        return response.status_code, response.text[:2000]


# Module-level transport so tests can stub it without a live server.
_http_post = _http_post_default


async def send_gotify_message(  # noqa: PLR0913 — one send is destination + token + content + priority + transport; a params object would hide the call
    *,
    server_url: str,
    token: str,
    title: str,
    message: str,
    priority: int = DEFAULT_PRIORITY,
    http_post: Any = None,
) -> tuple[int | None, str | None]:
    """Send one message to a Gotify server.

    Returns ``(http_status, error_summary)``: ``error_summary`` is None
    on a 2xx response, otherwise the real failure reason (``HTTP 401``,
    ``ConnectError: ...``) with URLs stripped. Never raises — a
    transport failure is a ``(None, reason)`` return, never an
    exception, so the caller can record it as a failed attempt.
    """
    post = http_post or _http_post
    try:
        http_status, _body = await post(
            _message_url(server_url, token),
            {"title": title, "message": message, "priority": priority},
        )
    except Exception as exc:  # noqa: BLE001 — transport failure is a failed attempt
        return None, _sanitise_error(f"{type(exc).__name__}: {exc}")
    if 200 <= http_status < 300:
        return http_status, None
    return http_status, f"HTTP {http_status}"


# ---------------------------------------------------------------------------
# Delivery log
# ---------------------------------------------------------------------------


async def _record_attempt(  # noqa: PLR0913 — one attempt row is user + event + content + outcome; a dict would hide the columns
    db: Any,
    *,
    user_id: str,
    event_type: str,
    title: str,
    priority: int,
    status: str,
    http_status: int | None,
    error_summary: str | None,
) -> GotifyDeliveryAttempt:
    """Insert one attempt row and prune past retention; flushes only.

    The caller commits: on the hook path the attempt commits atomically
    with the in-app notification (same transaction — a second session
    would block on SQLite's single-writer lock); on the test-action
    route the route commits after this returns.
    """
    attempt = GotifyDeliveryAttempt(
        id=f"got-{uuid.uuid4().hex[:12]}",
        user_id=user_id,
        event_type=event_type,
        title=title[:200],
        priority=priority,
        status=status,
        http_status=http_status,
        error_summary=error_summary,
    )
    db.add(attempt)
    await db.flush()
    stale = (
        (
            await db.execute(
                select(GotifyDeliveryAttempt.id)
                .where(
                    GotifyDeliveryAttempt.user_id == user_id,
                )
                .order_by(desc(GotifyDeliveryAttempt.attempted_at), desc(GotifyDeliveryAttempt.id))
                .offset(DELIVERY_RETENTION)
            )
        )
        .scalars()
        .all()
    )
    if stale:
        await db.execute(delete(GotifyDeliveryAttempt).where(GotifyDeliveryAttempt.id.in_(stale)))
    return attempt


async def record_delivery_attempt(  # noqa: PLR0913 — same columns as _record_attempt; the public wrapper keeps the signature identical
    db: Any,
    *,
    user_id: str,
    event_type: str,
    title: str,
    priority: int,
    status: str,
    http_status: int | None,
    error_summary: str | None,
) -> GotifyDeliveryAttempt:
    """Public wrapper for ``_record_attempt`` (routes record test attempts).

    Flushes only; the caller commits.
    """
    return await _record_attempt(
        db,
        user_id=user_id,
        event_type=event_type,
        title=title,
        priority=priority,
        status=status,
        http_status=http_status,
        error_summary=error_summary,
    )


# ---------------------------------------------------------------------------
# Delivery (the hook target for notifications.record_notification)
# ---------------------------------------------------------------------------


async def deliver_event(  # noqa: PLR0913 — delivery is identity + event + content + priority + transport; a params object would hide the call
    db: Any,
    *,
    user_id: str,
    event_type: str,
    title: str,
    body: str = "",
    priority: int | None = None,
    http_post: Any = None,
) -> dict | None:
    """Deliver one event to the user's Gotify server, if configured + toggled.

    ``db`` is the caller's session: the channel is read and the attempt
    row is written in the caller's transaction (SQLite has a single
    writer — a second session would block on the caller's open write
    transaction). The caller commits; this only flushes. Returns the
    attempt dict, or None when the channel is unconfigured or the event
    type is toggled off (no attempt is recorded then). Never raises: a
    missing/undecryptable token, a transport failure, or a DB failure
    is a failed attempt row (or a swallowed warning when even the row
    cannot be written), never an exception — the run and the in-app
    notification are untouched (D-P66-3).
    """
    try:
        channel = await db.get(GotifyChannel, user_id)
        if channel is None or not channel.toggle_for(event_type) or channel.auto_disabled:
            return None
        try:
            token = channel.get_token()
        except Exception:  # noqa: BLE001 — undecryptable token is a failed attempt
            channel.note_delivery_outcome(False)
            attempt = await _record_attempt(
                db,
                user_id=user_id,
                event_type=event_type,
                title=title,
                priority=priority if priority is not None else channel.priority_for(event_type),
                status="failed",
                http_status=None,
                error_summary="Stored token could not be decrypted.",
            )
            return attempt_out(attempt)
        if not token:
            return None
        prio = priority if priority is not None else channel.priority_for(event_type)
        http_status, error = await send_gotify_message(
            server_url=channel.server_url,
            token=token,
            title=title,
            message=body,
            priority=prio,
            http_post=http_post,
        )
        channel.note_delivery_outcome(error is None)
        attempt = await _record_attempt(
            db,
            user_id=user_id,
            event_type=event_type,
            title=title,
            priority=prio,
            status="sent" if error is None else "failed",
            http_status=http_status,
            error_summary=error,
        )
        return attempt_out(attempt)
    except Exception:  # noqa: BLE001 — delivery never breaks the caller
        logger.warning("gotify delivery failed for user %s", user_id, exc_info=True)
        return None


async def maybe_deliver_for_notification(  # noqa: PLR0913 — db + identity + kind + content + transport is the hook's full call; a params object would hide it
    db: Any,
    *,
    user_id: str,
    kind: str,
    title: str,
    body: str = "",
    http_post: Any = None,
) -> dict | None:
    """The delivery hook for ``notifications.record_notification``.

    Maps the in-app notification kind to a Gotify event type and
    delivers when configured + toggled. Unknown kinds deliver nothing.
    Never raises.
    """
    event_type = event_type_for_kind(kind)
    if event_type is None:
        return None
    return await deliver_event(
        db,
        user_id=user_id,
        event_type=event_type,
        title=title,
        body=body,
        http_post=http_post,
    )


def attempt_out(attempt: GotifyDeliveryAttempt) -> dict:
    """Serialise an attempt — no token, no server URL, ever."""
    return {
        "id": attempt.id,
        "event_type": attempt.event_type,
        "title": attempt.title,
        "priority": attempt.priority,
        "status": attempt.status,
        "http_status": attempt.http_status,
        "error_summary": attempt.error_summary,
        "attempted_at": (attempt.attempted_at.isoformat() if attempt.attempted_at else None),
    }
