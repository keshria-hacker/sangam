"""
api_routes/crew_routes.py — crew mode API (Phase 3 P3-16, reference #6 orca).

A crew is a coordinator run that splits a task into sub-tasks, spawns one
worker run per sub-task (each in its own git worktree of the target repo),
and merges the results back into the coordinator's chat with per-worker
attribution. Routes:

* POST /api/crew/decompose — split a task with the model (strict parse).
* POST /api/crew/runs — start a crew (explicit sub-tasks, or decompose).
* GET /api/crew/runs — list the caller's crews, newest first.
* GET /api/crew/runs/{crew_id} — one crew with workers + worktrees + merge.
* GET /api/crew/runs/{crew_id}/workers/{worker_id}/diff — the worker's diff.
* POST /api/crew/runs/{crew_id}/review-notes — line-anchored notes on a
  worker's diff, optionally re-running the worker in its worktree.
* POST /api/crew/runs/{crew_id}/cancel — stop spawning further workers.

The start call runs synchronously (teams/run precedent): the crew row +
worktrees are created up-front, so polling the GET endpoint shows workers
appearing while the POST is still running. The target repo must live
inside the workspace root (the deep_routes containment rule).
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from backend.api_routes.common import router
from backend.auth import get_current_user
from backend.conditional_json import (
    conditional_json,
    light_fingerprint_etag,
    not_modified,
)
from backend.crew import (
    DEFAULT_MAX_ITERATIONS,
    MAX_WORKERS,
    CrewError,
    CrewRun,
    cancel_crew,
    decompose_task,
    load_crew_for_user,
    rerun_worker_with_notes,
    run_crew,
    save_workers,
    worker_diff,
)
from backend.database import AsyncSessionLocal, get_db
from backend.llm import default_model_id
from backend.models import AgentRun
from backend.run_guardrails import (
    check_budget,
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    release_run_idempotency,
    reserve_budget,
    settle_budget_reservations,
    tightest_token_cap,
    worst_case_estimate,
)
from backend.tools.builtin import _get_workspace_root
from backend.worktrees import ReviewComment, WorktreeError, annotate_diff, list_worktrees
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool, field_validator
from sqlalchemy import desc, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

# ---------------------------------------------------------------------------
# Input shapes
# ---------------------------------------------------------------------------

class CrewStartIn(BaseModel):
    task: str = Field(min_length=1, max_length=4000)
    repo: str = Field(min_length=1, max_length=500)
    # P32-AUTO-AGENT: bound the list itself — at most MAX_WORKERS
    # ever run, so a flood of sub-tasks (or one huge string) is
    # refused at the door instead of being stripped/joined first.
    subtasks: list[str] | None = Field(default=None, max_length=50)
    model: str | None = None
    token_budget: int = Field(default=0, ge=0, le=10**9)
    cost_budget_usd: float = Field(default=0.0, ge=0.0, le=10**9)
    keep_worktrees: StrictBool = False  # FIX49-B
    # P32-AUTO-AGENT: one key per user intent; a replay returns
    # the original crew instead of spawning a second one.
    idempotency_key: str | None = Field(default=None, max_length=128)

    # P51B23-B: whitespace task/repo slipped past min_length and
    # surfaced as "Repo not found:    " (or a no-model error for
    # decompose) instead of naming the blank.
    @field_validator("task")
    @classmethod
    def _task_not_blank(cls, value):
        if not (value := value.strip()):
            raise ValueError("Describe the crew task.")
        return value

    @field_validator("repo")
    @classmethod
    def _repo_not_blank(cls, value):
        if not (value := value.strip()):
            raise ValueError("Choose the project folder (repo).")
        return value

    @field_validator("subtasks")
    @classmethod
    def _subtask_lengths(cls, value):
        if value and any(len(s) > 4000 for s in value):
            raise ValueError(
                "each sub-task must be at most 4000 characters")
        return value

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


class DecomposeIn(BaseModel):
    task: str = Field(min_length=1, max_length=4000)
    model: str | None = None

    @field_validator("task")
    @classmethod
    def _task_not_blank(cls, value):
        if not (value := value.strip()):
            raise ValueError("Describe the crew task.")
        return value


class ReviewNoteIn(BaseModel):
    file: str = Field(min_length=1, max_length=500)
    line: int = Field(ge=1)
    comment: str = Field(min_length=1, max_length=2000)


class ReviewNotesIn(BaseModel):
    worker_id: str = Field(min_length=1, max_length=100)
    notes: list[ReviewNoteIn] = Field(min_length=1, max_length=20)
    rerun: StrictBool = False  # FIX48-B
    # P33-AUTO-AGENT: one key per user intent; a replay returns
    # the original notes/rerun outcome instead of appending the
    # notes (and re-running the worker) a second time.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _contained_repo(repo: str) -> Path:
    """Resolve the target repo inside the workspace root (D-P316-11).

    Relative paths resolve against the workspace root; absolute paths
    must already sit inside it. Anything else is refused — a crew
    worktree must never escape the workspace.
    """
    root = _get_workspace_root().resolve()
    cand = Path(repo)
    cand = cand.resolve() if cand.is_absolute() else (root / cand).resolve()
    try:
        cand.relative_to(root)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="Repo must stay inside the workspace root.") from None
    if not cand.is_dir():
        raise HTTPException(status_code=422, detail=f"Repo not found: {repo}")
    try:
        list_worktrees(cand)
    except WorktreeError as exc:
        raise HTTPException(
            status_code=422, detail=f"Not a git repo: {exc}") from exc
    return cand


async def _resolve_model_id(payload_model: str | None, db: AsyncSession,
                            user_id: str) -> str:
    model_id = payload_model or await default_model_id(db, user_id=user_id)
    if not model_id:
        raise HTTPException(status_code=400, detail="No model available.")
    return model_id


def _worker_or_404(crew: CrewRun, worker_id: str) -> dict:
    worker = next((w for w in crew.workers() if w.get("id") == worker_id),
                  None)
    if worker is None:
        raise HTTPException(status_code=404, detail="Worker not found")
    return worker


def _worker_diff_text(crew: CrewRun, worker: dict) -> tuple[dict, bool]:
    """The worker's diff: live from the worktree when it still exists,
    else the diff captured into the crew record at merge time. Returns
    ``(diff_dict, live)``."""
    wt = worker.get("worktree") or {}
    path = wt.get("path")
    if path and Path(path).is_dir():
        try:
            return worker_diff(crew.repo, path), True
        except CrewError:
            pass
    stored = worker.get("diff") or {}
    return {"files": stored.get("files") or [],
            "diff": stored.get("diff") or "",
            "truncated": bool(stored.get("truncated"))}, False


async def _crew_or_404(crew_id: str, user_id: str) -> CrewRun:
    crew = await load_crew_for_user(crew_id, user_id)
    if crew is None:
        raise HTTPException(status_code=404, detail="Crew not found")
    return crew


# ---------------------------------------------------------------------------
# Decompose
# ---------------------------------------------------------------------------

@router.post("/crew/decompose")
async def decompose_crew_task(payload: DecomposeIn,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    """Split a task into sub-tasks with the model (strict numbered parse).

    Returns the parsed sub-tasks + the raw model output. Zero parsed
    means the model did not produce a numbered list — the caller gets
    the raw text and decides; nothing is invented here.
    """
    model_id = await _resolve_model_id(payload.model, db, user.id)
    # P30-AUTO-AGENT: decomposition is a model call — reserve its
    # worst case against the global budget like every other path
    # (usage is not reported back, so settle releases the hold).
    _estimate = worst_case_estimate(payload.task, steps=1,
                                    model_id=model_id)
    _verdict = await reserve_budget(
        user.id, "global", None,
        estimated_tokens=_estimate["estimated_tokens"],
        estimated_cost_usd=_estimate["estimated_cost_usd"])
    if not _verdict.allowed:
        raise HTTPException(status_code=409, detail=_verdict.reason)
    try:
        result = await decompose_task(payload.task, model_id, db,
                                      user_id=user.id)
    except Exception as exc:  # noqa: BLE001 — a failed split is a 502, not a crash
        from ..llm import InvalidModelIdError

        if isinstance(exc, InvalidModelIdError):
            raise HTTPException(
                status_code=422,
                detail=(f"That model is not available ({model_id}). "
                        "Pick a model in Settings and try again.")) from exc
        raise HTTPException(status_code=502,
                            detail=f"Decomposition failed: {exc}") from exc
    finally:
        await settle_budget_reservations(
            _verdict.reservation_ids, 0, 0.0)
    return {"task": payload.task, "subtasks": result["subtasks"],
            "raw": result["raw"], "source": result["source"],
            "max_workers": MAX_WORKERS}


# ---------------------------------------------------------------------------
# Start / list / get
# ---------------------------------------------------------------------------

@router.post("/crew/runs", status_code=201)
async def start_crew_run(payload: CrewStartIn,  # noqa: PLR0912, PLR0915 — claim/validate/reserve/run in one route
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Start a crew: decompose (or take explicit sub-tasks), spawn one
    worker run per sub-task in its own git worktree, merge the results.

    Synchronous (teams/run precedent) — the crew row + worktrees are
    created up-front, so polling the GET endpoint shows workers
    appearing while this POST is still running.

    P32-AUTO-AGENT: with an idempotency key the intent is claimed
    (naming the crew id minted here) before decomposition spends
    anything, so a double-click, a lost response retried by hand,
    or a concurrent replay returns the original crew
    (``deduplicated: true``) instead of spawning a second one.
    Pre-effect refusals release the claim, so fixing the cause
    and retrying with the same key runs for real.
    """
    crew_id = f"crew-{uuid.uuid4().hex[:12]}"
    claim = None
    if payload.idempotency_key:
        try:
            claim, is_new = await claim_run_idempotency(
                user.id, "crew-start", payload.idempotency_key,
                resource_id=crew_id)
        except RuntimeError as exc:
            raise HTTPException(status_code=503,
                                detail=str(exc)) from exc
        if not is_new:
            existing = await load_crew_for_user(
                claim.get("resource_id") or "", user.id)
            if existing is not None:
                return {**existing.to_dict(), "deduplicated": True}
            return {
                "id": claim.get("resource_id"),
                "status": (claim.get("outcome") or (
                    "error" if claim["status"] == "failed"
                    else "running")),
                "workers": [], "deduplicated": True,
                "detail": (claim.get("detail") or
                           "This crew already started, so it was "
                           "not started again. Follow it in the "
                           "crew list.")}
    claim_id = claim["id"] if claim else None
    try:
        repo = _contained_repo(payload.repo)
        model_id = await _resolve_model_id(payload.model, db, user.id)
    except HTTPException:
        await release_run_idempotency(claim_id)
        raise
    # P3-3 budget gate, pre-run: a hard-stopped global budget refuses
    # the whole crew before any worktree is created.
    verdict = await check_budget(db, user.id, "global")
    if not verdict.allowed:
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=409, detail=verdict.reason)
    subtasks = [s.strip() for s in (payload.subtasks or []) if s.strip()]
    decomposition = "explicit"
    if not subtasks:
        # P31-AUTO-AGENT: decomposition is a model call — reserve
        # its worst case first (crew start decomposed unreserved,
        # so a hard-stop budget was spent past before the crew
        # reservation below ever decided).
        _split_estimate = worst_case_estimate(
            payload.task, steps=1, model_id=model_id)
        _split_verdict = await reserve_budget(
            user.id, "global", None,
            estimated_tokens=_split_estimate["estimated_tokens"],
            estimated_cost_usd=_split_estimate["estimated_cost_usd"])
        if not _split_verdict.allowed:
            await release_run_idempotency(claim_id)
            raise HTTPException(status_code=409,
                                detail=_split_verdict.reason)
        try:
            split = await decompose_task(payload.task, model_id, db,
                                         user_id=user.id)
        except Exception as exc:  # noqa: BLE001 — fall back, don't fail the run
            split = {"subtasks": [], "source": "fallback", "raw": str(exc)}
        finally:
            await settle_budget_reservations(
                _split_verdict.reservation_ids, 0, 0.0)
        subtasks = split["subtasks"]
        decomposition = split["source"]
        if not subtasks:
            # LLM yielded nothing usable: one worker on the whole task,
            # recorded as a fallback (never fake sub-tasks).
            subtasks = [payload.task]
            decomposition = "fallback"
    if len(subtasks) > MAX_WORKERS:
        await release_run_idempotency(claim_id)
        raise HTTPException(
            status_code=422,
            detail=(f"at most {MAX_WORKERS} workers per crew, got "
                    f"{len(subtasks)}"))
    # Per-worker token brake: the tightest of the crew total and the
    # P3-3 caps (0 = no cap on that axis). The crew total is enforced
    # by the engine's gate between workers.
    caps = [c for c in (payload.token_budget,
                        await tightest_token_cap(db, user.id)) if c > 0]
    per_worker_max_tokens = min(caps) if caps else 0
    # P30-AUTO-AGENT: reserve the crew's worst case (workers x
    # per-worker iterations; a payload token budget bounds it)
    # atomically — the pre-check above had no estimate, so
    # concurrent crews could overshoot the global cap together.
    _estimate = worst_case_estimate(
        payload.task + "\n" + "\n".join(subtasks),
        steps=len(subtasks) * DEFAULT_MAX_ITERATIONS,
        model_id=model_id)
    _est_tokens = _estimate["estimated_tokens"]
    if payload.token_budget > 0:
        _est_tokens = min(_est_tokens, payload.token_budget)
    _verdict = await reserve_budget(
        user.id, "global", None, estimated_tokens=_est_tokens,
        estimated_cost_usd=_estimate["estimated_cost_usd"])
    if not _verdict.allowed:
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=409, detail=_verdict.reason)
    crew = None
    try:
        crew = await run_crew(
            user_id=user.id, task=payload.task, repo=str(repo),
            subtasks=subtasks, model_id=model_id, db=db,
            token_budget=payload.token_budget,
            cost_budget_usd=payload.cost_budget_usd,
            keep_worktrees=payload.keep_worktrees,
            per_worker_max_tokens=per_worker_max_tokens,
            decomposition=decomposition, crew_id=crew_id)
    except CrewError as exc:
        # The crew may exist in an error state; complete the
        # claim so a replay returns it instead of respawning.
        await complete_run_idempotency(
            claim_id, "failed", resource_id=crew_id,
            outcome="error", detail=str(exc))
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        await complete_run_idempotency(
            claim_id, "failed", resource_id=crew_id,
            outcome="error", detail=str(exc))
        raise
    finally:
        # P31-AUTO-AGENT: settle on EVERY exit — a non-CrewError
        # failure leaked the reservation for 24 h. Actual spend
        # when the crew reported it, zero (release) otherwise.
        await settle_budget_reservations(
            _verdict.reservation_ids,
            int((crew or {}).get("tokens") or 0),
            float((crew or {}).get("cost_usd") or 0.0))
    await complete_run_idempotency(
        claim_id, "done", resource_id=crew_id,
        outcome=(crew or {}).get("status") or "done")
    return {**crew, "deduplicated": False}


@router.get("/crew/runs")
async def list_crew_runs(db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user),
                         limit: int = 50, offset: int = 0):
    """List the caller's crews, newest first.

    FIX31-C: light list. The Runs list shows id/task/status, the
    partial note, and done/total worker counts — but every row
    hauled and parsed workers_json whole (each worker's result +
    captured diff) plus the synthesis, duplicated into the payload
    (50 crews in the bench: 11.1 MB). Worker statuses are extracted
    in SQL (non-object entries skipped, corrupt/non-array degrades
    to no workers, exactly as CrewRun.workers did); workers carry
    only ``status`` and ``synthesis`` is omitted, not emptied. The
    detail route still returns the whole record.
    """
    statuses = literal_column(
        "CASE WHEN json_valid(crew_runs.workers_json) = 1 "
        "AND json_type(crew_runs.workers_json) = 'array' THEN "
        "(SELECT json_group_array(json_extract(w.value, '$.status')) "
        "FROM json_each(crew_runs.workers_json) w "
        "WHERE w.type = 'object') ELSE '[]' END")
    rows = (await db.execute(
        select(CrewRun.id, CrewRun.coordinator_run_id, CrewRun.repo,
               CrewRun.task, CrewRun.status, statuses.label("statuses"),
               CrewRun.synthesis_source, CrewRun.tokens,
               CrewRun.cost_usd, CrewRun.token_budget,
               CrewRun.cost_budget_usd, CrewRun.decomposition,
               CrewRun.keep_worktrees, CrewRun.partial,
               CrewRun.partial_reason, CrewRun.error,
               CrewRun.created_at, CrewRun.updated_at)
        .where(CrewRun.user_id == user.id)
        .order_by(desc(CrewRun.created_at))
        .limit(max(1, min(100, limit)))
        # FIX30-BACKEND: huge offset overflowed SQLite INTEGER.
        .offset(max(0, min(offset, 100_000_000)))
    )).all()
    crews = []
    for row in rows:
        try:
            worker_statuses = json.loads(row.statuses or "[]")
        except (ValueError, TypeError):
            worker_statuses = []
        if not isinstance(worker_statuses, list):
            worker_statuses = []
        crews.append({
            "id": row.id,
            "coordinator_run_id": row.coordinator_run_id,
            "repo": row.repo,
            "task": row.task,
            "status": row.status,
            "workers": [{"status": s} for s in worker_statuses],
            "synthesis_source": row.synthesis_source,
            "tokens": row.tokens,
            "cost_usd": row.cost_usd,
            "token_budget": row.token_budget,
            "cost_budget_usd": row.cost_budget_usd,
            "decomposition": row.decomposition,
            "keep_worktrees": row.keep_worktrees,
            "partial": row.partial,
            "partial_reason": row.partial_reason,
            "error": row.error,
            "created_at": (row.created_at.isoformat()
                           if row.created_at else None),
            "updated_at": (row.updated_at.isoformat()
                           if row.updated_at else None),
        })
    return {"crews": crews}


@router.get("/crew/runs/{crew_id}")
async def get_crew_run(crew_id: str, request: Request = None,
                       user=Depends(get_current_user)):
    """One crew: coordinator, workers with worktrees, merge, budget."""
    # P44-PERF: the Runs tab polls a running crew's detail every 5 s;
    # the payload carries every worker's result + captured diff, and
    # between worker transitions it does not change. Revalidate by
    # ETag (P40 pattern): unchanged answers 304/0 B and the tab keeps
    # its render (review-note drafts and focus untouched).
    # FIX45-D: fingerprint from light columns first — the old path
    # hauled workers_json + synthesis whole, parsed the workers,
    # re-serialised and hashed on every tick to earn the 304
    # (424 KB payload in the bench: ~15 ms, 1.2 MB peak, per
    # unchanged poll). Every writer bumps updated_at; length +
    # head/tail of each heavy column ride along. A changed poll
    # serves to_dict() whole, byte-identical.
    etag = None
    if request is not None:
        async with AsyncSessionLocal() as db:
            light = (await db.execute(select(
                CrewRun.id, CrewRun.coordinator_run_id, CrewRun.repo,
                CrewRun.task, CrewRun.status,
                CrewRun.synthesis_source, CrewRun.tokens,
                CrewRun.cost_usd, CrewRun.token_budget,
                CrewRun.cost_budget_usd, CrewRun.decomposition,
                CrewRun.keep_worktrees, CrewRun.partial,
                CrewRun.partial_reason, CrewRun.error,
                CrewRun.created_at, CrewRun.updated_at,
                func.length(func.coalesce(CrewRun.workers_json, "")),
                func.substr(CrewRun.workers_json, 1, 128),
                func.substr(CrewRun.workers_json, -128),
                func.length(func.coalesce(CrewRun.synthesis, "")),
                func.substr(CrewRun.synthesis, 1, 128),
                func.substr(CrewRun.synthesis, -128)).where(
                CrewRun.id == crew_id,
                CrewRun.user_id == user.id))).one_or_none()
        if light is None:
            raise HTTPException(status_code=404, detail="Crew not found")
        etag = light_fingerprint_etag(light)
        unchanged = not_modified(request, etag)
        if unchanged is not None:
            return unchanged
    crew = await _crew_or_404(crew_id, user.id)
    return conditional_json(request, crew.to_dict(), etag=etag)


# ---------------------------------------------------------------------------
# Worker diff + review notes
# ---------------------------------------------------------------------------

@router.get("/crew/runs/{crew_id}/workers/{worker_id}/diff")
async def get_worker_diff(crew_id: str, worker_id: str,
                          user=Depends(get_current_user)):
    """The worker's change set: file list + unified diff vs HEAD.

    Live from the worktree while it exists; the diff captured at merge
    time after cleanup. The diff is what review notes anchor on.
    """
    crew = await _crew_or_404(crew_id, user.id)
    worker = _worker_or_404(crew, worker_id)
    diff, live = _worker_diff_text(crew, worker)
    return {"crew_id": crew_id, "worker_id": worker_id,
            "worktree": worker.get("worktree") or {},
            "status": worker.get("status"),
            "files": diff.get("files") or [],
            "diff": diff.get("diff") or "",
            "truncated": bool(diff.get("truncated")),
            "live": live}


def _pat_crew_rerun_guard(request, payload) -> None:
    """P51B16-E: review notes are an ordinary write, but
    rerun=true spawns a follow-up worker run in the worktree
    (execution restart — the crew-run start and the monitor
    restart are already session-only for a PAT). A PAT may
    leave notes for the owner; it may not re-run the worker."""
    from backend.account_security import request_is_pat  # noqa: PLC0415

    if request_is_pat(request) and getattr(payload, "rerun", False):
        raise HTTPException(
            status_code=403,
            detail="An API token cannot re-run a crew worker — "
                   "save the review notes for the owner to "
                   "re-run.")


@router.post("/crew/runs/{crew_id}/review-notes")
async def add_review_notes(crew_id: str, payload: ReviewNotesIn,  # noqa: PLR0912, PLR0915 — claim/validate/reserve/rerun in one route
                           request: Request,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Line-anchored review notes on a worker's diff (D-P316-9).

    Each note is validated against the worker's diff: kept only when
    its exact file+line is a new-file line in the diff; anything else
    is rejected (listed, not silently stored). Kept notes are stored
    on the worker record. With ``rerun=true`` a follow-up worker run
    is spawned in the SAME worktree with the kept notes as its
    instruction, and the synthesis is regenerated — the worktree must
    still exist (409 when it was cleaned up).

    P33-AUTO-AGENT: with an idempotency key the intent is claimed
    BEFORE the notes are appended, so a double-click, a
    lost-response retry, or a concurrent replay returns the
    original outcome (``deduplicated: true``) instead of appending
    the notes and re-running the worker a second time. The outcome
    is recorded on the worker (``review_reruns``) before the rerun
    starts, so even a replay mid-rerun answers truthfully. A
    budget refusal now saves nothing and releases the claim —
    previously the notes were already appended, so the retry
    appended them again.
    """
    _pat_crew_rerun_guard(request, payload)
    crew = await _crew_or_404(crew_id, user.id)
    worker = _worker_or_404(crew, worker_id=payload.worker_id)
    diff, _live = _worker_diff_text(crew, worker)
    comments = [ReviewComment(file=n.file, line=n.line, comment=n.comment,
                              author="reviewer") for n in payload.notes]
    verdict = annotate_diff(diff.get("diff") or "", comments)
    kept = verdict["kept"]
    claim = None
    if payload.idempotency_key:
        try:
            claim, is_new = await claim_run_idempotency(
                user.id,
                f"crew-review:{crew_id}:{payload.worker_id}",
                payload.idempotency_key, resource_id=crew_id)
        except RuntimeError as exc:
            raise HTTPException(status_code=503,
                                detail=str(exc)) from exc
        if not is_new:
            fresh = await _crew_or_404(crew_id, user.id)
            target = _worker_or_404(fresh, payload.worker_id)
            marker = next(
                (m for m in target.get("review_reruns") or []
                 if m.get("claim_id") == claim["id"]), {})
            return {
                "crew": fresh.to_dict(),
                "kept": marker.get("kept") or [],
                "rejected": marker.get("rejected") or [],
                "reran": bool(marker.get("reran")),
                "rerun_tokens": int(marker.get("rerun_tokens") or 0),
                "rerun_cost_usd": float(
                    marker.get("rerun_cost_usd") or 0.0),
                "deduplicated": True,
                "detail": (marker.get("detail") or
                           "These review notes already landed, so "
                           "they were not added or run again."),
            }
    claim_id = claim["id"] if claim else None
    # Reserve BEFORE saving anything when a rerun will spend, so a
    # refusal leaves no half-applied notes behind.
    reservation_ids: list[str] = []
    model_id = None
    caps: list[int] = []
    if payload.rerun and kept:
        coordinator = await db.get(AgentRun, crew.coordinator_run_id)
        model_id = (coordinator.model if coordinator is not None
                    else None)
        if not model_id:
            try:
                model_id = await _resolve_model_id(None, db, user.id)
            except HTTPException:
                await release_run_idempotency(claim_id)
                raise
        caps = [c for c in (crew.token_budget,
                            await tightest_token_cap(db, user.id)) if c > 0]
        # P30-AUTO-AGENT: a worker rerun spends the model like a
        # crew start — it previously had no budget gate at all.
        _estimate = worst_case_estimate(
            crew.task + "\n" + "\n".join(
                str(n.get("comment") or "") for n in kept),
            steps=DEFAULT_MAX_ITERATIONS, model_id=model_id)
        _verdict = await reserve_budget(
            user.id, "global", None,
            estimated_tokens=_estimate["estimated_tokens"],
            estimated_cost_usd=_estimate["estimated_cost_usd"])
        if not _verdict.allowed:
            await release_run_idempotency(claim_id)
            raise HTTPException(status_code=409, detail=_verdict.reason)
        reservation_ids = _verdict.reservation_ids
    now = datetime.now(UTC).isoformat()
    workers = crew.workers()
    target = next((w for w in workers if w.get("id") == worker["id"]), worker)
    notes = target.setdefault("review_notes", [])
    for note in kept:
        notes.append({**note, "ts": now})
    marker = {"claim_id": claim_id, "kept": kept,
              "rejected": verdict["rejected"], "reran": False,
              "rerun_tokens": 0, "rerun_cost_usd": 0.0, "ts": now}
    if claim_id:
        target.setdefault("review_reruns", []).append(marker)
    await save_workers(crew_id, workers)
    reran = False
    rerun_tokens = 0
    rerun_cost = 0.0
    if payload.rerun and kept:
        rerun = None
        try:
            rerun = await rerun_worker_with_notes(
                crew_id=crew_id, worker_id=worker["id"], notes=kept,
                model_id=model_id, db=db, user_id=user.id,
                per_worker_max_tokens=min(caps) if caps else 0)
        except CrewError as exc:
            # Notes landed, rerun refused: complete the claim so a
            # replay returns this outcome instead of re-appending.
            marker["detail"] = str(exc)
            if claim_id:
                fresh_workers = (await _crew_or_404(
                    crew_id, user.id)).workers()
                for entry in fresh_workers:
                    for saved in entry.get("review_reruns") or []:
                        if saved.get("claim_id") == claim_id:
                            saved["detail"] = str(exc)
                await save_workers(crew_id, fresh_workers)
            await complete_run_idempotency(
                claim_id, "failed", resource_id=crew_id,
                outcome="error", detail=str(exc))
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception as exc:
            await complete_run_idempotency(
                claim_id, "failed", resource_id=crew_id,
                outcome="error", detail=str(exc))
            raise
        finally:
            # P31-AUTO-AGENT: every exit settles (see crew start).
            await settle_budget_reservations(
                reservation_ids,
                int((rerun or {}).get("tokens") or 0),
                float((rerun or {}).get("cost_usd") or 0.0))
        reran = True
        rerun_tokens = int(rerun.get("tokens") or 0)
        rerun_cost = float(rerun.get("cost_usd") or 0.0)
        if claim_id:
            # The rerun rewrote the worker list; stamp the outcome
            # onto the marker in the fresh record for replays.
            fresh_workers = (await _crew_or_404(
                crew_id, user.id)).workers()
            for entry in fresh_workers:
                for saved in entry.get("review_reruns") or []:
                    if saved.get("claim_id") == claim_id:
                        saved.update({"reran": True,
                                      "rerun_tokens": rerun_tokens,
                                      "rerun_cost_usd": rerun_cost})
            await save_workers(crew_id, fresh_workers)
    await complete_run_idempotency(
        claim_id, "done", resource_id=crew_id,
        outcome="reran" if reran else "notes")
    fresh = await _crew_or_404(crew_id, user.id)
    return {"crew": fresh.to_dict(), "kept": kept,
            "rejected": verdict["rejected"], "reran": reran,
            "rerun_tokens": rerun_tokens, "rerun_cost_usd": rerun_cost,
            "deduplicated": False}


# ---------------------------------------------------------------------------
# Cancel
# ---------------------------------------------------------------------------

@router.post("/crew/runs/{crew_id}/cancel")
async def cancel_crew_run(crew_id: str,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Stop a running crew: no further workers spawn.

    The engine checks the flag before each spawn and after each
    worker; workers already running finish, pending ones are marked
    skipped, and the crew closes as ``cancelled`` with its worktrees
    cleaned up per policy. A finished crew cannot be cancelled (409).
    """
    # P38-STRESS: one conditional UPDATE (running -> cancelling).
    # The old code mutated the detached row from another session
    # and committed this one, so the cancel never persisted.
    won, status = await cancel_crew(db, crew_id, user.id)
    if status is None:
        raise HTTPException(status_code=404, detail="Crew not found")
    if not won:
        raise HTTPException(
            status_code=409,
            detail=f"Crew is {status}; only a running crew can be cancelled")
    return {"ok": True, "id": crew_id, "status": "cancelling"}


# Re-export for api.py's side-effect import (keeps the names importable).
__all__ = [
    "decompose_crew_task", "start_crew_run", "list_crew_runs",
    "get_crew_run", "get_worker_diff", "add_review_notes",
    "cancel_crew_run",
]
