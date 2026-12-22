"""api_routes/eval_depth_routes.py — P8-EVAL-2 eval/model depth endpoints.

Temperature fitting on a suite's labelled results, per-skill CI gate,
user-supplied corpus import into an unapproved suite, visual-vs-text
fixture benchmark, generated-preview template gallery, and the
trained-model/LoRA registry. Owner-scoped; no training, no live
benchmark claims, no model calls in this module.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..eval_depth import (
    ADAPTER_KINDS,
    ADAPTER_STATUSES,
    TrainedModel,
    fit_temperature,
    image_templates,
    parse_external_corpus,
    render_template,
    skill_ci_gate,
    trained_model_out,
    visual_benchmark,
)
from ..eval_suites import EvalSuite, EvalSuiteCase, EvalSuiteResult, EvalSuiteRun
from .common import router


class TemperatureIn(BaseModel):
    samples: list[dict[str, Any]] = Field(default_factory=list, max_length=5000)


class SkillGateIn(BaseModel):
    skill_id: str = Field(min_length=1, max_length=120)
    suite_id: str = Field(default="", max_length=12)
    min_pass_rate: float = Field(default=0.8, ge=0, le=1)
    min_cases: int = Field(default=1, ge=1, le=200)


class CorpusIn(BaseModel):
    format: str = Field(min_length=1, max_length=20)
    name: str = Field(default="", max_length=120)
    content: str = Field(min_length=1, max_length=2_000_000)


class VisualBenchIn(BaseModel):
    k: int = Field(default=3, ge=1, le=10)
    fixtures: dict[str, Any] | None = None


class RenderTemplateIn(BaseModel):
    subject: str = Field(default="", max_length=200)


class TrainedModelIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(default="lora", max_length=16)
    base_model: str = Field(default="", max_length=200)
    artifact_ref: str = Field(default="", max_length=500)
    version: str = Field(default="1", max_length=40)
    serving_model_id: str = Field(default="", max_length=200)
    benchmark_suite_id: str = Field(default="", max_length=12)
    notes: str = Field(default="", max_length=4000)


class TrainedModelPatchIn(BaseModel):
    status: str | None = Field(default=None, max_length=16)
    serving_model_id: str | None = Field(default=None, max_length=200)
    benchmark_suite_id: str | None = Field(default=None, max_length=12)
    notes: str | None = Field(default=None, max_length=4000)


async def _owned_suite(db: AsyncSession, suite_id: str, user_id: str) -> EvalSuite:
    suite = await db.get(EvalSuite, suite_id)
    if suite is None or suite.user_id != user_id:
        raise HTTPException(status_code=404, detail="Evaluation suite not found.")
    return suite


# ------------------------------------------------------- temperature fitting

def _summary_pass_rate(summary_json: str | None) -> float | None:
    """Latest run pass rate; corrupt summary shape degrades to None
    (P9-STRESS), never AttributeError."""
    try:
        summary = json.loads(summary_json or "{}")
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(summary, dict):
        return None
    overall = summary.get("overall")
    if not isinstance(overall, dict):
        return None
    rate = overall.get("pass_rate")
    return float(rate) if isinstance(rate, (int, float)) \
        and not isinstance(rate, bool) else None


@router.post("/eval-suites/{suite_id}/temperature-fit")
async def temperature_fit(suite_id: str, payload: TemperatureIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    suite = await _owned_suite(db, suite_id, user.id)
    samples = payload.samples
    source = "supplied samples"
    if not samples:
        rows = list((await db.execute(
            select(EvalSuiteResult).where(
                EvalSuiteResult.suite_id == suite.id,
                EvalSuiteResult.user_id == user.id,
                EvalSuiteResult.human_label.is_not(None))
            .order_by(desc(EvalSuiteResult.created_at)).limit(5000)
        )).scalars().all())
        samples = [{"confidence": float(r.score),
                    "correct": r.human_label == "pass"} for r in rows]
        source = "human-labelled results in this suite"
    try:
        report = fit_temperature(samples)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"suite_id": suite.id, "source": source, **report}


# ------------------------------------------------------------- skill CI gate

@router.post("/eval-depth/skill-gate")
async def skill_gate(payload: SkillGateIn, db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    from ..skills.registry import default_runtime_tools, get_registry
    from ..skills.scan import scan_skill_dir

    skill = get_registry().skills.get(payload.skill_id)
    if skill is None:
        raise HTTPException(status_code=404, detail="Skill not found.")
    findings: list[dict] = []
    if skill.source_dir is not None:
        try:
            findings = scan_skill_dir(skill.source_dir).get("findings", [])
        except Exception:  # noqa: BLE001 — scan failure is a finding, not a pass
            findings = [{"severity": "high", "pattern": "scan-failed",
                         "file": "", "message": "Security scan could not run."}]
    suite_info = None
    if payload.suite_id:
        suite = await _owned_suite(db, payload.suite_id, user.id)
        case_count = int((await db.execute(
            select(func.count()).select_from(EvalSuiteCase)
            .where(EvalSuiteCase.suite_id == suite.id))).scalar() or 0)
        latest = (await db.execute(
            select(EvalSuiteRun).where(EvalSuiteRun.suite_id == suite.id,
                                       EvalSuiteRun.user_id == user.id)
            .order_by(desc(EvalSuiteRun.created_at)).limit(1)
        )).scalars().first()
        pass_rate = (_summary_pass_rate(latest.summary_json)
                     if latest is not None else None)
        suite_info = {"id": suite.id, "name": suite.name,
                      "approved": bool(suite.approved),
                      "case_count": case_count,
                      "latest_pass_rate": pass_rate}
    verdict = skill_ci_gate(
        {"id": skill.id, "description": skill.description,
         "prompt_template": skill.prompt_template,
         "allowed_tools": list(skill.allowed_tools or [])},
        security_findings=findings, runtime_tools=default_runtime_tools(),
        suite=suite_info, min_pass_rate=payload.min_pass_rate,
        min_cases=payload.min_cases)
    return {**verdict, "suite": suite_info,
            "security_findings": findings[:50]}


# ------------------------------------------------------------ corpus import

@router.post("/eval-depth/corpus/import", status_code=201)
async def import_corpus(payload: CorpusIn, db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    try:
        parsed = parse_external_corpus(payload.format, payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    suite = EvalSuite(
        user_id=user.id,
        name=(payload.name.strip() or f"{payload.format} import")[:120],
        description=(f"Imported from your {payload.format} file. "
                     "Unapproved: no model calls until you approve."),
        approved=False, improvement_mode="full")
    db.add(suite)
    await db.flush()
    for case in parsed["cases"]:
        db.add(EvalSuiteCase(
            suite_id=suite.id, user_id=user.id, prompt=case["prompt"],
            expected=case["expected"],
            scorers_json=json.dumps(case["scorers"]),
            tags_json=json.dumps(case["tags"]), source=case["source"],
            pass_threshold=case["pass_threshold"]))
    await db.commit()
    await db.refresh(suite)
    return {"suite": {"id": suite.id, "name": suite.name,
                      "approved": False, "case_count": len(parsed["cases"])},
            "format": parsed["format"], "imported": len(parsed["cases"]),
            "skipped": parsed["skipped"], "note": parsed["note"]}


# ------------------------------------------------------- visual benchmark

@router.post("/eval-depth/visual-benchmark")
async def run_visual_benchmark(payload: VisualBenchIn,
                               user=Depends(get_current_user)):
    try:
        return visual_benchmark(payload.fixtures, k=payload.k)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# --------------------------------------------------------- template gallery

@router.get("/eval-depth/image-templates")
async def list_image_templates(category: str = "", q: str = "",
                               user=Depends(get_current_user)):
    return image_templates(category=category, query=q)


@router.post("/eval-depth/image-templates/{template_id}/render")
async def render_image_template(template_id: str, payload: RenderTemplateIn,
                                user=Depends(get_current_user)):
    try:
        return render_template(template_id, payload.subject)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ------------------------------------------------- trained-model registry

@router.post("/eval-depth/trained-models/train")
async def train_trained_model(user=Depends(get_current_user)):
    raise HTTPException(
        status_code=422,
        detail=("Sangam does not run GPU training. Train the adapter in "
                "your own tool, then register the artifact here to "
                "version, benchmark, activate, and roll it back."))


@router.post("/eval-depth/trained-models", status_code=201)
async def register_trained_model(payload: TrainedModelIn,
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    if payload.kind not in ADAPTER_KINDS:
        raise HTTPException(status_code=422,
                            detail="That adapter type is not supported. "
                            "Choose a real adapter type.")  # P51B61-B plain words
    if payload.benchmark_suite_id:
        await _owned_suite(db, payload.benchmark_suite_id, user.id)
    row = TrainedModel(
        user_id=user.id, name=payload.name.strip(), kind=payload.kind,
        base_model=payload.base_model.strip(),
        artifact_ref=payload.artifact_ref.strip(),
        version=payload.version.strip() or "1", status="registered",
        serving_model_id=payload.serving_model_id.strip(),
        benchmark_suite_id=payload.benchmark_suite_id,
        notes=payload.notes)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"model": trained_model_out(row),
            "note": ("Registered only — this does not train or serve the "
                     "model. Point serving_model_id at the model id your "
                     "local engine exposes to use it through Sangam.")}


@router.get("/eval-depth/trained-models")
async def list_trained_models(db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    rows = list((await db.execute(
        select(TrainedModel).where(TrainedModel.user_id == user.id)
        .order_by(desc(TrainedModel.created_at)).limit(200)
    )).scalars().all())
    return {"models": [trained_model_out(r) for r in rows]}


async def _owned_model(db: AsyncSession, model_id: str,
                       user_id: str) -> TrainedModel:
    row = await db.get(TrainedModel, model_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(status_code=404, detail="Trained model not found.")
    return row


@router.patch("/eval-depth/trained-models/{model_id}")
async def patch_trained_model(model_id: str, payload: TrainedModelPatchIn,
                              request: Request,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    # FIX27-SEC: activating a version or repointing its serving
    # model is serving-state authority (the activate route is
    # session-only for a PAT); notes/benchmark edits stay
    # ordinary admin-lite.
    if payload.status == "active" \
            or payload.serving_model_id is not None:
        from ..account_security import request_is_pat

        if request_is_pat(request):
            raise HTTPException(
                status_code=403,
                detail="An API token cannot activate a trained "
                       "model or change its serving model — the "
                       "owner must do that in a signed-in session.")
    row = await _owned_model(db, model_id, user.id)
    if payload.status is not None:
        if payload.status not in ADAPTER_STATUSES:
            raise HTTPException(
                status_code=422,
                detail="That adapter status is not supported. "
                       "Choose a real adapter status.")  # P51B61-B
        if payload.status == "active":
            # P40-STRESS: PATCH could mint a second active version of
            # the same name (activate retired siblings, patch did
            # not) — serving then had two "active" rows. Retire
            # siblings in the same transaction.
            await db.execute(
                update(TrainedModel)
                .where(TrainedModel.user_id == user.id,
                       TrainedModel.name == row.name,
                       TrainedModel.id != row.id)
                .values(status="retired")
                .execution_options(synchronize_session=False))
        row.status = payload.status
    if payload.serving_model_id is not None:
        row.serving_model_id = payload.serving_model_id.strip()
    if payload.benchmark_suite_id is not None:
        if payload.benchmark_suite_id:
            await _owned_suite(db, payload.benchmark_suite_id, user.id)
        row.benchmark_suite_id = payload.benchmark_suite_id
    if payload.notes is not None:
        row.notes = payload.notes
    await db.commit()
    await db.refresh(row)
    return {"model": trained_model_out(row)}


@router.post("/eval-depth/trained-models/{model_id}/activate")
async def activate_trained_model(model_id: str,
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    """Activate this version; other versions of the same name retire.

    Activating an older version is the rollback path.
    """
    row = await _owned_model(db, model_id, user.id)
    # P40-STRESS: retire-others + activate-target as conditional
    # UPDATEs in one transaction. The ORM read-modify-write let two
    # concurrent activations interleave field writes; now the
    # database serialises the pair and exactly one version of a
    # name is active afterwards (the last activation wins whole).
    await db.execute(
        update(TrainedModel)
        .where(TrainedModel.user_id == user.id,
               TrainedModel.name == row.name,
               TrainedModel.id != row.id)
        .values(status="retired")
        .execution_options(synchronize_session=False))
    await db.execute(
        update(TrainedModel)
        .where(TrainedModel.id == row.id,
               TrainedModel.user_id == user.id)
        .values(status="active")
        .execution_options(synchronize_session=False))
    await db.commit()
    await db.refresh(row)
    return {"model": trained_model_out(row),
            "note": "Activation is registry state; serving still happens "
                    "through the engine behind serving_model_id."}


@router.delete("/eval-depth/trained-models/{model_id}")
async def delete_trained_model(model_id: str,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    row = await _owned_model(db, model_id, user.id)
    await db.delete(row)
    await db.commit()
    return {"deleted": model_id}


@router.get("/eval-depth/serving")
async def serving_view(db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    rows = list((await db.execute(
        select(TrainedModel).where(TrainedModel.user_id == user.id,
                                   TrainedModel.status == "active")
        .order_by(TrainedModel.name).limit(200)
    )).scalars().all())
    return {
        "trained": [{"name": r.name, "version": r.version, "kind": r.kind,
                     "serving_model_id": r.serving_model_id,
                     "benchmark_suite_id": r.benchmark_suite_id}
                    for r in rows],
        "gateway": ("Trained and frontier models are reached through the "
                    "same one-key Sangam gateway (/v1/chat/completions) "
                    "once the serving engine exposes the model id; "
                    "registration alone does not serve anything."),
    }
