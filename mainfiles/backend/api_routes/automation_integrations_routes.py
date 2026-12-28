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

from fastapi import Depends, HTTPException, Request
from pydantic import ConfigDict, StrictBool
from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..automation_integrations import (
    AutomationIntegration,
    IntegrationPostAttempt,
    build_result_payload,
    validate_integration,
)
from backend.automation_integrations import normalize_integration_type
from ..database import get_db
from ..run_guardrails import RunTrigger
from backend.single_call_once import KeyedIn, PreEffectRefusal, run_create_once
from .common import (
    refuse_duplicate_body_keys,
    refuse_unknown_query,
    router,
)


class IntegrationIn(KeyedIn):
    # RAG-E: unknown details were silently dropped.
    model_config = ConfigDict(extra="forbid")

    type: str  # slack | github | webhook_out
    name: str = ""
    target: str = ""
    # The credential (Slack webhook URL / GitHub PAT / HMAC key).
    # Create: required for slack/github, optional for webhook_out.
    # Update: omit/empty to keep the stored secret.
    secret: str | None = None
    trigger_id: str | None = None
    # RV-D born-off floor: a new connection starts off (the screen
    # promises it; automations/workflows/triggers already do).
    # Omitted on create means off; omitted on update keeps the
    # current switch — never silently flips it either way.
    enabled: StrictBool | None = None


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


def _check_name_target(payload: IntegrationIn) -> None:
    """Refuse an over-long name/target plainly (P51B117-F).

    The page caps both (200 / 500); the route used to cut a
    longer one silently, so what was saved was not what was
    typed.
    """
    if len((payload.name or "").strip()) > 200:
        raise HTTPException(
            status_code=422,
            detail="That name is too long — keep it to 200 "
                   "characters or fewer.")
    if len((payload.target or "").strip()) > 500:
        raise HTTPException(
            status_code=422,
            detail="That address is too long — keep it to 500 "
                   "characters or fewer.")


async def _check_trigger(db: AsyncSession, user_id: str,
                         trigger_id: str | None) -> None:
    if not trigger_id:
        return
    row = await db.get(RunTrigger, trigger_id)
    if not row or row.user_id != user_id:
        raise HTTPException(
            status_code=422,
            detail="That trigger could not be found. Choose a "
                   "trigger from the list, or leave it empty so "
                   "every triggered run posts here.")


@router.post("/automation-integrations", status_code=201)
async def create_integration(request: Request, payload: IntegrationIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    # RAL-E: a repeated JSON key kept the last value
    # silently; refuse before any effect.
    await refuse_duplicate_body_keys(
        request,
        "That detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")

    """P41-AUTO-AGENT: one integration per intent — a retry used
    to create a second enabled integration posting every run
    result twice. Validation/trigger refusals are pre-claim; the
    secret is never in any answer or stored replay."""
    err = validate_integration(payload.type, payload.target,
                               payload.secret, payload.trigger_id)
    if err:
        raise HTTPException(status_code=422, detail=err)
    _check_name_target(payload)
    kind = normalize_integration_type(payload.type)

    async def _produce():
        # Inside the claim (P41): replay survives trigger deletion;
        # first-run refusal releases the intent.
        try:
            await _check_trigger(db, user.id, payload.trigger_id)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, str(exc.detail)) from exc
        row = AutomationIntegration(
            id=f"intg-{uuid.uuid4().hex[:12]}", user_id=user.id,
            type=kind, name=(payload.name or "").strip() or kind,
            target=(payload.target or "").strip(),
            trigger_id=payload.trigger_id,
            enabled=bool(payload.enabled),
            created_at=datetime.now(UTC))
        row.set_secret(payload.secret)
        db.add(row)
        await db.commit()
        return _integration_out(row)

    return await run_create_once(
        user.id, scope="automation-integration-create",
        label="integration", kind="automation",
        key=payload.idempotency_key, produce=_produce)


@router.get("/automation-integrations")
async def list_integrations(request: Request,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    # FIX48-D: light list — the full entity hauled every row's
    # secret ciphertext into memory just to answer secret_set
    # (100 rows x 20 KB legacy ciphertext in the bench: ~2.2 MB
    # peak for a 24 KB payload). The boolean is computed in SQL;
    # the ciphertext never leaves SQLite on a list load. Payload
    # identical; detail/create/update unchanged.
    rows = (await db.execute(
        select(AutomationIntegration.id, AutomationIntegration.type,
               AutomationIntegration.name, AutomationIntegration.target,
               AutomationIntegration.trigger_id,
               AutomationIntegration.enabled,
               (AutomationIntegration.secret_encrypted.is_not(None)
                & (func.length(
                    AutomationIntegration.secret_encrypted) > 0))
               .label("secret_set"),
               AutomationIntegration.created_at,
               AutomationIntegration.updated_at)
        .where(AutomationIntegration.user_id == user.id)
        .order_by(desc(AutomationIntegration.created_at))
    )).all()
    # RAK-E: state the exact total beside the whole list.
    return {"total": len(rows), "has_more": False,
            "integrations": [{
        "id": r.id, "type": r.type, "name": r.name,
        "target": r.target, "trigger_id": r.trigger_id,
        "enabled": r.enabled, "secret_set": bool(r.secret_set),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    } for r in rows]}


@router.get("/automation-integrations/{integration_id}")
async def get_integration(integration_id: str, request: Request,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Integration not found")
    return _integration_out(row)


@router.put("/automation-integrations/{integration_id}")
async def update_integration(request: Request, integration_id: str, payload: IntegrationIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    # RAL-E: a repeated JSON key kept the last value
    # silently; refuse before any effect.
    await refuse_duplicate_body_keys(
        request,
        "That detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")

    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Integration not found")
    if normalize_integration_type(payload.type) != row.type:
        raise HTTPException(
            status_code=422,
            detail="The kind of connection cannot be changed. "
                   "Delete this one and create a new connection "
                   "instead.")
    snapshot = {f: getattr(row, f) for f in (
        "type", "name", "target", "secret_encrypted", "trigger_id",
        "enabled")}
    # On update, an omitted/empty secret keeps the stored one — so
    # validate without requiring a secret when none is supplied.
    supplied = (payload.secret or "").strip()
    err = validate_integration(
        payload.type, payload.target,
        supplied if supplied else None,
        payload.trigger_id, secret_required=False)
    if err:
        raise HTTPException(status_code=422, detail=err)
    _check_name_target(payload)
    await _check_trigger(db, user.id, payload.trigger_id)
    values = {
        "name": (payload.name or "").strip() or row.type,
        "target": (payload.target or "").strip(),
        "trigger_id": payload.trigger_id,
        # RV-D: omitted switch keeps the current state.
        "enabled": (bool(row.enabled) if payload.enabled is None
                    else bool(payload.enabled)),
    }
    if supplied:
        from backend.security import encrypt_field  # noqa: PLC0415

        values["secret_encrypted"] = encrypt_field(supplied)
    clauses = []
    for field, value in snapshot.items():
        column = getattr(AutomationIntegration, field)
        clauses.append(column.is_(None) if value is None
                       else column == value)
    result = await db.execute(
        update(AutomationIntegration)
        .where(AutomationIntegration.id == integration_id,
               AutomationIntegration.user_id == user.id, *clauses)
        .values(**values))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This integration changed while you were editing "
                   "it; reload and try again.")
    await db.commit()
    await db.refresh(row)
    return _integration_out(row)


@router.delete("/automation-integrations/{integration_id}")
async def delete_integration(integration_id: str, request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That delete detail is not understood — nothing was deleted.")

    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="That connection could not be found. It may have been deleted.")
    from sqlalchemy import delete

    from ..undo_journal import automation_integration_snapshot, journal_add
    entry = await journal_add(
        db, user.id, action="delete_automation_integration",
        surface="work.automations",
        label=f"Deleted connection '{row.name}'",
        inverse_kind="automation_integration_restore",
        payload={"mode": "recreate", "integration_id": row.id,
                 "integration": automation_integration_snapshot(row)},
        actor="user")
    await db.execute(delete(IntegrationPostAttempt).where(
        IntegrationPostAttempt.integration_id == integration_id))
    await db.delete(row)
    await db.commit()
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.get("/automation-integrations/{integration_id}/attempts")
async def list_attempts(integration_id: str, request: Request,
                        limit: int = 50, offset: int = 0,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, {"limit", "offset"},
        "That detail is not understood — reload the page and try again.")
    # RAL-E: the fixed 50-row page stated has_more with no way
    # to reach older attempts; limit/offset page it plainly.
    if limit < 1 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 attempt at a time, from "
                   "the beginning of the list or later.")
    limit = min(limit, 200)
    offset = min(offset, 100_000_000)
    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Integration not found")
    rows = (await db.execute(
        select(IntegrationPostAttempt).where(
            IntegrationPostAttempt.integration_id == integration_id)
        .order_by(desc(IntegrationPostAttempt.created_at),
                  desc(IntegrationPostAttempt.id))
        .limit(limit).offset(offset)
    )).scalars().all()
    # RAJ-E: the 50-row cap cut older attempts silently;
    # state the exact total beside the page.
    total = await db.scalar(
        select(func.count(IntegrationPostAttempt.id)).where(
            IntegrationPostAttempt.integration_id
            == integration_id)) or 0
    return {"integration_id": integration_id,
            "attempts": [_attempt_out(r) for r in rows],
            "total": total,
            "has_more": offset + len(rows) < total,
            "limit": limit, "offset": offset}


class IntegrationTestIn(KeyedIn):
    # RAI-E: unknown details were silently dropped, so a
    # refusal-shaped key still posted the test event.
    model_config = ConfigDict(extra="forbid")


@router.post("/automation-integrations/{integration_id}/test")
async def test_integration(request: Request, integration_id: str,
                           payload: IntegrationTestIn | None = None,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    # RAL-E: a repeated JSON key kept the last value
    # silently; refuse before any effect.
    await refuse_duplicate_body_keys(
        request,
        "That detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")

    """Post a ``test`` event through the integration's own sender.

    Same sender, same bounded retries, same attempt record as a run
    post — only the payload event differs, so a green Test proves
    the integration can actually deliver. ``run_id`` is None: this
    is not a run result.

    P41-AUTO-AGENT: one external post per intent — a double-click
    or lost response used to post the test event again. Disabled
    refuses pre-claim; error text in the answer/replay is
    secret-scrubbed by the shared helper.
    """
    row = await db.get(AutomationIntegration, integration_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Integration not found")
    # Post to THIS integration only (post_run_result would fan out to
    # every matching integration for the account — wrong for a Test).
    from ..automation_integrations import _post_once

    async def _produce():
        # Inside the claim (P41): disabling after a test post does
        # not turn its replay into a 409; a first run while
        # disabled is a pre-effect refusal, intent released.
        await db.refresh(row)
        if not row.enabled:
            raise PreEffectRefusal(
                409, "This connection is switched off. Switch "
                     "it on, then try the test again.")
        event = build_result_payload(
            run_id=None, trigger_id=row.trigger_id, status="ok",
            event="test")
        result = await _post_once(
            db, row, event, run_id=None, trigger_id=row.trigger_id,
            status="ok")
        return {"integration_id": integration_id, **result,
                "payload": event}

    return await run_create_once(
        user.id, scope=f"automation-integration-test-{integration_id}",
        label="integration test", kind="automation",
        key=payload.idempotency_key if payload else None,
        produce=_produce, status_code=200)
