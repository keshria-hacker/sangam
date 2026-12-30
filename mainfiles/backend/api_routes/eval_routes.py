"""
api_routes/eval_routes.py — user-approved evaluation tasks (SG-0718, D-EVAL-9).

A task is a prompt (+ optional verbatim ``expected_contains``) the user
writes. Creating it does NOT approve spending provider calls on it:
tasks start ``approved=False`` and only run after an explicit approve.
Each run scores every model's reply deterministically
(``eval_scoring.score_eval_reply``) and stores one ``EvalResult`` row
per model; ``GET /evals/results`` aggregates per-model pass rate and
average score so routing can be checked against measured behaviour.

All endpoints are owner-scoped: another user's task id returns 404,
never a leak of its existence. Live-model quality is never claimed
from these scores — they are deterministic checks over replies.

P36-AUTO-AGENT: a run reserves the worst case per model leg against
the global budget, then claims the client intent; a replay returns
the original stored results (secret-scrubbed) instead of spending
every leg again.
"""
from __future__ import annotations

import json
import uuid
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import AsyncSessionLocal, get_db
from ..eval_scoring import score_eval_reply
from ..models import EvalResult, EvalTask
from ..response_events import normalize_error
from ..run_guardrails import (
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    reserve_budget,
    settle_budget_reservations,
    worst_case_estimate,
)
from ..run_history import scrub_replay_value
from .common import router

_MAX_REPLY_CHARS = 8000


class EvalTaskIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=8000)
    expected_contains: str | None = Field(default=None, min_length=1, max_length=500)

    @field_validator("name", "prompt", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value


class EvalRunIn(BaseModel):
    models: list[Annotated[str, StringConstraints(
        min_length=1, max_length=200)]] = Field(min_length=1, max_length=4)
    max_tokens: int = Field(default=500, gt=0, le=128_000)
    # P36: one key per user intent; a replay returns the original
    # results instead of spending every leg again.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)

    @field_validator("models")
    @classmethod
    def require_distinct_models(cls, models: list[str]) -> list[str]:
        if any(not model or model != model.strip() for model in models) or len(set(models)) != len(models):
            raise ValueError("Choose distinct model IDs.")
        return models


def _task_out(task, result_count: int = 0, *, light: bool = False) -> dict:
    out = {
        "id": task.id,
        "name": task.name,
        "approved": bool(task.approved),
        "result_count": result_count,
        "created_at": task.created_at.isoformat() if task.created_at else None,
    }
    if not light:
        out["prompt"] = task.prompt
        out["expected_contains"] = task.expected_contains
    return out


async def _get_owned_task(db: AsyncSession, task_id: str, user_id: str) -> EvalTask:
    task = await db.get(EvalTask, task_id)
    if task is None or task.user_id != user_id:
        raise HTTPException(status_code=404, detail="Evaluation task not found.")
    return task


@router.post("/evals/tasks", status_code=201)
async def create_eval_task(
    payload: EvalTaskIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Create an evaluation task. It starts UNAPPROVED (D-EVAL-9)."""
    task = EvalTask(
        user_id=user.id,
        name=payload.name,
        prompt=payload.prompt,
        expected_contains=payload.expected_contains,
        approved=False,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return {"task": _task_out(task)}


@router.get("/evals/tasks")
async def list_eval_tasks(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """List the signed-in user's evaluation tasks (newest first)."""
    # FIX40-D: light list — the screen shows name/approved/run
    # count and never the prompt (8,000 chars) or expected text,
    # but every row hauled and shipped both whole (200 tasks =
    # 1.73 MB in the bench). Omitted, not emptied; create/approve
    # responses still return them whole.
    # FIX31-C: light columns, and the result counts are scoped to
    # the listed page — the GROUP BY scanned every result the user
    # ever recorded (20,000 rows in the bench) to count 200 tasks.
    rows = (await db.execute(
        select(EvalTask.id, EvalTask.name, EvalTask.approved,
               EvalTask.created_at)
        .where(EvalTask.user_id == user.id)
        .order_by(desc(EvalTask.created_at))
        .limit(200)
    )).all()
    counts = {}
    if rows:
        counted = (await db.execute(
            select(EvalResult.task_id, func.count())
            .where(EvalResult.user_id == user.id,
                   EvalResult.task_id.in_([r.id for r in rows]))
            .group_by(EvalResult.task_id)
        )).all()
        counts = dict(counted)
    return {"tasks": [_task_out(t, counts.get(t.id, 0), light=True)
                      for t in rows]}


@router.post("/evals/tasks/{task_id}/approve")
async def approve_eval_task(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Approve a task for model runs (the user-approved gate, D-EVAL-9)."""
    task = await _get_owned_task(db, task_id, user.id)
    task.approved = True
    await db.commit()
    return {"task": _task_out(task)}


@router.post("/evals/tasks/{task_id}/run")
async def run_eval_task(  # noqa: PLR0915 — claim + legs in one route
    task_id: str,
    payload: EvalRunIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Run an APPROVED task against each model and store scored results."""
    from ..llm import sanitize_error, stream_completion

    task = await _get_owned_task(db, task_id, user.id)
    if not task.approved:
        raise HTTPException(
            status_code=409,
            detail="Approve this evaluation task before running it.",
        )
    # P36: reserve the worst case per leg, then claim the intent
    # (a budget refusal burns no intent). Result ids are minted up
    # front and named on the claim, so a replay returns exactly the
    # original rows.
    reservation_ids: list[str] = []
    for model_id in payload.models:
        estimate = worst_case_estimate(
            task.prompt, steps=1, model_id=model_id,
            output_tokens_per_step=max(1, payload.max_tokens))
        verdict = await reserve_budget(
            user.id, "global", None,
            estimated_tokens=estimate["estimated_tokens"],
            estimated_cost_usd=estimate["estimated_cost_usd"])
        if not verdict.allowed:
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            raise HTTPException(status_code=429, detail=verdict.reason)
        reservation_ids.extend(verdict.reservation_ids)
    result_ids = [uuid.uuid4().hex[:12] for _ in payload.models]
    claim = None
    if payload.idempotency_key:
        try:
            claim, is_new = await claim_run_idempotency(
                user.id, "eval-task-run", payload.idempotency_key,
                resource_id=",".join(result_ids))
        except RuntimeError as exc:
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            raise HTTPException(status_code=503,
                                detail=str(exc)) from exc
        if not is_new:
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            stored_ids = (claim.get("resource_id") or "").split(",")
            rows = [await db.get(EvalResult, rid) for rid in stored_ids]
            if (claim.get("status") == "done" and rows
                    and all(r is not None and r.task_id == task.id
                            and r.user_id == user.id for r in rows)):
                return {"task_id": task.id,
                        "results": [_result_out(r) | {
                            "reply_excerpt": (r.reply or "")[:1000],
                            "error": None} for r in rows],
                        "deduplicated": True,
                        "detail": "This evaluation already ran, so "
                                  "it was not run again. Showing "
                                  "the original."}
            if claim.get("status") == "running":
                return JSONResponse(status_code=409, content={
                    "deduplicated": True, "status": "running",
                    "detail": "This evaluation already started, so "
                              "it was not started again. Try again "
                              "in a moment to see its result."})
            return JSONResponse(status_code=502, content={
                "deduplicated": True,
                "status": claim.get("outcome") or "error",
                "detail": claim.get("detail")
                or "This evaluation already ran and did not "
                   "finish, so it was not run again."})
    claim_id = claim["id"] if claim else None

    async def _run_one(model_id: str, result_id: str) -> dict:
        parts: list[str] = []
        error: str | None = None
        try:
            async with AsyncSessionLocal() as run_db:
                async for chunk in stream_completion(
                    model_id, [{"role": "user", "content": task.prompt}], run_db,
                    max_tokens=payload.max_tokens,
                    user_id=user.id,
                ):
                    text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
                    if text:
                        parts.append(text)
        except Exception as exc:  # noqa: BLE001 — a failed leg stores an error row
            error = sanitize_error(normalize_error(exc).message)[:500]
        reply = "".join(parts)[:_MAX_REPLY_CHARS]
        if error is None and not reply.strip():
            error = "The model returned no reply."
        scored = score_eval_reply(reply, task.expected_contains) if error is None else {
            "score": 0.0, "passed": False,
            "checks": [{"check": "model_reply", "passed": False, "note": error}],
        }
        # Score on the raw reply; store it secret-scrubbed. No flush
        # per leg: no write lock is held across model calls.
        result = EvalResult(
            id=result_id,
            task_id=task.id,
            user_id=user.id,
            model=model_id,
            score=scored["score"],
            passed=bool(scored["passed"]),
            reply=scrub_replay_value(reply),
            checks_json=scrub_replay_value(json.dumps(scored["checks"])),
        )
        db.add(result)
        return {
            "model": model_id,
            "score": scored["score"],
            "passed": bool(scored["passed"]),
            "checks": json.loads(scrub_replay_value(
                json.dumps(scored["checks"]))),
            "reply_excerpt": scrub_replay_value(reply)[:1000],
            "error": error,
        }

    try:
        results = []
        for model_id, result_id in zip(
                payload.models, result_ids, strict=True):
            results.append(await _run_one(model_id, result_id))
        await db.commit()
    except Exception as exc:
        await db.rollback()
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await complete_run_idempotency(
            claim_id, "failed", resource_id=",".join(result_ids),
            outcome="error",
            detail=getattr(exc, "detail", "") or str(exc))
        raise
    await settle_budget_reservations(reservation_ids, 0, 0.0)
    await complete_run_idempotency(
        claim_id, "done", resource_id=",".join(result_ids),
        outcome="done")
    return {"task_id": task.id, "results": results,
            "deduplicated": False}


@router.get("/evals/tasks/{task_id}/results")
async def task_eval_results(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Scored runs for one task (newest first)."""
    task = await _get_owned_task(db, task_id, user.id)
    # FIX15-SPEED: only the 1,000-char excerpt is ever shown —
    # substr in SQL instead of hauling every full reply (200 rows).
    rows = (
        await db.execute(
            select(EvalResult.id, EvalResult.task_id, EvalResult.model,
                   EvalResult.score, EvalResult.passed,
                   EvalResult.checks_json,
                   func.substr(EvalResult.reply, 1, 1000).label("reply"),
                   EvalResult.created_at)
            .where(EvalResult.task_id == task.id, EvalResult.user_id == user.id)
            .order_by(desc(EvalResult.created_at))
            .limit(200)
        )
    ).all()
    return {"task_id": task.id, "results": [_result_out(r) for r in rows]}


def _result_out(row: EvalResult) -> dict:
    try:
        checks = json.loads(row.checks_json or "[]")
    except (ValueError, TypeError, RecursionError):
        checks = []
    return {
        "id": row.id,
        "task_id": row.task_id,
        "model": row.model,
        "score": row.score,
        "passed": bool(row.passed),
        "checks": checks,
        "reply_excerpt": (row.reply or "")[:1000],
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.get("/evals/results")
async def eval_results_summary(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Per-model pass rate / average score over all the user's eval runs."""
    rows = (
        await db.execute(
            select(EvalResult.id, EvalResult.task_id, EvalResult.model,
                   EvalResult.score, EvalResult.passed,
                   EvalResult.checks_json,
                   func.substr(EvalResult.reply, 1, 1000).label("reply"),
                   EvalResult.created_at)
            .where(EvalResult.user_id == user.id)
            .order_by(desc(EvalResult.created_at))
            .limit(500)
        )
    ).all()
    per_model: dict[str, dict] = {}
    for row in rows:
        agg = per_model.setdefault(row.model, {"runs": 0, "passes": 0, "score_sum": 0.0})
        agg["runs"] += 1
        agg["passes"] += 1 if row.passed else 0
        agg["score_sum"] += float(row.score or 0.0)
    by_model = [
        {
            "model": model,
            "runs": agg["runs"],
            "pass_rate": round(agg["passes"] / agg["runs"], 3) if agg["runs"] else 0,
            "avg_score": round(agg["score_sum"] / agg["runs"], 3) if agg["runs"] else 0,
        }
        for model, agg in sorted(per_model.items(), key=lambda kv: (-kv[1]["runs"], kv[0]))
    ]
    return {"by_model": by_model, "total_runs": len(rows), "results": [_result_out(r) for r in rows]}
