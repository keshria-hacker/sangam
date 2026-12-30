"""
api_routes/workflows_routes.py — Phase 3: visual DAG workflows API.

CRUD for workflows, manual runs, webhook runs (token-authenticated),
replay, and run inspection (node results = dead letter on failure).
All routes live on the protected router except the webhook, which is
authenticated by the per-workflow token in the query string.

Cross-workspace task handling (D-WF-1–D-WF-8, SG-0634–SG-0645):
manual runs, replays and resumes execute in the background
(Starlette BackgroundTasks, the media-job pattern) and return 202
with the run row — the run is pollable from any workspace via the
single-run GET and the Activity feed (``GET /api/workflow-runs``)
while it executes, and controllable from any surface via
pause/resume/cancel/redirect. Node results persist after every node,
so the checkpoint survives restarts; runs left ``running`` at
shutdown are marked ``interrupted`` on startup and resume from
their checkpoint. Webhook runs stay synchronous (external callers
need the result). Every lifecycle transition and human decision is
recorded as a WorkflowRunEvent row (audit trail, SG-0640).
"""
import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime

# D-OPT6-4: absolute import (OPT-4 precedent) so the new name adds no
# TID252 to the relative-import block below.
from backend.workflows import (  # noqa: F401
    DailyCapReached,
    WorkflowVersion,
    _daily_cap_refusal,
    claim_workflow_run,
    daily_cap_from_definition,
    app_form_schema,
    check_template_refs,
    clear_workflow_run_controls,
    make_definition_differ,
    parse_workflow_bundle,
    plan_partial_rerun,
    plan_rerun_from_step,
    scrub_for_export,
    workflow_bundle,
)
from fastapi import BackgroundTasks, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator, StrictBool
from sqlalchemy import desc, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..contracts import PaginationParams, redact_error_message
from ..database import get_db
from ..jsonutil import dumps_prefix, loads_or
from ..models import UserPreference, Workflow, WorkflowRun, WorkflowRunEvent
from ..security import (EncryptionError, decrypt_webhook_secret,
                        encrypt_webhook_secret, is_encrypted_webhook_secret,
                        try_encrypt_webhook_secret)
from ..token_hash import hash_token
from backend.single_call_once import (
    KeyedIn,
    PreEffectRefusal,
    run_create_once,
    run_single_call_once,
    scrubbed,
)
from ..workflows import (
    NoModelAvailable,
    WorkflowError,
    ai_assist,
    pat_dangerous_nodes,
    test_single_node,
    validate_workflow_trigger,
    _existing_idempotent_run,
    _record_workflow_event,
    create_resumed_run_row,
    execute_workflow_run_background,
    request_workflow_run_cancel,
    request_workflow_run_pause,
    run_summary,
    playground_step,
    run_workflow_row,
    validate_definition,
    workflow_next_run,
    workflow_timezone,
    _expanded,
)
from .common import public_router, router

#: All run statuses (used to validate the ?status= filter).
RUN_STATUSES = {"pending", "running", "succeeded",
                "succeeded_with_errors", "failed",
                "awaiting_input", "paused", "cancelled", "interrupted"}


def _new_webhook_token() -> tuple[str, str]:
    """(raw token shown once, SHA-256 stored at rest).

    FIX4-SEC: the workflow webhook token was stored in plaintext
    (the run-trigger sibling already stored only a hash), so a
    database/backup leak handed out a live trigger credential for
    every workflow. The 64-char hex hash fits the existing
    String(64) column — no schema change.
    """
    raw = secrets.token_urlsafe(24)
    return raw, hash_token(raw)


def _webhook_token_matches(stored: str | None, supplied: str | None) -> bool:
    """Constant-time check against the stored hash, with a legacy
    plaintext fallback for rows created before FIX4-SEC (32-char
    values; a 64-char hex value is a hash). The webhook handler
    upgrades a legacy row on first successful use.
    """
    if not stored or not supplied:
        return False
    if len(stored) == 64 and all(c in "0123456789abcdef" for c in stored):
        return secrets.compare_digest(hash_token(supplied), stored)
    return secrets.compare_digest(supplied, stored)


def _new_webhook_secret() -> tuple[str, str]:
    """(raw secret shown once, enc:v1: Fernet stored at rest).

    FIX5-SEC: the HMAC secret was plaintext at rest, so a database
    or backup leak handed out a live signing key for every
    workflow. It cannot be hashed — verification needs the raw
    key — so it is encrypted with MASTER_KEY (the ProviderKey /
    TOTP pattern). Raises EncryptionError when no usable
    MASTER_KEY exists: the create path fails closed with the named
    503 instead of storing plaintext.
    """
    raw = secrets.token_urlsafe(24)
    return raw, encrypt_webhook_secret(raw)


def _mint_unshown_webhook_secret() -> str | None:
    """Encrypted secret for mint paths that never show it
    (template / bundle import): None when encryption is
    unavailable — no credential was handed out, so nothing usable
    is lost and nothing plaintext is stored."""
    return try_encrypt_webhook_secret(secrets.token_urlsafe(24))


# P31-AUTO-AGENT: idempotency on every remaining new-run entry path.
# Manual runs already took a key; App Mode, bulk, webhook, replay and
# the partial re-runs did not, so a double-click, a retried lost
# response or a webhook re-delivery queued the whole flow again
# (duplicate spend/send). Keys on the new paths are stored derived
# (hashed with the path + parent run) so one client key reused across
# different operations can never return the wrong operation's run,
# and a bulk key derives one key per input index.
_RESERVED_KEY_PREFIXES = ("sangam-resume-scope:", "sched:",
                          "sangam-idem:")


def _clean_idempotency_key(value):
    """Shared key rule for every run path (P19 + P31)."""
    if value is not None and not str(value).strip():
        return None
    if value and str(value).startswith(_RESERVED_KEY_PREFIXES):
        raise ValueError(
            "idempotency_key uses a reserved prefix; "
            "choose a different key")
    return value


def _derived_idempotency_key(scope: str, key, extra: str = ""):
    if not key:
        return None
    digest = hashlib.sha256(
        f"{scope}\0{extra}\0{key}".encode()).hexdigest()
    return f"sangam-idem:{digest[:64]}"


class _IdempotentIn(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return _clean_idempotency_key(value)


async def _scheduler_enabled(db) -> bool:
    from ..scheduled_runs import enabled

    return await enabled(db)


def _expanded_or_422(definition: dict) -> dict:
    try:
        return _expanded(definition)
    except WorkflowError as exc:
        raise HTTPException(
            status_code=422,
            detail=redact_error_message(str(exc))) from exc


def _require_send_ack(definition: dict, ack: str | None) -> str | None:
    """SB-01 enable-arming law, SB-02 persisted: switching on a
    workflow with send steps needs the owner's acknowledgement
    bound to the exact server-computed send effects (subgraphs
    expanded, so nested sends cannot hide). A planted
    confirm_send flag in the definition is not approval — the ack
    hash is. Returns the ack to persist on the workflow row (None
    when there are no send steps); execution re-verifies it."""
    from ..effect_kernel import workflow_effect_binding, \
        workflow_send_effects

    expanded = _expanded_or_422(definition)
    if not workflow_send_effects(expanded):
        return None
    binding = workflow_effect_binding(expanded)
    if ack != binding.binding_hash:
        raise HTTPException(
            status_code=422,
            detail="This workflow can send things by itself: "
                   f"{binding.summary}. Review those steps, then "
                   "switch it on again confirming exactly that "
                   f"(effect_ack_hash: {binding.binding_hash}). "
                   "Nothing was switched on.")
    return binding.binding_hash


def _require_enabled(wf: Workflow) -> None:
    """SB-02 disabled-means-disabled for owner-authenticated run
    paths: an explicit Run/Replay/Bulk click on a switched-off
    workflow refuses plainly instead of silently executing its
    send/spend steps. Switch it on first (send steps then need
    the effect ack)."""
    if not wf.enabled:
        raise HTTPException(
            status_code=409,
            detail=f"'{wf.name}' is switched off, so it did not "
                   "run. Switch it on first — you will be shown "
                   "any send steps to confirm — then run it.")


def _wf_out(wf: Workflow, scheduler: bool = False) -> dict:
    # D-STAB6-3: a corrupt definition degrades to {} — the workflow
    # stays listed/readable; executing it fails honestly via
    # WorkflowError in run_workflow_row.
    definition = loads_or(wf.definition_json, {})
    try:
        timezone = workflow_timezone(definition)
    except WorkflowError:
        # A stored unknown timezone stays readable here so the
        # person can fix it; scheduling refuses plainly (RK-A).
        settings_block = definition.get("settings") \
            if isinstance(definition, dict) else None
        raw = settings_block.get("timezone") \
            if isinstance(settings_block, dict) else None
        timezone = raw if isinstance(raw, str) else None
    return {
        "id": wf.id, "name": wf.name,
        "definition": definition,
        # RK-A: schedule timezone name, or None = world time (UTC).
        "timezone": timezone,
        "version": wf.version,
        "trigger": wf.trigger, "enabled": wf.enabled,
        # SB-01 scheduler truth: shown state = real state. A
        # scheduled workflow with the scheduler off will not run.
        "scheduler_enabled": scheduler,
        "effectively_enabled": bool(wf.enabled) and (
            wf.trigger == "manual" or scheduler),
        "webhook_token_set": bool(wf.webhook_token),
        "next_run": wf.next_run.isoformat() if wf.next_run else None,
        "created_at": wf.created_at.isoformat() if wf.created_at else None,
        # SB-02: whether the stored arming ack still matches the
        # exact current send effects (False = sends will refuse
        # until the owner re-arms confirming them).
        "effect_ack_current": _ack_current(wf),
    }


def _ack_current(wf: Workflow) -> bool:
    from ..effect_kernel import workflow_send_authorized

    definition = loads_or(wf.definition_json, None)
    if not isinstance(definition, dict):
        return False
    try:
        expanded = _expanded(definition)
    except WorkflowError:
        return False
    return workflow_send_authorized(
        expanded, getattr(wf, "effect_ack_hash", None))


def _run_out(run: WorkflowRun, definition: dict | None = None,
             *, light: bool = False) -> dict:
    # D-STAB6-3: corrupt run JSON degrades to {} — the run stays
    # listed/pollable with its other fields intact.
    node_results = loads_or(run.node_results_json, {})
    summary = run_summary(definition or {}, node_results)
    # P10-AUTO history inspection: steps in definition order, each
    # with what it saw, what it gave, attempts and timing — the
    # run-history view renders this directly.
    node_types = {n["id"]: n.get("type")
                  for n in (definition or {}).get("nodes") or []
                  if isinstance(n, dict) and n.get("id")}
    ordered = [nid for nid in node_types if nid in node_results]
    ordered += [nid for nid in node_results if nid not in node_types]
    def _preview(value):
        # FIX42-E: light list steps carry the 401-char JSON
        # preview the history view slices to 400 anyway (+1
        # keeps its ellipsis exact); input/output whole stay on
        # the detail/run response.
        # FIX44-D: the prefix is streamed, not serialised whole
        # then sliced — a megabyte node output cost a megabyte
        # string per step per listed run to keep 401 chars.
        try:
            return dumps_prefix(value, 401, ensure_ascii=False)
        except (TypeError, ValueError):
            return str(value)[:401]

    def _step_io(nid):
        result = node_results.get(nid) or {}
        if light:
            return {
                "input_preview": _preview(result.get("input")),
                "output_preview": _preview(result.get("output")),
            }
        return {"input": result.get("input"),
                "output": result.get("output")}

    steps = [{
        "node_id": nid, "type": node_types.get(nid),
        "status": (node_results.get(nid) or {}).get("status"),
        **_step_io(nid),
        "error": (node_results.get(nid) or {}).get("error"),
        "reason": (node_results.get(nid) or {}).get("reason"),
        "attempts": (node_results.get(nid) or {}).get("attempts", 0),
        "attempt_errors": (node_results.get(nid) or {}).get(
            "attempt_errors", []),
        "retry_delays": (node_results.get(nid) or {}).get(
            "retry_delays", []),
        "duration_ms": (node_results.get(nid) or {}).get("duration_ms"),
        "started_at": (node_results.get(nid) or {}).get("started_at"),
        "finished_at": (node_results.get(nid) or {}).get("finished_at"),
        "pinned": bool((node_results.get(nid) or {}).get("pinned")),
    } for nid in ordered]
    # FIX36-D: the run-history list renders steps/summary/blocked
    # only, but every listed run also shipped input + output +
    # node_results — the same step inputs/outputs a second and
    # third time (100 runs in the bench: 3.07 MB). Light list rows
    # omit those three, not emptied; detail/run responses keep
    # the whole record. FIX42-E: steps themselves also shipped
    # every input/output whole (100 runs x 2 steps in the bench:
    # 4.08 MB, re-polled by the history view) for a screen
    # slicing each to 400 chars — light steps carry previews.
    heavy = {} if light else {
        "input": loads_or(run.input_json, {}),
        "output": loads_or(run.output_json, {}),
        "node_results": node_results,
    }
    return {
        "id": run.id, "workflow_id": run.workflow_id, "status": run.status,
        **heavy,
        "steps": steps,
        # D-WF-8 (SG-0645): derived final summary — completed/failed/
        # skipped/awaiting_input/pending counts + the blocked node.
        "summary": summary,
        "blocked": summary["blocked"],
        "error": run.error, "replay_of": run.replay_of,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


async def _get_owned_workflow(db: AsyncSession, user, workflow_id: str) -> Workflow:
    wf = await db.get(Workflow, workflow_id)
    if not wf or wf.user_id != user.id:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return wf


async def _get_owned_run(db: AsyncSession, user, workflow_id: str,
                         run_id: str) -> tuple[Workflow, WorkflowRun]:
    wf = await _get_owned_workflow(db, user, workflow_id)
    run = await db.get(WorkflowRun, run_id)
    if not run or run.workflow_id != workflow_id:
        raise HTTPException(status_code=404, detail="Run not found")
    return wf, run


def _definition_of(wf: Workflow) -> dict:
    return loads_or(wf.definition_json, {})


async def _queue_background_run(db: AsyncSession, wf: Workflow, run_input: dict,
                                background_tasks: BackgroundTasks, user,
                                *, replay_of: str | None = None,
                                idempotency_key: str | None = None,
                                definition: dict | None = None) -> WorkflowRun:
    """Create a run row (status running) and queue background execution
    (D-WF-2). The row exists before the response returns, so the run
    is pollable from any workspace while it executes.

    P28-AUTO-AGENT: a NEW run (manual / App Mode / bulk — callers
    pass ``definition``) claims its daily-cap slot atomically with
    the row creation; a stored invalid cap fails closed. Replay
    passes no definition: it is the owner's explicit action on an
    existing run and stays uncapped by design (P27). Raises
    DailyCapReached / WorkflowError for the route to translate.
    """
    wf_id = wf.id  # scalars: a rollback below expires the row, and
    wf_name = wf.name  # a bulk loop queues the next input after it
    wf_user_id = wf.user_id
    cap = daily_cap_from_definition(definition, wf_name) \
        if definition is not None else None
    run = WorkflowRun(
        id=f"wfr-{uuid.uuid4().hex[:12]}",
        workflow_id=wf_id,
        user_id=wf_user_id,
        status="running",
        input_json=json.dumps(run_input),
        idempotency_key=idempotency_key,
        replay_of=replay_of,
        started_at=datetime.now(UTC),
    )
    try:
        claimed = await claim_workflow_run(db, run, cap)
        if claimed is None:
            # Same-key concurrent winner claimed the last slot:
            # return its run, do not queue a duplicate (P28).
            if idempotency_key:
                existing = await _existing_idempotent_run(
                    db, wf_id, idempotency_key)
                if existing is not None:
                    await db.refresh(existing)
                    await db.refresh(wf)
                    object.__setattr__(existing, "_deduplicated", True)
                    return existing
            raise await _daily_cap_refusal(db, wf_id, wf_name, cap)
        run = claimed
        await db.commit()
    except IntegrityError:
        # P19-AUTO-AGENT: a concurrent request with the same
        # idempotency key inserted first (partial unique index).
        # Return that run; do not queue a duplicate execution.
        await db.rollback()
        if idempotency_key:
            existing = await _existing_idempotent_run(
                db, wf_id, idempotency_key)
            if existing is not None:
                # The rollback expired every loaded row; refresh or
                # the caller's _run_out raises MissingGreenlet.
                await db.refresh(existing)
                await db.refresh(wf)
                object.__setattr__(existing, "_deduplicated", True)
                return existing
        raise
    await db.refresh(run)
    object.__setattr__(run, "_deduplicated", False)
    background_tasks.add_task(execute_workflow_run_background, run.id, user.id)
    return run


class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    definition: dict
    trigger: str = "manual"
    # SB-01 default-off: a workflow is never born switched on;
    # arming send steps also needs effect_ack_hash (see
    # _require_send_ack). RW-D: omitted on create means off;
    # omitted on update keeps the current switch (and its ack).
    enabled: StrictBool | None = None
    effect_ack_hash: str | None = Field(default=None, max_length=64)


class WorkflowCreateIn(WorkflowIn, KeyedIn):
    """P40-AUTO-AGENT: one key per create intent — a double-click or
    lost response must not create a second (possibly enabled and
    scheduled) workflow. Shown-once webhook secrets never ride the
    stored replay."""


class RunIn(_IdempotentIn):
    # P19-AUTO-AGENT: internal namespaces are not user keys (see
    # _clean_idempotency_key).
    input: dict = {}

class WorkflowPreviewIn(BaseModel):
    definition: dict


class ResumeIn(BaseModel):
    human_input: dict = Field(default_factory=dict)
    input_patch: dict | None = None


class RedirectIn(BaseModel):
    input_patch: dict


@router.post("/workflows/preview")
async def preview_workflow(payload: WorkflowPreviewIn, user=Depends(get_current_user)):
    """Validate and describe a workflow without saving or running it."""
    try:
        order = validate_definition(payload.definition)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    nodes = {node["id"]: node["type"] for node in payload.definition["nodes"]}
    return {"nodes": [{"id": node_id, "type": nodes[node_id]} for node_id in order],
            "warnings": check_template_refs(payload.definition)}



# --- P7-15 graph canvas: catalogue, templates, playground, external lane ---
# Defined before /workflows/{workflow_id} so the literal segments win.

@router.get("/workflows/catalog")
async def workflow_catalog(user=Depends(get_current_user)):
    """Typed node catalogue the canvas palette/forms render from."""
    from ..graph_canvas import node_catalog

    return {"node_types": node_catalog()}


@router.get("/workflows/templates")
async def workflow_templates(user=Depends(get_current_user)):
    """Starter templates gallery (definitions, not yet saved)."""
    from ..graph_canvas import templates

    return {"templates": templates()}


class TemplateIn(KeyedIn):
    name: str | None = Field(default=None, max_length=200)


@router.post("/workflows/templates/{template_id}/instantiate", status_code=201)
async def instantiate_template(template_id: str, payload: TemplateIn,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Create a real workflow from a gallery template."""
    from ..graph_canvas import template_by_id

    template = template_by_id(template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    definition = template["definition"]
    try:
        validate_definition(definition)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    async def _produce():
        wf = Workflow(
            id=f"wf-{uuid.uuid4().hex[:12]}", user_id=user.id,
            name=(payload.name or template["name"]).strip() or template["name"],
            # P10-AUTO: a template starts paused/manual — the human
            # reviews it, then switches it on. Nothing auto-activates.
            definition_json=json.dumps(definition), trigger="manual",
            enabled=False,
            webhook_token=_new_webhook_token()[1],
            webhook_secret=_mint_unshown_webhook_secret(), )
        db.add(wf)
        await db.commit()
        await db.refresh(wf)
        return _wf_out(wf, await _scheduler_enabled(db))

    return await run_create_once(
        user.id, scope="workflow-template", label="template workflow",
        kind="workflow", key=payload.idempotency_key,
        produce=_produce)


class PlaygroundIn(KeyedIn):
    definition: dict
    input: dict = Field(default_factory=dict)
    outputs: dict = Field(default_factory=dict)
    node_results: dict = Field(default_factory=dict)
    steps: int = Field(default=1, ge=1, le=50)
    # SB-02: stepping a send step for real needs the ack bound to
    # the exact send effects (see _require_send_ack refusal text).
    effect_ack_hash: str | None = Field(default=None, max_length=64)


# P50-AUTO: the canvas playground/test-node routes executed spend
# steps for real with no intent key and no budget reserve (the P47
# agent tool was gated; these HTTP siblings were not), so a
# double-click or lost response spent again and a hard-stopped /
# corrupt-cap account could spend through them.
_WF_SPEND_NODE_TYPES = frozenset({
    "llm", "agent", "skill", "image_generate", "voice_speak",
    "workflow"})


async def _spend_gate(db, user_id, nodes, *, max_calls):
    """(model_id, calls) for the worst-case reserve, or (None, 0)
    when nothing in ``nodes`` can spend. A paid model anywhere in
    the set is what reserves; an all-local/free set reserves
    against that local model, which the helper never cap-refuses.
    No model resolvable at all means no real spend to gate (the
    engine answers honestly), so nothing is reserved."""
    from backend.single_call_once import model_is_local_or_free

    spend = [n for n in nodes if isinstance(n, dict)
              and n.get("type") in _WF_SPEND_NODE_TYPES
              and "pinned_output" not in n]
    if not spend:
        return None, 0
    models = []
    for node in spend:
        config = node.get("config")
        model = config.get("model") if isinstance(config, dict) else None
        models.append(model if isinstance(model, str) and model else None)
    if any(model is None for model in models):
        from backend.llm import default_model_id

        default = await default_model_id(db, user_id=user_id)
        models = [model or default for model in models]
    paid = [m for m in models if m and not model_is_local_or_free(m)]
    if paid:
        return paid[0], max(1, min(max_calls, len(paid)))
    local = [m for m in models if m]
    if local:
        return local[0], max(1, min(max_calls, len(local)))
    return None, 0


@router.post("/workflows/playground/step")
async def playground(payload: PlaygroundIn, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Step a (possibly unsaved) graph by N nodes; persists nothing.

    The client holds the checkpoint (outputs + node_results) between
    steps — succeeded nodes are reused, never re-executed.

    P50-AUTO: validation refuses pre-claim (intent not burned);
    spend steps reserve the worst case before the claim (a corrupt
    cap fails closed keyed and unkeyed, local/free never refused)
    and a keyed retry replays the stored checkpoint secret-scrubbed
    instead of executing (and spending) again.
    """
    try:
        validate_definition(payload.definition)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    nodes = [n for n in _expanded(payload.definition).get("nodes") or []
             if isinstance(n, dict)
             and (payload.node_results.get(n.get("id")) or {}
                  ).get("status") != "succeeded"]
    model_id, calls = await _spend_gate(
        db, user.id, nodes, max_calls=payload.steps)

    async def _produce():
        try:
            out = await playground_step(
                payload.definition, payload.input, payload.outputs,
                payload.node_results, steps=payload.steps, db=db,
                user_id=user.id,
                effect_ack_hash=payload.effect_ack_hash)
        except WorkflowError as exc:
            raise HTTPException(
                status_code=422,
                detail=redact_error_message(str(exc))) from exc
        return scrubbed(out) if model_id else out

    return await run_create_once(
        user.id, scope="workflow-playground", label="playground step",
        kind="workflow", key=payload.idempotency_key,
        produce=_produce, status_code=200,
        text=json.dumps(payload.definition, default=str)[:6000],
        model_id=model_id, calls=calls, output_tokens=2000)


class TestNodeIn(KeyedIn):
    node: dict
    input: dict = Field(default_factory=dict)
    node_outputs: dict = Field(default_factory=dict)
    effect_ack_hash: str | None = Field(default=None, max_length=64)


@router.post("/workflows/test-node")
async def test_node(payload: TestNodeIn, db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    """Test one step with sample input; persists nothing (P9-AUTO).

    P50-AUTO: same spend gate as the playground — a spend step
    reserves the worst case first and a keyed retry replays
    instead of spending again; validation/pinned refusals burn
    no intent."""
    try:
        validate_definition({"nodes": [payload.node], "edges": []})
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    model_id, calls = await _spend_gate(
        db, user.id, [payload.node], max_calls=1)

    async def _produce():
        try:
            out = await test_single_node(
                payload.node, payload.input, payload.node_outputs,
                db=db, user_id=user.id,
                effect_ack_hash=payload.effect_ack_hash)
        except WorkflowError as exc:
            raise HTTPException(
                status_code=422,
                detail=redact_error_message(str(exc))) from exc
        return scrubbed(out) if model_id else out

    return await run_create_once(
        user.id, scope="workflow-test-node", label="step test",
        kind="workflow", key=payload.idempotency_key,
        produce=_produce, status_code=200,
        text=json.dumps(payload.node, default=str)[:6000],
        model_id=model_id, calls=calls, output_tokens=2000)


class AiAssistIn(KeyedIn):
    mode: str = Field(max_length=16)
    description: str = Field(min_length=1, max_length=4000)
    definition: dict | None = None


@router.post("/workflows/ai-assist")
async def ai_assist_route(payload: AiAssistIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Describe-it drafting/editing/explaining (P9-AUTO).

    Returns a draft for the canvas — never saves, never activates.
    No model connected is an honest 409; hand-building still works.

    P40-AUTO-AGENT: this was a model-spend path with no idempotency
    key and no budget reservation — a double-click or lost response
    spent again, and a hard-stopped account could spend through it.
    Mode/model refusals are pre-claim (intent not burned); the draft
    repair inside ai_assist is unchanged and the result is still
    never saved or activated. Stored/returned text is secret-scrubbed.
    """
    if payload.mode not in ("draft", "edit", "explain", "debug"):
        raise HTTPException(
            status_code=422,
            detail="Choose whether the AI should draft, edit, "
                   "explain, or debug this workflow.")
    from backend.llm import default_model_id  # noqa: PLC0415 — call-time, lazy route

    model = await default_model_id(db, user_id=user.id)
    if not model:
        raise HTTPException(
            status_code=409,
            detail="No model is connected yet. Connect any model (or a "
                   "free local one) to draft with AI — building by hand "
                   "works without one.")

    async def _produce():
        try:
            return await ai_assist(payload.mode, payload.description,
                                   payload.definition, db=db,
                                   user_id=user.id)
        except NoModelAvailable as exc:
            raise PreEffectRefusal(409, str(exc)) from exc
        except WorkflowError as exc:
            # A draft the model could not shape spent the call; the
            # recorded failure replays instead of spending again.
            raise HTTPException(
                status_code=422,
                detail=redact_error_message(str(exc))) from exc

    if not payload.idempotency_key:
        return scrubbed(await _produce())
    return await run_single_call_once(
        user.id, scope=f"workflow-ai-assist-{payload.mode}",
        label="AI draft", kind="workflow", key=payload.idempotency_key,
        text=payload.description + json.dumps(
            payload.definition or {}, default=str)[:6000],
        model_id=model, calls=1, output_tokens=2000, produce=_produce)


async def _external_base_url(db: AsyncSession, user_id: str) -> str | None:
    """The caller's own graph-server URL, local hosts only."""
    from ..voice_engine import is_local_url, normalize_base_url

    pref = await db.get(UserPreference, user_id)
    if not pref or not pref.settings_json:
        return None
    try:
        stored = json.loads(pref.settings_json)
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(stored, dict):
        return None
    base = normalize_base_url(stored.get("graphServerBaseUrl"))
    return base if base and is_local_url(base) else None


def _checked_external_url(raw: str) -> str:
    from ..voice_engine import is_local_url, normalize_base_url

    base = normalize_base_url(raw)
    if base is None:
        raise HTTPException(
            status_code=422,
            detail="Give the full address of your graph server, "
                   "for example http://127.0.0.1:8188.")
    if not is_local_url(base):
        raise HTTPException(
            status_code=422,
            detail="Only a server on this machine or your local "
                   "network can be connected. Sangam never calls "
                   "a public server here.")
    return base


@router.get("/workflows/external/status")
async def external_status(db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Honest state of the user-run graph-server lane."""
    from ..graph_canvas import probe_external

    base = await _external_base_url(db, user.id)
    if base is None:
        return {"configured": False, "reachable": False, "base_url": None,
                "detail": "Not configured — connect a graph server you run "
                          "yourself (for example on http://127.0.0.1:8188). "
                          "Sangam does not install or bundle one."}
    return {"configured": True, "base_url": base,
            **await probe_external(base)}


class ExternalConfigIn(BaseModel):
    base_url: str = Field(default="", max_length=2048)


@router.put("/workflows/external/config")
async def external_config(payload: ExternalConfigIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    from ..settings_blob import settings_write_lock

    async with settings_write_lock(user.id):
        """Save (or clear, with an empty URL) the caller's graph server."""
        base = _checked_external_url(payload.base_url) if payload.base_url.strip() else ""
        pref = await db.get(UserPreference, user.id)
        if pref is None:
            pref = UserPreference(user_id=user.id)
            db.add(pref)
        from ..settings_blob import SettingsBlobCorrupt, parse_settings_blob

        try:
            stored = parse_settings_blob(pref.settings_json, for_write=True)
        except SettingsBlobCorrupt as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        stored["graphServerBaseUrl"] = base
        pref.settings_json = json.dumps(stored)
        await db.commit()
        return {"configured": bool(base), "base_url": base or None}
@router.post("/workflows/external/test")
async def external_test(payload: ExternalConfigIn, user=Depends(get_current_user)):
    """Probe a candidate graph-server URL without saving it."""
    from ..graph_canvas import probe_external

    base = _checked_external_url(payload.base_url)
    return {"base_url": base, **await probe_external(base)}


class ExternalSubmitIn(BaseModel):
    prompt: dict


@router.post("/workflows/external/submit", status_code=202)
async def external_submit(payload: ExternalSubmitIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Queue a prompt graph on the caller's own graph server."""
    from ..graph_canvas import GraphCanvasError, submit_external

    base = await _external_base_url(db, user.id)
    if base is None:
        raise HTTPException(
            status_code=409,
            detail="No graph server is connected yet. Connect "
                   "your own server first.")
    try:
        return await submit_external(base, payload.prompt)
    except GraphCanvasError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — unreachable server, said plainly
        raise HTTPException(
            status_code=502,
            detail="Your graph server could not be reached. "
                   "Check it is running, then try again.") from exc


@router.get("/workflows/external/jobs/{prompt_id}")
async def external_job(prompt_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Poll one queued prompt on the caller's graph server."""
    from ..graph_canvas import GraphCanvasError, poll_external

    base = await _external_base_url(db, user.id)
    if base is None:
        raise HTTPException(
            status_code=409,
            detail="No graph server is connected yet. Connect "
                   "your own server first.")
    try:
        return await poll_external(base, prompt_id)
    except GraphCanvasError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail="Your graph server could not be reached. "
                   "Check it is running, then try again.") from exc


def _pat_workflow_guard(request: Request, definition: dict,
                        trigger: str, enabled: bool) -> bool:
    """FIX13-SEC: a PAT may draft a benign manual workflow for the
    owner to review. It may not plant send/skill/agent/file-write/
    external-notify/sub-workflow/saved-secret steps, nor enable a
    scheduled/event trigger (persistence that outlives the token).
    Returns True when the caller is a PAT (create then withholds
    the webhook credential, so the token cannot run its own draft
    through the public webhook either)."""
    from ..account_security import request_is_pat

    if not request_is_pat(request):
        return False
    if enabled and trigger != "manual":
        raise HTTPException(
            status_code=403,
            detail="An API token cannot enable a scheduled or event "
                   "workflow — save it disabled for the owner to "
                   "review and switch on.")
    dangerous = pat_dangerous_nodes(definition)
    if dangerous:
        raise HTTPException(
            status_code=403,
            detail="An API token cannot save a workflow with "
                   "send/skill/agent/file-write/external-notify/"
                   "sub-workflow/saved-secret steps "
                   f"({', '.join(dangerous[:5])}) — the owner must "
                   "add those in a signed-in session.")
    return True


@router.post("/workflows", status_code=201)
async def create_workflow(payload: WorkflowCreateIn, request: Request,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    # P51B19-B: a blank (spaces-only) name saved a workflow the
    # person could not identify in their list; automations
    # already refuse this plainly. Padded names are trimmed.
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422,
                            detail="Enter a workflow name.")
    try:
        validate_definition(payload.definition)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    err = validate_workflow_trigger(payload.trigger)
    if err:
        raise HTTPException(status_code=422, detail=err)
    via_pat = _pat_workflow_guard(
        request, payload.definition, payload.trigger,
        bool(payload.enabled))
    stored_ack = _require_send_ack(
        payload.definition, payload.effect_ack_hash) \
        if payload.enabled else None
    shown_once: dict = {}

    async def _produce():
        raw_token, token_hash = _new_webhook_token()
        if via_pat:
            # Minted but never shown: the token that drafted this
            # workflow must not hold a credential that runs it.
            raw_secret, stored_secret = None, _mint_unshown_webhook_secret()
        else:
            raw_secret, stored_secret = _new_webhook_secret()
        wf = Workflow(
            id=f"wf-{uuid.uuid4().hex[:12]}",
            user_id=user.id,
            name=name,
            definition_json=json.dumps(payload.definition),
            trigger=payload.trigger,
            webhook_token=token_hash,
            webhook_secret=stored_secret,
            enabled=bool(payload.enabled),
            effect_ack_hash=stored_ack,
            # RK-A: honour definition.settings.timezone (e.g.
            # Asia/Kolkata); absent means world time (UTC).
            next_run=workflow_next_run(
                payload.trigger, payload.definition),
        )
        db.add(wf)
        await db.commit()
        await db.refresh(wf)
        out = _wf_out(wf, await _scheduler_enabled(db))
        if not via_pat:
            shown_once["webhook_token"] = raw_token
            shown_once["webhook_secret"] = raw_secret
            shown_once["webhook_url"] = (
                f"/api/workflows/{wf.id}/webhook?token={raw_token}")
        return out

    return await run_create_once(
        user.id, scope="workflow-create", label="workflow",
        kind="workflow", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once)


@router.get("/workflows")
async def list_workflows(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    # FIX28-B: light columns — _wf_out shows only whether a webhook
    # token is set, but the full entity hauled the token and the
    # webhook secret for every workflow on every list load.
    # FIX35-D: definition_json joined the haul — the list screen
    # shows name/trigger and the canvas loads the chosen workflow
    # whole from the detail route, but every listed row shipped
    # and parsed its full definition (100 workflows in the bench:
    # 1.10 MB payload). ``definition`` is omitted here, not
    # emptied; the detail route still returns it.
    rows = (await db.execute(
        select(Workflow.id, Workflow.name,
               Workflow.version, Workflow.trigger, Workflow.enabled,
               (Workflow.webhook_token.is_not(None)
                & (Workflow.webhook_token != "")).label("webhook_token_set"),
               Workflow.next_run, Workflow.created_at,
               # RK-A: schedule timezone only, extracted in SQL —
               # the definition itself stays off the list (FIX35-D).
               func.json_extract(
                   Workflow.definition_json,
                   "$.settings.timezone").label("timezone"))
        .where(Workflow.user_id == user.id)
        .order_by(desc(Workflow.created_at))
    )).all()
    scheduler = await _scheduler_enabled(db)
    return {"workflows": [{
        "id": row.id, "name": row.name,
        "version": row.version, "trigger": row.trigger,
        "enabled": row.enabled,
        "scheduler_enabled": scheduler,
        "effectively_enabled": bool(row.enabled) and (
            row.trigger == "manual" or scheduler),
        "webhook_token_set": bool(row.webhook_token_set),
        "next_run": row.next_run.isoformat() if row.next_run else None,
        "timezone": row.timezone if isinstance(
            row.timezone, str) and row.timezone.strip() else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    } for row in rows]}


@router.get("/workflows/{workflow_id}")
async def get_workflow(workflow_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    wf = await _get_owned_workflow(db, user, workflow_id)
    return _wf_out(wf, await _scheduler_enabled(db))


class EffectPreviewIn(BaseModel):
    definition: dict


@router.post("/workflows/effect-preview")
async def workflow_definition_effect_preview(
        payload: EffectPreviewIn, user=Depends(get_current_user)):
    """SB-02: same preview for an unsaved canvas/playground
    definition, so the confirm dialog shows the exact recipient/
    destination before the owner acknowledges send steps."""
    from ..effect_kernel import (workflow_effect_binding,
                                workflow_send_effects)

    expanded = _expanded_or_422(payload.definition)
    effects = workflow_send_effects(expanded)
    binding = workflow_effect_binding(expanded)
    return {
        "send_effects": effects,
        "summary": binding.summary if effects else "no send steps",
        "effect_ack_hash": binding.binding_hash if effects else None,
    }


@router.get("/workflows/{workflow_id}/effect-preview")
async def workflow_effect_preview(
        workflow_id: str, db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    """SB-02 enable-toggle UX: the exact send effects the owner
    would be approving, server-computed and plainly worded
    (recipient/destination), plus the ack hash to present when
    switching on. Owner-authenticated; the hash is not a secret —
    presenting it back is the acknowledgement."""
    from ..effect_kernel import (workflow_effect_binding,
                                workflow_send_effects)

    wf = await _get_owned_workflow(db, user, workflow_id)
    definition = _definition_of(wf)
    expanded = _expanded_or_422(definition)
    effects = workflow_send_effects(expanded)
    binding = workflow_effect_binding(expanded)
    return {
        "workflow_id": wf.id, "enabled": bool(wf.enabled),
        "send_effects": effects,
        "summary": binding.summary if effects else "no send steps",
        "effect_ack_hash": binding.binding_hash if effects else None,
        "effect_ack_current": _ack_current(wf),
    }


@router.put("/workflows/{workflow_id}")
async def update_workflow(workflow_id: str, payload: WorkflowIn, request: Request,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Update a workflow; a changed definition bumps the version, so
    runs stay attributable to the definition that produced them."""
    wf = await _get_owned_workflow(db, user, workflow_id)
    # P40-AUTO-AGENT: exact row read, for the conditional write
    # below — a concurrent save/delete landing between read and
    # write must lose with a plain 409, not be silently overwritten
    # (two saves used to both snapshot+bump the same version).
    seen = (wf.name, wf.definition_json, wf.version, wf.trigger,
            wf.enabled, wf.updated_at)
    try:
        validate_definition(payload.definition)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    # D-STAB6-3: a corrupt stored definition compares as {} — it
    # differs from any valid payload, so the update bumps the version
    # and overwrites it with the valid definition.
    err = validate_workflow_trigger(payload.trigger)
    if err:
        raise HTTPException(status_code=422, detail=err)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422,
                            detail="Enter a workflow name.")
    effective_enabled = bool(wf.enabled) \
        if payload.enabled is None else payload.enabled
    _pat_workflow_guard(
        request, payload.definition, payload.trigger,
        effective_enabled)
    changed = loads_or(seen[1], {}) != payload.definition
    # SB-01/SB-02: arming, or editing the definition of an armed
    # workflow, re-acknowledges the exact send effects; staying
    # armed unchanged keeps the stored ack only if it still
    # matches (a legacy armed row must re-acknowledge here too).
    # Switching off clears the ack: re-enabling confirms afresh.
    if effective_enabled:
        stored_ack = _require_send_ack(
            payload.definition,
            payload.effect_ack_hash
            or getattr(wf, "effect_ack_hash", None))
    else:
        stored_ack = None
    if changed:
        await _snapshot_version(db, wf)
    result = await db.execute(
        update(Workflow).where(
            Workflow.id == workflow_id, Workflow.user_id == user.id,
            Workflow.name == seen[0],
            Workflow.definition_json == seen[1],
            Workflow.version == seen[2], Workflow.trigger == seen[3],
            Workflow.enabled == seen[4],
            Workflow.updated_at == seen[5])
        .values(
            name=name,
            definition_json=json.dumps(payload.definition),
            version=(seen[2] or 1) + 1 if changed else seen[2],
            trigger=payload.trigger, enabled=effective_enabled,
            effect_ack_hash=stored_ack,
            next_run=workflow_next_run(
                payload.trigger, payload.definition),
            updated_at=datetime.now(UTC)))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This workflow changed while you were saving — "
                   "reload it and save again.")
    await db.commit()
    await db.refresh(wf)
    return _wf_out(wf, await _scheduler_enabled(db))


@router.delete("/workflows/{workflow_id}")
async def delete_workflow(workflow_id: str, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    wf = await _get_owned_workflow(db, user, workflow_id)
    # FIX24-E2E: clicked delete unjournaled (tool delete already
    # was); undo restores it turned OFF, webhook secrets excluded.
    from ..undo_journal import journal_add
    entry = await journal_add(
        db, user.id, action="delete_workflow",
        surface="work.workflows",
        label=f"Deleted workflow '{wf.name}'",
        inverse_kind="workflow_restore",
        payload={"mode": "recreate",
                 "workflow": {"id": wf.id, "name": wf.name,
                              "definition_json": wf.definition_json,
                              "version": wf.version or 1,
                              "trigger": wf.trigger,
                              "enabled": bool(wf.enabled)}},
        actor="user")
    await db.delete(wf)
    await db.commit()
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.post("/workflows/{workflow_id}/run", status_code=202)
async def run_workflow(workflow_id: str, payload: RunIn,
                       background_tasks: BackgroundTasks,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Start a manual run in the background (D-WF-2, SG-0637).

    Returns 202 with the run row immediately — a slow node never
    blocks the response — and the run completes in the background;
    poll ``GET /workflows/{id}/runs/{run_id}`` (or the Activity feed)
    for live status. An idempotency key that matches a finished or in-flight run
    returns that run without re-executing.
    """
    wf = await _get_owned_workflow(db, user, workflow_id)
    definition = _definition_of(wf)
    # P11-AUTO-AGENT: idempotency first — a replay (including one
    # still running) returns the existing run; it must neither
    # execute twice nor 429 against the daily cap it already used.
    if payload.idempotency_key:
        existing = await _existing_idempotent_run(
            db, wf.id, payload.idempotency_key)
        if existing:
            return _run_out(existing, definition)
    _require_enabled(wf)
    # P28-AUTO-AGENT: the cap claim is atomic with run creation in
    # _queue_background_run; this route's old count-then-create
    # copy also failed open on a stored invalid cap ("5", 0, true)
    # where every other path fails closed.
    try:
        run = await _queue_background_run(
            db, wf, payload.input, background_tasks, user,
            idempotency_key=payload.idempotency_key,
            definition=definition)
    except DailyCapReached as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _run_out(run, definition)


@router.get("/workflows/{workflow_id}/runs")
async def list_runs(workflow_id: str, limit: int = 100,
                    db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    wf = await _get_owned_workflow(db, user, workflow_id)
    definition = _definition_of(wf)
    # P9-BACKEND: bounded (newest first) — runs accumulate per execution.
    # FIX36-D: light columns too — input/output JSON never leaves
    # SQLite for the list (see _run_out light).
    rows = (await db.execute(
        select(WorkflowRun.id, WorkflowRun.workflow_id,
               WorkflowRun.status, WorkflowRun.node_results_json,
               WorkflowRun.error, WorkflowRun.replay_of,
               WorkflowRun.started_at, WorkflowRun.finished_at)
        .where(WorkflowRun.workflow_id == workflow_id)
        .order_by(desc(WorkflowRun.started_at))
        .limit(max(1, min(limit, 500)))
    )).all()
    # FIX44-D: parsing every listed run's node results and
    # building its step previews is CPU work (100 runs x 200 KB
    # in the bench: ~1.4 s) — it ran on the event loop, freezing
    # chat streaming and every poll behind a history open.
    import asyncio  # noqa: PLC0415
    from types import SimpleNamespace  # noqa: PLC0415

    plain = [SimpleNamespace(**row._mapping) for row in rows]
    runs = await asyncio.to_thread(
        lambda: [_run_out(r, definition, light=True) for r in plain])
    return {"runs": runs}


@router.get("/workflows/{workflow_id}/runs/{run_id}")
async def get_run(workflow_id: str, run_id: str, db: AsyncSession = Depends(get_db),
                  user=Depends(get_current_user)):
    """Single-run live status (D-WF-1, SG-0634): node results are
    persisted after every node, so this reflects the run mid-flight,
    from any workspace."""
    wf, run = await _get_owned_run(db, user, workflow_id, run_id)
    return _run_out(run, _definition_of(wf))


@router.get("/workflow-runs")
async def list_recent_workflow_runs(db: AsyncSession = Depends(get_db),
                                    user=Depends(get_current_user), limit: int = 20,
                                    status: str | None = None):
    """Return recent run summaries for Activity without workflow inputs or outputs.

    ``?status=awaiting_input`` lists blocked runs across workspaces
    (D-WF-7, SG-0641); any other run status filters the same way.
    """
    params = PaginationParams(limit=limit)
    if status is not None and status not in RUN_STATUSES:
        raise HTTPException(status_code=422, detail="That run state is not one Sangam knows. "
               "Clear the filter or choose a state from the list.")
    # FIX30-C: summaries need node ids + per-node status/prompt
    # only. The old query hauled every run's node_results_json
    # (outputs included) plus its workflow's whole definition —
    # duplicated per run — and JSON-parsed both on the loop
    # (50 runs x 300 KB definition + 200 KB results in the bench),
    # for a response that carries neither. SQL extracts the small
    # pieces; subgraph definitions (rare) fall back to the full
    # definition + expansion, and corrupt shapes degrade to an
    # empty summary instead of crashing the Activity feed.
    from sqlalchemy import text as _text  # noqa: PLC0415

    query = (
        select(WorkflowRun.id, WorkflowRun.workflow_id, Workflow.name,
               WorkflowRun.status, WorkflowRun.started_at)
        .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
        .where(WorkflowRun.user_id == user.id, Workflow.user_id == user.id)
        .order_by(WorkflowRun.started_at.desc().nulls_last(), WorkflowRun.id.desc())
        .limit(params.limit)
    )
    if status is not None:
        query = query.where(WorkflowRun.status == status)
    rows = (await db.execute(query)).all()
    if not rows:
        return {"runs": []}
    run_ids = [r[0] for r in rows]
    workflow_ids = list(dict.fromkeys(r[1] for r in rows))

    def _placeholders(prefix, values):
        return ", ".join(f":{prefix}{i}" for i in range(len(values)))

    def _params(prefix, values):
        return {f"{prefix}{i}": v for i, v in enumerate(values)}

    # Node ids/types per workflow, in definition order.
    node_ids: dict[str, list[str]] = {wid: [] for wid in workflow_ids}
    subgraph_workflows: set[str] = set()
    node_rows = (await db.execute(_text(
        "SELECT w.id, node.key, "
        "CASE WHEN node.type = 'object' THEN "
        "json_extract(node.value, '$.id', '$.type') END "
        "FROM workflows AS w, json_each("
        "CASE WHEN json_valid(w.definition_json) = 1 THEN "
        "CASE WHEN json_type(w.definition_json, '$.nodes') = 'array' "
        "THEN w.definition_json ELSE '{\"nodes\":[]}' END "
        "ELSE '{\"nodes\":[]}' END, '$.nodes') AS node "
        f"WHERE w.id IN ({_placeholders('w', workflow_ids)}) "
        "ORDER BY w.id, node.key"),
        _params("w", workflow_ids))).all()
    for wid, _key, raw in node_rows:
        if not raw:
            continue
        nid, ntype = loads_or(raw, [None, None])
        if ntype == "subgraph":
            subgraph_workflows.add(wid)
        if isinstance(nid, str):
            node_ids[wid].append(nid)
    if subgraph_workflows:
        full = (await db.execute(select(
            Workflow.id, Workflow.definition_json).where(
            Workflow.id.in_(list(subgraph_workflows))))).all()
        for wid, definition_json in full:
            definition = loads_or(definition_json, {})
            if not isinstance(definition, dict):
                node_ids[wid] = []
                continue
            try:
                expanded = _expanded(definition)
            except WorkflowError:
                expanded = definition
            node_ids[wid] = [
                n["id"] for n in (expanded or {}).get("nodes") or []
                if isinstance(n, dict) and isinstance(n.get("id"), str)]

    # Per-node status (+ prompt for the blocked node) per run.
    statuses: dict[str, dict[str, tuple]] = {rid: {} for rid in run_ids}
    status_rows = (await db.execute(_text(
        "SELECT r.id, entry.key, "
        "CASE WHEN entry.type = 'object' THEN "
        "json_extract(entry.value, '$.status', '$.prompt') END "
        "FROM workflow_runs AS r, json_each("
        "CASE WHEN json_valid(r.node_results_json) = 1 THEN "
        "CASE WHEN json_type(r.node_results_json) = 'object' "
        "THEN r.node_results_json ELSE '{}' END "
        "ELSE '{}' END) AS entry "
        f"WHERE r.id IN ({_placeholders('r', run_ids)})"),
        _params("r", run_ids))).all()
    for rid, nid, raw in status_rows:
        if not raw:
            statuses[rid][nid] = (None, "")
            continue
        node_status, prompt = loads_or(raw, [None, ""])
        if not isinstance(node_status, str):
            node_status = None
        if prompt is None:
            prompt = ""
        statuses[rid][nid] = (node_status, prompt)

    def _summary(wid, rid):
        counts = {"completed": 0, "failed": 0, "skipped": 0,
                  "awaiting_input": 0, "pending": 0}
        blocked = None
        ids = node_ids.get(wid, [])
        for nid in ids:
            node_status, prompt = statuses.get(rid, {}).get(
                nid, (None, ""))
            if node_status == "succeeded":
                counts["completed"] += 1
            elif node_status in ("failed", "failed_continued",
                                 "failed_branched"):
                counts["failed"] += 1
            elif node_status == "skipped":
                counts["skipped"] += 1
            elif node_status == "awaiting_input":
                counts["awaiting_input"] += 1
                blocked = {"node_id": nid, "prompt": prompt}
            else:
                counts["pending"] += 1
        return {"total": len(ids), **counts, "blocked": blocked}

    return {"runs": [
        {"id": run_id, "workflow_id": workflow_id,
         "workflow_name": name, "status": run_status,
         "started_at": started_at.isoformat() if started_at else None,
         "summary": _summary(workflow_id, run_id)}
        for run_id, workflow_id, name, run_status, started_at in rows
    ]}


@router.get("/workflows/{workflow_id}/runs/{run_id}/events")
async def list_run_events(workflow_id: str, run_id: str,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Audit trail for one run (D-WF-6, SG-0640): every lifecycle
    transition and human decision, in order, with actor + timestamp."""
    _, run = await _get_owned_run(db, user, workflow_id, run_id)
    rows = (await db.execute(
        select(WorkflowRunEvent).where(WorkflowRunEvent.run_id == run.id)
        .order_by(WorkflowRunEvent.created_at, WorkflowRunEvent.id)
    )).scalars().all()
    return {"events": [
        {"id": r.id, "event": r.event, "detail": r.detail,
         "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]}


@router.get("/workflows/{workflow_id}/runs/{run_id}/export")
async def export_run(workflow_id: str, run_id: str, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Export one run as a single JSON document (D-OPT6-7): the run
    row, its definition, inputs/outputs, per-node results, derived
    summary and the full audit-trail events — everything needed to
    hand the run to someone else or keep it as evidence. JSON only
    (no CSV/PDF: no traceability row requires export, and JSON covers
    the audit/debug use). The file is generated on demand; nothing is
    stored."""
    wf, run = await _get_owned_run(db, user, workflow_id, run_id)
    out = _run_out(run, _definition_of(wf))
    rows = (await db.execute(
        select(WorkflowRunEvent).where(WorkflowRunEvent.run_id == run.id)
        .order_by(WorkflowRunEvent.created_at, WorkflowRunEvent.id)
    )).scalars().all()
    # P24-AUTO-AGENT: the export is a file to hand to someone else,
    # so definition/input/output/event details are secret-scrubbed
    # like the workflow bundle — raw step credentials never ride
    # along. The owner's own run view is unchanged.
    document = scrub_for_export({
        "exported_at": datetime.now(UTC).isoformat(),
        "format": "sangam-workflow-run/1",
        "workflow": {"id": wf.id, "name": wf.name, "version": wf.version},
        "run": out,
        "definition": _definition_of(wf),
        "events": [
            {"id": r.id, "event": r.event, "detail": r.detail,
             "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in rows
        ],
    })
    filename = f"workflow-run-{run.id}.json"
    return JSONResponse(content=document, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, no-store",
    })


class AppRunIn(_IdempotentIn):
    inputs: dict = Field(default_factory=dict)


@router.get("/workflows/{workflow_id}/app")
async def workflow_app_form(workflow_id: str, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """App Mode (P3-76, D-P3-76-3): publish a workflow as a simple
    form — named inputs only, derived from definition.app.inputs or
    {{input.x}} references. No graph, no other fields."""
    wf = await _get_owned_workflow(db, user, workflow_id)
    return {"workflow_id": wf.id, **app_form_schema(_definition_of(wf), wf.name)}


@router.post("/workflows/{workflow_id}/app/run", status_code=202)
async def workflow_app_run(workflow_id: str, payload: AppRunIn,
                           background_tasks: BackgroundTasks,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Run the App Mode form: unknown inputs and missing required
    inputs are 422; the run itself is the normal background run."""
    wf = await _get_owned_workflow(db, user, workflow_id)
    _require_enabled(wf)
    schema = app_form_schema(_definition_of(wf), wf.name)
    known = {item["name"]: item for item in schema["inputs"]}
    unknown = sorted(set(payload.inputs) - set(known))
    if unknown:
        raise HTTPException(
            status_code=422,
            detail="Some of those inputs are not part of this "
                   "workflow form. Remove them and try again.")
    run_input = {}
    for name, item in known.items():
        if name in payload.inputs:
            run_input[name] = payload.inputs[name]
        elif item.get("default") is not None:
            run_input[name] = item["default"]
        elif item.get("required"):
            raise HTTPException(status_code=422, detail=f"Please fill in {name} before running this "
               "workflow.")
    # P28-AUTO-AGENT: App Mode is a new run — the daily cap applies
    # (it bypassed the cap entirely before). P31-AUTO-AGENT: it also
    # takes an idempotency key, like the manual run.
    try:
        run = await _queue_background_run(
            db, wf, run_input, background_tasks, user,
            idempotency_key=_derived_idempotency_key(
                "app", payload.idempotency_key),
            definition=_definition_of(wf))
    except DailyCapReached as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**_run_out(run, _definition_of(wf)),
            "app_title": schema["title"],
            "deduplicated": bool(getattr(run, "_deduplicated", False))}



async def _queue_partial_rerun(db, wf, old, *, merged, resume_outputs,
                               resume_results, idempotency_key,
                               event, detail, background_tasks, user):
    """Create + queue one partial re-run, exactly once per key.

    P31-AUTO-AGENT: a double-clicked re-run executed the changed
    steps twice. The derived key rides the P19 partial unique
    index; a repeat (or a concurrent loser) returns the first
    re-run and queues nothing.
    """
    if idempotency_key:
        existing = await _existing_idempotent_run(
            db, wf.id, idempotency_key)
        if existing is not None:
            object.__setattr__(existing, "_deduplicated", True)
            return existing
    run = WorkflowRun(
        id=f"wfr-{uuid.uuid4().hex[:12]}",
        workflow_id=wf.id, user_id=wf.user_id, status="running",
        input_json=json.dumps(merged),
        output_json=json.dumps(resume_outputs),
        node_results_json=json.dumps(resume_results),
        replay_of=old.id, idempotency_key=idempotency_key,
        started_at=datetime.now(UTC),
    )
    db.add(run)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        if idempotency_key:
            existing = await _existing_idempotent_run(
                db, wf.id, idempotency_key)
            if existing is not None:
                await db.refresh(existing)
                object.__setattr__(existing, "_deduplicated", True)
                return existing
        raise
    await _record_workflow_event(db, run, event, detail)
    await db.commit()
    await db.refresh(run)
    object.__setattr__(run, "_deduplicated", False)
    background_tasks.add_task(
        execute_workflow_run_background, run.id, user.id)
    return run

class RerunChangedIn(_IdempotentIn):
    input_patch: dict | None = None



class RerunPlanIn(BaseModel):
    definition: dict | None = None


@router.post("/workflows/{workflow_id}/runs/{run_id}/rerun-plan")
async def rerun_plan(workflow_id: str, run_id: str, payload: RerunPlanIn,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Preview partial re-execution (P7-15): which nodes would re-run
    vs be reused, against the saved definition or an unsaved canvas
    draft supplied by the client. Executes nothing."""
    wf, old = await _get_owned_run(db, user, workflow_id, run_id)
    definition = payload.definition or _definition_of(wf)
    try:
        plan = plan_partial_rerun(definition, loads_or(old.node_results_json, {}))
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    return {"run_id": old.id, "plan": plan}


@router.post("/workflows/{workflow_id}/runs/{run_id}/rerun-changed", status_code=202)
async def rerun_changed(workflow_id: str, run_id: str, payload: RerunChangedIn,  # noqa: PLR0913,PLR0917 — FastAPI route signature (path/body/tasks/db/user)
                        background_tasks: BackgroundTasks,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """Partial re-execution (P3-76): re-run only changed steps (and
    their downstream dependents) of a previous run against the
    current definition; unchanged succeeded steps are reused from
    the checkpoint. The plan is returned with the new run."""
    wf, old = await _get_owned_run(db, user, workflow_id, run_id)
    _require_enabled(wf)
    definition = _definition_of(wf)
    try:
        plan = plan_partial_rerun(definition, loads_or(old.node_results_json, {}))
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    old_results = loads_or(old.node_results_json, {})
    old_outputs = loads_or(old.output_json, {})
    resume_results = {nid: old_results[nid] for nid in plan["reuse"]
                      if nid in old_results}
    resume_outputs = {nid: old_outputs[nid] for nid in plan["reuse"]
                      if nid in old_outputs}
    merged = loads_or(old.input_json, {})
    if payload.input_patch:
        merged.update(payload.input_patch)
    run = await _queue_partial_rerun(
        db, wf, old, merged=merged, resume_outputs=resume_outputs,
        resume_results=resume_results,
        idempotency_key=_derived_idempotency_key(
            "rerun-changed", payload.idempotency_key, old.id),
        event="run.partial_rerun",
        detail=(f"Partial re-execution of {old.id}: re-running "
                f"{', '.join(plan['rerun']) or 'nothing'}; reusing "
                f"{', '.join(plan['reuse']) or 'nothing'}"
                + (" (old run has no node fingerprints, so nothing "
                   "was provably unchanged)"
                   if plan["fingerprints_missing"] else "")),
        background_tasks=background_tasks, user=user)
    return {**_run_out(run, definition), "plan": plan,
            "deduplicated": bool(getattr(run, "_deduplicated", False))}


class RerunFromStepIn(_IdempotentIn):
    node_id: str = Field(min_length=1, max_length=200)
    input_patch: dict | None = None


@router.post("/workflows/{workflow_id}/runs/{run_id}/rerun-from-step",
             status_code=202)
async def rerun_from_step(workflow_id: str, run_id: str,  # noqa: PLR0913,PLR0917 — FastAPI route signature
                          payload: RerunFromStepIn,
                          background_tasks: BackgroundTasks,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Re-run from one step (P10-AUTO): that step and everything
    downstream run again against the current definition; steps that
    succeeded before and are not downstream are reused from the
    checkpoint. Owner-scoped; the plan is returned with the new run."""
    wf, old = await _get_owned_run(db, user, workflow_id, run_id)
    _require_enabled(wf)
    definition = _definition_of(wf)
    try:
        plan = plan_rerun_from_step(
            definition, loads_or(old.node_results_json, {}),
            payload.node_id)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    old_results = loads_or(old.node_results_json, {})
    old_outputs = loads_or(old.output_json, {})
    resume_results = {nid: old_results[nid] for nid in plan["reuse"]
                      if nid in old_results}
    resume_outputs = {nid: old_outputs[nid] for nid in plan["reuse"]
                      if nid in old_outputs}
    merged = loads_or(old.input_json, {})
    if payload.input_patch:
        merged.update(payload.input_patch)
    run = await _queue_partial_rerun(
        db, wf, old, merged=merged, resume_outputs=resume_outputs,
        resume_results=resume_results,
        idempotency_key=_derived_idempotency_key(
            "rerun-from-step", payload.idempotency_key,
            f"{old.id}:{payload.node_id}"),
        event="run.rerun_from_step",
        detail=(f"Re-run from step {payload.node_id} of {old.id}: "
                f"re-running {', '.join(plan['rerun']) or 'nothing'}; "
                f"reusing {', '.join(plan['reuse']) or 'nothing'}"),
        background_tasks=background_tasks, user=user)
    return {**_run_out(run, definition), "plan": plan,
            "deduplicated": bool(getattr(run, "_deduplicated", False))}


@router.post("/workflows/{workflow_id}/runs/{run_id}/pause", status_code=202)
async def pause_run(workflow_id: str, run_id: str, db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    """Pause a running run (D-WF-4, SG-0635). P12-AUTO-AGENT: the
    pause interrupts a long step promptly (Wait/HTTP/loop/agent or a
    retry backoff) instead of waiting for it to finish; the
    interrupted step stays pending and re-runs on resume, and the
    checkpoint is kept. Returns 202; poll until status is ``paused``.

    D-OPT6-4: the run is re-read after the request is recorded. If it
    finished in the meantime, the pause arrived too late and this
    returns 409 ``run already finished (<status>)`` instead of a 202
    that looks like success; the ``run.pause_requested`` event stays
    in the audit trail (a pause WAS requested). The executor itself is
    unchanged: a pause that arrives while the last node executes
    legitimately loses, and converting a fully-completed run to
    ``paused`` would be a lie in the other direction.
    """
    wf, run = await _get_owned_run(db, user, workflow_id, run_id)
    if run.status != "running":
        raise HTTPException(status_code=409, detail="This run is not running any more, so it "
               "cannot be paused.")
    request_workflow_run_pause(run.id)
    await _record_workflow_event(
        db, run, "run.pause_requested",
        "Pause requested; a long step stops promptly and re-runs "
        "on resume.")
    await db.commit()
    await db.refresh(run)
    if run.status in ("succeeded", "succeeded_with_errors", "failed",
                      "cancelled", "interrupted"):
        clear_workflow_run_controls(run.id)
        raise HTTPException(
            status_code=409,
            detail="This run already finished, so the pause "
               "arrived too late.")
    return _run_out(run, _definition_of(wf))


@router.post("/workflows/{workflow_id}/runs/{run_id}/cancel", status_code=202)
async def cancel_run(workflow_id: str, run_id: str, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Cancel a running, paused or awaiting-input run (D-WF-4,
    SG-0635). P12-AUTO-AGENT: a running run's long step is
    interrupted promptly; a paused/awaiting run has no executor, so
    it is cancelled here and now (before, cancelling a paused run
    returned 202 and nothing ever happened, and an awaiting-input
    run could not be cancelled at all). Completed node outputs are
    kept and the run ends ``cancelled``. Returns 202.

    D-OPT6-4: same late-arrival check as pause — if the run finished
    between the status check and the recorded request, this returns
    409 ``run already finished (<status>)`` instead of a 202 that
    looks like success. Phase 4 milestone: ``cancelled`` is excluded
    from that check — with instant nodes the executor can honour this
    very cancel and mark the run cancelled before the re-read, which
    is the cancel succeeding, not arriving too late (the adversarial
    probe caught the 409 live). Only a run that ended some other way
    (succeeded/failed/interrupted) beat the cancel.
    """
    wf, run = await _get_owned_run(db, user, workflow_id, run_id)
    if run.status not in ("running", "paused", "awaiting_input"):
        raise HTTPException(status_code=409, detail="This run has already finished, so it cannot "
               "be cancelled.")
    request_workflow_run_cancel(run.id)
    await _record_workflow_event(
        db, run, "run.cancel_requested",
        "Cancel requested; a long step stops promptly.")
    if run.status in ("paused", "awaiting_input"):
        # No executor is running to honour the flag: finalize here.
        # P38-STRESS: one conditional UPDATE from the exact status
        # read — a concurrent finalize/resume outcome is never
        # clobbered, and the cancelled event + notification land
        # only for the winner, atomically with the state.
        read_status = run.status
        results = loads_or(run.node_results_json, {})
        node_results_json = run.node_results_json
        if isinstance(results, dict):
            for result in results.values():
                if isinstance(result, dict) and result.get(
                        "status") == "awaiting_input":
                    result["status"] = "pending"
                    result["reason"] = "cancelled while waiting for input"
                    result.pop("prompt", None)
            node_results_json = json.dumps(results)
        finished_at = datetime.now(UTC)
        result = await db.execute(
            update(WorkflowRun)
            .where(WorkflowRun.id == run.id,
                   WorkflowRun.status == read_status)
            .values(status="cancelled", error=None,
                    finished_at=finished_at,
                    node_results_json=node_results_json)
            .execution_options(synchronize_session=False))
        if result.rowcount == 1:
            run.status = "cancelled"
            run.error = None
            run.finished_at = finished_at
            run.node_results_json = node_results_json
            clear_workflow_run_controls(run.id)
            await _record_workflow_event(
                db, run, "run.cancelled",
                "Cancelled while paused; completed step outputs kept.")
            from ..notifications import record_workflow_run_notification

            await record_workflow_run_notification(db, run, wf.name)
    await db.commit()
    await db.refresh(run)
    if run.status in ("succeeded", "succeeded_with_errors", "failed",
                      "interrupted"):
        clear_workflow_run_controls(run.id)
        raise HTTPException(
            status_code=409,
            detail="This run already finished, so the cancel "
               "arrived too late.")
    return _run_out(run, _definition_of(wf))


@router.post("/workflows/{workflow_id}/runs/{run_id}/resume", status_code=202)
async def resume_run(workflow_id: str, run_id: str, payload: ResumeIn,
                     background_tasks: BackgroundTasks,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Resume a paused / awaiting_input / failed / interrupted run
    from its checkpoint (D-WF-4, SG-0635/0636/0641/0643).

    Succeeded nodes are reused, never re-executed. ``human_input``
    supplies only the values the blocked node asked for; an optional
    ``input_patch`` redirects the remaining nodes' input. Creates a
    new run row linked via ``replay_of`` and executes it in the
    background; returns 202 with the new run row.
    """
    wf, run = await _get_owned_run(db, user, workflow_id, run_id)
    _require_enabled(wf)
    try:
        new_run = await create_resumed_run_row(
            wf, db, run,
            human_input=payload.human_input or None,
            input_patch=payload.input_patch)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    background_tasks.add_task(execute_workflow_run_background, new_run.id, user.id)
    return _run_out(new_run, _definition_of(wf))


@router.post("/workflows/{workflow_id}/runs/{run_id}/redirect", status_code=202)
async def redirect_run(workflow_id: str, run_id: str, payload: RedirectIn,
                       background_tasks: BackgroundTasks,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Redirect a paused / awaiting-input run (D-WF-4, SG-0635):
    resume it from its checkpoint with an ``input_patch`` that
    changes the remaining nodes' input (e.g. a different destination
    URL or text). The redirect is recorded as its own audit event.
    A running run must be paused first — redirecting mid-node would
    change the input of a node already executing.
    """
    wf, run = await _get_owned_run(db, user, workflow_id, run_id)
    _require_enabled(wf)
    if run.status not in ("paused", "awaiting_input"):
        raise HTTPException(
            status_code=409,
            detail="Pause this run first, then change where it "
               "goes next.")
    if not payload.input_patch:
        raise HTTPException(status_code=422, detail="Give at least one changed input for the "
               "rest of this run.")
    try:
        new_run = await create_resumed_run_row(
            wf, db, run, input_patch=payload.input_patch)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    await _record_workflow_event(
        db, new_run, "run.redirected",
        f"Redirected from {run.id}; input patch keys: "
        f"{', '.join(sorted(payload.input_patch))}.")
    await db.commit()
    background_tasks.add_task(execute_workflow_run_background, new_run.id, user.id)
    return _run_out(new_run, _definition_of(wf))


class ReplayIn(_IdempotentIn):
    pass


@router.post("/workflows/{workflow_id}/runs/{run_id}/replay", status_code=202)
async def replay_run(workflow_id: str, run_id: str,
                     background_tasks: BackgroundTasks,
                     payload: ReplayIn | None = Body(default=None),
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Replay a run from its original input (full re-execution, unlike
    resume-from-checkpoint). Creates a new run row linked via
    ``replay_of`` and executes it in the background; returns 202.
    P31-AUTO-AGENT: an optional idempotency key makes a double-click
    or retried request return the first replay instead of running
    the whole flow again; no body at all still works as before."""
    wf, old = await _get_owned_run(db, user, workflow_id, run_id)
    _require_enabled(wf)
    run = await _queue_background_run(
        db, wf, loads_or(old.input_json, {}), background_tasks, user,
        replay_of=old.id,
        idempotency_key=_derived_idempotency_key(
            "replay", payload.idempotency_key if payload else None,
            old.id))
    return {**_run_out(run, _definition_of(wf)),
            "deduplicated": bool(getattr(run, "_deduplicated", False))}


@public_router.post("/workflows/{workflow_id}/webhook", status_code=201)
async def webhook_run(workflow_id: str, request: Request, token: str | None = None,
                      db: AsyncSession = Depends(get_db)):
    """Webhook trigger, two authentications (Phase 5 signed webhooks):
    the per-workflow token query param, OR an HMAC-SHA256 signature
    of the raw request body (header X-Sangam-Signature: ``sha256=<hex>``)
    using the per-workflow secret. A wrong token/signature returns 404
    (not 401) so workflow ids cannot be probed for existence.

    Webhooks stay synchronous (unlike manual runs): external callers
    need the result in the response. P31-AUTO-AGENT: an
    ``Idempotency-Key`` header makes a re-delivered webhook return
    the first delivery's run instead of executing the flow again —
    external callers retry, and the flow may spend or send.
    """
    import hashlib
    import hmac as _hmac

    raw_body = await request.body()
    try:
        payload = json.loads(raw_body or b"{}")
    except (ValueError, RecursionError):  # P16-STRESS: deep nesting
        raise HTTPException(status_code=400, detail="That request could not be read. Send it "
               "again in the form this workflow expects.") from None
    wf = await db.get(Workflow, workflow_id)
    authed = False
    if wf and _webhook_token_matches(wf.webhook_token, token):
        authed = True
        if len(wf.webhook_token or "") != 64:
            # Legacy plaintext row: upgrade to the hash now that the
            # caller proved possession, so plaintext does not linger.
            wf.webhook_token = hash_token(token)
            await db.commit()
    if not authed and wf and wf.webhook_secret:
        sig = request.headers.get("x-sangam-signature", "")
        if sig.startswith("sha256="):
            # FIX5-SEC: stored form is enc:v1: Fernet; a legacy
            # plaintext row still verifies (back-compat) and is
            # upgraded on first successful use. A secret that
            # cannot be decrypted (MASTER_KEY changed) is simply
            # not authenticated — uniform 404, never a 500 that
            # confirms the workflow exists.
            try:
                raw_secret = decrypt_webhook_secret(wf.webhook_secret)
            except EncryptionError:
                raw_secret = None
            if raw_secret:
                expected = _hmac.new(
                    raw_secret.encode(), raw_body,
                    hashlib.sha256).hexdigest()
                authed = secrets.compare_digest(
                    sig[len("sha256="):], expected)
                if authed and not is_encrypted_webhook_secret(
                        wf.webhook_secret):
                    upgraded = try_encrypt_webhook_secret(raw_secret)
                    if upgraded is not None:
                        wf.webhook_secret = upgraded
                        await db.commit()
    if not wf or not authed:
        raise HTTPException(status_code=404, detail="Workflow not found")
    raw_key = (request.headers.get("idempotency-key") or "").strip()
    if len(raw_key) > 128:
        raise HTTPException(
            status_code=422,
            detail="That repeat-protection key is too long. "
               "Keep it to 128 characters or fewer.")
    try:
        _clean_idempotency_key(raw_key or None)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    derived_key = _derived_idempotency_key("webhook", raw_key or None)
    if derived_key:
        # A re-delivery returns the original run even if the owner
        # has since disabled the workflow: it already happened, and
        # answering with its result is the truthful reply.
        existing = await _existing_idempotent_run(db, wf.id, derived_key)
        if existing is not None:
            return {**_run_out(existing, _definition_of(wf)),
                    "deduplicated": True}
    if not wf.enabled:
        raise HTTPException(status_code=422, detail="This workflow is switched off. Switch it on "
               "before running it.")
    try:
        run = await run_workflow_row(
            wf, db, payload if isinstance(payload, dict) else {},
            idempotency_key=derived_key)
    except WorkflowError as exc:
        # P27-AUTO-AGENT: the daily cap (and a corrupt definition)
        # now refuse here too — plainly, not as a 500.
        # P28-AUTO-AGENT: 429 only when the cap is reached; a broken
        # cap setting is a 422 to fix.
        raise HTTPException(
            status_code=429 if isinstance(exc, DailyCapReached) else 422,
            detail=str(exc)) from exc
    return {**_run_out(run, _definition_of(wf)), "deduplicated": False}


# --- P8-LIFE-1: version history, bundle share, bulk run ---

async def _snapshot_version(db: AsyncSession, wf: Workflow) -> None:
    """Keep the previous definition (capped at 50 per workflow)."""
    if WorkflowVersion is None:
        return
    db.add(WorkflowVersion(
        workflow_id=wf.id, user_id=wf.user_id, version=wf.version or 1,
        name=wf.name, definition_json=wf.definition_json))
    # FIX30-C: prune by id only — every save hauled all 50 stored
    # definitions whole to delete the tail one by one.
    stale_ids = (await db.execute(select(WorkflowVersion.id).where(
        WorkflowVersion.workflow_id == wf.id)
        .order_by(desc(WorkflowVersion.created_at))
        .offset(49))).scalars().all()
    if stale_ids:
        from sqlalchemy import delete as _sa_delete  # noqa: PLC0415

        await db.execute(_sa_delete(WorkflowVersion).where(
            WorkflowVersion.id.in_(stale_ids))
            .execution_options(synchronize_session=False))


@router.get("/workflows/{workflow_id}/versions")
async def list_workflow_versions(workflow_id: str, db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    # FIX43-D: light columns (the workflow entity also hauled its
    # webhook token/secret) and one precomputed differ for all 50
    # versions, memoised by definition hash — repeated saves of
    # the same definition parsed and diffed whole every time
    # (bench 50 versions x 20 nodes: 897 ms, 2.5 MB peak). A
    # version byte-identical to current diffs empty without
    # parsing. Payload identical.
    wf = (await db.execute(select(
        Workflow.id, Workflow.version, Workflow.definition_json)
        .where(Workflow.id == workflow_id,
               Workflow.user_id == user.id))).first()
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    rows = (await db.execute(select(
        WorkflowVersion.id, WorkflowVersion.version,
        WorkflowVersion.name, WorkflowVersion.created_at,
        WorkflowVersion.definition_json).where(
        WorkflowVersion.workflow_id == wf.id,
        WorkflowVersion.user_id == user.id)
        .order_by(desc(WorkflowVersion.created_at)).limit(50))).all()
    differ = make_definition_differ(loads_or(wf.definition_json, {}))
    empty = {"added_nodes": [], "removed_nodes": [],
             "changed_nodes": [], "added_edges": [],
             "removed_edges": []}
    diffs: dict[str, dict] = {}
    versions = []
    for r in rows:
        if r.definition_json == wf.definition_json:
            diff = empty
        else:
            key = hashlib.sha256(
                (r.definition_json or "").encode()).hexdigest()
            diff = diffs.get(key)
            if diff is None:
                diff = diffs[key] = differ(
                    loads_or(r.definition_json, {}))
        versions.append({
            "id": r.id, "version": r.version, "name": r.name,
            "created_at": r.created_at.isoformat()
            if r.created_at else None,
            "diff_from_current": diff,
        })
    return {"current_version": wf.version, "versions": versions}


@router.post("/workflows/{workflow_id}/versions/{version_id}/restore")
async def restore_workflow_version(workflow_id: str, version_id: str,
                                   request: Request,
                                   db: AsyncSession = Depends(get_db),
                                   user=Depends(get_current_user)):
    wf = await _get_owned_workflow(db, user, workflow_id)
    row = await db.get(WorkflowVersion, version_id)
    if row is None or row.workflow_id != wf.id or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Version not found")
    definition = loads_or(row.definition_json, {})
    try:
        validate_definition(definition)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    # FIX13-SEC: restoring a dangerous definition into a live
    # workflow is the same plant as saving it directly.
    _pat_workflow_guard(request, definition, wf.trigger, wf.enabled)
    await _snapshot_version(db, wf)  # restoring is itself undoable
    wf.name = row.name or wf.name
    wf.definition_json = json.dumps(definition)
    # SB-01 restore quarantine: a restored definition never revives
    # authority — it comes back switched off until the owner
    # re-arms it (send steps then need the effect ack).
    wf.enabled = False
    wf.effect_ack_hash = None
    wf.version = (wf.version or 1) + 1
    wf.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(wf)
    return _wf_out(wf, await _scheduler_enabled(db))


@router.get("/workflows/{workflow_id}/bundle")
async def export_workflow_bundle(workflow_id: str, db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    wf = await _get_owned_workflow(db, user, workflow_id)
    return workflow_bundle(wf.name, _definition_of(wf))


class BundleImportIn(KeyedIn):
    bundle: dict
    name: str | None = Field(default=None, max_length=200)


@router.post("/workflows/import-bundle", status_code=201)
async def import_workflow_bundle(payload: BundleImportIn,
                                 request: Request,
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    try:
        name, definition = parse_workflow_bundle(payload.bundle)
    except WorkflowError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    # FIX19-BACKEND: importing is paused/manual, but a PAT could
    # still plant send/skill/agent/file-write steps the create and
    # restore guards refuse — the owner enabling the import later
    # would run steps the token was never allowed to save.
    _pat_workflow_guard(request, definition, "manual", False)
    async def _produce():
        wf = Workflow(
            id=f"wf-{uuid.uuid4().hex[:12]}", user_id=user.id,
            name=payload.name or name, definition_json=json.dumps(definition),
            # Importing never activates: paused + manual until reviewed.
            trigger="manual", enabled=False, webhook_token=_new_webhook_token()[1],
            webhook_secret=_mint_unshown_webhook_secret(), next_run=None)
        db.add(wf)
        await db.commit()
        await db.refresh(wf)
        return _wf_out(wf, await _scheduler_enabled(db))

    return await run_create_once(
        user.id, scope="workflow-bundle-import", label="imported workflow",
        kind="workflow", key=payload.idempotency_key,
        produce=_produce)


class BulkRunIn(_IdempotentIn):
    inputs: list[dict] = Field(min_length=1, max_length=20)


@router.post("/workflows/{workflow_id}/bulk-run", status_code=202)
async def bulk_run_workflow(workflow_id: str, payload: BulkRunIn,
                            background_tasks: BackgroundTasks,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Queue one run per input (max 20); ids returned for polling.

    P28-AUTO-AGENT: each bulk input is a new run and claims a
    daily-cap slot atomically (bulk bypassed the cap entirely).
    When the cap runs out mid-bulk the queued runs stand and the
    remainder is refused plainly in the response — never a
    fake-success count, never a silent partial.
    """
    wf = await _get_owned_workflow(db, user, workflow_id)
    _require_enabled(wf)
    wf_id = wf.id  # scalar: a lost idempotency race rolls back
    definition = _definition_of(wf)
    runs = []
    refused = 0
    refused_reason = None
    for index, run_input in enumerate(payload.inputs):
        try:
            # P31-AUTO-AGENT: one derived key per input index, so a
            # retried bulk returns the runs it already queued and
            # only the missing remainder is attempted (a mid-bulk
            # cap refusal stays honest on retry too).
            run = await _queue_background_run(
                db, wf, run_input, background_tasks, user,
                idempotency_key=_derived_idempotency_key(
                    "bulk", payload.idempotency_key, str(index)),
                definition=definition)
        except DailyCapReached as exc:
            refused = len(payload.inputs) - index
            refused_reason = str(exc)
            break
        except WorkflowError as exc:
            raise HTTPException(
                status_code=422, detail=str(exc)) from exc
        runs.append({"id": run.id, "status": run.status,
                     "deduplicated": bool(
                         getattr(run, "_deduplicated", False))})
    return {"workflow_id": wf_id, "runs": runs, "count": len(runs),
            "refused": refused, "refused_reason": refused_reason}
