"""api_routes/eval_suites_routes.py — P8-EVAL-1 eval core endpoints.

Suites/runs/judges/gates/calibration/proposals under /eval-suites/*.
Owner-scoped throughout (another user's id is a 404). Model calls
happen only on an approved suite with an explicit run request; the
judge and model-drafted proposals need their own egress confirmation.
"""
from __future__ import annotations

import json
import time
from typing import Any

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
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


class RunIn(BaseModel):
    models: list[str] = Field(min_length=1, max_length=4)
    variant_label: str = Field(default="", max_length=80)
    system_override: str = Field(default="", max_length=8000)
    judge_model: str = Field(default="", max_length=200)
    confirm_judge_egress: bool = False
    max_tokens: int = Field(default=500, gt=0, le=8000)


class OfflineIn(BaseModel):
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


class DraftIn(BaseModel):
    prompt_id: str = Field(min_length=1, max_length=12)
    run_id: str = Field(min_length=1, max_length=12)
    model: str = Field(default="", max_length=200)
    confirm_egress: bool = False


class EvaluateIn(BaseModel):
    model: str = Field(min_length=1, max_length=200)
    judge_model: str = Field(default="", max_length=200)
    confirm_judge_egress: bool = False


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


async def _run_results(db: AsyncSession, run_id: str) -> list[EvalSuiteResult]:
    return list((await db.execute(
        select(EvalSuiteResult).where(EvalSuiteResult.run_id == run_id)
        .order_by(EvalSuiteResult.created_at, EvalSuiteResult.id)
        .limit(1000))).scalars().all())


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


async def _execute_run(db: AsyncSession, suite: EvalSuite, user_id: str, *,
                       models: list[str], variant_label: str,
                       system_override: str, judge_model: str,
                       max_tokens: int) -> EvalSuiteRun:
    cases = await _suite_cases(db, suite.id)
    if not cases:
        raise HTTPException(status_code=409, detail="Add at least one case first.")
    if len(models) * len(cases) > MAX_RUN_CALLS:
        raise HTTPException(
            status_code=422,
            detail=f"Run would make {len(models) * len(cases)} model calls; "
                   f"the cap is {MAX_RUN_CALLS}.")
    run = EvalSuiteRun(
        suite_id=suite.id, user_id=user_id, suite_version=suite.version,
        cases_hash=cases_hash([_case_dict(c) for c in cases]),
        variant_label=variant_label, system_override=system_override,
        models_json=json.dumps(models), judge_model=judge_model, kind="model")
    db.add(run)
    await db.flush()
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
            row = EvalSuiteResult(
                run_id=run.id, suite_id=suite.id, case_id=case.id,
                user_id=user_id, model=model_id, reply=reply,
                score=scored["score"], passed=bool(scored["passed"]),
                checks_json=json.dumps(scored["checks"]),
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
                            detail=f"improvement_mode must be one of {IMPROVEMENT_MODES}.")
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
    rows = list((await db.execute(
        select(EvalSuite).where(EvalSuite.user_id == user.id)
        .order_by(desc(EvalSuite.created_at)).limit(100))).scalars().all())
    counts = {}
    if rows:
        counted = (await db.execute(
            select(EvalSuiteCase.suite_id, func.count())
            .where(EvalSuiteCase.user_id == user.id)
            .group_by(EvalSuiteCase.suite_id))).all()
        counts = dict(counted)
    return {"suites": [_suite_out(s, counts.get(s.id, 0)) for s in rows]}


@router.get("/eval-suites/{suite_id}")
async def get_suite(suite_id: str, db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    cases = await _suite_cases(db, suite.id)
    runs = list((await db.execute(
        select(EvalSuiteRun).where(EvalSuiteRun.suite_id == suite.id)
        .order_by(desc(EvalSuiteRun.created_at)).limit(50))).scalars().all())
    proposals = list((await db.execute(
        select(EvalSuiteProposal).where(EvalSuiteProposal.suite_id == suite.id)
        .order_by(desc(EvalSuiteProposal.created_at)).limit(50))).scalars().all())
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
    for model in (EvalSuiteResult, EvalSuiteRun, EvalSuiteCase,
                  EvalSuiteGate, EvalSuiteProposal):
        rows = list((await db.execute(
            select(model).where(model.suite_id == suite.id))).scalars().all())
        for row in rows:
            await db.delete(row)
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
    if len(existing) + len(lines) > MAX_CASES_PER_SUITE:
        raise HTTPException(status_code=422,
                            detail=f"Import would exceed {MAX_CASES_PER_SUITE} cases.")
    added = 0
    for number, line in enumerate(lines, 1):
        try:
            raw = json.loads(line)
            cleaned = _clean_case(CaseIn(**raw))
        except (ValueError, TypeError, RecursionError) as exc:
            # P16-STRESS: a deeply nested line is a 422 naming the
            # line, not a RecursionError 500.
            await db.rollback()
            detail = exc.detail if isinstance(exc, HTTPException) else (
                "JSON is nested too deeply"
                if isinstance(exc, RecursionError) else str(exc))
            raise HTTPException(status_code=422,
                                detail=f"Line {number}: {detail}") from exc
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

@router.post("/eval-suites/{suite_id}/run", status_code=201)
async def run_suite(suite_id: str, payload: RunIn,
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
    if payload.judge_model and not payload.confirm_judge_egress:
        raise HTTPException(
            status_code=422,
            detail="A judge model receives each prompt, reply, and rubric. "
                   "Confirm that egress to use it.")
    run = await _execute_run(
        db, suite, user.id, models=models,
        variant_label=payload.variant_label.strip(),
        system_override=payload.system_override,
        judge_model=payload.judge_model.strip(),
        max_tokens=payload.max_tokens)
    results = await _run_results(db, run.id)
    return {"run": _run_out(run), "results": [_result_out(r) for r in results]}


@router.post("/eval-suites/{suite_id}/score-offline", status_code=201)
async def score_offline(suite_id: str, payload: OfflineIn,
                        db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    """Score supplied replies with no model call (benchmark/CI shape)."""
    suite = await _owned_suite(db, suite_id, user.id)
    cases = {c.id: c for c in await _suite_cases(db, suite.id)}
    run = EvalSuiteRun(
        suite_id=suite.id, user_id=user.id, suite_version=suite.version,
        cases_hash=cases_hash([_case_dict(c) for c in cases.values()]),
        variant_label=payload.variant_label, models_json=json.dumps(["offline"]),
        kind="offline")
    db.add(run)
    await db.flush()
    result_dicts = []
    for entry in payload.replies:
        case = cases.get(str(entry.get("case_id") or ""))
        if case is None:
            await db.rollback()
            raise HTTPException(status_code=422,
                                detail=f"Unknown case_id: {entry.get('case_id')!r}")
        reply = str(entry.get("reply") or "")[:_MAX_REPLY]
        scored = score_reply(reply, _loads(case.scorers_json, []),
                             case.pass_threshold)
        row = EvalSuiteResult(
            run_id=run.id, suite_id=suite.id, case_id=case.id,
            user_id=user.id, model=str(entry.get("model") or "offline")[:200],
            reply=reply, score=scored["score"], passed=bool(scored["passed"]),
            checks_json=json.dumps(scored["checks"]),
            tags_json=case.tags_json)
        db.add(row)
        result_dicts.append(_result_dict(row))
    run.summary_json = json.dumps(summarise_results(result_dicts))
    await db.commit()
    results = await _run_results(db, run.id)
    return {"run": _run_out(run), "results": [_result_out(r) for r in results]}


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
    rows = list((await db.execute(
        select(EvalSuiteResult).where(
            EvalSuiteResult.suite_id == suite.id,
            EvalSuiteResult.human_label.is_not(None))
        .limit(1000))).scalars().all())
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
    if payload.model:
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
        candidate, error = await _collect(payload.model, [
            {"role": "system", "content":
             "Rewrite the instruction to fix the listed evaluation failures. "
             "Reply with only the revised instruction text."},
            {"role": "user", "content":
             f"Current instruction:\n{prompt.body[:8000]}\n\nFailures:\n{notes}"},
        ], user.id, 2000)
        if error:
            raise HTTPException(status_code=502,
                                detail=f"Drafting model failed: {error}")
        source = "model_drafted"
    else:
        candidate = draft_from_failures(prompt.body, failures)
        source = "failure_draft"
    proposal = EvalSuiteProposal(
        suite_id=suite.id, user_id=user.id, prompt_id=prompt.id,
        title=f"Fix {len(failures)} failing case(s) in {prompt.title}",
        rationale=f"Drafted from run {run.id} failures; review before use.",
        candidate_text=candidate, prior_text=prompt.body,
        source=source, status="proposed")
    db.add(proposal)
    await db.commit()
    await db.refresh(proposal)
    return {"proposal": _proposal_out(proposal)}


@router.post("/eval-suites/{suite_id}/proposals/{proposal_id}/evaluate")
async def evaluate_proposal(suite_id: str, proposal_id: str,
                            payload: EvaluateIn,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """A/B oracle: current prompt vs candidate as system prompt, same
    pinned cases, regression gate decides. Nothing is applied here."""
    suite = await _owned_suite(db, suite_id, user.id)
    proposal = await _owned_proposal(db, suite, proposal_id)
    if proposal.status not in {"proposed", "evaluated"}:
        raise HTTPException(status_code=409,
                            detail=f"Proposal is {proposal.status}; cannot evaluate.")
    if not suite.approved:
        raise HTTPException(status_code=409,
                            detail="Approve this suite before model calls.")
    if payload.judge_model and not payload.confirm_judge_egress:
        raise HTTPException(status_code=422,
                            detail="Confirm judge egress to use a judge model.")
    prompt = await _owned_prompt(db, proposal.prompt_id, user.id)
    baseline = await _execute_run(
        db, suite, user.id, models=[payload.model.strip()],
        variant_label="proposal-baseline", system_override=prompt.body,
        judge_model=payload.judge_model.strip(), max_tokens=500)
    candidate = await _execute_run(
        db, suite, user.id, models=[payload.model.strip()],
        variant_label="proposal-candidate",
        system_override=proposal.candidate_text,
        judge_model=payload.judge_model.strip(), max_tokens=500)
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
    proposal.baseline_run_id = baseline.id
    proposal.candidate_run_id = candidate.id
    proposal.gate_verdict = detail["verdict"]
    proposal.prior_text = prompt.body
    proposal.status = "evaluated"
    db.add(EvalSuiteGate(suite_id=suite.id, user_id=user.id,
                         baseline_run_id=baseline.id,
                         candidate_run_id=candidate.id,
                         verdict=detail["verdict"],
                         detail_json=json.dumps(detail)))
    await db.commit()
    return {"proposal": _proposal_out(proposal), "gate": detail}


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
    proposal.status = "approved"
    await db.commit()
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
    proposal.status = "rejected"
    await db.commit()
    return {"proposal": _proposal_out(proposal)}


@router.post("/eval-suites/{suite_id}/proposals/{proposal_id}/apply")
async def apply_proposal(suite_id: str, proposal_id: str, payload: ApplyIn,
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
    db.add(PromptVersion(prompt_id=prompt.id, user_id=user.id, version=number,
                         title=prompt.title, body=prompt.body,
                         category=prompt.category or "general",
                         tags=prompt.tags))
    proposal.prior_text = prompt.body
    proposal.snapshot_version = number
    prompt.body = proposal.candidate_text
    proposal.status = "applied"
    await db.commit()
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
    prompt.body = proposal.prior_text
    proposal.status = "rolled_back"
    await db.commit()
    return {"proposal": _proposal_out(proposal),
            "restored_prompt_id": prompt.id}
