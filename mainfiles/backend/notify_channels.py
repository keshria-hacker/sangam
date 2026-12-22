"""notify_channels.py — multi-channel notifications (Phase F P3-74, #55).

Mechanism adapted from a self-hosted PaaS notification model (per-channel
event selection grouped by area, send-test per channel, auto-disable a
channel after repeated failed deliveries, suppress repeat failure spam);
no upstream code copied, no names/branding in Sangam. Credit:
THIRD_PARTY_NOTICES.md + ADAPTED_CODE_REGISTER.md A106.

Channels: Telegram, Discord, Slack, email, and (P7-17) a self-hosted
topic-push channel (own server + topic, optional access token) — each
on the P3-66 Gotify
model (encrypted secret, per-event toggles OFF by default, test action,
delivery log). This also discharges the #83 second pass (multi-channel
notifications built once, here). Pushover is deliberately not built
(D-P3-74-2). Delivery failure never breaks the in-app notification:
``dispatch_notification`` is called from ``notifications.record_notification``
after the in-app row is flushed, in the caller's session/transaction
(SQLite single-writer — same reasoning as gotify.py), and never raises.

Secrets (bot token / webhook URL / SMTP password) are Fernet-encrypted,
masked on read, never stored in the delivery log or an error string;
URLs are stripped from errors (a webhook URL is itself a credential).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from .http_client import async_client, capped_response_text
from sqlalchemy import delete, desc, select

from .gotify import (
    EVENT_GROUPS,
    EVENT_LABELS,
    EVENT_TYPES,
    TEST_EVENT_TYPE,
    event_type_for_kind,
    validate_events,
)
from .gotify import (
    deliver_event as gotify_deliver_event,
)
from .gotify import plain_delivery_error, plain_transport_error

# P40-PERF: tables live in the light notify_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .notify_models import (  # noqa: F401,E402
    NotifyChannel,
    NotifyDeliveryAttempt,
)

logger = logging.getLogger("sangam.notify_channels")

CHANNELS = ("telegram", "discord", "slack", "email", "ntfy", "webhook")
CHANNEL_LABELS = {
    "telegram": "Telegram",
    "discord": "Discord",
    "slack": "Slack",
    "email": "Email",
    "ntfy": "Topic push (own server)",
    "webhook": "Webhook (your own address)",
}
# What the encrypted secret is, per channel (for honest UI copy).
SECRET_LABELS = {
    "telegram": "Bot token",
    "discord": "Webhook URL",
    "slack": "Webhook URL",
    "email": "SMTP password",
    "ntfy": "Access token (optional)",
    "webhook": "Signing secret (optional)",
}
DELIVERY_RETENTION = 100
MAX_ERROR_CHARS = 500
TIMEOUT_SECONDS = 10.0
TELEGRAM_DEFAULT_API_BASE = "https://api.telegram.org"
# Failure kinds whose repeats are suppressed externally (D-P3-74-4b):
# first failure alerts, repeats for the same source don't spam, an
# intervening success re-arms.
FAILURE_KINDS = ("automation_failed", "workflow_failed", "backup_failed")
# Scheduled-task auto-disable (D-P3-74-4c).
TASK_FAILURE_LIMIT = 10
TASK_FAILURE_MIN_AGE = timedelta(hours=24)

_URL_RE = re.compile(r"https?://\S+")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _sanitise_error(text: str | None) -> str | None:
    # P51B127-A: plain sentence, never raw transport text
    # (only URLs were stripped before; paths/secrets rode).
    return plain_delivery_error(text)


def validate_channel(channel: str, target: str, secret: str | None,  # noqa: PLR0911, PLR0912 — one return per invalid shape keeps validation readable
                     config: Any, *, secret_required: bool) -> str | None:
    """Return an error message or None. ``secret`` is the NEW secret if
    supplied; on update it may be None/empty to keep the stored one."""
    if channel not in CHANNELS:
        return ("That notification channel is not available "
                "here. Choose one from the list shown, then "
                "save again.")
    if config is not None and not isinstance(config, dict):
        return ("Those channel settings could not be read. "
                "Fill them in again, then save.")
    config = config or {}
    target = (target or "").strip()
    secret = (secret or "").strip()
    if secret_required and not secret and channel not in ("ntfy", "webhook"):
        return (f"Add the {SECRET_LABELS[channel].lower()} "
                f"for {CHANNEL_LABELS[channel]} first, "
                "then save again.")
    if channel == "telegram":
        if not target:
            return ("Add the Telegram chat number first, "
                    "then save again.")
        api_base = str(config.get("api_base") or "").strip()
        if api_base:
            parsed = urlparse(api_base)
            # The bot token travels in the URL path: an override may only
            # point at a loopback stub / self-hosted Bot API server, never
            # an arbitrary host (D-P3-74-2).
            if parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
                return ("That extra Telegram server address "
                        "must point to this computer. Check "
                        "it, or clear it to use Telegram "
                        "itself, then save again.")
            if parsed.scheme not in ("http", "https") or parsed.username or parsed.password:
                return ("That extra Telegram server address "
                        "must start with http:// or https:// "
                        "and have no password inside it. "
                        "Check it, then save again.")
    elif channel in ("discord", "slack"):
        if secret:
            parsed = urlparse(secret)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                return ("That webhook address must start with "
                        "http:// or https:// and include the "
                        "server name. Paste it again, then "
                        "save.")
            if parsed.username or parsed.password:
                return ("That webhook address has a password "
                        "inside it. Paste the address "
                        "without a password, then save "
                        "again.")
    elif channel == "ntfy":
        # Own server + topic, opt-in (P7-17): no public default server
        # is ever assumed — the user names their server explicitly.
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", target):
            return ("Add a topic name using 1 to 64 "
                    "letters, numbers, - or _, then save "
                    "again.")
        server = str(config.get("server_url") or "").strip()
        if not server:
            return ("Add your own server address first "
                    "(Sangam never uses a public one for "
                    "you), then save again.")
        parsed = urlparse(server)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ("That server address must start with "
                    "http:// or https:// and include the "
                    "server name. Check it, then save "
                    "again.")
        if parsed.username or parsed.password:
            return ("That server address has a password "
                    "inside it. Paste the address without "
                    "a password, then save again.")
    elif channel == "webhook":
        # P8-EXT-1 event webhook-out (Open WebUI row #51): the owner
        # names an address; Sangam POSTs signed JSON events there.
        # The URL is the target (shown back only to its owner); the
        # optional secret only signs, it is never sent.
        parsed = urlparse(target)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ("That webhook address must start with "
                    "http:// or https:// and include the "
                    "server name. Paste it again, then "
                    "save.")
        if parsed.username or parsed.password:
            return ("That webhook address has a password "
                    "inside it. Paste the address without "
                    "a password and use the signing secret "
                    "box instead, then save again.")
    elif channel == "email":
        if not _EMAIL_RE.match(target):
            return ("Add a valid email address to send "
                    "notifications to, then save again.")
        host = str(config.get("host") or "").strip()
        if not host:
            return ("Add your mail server name first, then "
                    "save again.")
        port = config.get("port", 587)
        if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
            return ("That mail server port must be a whole "
                    "number between 1 and 65535. Check it, "
                    "then save again.")
        sender = str(config.get("from") or "").strip()
        if sender and not _EMAIL_RE.match(sender):
            return ("That sending email address does not "
                    "look right. Check it, then save "
                    "again.")
        username = config.get("username")
        if username is not None and not isinstance(username, str):
            return ("That mail sign-in name could not be "
                    "read. Type it again, then save.")
    return None


def channel_out(row: NotifyChannel | None, channel: str) -> dict:
    base = {
        "channel": channel,
        "label": CHANNEL_LABELS[channel],
        "secret_label": SECRET_LABELS[channel],
        "event_groups": {k: list(v) for k, v in EVENT_GROUPS.items()},
        "event_labels": EVENT_LABELS,
    }
    if row is None:
        return {**base, "configured": False, "target": "", "config": {},
                "secret_set": False, "secret_masked": None,
                "events": dict.fromkeys(EVENT_TYPES, False),
                "auto_disabled": False, "disabled_reason": None,
                "consecutive_failures": 0}
    return {**base, "configured": True, "target": row.target,
            "config": row.config, "secret_set": bool(row.secret_encrypted),
            "secret_masked": row.secret_masked(), "events": row.events_out(),
            "auto_disabled": bool(row.auto_disabled),
            "disabled_reason": plain_delivery_error(
                row.disabled_reason) if row.disabled_reason
            else None,
            "consecutive_failures": row.consecutive_failures or 0}


def attempt_out(attempt: NotifyDeliveryAttempt) -> dict:
    return {
        "id": attempt.id, "channel": attempt.channel,
        "event_type": attempt.event_type, "title": attempt.title,
        "status": attempt.status, "http_status": attempt.http_status,
        # Legacy rows stored raw transport text; plain on read.
        "error_summary": plain_delivery_error(
            attempt.error_summary,
            http_status=attempt.http_status
            if attempt.status == "failed" else None),
        "attempted_at": attempt.attempted_at.isoformat() if attempt.attempted_at else None,
    }


# ---------------------------------------------------------------------------
# Senders (fresh Sangam code; documented public APIs of each service)
# ---------------------------------------------------------------------------


async def _http_post_default(url: str, json_body: dict,
                             headers: dict | None = None,
                             raw_body: bytes | None = None) -> tuple[int, str]:
    async with async_client(timeout=TIMEOUT_SECONDS) as client:
        if raw_body is not None:
            stream = client.stream(
                "POST", url, content=raw_body,
                headers={"Content-Type": "application/json", **(headers or {})})
        else:
            stream = client.stream(
                "POST", url, json=json_body, headers=headers or {})
        async with stream as response:
            return (response.status_code,
                    await capped_response_text(response))


_http_post = _http_post_default


def _smtp_send_default(config: dict, secret: str, target: str,
                       title: str, body: str) -> None:
    """Synchronous SMTP send (run in a thread by the caller)."""
    import smtplib  # noqa: PLC0415 — lazy: only the email channel needs SMTP
    import ssl  # noqa: PLC0415
    from email.message import EmailMessage  # noqa: PLC0415

    msg = EmailMessage()
    msg["Subject"] = title[:200]
    msg["From"] = str(config.get("from") or target)
    msg["To"] = target
    msg.set_content(body or title)
    host = str(config.get("host") or "")
    port = int(config.get("port") or 587)
    use_tls = bool(config.get("use_tls", True))
    # FIX9-SEC: never send the SMTP password in plaintext to a
    # non-loopback host. A local relay (loopback) and a no-secret
    # relay keep working; anything else must use TLS.
    if secret and not use_tls and host.strip().lower() not in (
            "localhost", "127.0.0.1", "::1", "[::1]"):
        raise ValueError(
            "Sangam will not send your mail password "
            "without a safe connection. Turn on the safe "
            "connection (TLS) for this email channel, "
            "then send a test again.")
    with smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS) as smtp:
        if use_tls:
            # FIX9-SEC: smtplib's default context does not verify
            # the certificate (CERT_NONE, no hostname check), so a
            # network attacker could present any certificate and
            # capture the login. Verify like email_inbox does.
            smtp.starttls(context=ssl.create_default_context())
        username = str(config.get("username") or msg["From"])
        if secret:
            smtp.login(username, secret)
        smtp.send_message(msg)


_smtp_send = _smtp_send_default


async def send_channel_message(row: NotifyChannel, *, title: str, body: str,  # noqa: PLR0911 — one return per channel/outcome
                               http_post: Any = None,
                               smtp_send: Any = None,
                               event_type: str | None = None) -> tuple[int | None, str | None]:
    """Send one message. Returns (http_status, error); error None = sent.
    Never raises; errors have URLs stripped (webhook/token leak guard)."""
    try:
        secret = row.get_secret()
    except Exception:  # noqa: BLE001
        return None, ("The saved key for this channel "
                      "could not be read. Paste it again "
                      "in Settings, then send a test.")
    if not secret and row.channel not in ("email", "ntfy", "webhook"):
        return None, ("This channel has no saved key yet. "
                      "Add it in Settings, then send a "
                      "test.")
    text = f"{title}\n{body}".strip()
    post = http_post or _http_post
    try:
        if row.channel == "telegram":
            api_base = str(row.config.get("api_base") or TELEGRAM_DEFAULT_API_BASE).rstrip("/")
            chat_id: Any = row.target
            if re.fullmatch(r"-?\d+", row.target or ""):
                chat_id = int(row.target)
            status, _ = await post(f"{api_base}/bot{secret}/sendMessage",
                                   {"chat_id": chat_id, "text": text[:4000]})
        elif row.channel == "discord":
            status, _ = await post(secret, {"content": text[:1900]})
        elif row.channel == "slack":
            status, _ = await post(secret, {"text": text[:4000]})
        elif row.channel == "ntfy":
            # Topic-push publish API: POST JSON to the server root
            # naming the topic; access token (when set) rides as a
            # Bearer header, never in the URL or the delivery log.
            server = str(row.config.get("server_url") or "").rstrip("/")
            if not server or not row.target:
                return None, ("This topic-push channel is "
                              "missing its server or topic. "
                              "Add both in Settings, then "
                              "send a test.")
            priority = 5 if event_type in (
                "run_failed", "agent_needs_input", "backup_failed",
                "system_alert") else 3
            headers = {"Authorization": f"Bearer {secret}"} if secret else {}
            try:
                status, _ = await post(
                    f"{server}/",
                    {"topic": row.target, "title": title[:200],
                     "message": body or title, "priority": priority,
                     "tags": ["sangam"]},
                    headers)
            except TypeError:
                # Two-arg test transports: headers simply do not ride.
                status, _ = await post(
                    f"{server}/",
                    {"topic": row.target, "title": title[:200],
                     "message": body or title, "priority": priority,
                     "tags": ["sangam"]})
        elif row.channel == "webhook":
            if not row.target:
                return None, ("This webhook channel has no "
                              "address yet. Add it in "
                              "Settings, then send a test.")
            payload = {
                "event": event_type or "notification",
                "title": title[:500],
                "body": body[:4000],
                "sent_at": datetime.now(UTC).isoformat(),
            }
            raw = json.dumps(payload, separators=(",", ":"),
                             sort_keys=True).encode()
            headers = {"X-Sangam-Event": payload["event"]}
            if secret:
                digest = hmac.new(secret.encode(), raw,
                                  hashlib.sha256).hexdigest()
                headers["X-Sangam-Signature"] = f"sha256={digest}"
            try:
                status, _ = await post(row.target, payload, headers,
                                       raw_body=raw)
            except TypeError:
                # Simpler test transports: payload + headers only.
                try:
                    status, _ = await post(row.target, payload, headers)
                except TypeError:
                    status, _ = await post(row.target, payload)
        elif row.channel == "email":
            send = smtp_send or _smtp_send
            await asyncio.to_thread(send, row.config, secret, row.target, title, body)
            return None, None
        else:  # pragma: no cover — channel validated on write
            return None, ("That notification channel is "
                          "not available here. Choose one "
                          "from the list in Settings.")
    except Exception as exc:  # noqa: BLE001 — transport failure is a failed attempt
        # The authored mail-password refusal above is plain
        # guidance; every other failure is classified by
        # kind only, raw text never rides.
        if isinstance(exc, ValueError) and str(exc).startswith(
                "Sangam will not send your mail password"):
            return None, str(exc)
        return None, plain_transport_error(exc)
    if 200 <= status < 300:
        return status, None
    return status, plain_delivery_error(None, http_status=status)


async def record_attempt(db: Any, *, user_id: str, channel: str, event_type: str,  # noqa: PLR0913 — one attempt row's columns
                         title: str, status: str, http_status: int | None,
                         error_summary: str | None) -> NotifyDeliveryAttempt:
    attempt = NotifyDeliveryAttempt(
        id=f"ntf-{uuid.uuid4().hex[:12]}", user_id=user_id, channel=channel,
        event_type=event_type, title=title[:200], status=status,
        http_status=http_status, error_summary=_sanitise_error(error_summary))
    db.add(attempt)
    await db.flush()
    # FIX9-SPEED: bulk delete over a subquery (unbounded IN list
    # before — see gotify._record_attempt).
    stale = (select(NotifyDeliveryAttempt.id).where(
        NotifyDeliveryAttempt.user_id == user_id,
        NotifyDeliveryAttempt.channel == channel)
        .order_by(desc(NotifyDeliveryAttempt.attempted_at),
                  desc(NotifyDeliveryAttempt.id))
        .offset(DELIVERY_RETENTION))
    await db.execute(delete(NotifyDeliveryAttempt)
                     .where(NotifyDeliveryAttempt.id.in_(stale)))
    return attempt


async def deliver_to_channel(db: Any, row: NotifyChannel, *, event_type: str,  # noqa: PLR0913 — delivery identity + transport
                             title: str, body: str = "",
                             http_post: Any = None, smtp_send: Any = None) -> dict | None:
    """Deliver to one configured channel if toggled on and not auto-disabled.
    Records the attempt + hygiene outcome in the caller's transaction."""
    if row.auto_disabled or not row.toggle_for(event_type):
        return None
    http_status, error = await send_channel_message(
        row, title=title, body=body, http_post=http_post, smtp_send=smtp_send,
        event_type=event_type)
    row.note_delivery_outcome(error is None)
    attempt = await record_attempt(
        db, user_id=row.user_id, channel=row.channel, event_type=event_type,
        title=title, status="sent" if error is None else "failed",
        http_status=http_status, error_summary=error)
    return attempt_out(attempt)


async def _is_repeat_failure(db: Any, *, user_id: str, kind: str,
                             source_type: str, source_id: str) -> bool:
    """True when the previous notification for this source was the same
    failure kind (the current one is already flushed, so it is first)."""
    from .models import Notification  # noqa: PLC0415 — lazy: avoids import cycle at module load

    rows = (await db.execute(
        select(Notification.kind).where(
            Notification.user_id == user_id,
            Notification.source_type == source_type,
            Notification.source_id == source_id)
        .order_by(desc(Notification.created_at), desc(Notification.id))
        .limit(2))).scalars().all()
    return len(rows) == 2 and rows[1] == kind


async def dispatch_notification(db: Any, *, user_id: str, kind: str, title: str,  # noqa: PLR0913 — the hook's full call
                                body: str = "", source_type: str = "",
                                source_id: str = "",
                                event_type: str | None = None,
                                http_post: Any = None,
                                smtp_send: Any = None) -> dict:
    """Fan one in-app notification out to Gotify + configured channels.

    Never raises. Repeat failures for a persistently failing source are
    suppressed externally (in-app row already recorded by the caller)."""
    result: dict[str, Any] = {"event_type": None, "suppressed": False, "channels": {}}
    try:
        resolved = event_type or event_type_for_kind(kind)
        result["event_type"] = resolved
        if resolved is None:
            return result
        if kind in FAILURE_KINDS and source_type and source_id and await _is_repeat_failure(
                db, user_id=user_id, kind=kind,
                source_type=source_type, source_id=source_id):
            result["suppressed"] = True
            return result
        try:
            gotify_attempt = await gotify_deliver_event(
                db, user_id=user_id, event_type=resolved, title=title, body=body)
            if gotify_attempt is not None:
                result["channels"]["gotify"] = gotify_attempt
        except Exception:  # noqa: BLE001
            logger.warning("gotify dispatch failed for user %s", user_id, exc_info=True)
        rows = (await db.execute(
            select(NotifyChannel).where(NotifyChannel.user_id == user_id))).scalars().all()
        for row in rows:
            try:
                attempt = await deliver_to_channel(
                    db, row, event_type=resolved, title=title, body=body,
                    http_post=http_post, smtp_send=smtp_send)
                if attempt is not None:
                    result["channels"][row.channel] = attempt
            except Exception:  # noqa: BLE001 — one channel never blocks another
                logger.warning("%s dispatch failed for user %s", row.channel,
                               user_id, exc_info=True)
    except Exception:  # noqa: BLE001 — delivery never breaks recording
        logger.warning("notification dispatch failed for user %s", user_id, exc_info=True)
    return result


async def automation_failure_streak(db: Any, *, user_id: str,
                                    automation_id: str) -> tuple[int, datetime | None]:
    """(consecutive failure count, oldest of those failures) from the
    durable notifications table, newest first, capped at the limit."""
    from .models import Notification  # noqa: PLC0415 — lazy: avoids import cycle at module load

    rows = (await db.execute(
        select(Notification).where(
            Notification.user_id == user_id,
            Notification.source_type == "automation",
            Notification.source_id == automation_id,
            Notification.kind.in_(("automation_failed", "automation_completed")))
        .order_by(desc(Notification.created_at), desc(Notification.id))
        .limit(TASK_FAILURE_LIMIT))).scalars().all()
    count = 0
    oldest: datetime | None = None
    for row in rows:
        if row.kind != "automation_failed":
            break
        count += 1
        oldest = row.created_at
    return count, oldest


def should_auto_disable_task(count: int, oldest: datetime | None,
                             now: datetime | None = None) -> bool:
    """10 consecutive failures and the first is more than 24h old."""
    if count < TASK_FAILURE_LIMIT or oldest is None:
        return False
    now = now or datetime.now(UTC)
    if oldest.tzinfo is None:
        oldest = oldest.replace(tzinfo=UTC)
    return now - oldest > TASK_FAILURE_MIN_AGE


__all__ = [
    "CHANNELS", "CHANNEL_LABELS", "EVENT_GROUPS", "EVENT_LABELS", "EVENT_TYPES",
    "TEST_EVENT_TYPE", "NotifyChannel", "NotifyDeliveryAttempt", "attempt_out",
    "automation_failure_streak", "channel_out", "deliver_to_channel",
    "dispatch_notification", "record_attempt", "send_channel_message",
    "should_auto_disable_task", "validate_channel", "validate_events",
]
