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

import logging
import re
import uuid
from typing import Any
from urllib.parse import urlencode, urlparse

from .http_client import async_client, capped_response_text
from sqlalchemy import delete, desc, select


# P40-PERF: tables live in the light gotify_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .gotify_models import (  # noqa: F401,E402
    EVENT_TYPES,
    CHANNEL_FAILURE_LIMIT,
    DEFAULT_PRIORITY,
    URGENT_PRIORITY,
    priority_for_event,
    GotifyChannel,
    GotifyDeliveryAttempt,
)

logger = logging.getLogger("sangam.gotify")

# The event types (D-P66-2, extended P3-74 D-P3-74-3 to a per-channel
# matrix grouped by area). Exactly these; anything else is a 422.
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

# A URL in an error string is a leak vector: the Gotify message URL
# carries the token in its query string, and httpx errors embed the
# request URL. Strip any URL from anything stored or logged about a
# delivery attempt (the automation_integrations.py precedent).
_URL_RE = re.compile(r"https?://\S+")


# ---------------------------------------------------------------------------
# Tables (Base.metadata.create_all — the automation_integrations precedent)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_server_url(server_url: str | None) -> str | None:
    """Return an error message or None when the server URL is valid."""
    url = (server_url or "").strip()
    if not url:
        return ("Add your Gotify server address first, then "
                "save again.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return ("That server address must start with http:// "
                "or https://. Check it and save again.")
    if not parsed.netloc:
        return ("That server address is missing the server "
                "name. Check it and save again.")
    if parsed.username or parsed.password:
        return ("That server address has a password inside "
                "it. Paste the address without a password, "
                "then save again.")
    return None


def validate_events(events: Any) -> str | None:
    """Return an error message or None when the toggles payload is valid."""
    if events is None:
        return None
    if not isinstance(events, dict):
        return ("Those notification choices could not be "
                "read. Choose them again, then save.")
    for key, value in events.items():
        if key not in EVENT_TYPES:
            return ("One of those notification choices is "
                    "not available here. Choose from the "
                    "list shown, then save again.")
        if not isinstance(value, bool):
            return ("Each notification choice must be on "
                    "or off. Choose again, then save.")
    return None


def event_type_for_kind(kind: str | None) -> str | None:
    """Map an in-app notification kind to a Gotify event type (None: no delivery)."""
    return KIND_TO_EVENT.get(kind or "")


def validate_priority_overrides(raw: Any) -> dict[str, int]:
    """Validate a per-event priority map; raises ValueError honestly."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(
            "Those importance choices could not be read. "
            "Choose them again, then save.")
    out: dict[str, int] = {}
    for key, value in raw.items():
        if key not in EVENT_TYPES:
            raise ValueError(
                "One of those importance choices is not "
                "available here. Choose from the list "
                "shown, then save again.")
        if not isinstance(value, int) or isinstance(value, bool) \
                or not 0 <= value <= 10:
            raise ValueError(
                "Each importance level must be a whole "
                "number from 0 to 10. Choose again, "
                "then save.")
        out[key] = value
    return out


_DELIVERY_FALLBACK = (
    "That notification could not be sent. Check this "
    "channel's settings, then send a test again.")


def plain_delivery_error(text: str | None,
                         http_status: int | None = None) -> str | None:
    """P51B127-A: one plain sentence for a delivery failure.

    Stored/shown errors used to be the raw transport text
    (``ConnectError: ... /home/... token=...``, ``HTTP 401``)
    with only URLs stripped — jargon, paths and non-URL
    secrets rode into the delivery log and the test reply.
    An authored plain sentence is preserved; anything else
    becomes a plain sentence naming the likely fix. Legacy
    stored rows are plainified on read the same way."""
    if not text and http_status is None:
        return None
    if text:
        from .contracts import plain_failure_message  # noqa: PLC0415

        authored = plain_failure_message(text, "")
        if authored:
            return authored
    if http_status is not None and not (200 <= http_status < 300):
        if http_status in (401, 403):
            return ("The other service refused this "
                    "notification. Check the saved key or "
                    "password for this channel, then send "
                    "a test again.")
        if http_status == 404:
            return ("The other service could not find that "
                    "address. Check this channel's address, "
                    "then send a test again.")
        if http_status == 429:
            return ("The other service is asking Sangam to "
                    "slow down. Wait a few minutes, then "
                    "send a test again.")
        if http_status >= 500:
            return ("The other service had a problem, so "
                    "this notification was not sent. Try "
                    "again later.")
        return _DELIVERY_FALLBACK
    return _DELIVERY_FALLBACK


def plain_transport_error(exc: BaseException) -> str:
    """Plain sentence for a send failure; raw text never rides.

    Only the exception kind is read (timeout / connection /
    certificate / sign-in), never its message, which can
    carry the address, a path or a secret."""
    name = type(exc).__name__.lower()
    if "timeout" in name:
        return ("The other service did not answer in time, "
                "so this notification was not sent. Check "
                "the address, then send a test again.")
    if "ssl" in name or "certificate" in name:
        return ("Sangam could not make a safe connection "
                "to the other service, so this notification "
                "was not sent. Check the address, then send "
                "a test again.")
    if "auth" in name:
        return ("The other service refused the saved "
                "sign-in for this channel. Check it, then "
                "send a test again.")
    if "recipient" in name or "sender" in name:
        return ("The mail server refused that address, so "
                "this notification was not sent. Check the "
                "email addresses, then send a test again.")
    if "connect" in name or "gaierror" in name or "dns" in name:
        return ("Sangam could not reach the other service, "
                "so this notification was not sent. Check "
                "the address and that the service is "
                "running, then send a test again.")
    return _DELIVERY_FALLBACK


def _sanitise_error(text: str | None) -> str | None:
    """Plain stored/shown delivery error (see above)."""
    return plain_delivery_error(text)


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
    async with async_client(timeout=GOTIFY_TIMEOUT_SECONDS) as client, \
            client.stream("POST", url, json=json_body) as response:
        return (response.status_code,
                await capped_response_text(response))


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
    on a 2xx response, otherwise one plain sentence naming
    the likely fix (P51B127-A; raw transport text never
    rides). Never raises — a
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
        return None, plain_transport_error(exc)
    if 200 <= http_status < 300:
        return http_status, None
    return http_status, plain_delivery_error(
        None, http_status=http_status)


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
        error_summary=plain_delivery_error(error_summary),
    )
    db.add(attempt)
    await db.flush()
    # FIX9-SPEED: bulk delete over a subquery — the stale id list
    # was unbounded (a journal far past retention could exceed
    # SQLite's variable limit in the IN list).
    stale = (
        select(GotifyDeliveryAttempt.id)
        .where(GotifyDeliveryAttempt.user_id == user_id)
        .order_by(desc(GotifyDeliveryAttempt.attempted_at),
                  desc(GotifyDeliveryAttempt.id))
        .offset(DELIVERY_RETENTION)
    )
    await db.execute(delete(GotifyDeliveryAttempt).where(
        GotifyDeliveryAttempt.id.in_(stale)))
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
                error_summary=(
                    "The saved Gotify key could not be read. "
                    "Paste the key again in Settings, then "
                    "send a test."),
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
        # Legacy rows stored raw transport text; plain on read.
        "error_summary": plain_delivery_error(
            attempt.error_summary, http_status=attempt.http_status
            if attempt.status == "failed" else None),
        "attempted_at": (attempt.attempted_at.isoformat() if attempt.attempted_at else None),
    }
