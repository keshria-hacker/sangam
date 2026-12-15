"""
api_routes/automations_routes.py — scheduled tasks + triggers (Phase 5).

P7-10: programmable automations — optional declarative ``check`` in
config (model/action only on change), ``expires_at`` end date,
weekday/weekend schedules, run caps, and ``GET .../runs`` history
with state diffs. All owner-scoped; another account's automation
is a 404 everywhere, history included.
"""
import json
import uuid
from datetime import UTC, datetime

from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..automations import (
    compute_next_run,
    config_timezone,
    parse_expires_at,
    validate_automation,
    validate_briefing_config,
    validate_check_config,
)
from ..database import get_db
from ..models import Automation, AutomationRun, BriefingDelivery
from .common import router


class AutomationIn(BaseModel):
    name: str
    trigger: str  # hourly|daily|weekly|weekdays|weekends[@HH:MM]|cron
    action: str  # agent|chat|briefing|backup|dependency-brief
    config: dict = {}  # {task, model, check, max_runs, ...}
    enabled: bool = True
    expires_at: str | None = None  # ISO datetime or YYYY-MM-DD (end of day UTC)


def _validate(payload: AutomationIn) -> datetime | None:
    """Shared create/update validation; returns parsed expiry."""
    err = validate_automation(payload.trigger, payload.action)
    if err:
        raise HTTPException(status_code=422, detail=err)
    err = validate_check_config(payload.config)
    if err:
        raise HTTPException(status_code=422, detail=err)
    if payload.action == "briefing":
        err = validate_briefing_config(payload.config)
        if err:
            raise HTTPException(status_code=422, detail=err)
    if payload.action == "backup":
        from ..backup_jobs import validate_backup_config
        err = validate_backup_config(payload.config)
        if err:
            raise HTTPException(status_code=422, detail=err)
    try:
        expires_at = parse_expires_at(payload.expires_at)
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=422,
            detail="expires_at must be an ISO datetime or YYYY-MM-DD date.") from None
    if expires_at is not None and expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=422,
                            detail="expires_at must be in the future.")
    return expires_at


def _serialize(a: Automation) -> dict:
    try:
        config = json.loads(a.config_json or "{}")
    except (ValueError, TypeError, RecursionError):
        config = {}
    if not isinstance(config, dict):
        config = {}
    try:
        check_state = json.loads(a.check_state_json or "{}")
    except (ValueError, TypeError, RecursionError):
        check_state = {}
    if not isinstance(check_state, dict):
        check_state = {}
    expires_at = a.expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return {
        "id": a.id, "name": a.name, "trigger": a.trigger,
        "action": a.action, "enabled": a.enabled, "config": config,
        "last_run": a.last_run.isoformat() if a.last_run else None,
        "next_run": a.next_run.isoformat() if a.next_run else None,
        "expires_at": expires_at.isoformat() if expires_at else None,
        "expired": bool(expires_at and expires_at <= datetime.now(UTC)),
        "check_state": check_state,
        "total_runs": a.total_runs or 0,
        "model_runs": a.model_runs or 0,
    }


@router.post("/automations", status_code=201)
async def create_automation(payload: AutomationIn, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    expires_at = _validate(payload)
    auto = Automation(
        id=f"auto-{uuid.uuid4().hex[:12]}",
        user_id=user.id,
        name=payload.name[:200],
        trigger=payload.trigger,
        action=payload.action,
        config_json=json.dumps(payload.config),
        enabled=payload.enabled,
        created_at=datetime.now(UTC),
        expires_at=expires_at,
    )
    auto.next_run = compute_next_run(
        payload.trigger, expires_at,
        tz_name=config_timezone(payload.config))
    db.add(auto)
    await db.commit()
    return {"id": auto.id}


@router.get("/automations")
async def list_automations(db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    autos = (await db.execute(
        select(Automation).where(Automation.user_id == user.id)
        .order_by(desc(Automation.created_at))
    )).scalars().all()
    return {"automations": [_serialize(a) for a in autos]}


@router.get("/automations/{automation_id}")
async def get_automation(automation_id: str, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="Automation not found")
    return _serialize(auto)


@router.put("/automations/{automation_id}")
async def update_automation(automation_id: str, payload: AutomationIn,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="Automation not found")
    expires_at = _validate(payload)
    auto.name = payload.name[:200]
    auto.trigger = payload.trigger
    auto.action = payload.action
    auto.config_json = json.dumps(payload.config)
    auto.enabled = payload.enabled
    auto.expires_at = expires_at
    auto.next_run = compute_next_run(
        payload.trigger, expires_at,
        tz_name=config_timezone(payload.config))
    await db.commit()
    return {"ok": True}


@router.delete("/automations/{automation_id}")
async def delete_automation(automation_id: str, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="Automation not found")
    await db.delete(auto)
    await db.commit()
    return {"ok": True}


@router.get("/automations/{automation_id}/briefings")
async def list_briefings(automation_id: str, limit: int = 50,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """List the delivered briefings for the caller's automation (SG-0724)."""
    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="Automation not found")
    rows = (await db.execute(
        select(BriefingDelivery).where(
            BriefingDelivery.automation_id == automation_id,
            BriefingDelivery.user_id == user.id)
        .order_by(desc(BriefingDelivery.created_at))
        .limit(max(1, min(limit, 200)))
    )).scalars().all()
    return {"briefings": [
        {"id": b.id, "automation_id": b.automation_id, "title": b.title,
         "content": b.content, "chat_id": b.chat_id,
         "created_at": b.created_at.isoformat() if b.created_at else None}
        for b in rows
    ]}


@router.post("/automations/{automation_id}/run")
async def run_automation_now(automation_id: str, db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """Trigger an automation immediately."""
    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="Automation not found")
    from ..automations import execute_automation
    result = await execute_automation(auto, db)
    return result


@router.get("/automations/{automation_id}/runs")
async def list_automation_runs(automation_id: str,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Run history with state diffs (P7-10), newest first, capped."""
    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="Automation not found")
    rows = (await db.execute(
        select(AutomationRun).where(
            AutomationRun.automation_id == automation_id,
            AutomationRun.user_id == user.id)
        .order_by(desc(AutomationRun.created_at)).limit(50)
    )).scalars().all()

    def _state(raw: str) -> dict:
        try:
            parsed = json.loads(raw or "{}")
        except (ValueError, TypeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}

    return {"runs": [
        {"id": r.id, "status": r.status, "changed": r.changed,
         "model_invoked": r.model_invoked,
         "state_before": _state(r.state_before_json),
         "state_after": _state(r.state_after_json),
         "diff": r.diff_text, "detail": r.detail,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]}


@router.get("/briefing/today")
async def daily_brief_today(timezone: str | None = None,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """P8-CHAT-2 daily brief on demand (deterministic, no model call)."""
    from ..automations import automation_zone, compose_daily_brief

    if timezone is not None and automation_zone(timezone) is None:
        raise HTTPException(
            status_code=422,
            detail="timezone must be an IANA name like Asia/Kolkata.")
    return await compose_daily_brief(db, user.id, tz_name=timezone)
