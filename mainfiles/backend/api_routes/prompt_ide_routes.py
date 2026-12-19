"""
api_routes/prompt_ide_routes.py — prompt workbench + LLMOps annotations (P3-32).

Dify ADAPT (idea-level only; Dify Open Source License is Apache-2.0
with additional conditions — no code reuse).

Gap verified by reading code first (D-P332-1): ``/api/compare`` already
runs one prompt against 2-4 models side by side, and ``saved_prompts``
already stores prompts. What was missing — and what this module adds —
is the workbench around it:

1. Prompt versioning on the EXISTING ``saved_prompts`` store
   (POST/GET /prompts/{id}/versions): saving a new version snapshots
   the current bytes first, so old versions stay readable byte-identical.
   No second prompt store.
2. Saved comparison records (POST/GET /prompt-ide/runs): a workbench
   run executes through the EXISTING compare seam
   (``compare_routes.compare_models`` — the same function the
   /api/compare endpoint serves, not a second compare engine) and the
   result is persisted with a stable id the user can reopen.
3. LLMOps annotations (POST/GET /prompt-ide/annotations,
   GET /prompt-ide/dataset): thumbs-up/down + note on run outputs,
   per-account, feeding a filterable good/bad/unrated trace dataset.
   No external observability hooks.

Token counts: the compare seam reports ``elapsed_s`` but no provider
usage, so per-leg tokens are an ESTIMATE (≈ chars/4 over prompt +
output) and are always labelled as such (``tokens_est`` +
``tokens_est_note``); nothing here presents an estimate as a
provider-reported count.
"""
from __future__ import annotations

import json
from datetime import datetime

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..models import Chat, Message, PromptVersion, RunAnnotation, WorkbenchRun
from .common import router
from .compare_routes import CompareIn, compare_models
from .prompts_routes import (
    MAX_PROMPT_BODY,
    MAX_PROMPT_CATEGORY,
    MAX_PROMPT_TITLE,
    _clean_tags,
    _get_owned,
    _out,
    _tags_out,
)

MAX_NOTE = 2000
MAX_WORKBENCH_MODELS = 3
TOKENS_EST_NOTE = "Estimated ≈ chars/4 over prompt + output; the compare seam reports no provider usage."


def _estimate_tokens(prompt: str, output: str) -> int:
    """Rough token estimate (chars/4); 0 for an empty/failed leg."""
    if not output:
        return 0
    return max(1, (len(prompt) + len(output)) // 4)


def _version_out(row: PromptVersion) -> dict:
    return {
        "id": row.id,
        "prompt_id": row.prompt_id,
        "version": int(row.version),
        "title": row.title,
        "body": row.body,
        "category": row.category or "general",
        "tags": _tags_out(row),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _run_out(run: WorkbenchRun) -> dict:
    try:
        models = json.loads(run.models_json) if run.models_json else []
    except (ValueError, TypeError, RecursionError):
        models = []
    try:
        results = json.loads(run.results_json) if run.results_json else []
    except (ValueError, TypeError, RecursionError):
        results = []
    return {
        "id": run.id,
        "prompt_id": run.prompt_id,
        "prompt": run.prompt_text,
        "models": models,
        "results": results,
        "tokens_est_note": TOKENS_EST_NOTE,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


def _annotation_out(row: RunAnnotation) -> dict:
    return {
        "id": row.id,
        "target_type": row.target_type,
        "target_id": row.target_id,
        "model": row.model or "",
        "rating": int(row.rating),
        "note": row.note or "",
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def _get_owned_run(run_id: str, user_id: str, db: AsyncSession) -> WorkbenchRun:
    run = await db.get(WorkbenchRun, run_id)
    if not run or run.user_id != user_id:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


async def _check_annotation_target(target_type: str, target_id: str, user_id: str,
                                  db: AsyncSession) -> None:
    """404 unless the annotated thing exists and belongs to the caller.

    Nothing is stored for a nonexistent / foreign target: the check
    runs before any insert, so a 404 leaves no annotation row behind.
    """
    if target_type == "workbench_run":
        await _get_owned_run(target_id, user_id, db)
    elif target_type == "chat_turn":
        message = await db.get(Message, target_id)
        if not message:
            raise HTTPException(status_code=404, detail="Run not found")
        chat = await db.get(Chat, message.chat_id)
        if not chat or chat.owner_id != user_id:
            raise HTTPException(status_code=404, detail="Run not found")
    else:
        raise HTTPException(status_code=422, detail="Unknown annotation target")


# ---------------------------------------------------------------------------
# Prompt versions (on the existing saved_prompts store)
# ---------------------------------------------------------------------------


class VersionIn(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_PROMPT_TITLE)
    body: str = Field(min_length=1, max_length=MAX_PROMPT_BODY)
    category: str | None = Field(default=None, max_length=MAX_PROMPT_CATEGORY)
    tags: list[str] | None = None


@router.post("/prompts/{prompt_id}/versions", status_code=201)
async def create_prompt_version(prompt_id: str, payload: VersionIn,
                                db: AsyncSession = Depends(get_db),
                                current_user=Depends(get_current_user)):
    """Save a new version of a prompt.

    Snapshots the CURRENT saved-prompt bytes as the next version
    number first, then updates the prompt to the new body — so the
    version just created holds the exact bytes the prompt had before
    this save, and the prompt itself is always the latest version.
    """
    prompt = await _get_owned(prompt_id, current_user.id, db)
    highest = (await db.execute(
        select(func.max(PromptVersion.version)).where(PromptVersion.prompt_id == prompt.id)
    )).scalar()
    number = int(highest or 0) + 1
    snapshot = PromptVersion(
        prompt_id=prompt.id,
        user_id=current_user.id,
        version=number,
        title=prompt.title,
        body=prompt.body,
        category=prompt.category or "general",
        tags=prompt.tags,
    )
    db.add(snapshot)
    prompt.title = payload.title.strip()
    prompt.body = payload.body
    prompt.category = (payload.category or "general").strip() or "general"
    prompt.tags = json.dumps(_clean_tags(payload.tags))
    await db.commit()
    await db.refresh(snapshot)
    await db.refresh(prompt)
    return {"version": _version_out(snapshot), "prompt": _out(prompt)}


@router.get("/prompts/{prompt_id}/versions")
async def list_prompt_versions(prompt_id: str,
                               db: AsyncSession = Depends(get_db),
                               current_user=Depends(get_current_user)):
    """List a prompt's versions, oldest first (v1 is the first snapshot).

    FIX37-D: light list. No screen lists versions (the workbench
    only saves one), but every row hauled and shipped its whole
    body (100 versions x 100 KB = 10.0 MB in the bench) for a
    version picker that needs title/date/size. ``body`` is
    omitted, not emptied, with ``size`` from SQL length(); the
    single-version route still returns the body byte-identical.
    """
    prompt = await _get_owned(prompt_id, current_user.id, db)
    rows = (await db.execute(
        select(PromptVersion.id, PromptVersion.prompt_id,
               PromptVersion.version, PromptVersion.title,
               PromptVersion.category, PromptVersion.tags,
               PromptVersion.created_at,
               func.length(func.coalesce(PromptVersion.body, ""))
               .label("size"))
        .where(PromptVersion.prompt_id == prompt.id)
        .order_by(PromptVersion.version.asc())
    )).all()
    return {"prompt_id": prompt.id, "versions": [{
        "id": r.id, "prompt_id": r.prompt_id,
        "version": int(r.version), "title": r.title,
        "category": r.category or "general",
        "tags": _tags_out(r), "size": r.size,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}


@router.get("/prompts/{prompt_id}/versions/{version}")
async def get_prompt_version(prompt_id: str, version: int,
                             db: AsyncSession = Depends(get_db),
                             current_user=Depends(get_current_user)):
    """Read one version byte-identical to the snapshot taken at save time."""
    prompt = await _get_owned(prompt_id, current_user.id, db)
    row = (await db.execute(
        select(PromptVersion).where(and_(
            PromptVersion.prompt_id == prompt.id, PromptVersion.version == version))
    )).scalars().first()
    if not row:
        raise HTTPException(status_code=404, detail="Prompt version not found")
    return _version_out(row)


# ---------------------------------------------------------------------------
# Workbench runs (through the existing compare seam)
# ---------------------------------------------------------------------------


class WorkbenchRunIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    models: list[str] = Field(min_length=2, max_length=MAX_WORKBENCH_MODELS)
    prompt_id: str | None = Field(default=None, max_length=32)
    max_tokens: int = Field(default=500, gt=0, le=128_000)

    @field_validator("prompt")
    @classmethod
    def _strip_prompt(cls, prompt: str) -> str:
        if not (prompt := prompt.strip()):
            raise ValueError("Enter a prompt.")
        return prompt

    @field_validator("models")
    @classmethod
    def _require_distinct_models(cls, models: list[str]) -> list[str]:
        if any(not model or model != model.strip() for model in models) or len(set(models)) != len(models):
            raise ValueError("Choose distinct model IDs.")
        return models


@router.post("/prompt-ide/runs", status_code=201)
async def run_workbench(prompt_in: WorkbenchRunIn,
                        db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    """Run one prompt against 2-3 models side by side and save the record.

    The models run through ``compare_routes.compare_models`` — the
    same parallel-comparison seam ``/api/compare`` serves — so a
    workbench run is never a second compare engine. Per-leg token
    counts are estimates (see module docstring); elapsed time comes
    from the seam. A failed leg is stored with its error, not dropped,
    so the saved record shows what actually happened.
    """
    if prompt_in.prompt_id:
        await _get_owned(prompt_in.prompt_id, current_user.id, db)
    compare = await compare_models(
        CompareIn(prompt=prompt_in.prompt, models=prompt_in.models,
                  max_tokens=prompt_in.max_tokens),
        current_user,
    )
    legs = []
    for leg in compare.get("results", []):
        legs.append({
            "model": leg.get("model"),
            "output": leg.get("output") or "",
            "elapsed_s": leg.get("elapsed_s"),
            "tokens_est": _estimate_tokens(prompt_in.prompt, leg.get("output") or ""),
            "error": leg.get("error"),
        })
    run = WorkbenchRun(
        user_id=current_user.id,
        prompt_id=prompt_in.prompt_id,
        prompt_text=prompt_in.prompt,
        models_json=json.dumps(list(prompt_in.models)),
        results_json=json.dumps(legs),
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return _run_out(run)


@router.get("/prompt-ide/runs")
async def list_workbench_runs(db: AsyncSession = Depends(get_db),
                              current_user=Depends(get_current_user)):
    """List the caller's saved workbench runs, newest first.

    FIX30-C: history rows carry id/prompt-head/models/date only —
    the list hauled and parsed every run's full results (50 x
    100 KB, a 5 MB payload in the bench) although the history UI
    shows an 80-char prompt head and reopens a run through the
    detail route for its results. 81 chars keeps the head +
    ellipsis decision exact; ``results`` is omitted, not emptied.
    """
    rows = (await db.execute(
        select(WorkbenchRun.id, WorkbenchRun.prompt_id,
               func.substr(WorkbenchRun.prompt_text, 1, 81),
               WorkbenchRun.models_json, WorkbenchRun.created_at)
        .where(WorkbenchRun.user_id == current_user.id)
        .order_by(desc(WorkbenchRun.created_at), desc(WorkbenchRun.id)).limit(50)
    )).all()
    runs = []
    for run_id, prompt_id, prompt, models_json, created_at in rows:
        try:
            models = json.loads(models_json) if models_json else []
        except (ValueError, TypeError, RecursionError):
            models = []
        runs.append({
            "id": run_id, "prompt_id": prompt_id, "prompt": prompt,
            "models": models, "tokens_est_note": TOKENS_EST_NOTE,
            "created_at": created_at.isoformat() if created_at else None,
        })
    return {"runs": runs}


@router.get("/prompt-ide/runs/{run_id}")
async def get_workbench_run(run_id: str,
                            db: AsyncSession = Depends(get_db),
                            current_user=Depends(get_current_user)):
    """Reopen one saved workbench run by its stable id."""
    return _run_out(await _get_owned_run(run_id, current_user.id, db))


# ---------------------------------------------------------------------------
# LLMOps annotations + rated-trace dataset
# ---------------------------------------------------------------------------


class AnnotationIn(BaseModel):
    target_type: str = Field(min_length=1, max_length=32)
    target_id: str = Field(min_length=1, max_length=64)
    model: str | None = Field(default=None, max_length=200)
    rating: int = Field()
    note: str | None = Field(default=None, max_length=MAX_NOTE)

    @field_validator("rating")
    @classmethod
    def _rating_is_thumb(cls, rating: int) -> int:
        if rating not in (-1, 1):
            raise ValueError("rating must be -1 (bad) or 1 (good).")
        return rating


@router.post("/prompt-ide/annotations", status_code=201)
async def annotate_output(payload: AnnotationIn,
                          db: AsyncSession = Depends(get_db),
                          current_user=Depends(get_current_user)):
    """Thumbs-up/down + note on one run output (upsert per leg).

    The target is checked first: annotating a run that does not
    exist (or belongs to another account) is a 404 and stores
    nothing. Re-rating the same leg updates the existing row.
    """
    model = (payload.model or "").strip()
    await _check_annotation_target(payload.target_type, payload.target_id,
                                   current_user.id, db)
    existing = (await db.execute(
        select(RunAnnotation).where(and_(
            RunAnnotation.user_id == current_user.id,
            RunAnnotation.target_type == payload.target_type,
            RunAnnotation.target_id == payload.target_id,
            RunAnnotation.model == model))
    )).scalars().first()
    if existing:
        existing.rating = payload.rating
        existing.note = (payload.note or "").strip()
        await db.commit()
        await db.refresh(existing)
        return _annotation_out(existing)
    row = RunAnnotation(
        user_id=current_user.id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        model=model,
        rating=payload.rating,
        note=(payload.note or "").strip(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _annotation_out(row)


@router.get("/prompt-ide/annotations")
async def list_annotations(target_type: str | None = Query(default=None, max_length=32),
                           target_id: str | None = Query(default=None, max_length=64),
                           db: AsyncSession = Depends(get_db),
                           current_user=Depends(get_current_user)):
    """List the caller's annotations (optionally for one target)."""
    stmt = select(RunAnnotation).where(RunAnnotation.user_id == current_user.id)
    if target_type:
        stmt = stmt.where(RunAnnotation.target_type == target_type)
    if target_id:
        stmt = stmt.where(RunAnnotation.target_id == target_id)
    rows = (await db.execute(
        stmt.order_by(desc(RunAnnotation.updated_at), desc(RunAnnotation.id)).limit(200)
    )).scalars().all()
    return {"annotations": [_annotation_out(r) for r in rows]}


@router.delete("/prompt-ide/annotations/{annotation_id}")
async def delete_annotation(annotation_id: str,
                            db: AsyncSession = Depends(get_db),
                            current_user=Depends(get_current_user)):
    """Remove one of the caller's annotations (another account's is a 404)."""
    row = await db.get(RunAnnotation, annotation_id)
    if not row or row.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Annotation not found")
    await db.delete(row)
    await db.commit()
    return {"ok": True}


@router.get("/prompt-ide/dataset")
async def dataset_view(  # noqa: PLR0913, PLR0917 — FastAPI route: 4 query filters + db + user
                       rating: str | None = Query(default=None, pattern="^(good|bad|unrated|all)$"),
                       model: str | None = Query(default=None, max_length=200),
                       date_from: str | None = Query(default=None, max_length=10),
                       date_to: str | None = Query(default=None, max_length=10),
                       db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    """The rated-trace dataset: one entry per saved workbench-run leg.

    Filters: ``rating`` good (+1) / bad (-1) / unrated (no annotation)
    / all, ``model`` (exact), ``date_from`` / ``date_to`` (YYYY-MM-DD,
    on the run's date). Only the caller's own runs appear; another
    account's annotations are never joined in.
    """
    # FIX41-C: light run columns, and annotations scoped to
    # the 200 listed runs — the old query hauled EVERY
    # workbench annotation the account ever made (note up to
    # 2,000 chars each; 20k rows = ~79 MB traced peak for a
    # 20-entry answer) though only listed runs can join.
    runs = (await db.execute(
        select(WorkbenchRun.id, WorkbenchRun.prompt_text,
               WorkbenchRun.results_json, WorkbenchRun.created_at)
        .where(WorkbenchRun.user_id == current_user.id)
        .order_by(desc(WorkbenchRun.created_at), desc(WorkbenchRun.id)).limit(200)
    )).all()
    annotations = (await db.execute(
        select(RunAnnotation.target_id, RunAnnotation.model,
               RunAnnotation.rating, RunAnnotation.note)
        .where(and_(
            RunAnnotation.user_id == current_user.id,
            RunAnnotation.target_type == "workbench_run",
            RunAnnotation.target_id.in_([r.id for r in runs])))
    )).all() if runs else []
    by_leg = {(a.target_id, a.model): a for a in annotations}

    def _parse_date(value: str | None):
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=422, detail="Dates must be YYYY-MM-DD.") from None

    start = _parse_date(date_from)
    end = _parse_date(date_to)
    entries = []
    for run in runs:
        run_date = run.created_at.date() if run.created_at else None
        if start and run_date and run_date < start:
            continue
        if end and run_date and run_date > end:
            continue
        try:
            legs = json.loads(run.results_json) if run.results_json else []
        except (ValueError, TypeError, RecursionError):
            legs = []
        for leg in legs if isinstance(legs, list) else []:
            if not isinstance(leg, dict):
                continue  # FIX3-REL: wrong-shape stored results row
            leg_model = str(leg.get("model") or "")
            if model and leg_model != model:
                continue
            ann = by_leg.get((run.id, leg_model))
            leg_rating = int(ann.rating) if ann else None
            if rating == "good" and leg_rating != 1:
                continue
            if rating == "bad" and leg_rating != -1:
                continue
            if rating == "unrated" and leg_rating is not None:
                continue
            entries.append({
                "run_id": run.id,
                "model": leg_model,
                "prompt": run.prompt_text,
                "output": leg.get("output") or "",
                "elapsed_s": leg.get("elapsed_s"),
                "tokens_est": leg.get("tokens_est"),
                "error": leg.get("error"),
                "rating": leg_rating,
                "note": (ann.note or "") if ann else "",
                "created_at": run.created_at.isoformat() if run.created_at else None,
            })
    return {"entries": entries, "tokens_est_note": TOKENS_EST_NOTE}
