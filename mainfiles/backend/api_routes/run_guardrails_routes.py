"""
api_routes/run_guardrails_routes.py — P3-3 run guardrails API.

* Budgets: per-agent / per-project / global token + spend caps with a
  spend ledger (``/run-budgets``).
* Triggers: scheduled routines — cron / webhook / API — with
  concurrency + catch-up policies (``/run-triggers``). Triggers are
  created DISABLED and the scheduler is env-gated off by default, so
  nothing runs on a schedule the user did not ask for.
* Permission inbox: durable pending approvals that survive restart
  (``/approvals/pending``, ``/approvals/{id}/decide``).
* Tool-call journal read: exactly-once record per run
  (``/runs/{run_id}/tool-journal``).

Sangam-native; no external product names in the API.
"""
import json
import secrets
from contextlib import suppress
import uuid
from datetime import datetime, UTC

from backend.agent_approval_models import pending_approvals_etag
from backend.conditional_json import conditional_json, not_modified
from backend.plan_annotation import apply_annotations
from backend.run_board import EDITED_PREFIX
from backend.run_events import publish_run_event
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import case, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..hooks import AgentApproval, transition_approval_row
from ..models import AgentRun
from ..run_guardrails import (
    BUDGET_SCOPES,
    RunBudget,
    _reserved_sums,
    RunTrigger,
    ToolCallJournal,
    fire_trigger_now,
    new_webhook_token,
    next_cron_fire,
    trigger_timezone,
    validate_trigger,
)
from backend.single_call_once import KeyedIn, PreEffectRefusal, run_create_once
from ..token_hash import hash_token
from .common import public_router, router
from ..jsonutil import loads_or  # P30-PERF: corrupt-blob-safe stored JSON


# ---------------------------------------------------------------- budgets

class BudgetIn(KeyedIn):
    scope: str  # agent | project | global
    scope_id: str = ""
    # P30-AUTO-AGENT: bounded — an infinite cap (JSON 1e999)
    # passed ge=0 and stored a hard stop that could never fire.
    token_cap: int = Field(default=0, ge=0, le=10**12)
    cost_cap_usd: float = Field(default=0.0, ge=0.0, le=10**9)
    warn_fraction: float = Field(default=0.8, ge=0.0, le=1.0)
    hard_stop: StrictBool = True  # FIX48-B


def _budget_out(row: RunBudget) -> dict:
    return {
        "id": row.id, "scope": row.scope, "scope_id": row.scope_id,
        "token_cap": row.token_cap, "cost_cap_usd": row.cost_cap_usd,
        "warn_fraction": row.warn_fraction, "hard_stop": row.hard_stop,
        "spent_tokens": row.spent_tokens,
        "spent_cost_usd": row.spent_cost_usd,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _cas_where(model, snapshot: dict):
    """Conditional-transition predicates on the exact row read
    (P41): a change landing between read and write makes the
    UPDATE match nothing, so the loser answers 409 instead of
    silently overwriting the winner."""
    clauses = []
    for field, value in snapshot.items():
        column = getattr(model, field)
        clauses.append(column.is_(None) if value is None
                       else column == value)
    return clauses


@router.post("/run-budgets", status_code=201)
async def create_budget(payload: BudgetIn, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    if payload.scope not in BUDGET_SCOPES:
        raise HTTPException(status_code=422,
                            detail="That budget scope is not supported. "
                            "Choose what this budget covers.")  # P51B63-B
    scope_id = "" if payload.scope == "global" else payload.scope_id.strip()

    async def _produce():
        # Inside the claim: a same-intent replay never re-checks,
        # a genuinely duplicate scope is a pre-effect 409 that
        # releases the intent (P41).
        existing = (await db.execute(
            select(RunBudget).where(
                RunBudget.user_id == user.id,
                RunBudget.scope == payload.scope,
                RunBudget.scope_id == scope_id,
            )
        )).scalars().first()
        if existing is not None:
            raise PreEffectRefusal(
                409, "A budget already exists for this scope.")
        row = RunBudget(
            id=f"bud-{uuid.uuid4().hex[:12]}", user_id=user.id,
            scope=payload.scope, scope_id=scope_id,
            token_cap=payload.token_cap, cost_cap_usd=payload.cost_cap_usd,
            warn_fraction=payload.warn_fraction, hard_stop=payload.hard_stop,
            created_at=datetime.now(UTC))
        db.add(row)
        await db.commit()
        return _budget_out(row)

    return await run_create_once(
        user.id, scope=f"run-budget-create-{payload.scope}-{scope_id}",
        label="budget", kind="budget", key=payload.idempotency_key,
        produce=_produce)


@router.get("/run-budgets")
async def list_budgets(db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    rows = (await db.execute(
        select(RunBudget).where(RunBudget.user_id == user.id)
        .order_by(desc(RunBudget.created_at))
    )).scalars().all()
    # P30-AUTO-AGENT: in-flight reservations are part of the
    # honest picture — spent alone understates what concurrent
    # runs have already committed against the cap.
    reserved = await _reserved_sums(db, [r.id for r in rows])
    budgets = []
    for row in rows:
        out = _budget_out(row)
        out["reserved_tokens"], out["reserved_cost_usd"] = \
            reserved.get(row.id, (0, 0.0))
        budgets.append(out)
    return {"budgets": budgets}


@router.get("/run-budgets/{budget_id}")
async def get_budget(budget_id: str, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    row = await db.get(RunBudget, budget_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Budget not found")
    out = _budget_out(row)
    out["reserved_tokens"], out["reserved_cost_usd"] = (
        await _reserved_sums(db, [row.id])).get(row.id, (0, 0.0))
    return out


@router.put("/run-budgets/{budget_id}")
async def update_budget(budget_id: str, payload: BudgetIn,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    row = await db.get(RunBudget, budget_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Budget not found")
    if payload.scope != row.scope or (
            payload.scope != "global"
            and payload.scope_id.strip() != row.scope_id):
        raise HTTPException(status_code=422,
                            detail="A budget's scope cannot change; delete and recreate it.")
    snapshot = {f: getattr(row, f) for f in (
        "scope", "scope_id", "token_cap", "cost_cap_usd",
        "warn_fraction", "hard_stop", "spent_tokens", "spent_cost_usd")}
    result = await db.execute(
        update(RunBudget)
        .where(RunBudget.id == budget_id,
               RunBudget.user_id == user.id,
               *_cas_where(RunBudget, snapshot))
        .values(token_cap=payload.token_cap,
                cost_cap_usd=payload.cost_cap_usd,
                warn_fraction=payload.warn_fraction,
                hard_stop=payload.hard_stop))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This budget changed while you were editing it; "
                   "reload and try again.")
    await db.commit()
    await db.refresh(row)
    return _budget_out(row)


@router.delete("/run-budgets/{budget_id}")
async def delete_budget(budget_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    row = await db.get(RunBudget, budget_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Budget not found")
    await db.delete(row)
    await db.commit()
    return {"ok": True}


@router.post("/run-budgets/{budget_id}/reset")
async def reset_budget(budget_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Zero a budget's spend ledger (caps and policy are untouched).

    P41: conditional on the exact spend read — spend landing
    between read and reset is never wiped by a stale reset; the
    loser answers 409 and the new spend survives."""
    row = await db.get(RunBudget, budget_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Budget not found")
    result = await db.execute(
        update(RunBudget)
        .where(RunBudget.id == budget_id,
               RunBudget.user_id == user.id,
               RunBudget.spent_tokens == row.spent_tokens,
               RunBudget.spent_cost_usd == row.spent_cost_usd)
        .values(spent_tokens=0, spent_cost_usd=0.0))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="New spend landed while resetting; reload and "
                   "try again so it is not wiped unseen.")
    await db.commit()
    await db.refresh(row)
    return _budget_out(row)


# ---------------------------------------------------------------- triggers

class TriggerIn(KeyedIn):
    # RAG-E: unknown details were silently dropped.
    model_config = ConfigDict(extra="forbid")

    name: str
    kind: str  # cron | webhook | api
    target_kind: str = "automation"  # automation | agent_task
    target_id: str | None = None
    config: dict = {}
    cron_expr: str | None = None
    # RW-D: omitted on create means off (never fires until turned
    # on); omitted on update keeps the current switch.
    enabled: StrictBool | None = None
    concurrency_policy: str = "skip"
    catchup_policy: str = "skip"


def _payload_timezone(payload: TriggerIn) -> str | None:
    """Raw config timezone for validation (Round R-C): an invalid
    zone must refuse plainly, never silently fall back to UTC."""
    raw = (payload.config or {}).get("timezone")
    return raw.strip() if isinstance(raw, str) and raw.strip() else None


def _check_trigger_payload(payload: TriggerIn) -> None:
    """RAD-E: a wrong-shape timezone (a list, a number) read as
    "no timezone", so a 9am India trigger silently fired at 9am
    UTC; a long name was cut to 200 and a list/oversize task
    saved whole to fail (or ride the phone) later. Refuse
    plainly, like automations already do. An empty timezone
    still means world time (UTC), as the form promises."""
    if not payload.name.strip():
        raise HTTPException(status_code=422,
                            detail="Give the trigger a name.")
    if len(payload.name.strip()) > 200:
        raise HTTPException(
            status_code=422,
            detail="That name is too long — keep it to 200 "
                   "characters or fewer.")
    config = payload.config or {}
    # RAG-E: a misspelt config key ("timezome") was kept but
    # never read, so 9am India fired at 9am UTC.
    if set(config) - {"task", "timezone", "model", "project_id"}:
        raise HTTPException(
            status_code=422,
            detail="That trigger detail was not understood — "
                   "check the trigger and save again, so "
                   "nothing was saved.")
    tz_raw = config.get("timezone")
    if tz_raw is not None and tz_raw != "":
        from ..automations import canonical_automation_timezone

        # RAG-E: lowercase/Windows zone names automations
        # read were refused here; one spelling, one reading.
        if not isinstance(tz_raw, str) or not tz_raw.strip() \
                or len(tz_raw) > 64 \
                or canonical_automation_timezone(tz_raw) is None:
            raise HTTPException(
                status_code=422,
                detail="That timezone was not understood — write "
                       "it like Asia/Kolkata, or leave it empty "
                       "for world time (UTC).")
    # RAF-E: store the plain timezone name (IST ->
    # Asia/Kolkata) so the card says India time plainly; a
    # wrong-shape model/project choice refuses at save time
    # instead of silently falling back when fired.
    if isinstance(tz_raw, str) and tz_raw.strip():
        from ..automations import canonical_automation_timezone

        canonical = canonical_automation_timezone(tz_raw)
        if canonical is not None:
            payload.config = {**config, "timezone": canonical}
            config = payload.config
    for key, label, limit in (
            ("model", "model", 200),
            ("project_id", "project", 128)):
        value = config.get(key)
        if value is not None and (not isinstance(value, str)
                                  or not value.strip()
                                  or len(value) > limit):
            raise HTTPException(
                status_code=422,
                detail=f"Choose the {label} by its name, as "
                       "plain text — that choice was not "
                       "understood, so nothing was saved.")
    task = config.get("task")
    if task is not None and (not isinstance(task, str)
                             or len(task) > 20000):
        raise HTTPException(
            status_code=422,
            detail="That trigger task is too long — keep it to "
                   "20,000 characters or fewer, written as "
                   "plain text.")


def _check_trigger_target(payload: TriggerIn, enabled: bool) -> None:
    """RAE-E: a switched-on trigger aimed at no automation,
    or an agent task with no task text, was born-dead — it
    could only fail when fired, on schedule. The form already
    refuses both; switching one on now does too. A switched-off
    draft may stay incomplete for the owner to finish (the
    PAT draft shape). Called after the PAT guard so a token
    still hears the authority refusal first."""
    if not enabled:
        return
    if payload.target_kind == "automation" \
            and not (payload.target_id or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Choose the automation this trigger starts.")
    if payload.target_kind == "agent_task":
        task = (payload.config or {}).get("task")
        if not isinstance(task, str) or not task.strip():
            raise HTTPException(
                status_code=422,
                detail="Write what the agent should do — this "
                       "trigger has no task text to run.")


async def _scheduler_enabled(db) -> bool:
    from ..scheduled_runs import enabled

    return await enabled(db)


def _trigger_out(row: RunTrigger, scheduler: bool = False) -> dict:
    return {
        "id": row.id, "name": row.name, "kind": row.kind,
        "target_kind": row.target_kind, "target_id": row.target_id,
        "config": loads_or(row.config_json, {}),
        "cron_expr": row.cron_expr, "enabled": row.enabled,
        # Refine F scheduler truth: a cron trigger with the
        # scheduler off will not fire; webhook/API triggers fire
        # when called and need no scheduler.
        "scheduler_enabled": scheduler,
        "effectively_enabled": bool(row.enabled) and (
            row.kind != "cron" or scheduler),
        "concurrency_policy": row.concurrency_policy,
        "catchup_policy": row.catchup_policy,
        "webhook_token_set": bool(row.webhook_token_hash),
        "last_fired_at": row.last_fired_at.isoformat() if row.last_fired_at else None,
        "next_fire_at": row.next_fire_at.isoformat() if row.next_fire_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _pat_trigger_guard(request: Request, payload: TriggerIn,
                       enabled: bool) -> None:
    """FIX13-SEC: a PAT may draft a disabled trigger; enabling one
    is scheduled execution outliving the token, and a webhook
    trigger mints a shown-once credential that fires it."""
    from ..account_security import request_is_pat

    if request_is_pat(request) and (enabled
                                    or payload.kind == "webhook"):
        raise HTTPException(
            status_code=403,
            detail="An API token cannot enable a trigger or create "
                   "a webhook trigger — save a disabled draft for "
                   "the owner to review and switch on.")


@router.post("/run-triggers", status_code=201)
async def create_trigger(payload: TriggerIn, request: Request,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """P41-AUTO-AGENT: one trigger per intent — a double-click or
    lost response used to create a second (possibly enabled)
    trigger firing the same schedule, and the shown-once webhook
    token of the first was lost. Validation/target refusals are
    pre-claim; the raw token rides the shown-once channel to the
    winner only and is never stored for replay."""
    _check_trigger_payload(payload)
    err = validate_trigger(payload.kind, payload.cron_expr,
                           payload.target_kind, payload.concurrency_policy,
                           payload.catchup_policy,
                           _payload_timezone(payload))
    if err:
        raise HTTPException(status_code=422, detail=err)
    _pat_trigger_guard(request, payload, bool(payload.enabled))
    _check_trigger_target(payload, bool(payload.enabled))
    shown_once: dict = {}

    async def _produce():
        # Inside the claim (P41): a replay answers even if the
        # target was later deleted; a first run with a missing
        # target is a pre-effect refusal, intent released.
        if payload.target_kind == "automation" and payload.target_id:
            from ..models import Automation

            auto = await db.get(Automation, payload.target_id)
            if not auto or auto.user_id != user.id:
                raise PreEffectRefusal(
                    422, "Target automation not found.")
        now = datetime.now(UTC)
        row = RunTrigger(
            id=f"trg-{uuid.uuid4().hex[:12]}", user_id=user.id,
            name=payload.name.strip()[:200], kind=payload.kind,
            target_kind=payload.target_kind, target_id=payload.target_id,
            config_json=json.dumps(payload.config or {}),
            cron_expr=payload.cron_expr,
            enabled=bool(payload.enabled),
            concurrency_policy=payload.concurrency_policy,
            catchup_policy=payload.catchup_policy,
            next_fire_at=(next_cron_fire(
                              payload.cron_expr, now,
                              trigger_timezone(payload.config))
                          if payload.kind == "cron" else None),
            created_at=now)
        if payload.kind == "webhook":
            raw_token, token_hash = new_webhook_token()
            row.webhook_token_hash = token_hash
            # Returned once, at creation — the raw token is never
            # stored, and a replay cannot re-show it.
            shown_once["webhook_token"] = raw_token
            shown_once["webhook_url"] = (
                f"/api/run-triggers/{row.id}/webhook?token={raw_token}")
        db.add(row)
        await db.commit()
        return _trigger_out(row, await _scheduler_enabled(db))

    return await run_create_once(
        user.id, scope="run-trigger-create", label="trigger",
        kind="automation", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once)


@router.get("/run-triggers")
async def list_triggers(db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    # FIX48-D: light list — every row hauled, parsed and shipped
    # its whole config_json (unbounded dict; 100 triggers in the
    # bench: 2.54 MB payload) plus the webhook token hash, for a
    # screen showing the first 50 cards with task[:60]. ``config``
    # is omitted, not emptied/truncated (a truncated config PUT
    # back would silently shrink the task); ``task_preview`` is
    # the exact 60 chars the card shows, cut in SQL, and the
    # toggle/edit paths load the chosen trigger whole from the
    # detail route first. Detail/create/update unchanged.
    _cfg = RunTrigger.config_json
    task_preview = func.substr(case(
        (func.json_valid(_cfg) == 1,
         case((func.json_type(_cfg, "$.task") == "text",
               func.json_extract(_cfg, "$.task")), else_=None)),
        else_=None), 1, 60).label("task_preview")
    from ..models import Automation

    rows = (await db.execute(
        select(RunTrigger.id, RunTrigger.name, RunTrigger.kind,
               RunTrigger.target_kind, RunTrigger.target_id,
               Automation.name.label("target_name"),
               task_preview, RunTrigger.cron_expr, RunTrigger.enabled,
               case(
                   (func.json_valid(_cfg) == 1,
                    case((func.json_type(_cfg, "$.timezone") == "text",
                          func.json_extract(_cfg, "$.timezone")),
                         else_=None)),
                   else_=None).label("timezone"),
               RunTrigger.concurrency_policy, RunTrigger.catchup_policy,
               (RunTrigger.webhook_token_hash.is_not(None)
                & (RunTrigger.webhook_token_hash != ""))
               .label("webhook_token_set"),
               RunTrigger.last_fired_at, RunTrigger.next_fire_at,
               RunTrigger.created_at)
        .outerjoin(Automation,
                   (Automation.id == RunTrigger.target_id)
                   & (Automation.user_id == user.id))
        .where(RunTrigger.user_id == user.id)
        .order_by(desc(RunTrigger.created_at))
    )).all()
    scheduler = await _scheduler_enabled(db)
    return {"triggers": [{
        "id": r.id, "name": r.name, "kind": r.kind,
        "target_kind": r.target_kind, "target_id": r.target_id,
        "target_name": r.target_name,
        "task_preview": r.task_preview or "",
        "cron_expr": r.cron_expr, "enabled": r.enabled,
        "timezone": r.timezone if isinstance(r.timezone, str) else None,
        "scheduler_enabled": scheduler,
        "effectively_enabled": bool(r.enabled) and (
            r.kind != "cron" or scheduler),
        "concurrency_policy": r.concurrency_policy,
        "catchup_policy": r.catchup_policy,
        "webhook_token_set": bool(r.webhook_token_set),
        "last_fired_at": (r.last_fired_at.isoformat()
                          if r.last_fired_at else None),
        "next_fire_at": (r.next_fire_at.isoformat()
                         if r.next_fire_at else None),
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


@router.get("/run-triggers/{trigger_id}")
async def get_trigger(trigger_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    row = await db.get(RunTrigger, trigger_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Trigger not found")
    return _trigger_out(row, await _scheduler_enabled(db))


@router.put("/run-triggers/{trigger_id}")
async def update_trigger(trigger_id: str, payload: TriggerIn,
                         request: Request,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    row = await db.get(RunTrigger, trigger_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Trigger not found")
    snapshot = {f: getattr(row, f) for f in (
        "name", "kind", "target_kind", "target_id", "config_json",
        "cron_expr", "enabled", "concurrency_policy", "catchup_policy",
        "webhook_token_hash", "last_fired_at", "next_fire_at")}
    _check_trigger_payload(payload)
    err = validate_trigger(payload.kind, payload.cron_expr,
                           payload.target_kind, payload.concurrency_policy,
                           payload.catchup_policy,
                           _payload_timezone(payload))
    if err:
        raise HTTPException(status_code=422, detail=err)
    effective_enabled = bool(row.enabled) \
        if payload.enabled is None else payload.enabled
    _pat_trigger_guard(request, payload, effective_enabled)
    _check_trigger_target(payload, effective_enabled)
    if payload.target_kind == "automation" and payload.target_id:
        # RAE-E: create checked the target exists; an edit
        # could point the trigger at a missing (or someone
        # else's) automation and only fail when fired.
        # RAE judge: no target chosen yet is the born-off draft
        # create allows — it must stay editable (the check above
        # refuses switching it on); only a named target is
        # existence-checked, exactly like create.
        from ..models import Automation

        auto = await db.get(Automation, payload.target_id)
        if not auto or auto.user_id != user.id:
            raise HTTPException(
                status_code=422,
                detail="Choose the automation this trigger "
                       "starts — that one could not be found, "
                       "so nothing was saved.")
    # RAE-E: editing a trigger into a webhook never minted a
    # secret, so its address could never fire (the undo note
    # even says "edit it to make a new secret"). Mint when a
    # webhook has none and show it once; leaving webhook
    # clears the secret so coming back never revives the old
    # address. Saving a webhook that has one keeps it.
    minted_token = None
    if payload.kind == "webhook" and not row.webhook_token_hash:
        minted_token, new_token_hash = new_webhook_token()
    elif payload.kind != "webhook":
        new_token_hash = None
    else:
        new_token_hash = row.webhook_token_hash
    next_fire = (next_cron_fire(payload.cron_expr, datetime.now(UTC),
                                trigger_timezone(payload.config))
                 if payload.kind == "cron" else None)
    result = await db.execute(
        update(RunTrigger)
        .where(RunTrigger.id == trigger_id,
               RunTrigger.user_id == user.id,
               *_cas_where(RunTrigger, snapshot))
        .values(name=payload.name.strip()[:200], kind=payload.kind,
                target_kind=payload.target_kind,
                target_id=payload.target_id,
                config_json=json.dumps(payload.config or {}),
                cron_expr=payload.cron_expr,
                enabled=effective_enabled,
                concurrency_policy=payload.concurrency_policy,
                catchup_policy=payload.catchup_policy,
                webhook_token_hash=new_token_hash,
                next_fire_at=next_fire))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This trigger changed while you were editing it; "
                   "reload and try again.")
    await db.commit()
    await db.refresh(row)
    out = _trigger_out(row, await _scheduler_enabled(db))
    if minted_token:
        out["webhook_token"] = minted_token
        out["webhook_url"] = (
            f"/api/run-triggers/{row.id}/webhook?token={minted_token}")
    return out


@router.delete("/run-triggers/{trigger_id}")
async def delete_trigger(trigger_id: str, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    row = await db.get(RunTrigger, trigger_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="That trigger could not be found. It may have been deleted.")
    from ..undo_journal import journal_add, run_trigger_snapshot
    entry = await journal_add(
        db, user.id, action="delete_run_trigger",
        surface="work.automations",
        label=f"Deleted trigger '{row.name}'",
        inverse_kind="run_trigger_restore",
        payload={"mode": "recreate", "trigger_id": row.id,
                 "trigger": run_trigger_snapshot(row)},
        actor="user")
    await db.delete(row)
    await db.commit()
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.post("/run-triggers/{trigger_id}/fire")
async def fire_trigger(trigger_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Fire a trigger now (manual / API trigger). Works even when the
    trigger is disabled — an explicit fire is a user action, not a
    scheduled run — but the concurrency policy still applies, and a
    manual fire never advances the cron schedule."""
    row = await db.get(RunTrigger, trigger_id)
    if not row or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Trigger not found")
    result = await fire_trigger_now(db, row)
    if not result.get("fired"):
        raise HTTPException(status_code=409, detail=result.get("reason", "not fired"))
    return result


@public_router.post("/run-triggers/{trigger_id}/webhook", status_code=201)
async def webhook_trigger(trigger_id: str, request: Request,
                          token: str | None = None,
                          db: AsyncSession = Depends(get_db)):
    """Webhook trigger: POST with ``?token=<webhook token>`` (or the
    ``X-Trigger-Token`` header). The token is compared against the
    stored hash in constant time; a missing or wrong token is 404 —
    it must not leak that the trigger exists."""
    row = await db.get(RunTrigger, trigger_id)
    if not row or row.kind != "webhook":
        raise HTTPException(status_code=404, detail="Trigger not found")
    supplied = token or request.headers.get("X-Trigger-Token") or ""
    expected = row.webhook_token_hash or ""
    if not supplied or not expected or not secrets.compare_digest(
            hash_token(supplied), expected):
        # 404, not 401: a wrong token must not leak that the trigger
        # exists (same no-leak shape as the workflow webhook).
        raise HTTPException(status_code=404, detail="Trigger not found")
    # SB-01 disabled means disabled: unlike the workflow webhook,
    # this public trigger fired even while switched off. The
    # owner-authenticated fire route stays an explicit owner action;
    # a token holder is not the owner.
    if not row.enabled:
        raise HTTPException(
            status_code=409,
            detail="This trigger is switched off. Switch it on "
                   "before it can run from its webhook.")
    # SB-01 claim-before-effect: a re-delivered webhook carrying an
    # Idempotency-Key fires once; the same key for a different
    # trigger/effect conflicts and fails closed.
    from ..effect_kernel import EFFECT_CLAIMS, effect_summary

    idem = (request.headers.get("idempotency-key") or "").strip()
    claim_key = None
    if idem:
        if len(idem) > 128:
            raise HTTPException(
                status_code=422,
                detail="That repeat-protection key is too long. "
                       "Keep it to 128 characters or fewer.")
        claim_key = f"run-trigger-webhook:{idem}"
        binding = effect_summary(
            "run_trigger_webhook", {"trigger_id": trigger_id})
        verdict = EFFECT_CLAIMS.claim(claim_key, binding.binding_hash)
        if verdict != "claimed":
            raise HTTPException(
                status_code=409,
                detail="That webhook delivery was already received, "
                       "so it was not run again.")
    try:
        result = await fire_trigger_now(db, row)
    except Exception:
        if claim_key:
            EFFECT_CLAIMS.release(claim_key)
        raise
    if not result.get("fired"):
        if claim_key:
            EFFECT_CLAIMS.release(claim_key)
        raise HTTPException(status_code=409, detail=result.get("reason", "not fired"))
    if claim_key:
        EFFECT_CLAIMS.complete(claim_key)
    return result


# ------------------------------------------------------- permission inbox

@router.get("/approvals/pending")
async def list_pending_approvals(request: Request,
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    """The permission inbox: pending approval asks for this account,
    newest first. Rows are durable (AgentApproval) and survive a
    restart; ownership comes from the run they belong to, so rows
    with no run link are never listed (they cannot be attributed).
    """
    # FIX46-D: light-column fingerprint first — an unchanged
    # inbox answers 304 without hauling every args summary or
    # serialising/hashing the body to earn it (see
    # pending_approvals_etag for the exactness argument).
    etag = None
    if request is not None:
        etag = await pending_approvals_etag(db, user.id)
        unchanged = not_modified(request, etag)
        if unchanged is not None:
            return unchanged
    # FIX18-SPEED: light columns + one JOIN — the old shape loaded
    # full AgentRun entities (steps_json/error Text) for id+title.
    # FIX32-C: args_summary capped at 301 chars in SQL — the inbox
    # renders slice(0, 300) plus an ellipsis when longer (runs.js
    # cutArgs), so 301 chars render byte-identically while whole
    # tool args (file bodies, diffs) stay in SQLite.
    rows = (await db.execute(
        select(
            AgentApproval.id, AgentApproval.run_id, AgentApproval.tool,
            func.substr(AgentApproval.args_json, 1, 301)
            .label("args_json"), AgentApproval.status,
            AgentApproval.created_at,
            AgentRun.title.label("run_title"),
        )
        .join(AgentRun, AgentRun.id == AgentApproval.run_id)
        .where(
            AgentApproval.status == "pending",
            AgentRun.user_id == user.id,
        ).order_by(desc(AgentApproval.created_at))
    )).all()
    # P51-PERF-MOBILE: the Runs "Needs you" inbox refreshes on every
    # live event; an unchanged pending set (args summaries can be
    # large) now revalidates by ETag and answers 304/0 B. Payload
    # shape unchanged; any change is a different ETag + full body.
    return conditional_json(request, {"approvals": [
        {"id": r.id, "run_id": r.run_id,
         "run_title": r.run_title or "",
         "tool": r.tool, "args_summary": r.args_json,
         "status": r.status,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]}, etag=etag)


class PlanAnnotationIn(BaseModel):
    step_id: str
    text: str | None = Field(default=None, max_length=500)
    comment: str = Field(default="", max_length=500)
    skipped: bool = False


class DecideIn(BaseModel):
    approved: StrictBool
    # FIX30-BACKEND: bounded — the reason is stored verbatim on the
    # durable row and the edited instruction rides to the waiting
    # stage as direction; both were unbounded (body-cap sized).
    reason: str = Field(default="", max_length=2000)
    # P3-11: reviewer direction supplied with an approval
    # (edit-and-continue). Only honoured on approval and only
    # consumed by a waiting stage gate; a denial wins over any edit.
    edited_instruction: str = Field(default="", max_length=12000)
    # P18-PLAN: per-step plan annotations for a build-stage gate
    # that carries plan steps. Applied against the recorded steps;
    # the annotated plan becomes the reviewer direction.
    plan_annotations: list[PlanAnnotationIn] = Field(
        default_factory=list, max_length=30)


def _gate_plan_direction(row, run, payload: DecideIn,
                         edited: str) -> tuple[str, str]:
    """P18-PLAN: annotated plan -> (reviewer direction, plan status).

    The steps are read back from the gate row (recorded by the run),
    never trusted from the client. Annotations need an approval and
    cannot ride alongside a separate free-text edit (two directions,
    one would be dropped). Raises HTTPException(422) honestly.
    """
    if not payload.approved:
        raise HTTPException(
            status_code=422,
            detail="Plan annotations only apply when approving; "
                   "rejecting the gate stops the run as it is.")
    if edited:
        raise HTTPException(
            status_code=422,
            detail="Send either plan annotations or a free-text "
                   "edit, not both — one direction would be lost.")
    try:
        summary = json.loads(row.args_json or "{}")
    except (TypeError, ValueError, RecursionError):
        summary = {}
    plan_steps = summary.get("plan_steps") \
        if isinstance(summary, dict) else None
    if row.tool != "stage_gate" or not plan_steps:
        raise HTTPException(
            status_code=422,
            detail="This gate has no plan steps to annotate. "
                   "Approve it as it is, or add a free-text edit.")
    try:
        result = apply_annotations(
            task=(run.title if run else "") or "",
            steps=plan_steps, decision="approve",
            annotations=[a.model_dump()
                         for a in payload.plan_annotations])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    direction = result["execution_task"] or ""
    if len(direction) > 12000:
        raise HTTPException(
            status_code=422,
            detail="The annotated plan is too long to pass to "
                   "the build stage; shorten the steps or notes.")
    return direction, result["status"]


@router.post("/approvals/{approval_id}/decide")
async def decide_approval(approval_id: str, payload: DecideIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Decide a pending approval exactly once.

    When the run is still waiting on its live gate, the decision
    wakes it; when the run is gone (restart), the decision is still
    recorded durably and a resumed run sees it. A second decision
    is refused (409) — decisions apply once.
    """
    from ..code_agent import approval_gate_owner, resolve_approval

    row = await db.get(AgentApproval, approval_id)
    if not row:
        raise HTTPException(status_code=404, detail="Approval not found")
    run = None
    if row.run_id:
        run = await db.get(AgentRun, row.run_id)
        if not run or run.user_id != user.id:
            raise HTTPException(status_code=404, detail="Approval not found")
    elif approval_gate_owner(approval_id) != user.id:
        # FIX30-BACKEND: a row with no run link cannot be attributed
        # to an account from the row alone — the pending list never
        # shows it and the always/answer doors 404 it, but decide
        # let ANY signed-in account transition it (and a resumed
        # run would then see that stranger's decision). It stays
        # decidable only while its live gate belongs to the caller,
        # which is the chat flow that created it.
        raise HTTPException(status_code=404, detail="Approval not found")
    if row.status != "pending":
        raise HTTPException(status_code=409,
                            detail=f"Approval already {row.status}; decisions apply once")
    # P3-11: an approved-with-edits decision records the edit in the
    # row reason under the shared prefix, so a gate wait that only
    # sees the durable row (out-of-band decision) can recover it.
    edited = (payload.edited_instruction or "").strip()
    plan_status = None
    if payload.plan_annotations:
        edited, plan_status = _gate_plan_direction(
            row, run, payload, edited)
    row_reason = payload.reason or None
    if payload.approved and edited:
        # A free-text edit keeps its 500-char record cap; an annotated
        # plan is recorded in full (bounded above), or the build
        # stage would silently follow half a plan after a restart.
        cap = 12000 if plan_status else 500
        row_reason = f"{EDITED_PREFIX}{edited[:cap]}"
    # P21-AUTO-AGENT: claim the durable row first (exactly-once
    # transition) and only then wake the live run — two concurrent
    # decisions, or a decision racing the approval timeout, now
    # produce one winner and one honest 409 instead of both
    # "succeeding" with the record flipping to the loser.
    claimed = await transition_approval_row(
        db, approval_id,
        "approved" if payload.approved else "denied",
        row_reason)
    if not claimed:
        raise HTTPException(
            status_code=409,
            detail="Approval already decided; decisions apply once")
    live = resolve_approval(approval_id, payload.approved,
                            reason=payload.reason or None, owner_id=user.id,
                            edited_instruction=edited or None)
    with suppress(Exception):  # fan-out never breaks a decision
        publish_run_event(user.id, "approvals_changed",
                          approval_id=approval_id,
                          decision="approved" if payload.approved else "denied")
    out = {"ok": True, "id": approval_id,
           "status": "approved" if payload.approved else "denied",
           "live_run_woken": live}
    if plan_status:
        out["plan_status"] = plan_status
    return out


# ------------------------------------------------------- tool-call journal

@router.get("/runs/{run_id}/tool-journal")
async def get_tool_journal(run_id: str, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """The persisted tool-call journal for one run: every call's
    idempotency key, tool, and exactly-once status. Argument values
    are never exposed — only their hash."""
    run = await db.get(AgentRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    rows = (await db.execute(
        select(ToolCallJournal).where(ToolCallJournal.run_id == run_id)
        .order_by(ToolCallJournal.created_at)
    )).scalars().all()
    return {"run_id": run_id, "calls": [
        {"key": r.key, "tool": r.tool, "status": r.status,
         "args_hash": r.args_hash,
         "created_at": r.created_at.isoformat() if r.created_at else None,
         "completed_at": r.completed_at.isoformat() if r.completed_at else None}
        for r in rows
    ]}
