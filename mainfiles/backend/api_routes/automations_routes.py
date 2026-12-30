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

from backend.automations import plain_failure_detail
from backend.run_guardrails import (
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    release_run_idempotency,
)
from backend.single_call_once import KeyedIn, run_create_once
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import case, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..automations import (
    canonical_automation_action,
    canonical_automation_timezone,
    compute_next_run,
    config_timezone,
    parse_expires_at,
    validate_automation,
    validate_briefing_config,
    validate_check_config,
)
from ..database import get_db
from ..models import Automation, AutomationRun, BriefingDelivery
from .common import (
    refuse_duplicate_body_keys,
    refuse_unknown_query,
    router,
)


class AutomationIn(KeyedIn):
    # RAG-E: unknown details were silently dropped.
    model_config = ConfigDict(extra="forbid")

    name: str
    trigger: str  # hourly|daily|weekly|weekdays|weekends[@HH:MM]|cron
    action: str  # agent|chat|briefing|backup|dependency-brief
    config: dict = {}  # {task, model, check, max_runs, ...}
    # FIX45-B: enabled:"yes"/1 coerced to an active
    # automation; wrong shape is a plain 422.
    # SB-01 default-off: an automation is never born switched on
    # (AI-drafted automations never auto-activate). RW-D: omitted
    # on create means off; omitted on update keeps the current
    # switch — a rename must never silently pause a schedule.
    enabled: StrictBool | None = None
    expires_at: str | None = None  # ISO datetime or YYYY-MM-DD (end of day UTC)


def _validate(payload: AutomationIn) -> datetime | None:
    """Shared create/update validation; returns parsed expiry."""
    # FIX16: a whitespace-only name saved as a blank row, and a
    # chat/agent automation with no message/task text saved
    # enabled, then failed on schedule ("no message to deliver")
    # — briefing/backup/check configs were already refused at
    # save time; these two were not. A chat automation with a
    # check block may legitimately carry no message (the change
    # diff is the delivery), so only the no-check shape refuses.
    # RAP-E: an action written plainly (" Briefing ") refused
    # while the trigger already reads spaces/case as that
    # choice; store both plainly so the card and the runner
    # see one spelling.
    if isinstance(payload.action, str):
        # RAP judge: "morning/daily briefing" stored plainly.
        payload.action = canonical_automation_action(
            payload.action)
    if isinstance(payload.trigger, str):
        payload.trigger = payload.trigger.strip()
    if not payload.name.strip():
        raise HTTPException(status_code=422,
                            detail="Enter an automation name.")
    if len(payload.name.strip()) > 200:
        # P51B110-F: was silently cut to 200 characters.
        raise HTTPException(
            status_code=422,
            detail="That name is too long — keep it to 200 "
                   "characters or fewer.")
    if payload.action == "agent":
        task = payload.config.get("task") \
            if isinstance(payload.config, dict) else None
        if not isinstance(task, str) or not task.strip():
            raise HTTPException(
                status_code=422,
                detail="Enter what the agent should do — this "
                       "automation has no task text to run.")
    if payload.action == "chat" and isinstance(payload.config, dict):
        # RAL-E: two different messages (message + task) were
        # both kept and only one delivered; the same words
        # said both ways stay welcome.
        _said = {payload.config[key].strip()
                 for key in ("message", "task")
                 if isinstance(payload.config.get(key), str)
                 and payload.config[key].strip()}
        if len(_said) > 1:
            raise HTTPException(
                status_code=422,
                detail="This automation has two different "
                       "messages, so only one would be "
                       "delivered. Keep one message and save "
                       "again — nothing was saved.")
    if payload.action == "chat" and not (
            isinstance(payload.config, dict)
            and payload.config.get("check")):
        message = None
        if isinstance(payload.config, dict):
            for key in ("message", "task"):
                if isinstance(payload.config.get(key), str) \
                        and payload.config[key].strip():
                    message = payload.config[key]
                    break
        if message is None or not message.strip():
            raise HTTPException(
                status_code=422,
                detail="Enter the message this automation "
                       "should deliver.")
    # RAF-E: store the plain timezone name (IST ->
    # Asia/Kolkata) so the card says India time plainly.
    if isinstance(payload.config, dict) \
            and payload.config.get("timezone") is not None:
        canonical = canonical_automation_timezone(
            payload.config.get("timezone"))
        if canonical is not None:
            payload.config = {**payload.config,
                              "timezone": canonical}
    err = validate_automation(payload.trigger, payload.action)
    if err:
        raise HTTPException(status_code=422, detail=err)
    # RAI-E: config keys belonging to another action were kept
    # but never read — a backup destination on a chat
    # automation, a model/budget cap on a deterministic action
    # (no model runs, so the cap capped nothing). Refuse
    # plainly so nothing is believed saved.
    if isinstance(payload.config, dict):
        _common = {"timezone", "check", "max_runs"}
        _by_action = {
            "agent": _common | {
                "task", "model", "budget_usd_per_run",
                "max_model_runs", "max_model_runs_per_day"},
            "chat": _common | {"message", "task"},
            "briefing": _common | {"include"},
            "backup": _common | {
                "destination", "retention", "verify"},
            "dependency-brief": _common | {
                "manifest", "kind", "releases"},
        }
        if set(payload.config) - _by_action.get(
                payload.action, set()):
            raise HTTPException(
                status_code=422,
                detail="One of these automation settings does "
                       "not belong to what this automation "
                       "does, so it would never be used. "
                       "Remove it and save again — nothing "
                       "was saved.")
        if payload.action == "dependency-brief":
            # RAI-E: a list manifest was stringified and a
            # text "releases" was read letter by letter.
            manifest = payload.config.get("manifest")
            kind = payload.config.get("kind")
            releases = payload.config.get("releases")
            if manifest is not None and (
                    not isinstance(manifest, str)
                    or len(manifest) > 100_000):
                raise HTTPException(
                    status_code=422,
                    detail="Paste the dependency list as plain "
                           "text — nothing was saved.")
            if kind is not None and (
                    not isinstance(kind, str)
                    or len(kind.strip()) > 40):
                raise HTTPException(
                    status_code=422,
                    detail="Choose the dependency list kind as "
                           "plain text — nothing was saved.")
            if releases is not None and (
                    not isinstance(releases, list)
                    or len(releases) > 200
                    or any(not isinstance(r, dict)
                           for r in releases)):
                raise HTTPException(
                    status_code=422,
                    detail="List the releases as a list of "
                           "entries — nothing was saved.")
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
    # RAG-E: an explicit empty end date silently meant
    # "never ends"; omitted/null is how no end date is said.
    if isinstance(payload.expires_at, str) \
            and not payload.expires_at.strip():
        raise HTTPException(
            status_code=422,
            detail="Enter the end date as a date like "
                   "2026-12-31, or leave it out for no end "
                   "date — nothing was saved.")
    try:
        expires_at = parse_expires_at(
            payload.expires_at,
            config_timezone(payload.config)
            if isinstance(payload.config, dict) else None)
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=422,
            detail="Enter the end date as a date like "
                   "2026-12-31.") from None
    if expires_at is not None and expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=422,
                            detail="The end date must be in the "
                                   "future — pick a later date.")
    return expires_at


def _serialize(a: Automation, scheduler: bool = False) -> dict:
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
        # SB-01 scheduler truth: shown state = real state.
        "scheduler_enabled": scheduler,
        "effectively_enabled": bool(a.enabled) and scheduler,
        "last_run": a.last_run.isoformat() if a.last_run else None,
        "next_run": a.next_run.isoformat() if a.next_run else None,
        "expires_at": expires_at.isoformat() if expires_at else None,
        "expired": bool(expires_at and expires_at <= datetime.now(UTC)),
        "check_state": check_state,
        "total_runs": a.total_runs or 0,
        "model_runs": a.model_runs or 0,
    }


def _pat_automation_guard(request: Request, enabled: bool) -> None:
    """FIX13-SEC: a PAT may draft a disabled automation for the
    owner to review; enabling one is scheduled execution that
    outlives the token (agent actions run with tools)."""
    from ..account_security import request_is_pat

    if request_is_pat(request) and enabled:
        raise HTTPException(
            status_code=403,
            detail="An API token cannot enable an automation — "
                   "save it disabled for the owner to review and "
                   "switch on.")


class ScheduledRunsIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool


@router.get("/scheduled-runs")
async def get_scheduled_runs(request: Request,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """Round L: plain scheduler state + how to turn it on."""
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    from ..scheduled_runs import state

    return await state(db, user.id)


@router.put("/scheduled-runs")
async def put_scheduled_runs(request: Request, payload: ScheduledRunsIn,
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

    """Owner switch for scheduled runs. Session-only: PAT and
    paired-phone mutations are refused by the account-security /
    effect-kernel guards (execution authority). This alone runs
    nothing — each automation/workflow/trigger must still be
    switched on itself, and send/spend/publish/delete still ask."""
    from ..scheduled_runs import save

    try:
        return await save(db, user.id, payload.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post("/automations", status_code=201)
async def create_automation(payload: AutomationIn, request: Request,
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

    # P40-AUTO-AGENT: validation first (a refusal burns no intent),
    # then one claim per create intent — a double-click or lost
    # response used to create a second enabled automation that
    # fired (and spent) on the same schedule.
    expires_at = _validate(payload)
    _pat_automation_guard(request, bool(payload.enabled))

    async def _produce():
        auto = Automation(
            id=f"auto-{uuid.uuid4().hex[:12]}",
            user_id=user.id,
            name=payload.name.strip()[:200],
            trigger=payload.trigger,
            action=payload.action,
            config_json=json.dumps(payload.config),
            enabled=bool(payload.enabled),
            created_at=datetime.now(UTC),
            expires_at=expires_at,
        )
        auto.next_run = compute_next_run(
            payload.trigger, expires_at,
            tz_name=config_timezone(payload.config))
        db.add(auto)
        await db.commit()
        return {"id": auto.id}

    return await run_create_once(
        user.id, scope="automation-create", label="automation",
        kind="automation", key=payload.idempotency_key,
        produce=_produce)


def _json_field(column, path):
    """One JSON field, corrupt/non-object JSON degrading to None
    (the _serialize loads_or-{} semantics, in SQL)."""
    return case(
        (func.json_valid(column) == 1,
         case((func.json_type(column) == "object",
               func.json_extract(column, path)), else_=None)),
        else_=None)


@router.get("/automations")
async def list_automations(request: Request,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    # FIX35-D: light list — the screen shows name/trigger/action,
    # a check-kind badge and an 80-char last-check excerpt, and
    # edit/toggle load the chosen automation whole from the
    # detail route; but every listed row hauled, parsed and
    # shipped its full config + check_state (100 automations in
    # the bench: 1.59 MB payload, task text and check headers
    # included). Only the shown slices ride the list, extracted
    # in SQL; detail/create/update responses are unchanged.
    rows = (await db.execute(
        select(Automation.id, Automation.name, Automation.trigger,
               Automation.action, Automation.enabled,
               Automation.last_run, Automation.next_run,
               Automation.expires_at, Automation.total_runs,
               Automation.model_runs,
               _json_field(Automation.config_json,
                           "$.check.kind").label("check_kind"),
               _json_field(Automation.config_json,
                           "$.timezone").label("timezone"),
               case(
                   (func.json_valid(Automation.config_json) == 1,
                    func.json_type(Automation.config_json, "$.check")),
                   else_=None).label("check_type"),
               func.substr(_json_field(Automation.check_state_json,
                                       "$.excerpt"), 1, 80)
               .label("check_excerpt"))
        .where(Automation.user_id == user.id)
        .order_by(desc(Automation.created_at))
    )).all()
    from ..scheduled_runs import enabled as _sched

    scheduler = await _sched(db)
    out = []
    for row in rows:
        expires_at = row.expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        config = ({"check": {"kind": row.check_kind}}
                  if row.check_type == "object" else {})
        # RP-C: the card names the schedule's timezone; without
        # this slice an India-time daily read "09:00 UTC".
        if isinstance(row.timezone, str) and row.timezone:
            config["timezone"] = row.timezone
        excerpt = row.check_excerpt
        check_state = ({"excerpt": excerpt}
                       if excerpt not in (None, "") else {})
        out.append({
            "id": row.id, "name": row.name, "trigger": row.trigger,
            "action": row.action, "enabled": row.enabled,
            "scheduler_enabled": scheduler,
            "effectively_enabled": bool(row.enabled) and scheduler,
            "config": config,
            "last_run": row.last_run.isoformat() if row.last_run else None,
            "next_run": row.next_run.isoformat() if row.next_run else None,
            "expires_at": expires_at.isoformat() if expires_at else None,
            "expired": bool(expires_at
                            and expires_at <= datetime.now(UTC)),
            "check_state": check_state,
            "total_runs": row.total_runs or 0,
            "model_runs": row.model_runs or 0,
        })
    # RAK-E: state the exact total beside the whole list.
    return {"automations": out, "total": len(out),
            "has_more": False}


@router.get("/automations/{automation_id}")
async def get_automation(automation_id: str, request: Request,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="That automation could not be found. "
                            "It may have been deleted — reload "
                            "the automations list.")
    from ..scheduled_runs import enabled as _sched

    return _serialize(auto, await _sched(db))


@router.put("/automations/{automation_id}")
async def update_automation(automation_id: str, payload: AutomationIn,
                            request: Request,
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

    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="That automation could not be found. "
                            "It may have been deleted — reload "
                            "the automations list.")
    # P40-AUTO-AGENT: conditional on the exact row read — a toggle,
    # edit or delete landing between read and write loses with a
    # plain 409 instead of being silently overwritten/resurrected.
    seen = (auto.name, auto.trigger, auto.action, auto.config_json,
            auto.enabled, auto.expires_at)
    expires_at = _validate(payload)
    # Round N-D: an edit journals its undo like the delete and the
    # agent-tool edit do. A pure on/off toggle journals nothing,
    # and secrets are never journaled (scrubbed config = no undo).
    from ..undo_journal import (
        automation_snapshot, journal_add, scrub_payload,
        state_fingerprint)
    previous = automation_snapshot(auto)
    try:
        old_config = json.loads(auto.config_json or "{}")
    except (ValueError, RecursionError):
        old_config = {}
    edited = (payload.name.strip()[:200], payload.trigger,
              payload.action, payload.config, expires_at) != (
        auto.name, auto.trigger, auto.action,
        old_config if isinstance(old_config, dict) else {},
        auto.expires_at)
    journalable = edited and scrub_payload(
        old_config if isinstance(old_config, dict) else {}) == old_config
    effective_enabled = bool(auto.enabled) \
        if payload.enabled is None else payload.enabled
    _pat_automation_guard(request, effective_enabled)
    result = await db.execute(
        update(Automation).where(
            Automation.id == automation_id,
            Automation.user_id == user.id,
            Automation.name == seen[0], Automation.trigger == seen[1],
            Automation.action == seen[2],
            Automation.config_json == seen[3],
            Automation.enabled == seen[4],
            Automation.expires_at == seen[5])
        .values(
            name=payload.name.strip()[:200],
            trigger=payload.trigger,
            action=payload.action,
            config_json=json.dumps(payload.config),
            enabled=effective_enabled, expires_at=expires_at,
            next_run=compute_next_run(
                payload.trigger, expires_at,
                tz_name=config_timezone(payload.config))))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This automation changed while you were saving — "
                   "reload it and save again.")
    journal_entry = None
    if journalable:
        await db.refresh(auto)
        snap = automation_snapshot(auto)
        journal_entry = await journal_add(
            db, user.id, action="update_automation",
            surface="work.automations",
            label=f"Edited automation '{auto.name}'",
            inverse_kind="automation_restore",
            payload={"mode": "edit", "automation_id": auto.id,
                     "previous": previous,
                     "after_fingerprint": state_fingerprint({
                         key: snap.get(key) for key in (
                             "name", "trigger", "action", "config",
                             "expires_at")})},
            actor="user")
    await db.commit()
    out = {"ok": True}
    if journal_entry is not None:
        out["undo_journal_id"] = journal_entry.id
    return out


@router.delete("/automations/{automation_id}")
async def delete_automation(automation_id: str, request: Request,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That delete detail is not understood — nothing was deleted.")

    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="That automation could not be found. "
                            "It may have been deleted — reload "
                            "the automations list.")
    from ..undo_journal import automation_snapshot, journal_add
    entry = await journal_add(
        db, user.id, action="delete_automation",
        surface="work.automations",
        label=f"Deleted automation '{auto.name}'",
        inverse_kind="automation_restore",
        payload={"mode": "recreate", "automation_id": auto.id,
                 "automation": automation_snapshot(auto)},
        actor="user")
    await db.delete(auto)
    await db.commit()
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.get("/automations/{automation_id}/briefings")
async def list_briefings(automation_id: str, request: Request,
                         limit: int = 50, offset: int = 0,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """List the delivered briefings for the caller's automation (SG-0724)."""
    # RAJ-E: a misspelt query key was ignored, so this
    # read silently returned the default page.
    refuse_unknown_query(
        request, {"limit", "offset"},
        "That detail is not understood — reload the page and try again.")
    # FIX38-D: light list — the deliveries screen shows
    # content[:200] and links the chat, but every row shipped
    # the whole digest (50 x 20 KB in the bench: 1.0 MB) and the
    # ownership check hauled the full automation entity.
    # substr 201 keeps the ellipsis decision exact; the full
    # briefing lives in its chat.
    if limit < 1 or offset < 0:  # RAD-E/RAL-E: plain refusal
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 briefing at a time, "
                   "from the beginning of the list or later.")
    offset = min(offset, 100_000_000)
    owned = await db.scalar(select(Automation.id).where(
        Automation.id == automation_id,
        Automation.user_id == user.id))
    if owned is None:
        raise HTTPException(status_code=404, detail="That automation could not be found. "
                            "It may have been deleted — reload "
                            "the automations list.")
    # RAJ-E: the page cap cut older deliveries silently;
    # state the exact total beside the page.
    total = await db.scalar(select(func.count(BriefingDelivery.id)).where(
        BriefingDelivery.automation_id == automation_id,
        BriefingDelivery.user_id == user.id)) or 0
    rows = (await db.execute(
        select(BriefingDelivery.id, BriefingDelivery.automation_id,
               BriefingDelivery.title,
               func.substr(BriefingDelivery.content, 1, 201)
               .label("content"),
               BriefingDelivery.chat_id, BriefingDelivery.created_at)
        .where(
            BriefingDelivery.automation_id == automation_id,
            BriefingDelivery.user_id == user.id)
        .order_by(desc(BriefingDelivery.created_at),
                  desc(BriefingDelivery.id))
        .limit(max(1, min(limit, 200))).offset(offset)
    )).all()
    return {"briefings": [
        {"id": b.id, "automation_id": b.automation_id, "title": b.title,
         "content": b.content, "chat_id": b.chat_id,
         "created_at": b.created_at.isoformat() if b.created_at else None}
        for b in rows
    ], "total": total,
        "has_more": offset + len(rows) < total,
        "limit": max(1, min(limit, 200)), "offset": offset}


class RunNowIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    # P32-AUTO-AGENT: one key per user intent (see
    # run_guardrails.RunIdempotencyClaim). Optional so old
    # no-body callers keep working exactly as before.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


def _deduplicated_run_now(claim: dict, row: AutomationRun | None) -> dict:
    """The original run's answer for a replayed run-now intent.

    P50-AUTO: detail/diff are secret-scrubbed — a provider error
    echoing a labelled secret rode back raw on the failure and
    on every replay."""
    from backend.run_history import scrub_replay_value
    if row is not None:
        status, detail = row.status, row.detail or ""
        changed, invoked = bool(row.changed), bool(row.model_invoked)
        diff, run_id = row.diff_text or "", row.id
    else:
        status = claim.get("outcome") or (
            "failed" if claim["status"] == "failed"
            else "already_running")
        detail = claim.get("detail") or ""
        changed = invoked = False
        diff, run_id = "", claim.get("resource_id")
    if claim["status"] == "running" and row is None:
        return {"ok": True, "status": "already_running",
                "changed": False, "model_invoked": False, "diff": "",
                "detail": ("This run already started, so it was not "
                           "started again. Its result will be in "
                           "the automation history."),
                "run_id": run_id, "deduplicated": True}
    ok = status not in ("failed", "check_failed", "budget_blocked",
                        "already_running") and not (
        status == "capped" and "not a valid" in detail)
    out = {"ok": ok, "status": status, "changed": changed,
           "model_invoked": invoked,
           "diff": scrub_replay_value(diff),
           "detail": scrub_replay_value(detail),
           "run_id": run_id, "deduplicated": True}
    if not ok:
        out["error"] = detail
    return out


@router.post("/automations/{automation_id}/run")
async def run_automation_now(request: Request, automation_id: str,
                             payload: RunNowIn | None = None,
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

    """Trigger an automation immediately.

    P32-AUTO-AGENT: with an idempotency key the intent is claimed
    before execution, so a double-click, a lost response retried
    by hand, or a concurrent replay returns the original run
    (``deduplicated: true``) instead of delivering/spending twice.
    """
    claim = None
    if payload and payload.idempotency_key:
        try:
            claim, is_new = await claim_run_idempotency(
                user.id, f"automation-run:{automation_id}",
                payload.idempotency_key)
        except RuntimeError as exc:
            # P51B110-F: no raw claim/database words to the user.
            raise HTTPException(
                status_code=503,
                detail="This run could not be started safely, "
                       "so it was not started. Wait a moment "
                       "and try again.") from exc
        if not is_new:
            row = await db.get(AutomationRun, claim["resource_id"]) \
                if claim.get("resource_id") else None
            if row is not None and row.user_id != user.id:
                row = None
            return _deduplicated_run_now(claim, row)
    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        await release_run_idempotency(claim["id"] if claim else None)
        raise HTTPException(status_code=404, detail="That automation could not be found. "
                            "It may have been deleted — reload "
                            "the automations list.")
    # SB-02 disabled-means-disabled: Run now on a switched-off
    # automation refuses instead of silently spending/sending.
    # (An idempotent replay above still returns the original run:
    # it already happened and nothing executes again.)
    if not auto.enabled:
        await release_run_idempotency(claim["id"] if claim else None)
        raise HTTPException(
            status_code=409,
            detail=f"'{auto.name}' is switched off, so it did not "
                   "run. Switch it on first, then run it.")
    from ..automations import execute_automation
    try:
        result = await execute_automation(auto, db)
    except Exception as exc:
        # The failure is recorded in history (run id rides the
        # exception); complete the claim so a replay returns that
        # recorded failure instead of executing a second time.
        # P40-LOCAL-MODEL (live defect): re-raising turned a recorded,
        # plainly-worded run failure into a generic 500 "Internal
        # server error" toast. Return the same recorded-failure shape
        # the deduplicated replay returns (ok/error/detail), so the
        # user sees the real reason and history keeps the record.
        from backend.run_history import scrub_replay_value

        safe_detail = scrub_replay_value(plain_failure_detail(exc))
        await complete_run_idempotency(
            claim["id"] if claim else None, "failed",
            resource_id=getattr(exc, "run_id", None),
            outcome="failed", detail=safe_detail)
        return {"ok": False, "status": "failed", "changed": False,
                "model_invoked": False, "diff": "",
                "detail": safe_detail, "error": safe_detail,
                "run_id": getattr(exc, "run_id", None),
                "deduplicated": False}
    if result.get("status") == "already_running":
        # The scheduler/another run holds the lease — this intent
        # never ran, so it must not burn the key.
        await release_run_idempotency(claim["id"] if claim else None)
    else:
        await complete_run_idempotency(
            claim["id"] if claim else None, "done",
            resource_id=result.get("run_id"),
            outcome=result.get("status") or "",
            detail=result.get("detail") or "")
    from backend.run_history import scrub_replay_value

    safe = {**result}
    for field in ("detail", "diff", "error"):
        if isinstance(safe.get(field), str):
            safe[field] = scrub_replay_value(safe[field])
    return {**safe, "deduplicated": False}


@router.get("/automations/{automation_id}/runs")
async def list_automation_runs(automation_id: str, request: Request,
                               limit: int = 50, offset: int = 0,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Run history with state diffs (P7-10), newest first, capped.

    FIX36-D: light columns capped at the write-time bounds — the
    history screen shows status/model/detail and diff[:600], but
    every row hauled and parsed state_before/after whole plus the
    full diff/detail (50 legacy rows in the bench: 1.26 MB).
    State keeps its known keys (hash/excerpt[:500]/condition/
    checked_at, exactly what _state_for writes; corrupt or
    non-object state degrades to {} as before), diff/detail are
    substr-capped in SQL at their 2000/1000 write caps, so
    ordinary rows render byte-identically.
    """
    # RAJ-E: a misspelt query key was ignored, so this
    # read silently returned the default page.
    refuse_unknown_query(
        request, {"limit", "offset"},
        "That detail is not understood — reload the page and try again.")
    # RAL-E: the fixed 50-row page stated has_more with no way
    # to reach older runs; limit/offset page it plainly.
    if limit < 1 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 run at a time, from the "
                   "beginning of the list or later.")
    limit = min(limit, 200)
    offset = min(offset, 100_000_000)
    auto = await db.get(Automation, automation_id)
    if not auto or auto.user_id != user.id:
        raise HTTPException(status_code=404, detail="That automation could not be found. "
                            "It may have been deleted — reload "
                            "the automations list.")

    def _state_field(col, path, cap=None):
        value = func.json_extract(col, path)
        if cap is not None:
            value = func.substr(value, 1, cap)
        return case(
            (func.json_valid(col) == 1,
             case((func.json_type(col) == "object", value),
                  else_=None)),
            else_=None)

    def _state_cols(col, prefix):
        return [
            _state_field(col, "$.hash").label(f"{prefix}_hash"),
            _state_field(col, "$.excerpt", 500).label(f"{prefix}_excerpt"),
            _state_field(col, "$.condition").label(f"{prefix}_condition"),
            _state_field(col, "$.checked_at").label(f"{prefix}_checked_at"),
            case((func.json_valid(col) == 1,
                  case((func.json_type(col) == "object", 1), else_=0)),
                 else_=0).label(f"{prefix}_is_object"),
        ]

    rows = (await db.execute(
        select(
            AutomationRun.id, AutomationRun.status,
            AutomationRun.changed, AutomationRun.model_invoked,
            *_state_cols(AutomationRun.state_before_json, "before"),
            *_state_cols(AutomationRun.state_after_json, "after"),
            func.substr(AutomationRun.diff_text, 1, 2000).label("diff"),
            func.substr(AutomationRun.detail, 1, 1000).label("detail"),
            AutomationRun.created_at)
        .where(
            AutomationRun.automation_id == automation_id,
            AutomationRun.user_id == user.id)
        .order_by(desc(AutomationRun.created_at),
                  desc(AutomationRun.id))
        .limit(limit).offset(offset)
    )).all()

    def _state(row, prefix: str) -> dict:
        if not getattr(row, f"{prefix}_is_object"):
            return {}
        state = {}
        for key in ("hash", "excerpt", "condition", "checked_at"):
            value = getattr(row, f"{prefix}_{key}")
            if value is not None:
                # json_extract returns SQLite 0/1 for JSON booleans.
                state[key] = bool(value) if key == "condition" else value
        return state

    # RAJ-E: the 50-row cap cut older runs silently; state
    # the exact total beside the page.
    total = await db.scalar(select(func.count(AutomationRun.id)).where(
        AutomationRun.automation_id == automation_id,
        AutomationRun.user_id == user.id)) or 0
    return {"runs": [
        {"id": r.id, "status": r.status, "changed": r.changed,
         "model_invoked": r.model_invoked,
         "state_before": _state(r, "before"),
         "state_after": _state(r, "after"),
         "diff": r.diff, "detail": r.detail,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ], "total": total,
        "has_more": offset + len(rows) < total,
        "limit": limit, "offset": offset}


@router.get("/briefing/today")
async def daily_brief_today(request: Request,
                            timezone: str | None = None,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """P8-CHAT-2 daily brief on demand (deterministic, no model call)."""
    # RAI-E: "?timezome=Asia/Kolkata" silently gave the UTC
    # day, wrong for the first 5.5 hours of the IST day.
    refuse_unknown_query(
        request, {"timezone"},
        "That briefing detail is not understood — reload the "
        "page and try again.")
    from ..automations import (
        canonical_automation_timezone,
        compose_daily_brief,
    )

    # RAO-E: spellings the calendar/automations already read
    # ("India Standard Time", "asia/kolkata") refused here, and
    # an empty filter refused instead of meaning the default
    # day like every other empty filter. A real unknown zone
    # still refuses plainly.
    if timezone is not None and not timezone.strip():
        timezone = None
    if timezone is not None:
        timezone = canonical_automation_timezone(timezone)
        if timezone is None:
            raise HTTPException(
                status_code=422,
                detail="Choose a real time zone, like "
                       "Asia/Kolkata or Europe/London.")
    return await compose_daily_brief(db, user.id, tz_name=timezone)
