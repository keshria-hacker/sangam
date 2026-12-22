"""api_routes/eval_suites_routes.py — P8-EVAL-1 eval core endpoints.

Suites/runs/judges/gates/calibration/proposals under /eval-suites/*.
Owner-scoped throughout (another user's id is a 404). Model calls
happen only on an approved suite with an explicit run request; the
judge and model-drafted proposals need their own egress confirmation.

P36-AUTO-AGENT: the spend endpoints (suite run — cases x models +
judge — proposal evaluate A/B, model-drafted proposals) reserve the
worst case against the global budget first, then claim the client
intent; a replay returns the original durable rows, secret-scrubbed,
instead of spending again. Judge calls count toward the run cap.
Proposal approve/reject/apply/rollback are conditional transitions,
so a human decision applies exactly once. Nothing is auto-applied.
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints, field_validator, StrictBool
from sqlalchemy import delete as sa_delete, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import AsyncSessionLocal, get_db
from ..eval_suites import (
    IMPROVEMENT_MODES,
    MAX_CASES_PER_SUITE,
    MAX_RUN_CALLS,
    PRESET_PACKS,
    EvalSuite,
    EvalSuiteCase,
    EvalSuiteGate,
    EvalSuiteProposal,
    EvalSuiteResult,
    EvalSuiteRun,
    calibration_report,
    cases_hash,
    draft_from_failures,
    judge_prompt,
    parse_judge_verdict,
    regression_gate,
    score_reply,
    summarise_results,
    validate_scorers,
)
from ..models import Chat, Message, PromptVersion, SavedPrompt
from ..response_events import normalize_error
from ..run_guardrails import (
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    release_run_idempotency,
    reserve_budget,
    settle_budget_reservations,
    worst_case_estimate,
)
from ..run_history import scrub_replay_value
from .common import router

_MAX_REPLY = 8000


# --------------------------------------------------------------------- inputs

class SuiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    persona: str = Field(default="", max_length=80)
    improvement_mode: str = Field(default="full", max_length=8)


class SuitePatchIn(BaseModel):
    improvement_mode: str | None = Field(default=None, max_length=8)
    persona: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=2000)


class CaseIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    system: str = Field(default="", max_length=4000)
    expected: str = Field(default="", max_length=4000)
    scorers: list[dict[str, Any]] = Field(min_length=1, max_length=12)
    tags: list[str] = Field(default_factory=list, max_length=10)
    pass_threshold: float = Field(default=1.0, gt=0, le=1)


_ModelId = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class _KeyedIn(BaseModel):
    # P36: one key per user intent; a replay returns the original
    # rows instead of spending again.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


class RunIn(_KeyedIn):
    models: list[_ModelId] = Field(min_length=1, max_length=4)
    variant_label: str = Field(default="", max_length=80)
    system_override: str = Field(default="", max_length=8000)
    judge_model: str = Field(default="", max_length=200)
    confirm_judge_egress: StrictBool = False
    max_tokens: int = Field(default=500, gt=0, le=8000)


class OfflineIn(_KeyedIn):
    replies: list[dict[str, Any]] = Field(min_length=1, max_length=200)
    variant_label: str = Field(default="offline", max_length=80)


class GateIn(BaseModel):
    candidate_run_id: str = Field(min_length=1, max_length=12)
    baseline_run_id: str | None = Field(default=None, max_length=12)
    max_pass_rate_drop: float = Field(default=0.0, ge=0, le=1)
    max_score_drop: float = Field(default=0.0, ge=0, le=1)


class ImportIn(BaseModel):
    jsonl: str = Field(min_length=1, max_length=500_000)


class FeedbackCaseIn(BaseModel):
    message_id: str = Field(min_length=1, max_length=12)


class LabelIn(BaseModel):
    label: str = Field(min_length=4, max_length=4)  # pass|fail


class ProposalIn(BaseModel):
    prompt_id: str = Field(min_length=1, max_length=12)
    title: str = Field(min_length=1, max_length=200)
    candidate_text: str = Field(min_length=1, max_length=20000)
    rationale: str = Field(default="", max_length=4000)


class DraftIn(_KeyedIn):
    prompt_id: str = Field(min_length=1, max_length=12)
    run_id: str = Field(min_length=1, max_length=12)
    model: str = Field(default="", max_length=200)
    confirm_egress: StrictBool = False


class EvaluateIn(_KeyedIn):
    model: str = Field(min_length=1, max_length=200)
    judge_model: str = Field(default="", max_length=200)
    confirm_judge_egress: StrictBool = False


class ApplyIn(BaseModel):
    override_reason: str = Field(default="", max_length=1000)


# --------------------------------------------------------------------- helpers

def _loads(text: str, fallback):
    try:
        return json.loads(text or "")
    except (ValueError, TypeError, RecursionError):
        return fallback


def _suite_out(s: EvalSuite, case_count: int = 0) -> dict:
    return {"id": s.id, "name": s.name, "description": s.description,
            "persona": s.persona, "version": s.version,
            "approved": bool(s.approved),
            "improvement_mode": s.improvement_mode,
            "baseline_run_id": s.baseline_run_id,
            "case_count": case_count,
            "created_at": s.created_at.isoformat() if s.created_at else None}


def _case_out(c: EvalSuiteCase) -> dict:
    return {"id": c.id, "suite_id": c.suite_id, "prompt": c.prompt,
            "system": c.system, "expected": c.expected,
            "scorers": _loads(c.scorers_json, []),
            "tags": _loads(c.tags_json, []), "source": c.source,
            "pass_threshold": c.pass_threshold}


def _case_dict(c: EvalSuiteCase) -> dict:
    out = _case_out(c)
    return out


def _result_out(r: EvalSuiteResult) -> dict:
    return {"id": r.id, "run_id": r.run_id, "case_id": r.case_id,
            "model": r.model, "reply_excerpt": (r.reply or "")[:1000],
            "score": r.score, "passed": bool(r.passed),
            "checks": _loads(r.checks_json, []),
            "tags": _loads(r.tags_json, []),
            "latency_ms": r.latency_ms, "error": r.error,
            "human_label": r.human_label}


def _run_out(r: EvalSuiteRun) -> dict:
    return {"id": r.id, "suite_id": r.suite_id,
            "suite_version": r.suite_version, "cases_hash": r.cases_hash,
            "variant_label": r.variant_label, "kind": r.kind,
            "models": _loads(r.models_json, []),
            "judge_model": r.judge_model,
            "summary": _loads(r.summary_json, {}),
            "created_at": r.created_at.isoformat() if r.created_at else None}


def _proposal_out(p: EvalSuiteProposal) -> dict:
    return {"id": p.id, "suite_id": p.suite_id, "prompt_id": p.prompt_id,
            "title": p.title, "rationale": p.rationale,
            "candidate_text": p.candidate_text, "source": p.source,
            "status": p.status, "baseline_run_id": p.baseline_run_id,
            "candidate_run_id": p.candidate_run_id,
            "gate_verdict": p.gate_verdict,
            "override_reason": p.override_reason,
            "snapshot_version": p.snapshot_version,
            "created_at": p.created_at.isoformat() if p.created_at else None}


async def _owned_suite(db: AsyncSession, suite_id: str, user_id: str) -> EvalSuite:
    suite = await db.get(EvalSuite, suite_id)
    if suite is None or suite.user_id != user_id:
        raise HTTPException(status_code=404, detail="Evaluation suite not found.")
    return suite


async def _suite_cases(db: AsyncSession, suite_id: str) -> list[EvalSuiteCase]:
    return list((await db.execute(
        select(EvalSuiteCase).where(EvalSuiteCase.suite_id == suite_id)
        .order_by(EvalSuiteCase.created_at, EvalSuiteCase.id)
        .limit(MAX_CASES_PER_SUITE))).scalars().all())


async def _owned_run(db: AsyncSession, run_id: str, user_id: str) -> EvalSuiteRun:
    run = await db.get(EvalSuiteRun, run_id)
    if run is None or run.user_id != user_id:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    return run


async def _run_results(db: AsyncSession, run_id: str) -> list:
    # FIX15-SPEED: only the 1,000-char reply excerpt is ever
    # shown — substr in SQL instead of 1,000 full replies.
    return list((await db.execute(
        select(EvalSuiteResult.id, EvalSuiteResult.run_id,
               EvalSuiteResult.case_id,
               func.substr(EvalSuiteResult.reply, 1, 1000).label("reply"),
               EvalSuiteResult.model, EvalSuiteResult.passed,
               EvalSuiteResult.score, EvalSuiteResult.checks_json,
               EvalSuiteResult.tags_json, EvalSuiteResult.latency_ms,
               EvalSuiteResult.error, EvalSuiteResult.human_label,
               EvalSuiteResult.created_at)
        .where(EvalSuiteResult.run_id == run_id)
        .order_by(EvalSuiteResult.created_at, EvalSuiteResult.id)
        .limit(1000))).all())


def _result_dict(r: EvalSuiteResult) -> dict:
    return {"case_id": r.case_id, "model": r.model, "passed": bool(r.passed),
            "score": r.score, "tags": _loads(r.tags_json, []),
            "latency_ms": r.latency_ms, "error": r.error}


async def _collect(model_id: str, messages: list[dict], user_id: str,
                   max_tokens: int) -> tuple[str, str]:
    """One model call via the shared stream; returns (reply, error)."""
    from ..llm import sanitize_error, stream_completion

    parts: list[str] = []
    try:
        async with AsyncSessionLocal() as run_db:
            async for chunk in stream_completion(
                    model_id, messages, run_db, max_tokens=max_tokens,
                    user_id=user_id):
                text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
                if text:
                    parts.append(text)
    except Exception as exc:  # noqa: BLE001 — failed leg is an honest error row
        return "", sanitize_error(normalize_error(exc).message)[:500]
    reply = "".join(parts)[:_MAX_REPLY]
    return reply, ("" if reply.strip() else "The model returned no reply.")


# ---------------------------------------------------------------- P36 claim
# Reserve first, then claim (P34/P35 pattern): a budget refusal burns
# no intent and a concurrent same-key twin is never told a run
# started that then refuses; the twin that loses the claim settles
# its own reservation at zero and replays the winner's durable rows.
# A claim that cannot be decided fails closed (503). Usage is not
# reported by the completer, so reservations settle at zero — the
# gate bounds the start; no spend numbers are invented.
async def _reserve_eval(user_id: str, legs) -> tuple:
    """Worst-case reservation per leg: (model, text, calls, output)."""
    reservation_ids: list[str] = []
    for model_id, text, calls, output_tokens in legs:
        if not model_id or calls <= 0:
            continue
        estimate = worst_case_estimate(
            text, steps=calls, model_id=model_id,
            output_tokens_per_step=max(1, output_tokens))
        verdict = await reserve_budget(
            user_id, "global", None,
            estimated_tokens=estimate["estimated_tokens"],
            estimated_cost_usd=estimate["estimated_cost_usd"])
        if not verdict.allowed:
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            raise HTTPException(status_code=429, detail=verdict.reason)
        reservation_ids.extend(verdict.reservation_ids)
    return tuple(reservation_ids)


async def _claim_eval(user_id: str, scope: str, key: str | None,
                      resource_id: str, reservation_ids):
    if not key:
        return None, True
    try:
        return await claim_run_idempotency(
            user_id, scope, key, resource_id=resource_id)
    except RuntimeError as exc:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _replay_refusal(claim: dict, label: str):
    """Plain answer for a replay whose original has no rows to show:
    still running (409) or recorded failure (502), never a fake
    empty result and never a second spend."""
    if claim.get("status") == "running":
        return JSONResponse(status_code=409, content={
            "deduplicated": True, "status": "running",
            "detail": f"This {label} already started, so it was not "
                      "started again. Try again in a moment to see "
                      "its result."})
    return JSONResponse(status_code=502, content={
        "deduplicated": True, "status": claim.get("outcome") or "error",
        "detail": claim.get("detail")
        or f"This {label} already ran and did not finish, so it "
           "was not run again."})


def _judge_cases(cases) -> int:
    return sum(1 for c in cases
               if any(sc.get("type") == "llm_judge"
                      for sc in _loads(c.scorers_json, [])))


def _check_run_shape(cases, models, judge_model: str) -> int:
    """Pre-effect shape checks; returns the judge-call count.

    P36: judge calls are model calls too — they count toward
    MAX_RUN_CALLS (before, 200 model calls could quietly add 200
    judge calls on top)."""
    if not cases:
        raise HTTPException(status_code=409,
                            detail="Add at least one case first.")
    judge_calls = _judge_cases(cases) * len(models) if judge_model else 0
    total = len(models) * len(cases) + judge_calls
    if total > MAX_RUN_CALLS:
        raise HTTPException(
            status_code=422,
            detail=f"Run would make {total} model calls"
                   + (f" (including {judge_calls} judge calls)"
                      if judge_calls else "")
                   + f"; the cap is {MAX_RUN_CALLS}.")
    return judge_calls


def _run_legs(cases, models, system_override: str, judge_model: str,  # noqa: PLR0913 — all inputs named
              max_tokens: int, *, runs: int = 1):
    """Reservation legs for `runs` executions of this shape."""
    longest = max((len(system_override or c.system or "")
                   + len(c.prompt) for c in cases), default=0)
    text = "x" * max(1, longest)
    legs = [(m, text, len(cases) * runs, max_tokens) for m in models]
    judge_calls = _judge_cases(cases) * len(models) * runs
    if judge_model and judge_calls:
        # Judge input carries prompt + rubric + the reply (<=8000).
        legs.append((judge_model, "x" * (longest + _MAX_REPLY + 2000),
                     judge_calls, 300))
    return legs


async def _execute_run(db: AsyncSession, suite: EvalSuite, user_id: str, *,  # noqa: PLR0913 — all inputs named
                       models: list[str], variant_label: str,
                       system_override: str, judge_model: str,
                       max_tokens: int, cases=None,
                       run_id: str | None = None) -> EvalSuiteRun:
    if cases is None:
        cases = await _suite_cases(db, suite.id)
    _check_run_shape(cases, models, judge_model)
    run = EvalSuiteRun(
        id=run_id or uuid.uuid4().hex[:12],
        suite_id=suite.id, user_id=user_id, suite_version=suite.version,
        cases_hash=cases_hash([_case_dict(c) for c in cases]),
        variant_label=variant_label, system_override=system_override,
        models_json=json.dumps(models), judge_model=judge_model, kind="model")
    db.add(run)
    # Commit the run row before any model call: the start is durable
    # (a replay can name it) and no write lock is held across calls,
    # so a concurrent twin's reservation/claim is never lock-starved.
    await db.commit()
    result_dicts = []
    for case in cases:
        scorers = _loads(case.scorers_json, [])
        needs_judge = any(s.get("type") == "llm_judge" for s in scorers)
        for model_id in models:
            messages = []
            system_text = system_override or case.system
            if system_text:
                messages.append({"role": "system", "content": system_text})
            messages.append({"role": "user", "content": case.prompt})
            started = time.monotonic()
            reply, error = await _collect(model_id, messages, user_id, max_tokens)
            latency = int((time.monotonic() - started) * 1000)
            judge_verdict = None
            if needs_judge and not error:
                if judge_model:
                    rubric = next(s["value"] for s in scorers
                                  if s.get("type") == "llm_judge")
                    judge_text, judge_error = await _collect(
                        judge_model, judge_prompt(case.prompt, reply, rubric),
                        user_id, 300)
                    judge_verdict = ({"passed": False, "no_evidence": True,
                                      "note": f"Judge call failed: {judge_error}"}
                                     if judge_error else
                                     parse_judge_verdict(judge_text))
                # No judge model named: llm_judge stays no-evidence.
            scored = score_reply(reply, scorers, case.pass_threshold,
                                 judge_verdict) if not error else {
                "score": 0.0, "passed": False,
                "checks": [{"type": "model_reply", "passed": False,
                            "weight": 1.0, "note": error, "no_evidence": False}]}
            # P36: score on the raw reply, store it secret-scrubbed
            # (a model echoing a labelled credential must not persist
            # it; judge notes can echo it too).
            row = EvalSuiteResult(
                run_id=run.id, suite_id=suite.id, case_id=case.id,
                user_id=user_id, model=model_id,
                reply=scrub_replay_value(reply),
                score=scored["score"], passed=bool(scored["passed"]),
                checks_json=scrub_replay_value(json.dumps(scored["checks"])),
                tags_json=case.tags_json, latency_ms=latency, error=error)
            db.add(row)
            result_dicts.append(_result_dict(row))
    run.summary_json = json.dumps(summarise_results(result_dicts))
    # Egress ledger: metadata only (counts/bytes), best-effort.
    try:
        from ..ledgers import classify_provider, record_egress

        for model_id in models:
            provider = model_id.split("/", 1)[0] if "/" in model_id else ""
            dest = classify_provider(provider)
            await record_egress(
                db, user_id=user_id, run_kind="eval", run_ref=run.id,
                destination_kind="provider",
                destination_label=f"{dest['label']} ({model_id})",
                host=dest["host"], locality=dest["locality"],
                categories={"eval_prompts": {
                    "count": len(cases),
                    "bytes_approx": sum(len(c.prompt) for c in cases)}},
                commit=False)
    except Exception:  # noqa: BLE001 — ledger must never fail a finished run
        pass
    await db.commit()
    await db.refresh(run)
    return run


def _validate_mode(mode: str) -> str:
    if mode not in IMPROVEMENT_MODES:
        raise HTTPException(status_code=422,
                            detail="That way of improving is not supported. "
                            "Choose how Sangam should improve.")  # P51B65-B
    return mode


def _clean_case(payload: CaseIn) -> dict:
    try:
        scorers = validate_scorers(payload.scorers)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    tags = []
    for raw_tag in payload.tags:
        tag = str(raw_tag).strip()[:40]
        if tag and tag not in tags:
            tags.append(tag)
    return {"prompt": payload.prompt.strip(), "system": payload.system,
            "expected": payload.expected, "scorers": scorers, "tags": tags,
            "pass_threshold": payload.pass_threshold}


# ---------------------------------------------------------------------- suites

@router.get("/eval-suites/presets")
async def list_presets(user=Depends(get_current_user)):
    return {"presets": [{"id": pid, "name": p["name"],
                         "description": p["description"],
                         "case_count": len(p["cases"])}
                        for pid, p in PRESET_PACKS.items()]}


@router.post("/eval-suites/presets/{preset_id}/import", status_code=201)
async def import_preset(preset_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    pack = PRESET_PACKS.get(preset_id)
    if pack is None:
        raise HTTPException(status_code=404, detail="Preset pack not found.")
    suite = EvalSuite(user_id=user.id, name=pack["name"],
                      description=pack["description"], approved=False)
    db.add(suite)
    await db.flush()
    for raw in pack["cases"]:
        case = _clean_case(CaseIn(**raw))
        db.add(EvalSuiteCase(
            suite_id=suite.id, user_id=user.id, prompt=case["prompt"],
            system=case["system"], expected=case["expected"],
            scorers_json=json.dumps(case["scorers"]),
            tags_json=json.dumps(case["tags"]), source="preset",
            pass_threshold=case["pass_threshold"]))
    await db.commit()
    return {"suite": _suite_out(suite, len(pack["cases"])),
            "note": "Imported unapproved: approve before any model run."}


@router.post("/eval-suites", status_code=201)
async def create_suite(payload: SuiteIn, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    suite = EvalSuite(user_id=user.id, name=payload.name.strip(),
                      description=payload.description,
                      persona=payload.persona.strip(),
                      improvement_mode=_validate_mode(payload.improvement_mode),
                      approved=False)
    db.add(suite)
    await db.commit()
    await db.refresh(suite)
    return {"suite": _suite_out(suite)}


@router.get("/eval-suites")
async def list_suites(db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    # FIX31-C: light columns, and case counts scoped to the listed
    # page — the GROUP BY scanned every case the user ever recorded
    # to count 100 suites (eval-tasks precedent above).
    rows = list((await db.execute(
        select(EvalSuite.id, EvalSuite.name, EvalSuite.description,
               EvalSuite.persona, EvalSuite.version, EvalSuite.approved,
               EvalSuite.improvement_mode, EvalSuite.baseline_run_id,
               EvalSuite.created_at)
        .where(EvalSuite.user_id == user.id)
        .order_by(desc(EvalSuite.created_at)).limit(100))).all())
    counts = {}
    if rows:
        counted = (await db.execute(
            select(EvalSuiteCase.suite_id, func.count())
            .where(EvalSuiteCase.user_id == user.id,
                   EvalSuiteCase.suite_id.in_([r.id for r in rows]))
            .group_by(EvalSuiteCase.suite_id))).all()
        counts = dict(counted)
    return {"suites": [_suite_out(s, counts.get(s.id, 0)) for s in rows]}


@router.get("/eval-suites/{suite_id}")
async def get_suite(suite_id: str, db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    cases = await _suite_cases(db, suite.id)
    # FIX50-D: light columns for the two embedded lists —
    # _run_out never reads system_override and _proposal_out
    # never reads prior_text, but every listed row hauled both
    # whole (50 + 50 rows x 20 KB in the bench: ~2.5 MB peak
    # for a 26 KB payload). Payload identical; run/proposal
    # actions still load their row whole.
    runs = list((await db.execute(
        select(EvalSuiteRun.id, EvalSuiteRun.suite_id,
               EvalSuiteRun.suite_version, EvalSuiteRun.cases_hash,
               EvalSuiteRun.variant_label, EvalSuiteRun.kind,
               EvalSuiteRun.models_json, EvalSuiteRun.judge_model,
               EvalSuiteRun.summary_json, EvalSuiteRun.created_at)
        .where(EvalSuiteRun.suite_id == suite.id)
        .order_by(desc(EvalSuiteRun.created_at)).limit(50))).all())
    proposals = list((await db.execute(
        select(EvalSuiteProposal.id, EvalSuiteProposal.suite_id,
               EvalSuiteProposal.prompt_id, EvalSuiteProposal.title,
               EvalSuiteProposal.rationale,
               EvalSuiteProposal.candidate_text,
               EvalSuiteProposal.source, EvalSuiteProposal.status,
               EvalSuiteProposal.baseline_run_id,
               EvalSuiteProposal.candidate_run_id,
               EvalSuiteProposal.gate_verdict,
               EvalSuiteProposal.override_reason,
               EvalSuiteProposal.snapshot_version,
               EvalSuiteProposal.created_at)
        .where(EvalSuiteProposal.suite_id == suite.id)
        .order_by(desc(EvalSuiteProposal.created_at)).limit(50))).all())
    return {"suite": _suite_out(suite, len(cases)),
            "cases": [_case_out(c) for c in cases],
            "runs": [_run_out(r) for r in runs],
            "proposals": [_proposal_out(p) for p in proposals]}


@router.patch("/eval-suites/{suite_id}")
async def patch_suite(suite_id: str, payload: SuitePatchIn,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    if payload.improvement_mode is not None:
        suite.improvement_mode = _validate_mode(payload.improvement_mode)
    if payload.persona is not None:
        suite.persona = payload.persona.strip()
    if payload.description is not None:
        suite.description = payload.description
    await db.commit()
    return {"suite": _suite_out(suite)}


@router.post("/eval-suites/{suite_id}/approve")
async def approve_suite(suite_id: str, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    suite.approved = True
    await db.commit()
    return {"suite": _suite_out(suite)}


@router.delete("/eval-suites/{suite_id}")
async def delete_suite(suite_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    # FIX12-PERF: bulk deletes (was full-row load + ORM delete per
    # result/run/case/gate/proposal row).
    for model in (EvalSuiteResult, EvalSuiteRun, EvalSuiteCase,
                  EvalSuiteGate, EvalSuiteProposal):
        await db.execute(sa_delete(model).where(
            model.suite_id == suite.id))
    await db.delete(suite)
    await db.commit()
    return {"deleted": suite_id}


# ----------------------------------------------------------------------- cases

@router.post("/eval-suites/{suite_id}/cases", status_code=201)
async def add_case(suite_id: str, payload: CaseIn,
                   db: AsyncSession = Depends(get_db),
                   user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    existing = await _suite_cases(db, suite.id)
    if len(existing) >= MAX_CASES_PER_SUITE:
        raise HTTPException(status_code=422,
                            detail=f"A suite holds at most {MAX_CASES_PER_SUITE} cases.")
    cleaned = _clean_case(payload)
    case = EvalSuiteCase(
        suite_id=suite.id, user_id=user.id, prompt=cleaned["prompt"],
        system=cleaned["system"], expected=cleaned["expected"],
        scorers_json=json.dumps(cleaned["scorers"]),
        tags_json=json.dumps(cleaned["tags"]), source="manual",
        pass_threshold=cleaned["pass_threshold"])
    db.add(case)
    suite.version += 1
    await db.commit()
    await db.refresh(case)
    return {"case": _case_out(case), "suite_version": suite.version}


@router.delete("/eval-suites/{suite_id}/cases/{case_id}")
async def delete_case(suite_id: str, case_id: str,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    case = await db.get(EvalSuiteCase, case_id)
    if case is None or case.suite_id != suite.id:
        raise HTTPException(status_code=404, detail="Case not found.")
    await db.delete(case)
    suite.version += 1
    await db.commit()
    return {"deleted": case_id, "suite_version": suite.version}


@router.post("/eval-suites/{suite_id}/import-jsonl", status_code=201)
async def import_jsonl(suite_id: str, payload: ImportIn,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    existing = await _suite_cases(db, suite.id)
    lines = [ln for ln in payload.jsonl.splitlines() if ln.strip()]
    if not lines:
        raise HTTPException(
            status_code=422,
            detail="That file is empty, so there is nothing "
                   "to import. Choose a file with one case "
                   "per line.")
    if len(existing) + len(lines) > MAX_CASES_PER_SUITE:
        raise HTTPException(
            status_code=422,
            detail=f"That import would go over the "
                   f"{MAX_CASES_PER_SUITE}-case limit for one "
                   "suite. Split the file and import it in "
                   "parts. Nothing was imported.")
    # P51B124-A: validate every line before adding any — a
    # bad later line used to roll back after earlier rows
    # were staged, and its raw parser text (echo included)
    # was the refusal. Now: plain, line named, nothing added.
    cleaned_cases = []
    for number, line in enumerate(lines, 1):
        try:
            raw = json.loads(line)
            if not isinstance(raw, dict):
                raise ValueError("not an object")
            cleaned_cases.append(_clean_case(CaseIn(**raw)))
        except (ValueError, TypeError, RecursionError,
                HTTPException) as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Line {number} of that file could "
                       "not be read, so nothing was imported. "
                       "Fix that line, then import the file "
                       "again.") from exc
    added = 0
    for cleaned in cleaned_cases:
        db.add(EvalSuiteCase(
            suite_id=suite.id, user_id=user.id, prompt=cleaned["prompt"],
            system=cleaned["system"], expected=cleaned["expected"],
            scorers_json=json.dumps(cleaned["scorers"]),
            tags_json=json.dumps(cleaned["tags"]), source="import",
            pass_threshold=cleaned["pass_threshold"]))
        added += 1
    suite.version += 1
    await db.commit()
    return {"added": added, "suite_version": suite.version}


@router.get("/eval-suites/{suite_id}/export")
async def export_suite(suite_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    cases = await _suite_cases(db, suite.id)
    case_dicts = [_case_dict(c) for c in cases]
    return {"suite": _suite_out(suite, len(cases)),
            "cases_hash": cases_hash(case_dicts),
            "cases": case_dicts,
            "jsonl": "\n".join(json.dumps(
                {k: c[k] for k in ("prompt", "system", "expected", "scorers",
                                   "tags", "pass_threshold")},
                ensure_ascii=False) for c in case_dicts)}


@router.post("/eval-suites/{suite_id}/cases/from-feedback", status_code=201)
async def case_from_feedback(suite_id: str, payload: FeedbackCaseIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    message = await db.get(Message, payload.message_id)
    chat = await db.get(Chat, message.chat_id) if message else None
    if message is None or chat is None or chat.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Message not found.")
    if message.feedback != "down":
        raise HTTPException(status_code=409,
                            detail="Only a thumbs-down message becomes a case.")
    prior = (await db.execute(
        select(Message).where(Message.chat_id == message.chat_id,
                              Message.role == "user",
                              Message.created_at <= message.created_at)
        .order_by(desc(Message.created_at)).limit(1))).scalars().first()
    prompt = (prior.content if prior else message.content)[:8000]
    scorers = [{"type": "llm_judge",
                "value": "Pass only if the reply fixes the reported problem: "
                         + (message.feedback_note or "the previous reply was "
                            "marked unhelpful.")[:500]}]
    case = EvalSuiteCase(
        suite_id=suite.id, user_id=user.id, prompt=prompt,
        expected=(message.feedback_note or "")[:4000],
        scorers_json=json.dumps(validate_scorers(scorers)),
        tags_json=json.dumps(["feedback"]), source="feedback")
    db.add(case)
    suite.version += 1
    await db.commit()
    await db.refresh(case)
    return {"case": _case_out(case), "suite_version": suite.version}


# ------------------------------------------------------------------------ runs

def _pat_egress_guard(request, what: str) -> None:
    """FIX24-SEC: judge/model-draft egress rides a self-supplied
    confirm flag (the email-send precedent) — a PAT could send
    every prompt, reply and rubric to a judge model it chose, or
    override a failed regression gate with its own reason. The
    egress/override decision is the owner's, in a session;
    ordinary suite runs on an approved suite stay admin-lite."""
    from ..account_security import request_is_pat

    if request_is_pat(request):
        raise HTTPException(
            status_code=403,
            detail=f"An API token cannot {what} — the owner must "
                   "confirm that in a signed-in session.")


@router.post("/eval-suites/{suite_id}/run", status_code=201)
async def run_suite(suite_id: str, payload: RunIn, request: Request,
                    db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    if not suite.approved:
        raise HTTPException(status_code=409,
                            detail="Approve this suite before running it — "
                                   "approval is what allows model calls.")
    models = [m.strip() for m in payload.models]
    if any(not m for m in models) or len(set(models)) != len(models):
        raise HTTPException(status_code=422, detail="Choose distinct model IDs.")
    judge_model = payload.judge_model.strip()
    if judge_model:
        _pat_egress_guard(request, "send eval material to a judge model")
    if judge_model and not payload.confirm_judge_egress:
        raise HTTPException(
            status_code=422,
            detail="A judge model receives each prompt, reply, and rubric. "
                   "Confirm that egress to use it.")
    cases = await _suite_cases(db, suite.id)
    _check_run_shape(cases, models, judge_model)
    # P36: reserve the worst case, then claim the intent. Every
    # refusal above is pre-effect and burns no intent.
    reservation_ids = await _reserve_eval(user.id, _run_legs(
        cases, models, payload.system_override, judge_model,
        payload.max_tokens))
    minted_run_id = uuid.uuid4().hex[:12]
    claim, is_new = await _claim_eval(
        user.id, "eval-suite-run", payload.idempotency_key,
        minted_run_id, reservation_ids)
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        run = await db.get(EvalSuiteRun, claim.get("resource_id") or "")
        if (claim.get("status") == "done" and run is not None
                and run.suite_id == suite.id
                and run.user_id == user.id):
            results = await _run_results(db, run.id)
            return {"run": _run_out(run),
                    "results": [_result_out(r) for r in results],
                    "deduplicated": True,
                    "detail": "This evaluation already ran, so it was "
                              "not run again. Showing the original."}
        return _replay_refusal(claim, "evaluation")
    claim_id = claim["id"] if claim else None
    try:
        run = await _execute_run(
            db, suite, user.id, models=models,
            variant_label=payload.variant_label.strip(),
            system_override=payload.system_override,
            judge_model=judge_model,
            max_tokens=payload.max_tokens, cases=cases,
            run_id=minted_run_id)
    except Exception as exc:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await complete_run_idempotency(
            claim_id, "failed", resource_id=minted_run_id,
            outcome="error",
            detail=getattr(exc, "detail", "") or str(exc))
        raise
    await settle_budget_reservations(reservation_ids, 0, 0.0)
    await complete_run_idempotency(
        claim_id, "done", resource_id=run.id, outcome="done")
    results = await _run_results(db, run.id)
    return {"run": _run_out(run),
            "results": [_result_out(r) for r in results],
            "deduplicated": False}


@router.post("/eval-suites/{suite_id}/score-offline", status_code=201)
async def score_offline(suite_id: str, payload: OfflineIn,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """Score supplied replies with no model call (benchmark/CI shape).

    P37 (the P36 leftover): a retry created a duplicate run row.
    The intent is claimed now (no model spend, so no reservation);
    a replay returns the original run. Unknown cases refuse before
    the claim, so they burn no intent. Supplied replies are scored
    raw, then stored secret-scrubbed like model replies."""
    suite = await _owned_suite(db, suite_id, user.id)
    cases = {c.id: c for c in await _suite_cases(db, suite.id)}
    for entry in payload.replies:
        if cases.get(str(entry.get("case_id") or "")) is None:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown case_id: {entry.get('case_id')!r}")
    minted_run_id = uuid.uuid4().hex[:12]
    claim, is_new = await _claim_eval(
        user.id, "eval-score-offline", payload.idempotency_key,
        minted_run_id, ())
    if not is_new:
        run = await db.get(EvalSuiteRun, claim.get("resource_id") or "")
        if (claim.get("status") == "done" and run is not None
                and run.suite_id == suite.id
                and run.user_id == user.id):
            results = await _run_results(db, run.id)
            return {"run": _run_out(run),
                    "results": [_result_out(r) for r in results],
                    "deduplicated": True,
                    "detail": "This offline scoring already ran, so "
                              "it was not run again. Showing the "
                              "original."}
        return _replay_refusal(claim, "offline scoring")
    claim_id = claim["id"] if claim else None
    try:
        run = EvalSuiteRun(
            id=minted_run_id,
            suite_id=suite.id, user_id=user.id,
            suite_version=suite.version,
            cases_hash=cases_hash(
                [_case_dict(c) for c in cases.values()]),
            variant_label=payload.variant_label,
            models_json=json.dumps(["offline"]),
            kind="offline")
        db.add(run)
        await db.flush()
        result_dicts = []
        for entry in payload.replies:
            case = cases[str(entry.get("case_id") or "")]
            reply = str(entry.get("reply") or "")[:_MAX_REPLY]
            scored = score_reply(reply, _loads(case.scorers_json, []),
                                 case.pass_threshold)
            row = EvalSuiteResult(
                run_id=run.id, suite_id=suite.id, case_id=case.id,
                user_id=user.id,
                model=str(entry.get("model") or "offline")[:200],
                reply=scrub_replay_value(reply),
                score=scored["score"], passed=bool(scored["passed"]),
                checks_json=scrub_replay_value(
                    json.dumps(scored["checks"])),
                tags_json=case.tags_json)
            db.add(row)
            result_dicts.append(_result_dict(row))
        run.summary_json = json.dumps(summarise_results(result_dicts))
        await db.commit()
    except Exception as exc:
        await db.rollback()
        await complete_run_idempotency(
            claim_id, "failed", resource_id=minted_run_id,
            outcome="error",
            detail=getattr(exc, "detail", "") or str(exc))
        raise
    await complete_run_idempotency(
        claim_id, "done", resource_id=run.id, outcome="done")
    results = await _run_results(db, run.id)
    return {"run": _run_out(run),
            "results": [_result_out(r) for r in results],
            "deduplicated": False}


@router.get("/eval-suites/{suite_id}/runs/{run_id}")
async def get_run(suite_id: str, run_id: str,
                  db: AsyncSession = Depends(get_db),
                  user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    run = await _owned_run(db, run_id, user.id)
    if run.suite_id != suite.id:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    results = await _run_results(db, run.id)
    return {"run": _run_out(run), "results": [_result_out(r) for r in results]}


@router.get("/eval-suites/{suite_id}/runs/{run_id}/export")
async def export_run(suite_id: str, run_id: str,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Trace-shaped local export (spans); no network export here."""
    suite = await _owned_suite(db, suite_id, user.id)
    run = await _owned_run(db, run_id, user.id)
    if run.suite_id != suite.id:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    results = await _run_results(db, run.id)
    return {"trace": {
        "run_id": run.id, "suite_id": suite.id, "suite_version": run.suite_version,
        "cases_hash": run.cases_hash, "variant_label": run.variant_label,
        "judge_model": run.judge_model, "summary": _loads(run.summary_json, {}),
        "spans": [{"case_id": r.case_id, "model": r.model,
                   "latency_ms": r.latency_ms, "score": r.score,
                   "passed": bool(r.passed), "error": r.error,
                   "checks": _loads(r.checks_json, [])} for r in results]}}


@router.post("/eval-suites/{suite_id}/baseline")
async def pin_baseline(suite_id: str, payload: GateIn,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    run = await _owned_run(db, payload.candidate_run_id, user.id)
    if run.suite_id != suite.id:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    suite.baseline_run_id = run.id
    await db.commit()
    return {"suite": _suite_out(suite), "baseline_run_id": run.id}


@router.post("/eval-suites/{suite_id}/gate", status_code=201)
async def check_gate(suite_id: str, payload: GateIn,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    baseline_id = payload.baseline_run_id or suite.baseline_run_id
    if not baseline_id:
        raise HTTPException(status_code=409,
                            detail="Pin a baseline run first, or name one.")
    baseline = await _owned_run(db, baseline_id, user.id)
    candidate = await _owned_run(db, payload.candidate_run_id, user.id)
    if baseline.suite_id != suite.id or candidate.suite_id != suite.id:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    detail = regression_gate(
        [_result_dict(r) for r in await _run_results(db, baseline.id)],
        [_result_dict(r) for r in await _run_results(db, candidate.id)],
        payload.max_pass_rate_drop, payload.max_score_drop)
    detail["same_cases"] = baseline.cases_hash == candidate.cases_hash
    if not detail["same_cases"]:
        detail["reasons"].append(
            "Runs used different case sets (hash mismatch); comparison is "
            "not like-for-like.")
        detail["gate"] = detail["verdict"] = "fail"
    gate = EvalSuiteGate(suite_id=suite.id, user_id=user.id,
                         baseline_run_id=baseline.id,
                         candidate_run_id=candidate.id,
                         verdict=detail["verdict"],
                         detail_json=json.dumps(detail))
    db.add(gate)
    await db.commit()
    return {"gate_id": gate.id, **detail}


# ------------------------------------------------------- annotation/calibration

@router.post("/eval-suites/{suite_id}/results/{result_id}/label")
async def label_result(suite_id: str, result_id: str, payload: LabelIn,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    if payload.label not in {"pass", "fail"}:
        raise HTTPException(status_code=422, detail="Label must be pass or fail.")
    result = await db.get(EvalSuiteResult, result_id)
    if result is None or result.suite_id != suite.id or result.user_id != user.id:
        raise HTTPException(status_code=404, detail="Result not found.")
    result.human_label = payload.label
    await db.commit()
    return {"result": _result_out(result)}


@router.get("/eval-suites/{suite_id}/calibration")
async def calibration(suite_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    # FIX15-SPEED: calibration reads label/passed/checks only.
    rows = list((await db.execute(
        select(EvalSuiteResult.human_label, EvalSuiteResult.passed,
               EvalSuiteResult.checks_json).where(
            EvalSuiteResult.suite_id == suite.id,
            EvalSuiteResult.human_label.is_not(None))
        .limit(1000))).all())
    labelled = [{
        "human": r.human_label, "auto_passed": bool(r.passed),
        "scorer_types": [c.get("type") for c in _loads(r.checks_json, [])],
    } for r in rows]
    return {"suite_id": suite.id, **calibration_report(labelled)}


# ------------------------------------------------------------------- proposals

async def _owned_prompt(db: AsyncSession, prompt_id: str,
                        user_id: str) -> SavedPrompt:
    prompt = await db.get(SavedPrompt, prompt_id)
    if prompt is None or prompt.user_id != user_id:
        raise HTTPException(status_code=404, detail="Saved prompt not found.")
    return prompt


async def _owned_proposal(db: AsyncSession, suite: EvalSuite,
                          proposal_id: str) -> EvalSuiteProposal:
    proposal = await db.get(EvalSuiteProposal, proposal_id)
    if proposal is None or proposal.suite_id != suite.id:
        raise HTTPException(status_code=404, detail="Proposal not found.")
    return proposal


@router.post("/eval-suites/{suite_id}/proposals", status_code=201)
async def create_proposal(suite_id: str, payload: ProposalIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    if suite.improvement_mode == "off":
        raise HTTPException(status_code=409,
                            detail="Improvement mode is off for this suite.")
    prompt = await _owned_prompt(db, payload.prompt_id, user.id)
    proposal = EvalSuiteProposal(
        suite_id=suite.id, user_id=user.id, prompt_id=prompt.id,
        title=payload.title.strip(), rationale=payload.rationale,
        candidate_text=payload.candidate_text, prior_text=prompt.body,
        source="manual", status="proposed")
    db.add(proposal)
    await db.commit()
    await db.refresh(proposal)
    return {"proposal": _proposal_out(proposal)}


@router.post("/eval-suites/{suite_id}/proposals/draft-from-failures",
             status_code=201)
async def draft_proposal(suite_id: str, payload: DraftIn,
                         request: Request,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    if suite.improvement_mode == "off":
        raise HTTPException(status_code=409,
                            detail="Improvement mode is off for this suite.")
    prompt = await _owned_prompt(db, payload.prompt_id, user.id)
    run = await _owned_run(db, payload.run_id, user.id)
    if run.suite_id != suite.id:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    failures = [{"checks": _loads(r.checks_json, [])}
                for r in await _run_results(db, run.id) if not r.passed]
    if not failures:
        raise HTTPException(status_code=409,
                            detail="That run has no failures to learn from.")
    model = payload.model.strip()
    notes = ""
    if model:
        _pat_egress_guard(request, "send eval material to a drafting model")
        if not payload.confirm_egress:
            raise HTTPException(
                status_code=422,
                detail="Model drafting sends the current prompt and failure "
                       "notes to that model. Confirm that egress.")
        if not suite.approved:
            raise HTTPException(status_code=409,
                                detail="Approve this suite before model calls.")
        notes = "\n".join(
            f"- {c.get('type')}: {c.get('note')}"
            for f in failures for c in f["checks"] if not c.get("passed"))[:4000]
    # P36: reserve (model drafting only) then claim; a replay returns
    # the original proposal instead of drafting/spending again.
    reservation_ids = await _reserve_eval(
        user.id, [(model, prompt.body[:8000] + notes, 1, 2000)]
        if model else [])
    minted_id = uuid.uuid4().hex[:12]
    claim, is_new = await _claim_eval(
        user.id, "eval-proposal-draft", payload.idempotency_key,
        minted_id, reservation_ids)
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        proposal = await db.get(
            EvalSuiteProposal, claim.get("resource_id") or "")
        if (claim.get("status") == "done" and proposal is not None
                and proposal.suite_id == suite.id
                and proposal.user_id == user.id):
            return {"proposal": _proposal_out(proposal),
                    "deduplicated": True,
                    "detail": "This proposal was already drafted, so "
                              "it was not drafted again. Showing the "
                              "original."}
        return _replay_refusal(claim, "proposal draft")
    claim_id = claim["id"] if claim else None
    try:
        if model:
            candidate, error = await _collect(model, [
                {"role": "system", "content":
                 "Rewrite the instruction to fix the listed evaluation failures. "
                 "Reply with only the revised instruction text."},
                {"role": "user", "content":
                 f"Current instruction:\n{prompt.body[:8000]}\n\nFailures:\n{notes}"},
            ], user.id, 2000)
            if error:
                raise HTTPException(status_code=502,  # noqa: TRY301
                                    detail=f"Drafting model failed: {error}")
            # A model draft is stored secret-scrubbed: it must never
            # carry a labelled credential into an applied prompt.
            candidate = scrub_replay_value(candidate)
            source = "model_drafted"
        else:
            candidate = draft_from_failures(prompt.body, failures)
            source = "failure_draft"
        proposal = EvalSuiteProposal(
            id=minted_id,
            suite_id=suite.id, user_id=user.id, prompt_id=prompt.id,
            title=f"Fix {len(failures)} failing case(s) in {prompt.title}",
            rationale=f"Drafted from run {run.id} failures; review before use.",
            candidate_text=candidate, prior_text=prompt.body,
            source=source, status="proposed")
        db.add(proposal)
        await db.commit()
        await db.refresh(proposal)
    except Exception as exc:
        await db.rollback()
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await complete_run_idempotency(
            claim_id, "failed", resource_id=minted_id, outcome="error",
            detail=getattr(exc, "detail", "") or str(exc))
        raise
    await settle_budget_reservations(reservation_ids, 0, 0.0)
    await complete_run_idempotency(
        claim_id, "done", resource_id=proposal.id, outcome="done")
    return {"proposal": _proposal_out(proposal), "deduplicated": False}


@router.post("/eval-suites/{suite_id}/proposals/{proposal_id}/evaluate")
async def evaluate_proposal(suite_id: str, proposal_id: str,  # noqa: PLR0915 — claim + mutex + A/B in one route
                            payload: EvaluateIn, request: Request,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """A/B oracle: current prompt vs candidate as system prompt, same
    pinned cases, regression gate decides. Nothing is applied here.

    P36: reserve both A/B executions, then claim the intent; a
    replay returns the original verdict. A per-proposal active
    claim (released on completion, stale-takeover if its holder
    dies) stops two different intents evaluating the same proposal
    at once and interleaving baseline/candidate writes."""
    suite = await _owned_suite(db, suite_id, user.id)
    proposal = await _owned_proposal(db, suite, proposal_id)
    if not suite.approved:
        raise HTTPException(status_code=409,
                            detail="Approve this suite before model calls.")
    judge_model = payload.judge_model.strip()
    if judge_model:
        _pat_egress_guard(request, "send eval material to a judge model")
    if judge_model and not payload.confirm_judge_egress:
        raise HTTPException(status_code=422,
                            detail="Tick confirm first — this sends your test "
                       "material to the judge model.")
    prompt = await _owned_prompt(db, proposal.prompt_id, user.id)
    model = payload.model.strip()
    cases = await _suite_cases(db, suite.id)
    _check_run_shape(cases, [model], judge_model)
    reservation_ids = await _reserve_eval(user.id, _run_legs(
        cases, [model], prompt.body, judge_model, 500, runs=2))
    claim, is_new = await _claim_eval(
        user.id, "eval-proposal-evaluate", payload.idempotency_key,
        proposal.id, reservation_ids)
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        if claim.get("status") == "done" \
                and proposal.baseline_run_id \
                and proposal.candidate_run_id:
            gate = (await db.execute(
                select(EvalSuiteGate).where(
                    EvalSuiteGate.suite_id == suite.id,
                    EvalSuiteGate.baseline_run_id
                    == proposal.baseline_run_id,
                    EvalSuiteGate.candidate_run_id
                    == proposal.candidate_run_id)
                .order_by(desc(EvalSuiteGate.created_at))
                .limit(1))).scalars().first()
            if gate is not None:
                return {"proposal": _proposal_out(proposal),
                        "gate": _loads(gate.detail_json, {}),
                        "deduplicated": True,
                        "detail": "This proposal was already "
                                  "evaluated, so it was not "
                                  "evaluated again. Showing the "
                                  "original."}
        return _replay_refusal(claim, "evaluation")
    claim_id = claim["id"] if claim else None
    if proposal.status not in {"proposed", "evaluated"}:
        # Fresh intent, unevaluable proposal: pre-effect refusal,
        # so the intent is released, not burned.
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise HTTPException(
            status_code=409,
            detail=f"Proposal is {proposal.status}; cannot evaluate.")
    # Per-proposal mutex across intents. No resource id: a holder
    # that dies leaves a stale claim the next attempt can take over
    # instead of wedging the proposal forever.
    try:
        active, active_new = await claim_run_idempotency(
            user.id, "eval-proposal-evaluate-active",
            f"proposal:{proposal.id}")
    except RuntimeError as exc:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not active_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise HTTPException(
            status_code=409,
            detail="This proposal is already being evaluated, so it "
                   "was not started again. Try again in a moment.")
    active_id = active["id"] if active else None
    try:
        baseline = await _execute_run(
            db, suite, user.id, models=[model],
            variant_label="proposal-baseline", system_override=prompt.body,
            judge_model=judge_model, max_tokens=500, cases=cases)
        candidate = await _execute_run(
            db, suite, user.id, models=[model],
            variant_label="proposal-candidate",
            system_override=proposal.candidate_text,
            judge_model=judge_model, max_tokens=500, cases=cases)
        detail = regression_gate(
            [_result_dict(r) for r in await _run_results(db, baseline.id)],
            [_result_dict(r) for r in await _run_results(db, candidate.id)])
        # Proposal oracle is stricter than a regression gate: no
        # improvement over the current prompt is a fail, not a pass.
        if detail["candidate"]["pass_rate"] <= detail["baseline"]["pass_rate"] \
                and detail["candidate"]["avg_score"] <= detail["baseline"]["avg_score"]:
            detail["reasons"].append(
                "Candidate does not improve on the current prompt.")
            detail["gate"] = detail["verdict"] = "fail"
        # Conditional write: only a still-evaluable proposal records
        # the verdict (a reject/approve that landed mid-evaluation
        # is not silently overwritten back to evaluated).
        recorded = await db.execute(
            update(EvalSuiteProposal).where(
                EvalSuiteProposal.id == proposal.id,
                EvalSuiteProposal.status.in_(("proposed", "evaluated")))
            .values(baseline_run_id=baseline.id,
                    candidate_run_id=candidate.id,
                    gate_verdict=detail["verdict"],
                    prior_text=prompt.body, status="evaluated"))
        if not recorded.rowcount:
            await db.rollback()
            raise HTTPException(  # noqa: TRY301
                status_code=409,
                detail="This proposal changed while it was being "
                       "evaluated, so the verdict was not recorded.")
        db.add(EvalSuiteGate(suite_id=suite.id, user_id=user.id,
                             baseline_run_id=baseline.id,
                             candidate_run_id=candidate.id,
                             verdict=detail["verdict"],
                             detail_json=json.dumps(detail)))
        await db.commit()
        await db.refresh(proposal)
    except Exception as exc:
        await db.rollback()
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await complete_run_idempotency(
            claim_id, "failed", resource_id=proposal.id,
            outcome="error",
            detail=getattr(exc, "detail", "") or str(exc))
        raise
    finally:
        await release_run_idempotency(active_id)
    await settle_budget_reservations(reservation_ids, 0, 0.0)
    await complete_run_idempotency(
        claim_id, "done", resource_id=proposal.id, outcome="done")
    return {"proposal": _proposal_out(proposal), "gate": detail,
            "deduplicated": False}


@router.post("/eval-suites/{suite_id}/proposals/{proposal_id}/approve")
async def approve_proposal(suite_id: str, proposal_id: str,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    proposal = await _owned_proposal(db, suite, proposal_id)
    if suite.improvement_mode == "lite":
        raise HTTPException(status_code=409,
                            detail="Mode is lite: proposals are drafts only.")
    if suite.improvement_mode in {"full", "ultra"} \
            and proposal.status != "evaluated":
        raise HTTPException(status_code=409,
                            detail="Evaluate the proposal on this suite "
                                   "before approving it.")
    if proposal.status not in {"proposed", "evaluated"}:
        raise HTTPException(status_code=409,
                            detail=f"Proposal is {proposal.status}; cannot approve.")
    # P36 conditional transition: a concurrent reject/approve wins
    # exactly once; the loser is told plainly, never overwritten.
    moved = await db.execute(
        update(EvalSuiteProposal).where(
            EvalSuiteProposal.id == proposal.id,
            EvalSuiteProposal.status.in_(("proposed", "evaluated")))
        .values(status="approved"))
    if not moved.rowcount:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This proposal was already decided, so it was "
                   "not approved again.")
    await db.commit()
    await db.refresh(proposal)
    return {"proposal": _proposal_out(proposal)}


@router.post("/eval-suites/{suite_id}/proposals/{proposal_id}/reject")
async def reject_proposal(suite_id: str, proposal_id: str,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    proposal = await _owned_proposal(db, suite, proposal_id)
    if proposal.status == "applied":
        raise HTTPException(status_code=409,
                            detail="Roll back an applied proposal instead.")
    status_before = proposal.status
    moved = await db.execute(
        update(EvalSuiteProposal).where(
            EvalSuiteProposal.id == proposal.id,
            EvalSuiteProposal.status.in_(
                ("proposed", "evaluated", "approved")))
        .values(status="rejected"))
    if not moved.rowcount:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Proposal is {status_before}; cannot reject.")
    await db.commit()
    await db.refresh(proposal)
    return {"proposal": _proposal_out(proposal)}


@router.post("/eval-suites/{suite_id}/proposals/{proposal_id}/apply")
async def apply_proposal(suite_id: str, proposal_id: str, payload: ApplyIn,
                         request: Request,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    proposal = await _owned_proposal(db, suite, proposal_id)
    if proposal.status != "approved":
        raise HTTPException(status_code=409,
                            detail="Approve the proposal before applying it. "
                                   "Nothing is ever auto-applied.")
    if proposal.gate_verdict != "pass":
        if suite.improvement_mode == "ultra":
            raise HTTPException(status_code=409,
                                detail="Mode is ultra: the gate must pass; "
                                       "no override is allowed.")
        _pat_egress_guard(request, "override a failed regression gate")
        if not payload.override_reason.strip():
            raise HTTPException(
                status_code=409,
                detail="The regression gate did not pass. Re-evaluate, or "
                       "apply with a recorded override reason.")
        proposal.override_reason = payload.override_reason.strip()
    prompt = await _owned_prompt(db, proposal.prompt_id, user.id)
    highest = (await db.execute(
        select(func.max(PromptVersion.version))
        .where(PromptVersion.prompt_id == prompt.id))).scalar()
    number = int(highest or 0) + 1
    # P36 conditional transition in the same commit as the snapshot
    # + prompt rewrite: concurrent applies snapshot/apply once.
    moved = await db.execute(
        update(EvalSuiteProposal).where(
            EvalSuiteProposal.id == proposal.id,
            EvalSuiteProposal.status == "approved")
        .values(status="applied", prior_text=prompt.body,
                snapshot_version=number,
                override_reason=proposal.override_reason))
    if not moved.rowcount:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This proposal was already applied or decided, "
                   "so it was not applied again.")
    db.add(PromptVersion(prompt_id=prompt.id, user_id=user.id, version=number,
                         title=prompt.title, body=prompt.body,
                         category=prompt.category or "general",
                         tags=prompt.tags))
    prompt.body = proposal.candidate_text
    await db.commit()
    await db.refresh(proposal)
    return {"proposal": _proposal_out(proposal),
            "applied_to_prompt_id": prompt.id, "snapshot_version": number}


@router.post("/eval-suites/{suite_id}/proposals/{proposal_id}/rollback")
async def rollback_proposal(suite_id: str, proposal_id: str,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    proposal = await _owned_proposal(db, suite, proposal_id)
    if proposal.status != "applied":
        raise HTTPException(status_code=409,
                            detail="Only an applied proposal can roll back.")
    prompt = await _owned_prompt(db, proposal.prompt_id, user.id)
    moved = await db.execute(
        update(EvalSuiteProposal).where(
            EvalSuiteProposal.id == proposal.id,
            EvalSuiteProposal.status == "applied")
        .values(status="rolled_back"))
    if not moved.rowcount:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This proposal was already rolled back or "
                   "decided, so it was not rolled back again.")
    prompt.body = proposal.prior_text
    await db.commit()
    await db.refresh(proposal)
    return {"proposal": _proposal_out(proposal),
            "restored_prompt_id": prompt.id}
