"""
api_routes/runs_routes.py — agent run history (Phase 3).

Stores completed agent runs for search, review, and re-run.
"""
import asyncio
import json
import logging
import uuid
from contextlib import suppress
from datetime import UTC, datetime

from backend.auth import AUTH_COOKIE_NAME, _hash_token
from backend.database import AsyncSessionLocal
from backend.durable_conversations import has_conversation_checkpoint
from backend.model_routing import RoutingSelectIn, select_routing_model
from backend.models import AuthSession, User
from backend.run_board import derive_run_board, pending_approvals_for_run
from backend.run_events import hub as run_event_hub
from backend.run_file_snapshots import list_snapshots
from backend.run_file_snapshots import restore_run as _restore_run
from fastapi import Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictBool
from sqlalchemy import desc, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..browser_agent import (
    cancel_marker_exists,
    get_browser_live,
    get_browser_paused,
    is_browser_cancel_requested,
    read_browser_progress,
)
from backend.conditional_json import conditional_json
from ..contracts import PaginationParams, RunState, paginate, run_store
from ..database import get_db
from ..enforced_loop import latest_review_verdict
from backend.jsonutil import dumps_bounded_list, loads_or  # P30/P33: corrupt-blob-safe stored JSON
from ..models import AgentRun
from ..run_guardrails import RunResumeLink
from ..run_verification import latest_verification_verdict
# P34-PERF: run_memory registers BEFORE runs on every load path:
# its literal GET /runs/approaches must beat GET /runs/{run_id}
# below. Dependency-driven order lets the pair register lazily
# together (see backend.lazy_routes).
from . import run_memory_routes as _run_memory_routes  # noqa: F401
from .common import public_router, router

logger = logging.getLogger(__name__)


class RunIn(BaseModel):
    kind: str  # 'agent' | 'code-agent' | 'team'
    title: str
    model: str | None = None
    status: str = "done"
    tokens: int = 0
    cost_usd: float = 0.0
    steps: list[dict] | None = None
    error: str | None = None


@router.post("/runs", status_code=201)
async def record_run(payload: RunIn, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Record a completed agent run."""
    run = AgentRun(
        id=f"run-{uuid.uuid4().hex[:12]}",
        user_id=user.id,
        kind=payload.kind,
        title=payload.title[:200],
        model=payload.model,
        status=payload.status,
        tokens=payload.tokens,
        cost_usd=payload.cost_usd,
        steps_json=dumps_bounded_list(payload.steps or [], 50000),
        error=payload.error,
        created_at=datetime.now(UTC),
    )
    db.add(run)
    await db.commit()
    # Phase 0: mirror the completed run onto the live run plane so the
    # durable history and the live RunStore agree on id/kind/state.
    # "done" maps to SUCCEEDED; anything else with an error maps to
    # FAILED. P4-B1 (P1-3): a mirror failure must NOT report success —
    # the old ``except Exception: pass`` returned the minted id for a
    # run the live board could never show, pause, or audit. The
    # durable AgentRun row above IS committed, so the body says so
    # precisely: history recorded, live-plane recording failed.
    try:
        record = run_store.create(kind=payload.kind, owner_id=user.id,
                                  title=payload.title[:200], run_id=run.id)
        record.transition(RunState.RUNNING, progress=1.0)
        record.transition(
            RunState.SUCCEEDED if payload.status == "done" else RunState.FAILED,
            error=payload.error,
        )
        record.tokens = payload.tokens
        record.cost_usd = payload.cost_usd
    except Exception:
        logger.exception("live run-plane mirror failed for run %s", run.id)
        return JSONResponse(status_code=502, content={
            "id": run.id, "recorded": False, "history_recorded": True,
            "error": "live run-plane recording failed; the run is in "
                     "history but is not on the live Runs board",
        })
    return {"id": run.id}


@router.get("/runs")
async def list_runs(db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user),
                    q: str | None = None,
                    kind: str | None = None,
                    limit: int = 50, offset: int = 0):
    """List run history, newest first. Optional search.

    Phase 0: pagination contract — the ``runs`` list shape is unchanged
    (existing clients keep working); a ``pagination`` block is added
    alongside it.
    """
    from sqlalchemy import func

    params = PaginationParams(limit=limit, offset=offset)
    # FIX18-SPEED: light columns — steps_json (unbounded Text) was
    # loaded for every listed run although the list never returns it.
    base = select(
        AgentRun.id, AgentRun.kind, AgentRun.title, AgentRun.model,
        AgentRun.status, AgentRun.tokens, AgentRun.cost_usd,
        AgentRun.error, AgentRun.created_at,
    ).where(AgentRun.user_id == user.id)
    if kind:
        base = base.where(AgentRun.kind == kind)
    if q:
        # FIX24-SEC: escape LIKE wildcards — a search for "%" or
        # "_" matched every run instead of the literal text.
        needle = q.replace("\\", "\\\\").replace("%", "\\%") \
            .replace("_", "\\_")
        base = base.where(
            AgentRun.title.ilike(f"%{needle}%", escape="\\"))
    total = (await db.execute(
        base.with_only_columns(func.count()))).scalar() or 0
    stmt = base.order_by(desc(AgentRun.created_at)).limit(params.limit).offset(params.offset)
    runs = (await db.execute(stmt)).all()
    items = [
        {"id": r.id, "kind": r.kind, "title": r.title, "model": r.model,
         "status": r.status, "tokens": r.tokens, "cost_usd": r.cost_usd,
         "error": r.error, "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in runs
    ]
    return {"runs": items, "pagination": paginate(items, total, params)["pagination"]}


def _live_browser_disk_state(profile_dir) -> tuple:
    """(latest screenshot name, progress, cancel marker) from disk.

    FIX13-PERF: the 5 s Runs poll did iterdir + is_file/is_symlink/
    stat per screenshot plus a progress-file read and marker stat
    per live run, all on the event loop. One scandir pass (DirEntry
    answers type + mtime from the directory read) in a worker
    thread now; the values returned are identical.
    """
    import os as _os

    latest: str | None = None
    latest_mtime = -1.0
    try:
        with _os.scandir(profile_dir / "screenshots") as entries:
            for entry in entries:
                if not entry.name.lower().endswith(".png"):
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    mtime = entry.stat(follow_symlinks=False).st_mtime
                except OSError:
                    continue
                if mtime > latest_mtime:
                    latest, latest_mtime = entry.name, mtime
    except OSError:
        latest = None
    return (latest, read_browser_progress(profile_dir),
            cancel_marker_exists(profile_dir))


@router.get("/runs/live")
async def list_live_runs(request: Request = None, user=Depends(get_current_user),
                         limit: int = 50, active_only: bool = False):
    """Phase 1 Runs centre: live run plane for the caller.

    Returns RunStore records (in-flight + mirrored completed runs)
    for this owner, newest first, with a pagination block. This route
    must stay above /runs/{run_id} or "live" would match as a run id.

    SG-0654: a record whose run_id is in the in-process browser-live
    registry is included under active_only=true even though its state
    is terminal (a security run is already SUCCEEDED before browsing
    starts, and SUCCEEDED has no outgoing transitions), and it is
    enriched in place with browser_running / browser_mode /
    browser_started_at / browser_latest_screenshot / browser_progress
    (D-BR-4: current action + completed/total from the driver's
    progress file). SG-0655 adds browser_cancel_requested (True once
    a cancel has been requested for the in-flight run). SG-0655
    (D-BR2-4): a record with a paused session is included the same
    way (it is not in flight, but it is actionable — Resume or
    abandon) and enriched with browser_paused /
    browser_paused_remaining (+ browser_mode from the session).
    RunRecord.to_dict and the transition table are unchanged.
    """
    from .security_routes import _browser_profile_dir

    params = PaginationParams(limit=limit, offset=0)
    records = sorted(
        (record for record in run_store.list_for_owner(user.id)
         if not active_only or not record.state.is_terminal
         or get_browser_live(record.run_id) is not None
         or get_browser_paused(record.run_id) is not None),
        key=lambda record: record.updated_at, reverse=True,
    )
    page = records[:params.limit]
    live_by_id = {r.run_id: get_browser_live(r.run_id) for r in page}
    # Snapshot the cancel flag with the live flag, before the awaited
    # disk reads below: a driver that finishes during those reads
    # clears both flags, and reading cancel afterwards reported
    # browser_running=True with browser_cancel_requested=False for a
    # run whose cancel had already been accepted (suitefix-y2).
    cancel_by_id = {r.run_id: is_browser_cancel_requested(r.run_id)
                    for r in page}
    disk_states = await asyncio.gather(*(
        asyncio.to_thread(
            _live_browser_disk_state, _browser_profile_dir(r.run_id))
        for r in page if live_by_id[r.run_id] is not None))
    disk_by_id = {r.run_id: state for r, state in zip(
        (r for r in page if live_by_id[r.run_id] is not None),
        disk_states, strict=True)}
    items = []
    for record in page:
        item = record.to_dict()
        live = live_by_id[record.run_id]
        paused_session = get_browser_paused(record.run_id)
        if paused_session is not None:
            item["browser_paused"] = True
            item["browser_paused_remaining"] = len(
                paused_session.get("remaining_actions") or [])
            item["browser_mode"] = paused_session.get("mode") or None
        if live is not None:
            latest, progress, marker = disk_by_id[record.run_id]
            item["browser_running"] = True
            item["browser_mode"] = live["mode"]
            item["browser_started_at"] = live["started_at"]
            item["browser_latest_screenshot"] = latest
            # SG-0654 (D-BR-4): per-action progress from the driver's
            # on-disk file (current action/URL + completed/total),
            # whitelisted by read_browser_progress — never typed or
            # extracted text. Absent until the driver writes it.
            if progress is not None:
                item["browser_progress"] = progress
            # SG-0655: True once a cancel has been requested for this
            # in-flight run (in-process flag or on-disk marker).
            item["browser_cancel_requested"] = (
                cancel_by_id[record.run_id] or marker)
        items.append(item)
    # P41-PERF: 5 s Runs-tab poll revalidates by ETag (P40 pattern);
    # an unchanged live list answers 304/0 B on the phone.
    return conditional_json(request, {"runs": items, "pagination": paginate(items, len(records), params)["pagination"]})


async def _team_pipeline_enrichment(db, run_id: str, user_id: str) -> dict:
    """Phase 3 P3-65: the team-pipeline record for one run (verdicts
    + goal artifact + fix-loop count/bound). Best-effort — a run
    that never ran the pipeline honestly reports none of it, and
    this never breaks the read."""
    from backend.team_pipeline import (  # noqa: PLC0415 — lazy
        TeamGoalArtifact,
        TeamPipelineRun,
        TeamVerdict,
        goal_artifact_to_dict,
        verdict_to_dict,
    )

    enrichment: dict = {"team_verdicts": [], "team_goal_artifact": None, "team_fix": None}
    try:
        verdict_rows = (await db.execute(
            select(TeamVerdict).where(
                TeamVerdict.user_id == user_id, TeamVerdict.run_ref == run_id)
            .order_by(TeamVerdict.created_at)
        )).scalars().all()
        enrichment["team_verdicts"] = [verdict_to_dict(r) for r in verdict_rows]
        artifact_row = (await db.execute(
            select(TeamGoalArtifact).where(
                TeamGoalArtifact.user_id == user_id, TeamGoalArtifact.run_ref == run_id)
            .order_by(desc(TeamGoalArtifact.created_at)).limit(1)
        )).scalars().first()
        if artifact_row is not None:
            enrichment["team_goal_artifact"] = goal_artifact_to_dict(artifact_row)
        pipeline_row = await db.get(TeamPipelineRun, run_id)
        if pipeline_row is not None and pipeline_row.user_id == user_id:
            try:
                unmet = json.loads(pipeline_row.unmet_goals_json or "[]")
            except (ValueError, RecursionError):
                unmet = []
            enrichment["team_fix"] = {
                "iterations": pipeline_row.fix_iterations,
                "bound": pipeline_row.fix_bound,
                "status": pipeline_row.status,
                "unmet_goals": unmet,
            }
    except Exception:  # noqa: BLE001 — team-pipeline never breaks the read
        pass
    return enrichment


async def _hunk_review_enrichment(db, run_id: str, user_id: str, steps) -> list:
    """Hunk-by-hunk review payload for GET /runs/{id} (D-P3-69-1):
    per-file hunks with the latest recorded decision per hunk.
    Best-effort — [] on any failure, never breaks the read."""
    try:
        from backend.hunk_review import list_run_hunks  # noqa: PLC0415 — lazy

        decisions = {}
        for step in steps if isinstance(steps, list) else []:
            if isinstance(step, dict) and step.get("kind") == "hunk_review":
                decisions[(str(step.get("path") or ""),
                           str(step.get("hunk_id") or ""))] = \
                    str(step.get("decision") or "")
        return await list_run_hunks(
            db, run_id=run_id, user_id=user_id, decisions=decisions)
    except Exception:  # noqa: BLE001 — hunk review never breaks the read
        return []


@router.get("/runs/{run_id}")
async def get_run(run_id: str, db: AsyncSession = Depends(get_db),
                  user=Depends(get_current_user)):
    """Get a single run with its steps."""
    run = await db.get(AgentRun, run_id)
    if not run or run.user_id != user.id:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Run not found")
    steps = []
    try:
        steps = json.loads(run.steps_json or "[]")
    except (ValueError, TypeError, RecursionError):
        pass
    # Phase 3 P3-4: the cost/reuse band, computed from the stored steps
    # (never estimated). Agent time comes from the live run record when
    # this process still holds it; otherwise it is reported as unknown.
    from ..agent_runtime.lifecycle import compute_run_band
    agent_time_s: float | None = None
    try:
        record = run_store.get(run_id)
        if record is not None:
            agent_time_s = (record.updated_at - record.created_at).total_seconds()
    except Exception:  # noqa: BLE001 — band time is best-effort
        agent_time_s = None
    band = compute_run_band(steps, tokens=run.tokens, cost_usd=run.cost_usd,
                            agent_time_s=agent_time_s)
    # P3-3 resume edges: what this run resumed from, and what resumed it.
    resumed_from = None
    resumed_to: list[str] = []
    try:
        link = await db.get(RunResumeLink, run_id)
        if link is not None and link.user_id == user.id:
            resumed_from = link.old_run_id
        links = (await db.execute(
            select(RunResumeLink).where(
                RunResumeLink.old_run_id == run_id,
                RunResumeLink.user_id == user.id)
        )).scalars().all()
        resumed_to = [ln.new_run_id for ln in links]
    except Exception:  # noqa: BLE001 — links never break the read
        pass
    result = {
        "id": run.id, "kind": run.kind, "title": run.title, "model": run.model,
        "status": run.status, "tokens": run.tokens, "cost_usd": run.cost_usd,
        "error": run.error, "steps": steps, "band": band,
        "recoverable": run.status == "interrupted",
        "resumed_from": resumed_from, "resumed_to": resumed_to,
        # Phase 3 P3-37: the latest fresh-context review verdict
        # recorded on the run (None when never reviewed — never a
        # default verdict).
        "review_verdict": latest_review_verdict(steps),
        # Phase 3 P3-43: the latest independent post-run verification
        # verdict recorded on the run (None when never verified —
        # never a default verdict).
        "verification_verdict": latest_verification_verdict(steps),
        # Phase 3 P3-64: the stored two-level run summary + successful
        # approach for this run (None when never recorded — never a
        # default summary).
        "run_summary": None,
        "approach": None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }
    # P3-64, best-effort: run-memory never breaks the read.
    try:
        from backend.run_memory import get_run_memory  # noqa: PLC0415 — lazy

        memory = await get_run_memory(run_id=run_id, user_id=user.id)
        result["run_summary"] = memory.get("summary")
        result["approach"] = memory.get("approach")
    except Exception:  # noqa: BLE001 — run-memory never breaks the read
        pass
    # Phase 4 P4-E1: the run's file snapshot (count + per-file
    # metadata, no bytes) and whether a conversation checkpoint
    # exists — the detail UI shows the restore action exactly when
    # one of them does. Best-effort, never breaks the read.
    result["file_snapshot"] = {"count": 0, "files": []}
    result["has_conversation_checkpoint"] = False
    try:
        snapshots = await list_snapshots(db, run_id=run_id, user_id=user.id)
        result["file_snapshot"] = {"count": len(snapshots),
                                   "files": snapshots}
        result["has_conversation_checkpoint"] = \
            await has_conversation_checkpoint(db, run_id=run_id,
                                              user_id=user.id)
    except Exception:  # noqa: BLE001 — snapshot state never breaks the read
        pass
    # Phase D P3-69 (D-P3-69-1): hunk-by-hunk review — per-file hunks
    # between the pre-run snapshot and the file as it stands now, with
    # the latest recorded decision per hunk (from hunk_review steps).
    # Best-effort, never breaks the read; empty when nothing snapshotted.
    result["hunk_review"] = await _hunk_review_enrichment(
        db, run_id, user.id, steps)
    # Phase 3 P3-65: the team-pipeline record for this run, best-effort.
    result.update(await _team_pipeline_enrichment(db, run_id, user.id))
    return result


@router.get("/runs/{run_id}/board")
async def get_run_board(run_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """The live run board for one run (P3-11).

    Stages are derived from the run's recorded steps — never from a
    separate reporting channel — plus the run's pending approvals
    (the open gate, if any). A finished run's timeline is its
    recorded step timestamps, in order, for replay.
    """
    run = await db.get(AgentRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    steps = []
    with suppress(ValueError, TypeError):
        steps = loads_or(run.steps_json, [])
    pending = await pending_approvals_for_run(db, run_id)
    return derive_run_board(
        steps, run_id=run.id, kind=run.kind, title=run.title,
        model=run.model, status=run.status, tokens=run.tokens,
        cost_usd=run.cost_usd,
        created_at=run.created_at.isoformat() if run.created_at else None,
        pending_approvals=pending)


@router.post("/runs/estimate")
async def estimate_run(payload: RoutingSelectIn,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Pre-run estimate (P3-11): the scored provider choice + its audit log.

    Delegates to the real routing selection (``POST /routing/select``)
    — the scores here ARE the routing scores, not a second scoring.
    Unknown price → unknown cost (null), unknown latency → null;
    never a silent default, never an invented score.
    """
    try:
        decision = await select_routing_model(payload, db, user)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "model_id": decision.get("model_id"),
        "estimated_cost_usd": decision.get("estimated_cost_usd"),
        "refused": decision.get("refused", False),
        "reason": decision.get("reason", ""),
        "scores": decision.get("scores", []),
        "excluded": decision.get("excluded", []),
        "candidates_considered": decision.get("candidates_considered", 0),
        "estimate_tokens": decision.get("estimate_tokens", {}),
        "decision": decision,
    }


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Cancel a run: a live one is marked cancelled (the loop itself
    stops at its next step boundary via its own abort path; this
    endpoint records the decision durably), an interrupted one is
    closed out as cancelled so it stops being offered for resume."""
    from fastapi import HTTPException

    run = await db.get(AgentRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    # P38-STRESS: one conditional UPDATE — a run that finished
    # between the read and the write keeps its terminal status and
    # this answers 409 for the state that won, instead of
    # clobbering ``done`` back to ``cancelled``.
    result = await db.execute(
        update(AgentRun)
        .where(AgentRun.id == run_id, AgentRun.user_id == user.id,
               AgentRun.status.in_(("running", "interrupted")))
        .values(status="cancelled", error="Cancelled by user.")
        .execution_options(synchronize_session=False))
    await db.commit()
    if result.rowcount != 1:
        await db.refresh(run)
        raise HTTPException(
            status_code=409,
            detail=f"Run is {run.status}; only running or interrupted runs can be cancelled")
    # P48-DELEGATE: a delegated run's background task is real
    # work still spending — cancelling only the row left it
    # running. Stop the live task too (its terminal record keeps
    # this cancelled status; steps/tokens still land).
    try:
        from .agents_routes import cancel_delegated_run

        await cancel_delegated_run(run_id)
    except Exception:  # noqa: BLE001 — row cancel already landed
        pass
    try:
        record = run_store.get(run_id)
        if record is not None and not record.state.is_terminal:
            if record.state == RunState.PENDING:
                run_store.transition(run_id, RunState.RUNNING)
            run_store.transition(run_id, RunState.CANCELLED,
                                 error="Cancelled by user.")
    except Exception:  # noqa: BLE001 — live mirror never breaks the cancel
        pass
    return {"ok": True, "id": run_id, "status": "cancelled"}


@router.post("/runs/{run_id}/resume")
async def resume_run(run_id: str, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Return the payload that re-issues an interrupted / failed run
    as a NEW run. A cancelled run cannot be resumed: cancel is the
    explicit abandon, so it closes the run out for good (start a
    fresh run instead).

    A resume is deliberately not a mutation of the old row: the old
    run keeps its checkpointed steps and terminal status, and the new
    run (started by the client through the normal agent/code-agent
    run endpoint with ``resumed_from``) is linked to it by a
    ``RunResumeLink`` row. Resume does not claim to continue
    mid-loop — the loop transcript is not durably stored — it
    re-runs the task from the start with the old run's steps
    attached as context in the new run's title. Team runs cannot be
    resumed this way (their roster is not in the run record).
    """
    from fastapi import HTTPException

    run = await db.get(AgentRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    if run.status not in ("interrupted", "error"):
        raise HTTPException(
            status_code=409,
            detail=f"Run is {run.status}; only interrupted or failed runs can be resumed")
    if run.kind == "code-agent":
        task = run.title
        agent_name = None
    elif run.kind == "agent":
        # Agent-run titles are "{agent name} — {task}".
        if " — " in run.title:
            agent_name, task = run.title.split(" — ", 1)
        else:
            agent_name, task = None, run.title
    else:
        raise HTTPException(
            status_code=422,
            detail=f"Runs of kind {run.kind!r} cannot be resumed from the run record")
    return {
        "kind": run.kind, "task": task, "agent_name": agent_name,
        "model": run.model, "resumed_from": run.id,
        "note": ("Resume re-runs the task from the start as a new run; "
                 "the interrupted run keeps its checkpointed steps."),
    }


async def _hunk_decision(run, payload: dict, scope: str, db, user):
    """Record one hunk-review decision (D-P3-69-1). Reject applies the
    splice first — a stale hunk is a 409 and records nothing, so the
    recorded decisions always describe what actually happened."""
    from backend.hunk_review import apply_hunk_reject  # noqa: PLC0415 — lazy

    path = str(payload.get("path") or "").strip()
    hunk_id = str(payload.get("hunk_id") or "").strip()
    if not path or not hunk_id:
        raise HTTPException(
            status_code=422,
            detail="Hunk review needs both path and hunk_id.")
    decision = "accepted" if scope == "hunk_accept" else "rejected"
    result: dict = {"ok": True, "path": path, "hunk_id": hunk_id}
    if scope == "hunk_reject":
        result = await apply_hunk_reject(
            db, run_id=run.id, user_id=user.id, path=path, hunk_id=hunk_id)
        if not result.get("ok"):
            raise HTTPException(
                status_code=409 if result.get("stale") else 422,
                detail=result.get("error") or "Hunk reject failed.")
    steps = []
    with suppress(ValueError, TypeError):
        steps = loads_or(run.steps_json, [])
    if not isinstance(steps, list):
        steps = []
    steps.append({
        "kind": "hunk_review", "path": path, "hunk_id": hunk_id,
        "decision": decision,
        "content": f"Hunk {decision} in {path} ({hunk_id})",
        "ts": datetime.now(UTC).isoformat(),
    })
    run.steps_json = dumps_bounded_list(steps, 50000)
    await db.commit()
    return {"ok": True, "id": run.id, "scope": scope,
            "decision": decision, **result}


@router.post("/runs/{run_id}/restore")
async def restore_run_endpoint(run_id: str, payload: dict | None = None,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Rewind a finished run (Phase 4 P4-E1, G-04).

    ``scope`` is ``code`` (restore the run's files to their pre-run
    bytes, checkpoint untouched), ``conversation`` (delete the run's
    P3-59 durable conversation checkpoint, files untouched), or
    ``both``. A running run cannot be restored — it is still writing.
    The outcome is recorded as a ``restore`` step on the run so the
    detail view shows what came back. A run that never edited files
    has no snapshot: that is a 200 with nothing restored, not an
    error.

    Phase D P3-69 (D-P3-69-1): ``scope`` may also be ``hunk_accept`` /
    ``hunk_reject`` with ``path`` + ``hunk_id`` — the per-hunk review
    decision. Reject splices that one hunk back to its pre-run lines
    (409 when the hunk changed since review); accept records the
    decision only. Either way a ``hunk_review`` step is recorded.
    """
    run = await db.get(AgentRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    if run.status == "running":
        raise HTTPException(
            status_code=409,
            detail="That run is still going, so it cannot be "
                   "restored yet. Wait for it to finish, then "
                   "try again.")
    scope = str((payload or {}).get("scope") or "code").strip().lower()
    if scope in ("hunk_accept", "hunk_reject"):
        return await _hunk_decision(run, payload or {}, scope, db, user)
    if scope not in ("code", "conversation", "both"):
        raise HTTPException(
            status_code=422,
            detail="That restore choice is not supported. Restore the code, the conversation, or both.")  # P51B57-B plain words
    result = await _restore_run(db, run_id=run_id, user_id=user.id,
                                scope=scope)
    # Record the restore on the run (the step survives in steps_json;
    # the 50k cap is the same one finish_run applies).
    steps = []
    with suppress(ValueError, TypeError):
        steps = loads_or(run.steps_json, [])
    if not isinstance(steps, list):
        steps = []
    restored = result["files"]["restored"]
    skipped = result["files"]["skipped"]
    summary = (
        f"Restored to before this run ({scope}): "
        + (f"{len(restored)} file(s) "
           + ", ".join(f"{e['path']} ({e['action']})" for e in restored[:5])
           + (f", +{len(restored) - 5} more" if len(restored) > 5 else "")
           if restored else "no files changed")
        + (f"; {len(skipped)} skipped: "
           + ", ".join(f"{e['path']} ({e['action']})" for e in skipped[:3])
           if skipped else "")
        + ("; conversation checkpoint deleted"
           if result["conversation_restored"] else
           ("; " + result["conversation_note"]
            if scope in ("conversation", "both") else ""))
    )
    steps.append({"kind": "restore", "content": summary[:2000],
                  "ts": datetime.now(UTC).isoformat()})
    run.steps_json = dumps_bounded_list(steps, 50000)
    await db.commit()
    return {"ok": True, "id": run_id, "scope": scope, **result}


@router.post("/runs/{run_id}/review")
async def review_run(run_id: str, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Fresh-context review of a finished run (Phase 3 P3-37).

    A NEW reviewer run sees ONLY the run's task + the files it
    changed + its final output — never the run's conversation — and
    its verdict is appended to the run as a ``kind="review"`` step,
    so GET /runs/{id} reports it. The run's own status never
    changes: a ``block`` verdict on an already-finished run is
    recorded evidence, not a retroactive failure (the blocking gate
    lives in the lifecycle path, where the run has not finished yet).
    """
    from ..enforced_loop import review_step_content, run_fresh_context_review  # noqa: PLC0415 — lazy
    from ..llm import default_model_id  # noqa: PLC0415 — lazy

    run = await db.get(AgentRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    steps = []
    with suppress(ValueError, TypeError):
        steps = loads_or(run.steps_json, [])
    task = run.title or ""
    for prefix in ("Lifecycle: ", "Review: ", "Audit: "):
        if task.startswith(prefix):
            task = task[len(prefix):]
            break
    files_changed: list[str] = []
    build_output = ""
    for step in steps:
        if not isinstance(step, dict):
            continue
        if step.get("kind") == "tool_call" \
                and str(step.get("tool") or "") in ("write_file", "edit_file"):
            args = step.get("tool_args") or {}
            path = args.get("path") if isinstance(args, dict) else None
            if path and str(path) not in files_changed:
                files_changed.append(str(path))
        if step.get("kind") in ("done", "answer"):
            build_output = str(step.get("content") or "")
    model_id = run.model or await default_model_id(db, user_id=user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail="No model available")
    result = await run_fresh_context_review(
        task, files_changed, build_output,
        model_id=model_id, db=db, user_id=user.id, max_iterations=4)
    steps.append({
        "kind": "review",
        "content": review_step_content(result)[:2000],
        "tool_args": {"verdict": result["verdict"],
                      "findings": result["findings"],
                      "reviewer": "fresh-context"},
        "ts": datetime.now(UTC).isoformat(),
    })
    run.steps_json = dumps_bounded_list(steps, 50000)
    await db.commit()
    return {"run_id": run.id, "verdict": result["verdict"],
            "findings": result["findings"],
            "review_text": (result["review_text"] or "")[:4000],
            "files_reviewed": result["files_reviewed"],
            "fresh_context": True,
            "status_unchanged": run.status}


@router.post("/runs/{run_id}/remember")
async def remember_run_endpoint(run_id: str,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Run the remember step on a finished run (Phase 3 P3-37).

    Deterministic, quote-backed lesson extraction from the run's
    recorded steps into the learnings store (P3-15). Idempotent: a
    second call for the same run stores nothing twice.
    """
    from ..enforced_loop import remember_run  # noqa: PLC0415 — lazy

    run = await db.get(AgentRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    return await remember_run(run_id, user.id)


class VerifyIn(BaseModel):
    diff: str | None = None
    repo: str | None = None
    commit: str | None = None
    check_ci: StrictBool = True  # FIX50-B


@router.post("/runs/{run_id}/verify")
async def verify_run_endpoint(run_id: str, payload: VerifyIn,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    """Independently verify a finished run (Phase 3 P3-43).

    Scans the run's diff for deleted/skipped tests, silenced lint
    and weakened gates, and checks GitHub CI on the commit — then
    records the verdict as a ``kind="verification"`` step, so
    GET /runs/{id} reports it. The scan reads ONLY the diff (+ CI);
    it never reads the run's answer/done content, so the verdict
    is independent of the run's own claims. The run's own status
    never changes: a ``fail`` verdict on an already-finished run
    is recorded evidence, not a retroactive failure.

    The diff comes from the request body when supplied
    (authoritative), else from the run's recorded write/edit tool
    results, else from a git diff of the run's touched files. When
    no diff can be obtained at all, this 422s — no vacuous verdict
    is ever recorded.
    """
    from ..run_verification import obtain_run_diff, verification_step_content, verify_run_diff  # noqa: PLC0415 — lazy

    run = await db.get(AgentRun, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    if payload.diff is not None and len(payload.diff) > 2_000_000:
        raise HTTPException(status_code=422,
                            detail="Diff too large to verify")
    steps = []
    with suppress(ValueError, TypeError):
        steps = loads_or(run.steps_json, [])
    resolved = obtain_run_diff(steps, supplied=payload.diff)
    if not (resolved.get("diff") or "").strip():
        raise HTTPException(
            status_code=422,
            detail="No diff available to verify: supply a diff, or "
                   "verify a run whose write/edit tool results were "
                   "recorded.")
    result = verify_run_diff(
        resolved["diff"], repo=payload.repo, commit=payload.commit,
        check_ci=payload.check_ci)
    result["diff_source"] = resolved.get("source") or "supplied"
    result["diff_truncated"] = bool(resolved.get("truncated"))
    steps.append({
        "kind": "verification",
        "content": verification_step_content(result)[:2000],
        "tool_args": {"verdict": result["verdict"],
                      "findings": result["findings"],
                      "ci": result.get("ci") or {},
                      "diff_source": result["diff_source"],
                      "diff_truncated": result["diff_truncated"],
                      "verifier": "run-verification"},
        "ts": datetime.now(UTC).isoformat(),
    })
    run.steps_json = dumps_bounded_list(steps, 50000)
    await db.commit()
    return {"run_id": run.id, "verdict": result["verdict"],
            "findings": result["findings"],
            "ci": result.get("ci") or {},
            "diff_source": result["diff_source"],
            "diff_truncated": result["diff_truncated"],
            "files": result["files"],
            "status_unchanged": run.status}



async def _ws_user_for_token(token):
    """Session lookup for the live-events socket (same check as
    get_current_user, without an HTTP Request)."""
    if not token:
        return None
    async with AsyncSessionLocal() as db:
        record = (await db.execute(
            select(AuthSession, User)
            .join(User, User.id == AuthSession.user_id)
            .where(AuthSession.token_hash == _hash_token(token),
                   AuthSession.expires_at > datetime.now(UTC))
        )).first()
        return record[1] if record else None


async def _ws_first_message_user(websocket: WebSocket):
    """Browser WebSockets cannot set Authorization headers, and a
    token in the URL would leak into logs — so the client sends
    {"type": "auth", "token": ...} as its first message."""
    try:
        first = await asyncio.wait_for(websocket.receive_json(), timeout=5)
    except Exception:  # noqa: BLE001 — no auth message, no user
        return None
    if isinstance(first, dict) and first.get("type") == "auth":
        return await _ws_user_for_token(str(first.get("token") or ""))
    return None


async def _ws_close_quietly(websocket: WebSocket, code: int) -> None:
    """Close a refused socket without ever raising.

    FIX9-E2E: when the client had already disconnected (browser
    context closed / session revoked while the first-message auth
    wait timed out), ``websocket.close()`` raised inside uvicorn's
    websockets protocol (AttributeError: transfer_data_task) and
    the server log carried an ASGI Traceback for a routine refused
    socket. Refusing a dead socket is not an error worth a traceback.
    """
    with suppress(Exception):
        await websocket.close(code=code)


# On public_router: the protected router's bind_tool_owner dependency
# needs an HTTP Request; this socket does its own session auth below.
@public_router.websocket("/runs/events/ws")
async def run_events_ws(websocket: WebSocket):
    """Live run-event stream (P3-76, D-P3-76-4): push fan-out for the
    caller's own runs/approvals. Cookie or bearer session auth (same
    lookup as get_current_user); unauthenticated sockets close 4401.
    Sends a snapshot first, then live events; client "ping" gets
    "pong". Polling endpoints remain as fallback."""
    # FIX3-REL: cookie-authenticated socket with no Origin check is
    # cross-site WebSocket hijacking for any same-site origin (the
    # session cookie is SameSite=Strict, which same-site subdomains
    # still send). Browsers always send Origin on a WS handshake;
    # require it to name this host when present. Non-browser
    # clients send no Origin and authenticate by token as before.
    origin = websocket.headers.get("origin") or ""
    if origin:
        from urllib.parse import urlparse  # noqa: PLC0415

        origin_host = urlparse(origin).netloc.lower()
        host = (websocket.headers.get("host") or "").lower()
        # FIX4-BB: the supported split-origin dev layout (frontend on
        # :5500, API on :8001 — see frontend http.js) is cross-host by
        # design, so same-host alone refused every live-events socket
        # there (403 handshake, reconnect loop). Origins the operator
        # already allowlisted for CORS are equally trusted here; any
        # other cross-origin handshake still closes 4403.
        import os as _os  # noqa: PLC0415

        from backend.config import settings as _settings  # noqa: PLC0415

        allowed = {
            o.strip().rstrip("/").lower()
            for o in [
                *getattr(_settings, "ALLOWED_ORIGINS", []),
                *_os.environ.get("SANGAM_EXTRA_ORIGINS", "").split(","),
            ]
            if isinstance(o, str) and o.strip() and "*" not in o
        }
        if not origin_host or (
            origin_host != host and origin.rstrip("/").lower() not in allowed
        ):
            await _ws_close_quietly(websocket, 4403)
            return
    token = websocket.cookies.get(AUTH_COOKIE_NAME)
    if not token:
        auth = websocket.headers.get("authorization") or ""
        if auth.lower().startswith("bearer "):
            token = auth.split(" ", 1)[1].strip()
    user = await _ws_user_for_token(token)
    await websocket.accept()
    if user is None:
        user = await _ws_first_message_user(websocket)
        if user is None:
            await _ws_close_quietly(websocket, 4401)
            return
    queue = run_event_hub.subscribe(user.id)
    try:
        records = sorted(
            run_store.list_for_owner(user.id),
            key=lambda r: r.updated_at, reverse=True)[:50]
        await websocket.send_json({
            "type": "snapshot",
            "runs": [r.to_dict() for r in records],
        })
        while True:
            get_task = asyncio.ensure_future(queue.get())
            recv_task = asyncio.ensure_future(websocket.receive_text())
            done, pending = await asyncio.wait(
                {get_task, recv_task}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            if recv_task in done:
                message = recv_task.result()
                if message.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong"})
            if get_task in done:
                await websocket.send_json(get_task.result())
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001 — a dropped socket is not an error path
        pass
    finally:
        run_event_hub.unsubscribe(queue)
