"""
analytics/events.py — local-first event recording (the analytics feed-style).

Opt-in via FEATURE_ANALYTICS. Events are aggregate-friendly only: a type
plus small JSON properties. Message content and prompts are NEVER stored.
When the flag is off, record() is a silent no-op.
"""
from __future__ import annotations

import json
import logging
from typing import Any
from ..feature_flags import is_enabled

logger = logging.getLogger(__name__)

# Well-known event types emitted across the backend.
MESSAGE_SENT = "message_sent"
CHAT_STREAM_SAMPLE = "chat_stream_sample"
TEAM_RUN = "team_run"
LESSON_STARTED = "lesson_started"
IMAGE_GENERATED = "image_generated"
VOICE_TTS = "voice_tts"
VOICE_STT = "voice_stt"
PACK_ENABLED = "pack_enabled"
SKILL_EXECUTED = "skill_executed"


async def optional_user_id(request: Any, db: Any) -> str | None:
    """Best-effort user id from the request's session. Returns None (never
    raises) when the request is unauthenticated — analytics then skips."""
    try:
        from ..auth import AUTH_COOKIE_NAME, _hash_token
        from ..models import AuthSession
        from datetime import UTC, datetime

        from sqlalchemy import select

        token = request.cookies.get(AUTH_COOKIE_NAME)
        if token is None:
            authorization = request.headers.get("authorization", "")
            if authorization.lower().startswith("bearer "):
                token = authorization[7:].strip()
        if not token:
            return None
        result = await db.execute(
            select(AuthSession.user_id).where(
                AuthSession.token_hash == _hash_token(token),
                AuthSession.expires_at > datetime.now(UTC),
            )
        )
        return result.scalar_one_or_none()
    except Exception:  # noqa: BLE001 — analytics never breaks product
        return None


def is_telemetry_opted_in(settings_json: str | None) -> bool:
    """One definition of "the user opted into telemetry" (SG-0174).

    ``settings_json`` is the raw ``UserPreference.settings_json`` blob.
    Only an explicit ``analyticsOptIn: true`` opts in; a missing blob, an
    unparseable blob, a non-object, or anything but boolean ``True``
    means opted out. Used by both the persisted path (``record_event``)
    and the in-memory provider-telemetry ledger's call site, so the two
    paths can never disagree about consent.
    """
    if not settings_json:
        return False
    try:
        preferences = json.loads(settings_json)
    except (ValueError, TypeError, RecursionError):
        return False
    return isinstance(preferences, dict) and preferences.get("analyticsOptIn") is True


async def record_event(
    db: Any,
    user_id: str | None,
    event_type: str,
    properties: dict[str, Any] | None = None,
) -> bool:
    """Record an analytics event. Returns True if stored."""

    if not is_enabled("analytics"):
        return False
    if not user_id:
        return False
    # Phase 8 C: respect the per-user analyticsOptIn setting.
    try:
        from ..models import UserPreference

        pref = await db.get(UserPreference, user_id)
        if not is_telemetry_opted_in(pref.settings_json if pref else None):
            return False
    except Exception:
        # On error, do not record (privacy-conservative).
        # P4-B2 (P2-11): debug-level only — a failed opt-in check
        # must stay indistinguishable from "not opted in" to the
        # client, but observable in logs.
        logger.debug("Analytics opt-in check failed; event dropped", exc_info=True)
        return False
    try:
        from ..models import AnalyticsEvent

        db.add(
            AnalyticsEvent(
                user_id=user_id,
                event_type=event_type,
                properties=json.dumps(properties or {}),
            )
        )
        await db.commit()
        return True
    except Exception as exc:  # noqa: BLE001 — analytics never breaks product
        logger.warning("analytics record failed: %s", exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return False
