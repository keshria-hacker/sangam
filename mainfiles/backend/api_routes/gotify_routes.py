"""
api_routes/gotify_routes.py — the opt-in Gotify push channel (P3-66).

* Settings: per-account Gotify server URL + application token + the four
  per-event toggles (``/notifications/gotify``). The token is stored
  encrypted (Fernet, the ProviderKey pattern) and is NEVER returned —
  reads carry only ``token_masked`` (first 6 + last 4 chars, the
  ``provider_keys.mask_key`` shape) and ``token_set``. A token is
  replaced only when the request supplies a new non-empty one.
* Test: send a test message through the channel's own sender and record
  the attempt (``/.../gotify/test``).
* Deliveries: the recorded delivery attempts for the caller
  (``/.../gotify/deliveries``) — status + http_status + honest error,
  never a token or a server URL.
"""

from typing import Any

from backend.auth import get_current_user
from backend.database import get_db
from backend.gotify import (
    EVENT_GROUPS,
    EVENT_LABELS,
    EVENT_TYPES,
    TEST_EVENT_TYPE,
    GotifyChannel,
    GotifyDeliveryAttempt,
    attempt_out,
    record_delivery_attempt,
    send_gotify_message,
    validate_events,
    validate_priority_overrides,
    plain_delivery_error,
    validate_server_url,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from .common import router


class GotifySettingsIn(BaseModel):
    # P32-PERF/STRESS: bounded like the P31 pairing inputs — a real
    # server URL / application token is tiny; an unbounded one was
    # encrypted and persisted whole.
    server_url: str = Field(default="", max_length=2048)
    # The application token. Create: required, non-empty. Update: omit
    # (None) or send an empty string to keep the stored token.
    token: str | None = Field(default=None, max_length=512)
    # Typed Any (not bool) on purpose: pydantic would coerce "yes" / 1
    # to True before the route sees it, and this endpoint rejects
    # non-boolean toggles with a 422 instead of silently coercing.
    events: dict[str, Any] | None = None
    # P8-CHAT-2 per-event priority 0-10; None keeps stored, {} clears.
    priority_overrides: dict[str, Any] | None = None


def _overrides_out(row: GotifyChannel) -> dict:
    import json as _json

    try:
        data = _json.loads(row.priority_overrides_json or "{}")
    except (ValueError, TypeError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _channel_out(row: GotifyChannel | None) -> dict:
    # Never the token, never the ciphertext — only the masked fragment.
    if row is None:
        return {
            "configured": False,
            "server_url": None,
            "token_set": False,
            "token_masked": None,
            "events": dict.fromkeys(EVENT_TYPES, False),
            "event_groups": {k: list(v) for k, v in EVENT_GROUPS.items()},
            "event_labels": EVENT_LABELS,
            "auto_disabled": False,
            "disabled_reason": None,
            "consecutive_failures": 0,
            "priority_overrides": {},
        }
    return {
        "configured": True,
        "server_url": row.server_url,
        "token_set": bool(row.token_encrypted),
        "token_masked": row.token_masked(),
        "events": row.events_out(),
        "event_groups": {k: list(v) for k, v in EVENT_GROUPS.items()},
        "event_labels": EVENT_LABELS,
        "auto_disabled": bool(row.auto_disabled),
        "disabled_reason": plain_delivery_error(
            row.disabled_reason) if row.disabled_reason else None,
        "consecutive_failures": row.consecutive_failures or 0,
        "priority_overrides": _overrides_out(row),
    }


@router.get("/notifications/gotify")
async def get_gotify_settings(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """The caller's Gotify channel settings (token masked, never full)."""
    row = await db.get(GotifyChannel, user.id)
    return _channel_out(row)


@router.put("/notifications/gotify")
async def put_gotify_settings(
    payload: GotifySettingsIn, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    """Create or update the caller's Gotify channel (opt-in, off until toggled)."""
    url_error = validate_server_url(payload.server_url)
    if url_error is not None:
        raise HTTPException(status_code=422, detail=url_error)
    events_error = validate_events(payload.events)
    if events_error is not None:
        raise HTTPException(status_code=422, detail=events_error)
    row = await db.get(GotifyChannel, user.id)
    new_token = (payload.token or "").strip()
    if row is None:
        if not new_token:
            raise HTTPException(
                status_code=422,
                detail="Add your Gotify application key "
                       "first, then save again.")
        row = GotifyChannel(user_id=user.id, server_url=payload.server_url.strip())
        row.set_token(new_token)
        db.add(row)
    else:
        row.server_url = payload.server_url.strip()
        if new_token:
            row.set_token(new_token)
    if payload.events is not None:
        for event, value in payload.events.items():
            row.set_toggle(event, value)
    if payload.priority_overrides is not None:
        import json as _json

        try:
            cleaned = validate_priority_overrides(payload.priority_overrides)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        row.priority_overrides_json = _json.dumps(cleaned)
    # Saving settings is the user's explicit fix-it action: it clears
    # an auto-disable (P3-74 D-P3-74-4).
    row.auto_disabled = False
    row.disabled_reason = None
    row.consecutive_failures = 0
    await db.commit()
    return _channel_out(row)


@router.delete("/notifications/gotify")
async def delete_gotify_settings(
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    """Remove the caller's Gotify channel. Delivery history is kept."""
    result = await db.execute(delete(GotifyChannel).where(GotifyChannel.user_id == user.id))
    await db.commit()
    return {"ok": True, "deleted": bool(result.rowcount)}


@router.post("/notifications/gotify/test")
async def test_gotify(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Send a test message and report the honest outcome.

    Returns ``{ok: true, http_status}`` on a 2xx, or
    ``{ok: false, error}`` with the real failure reason (connection
    error, 401, …) — a failed test never reports success. The attempt
    is recorded in the delivery log under event type ``"test"``.
    """
    row = await db.get(GotifyChannel, user.id)
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Gotify is not set up yet. Add your "
                   "server address and application key "
                   "above, save, then send a test.")
    try:
        token = row.get_token()
    except Exception:  # noqa: BLE001 — undecryptable token is a failed test
        token = ""
    if not token:
        raise HTTPException(
            status_code=409,
            detail="The saved Gotify key is missing or "
                   "could not be read. Paste it again "
                   "above, save, then send a test.")
    http_status, error = await send_gotify_message(
        server_url=row.server_url,
        token=token,
        title="Sangam test notification",
        message="This is a test push notification from Sangam.",
        priority=5,
    )
    row.note_delivery_outcome(error is None)
    await record_delivery_attempt(
        db,
        user_id=user.id,
        event_type=TEST_EVENT_TYPE,
        title="Sangam test notification",
        priority=5,
        status="sent" if error is None else "failed",
        http_status=http_status,
        error_summary=error,
    )
    await db.commit()
    if error is None:
        return {"ok": True, "http_status": http_status}
    return {"ok": False, "http_status": http_status, "error": error}


@router.get("/notifications/gotify/deliveries")
async def list_gotify_deliveries(
    limit: int = 50, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)
):
    """The caller's recent Gotify delivery attempts, newest first."""
    limit = max(1, min(int(limit or 50), 100))
    rows = (
        (
            await db.execute(
                select(GotifyDeliveryAttempt)
                .where(
                    GotifyDeliveryAttempt.user_id == user.id,
                )
                .order_by(desc(GotifyDeliveryAttempt.attempted_at), desc(GotifyDeliveryAttempt.id))
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return {"deliveries": [attempt_out(r) for r in rows], "event_labels": EVENT_LABELS}
