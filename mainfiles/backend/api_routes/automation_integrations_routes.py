"""
api_routes/automation_integrations_routes.py — P3-29 automation
integrations API (Sangam-native; no external product names in the API).

* Integrations: per-account Slack / GitHub / webhook-out records
  (``/automation-integrations``). Secrets are stored encrypted
  (Fernet, the ProviderKey pattern) and are NEVER returned — list
  and detail responses carry only ``secret_set: bool``. A secret is
  replaced only when the request supplies a new non-empty one.
* Attempts: the recorded post attempts for one integration
  (``/automation-integrations/{id}/attempts``).
* Test: post a ``test`` event through the integration's own sender
  and record the attempt (``/.../{id}/test``).
"""
import uuid
from datetime import datetime, UTC

from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..automation_integrations import (
    AutomationIntegration,
    IntegrationPostAttempt,
    build_result_payload,
    validate_integration,
)
from ..database import get_db
from ..run_guardrails import RunTrigger
from .common import router


class IntegrationIn(BaseModel):
    type: str  # slack | github | webhook_out
    name: str = ""
    target: str = ""
    # The credential (Slack webhook URL / GitHub PAT / HMAC key).
    # Create: required for slack/github, optional for webhook_out.
    # Update: omit/empty to keep the stored secret.
    secret: str | None = None
    trigger_id: str | None = None
    enabled: bool = True


def _integration_out(row: AutomationIntegration) -> dict:
    # Never the secret, never the ciphertext — only "a secret is set".
    return {
        "id": row.id, "type": row.type, "name": row.name,
        "target": row.target, "trigger_id": row.trigger_id,
        "enabled": row.enabled, "secret_set": row.secret_set,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _attempt_out(row: IntegrationPostAttempt) -> dict:
    return {
        "id": row.id, "integration_id": row.integration_id,
        "run_id": row.run_id, "trigger_id": row.trigger_id,
        "run_status": row.run_status, "status": row.status,
        "attempts": row.attempts, "http_status": row.http_status,
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "completed_at": (row.completed_at.isoformat()
                         if row.completed_at else None),
    }


async def _check_trigger(db: AsyncSession, user_id: str,
                         trigger_id: str | None) -> None:
    if not trigger_id:
        return
    row = await db.get(RunTrigger, trigger_id)
    if not row or row.user_id != user_id:
        raise HTTPException(status_code=422,
                            detail="Trigger not found.")


@router.post("/automation-integrations", status_code=201)
async def create_integration(payload: IntegrationIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    err = validate_integration(payload.type, payload.target,
                               payload.secret, payload.trigger_id)
    if err:
        raise HTTPException(status_code=422, detail=err)
    await _check_trigger(db, user.id, payload.trigger_id)
    row = AutomationIntegration(
        id=f"intg-{uuid.uuid4().hex[:12]}", user_id=user.id,
        type=payload.type, name=(payload.name or "").strip()[:200]
        or payload.type,
        target=(payload.target or "").strip()[:500],
        trigger_id=payload.trigger_id,
        enabled=bool(payload.enabled),
        created_at=datetime.now(UTC))
    row.set_secret(payload.secret)
    db.add(row)
    await db.commit()
    return _integration_out(row)


@router.get("/automation-integrations")
async def list_integrations(db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    rows = (await db.execute(
        select(AutomationIntegration).where(
            AutomationIntegration.user_id == user.id)
        .order_by(desc(AutomationIntegration.created_at))
    )).scalars().all()
    return {"integrations": [_integration_out(r) for r in rows]}


@router.get("/automation-integrations/{integration_id}")
async def get_integration(integration_id: str,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Integration not found")
    return _integration_out(row)


@router.put("/automation-integrations/{integration_id}")
async def update_integration(integration_id: str, payload: IntegrationIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Integration not found")
    if payload.type != row.type:
        raise HTTPException(
            status_code=422,
            detail="An integration's type cannot change; delete and recreate it.")
    # On update, an omitted/empty secret keeps the stored one — so
    # validate without requiring a secret when none is supplied.
    supplied = (payload.secret or "").strip()
    err = validate_integration(
        payload.type, payload.target,
        supplied if supplied else None,
        payload.trigger_id, secret_required=False)
    if err:
        raise HTTPException(status_code=422, detail=err)
    await _check_trigger(db, user.id, payload.trigger_id)
    row.name = (payload.name or "").strip()[:200] or row.type
    row.target = (payload.target or "").strip()[:500]
    row.trigger_id = payload.trigger_id
    row.enabled = bool(payload.enabled)
    if supplied:
        row.set_secret(supplied)
    await db.commit()
    return _integration_out(row)


@router.delete("/automation-integrations/{integration_id}")
async def delete_integration(integration_id: str,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Integration not found")
    from sqlalchemy import delete

    await db.execute(delete(IntegrationPostAttempt).where(
        IntegrationPostAttempt.integration_id == integration_id))
    await db.delete(row)
    await db.commit()
    return {"ok": True}


@router.get("/automation-integrations/{integration_id}/attempts")
async def list_attempts(integration_id: str,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Integration not found")
    rows = (await db.execute(
        select(IntegrationPostAttempt).where(
            IntegrationPostAttempt.integration_id == integration_id)
        .order_by(desc(IntegrationPostAttempt.created_at)).limit(50)
    )).scalars().all()
    return {"integration_id": integration_id,
            "attempts": [_attempt_out(r) for r in rows]}


@router.post("/automation-integrations/{integration_id}/test")
async def test_integration(integration_id: str,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Post a ``test`` event through the integration's own sender.

    Same sender, same bounded retries, same attempt record as a run
    post — only the payload event differs, so a green Test proves
    the integration can actually deliver. ``run_id`` is None: this
    is not a run result.
    """
    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Integration not found")
    if not row.enabled:
        raise HTTPException(status_code=409,
                            detail="Integration is disabled.")
    # Post to THIS integration only (post_run_result would fan out to
    # every matching integration for the account — wrong for a Test).
    from ..automation_integrations import _post_once

    payload = build_result_payload(
        run_id=None, trigger_id=row.trigger_id, status="ok", event="test")
    result = await _post_once(
        db, row, payload, run_id=None, trigger_id=row.trigger_id,
        status="ok")
    return {"integration_id": integration_id, **result,
            "payload": payload}
