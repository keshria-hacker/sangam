"""api_routes/ops_routes.py — notification channels, backups, host
resources (Phase F P3-74, #55).

* ``/notifications/channels[/{channel}[/test|/deliveries]]`` — Telegram /
  Discord / Slack / email on the P3-66 Gotify model. Secrets are stored
  encrypted and never returned (masked fragment only).
* ``/backups[/run|/{id}[/verify]]`` — manual backup + history + re-verify.
  Scheduled backups are the ``backup`` automation action.
* ``/ops/resources`` — host CPU/memory/disk + health for the Runs strip.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from backend.auth import get_current_user
from backend.backup_jobs import (
    BackupRun,
    backup_out,
    count_backups,
    default_destination,
    list_backups,
    run_backup,
    validate_backup_config,
    verify_backup_folder,
)
from backend.database import get_db
from backend.gotify import TEST_EVENT_TYPE
from backend.notifications import record_notification
from backend.notify_channels import (
    CHANNELS,
    NotifyChannel,
    NotifyDeliveryAttempt,
    attempt_out,
    channel_out,
    record_attempt,
    send_channel_message,
    validate_channel,
    validate_events,
)
from backend.ops_resources import host_resources
from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, desc, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .common import router


class ChannelIn(BaseModel):
    target: str = ""
    # New secret; omit/empty on update to keep the stored one.
    secret: str | None = None
    config: dict[str, Any] | None = None
    # Any values on purpose: non-boolean toggles are a 422, not coerced.
    events: dict[str, Any] | None = None


class BackupIn(BaseModel):
    destination: str = ""
    retention: Any = 7
    verify: Any = True


def _check_channel(channel: str) -> None:
    if channel not in CHANNELS:
        # Never echo the typed channel back (P51B127-A).
        raise HTTPException(
            status_code=404,
            detail="That notification channel is not "
                   "available here. Choose one from the "
                   "list shown.")


@router.get("/notifications/channels")
async def list_channels(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    rows = {(r.channel): r for r in (await db.execute(
        select(NotifyChannel).where(NotifyChannel.user_id == user.id))).scalars().all()}
    return {"channels": [channel_out(rows.get(c), c) for c in CHANNELS]}


@router.get("/notifications/channels/{channel}")
async def get_channel(channel: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    _check_channel(channel)
    row = await db.get(NotifyChannel, (user.id, channel))
    return channel_out(row, channel)


@router.put("/notifications/channels/{channel}")
async def put_channel(channel: str, payload: ChannelIn,
                      db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    _check_channel(channel)
    events_error = validate_events(payload.events)
    if events_error is not None:
        raise HTTPException(status_code=422, detail=events_error)
    row = await db.get(NotifyChannel, (user.id, channel))
    error = validate_channel(channel, payload.target, payload.secret,
                             payload.config, secret_required=row is None)
    if error is not None:
        raise HTTPException(status_code=422, detail=error)
    if row is None:
        row = NotifyChannel(user_id=user.id, channel=channel)
        # P7-17: the topic-push token is optional; store an encrypted
        # empty secret rather than violating the NOT NULL column.
        row.set_secret("")
        db.add(row)
    row.target = (payload.target or "").strip()
    if payload.secret and payload.secret.strip():
        row.set_secret(payload.secret.strip())
    if payload.config is not None:
        row.config_json = json.dumps(payload.config)
    if payload.events is not None:
        row.set_events(payload.events)
    # Saving is the explicit fix-it action: clears an auto-disable.
    row.auto_disabled = False
    row.disabled_reason = None
    row.consecutive_failures = 0
    await db.commit()
    return channel_out(row, channel)


@router.delete("/notifications/channels/{channel}")
async def delete_channel(channel: str, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    _check_channel(channel)
    result = await db.execute(delete(NotifyChannel).where(
        NotifyChannel.user_id == user.id, NotifyChannel.channel == channel))
    await db.commit()
    return {"ok": True, "deleted": bool(result.rowcount)}


@router.post("/notifications/channels/{channel}/test")
async def test_channel(channel: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    _check_channel(channel)
    row = await db.get(NotifyChannel, (user.id, channel))
    if row is None:
        from backend.notify_channels import CHANNEL_LABELS

        raise HTTPException(
            status_code=404,
            detail=f"{CHANNEL_LABELS[channel]} is not "
                   "set up yet. Fill in its settings "
                   "above, save, then send a test.")
    http_status, error = await send_channel_message(
        row, title="Sangam test notification",
        body="This is a test notification from Sangam.")
    row.note_delivery_outcome(error is None)
    await record_attempt(
        db, user_id=user.id, channel=channel, event_type=TEST_EVENT_TYPE,
        title="Sangam test notification",
        status="sent" if error is None else "failed",
        http_status=http_status, error_summary=error)
    await db.commit()
    if error is None:
        return {"ok": True, "http_status": http_status}
    return {"ok": False, "http_status": http_status, "error": error}


@router.get("/notifications/channels/{channel}/deliveries")
async def list_channel_deliveries(channel: str, limit: int = 50,
                                  db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    _check_channel(channel)
    limit = max(1, min(int(limit or 50), 100))
    rows = (await db.execute(
        select(NotifyDeliveryAttempt).where(
            NotifyDeliveryAttempt.user_id == user.id,
            NotifyDeliveryAttempt.channel == channel)
        .order_by(desc(NotifyDeliveryAttempt.attempted_at),
                  desc(NotifyDeliveryAttempt.id))
        .limit(limit))).scalars().all()
    return {"deliveries": [attempt_out(r) for r in rows]}


@router.post("/backups/run")
async def run_backup_now(payload: BackupIn, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    config = {"destination": payload.destination, "retention": payload.retention,
              "verify": payload.verify}
    error = validate_backup_config(config)
    if error is not None:
        raise HTTPException(status_code=422, detail=error)
    result = await run_backup(db, user_id=user.id, config=config)
    ok = bool(result["ok"])
    await record_notification(
        db, user_id=user.id, dedup_key=f"backup:{result['id']}",
        kind="backup_completed" if ok else "backup_failed",
        title="Backup succeeded" if ok else "Backup failed",
        body=(f"Backup saved to {result.get('path')} "
              f"({'restore verified' if result.get('verified') else 'restore not checked'})."
              if ok else (result.get('error')
                          or "Backup failed. Nothing was backed up.")),
        source_type="backup", source_id=result["id"])
    await db.commit()
    return result


@router.get("/backups")
async def get_backups(limit: int = 50, offset: int = 0,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    rows = await list_backups(db, user.id, limit, offset)
    return {"backups": [backup_out(r) for r in rows],
            "total": await count_backups(db, user.id),
            "default_destination": str(default_destination())}


@router.get("/backups/{backup_id}")
async def get_backup(backup_id: str, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    row = await db.get(BackupRun, backup_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="That backup could not be found. "
                            "It may have been removed when older copies were pruned. Run a new backup.")
    return backup_out(row)


@router.post("/backups/{backup_id}/verify")
async def verify_backup(backup_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    row = await db.get(BackupRun, backup_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="That backup could not be found. "
                            "It may have been removed when older copies were pruned. Run a new backup.")
    if not row.path:
        # P51B120-D: plain — a running/failed backup has nothing
        # to check, and the owner needs the next step.
        raise HTTPException(
            status_code=409,
            detail="This backup did not finish, so there is no "
                   "folder to check. Run a new backup.")
    ok, detail = await asyncio.to_thread(verify_backup_folder, Path(row.path))
    row.verified = ok
    row.verify_detail = detail
    await db.commit()
    return {"ok": ok, "verified": ok, "detail": detail, "backup": backup_out(row)}


@router.get("/ops/resources")
async def ops_resources(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Host CPU/memory/disk + health state for the Runs ops strip."""
    health = "ok"
    try:
        await db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 — health is reported, not raised
        health = "database-unreachable"
    # P45-PERF: off the event loop — the first CPU sample measures
    # over 100 ms and disk/memory stats can stall on a busy Windows
    # disk; neither may freeze every other request (phone polls too).
    resources = await asyncio.to_thread(host_resources)
    # SAFE-0 data-home: plain warning when the other folder holds
    # data / a restore was quarantined, so it is never silent.
    from backend.data_home import data_home_status
    return {**resources, "health": {"status": health, "database": health},
            "data_home": data_home_status()}
