"""
api_routes/code_agent_routes.py — Code Agent (autonomous coding) endpoints.
Sangam-native; no external product names in the API.
"""
import asyncio
import json
from dataclasses import replace

from backend.agent_runtime.ponytail import harvest_debt, validate_ponytail_mode
from backend.code_agent import run_ponytail_audit_agent, run_ponytail_review_agent
from backend.run_guardrails import (
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    release_run_idempotency,
    settle_and_release_claim,
)
from backend.run_history import (
    RunOutcome,
    append_step,
    begin_run,
    close_run,
    plain_run_error,
    replay_stream_events,
    step_to_dict,
)
from backend.tools.builtin import _get_workspace_root
from fastapi import Depends, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field, StrictBool, field_validator
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from .. import llm
from ..auth import get_current_user
from ..code_agent import (
    CHAT_AGENT_TOOLS,
    CODE_AGENT_TOOLS,
    run_agent,
    run_audit_agent,
    run_code_agent,
    run_lifecycle_agent,
    run_review_agent,
)
from ..database import get_db
from ..design_preview import (
    classify_preview_entry,
    inject_preview_reporter,
    prepare_design_preview,
    preview_error_document,
    stream_preview_with_reporter,
)
from ..models import UserPreference
from ..providers import CURATED_MODELS, get_catalog_model, load_openrouter_catalog_model
from ..providers.model_discovery import _infer_capabilities
from ..providers.ollama import ollama_chat_capabilities, read_ollama_chat_details
from .common import router


async def _claim_stream_run(user_id: str, scope: str, key: str | None,
                            label: str):
    """Claim one stream intent (P33-AUTO-AGENT).

    Returns ``(minted_run_id, claim_id, replay_response)``: exactly
    one of a fresh claim to run under, or a replay response that
    re-streams the original run's stored steps. A claim that
    cannot be decided fails closed (503, nothing starts).
    """
    import uuid as _uuid

    from fastapi import HTTPException

    minted_run_id = f"run-{_uuid.uuid4().hex[:12]}"
    if not key:
        return minted_run_id, None, None
    try:
        claim, is_new = await claim_run_idempotency(
            user_id, scope, key, resource_id=minted_run_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if is_new:
        return minted_run_id, claim["id"], None
    events = await replay_stream_events(claim, user_id, label)

    async def _replay():
        for event in events:
            yield f"data: {json.dumps(event)}\n\n"

    return minted_run_id, None, StreamingResponse(
        _replay(), media_type="text/event-stream")


class CodeAgentIn(BaseModel):
    # P33-AUTO-AGENT: bounded like delegate (20k task, 200k diff).
    task: str = Field(min_length=1, max_length=20000)
    model: str | None = None
    max_iterations: int = 12
    tdd_mode: StrictBool = False  # FIX50-B
    require_approval: list[str] | None = Field(default=None, max_length=32)
    # Phase 3 P3-4: run modes + the opt-in run lifecycle.
    # mode: 'build' (default) | 'review' | 'audit'. lifecycle runs the
    # task through the seven-stage run lifecycle (clarify → design →
    # plan → build → test → review → finish); stages are skippable per
    # run via skip_stages (validated stage ids, unknown → 422).
    mode: str = "build"
    lifecycle: StrictBool = False  # FIX50-B
    skip_stages: list[str] | None = Field(default=None, max_length=7)
    # P3-11: approval gates — lifecycle stages to pause BEFORE for a
    # human decision (stage-gate approvals in the P3-3 inbox; the run
    # board shows what is waiting and why). Lifecycle-only: a plain
    # loop has no stage boundaries to gate on.
    approval_gates: list[str] | None = Field(default=None, max_length=7)
    # P3-3: the id of the run this run resumes (from POST
    # /runs/{id}/resume). Recorded as a RunResumeLink once the new
    # run starts; the old run keeps its checkpointed steps.
    resumed_from: str | None = None
    # Phase 3 P3-15: project-scoped learnings for this run (injected
    # into the system prompt; scopes the decision check).
    project_id: str | None = None
    # Phase 3 P3-56: ponytail reuse-ladder mode for build runs
    # (off/lite/full/ultra; off = current behaviour). Lifecycle runs
    # have their own stage prompts and take no ponytail mode.
    ponytail_mode: str = "off"
    # Phase 3 P3-60: optional unified diff for review runs — the
    # deterministic surgical-changes flag (D-P60-3) runs over it.
    # Review mode only; build/audit runs ignore it.
    diff: str | None = Field(default=None, max_length=200000)
    # Phase 3 P3-37: enforced-loop options, all opt-in (off by
    # default). preflight scans the prompt + tool list + planned
    # writes before the run executes; fresh_review runs a
    # fresh-context reviewer after the build stage (lifecycle only);
    # remember stores quote-backed lessons from the finished run.
    preflight: StrictBool = False  # FIX50-B
    # P8-CODE-1: Ask/Plan/Bypass per run, monorepo scope, worktree isolation.
    permission_mode: str = "ask"
    scope: str = ""
    isolate: StrictBool = False  # FIX49-B
    planned_writes: list[str] | None = Field(default=None, max_length=64)
    fresh_review: StrictBool = False  # FIX50-B
    remember: StrictBool = False  # FIX49-B
    # P33-AUTO-AGENT: one key per user intent; a replay re-streams
    # the original run instead of running (and spending) again.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


def _validate_ponytail_request(payload: CodeAgentIn) -> str:
    """Validate the ponytail mode + lifecycle rule (Phase 3 P3-56).

    Returns the normalised mode; unknown modes and lifecycle runs
    carrying a ponytail mode are 422s, not guesses.
    """
    from fastapi import HTTPException  # noqa: PLC0415 — one import for this function's raise sites

    try:
        mode = validate_ponytail_mode(payload.ponytail_mode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.lifecycle and mode != "off":
        raise HTTPException(
            status_code=422,
            detail="That reuse choice works for build runs only. "
                   "Guided step-by-step runs already choose how "
                   "much to reuse at each step.")
    return mode


async def _resolve_run_model(model_id, db, user_id, task):
    """RY-F: Auto/combo/alias picks resolve in Agent/Code runs too.

    Chat resolved virtual models; these runs passed "auto" straight
    to the loop, so Agent answered "Unknown model" and Code failed
    with a generic error — the picker offered a choice the run
    surfaces could not call. Returns the concrete model id; a
    virtual model that cannot resolve is a plain 400, never a
    stream that dies mid-run.
    """
    from fastapi import HTTPException

    from ..auto_routing import (
        VirtualModelError,
        is_virtual_model,
        resolve_virtual_model,
    )

    if not is_virtual_model(model_id):
        return model_id
    try:
        resolved = await resolve_virtual_model(
            model_id, db, user_id=user_id,
            messages=[{"role": "user", "content": task}],
            allow_tools=True)
    except VirtualModelError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not resolved:
        # A bare unknown name is not virtual after all; the
        # existing unknown-model refusal decides, unchanged.
        return model_id
    if not resolved.get("model"):
        raise HTTPException(status_code=400, detail=(
            "No model is connected for that Auto choice yet. "
            "Add a provider key or start a local model, then "
            "try again."))
    return str(resolved["model"])


@router.post("/code-agent/run")
async def code_agent_run(payload: CodeAgentIn, db: AsyncSession = Depends(get_db),  # noqa: PLR0912, PLR0915 — one linear SSE loop + run recording; splitting would scatter the disconnect path
                         user=Depends(get_current_user)):
    """Run the Code Agent on a task. Streams SSE events: thought, tool_call, tool_result, done, error."""
    from fastapi import HTTPException  # noqa: PLC0415 — one import for this function's raise sites
    task = (payload.task or "").strip()
    if not task:
        raise HTTPException(status_code=422, detail="Write the task first.")

    model_id = payload.model or await llm.default_model_id(db, user_id=user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail=(
            "No model available. Add a provider key or start a "
            "local model, then try again."))
    model_id = await _resolve_run_model(model_id, db, user.id, task)

    max_iter = max(1, min(int(payload.max_iterations or 12), 25))
    requested_approvals = set(payload.require_approval or [])
    # Phase 3 P3-4: mode + lifecycle validation. Review/audit are
    # separate run modes, not lifecycle stages; lifecycle is build-only
    # (a review run already IS the review stage, in its own shape).
    mode = (payload.mode or "build").strip().lower()
    if mode not in ("build", "review", "audit", "ponytail-review",
                    "ponytail-audit"):
        raise HTTPException(status_code=422, detail="That run kind is not supported. Choose build, review, or audit.")  # P51B58-B plain words
    # Phase 3 P3-56: ponytail mode validation (helper, so the run
    # handler stays under the branch cap).
    ponytail_mode = _validate_ponytail_request(payload)
    if payload.lifecycle and mode != "build":
        raise HTTPException(
            status_code=422,
            detail="The guided step-by-step run works for build "
                   "runs only. Review and audit runs do one job.")
    from ..agent_runtime.lifecycle import STAGE_IDS
    skip_stages = list(payload.skip_stages or [])
    unknown_stages = sorted(set(skip_stages) - set(STAGE_IDS))
    if unknown_stages:
        raise HTTPException(
            status_code=422,
            detail=("Those steps to skip are not supported. Choose "
                    "real run steps: clarify, design, plan, build, "
                    "test, review or finish."))
    # P3-11: approval gates are lifecycle-only and name real stages.
    approval_gates = list(payload.approval_gates or [])
    if approval_gates and not payload.lifecycle:
        raise HTTPException(
            status_code=422,
            detail=("Approval pauses work only in guided "
                    "step-by-step runs. A plain run has no steps "
                    "to pause between."))
    unknown_gates = sorted(set(approval_gates) - set(STAGE_IDS))
    if unknown_gates:
        raise HTTPException(
            status_code=422,
            detail=("Those approval steps are not supported. "
                    "Choose real run steps: clarify, design, plan, "
                    "build, test, review or finish."))
    # P3-37: fresh-context review is a lifecycle gate (it runs after
    # the build stage); non-lifecycle runs use POST /runs/{id}/review.
    if payload.fresh_review and not payload.lifecycle:
        raise HTTPException(
            status_code=422,
            detail=("A fresh-eyes review works only in guided "
                    "step-by-step runs. A plain run has no build "
                    "step to review."))
    # P8-CODE-1 validation: mode/scope/isolation fail before any model call.
    from ..code_agent import PERMISSION_MODES
    from ..code_workspace import WorkspaceError, is_git_repo, resolve_contained
    permission_mode = {
        "ask first": "ask", "plan only": "plan",
        "accept edits": "accept-edits", "automatic": "auto",
        "no asking": "bypass",
    }.get((payload.permission_mode or "ask").strip().lower(),
          (payload.permission_mode or "ask").strip().lower())
    if permission_mode not in PERMISSION_MODES:
        raise HTTPException(status_code=422, detail=(
            "That permission choice is not supported. Choose "
            "how much the code agent may do without asking: "
            "ask first, plan only, accept edits, automatic or "
            "no asking."))
    if permission_mode == "plan" and (payload.lifecycle or mode != "build"):
        raise HTTPException(status_code=422, detail=(
            "Plan-only permission works for plain build runs. "
            "Review, audit and guided runs already have their "
            "own shape."))
    scope = (payload.scope or "").strip().strip("/")
    workspace_root = _get_workspace_root()
    if scope:
        try:
            if not resolve_contained(workspace_root, scope).is_dir():
                raise WorkspaceError(
                    "Choose a folder inside the workspace for "
                    "this run.")
        except WorkspaceError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.isolate and not is_git_repo(workspace_root):
        raise HTTPException(status_code=422, detail=(
            "Working in a separate copy needs this workspace to "
            "be a Git project. Turn that choice off, or open a "
            "Git project."))
    preference = await db.get(UserPreference, user.id)
    if preference and preference.settings_json:
        try:
            saved = json.loads(preference.settings_json)
        except (TypeError, ValueError, RecursionError):
            saved = {}
        saved_approvals = saved.get("requireApproval") if isinstance(saved, dict) else None
        if isinstance(saved_approvals, list):
            requested_approvals.update(name for name in saved_approvals if isinstance(name, str))
    approval_tools = sorted(requested_approvals.intersection(CODE_AGENT_TOOLS))

    # P33-AUTO-AGENT: claim the intent before any reservation; a
    # replay re-streams the original run instead of running again.
    minted_run_id, claim_id, _replay = await _claim_stream_run(
        user.id, "code-agent-run", payload.idempotency_key,
        "code-agent run")
    if _replay is not None:
        return _replay

    # P3-3: global-budget hard stop, checked BEFORE the stream starts
    # (a 429 here is a clean refusal). The token cap is closed over
    # for the build runner below.
    from ..run_guardrails import (
        record_resume_link,
        reserve_budget,
        settle_budget_reservations,
        tightest_token_cap,
        worst_case_estimate,
    )

    # P3-71: worst-case estimate before any model call (see
    # run_guardrails.worst_case_estimate).
    _estimate = worst_case_estimate(task, steps=max_iter,
                                    model_id=model_id)
    # P30-AUTO-AGENT: reserve the worst case atomically; settled
    # with actual usage in the stream's finally.
    _verdict = await reserve_budget(
        user.id, "global", None,
        estimated_tokens=_estimate["estimated_tokens"],
        estimated_cost_usd=_estimate["estimated_cost_usd"])
    if not _verdict.allowed:
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=429, detail=_verdict.reason)
    budget_reservation_ids = _verdict.reservation_ids
    try:
        max_tokens = await tightest_token_cap(db, user.id)
    except Exception:
        # P31-AUTO-AGENT: setup after the reserve releases it.
        await settle_budget_reservations(budget_reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise

    # Q1-CALM: capture the id now — during the stream the
    # session may expire the user row (approval transitions),
    # and a sync `user.id` read then kills the SSE stream.
    user_id = user.id
    latest_usage: dict = {}

    async def _stream_inner():  # noqa: PLR0915 — one linear SSE loop + run recording; splitting would scatter the disconnect path
        # SG-0139: recipient disclosure first — the client learns which
        # provider/model receives the task before any dispatch happens.
        yield f"data: {json.dumps({'kind': 'recipient', 'model': model_id, 'provider': model_id.split('::', 1)[0] if '::' in model_id else None, 'content': ''})}\n\n"
        # OPT-5 (D-OPT5-2): record the run in the durable run history
        # (Activity) from the start, so a run that fails mid-way is
        # visible too. Recording never breaks the stream. Review/audit
        # runs carry a title prefix so history stays readable.
        run_title = task
        if mode == "review":
            run_title = f"Review: {task}"
        elif mode == "audit":
            run_title = f"Audit: {task}"
        elif mode == "ponytail-review":
            run_title = f"Ponytail review: {task}"
        elif mode == "ponytail-audit":
            run_title = f"Ponytail audit: {task}"
        elif payload.lifecycle:
            run_title = f"Lifecycle: {task}"
        elif ponytail_mode != "off":
            run_title = f"Ponytail {ponytail_mode}: {task}"
        run_id = await begin_run(
            user_id=user_id, kind="code-agent", title=run_title,
            model=model_id, run_id=minted_run_id)
        # P3-3: resume link for the new run.
        if payload.resumed_from:
            await record_resume_link(run_id or "", payload.resumed_from,
                                     user_id)
        # P8-CODE-1 isolation: fresh branch worktree, tools pinned to it.
        run_root = workspace_root
        isolation_note = ""
        if payload.isolate:
            import uuid as _uuid

            from ..worktrees import WorktreeError, create_worktree
            _name = f"task-{_uuid.uuid4().hex[:8]}"
            try:
                _wt = await run_in_threadpool(
                    create_worktree, workspace_root,
                    workspace_root / "worktrees", _name,
                    branch=f"sangam/{_name}")
                from pathlib import Path as _Path
                run_root = _Path(_wt.path)
                isolation_note = ("Working in a separate copy of "
                                  "the project. It is kept after "
                                  "the run for your review.")
            except WorktreeError:
                # P51B117-A: plain in-stream error, no raw detail.
                import logging as _logging  # noqa: PLC0415
                _logging.getLogger("sangam.code_agent_routes").warning(
                    "separate-copy setup failed", exc_info=True)
                _plain = ("Sangam could not set up a separate copy "
                          "of the project, so this run did not "
                          "start. Try again, or turn that choice off.")
                yield f"data: {json.dumps({'kind': 'error', 'content': _plain})}\n\n"
                yield "data: {\"kind\": \"end\"}\n\n"
                await close_run(run_id, user_id, RunOutcome(
                    status="error", error=_plain, steps=[]), {})
                await complete_run_idempotency(
                    claim_id, "failed", resource_id=minted_run_id,
                    outcome="error", detail=_plain)
                return
        steps: list[dict] = []
        status = "done"
        error: str | None = None

        def _track_usage(snap: dict) -> None:
            latest_usage.update(snap)
        checkpoint_at = 0
        try:
            if payload.lifecycle:
                runner = run_lifecycle_agent(
                    task, model_id=model_id, db=db, user_id=user_id,
                    max_iterations_per_stage=max(1, min(max_iter, 6)),
                    skip_stages=skip_stages,
                    require_approval=approval_tools,
                    on_usage_detail=lambda snap: latest_usage.update(snap),
                    # P3-11: the run link (inbox attribution for the
                    # lifecycle's approvals) + the configured gates.
                    run_id=run_id, approval_gates=approval_gates,
                    # P3-37: fresh-context review + pre-flight scan.
                    fresh_review=payload.fresh_review,
                    preflight=payload.preflight,
                    planned_writes=payload.planned_writes,
                    # Phase 4 P4-E1 (D-P4-E1-7): save the P3-59
                    # conversation checkpoint per turn, so the
                    # run-detail conversation restore has a checkpoint
                    # to rewind.
                    persist_conversation=True)
            elif mode == "review":
                runner = run_review_agent(
                    task, model_id=model_id, db=db, user_id=user_id,
                    max_iterations=max_iter,
                    require_approval=approval_tools,
                    on_usage_detail=lambda snap: latest_usage.update(snap),
                    # P3-60: optional diff for the surgical flag.
                    diff_text=payload.diff)
            elif mode == "audit":
                runner = run_audit_agent(
                    task, model_id=model_id, db=db, user_id=user_id,
                    max_iterations=max_iter,
                    require_approval=approval_tools,
                    on_usage_detail=lambda snap: latest_usage.update(snap))
            elif mode == "ponytail-review":
                runner = run_ponytail_review_agent(
                    task, model_id=model_id, db=db, user_id=user_id,
                    max_iterations=max_iter,
                    require_approval=approval_tools,
                    on_usage_detail=_track_usage)
            elif mode == "ponytail-audit":
                runner = run_ponytail_audit_agent(
                    task, model_id=model_id, db=db, user_id=user_id,
                    max_iterations=max_iter,
                    require_approval=approval_tools,
                    on_usage_detail=_track_usage)
            else:
                runner = run_code_agent(task, model_id=model_id, db=db,
                                        user_id=user_id,
                                        max_iterations=max_iter,
                                        tdd_mode=payload.tdd_mode,
                                        require_approval=approval_tools,
                                        on_usage_detail=lambda snap: latest_usage.update(snap),
                                        run_id=run_id,
                                        max_tokens=max_tokens,
                                        project_id=payload.project_id,
                                        # P3-37: pre-flight scan.
                                        preflight=payload.preflight,
                                        planned_writes=payload.planned_writes,
                                        # P3-56: ponytail ladder mode +
                                        # the workspace the pre-check greps.
                                        ponytail_mode=ponytail_mode,
                                        workspace_root=run_root,
                                        tool_root=run_root if payload.isolate else None,
                                        permission_mode=permission_mode,
                                        scope=scope,
                                        # Phase 4 P4-E1 (D-P4-E1-7): save
                                        # the P3-59 conversation checkpoint
                                        # per turn, so the run-detail
                                        # conversation restore has a
                                        # checkpoint to rewind.
                                        persist_conversation=True)
            if isolation_note:
                yield f"data: {json.dumps({'kind': 'thought', 'content': isolation_note})}\n\n"
            async for step in runner:
                data = step_to_dict(step)
                append_step(steps, data)
                # P3-3: checkpoint the durable run every 5 steps and
                # on error/approval steps (never the composer prompt —
                # D-P33-1). P17-PLAN: also on the plan step, so the
                # decide endpoint can read it back the moment the
                # review card appears.
                if (len(steps) - checkpoint_at >= 5
                        or data["kind"] in ("error", "approval_needed",
                                            "plan")):
                    checkpoint_at = len(steps)
                    from backend.run_history import checkpoint_run

                    await checkpoint_run(
                        run_id, user_id, steps,
                        tokens=int(latest_usage.get("total_tokens") or 0),
                        cost_usd=float(latest_usage.get("cost_usd") or 0.0))
                if step.kind == "error":
                    status = "error"
                    error = data["content"]
                # P3-11: a run denied at an approval gate ends as
                # "denied"; a run cancelled while waiting at a gate
                # ends as "cancelled" (not overwritten to "done").
                elif step.kind == "denied":
                    status = "denied"
                    error = data["content"]
                elif step.kind == "cancelled":
                    status = "cancelled"
                    error = data["content"]
                yield f"data: {json.dumps(data)}\n\n"
            if latest_usage:
                yield f"data: {json.dumps({'kind': 'usage', 'content': '', 'usage': latest_usage})}\n\n"
            yield "data: {\"kind\": \"end\"}\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            status = "cancelled"
            error = plain_run_error("client disconnected")
            raise
        except Exception as exc:  # noqa: BLE001 — plain error event, never a truncated stream
            status = "error"
            error = plain_run_error(exc)
            import logging as _logging  # noqa: PLC0415
            _logging.getLogger("sangam.code_agent_routes").warning(
                "run stream failed", exc_info=True)
            yield f"data: {json.dumps({'kind': 'error', 'content': error})}\n\n"
            yield "data: {\"kind\": \"end\"}\n\n"
        finally:
            await close_run(run_id, user_id,
                            RunOutcome(status=status, error=error, steps=steps),
                            latest_usage)
            # P3-37: opt-in remember step — deterministic lesson
            # extraction from the finished run into the learnings
            # store. Best-effort and silent: a failure here never
            # changes the run's recorded outcome.
            if payload.remember and status == "done" and run_id:
                try:
                    from backend.enforced_loop import remember_run  # noqa: PLC0415 — lazy

                    await remember_run(run_id, user_id)
                except Exception:  # noqa: BLE001 — the remember step never breaks the run
                    import logging as _logging  # noqa: PLC0415 — lazy: only the failure path needs it

                    _logging.getLogger("sangam.code_agent_routes").warning(
                        "remember step failed for run %s", run_id,
                        exc_info=True)
            # P3-3: accumulate this run's spend into the global budget
            # ledger (no-op when no budget row exists).
            await settle_budget_reservations(
                budget_reservation_ids,
                int(latest_usage.get("total_tokens") or 0),
                float(latest_usage.get("cost_usd") or 0.0))
            await complete_run_idempotency(
                claim_id, "done" if status == "done" else "failed",
                resource_id=minted_run_id, outcome=status,
                detail=error or "")

    async def _stream():
        # P31-AUTO-AGENT: settle on every exit — the inner finally
        # never runs on a recipient-yield disconnect, a begin_run
        # failure, or the worktree-isolation early return, and each
        # leaked the reservation for 24 h. Exactly-once settling
        # makes this a no-op after a normal finish; the background
        # task covers a stream that is never iterated.
        try:
            async for chunk in _stream_inner():
                yield chunk
        finally:
            await settle_budget_reservations(
                budget_reservation_ids,
                int(latest_usage.get("total_tokens") or 0),
                float(latest_usage.get("cost_usd") or 0.0))

    return StreamingResponse(
        _stream(), media_type="text/event-stream",
        background=BackgroundTask(
            settle_and_release_claim, budget_reservation_ids,
            claim_id))


class PlanAnnotationIn(BaseModel):
    step_id: str
    text: str | None = Field(default=None, max_length=500)
    comment: str = Field(default="", max_length=500)
    skipped: bool = False


class PlanDecideIn(BaseModel):
    run_id: str
    decision: str  # approve | reject
    annotations: list[PlanAnnotationIn] = Field(
        default_factory=list, max_length=30)


@router.post("/code-agent/plan/decide")
async def code_agent_plan_decide(payload: PlanDecideIn,
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    """Decide an annotated plan (Phase 17 P17-PLAN).

    The plan steps are read back from the owner's recorded plan-mode
    run — never trusted from the client — so another account's plan
    is a uniform 404. The decision applies exactly once and is
    recorded on the run as a `plan_decision` step. On approve, the
    response carries the execution task (edited steps + comments as
    guidance + skipped steps as do-not-do) for the build run; this
    endpoint itself builds nothing.
    """
    from fastapi import HTTPException  # noqa: PLC0415 — local raise sites

    from ..models import AgentRun  # noqa: PLC0415, TID252 — lazy, route-local
    from ..plan_annotation import apply_annotations  # noqa: PLC0415, TID252

    run = await db.get(AgentRun, (payload.run_id or "").strip())
    if run is None or run.user_id != user.id:
        raise HTTPException(status_code=404, detail=(
            "That plan could not be found. It may have been "
            "deleted."))
    try:
        recorded = json.loads(run.steps_json or "[]")
    except (TypeError, ValueError, RecursionError):
        recorded = []
    if not isinstance(recorded, list):
        recorded = []
    if any(isinstance(s, dict) and s.get("kind") == "plan_decision"
           for s in recorded):
        raise HTTPException(
            status_code=409,
            detail="This plan was already decided; decisions apply once. "
                   "Run Plan mode again for a fresh plan.")
    plan_step = next(
        (s for s in reversed(recorded)
         if isinstance(s, dict) and s.get("kind") == "plan"), None)
    plan_args = (plan_step or {}).get("tool_args") or {}
    # P18-PLAN: a lifecycle plan is decided at its build-stage gate
    # while the run waits — not after the fact through this endpoint.
    if isinstance(plan_args, dict) \
            and plan_args.get("surface") == "lifecycle":
        raise HTTPException(
            status_code=409,
            detail="That plan belongs to a guided step-by-step "
                   "run. Decide it at the pause before building, "
                   "not here.")
    steps = plan_args.get("steps") if isinstance(plan_args, dict) else None
    if not steps:
        raise HTTPException(
            status_code=404,
            detail="That run has no plan you can mark up. Run it "
                   "in Plan permission mode first.")
    if run.status == "running":
        raise HTTPException(
            status_code=409,
            detail="The plan run is still going; wait for it to finish "
                   "before deciding.")
    try:
        result = apply_annotations(
            task=str(plan_args.get("task") or run.title or ""),
            steps=steps, decision=payload.decision,
            annotations=[a.model_dump() for a in payload.annotations])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    recorded.append({
        "kind": "plan_decision",
        "content": f"Plan {result['status'].replace('_', ' ')} by the user.",
        "tool_args": {"status": result["status"],
                      "steps": result["steps"]},
    })
    run.steps_json = json.dumps(recorded)
    await db.commit()
    return {"run_id": run.id, "status": result["status"],
            "steps": result["steps"],
            "execution_task": result["execution_task"]}


@router.get("/code-agent/debt")
async def code_agent_debt(user=Depends(get_current_user)):
    """Debt ledger (Phase 3 P3-56, `/ponytail-debt`).

    Read-only scan of the code workspace for ``shortcut:`` comments,
    ranked rot-first (debt with no upgrade trigger first), each with
    a resolve task naming the file + line + ceiling + trigger. The
    scan never writes anything; resolving is a code-agent run with
    the item's ``resolve_task``.
    """
    return await run_in_threadpool(harvest_debt, _get_workspace_root())


class ChatAgentIn(BaseModel):
    # P33-AUTO-AGENT: bounded like delegate; the tool list too.
    message: str = Field(min_length=1, max_length=20000)
    model: str | None = None
    max_steps: int = 8
    tools: list[str] | None = Field(default=None, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)
    # P19-PLAN: opt-in "Plan first" — the model proposes numbered
    # steps with no tools offered, the user reviews them in chat
    # (edit / note / skip / reject / approve via /agent/plan/decide),
    # and only then does the tool loop start. Off by default.
    plan_first: StrictBool = False  # FIX50-B


async def _resolve_agent_model(model_id, db, user_id=None):
    """Resolve a model for the Agent capability gate, with capability data.

    The catalog (populated by discovery) is the source of truth. Without a
    catalog entry, llm._resolve_model's on-the-fly fallback carries no
    capability data at all, so a curated entry is used as-is and any other
    model gets the same discovery heuristic (_infer_capabilities) that
    populates the catalog — otherwise every non-catalogued model would be
    rejected, including GPT-4o-mini. Returns None for an unknown model id.
    """
    model_info = get_catalog_model(model_id)
    if model_info is None and model_id.startswith("openrouter::"):
        model_info = await load_openrouter_catalog_model(model_id, db, user_id=user_id)
    if model_info is not None:
        return model_info
    resolved = llm._resolve_model(model_id)
    if resolved is None:
        return None
    if any(resolved is entry for entry in CURATED_MODELS.values()):
        return resolved
    inferred = _infer_capabilities(
        resolved.litellm_id or model_id, resolved.provider_id)
    # BB-FLOWS: a provider-declared capability (e.g. the mock provider's
    # supports_tools=True, P9-AGENT-LIVE) is evidence, not a guess — the
    # name heuristic must not erase it, or Agent mode rejects a model
    # that can in fact drive tools.
    if resolved.supports_tools and not inferred.tools:
        inferred = inferred.model_copy(update={'tools': True})
    if resolved.supports_vision and not inferred.vision:
        inferred = inferred.model_copy(update={'vision': True})
    if resolved.supports_reasoning and not inferred.reasoning:
        inferred = inferred.model_copy(update={'reasoning': True})
    return replace(resolved, capabilities=inferred)


@router.post("/agent/run")
async def chat_agent_run(payload: ChatAgentIn, db: AsyncSession = Depends(get_db),  # noqa: PLR0912, PLR0915 — one linear SSE loop + run recording; splitting would scatter the disconnect path
                         user=Depends(get_current_user)):
    """Chat Agent mode: tool-using loop. Streams SSE: thought, tool_call, tool_result, answer, done, error."""
    from fastapi import HTTPException

    message = (payload.message or "").strip()
    if not message:
        raise HTTPException(status_code=422, detail="Write a message first.")

    model_id = payload.model or await llm.default_model_id(db, user_id=user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail=(
            "No model available. Add a provider key or start a "
            "local model, then try again."))
    model_id = await _resolve_run_model(model_id, db, user.id, message)

    max_steps = max(1, min(int(payload.max_steps or 8), 15))
    # Only allow known-safe chat tools
    requested_tools = CHAT_AGENT_TOOLS if payload.tools is None else payload.tools
    tool_names = [name for name in requested_tools if name in CHAT_AGENT_TOOLS]

    # SG-0045: Agent mode is a tool-using loop, so reject a model that
    # cannot call tools before any work starts — the same resolve-then-check
    # pattern as the SG-0043 reasoning-effort guard in the Chat route.
    # A tool-free run (explicit empty tool list, e.g. a built-in writer)
    # needs no tool capability and is allowed through unchanged.
    if tool_names:
        model_info = await _resolve_agent_model(model_id, db, user_id=user.id)
        if model_info is None:
            raise HTTPException(status_code=400, detail=(
                "Unknown model. Choose a model in Settings and "
                "try again."))
        capabilities = model_info.capabilities
        if model_info.provider_id == "ollama":
            # The catalog heuristic gives Ollama tools=False; the installed
            # model's advertised capabilities are the source of truth.
            try:
                _details = await read_ollama_chat_details(model_id)
            except Exception:
                _details = {}
            if not _details:
                # RY-F: no answer from the local engine means it is
                # not running or the model is not installed — say
                # that, not the misleading "does not support tool
                # calling" the empty capability set used to produce.
                raise HTTPException(status_code=400, detail=(
                    "Sangam could not reach that local model. Start "
                    "Ollama and make sure the model is downloaded, "
                    "or pick another model."))
            capabilities = ollama_chat_capabilities(_details)
        if not (capabilities.tools or capabilities.chart_tools):
            raise HTTPException(
                status_code=422,
                detail=("That model does not support tool calling. "
                        "Choose a model that can use tools to use "
                        "Agent mode."),
            )

    # P33-AUTO-AGENT: claim the intent before any reservation.
    minted_run_id, claim_id, _replay = await _claim_stream_run(
        user.id, "chat-agent-run", payload.idempotency_key,
        "agent run")
    if _replay is not None:
        return _replay

    # P3-3: global-budget hard stop + token cap, checked BEFORE the
    # stream starts (a 429 here is a clean refusal).
    from ..run_guardrails import (
        reserve_budget as _reserve_budget,
    )
    from ..run_guardrails import (
        settle_budget_reservations as _settle_budget_reservations,
    )
    from ..run_guardrails import (
        tightest_token_cap as _tightest_token_cap,
    )
    from ..run_guardrails import (
        worst_case_estimate as _worst_case_estimate,
    )

    _estimate = _worst_case_estimate(message, steps=max_steps,
                                     model_id=model_id)
    _verdict = await _reserve_budget(
        user.id, "global", None,
        estimated_tokens=_estimate["estimated_tokens"],
        estimated_cost_usd=_estimate["estimated_cost_usd"])
    if not _verdict.allowed:
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=429, detail=_verdict.reason)
    _budget_reservation_ids = _verdict.reservation_ids
    try:
        _max_tokens = await _tightest_token_cap(db, user.id)
    except Exception:
        await _settle_budget_reservations(
            _budget_reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise

    # Q1-CALM: capture the id now — during the stream the
    # session may expire the user row (approval transitions),
    # and a sync `user.id` read then kills the SSE stream.
    user_id = user.id
    latest_usage: dict = {}

    async def _stream_inner():
        # SG-0139: recipient disclosure first (see code_agent_run above).
        yield f"data: {json.dumps({'kind': 'recipient', 'model': model_id, 'provider': model_id.split('::', 1)[0] if '::' in model_id else None, 'content': ''})}\n\n"
        # OPT-5 (D-OPT5-2): record the run in the durable run history
        # (Activity) from the start — the same loop as the custom-agent
        # run, under the same Runs-tab claim. Recording never breaks
        # the stream.
        run_id = await begin_run(
            user_id=user_id, kind="agent", title=message, model=model_id,
            run_id=minted_run_id)
        steps: list[dict] = []
        status = "done"
        error: str | None = None
        checkpoint_at = 0
        try:
            async for step in run_agent(message, model_id, db,
                                        user_id=user_id,
                                        tool_names=tool_names,
                                        include_dynamic_tools=True,
                                        max_iterations=max_steps,
                                        run_id=run_id,
                                        max_tokens=_max_tokens,
                                        plan_first=payload.plan_first,
                                        on_usage_detail=lambda snap: latest_usage.update(snap)):
                data = step_to_dict(step)
                append_step(steps, data)
                # P3-3: checkpoint the durable run every 5 steps and
                # on error/approval steps (never the composer prompt —
                # D-P33-1). P19-PLAN: also on the plan and its
                # decision, so the recorded run shows what was
                # approved before anything ran.
                if (len(steps) - checkpoint_at >= 5
                        or data["kind"] in ("error", "approval_needed",
                                            "plan", "plan_decision")):
                    checkpoint_at = len(steps)
                    from backend.run_history import checkpoint_run

                    await checkpoint_run(
                        run_id, user_id, steps,
                        tokens=int(latest_usage.get("total_tokens") or 0),
                        cost_usd=float(latest_usage.get("cost_usd") or 0.0))
                if step.kind == "error":
                    status = "error"
                    error = data["content"]
                yield f"data: {json.dumps(data)}\n\n"
            if latest_usage:
                yield f"data: {json.dumps({'kind': 'usage', 'content': '', 'usage': latest_usage})}\n\n"
            yield "data: {\"kind\": \"end\"}\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            status = "cancelled"
            error = plain_run_error("client disconnected")
            raise
        except Exception as exc:  # noqa: BLE001 — plain error event, never a truncated stream
            status = "error"
            error = plain_run_error(exc)
            import logging as _logging  # noqa: PLC0415
            _logging.getLogger("sangam.code_agent_routes").warning(
                "run stream failed", exc_info=True)
            yield f"data: {json.dumps({'kind': 'error', 'content': error})}\n\n"
            yield "data: {\"kind\": \"end\"}\n\n"
        finally:
            await close_run(run_id, user_id,
                            RunOutcome(status=status, error=error, steps=steps),
                            latest_usage)
            # P3-3: accumulate this run's spend into the global budget
            # ledger (no-op when no budget row exists).
            await _settle_budget_reservations(
                _budget_reservation_ids,
                int(latest_usage.get("total_tokens") or 0),
                float(latest_usage.get("cost_usd") or 0.0))
            await complete_run_idempotency(
                claim_id, "done" if status == "done" else "failed",
                resource_id=minted_run_id, outcome=status,
                detail=error or "")

    async def _stream():
        # P31-AUTO-AGENT: see the code-agent run stream — settle on
        # every exit, background task for a never-iterated stream.
        try:
            async for chunk in _stream_inner():
                yield chunk
        finally:
            await _settle_budget_reservations(
                _budget_reservation_ids,
                int(latest_usage.get("total_tokens") or 0),
                float(latest_usage.get("cost_usd") or 0.0))

    return StreamingResponse(
        _stream(), media_type="text/event-stream",
        background=BackgroundTask(
            settle_and_release_claim, _budget_reservation_ids,
            claim_id))


@router.post("/designs/{project_id}/claim")
async def claim_design(project_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Claim a legacy (ownerless) Design project for the signed-in account.

    The project directory must already exist. Claiming a project that
    already belongs to another account returns 404 with the same
    plain not-found message as a missing project
    (D-STAB7-4) and never changes its owner; claiming your own
    project, or a legacy project, returns its owner and whether it
    was legacy before this call. This is the explicit migration path
    for designs created before ownership: no historic file is
    rewritten and nothing is claimed implicitly by merely reading a
    preview or download.
    """
    from fastapi import HTTPException

    from ..design_ownership import claim_design_project, is_valid_design_project_id
    if not is_valid_design_project_id(project_id):
        raise HTTPException(status_code=400, detail=(
            "That design project link is not in the right form. "
            "Open the design again from Sangam."))
    from ..tools.builtin import _get_workspace_root
    project = (_get_workspace_root() / "designs" / project_id).resolve()
    if not project.is_dir():
        raise HTTPException(status_code=404, detail=(
            "That design project could not be found. It may "
            "have been deleted."))
    claimed = await claim_design_project(db, project_id, user.id)
    if claimed is None:
        raise HTTPException(status_code=404, detail=(
            "That design project could not be found. It may "
            "have been deleted."))
    return claimed


@router.head("/designs/{project_id}/{filename:path}", include_in_schema=False)
@router.get("/designs/{project_id}/{filename:path}")
async def serve_design_file(project_id: str, filename: str, request: Request, preview: bool = False,
                            inline_assets: bool = False, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Serve a generated design file for the sandboxed preview iframe.

    Authenticated and owner-scoped: a project with a recorded owner is
    served only to that account — another account gets 404 with the
    same plain not-found message as a missing project or file (D-STAB7-4:
    a project with no owner row passes the access check, so a
    nonexistent project answers the same plain 404 from the file checks
    below, and only that message is indistinguishable from it), for
    preview, download, and every linked asset, which all go through
    this route. A legacy project with no recorded owner stays
    readable by any authenticated account, so designs created before
    ownership keep working.
    """
    from fastapi import HTTPException
    # Keep a preview within the selected project, including resolved paths.
    if not project_id.replace("-", "").replace("_", "").isalnum():
        raise HTTPException(status_code=400, detail=(
            "That design project link is not in the right form. "
            "Open the design again from Sangam."))
    if ".." in filename or filename.startswith("/"):
        raise HTTPException(status_code=400, detail=(
            "That design file link is not in the right form. "
            "Open the design again from Sangam."))
    from ..design_ownership import can_access_design
    if not await can_access_design(db, project_id, user.id):
        raise HTTPException(status_code=404, detail=(
            "That design file could not be found. It may have "
            "been deleted."))
    from ..tools.builtin import _get_workspace_root
    root = (_get_workspace_root() / "designs").resolve()
    project = root / project_id
    target = (project / filename).resolve()
    if project not in target.parents:
        raise HTTPException(status_code=403, detail=(
            "That file is outside this design project, so it "
            "cannot be shown."))
    if target.suffix.lower() not in {
        ".html", ".css", ".js", ".mjs", ".json", ".png", ".jpg", ".jpeg", ".gif", ".webp",
        ".avif", ".ico", ".svg", ".woff", ".woff2", ".ttf",
    }:
        raise HTTPException(status_code=404, detail=(
            "That kind of file cannot be shown in the design "
            "preview."))
    if not target.is_file():
        raise HTTPException(status_code=404, detail=(
            "That design file could not be found. It may have "
            "been deleted."))
    media = "text/html" if target.suffix.lower() == ".html" else None
    ancestors = " ".join(["'self'", *getattr(request.app.state, "design_frame_origins", [])])
    headers = {
        "Cache-Control": "no-store",
        "Content-Security-Policy": f"sandbox allow-scripts; frame-ancestors {ancestors}; object-src 'none'",
        "X-Frame-Options": "SAMEORIGIN",
    }
    if preview and media == "text/html" and request.method == "GET":
        rendered = await run_in_threadpool(prepare_design_preview, target, project, inline_assets)
        if inline_assets:
            # The packed one-file form is also the download: it must
            # stay the customer's own file, reporter-free.
            if rendered is not None:
                return HTMLResponse(rendered, headers=headers)
        else:
            # Round V-C: the in-app preview document reports its own
            # health to the parent frame; an empty or binary design
            # file answers with plain words instead of a blank frame.
            reason = await run_in_threadpool(classify_preview_entry, target)
            if reason != "ok":
                return HTMLResponse(preview_error_document(reason), headers=headers)
            if rendered is not None:
                return HTMLResponse(inject_preview_reporter(rendered), headers=headers)
            return StreamingResponse(stream_preview_with_reporter(target),
                                     media_type="text/html", headers=headers)
    return FileResponse(str(target), media_type=media, headers=headers)


class CodeMapIn(BaseModel):
    query: str  # 'explain' | 'path'
    target: str


@router.post("/code-agent/code-map")
async def code_agent_code_map(payload: CodeMapIn):
    """Direct code-map query (explain a symbol or trace A -> B)."""
    from ..tools.builtin import code_map_handler
    return await code_map_handler(payload.query, payload.target)


class ApprovalIn(BaseModel):
    approved: StrictBool  # FIX45-B


@router.post("/agent/approve/{approval_id}")
async def approve_tool_call(approval_id: str, payload: ApprovalIn,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Approve or deny a pending tool call."""
    from ..code_agent import resolve_approval
    ok = resolve_approval(approval_id, payload.approved, owner_id=user.id)
    if not ok:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=(
            "That approval could not be found or has expired. "
            "Start again if you still want this done."))
    # Q1-CALM: one decision, whichever surface made it. Claim the
    # durable row too (best-effort: some gates have no row, and the
    # strip may have claimed first) and tell live subscribers, so
    # the approval strip stops asking for a call already decided
    # inline — the double-approval path. The waking loop's own
    # transition then loses the race harmlessly.
    try:
        from ..hooks import transition_approval_row
        await transition_approval_row(
            db, approval_id,
            "approved" if payload.approved else "denied")
    except Exception:  # noqa: BLE001 — record is best-effort here
        pass
    try:
        from ..run_events import publish_run_event
        publish_run_event(user.id, "approvals_changed",
                          approval_id=approval_id,
                          decision="approved" if payload.approved else "denied")
    except Exception:  # noqa: BLE001 — fan-out never breaks a decision
        pass
    # SG-0145: approval decisions are durably audited (decision only —
    # never the tool arguments, which may contain sensitive values).
    # Audit failure must never break the decision response.
    try:
        from ..security_guardrails import audit_row
        db.add(audit_row(
            run_id=f"approval:{approval_id}", user_id=user.id,
            action="code_agent.approval",
            summary=f"Approval {approval_id} {'approved' if payload.approved else 'denied'} by {user.id}.",
        ))
        await db.commit()
    except Exception:  # noqa: BLE001 — audit must never break the decision
        pass
    return {"ok": True, "approved": payload.approved}


class ChatPlanDecideIn(BaseModel):
    approval_id: str
    decision: str  # approve | reject
    annotations: list[PlanAnnotationIn] = Field(
        default_factory=list, max_length=30)


@router.post("/agent/plan/decide")
async def chat_agent_plan_decide(payload: ChatPlanDecideIn,
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    """Decide a chat Agent "Plan first" plan (Phase 19 P19-PLAN).

    The run is waiting on the plan gate; the steps validated against
    are the ones recorded on that gate when the model proposed them,
    never client-supplied steps. Another account's plan, an unknown
    id, and an already-decided plan are one uniform 404; invalid
    annotations are a 422 and leave the plan open to fix and retry.
    Approving starts the tool loop with the annotated plan as
    direction; per-tool approval still applies. Rejecting ends the
    run with nothing done.
    """
    from fastapi import HTTPException  # noqa: PLC0415 — local raise sites

    from ..code_agent import resolve_plan_decision  # noqa: PLC0415, TID252
    try:
        result = resolve_plan_decision(
            (payload.approval_id or "").strip(), payload.decision,
            [a.model_dump() for a in payload.annotations],
            owner_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail=(
            "That plan could not be found. It may have been "
            "deleted."))
    # Audit the decision like a tool approval (status only — never
    # step text or notes, which may contain sensitive values).
    try:
        from ..security_guardrails import audit_row  # noqa: PLC0415, TID252
        db.add(audit_row(
            run_id=f"approval:{payload.approval_id}", user_id=user.id,
            action="code_agent.plan_decision",
            summary=f"Chat plan {result['status']} by {user.id}.",
        ))
        await db.commit()
    except Exception:  # noqa: BLE001 — audit must never break the decision
        pass
    return {"ok": True, "status": result["status"],
            "steps": result["steps"]}


# ------------------------------------------------- P8-CODE-1 workspace/git
def _ws_call(fn, *args, **kwargs):
    """Run a code_workspace call, mapping WorkspaceError to HTTP."""
    from fastapi import HTTPException

    from ..code_workspace import WorkspaceError
    try:
        return fn(_get_workspace_root(), *args, **kwargs)
    except WorkspaceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/code-agent/workspace/tree")
async def workspace_tree_route(scope: str = "", user=Depends(get_current_user)):
    from ..code_workspace import workspace_tree
    return await run_in_threadpool(_ws_call, workspace_tree, scope)


@router.get("/code-agent/workspace/preview")
async def workspace_preview_route(path: str, user=Depends(get_current_user)):
    from ..code_workspace import file_preview
    return await run_in_threadpool(_ws_call, file_preview, path)



class WorkspaceFileIn(BaseModel):
    path: str
    content: str = ""
    # P15-CREATIVE: sha256 seen on open; mismatch refuses the save.
    expected_sha256: str | None = Field(default=None, max_length=64)


@router.post("/code-agent/workspace/file")
async def workspace_write_route(payload: WorkspaceFileIn,
                                user=Depends(get_current_user)):
    """P9-EXIST human coding: save a file you wrote yourself.
    No model involved; path-contained, secret files refused."""
    from ..code_workspace import write_workspace_file
    return await run_in_threadpool(
        _ws_call, write_workspace_file, payload.path, payload.content,
        payload.expected_sha256)


class WorkspaceRunIn(BaseModel):
    path: str
    timeout: float = 15.0


@router.post("/code-agent/workspace/run")
async def workspace_run_route(payload: WorkspaceRunIn,
                              user=Depends(get_current_user)):
    """P9-EXIST human coding: run your own .py/.js file (bounded)."""
    from ..code_workspace import run_workspace_file
    return await run_in_threadpool(
        _ws_call, run_workspace_file, payload.path, payload.timeout)


@router.get("/code-agent/workspace/scopes")
async def workspace_scopes_route(user=Depends(get_current_user)):
    from ..code_workspace import discover_scopes
    return await run_in_threadpool(_ws_call, discover_scopes)


@router.get("/code-agent/git/status")
async def git_status_route(scope: str = "", user=Depends(get_current_user)):
    from ..code_workspace import git_status
    return await run_in_threadpool(_ws_call, git_status, scope)


@router.get("/code-agent/git/diff")
async def git_diff_route(scope: str = "", staged: bool = False,
                         path: str = "", user=Depends(get_current_user)):
    from ..code_workspace import git_diff
    return await run_in_threadpool(_ws_call, git_diff, scope, staged, path)


@router.get("/code-agent/git/log")
async def git_log_route(limit: int = 20, scope: str = "",
                        user=Depends(get_current_user)):
    from ..code_workspace import git_log
    return await run_in_threadpool(_ws_call, git_log, limit, scope)


@router.get("/code-agent/git/review")
async def git_review_route(scope: str = "", user=Depends(get_current_user)):
    """Deterministic review gate over the current working-tree diff."""
    from ..code_workspace import review_gate
    return await run_in_threadpool(_ws_call, review_gate, scope)


@router.get("/code-agent/git/commit-draft")
async def commit_draft_route(scope: str = "", user=Depends(get_current_user)):
    from ..code_workspace import commit_draft
    return await run_in_threadpool(_ws_call, commit_draft, scope)


class CommitIn(BaseModel):
    message: str
    paths: list[str] = Field(max_length=200)
    confirm: StrictBool = False  # FIX45-B


@router.post("/code-agent/git/commit")
async def commit_route(payload: CommitIn, user=Depends(get_current_user)):
    """Commit exactly the listed paths. confirm=true is the explicit
    user action; without it nothing is staged or committed."""
    from fastapi import HTTPException

    from ..code_workspace import commit_paths
    if not payload.confirm:
        raise HTTPException(status_code=422, detail=(
            "Tick confirm first — committing is an explicit action."))
    return await run_in_threadpool(
        _ws_call, commit_paths, payload.message, payload.paths)


@router.get("/code-agent/git/pr-draft")
async def pr_draft_route(base: str = "main", user=Depends(get_current_user)):
    from ..code_workspace import pr_draft
    return await run_in_threadpool(_ws_call, pr_draft, base)


class PrCreateIn(BaseModel):
    title: str
    body: str = ""
    base: str = "main"
    confirm: StrictBool = False  # FIX45-B


@router.post("/code-agent/git/pr")
async def pr_create_route(payload: PrCreateIn, user=Depends(get_current_user)):
    """Create a PR via gh. confirm=true required; this pushes the
    current branch (stated in the UI confirm text)."""
    from fastapi import HTTPException

    from ..code_workspace import pr_create
    if not payload.confirm:
        raise HTTPException(status_code=422, detail=(
            "Tick confirm first — creating a PR pushes the branch."))
    return await run_in_threadpool(
        _ws_call, pr_create, payload.title, payload.body, payload.base)


# ------------------------------------------- P8-MISC-1 LSP/ghost/next-edit
class LspIn(BaseModel):
    method: str = Field(max_length=40)
    path: str = Field(default="", max_length=500)
    line: int = Field(default=0, ge=0)
    character: int = Field(default=0, ge=0)
    symbol: str = Field(default="", max_length=200)
    prefix: str = Field(default="", max_length=200)
    text: str | None = Field(default=None, max_length=512_000)


@router.post("/code-agent/lsp")
async def code_agent_lsp(payload: LspIn, user=Depends(get_current_user)):
    """LSP-lite dispatch: definition/references/hover/completion/
    document-symbols/diagnostics/inlay-hints/format over the code
    workspace (contained, secret-safe, bounded scans)."""
    from fastapi import HTTPException

    from .. import code_lsp
    from ..code_workspace import WorkspaceError
    root = _get_workspace_root()
    method = {
        "where defined": "definition", "uses": "references",
        "help": "hover", "suggestions": "completion",
        "outline": "document-symbols", "problems": "diagnostics",
        "hints": "inlay-hints", "tidy": "format",
        "tidy layout": "format",
    }.get(payload.method.strip().lower(),
          payload.method.strip().lower())
    try:
        if method == "definition":
            fn = lambda: code_lsp.definitions(  # noqa: E731
                root, payload.path, payload.line, payload.character,
                payload.symbol)
        elif method == "references":
            fn = lambda: code_lsp.references(  # noqa: E731
                root, payload.path, payload.line, payload.character,
                payload.symbol)
        elif method == "hover":
            fn = lambda: code_lsp.hover(  # noqa: E731
                root, payload.path, payload.line, payload.character,
                payload.symbol)
        elif method == "completion":
            fn = lambda: code_lsp.completion(  # noqa: E731
                root, payload.path, payload.line, payload.character,
                payload.prefix)
        elif method == "document-symbols":
            fn = lambda: code_lsp.document_symbols(root, payload.path)  # noqa: E731
        elif method == "diagnostics":
            fn = lambda: code_lsp.diagnostics(  # noqa: E731
                root, payload.path, payload.text)
        elif method == "inlay-hints":
            fn = lambda: code_lsp.inlay_hints(root, payload.path)  # noqa: E731
        elif method == "format":
            if payload.text is None:
                raise HTTPException(
                    status_code=422,
                    detail="Write or open the text to tidy first.")
            fn = lambda: code_lsp.format_text(payload.path, payload.text)  # noqa: E731
        else:
            raise HTTPException(status_code=422, detail=(
                "Choose what to look up in the code: where it is "
                "defined, where it is used, help text, "
                "suggestions, an outline, problems, hints or "
                "tidying the layout."))
        return await run_in_threadpool(fn)
    except WorkspaceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


async def _code_model_text(db, user_id: str, model: str | None,
                           system: str, prompt: str,
                           max_tokens: int) -> tuple[str, str]:
    """One bounded model completion for ghost/next-edit. No model =
    honest 503; fences stripped; never a fabricated suggestion."""
    from fastapi import HTTPException
    model_id = model
    if not model_id:
        try:
            model_id = await llm.default_model_id(db, user_id=user_id)
        except Exception:
            model_id = None
    if not model_id:
        raise HTTPException(status_code=503, detail=(
            "No model is configured, so no suggestion can be made. "
            "Add a provider key or start a local model."))
    parts = []
    try:
        async for chunk in llm.stream_completion(
                model_id,
                [{"role": "system", "content": system},
                 {"role": "user", "content": prompt}],
                db, temperature=0.0, max_tokens=max_tokens,
                user_id=user_id, routing_rules=False):
            parts.append(chunk if isinstance(chunk, str)
                         else str(getattr(chunk, "text", "") or ""))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        from ..llm import InvalidModelIdError

        if isinstance(exc, InvalidModelIdError):
            raise HTTPException(
                status_code=422,
                detail=("That model is not available. Pick a "
                        "model in Settings and try again.")) from exc
        raise HTTPException(
            status_code=503,
            detail=("The model did not answer, so no suggestion "
                    "was made. Try again in a moment.")) from exc
    text = "".join(parts).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:-1] if len(lines) > 2 and \
            lines[-1].strip().startswith("```") else lines[1:]
        text = "\n".join(lines)
    return model_id, text


class GhostTextIn(BaseModel):
    path: str = Field(default="", max_length=500)
    prefix: str = Field(min_length=1, max_length=20000)
    suffix: str = Field(default="", max_length=20000)
    model: str | None = Field(default=None, max_length=300)
    max_tokens: int = Field(default=128, ge=1, le=1024)


@router.post("/code-agent/ghost-text")
async def code_agent_ghost_text(payload: GhostTextIn,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Inline code completion (ghost text): model continues the
    prefix, aware of the suffix. Returns insertion text only —
    applying it is the editor's/user's explicit action."""
    system = ("You are an inline code completion engine. Output ONLY "
              "the code that should be inserted at the cursor, no "
              "explanation, no markdown fences, no repetition of the "
              "prefix or suffix.")
    prompt = (f"File: {payload.path or 'untitled'}\n"
              f"<prefix>\n{payload.prefix}\n</prefix>\n"
              f"<suffix>\n{payload.suffix}\n</suffix>\n"
              "Insert at the cursor (between prefix and suffix):")
    model_id, text = await _code_model_text(
        db, user.id, payload.model, system, prompt, payload.max_tokens)
    return {"model": model_id, "insertion": text,
            "note": "Suggestion only — nothing was written."}


class NextEditIn(BaseModel):
    path: str = Field(max_length=500)
    content: str = Field(min_length=1, max_length=100000)
    recent_edits: str = Field(default="", max_length=20000)
    model: str | None = Field(default=None, max_length=300)


@router.post("/code-agent/next-edit")
async def code_agent_next_edit(payload: NextEditIn,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Next-edit suggestion: predict the next edit location/content
    from recent edits. Model output is JSON, range-validated against
    the file; anything invalid abstains (suggestion=null) instead of
    pointing at a wrong place."""
    system = ("You predict the single most likely next edit in a file "
              "after the recent edits shown. Reply with ONLY JSON: "
              '{"line": <1-based line>, "old": "<exact current text '
              'of that line>", "new": "<replacement line>", "reason": '
              '"<short why>"}. If no confident next edit exists, reply '
              '{"line": null}.')
    numbered = "\n".join(
        f"{i + 1}: {row}" for i, row in
        enumerate(payload.content.splitlines()[:2000]))
    prompt = (f"File: {payload.path}\nRecent edits:\n"
              f"{payload.recent_edits or '(none given)'}\n\n"
              f"Current file:\n{numbered}")
    model_id, text = await _code_model_text(
        db, user.id, payload.model, system, prompt, 512)
    lines = payload.content.splitlines()
    suggestion = None
    abstain = ("The model gave no next edit Sangam could "
               "check against this file.")
    try:
        data = json.loads(text[text.find("{"):text.rfind("}") + 1])
    except (ValueError, IndexError):
        data = None
    if isinstance(data, dict) and isinstance(data.get("line"), int):
        line_no = data["line"]
        if 1 <= line_no <= len(lines) \
                and str(data.get("old") or "") == lines[line_no - 1] \
                and isinstance(data.get("new"), str) \
                and data["new"] != lines[line_no - 1]:
            suggestion = {
                "path": payload.path, "line": line_no,
                "old": lines[line_no - 1], "new": data["new"][:2000],
                "reason": str(data.get("reason") or "")[:300]}
            abstain = ""
        else:
            abstain = ("The model's suggestion did not match "
                       "the file's current text at that line, so "
                       "Sangam made no suggestion rather than "
                       "point at the wrong place.")
    return {"model": model_id, "suggestion": suggestion,
            "abstain_reason": abstain,
            "note": "Suggestion only — nothing was written."}


# --- P8-CODE-2 depth shapes (browser pane, batch, machines, helpers) ---
class _DepthIn(BaseModel):
    data: dict = Field(default_factory=dict)


def _depth(fn, *args, **kwargs):
    from fastapi import HTTPException

    from ..code_depth import CodeDepthError
    try:
        return fn(*args, **kwargs)
    except CodeDepthError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/code-agent/depth/panes")
async def depth_panes(user=Depends(get_current_user)):
    from ..code_depth import pane_list
    return {"panes": pane_list(user.id)}


@router.post("/code-agent/depth/panes", status_code=201)
async def depth_pane_create(payload: _DepthIn, user=Depends(get_current_user)):
    from ..code_depth import pane_create
    return _depth(pane_create, user.id, payload.data.get("url"),
                  payload.data.get("label"))


@router.post("/code-agent/depth/panes/{pane_id}/act")
async def depth_pane_act(pane_id: str, payload: _DepthIn,
                         user=Depends(get_current_user)):
    from ..code_depth import pane_act, pane_stop
    action = str(payload.data.get("action") or "")
    if action == "stop":
        return _depth(pane_stop, user.id, pane_id)
    return _depth(pane_act, user.id, pane_id, action, payload.data)


@router.post("/code-agent/depth/batch/plan")
async def depth_batch_plan(payload: _DepthIn, user=Depends(get_current_user)):
    from ..code_depth import headless_argv, plan_batch
    # FIX17-BACKEND: raw shapes to the core guards — str()/int()
    # here crashed on wrong types and split a task string into
    # one-letter tasks.
    plan = _depth(plan_batch, payload.data.get("tasks"),
                  4 if payload.data.get("max_parallel") is None
                  else payload.data.get("max_parallel"))
    plan["headless_argv"] = _depth(
        headless_argv, plan["tasks"][0],
        payload.data.get("permission_mode"))
    return plan


@router.get("/code-agent/depth/machines")
async def depth_machines(user=Depends(get_current_user)):
    from ..code_depth import machine_list
    return {"machines": machine_list(user.id),
            "note": "Key path only — Sangam stores no passwords."}


@router.post("/code-agent/depth/machines", status_code=201)
async def depth_machine_add(payload: _DepthIn, user=Depends(get_current_user)):
    from ..code_depth import machine_add
    data = dict(payload.data)
    port = data.pop("port", None)
    return _depth(machine_add, user.id, data.pop("name", None),
                  data.pop("host", None),
                  data.pop("user", None),
                  22 if port is None else port,
                  data.pop("key_path", None), **data)


@router.post("/code-agent/depth/helpers")
async def depth_helpers(payload: _DepthIn, user=Depends(get_current_user)):
    """Dry-run helper shapes: PR preview, deploy, catalogue, explainer."""
    from .. import code_depth as cd
    kind = str(payload.data.get("kind") or "")
    data = payload.data
    if kind == "pr-preview":
        return _depth(cd.pr_preview_plan, str(data.get("branch") or ""),
                      str(data.get("base") or "main"))
    if kind == "deploy":
        return _depth(cd.deploy_plan, str(data.get("environment") or ""),
                      str(data.get("ref") or ""))
    if kind == "mcp-catalogue":
        return cd.mcp_catalogue_search(str(data.get("query") or ""))
    if kind == "explainer":
        return cd.repo_explainer(_get_workspace_root())
    if kind == "ci-plan":
        return cd.ci_gate_plan()
    if kind == "classify":
        return _depth(cd.classify_approval,
                      data.get("mode"), data.get("tool"),
                      data.get("args"),
                      workspace_root=str(_get_workspace_root()))
    from fastapi import HTTPException
    raise HTTPException(status_code=422, detail=(
        "Choose a helper: pull-request preview, deploy plan, "
        "tool catalogue, project explainer, checks plan or "
        "approval check."))
