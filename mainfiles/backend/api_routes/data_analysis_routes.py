"""
api_routes/data_analysis_routes.py — data-analysis workspace API (SG-0701–SG-0710).

Owner-scoped datasets (pasted CSV) + stepwise analysis runs. Runs
execute as FastAPI background tasks (the media-jobs pattern) so the
frontend can poll ``GET /data-analysis/runs/{id}`` and watch steps land
one by one (SG-0710). Execution itself is the sandboxed engine in
``backend/data_analysis.py`` — declarative ops plus a whitelisted
expression subset; no arbitrary Python is ever executed (D-DA2).
"""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

from backend.conditional_json import (
    conditional_json,
    light_fingerprint_etag,
    not_modified,
)
from fastapi import BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import (BaseModel, ConfigDict, Field,
                      StrictBool, field_validator)
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..contracts import redact_error_message
from ..data_analysis import (
    STEP_NAMES,
    DataAnalysisError,
    dataset_sha256,
    needs_confirmation,
    parse_csv,
    preview,
    run_steps,
)
from ..database import AsyncSessionLocal, get_db
from ..jsonutil import loads_or
from ..models import DataAnalysisDataset, DataAnalysisRun, new_id
from .common import router


class DatasetIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=120)
    csv_text: str = Field(min_length=1, max_length=1_000_000)


class OpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: str
    column: str | None = None
    method: str | None = None
    value: float | str | None = None
    expression: str | None = None

    @field_validator("value", mode="before")
    @classmethod
    def _value_not_bool(cls, value):
        # FIX44-B: value:true silently became 1.0 (bool is an
        # int) — a wrong shape is a plain 422, not a number.
        if isinstance(value, bool):
            raise ValueError("value must be a number or text")
        return value


class ClaimIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    column: str
    operation: str
    value: float
    tolerance: float = 1e-6


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: str
    ops: list[OpIn] = Field(default_factory=list)
    claim: ClaimIn | None = None
    # FIX44-B: confirmed:"yes"/1 coerced to True and
    # bypassed the over-threshold confirmation — the
    # frontend sends a real boolean, anything else 422s.
    confirmed: StrictBool = False


def _dataset_out(row: DataAnalysisDataset, dataset_preview: dict) -> dict:
    # D-STAB6-3: a corrupt columns_json degrades to [] — the dataset
    # stays listed with its other fields intact.
    return {"id": row.id, "name": row.name, "row_count": row.row_count,
            "columns": loads_or(row.columns_json, []),
            "source_sha256": row.source_sha256,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "preview": dataset_preview}


def _run_out(row: DataAnalysisRun) -> dict:
    # D-STAB6-3: corrupt steps/method/result degrade to the empty
    # default — the run stays listed/pollable; the content endpoints
    # below fail that one read with a named 422 instead.
    steps = loads_or(row.steps_json, {})
    method = loads_or(row.method_json, {})
    result = loads_or(row.result_json, None)
    return {"id": row.id, "dataset_id": row.dataset_id, "status": row.status,
            "steps": steps, "method": method, "result": result,
            "result_sha256": row.result_sha256, "error": row.error,
            "created_at": row.created_at.isoformat() if row.created_at else None}


async def _get_owned_dataset(db: AsyncSession, dataset_id: str, user_id: str):
    row = await db.get(DataAnalysisDataset, dataset_id)
    if not row or row.user_id != user_id:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return row


async def _get_owned_run(db: AsyncSession, run_id: str, user_id: str):
    row = await db.get(DataAnalysisRun, run_id)
    if not row or row.user_id != user_id:
        raise HTTPException(status_code=404, detail="Analysis run not found")
    return row


@router.post("/data-analysis/datasets", status_code=201)
async def create_dataset(payload: DatasetIn, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Create a dataset from pasted CSV and return its preview (SG-0706)."""
    # P51B20-B: a spaces-only name saved as "" — a dataset the
    # person cannot identify in their list (workflow precedent).
    if not payload.name.strip():
        raise HTTPException(status_code=422,
                            detail="Enter a dataset name.")
    try:
        # FIX11-PERF: parsing up to 1 MB of CSV is CPU work.
        dataset = await asyncio.to_thread(parse_csv, payload.csv_text)
    except DataAnalysisError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    row = DataAnalysisDataset(
        id=new_id(), user_id=user.id, name=payload.name.strip(),
        csv_text=payload.csv_text, source_sha256=dataset_sha256(payload.csv_text),
        row_count=dataset.row_count,
        columns_json=json.dumps([column.to_dict() for column in dataset.columns]))
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _dataset_out(row, preview(dataset))


@router.get("/data-analysis/datasets")
async def list_datasets(db: AsyncSession = Depends(get_db),
                        user=Depends(get_current_user)):
    # FIX11-PERF: list only the shown columns — csv_text is up to
    # 1 MB per dataset and was loaded whole just to list names.
    rows = (await db.execute(
        select(DataAnalysisDataset.id, DataAnalysisDataset.name,
               DataAnalysisDataset.row_count,
               DataAnalysisDataset.created_at)
        .where(DataAnalysisDataset.user_id == user.id)
        .order_by(desc(DataAnalysisDataset.created_at)))).all()
    return {"datasets": [{"id": row.id, "name": row.name, "row_count": row.row_count,
                          "created_at": row.created_at.isoformat() if row.created_at else None}
                         for row in rows]}


@router.get("/data-analysis/datasets/{dataset_id}")
async def get_dataset(dataset_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    row = await _get_owned_dataset(db, dataset_id, user.id)
    dataset = await asyncio.to_thread(parse_csv, row.csv_text)
    return _dataset_out(row, preview(dataset))


async def _execute_run(run_id: str) -> None:
    """Drive a run stepwise, persisting each step so polls see progress."""
    async with AsyncSessionLocal() as db:
        run = await db.get(DataAnalysisRun, run_id)
        if run is None:
            return
        dataset_row = await db.get(DataAnalysisDataset, run.dataset_id)
        if dataset_row is None:
            run.status = "failed"
            run.error = "Dataset no longer exists."
            run.updated_at = datetime.now(UTC)
            await db.commit()
            return
        # D-STAB6-3: a corrupt spec_json fails the run with a named
        # error instead of crashing the background task outside the
        # try below (which left the run stuck "running" forever).
        try:
            spec = json.loads(run.spec_json)
        except (ValueError, TypeError, RecursionError):
            run.status = "failed"
            run.error = "This analysis could not be read, so it did not run. Load the dataset and run it again."
            run.updated_at = datetime.now(UTC)
            await db.commit()
            return
        if not isinstance(spec, dict):
            run.status = "failed"
            run.error = "This analysis could not be read, so it did not run. Load the dataset and run it again."
            run.updated_at = datetime.now(UTC)
            await db.commit()
            return
        steps: dict[str, dict] = {name: {"status": "pending"} for name in STEP_NAMES}
        try:
            # FIX11-PERF: parse + each compute step run in a worker
            # thread (the generator is advanced one event at a time
            # so stepwise persistence/polling is unchanged); the
            # event loop stays free for polls and chat.
            dataset = await asyncio.to_thread(
                parse_csv, dataset_row.csv_text)
            _events = run_steps(dataset, spec, dataset_row.name,
                                dataset_row.source_sha256)
            while True:
                event = await asyncio.to_thread(next, _events, None)
                if event is None:
                    break
                if event["status"] == "running":
                    steps[event["step"]] = {"status": "running"}
                else:
                    steps[event["step"]] = {"status": "done", "result": event["result"]}
                run.steps_json = json.dumps(steps)
                if event["step"] == "report" and event["status"] == "done":
                    result = event["result"]
                    run.result_json = json.dumps(result)
                    run.result_sha256 = result["result_sha256"]
                    run.method_json = json.dumps({
                        "method": result["method"],
                        "parameters": spec,
                        "assumptions": result["assumptions"],
                        "dataset_sha256": dataset_row.source_sha256})
                run.updated_at = datetime.now(UTC)
                await db.commit()
                # Scheduling yield: lets poll requests interleave so the
                # run is observable as "running" while steps are landing.
                await asyncio.sleep(0.02)
            run.status = "done"
        except DataAnalysisError as exc:
            from ..contracts import plain_failure_message  # noqa: PLC0415

            run.status = "failed"
            run.error = plain_failure_message(
                exc, "That analysis could not finish. Your data was "
                "kept — check the setup and try again.")
            run.steps_json = json.dumps(steps)
        except Exception as exc:  # noqa: BLE001 — a run must never hang
            from ..contracts import plain_failure_message  # noqa: PLC0415

            run.status = "failed"
            run.error = plain_failure_message(
                exc, "That analysis could not finish. Your data was "
                "kept — check the setup and try again.")
            run.steps_json = json.dumps(steps)
        run.updated_at = datetime.now(UTC)
        await db.commit()


@router.post("/data-analysis/runs", status_code=202)
async def create_run(payload: RunIn, background_tasks: BackgroundTasks,
                     db: AsyncSession = Depends(get_db),
                     user=Depends(get_current_user)):
    """Start a stepwise analysis run.

    Over-threshold datasets (rows > 5,000 or cells > 25,000) need
    ``confirmed: true``; otherwise the run is refused with 409 and the
    preview, so the user can confirm or cancel first (SG-0706).
    """
    dataset_row = await _get_owned_dataset(db, payload.dataset_id, user.id)
    spec = {"ops": [op.model_dump(exclude_none=True) for op in payload.ops],
            "claim": payload.claim.model_dump() if payload.claim else None}
    try:
        dataset = await asyncio.to_thread(parse_csv, dataset_row.csv_text)
        # Eager structural validation so a bad op/expression is a 422
        # now, not a failed run later. This simulates only column
        # *kinds* through the ops (a normalize may make a text column
        # numeric; a derive adds a numeric column); the engine remains
        # the authority for data-dependent failures, which surface as a
        # failed run instead.
        from ..data_analysis import validate_expression, validate_spec
        validate_spec(spec)
        known = set(dataset.column_names)
        numeric = {c.name for c in dataset.columns if c.kind == "numeric"}
        for op in spec["ops"]:
            if op.get("op") == "normalize_numbers":
                numeric |= {c.name for c in dataset.columns if c.kind == "text"}
            elif op.get("op") == "fill_missing":
                if op.get("column") not in known:
                    raise DataAnalysisError(
                        f"fill_missing needs a known column, got {op.get('column')!r}.")
                if op.get("method") not in ("mean", "median", "mode", "constant"):
                    raise DataAnalysisError(
                        f"fill_missing needs a known method, got {op.get('method')!r}.")
            elif op.get("op") == "derive":
                validate_expression(op.get("expression", ""), numeric)
                if op.get("column") in known:
                    raise DataAnalysisError(
                        f"derive column {op.get('column')!r} already exists.")
                known.add(op.get("column"))
                numeric.add(op.get("column"))
        if spec.get("claim") is not None:
            claim = spec["claim"]
            if claim.get("column") not in known:
                raise DataAnalysisError(
                    f"verify_claim needs a known column, got {claim.get('column')!r}.")
            if claim.get("operation") not in (
                    "mean", "median", "min", "max", "sum", "count"):
                raise DataAnalysisError(
                    f"verify_claim needs a known operation, got {claim.get('operation')!r}.")
    except DataAnalysisError as exc:
        raise HTTPException(status_code=422, detail=redact_error_message(str(exc))) from exc
    if needs_confirmation(dataset) and not payload.confirmed:
        raise HTTPException(status_code=409, detail={
            "detail": "Dataset is large; confirm before running.",
            "confirm_required": True, "preview": preview(dataset)})
    run = DataAnalysisRun(
        id=new_id(), user_id=user.id, dataset_id=dataset_row.id,
        spec_json=json.dumps(spec),
        steps_json=json.dumps({name: {"status": "pending"} for name in STEP_NAMES}))
    db.add(run)
    await db.commit()
    await db.refresh(run)
    background_tasks.add_task(_execute_run, run.id)
    return _run_out(run)


@router.get("/data-analysis/runs")
async def list_runs(limit: int = 100, db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    # FIX11-PERF: spec_json is not shown in the list; don't load it
    # for every run ever made.
    # FIX28-B: bounded newest-first like workflow/media run lists —
    # runs accumulate per execution and each row's steps/method/
    # result JSON was hauled and parsed for the whole history
    # (500 runs x 20 KB result in the bench). ?limit= up to 500.
    # FIX37-D: light list. No screen lists runs (the workspace
    # polls the detail route), but every listed run hauled,
    # parsed and shipped steps (each step's result), method and
    # the full result — the same output three times (100 runs =
    # 4.5 MB in the bench). Steps keep only their status (the
    # progress a history list shows); method/result are omitted,
    # not emptied. Detail/create/rerun responses stay whole.
    # FIX44-D: the statuses are extracted in SQL — steps_json
    # itself (each step's whole result) still hauled and parsed
    # per listed run just to read one word per step (200 runs x
    # 6 steps x 20 KB result in the bench: 956 ms, 24 MB peak).
    # Corrupt/non-object steps degrade to {} and non-object step
    # entries are skipped, exactly as the parse did; a status of
    # any JSON type round-trips via its json_type companion.
    rows = (await db.execute(
        select(DataAnalysisRun.id, DataAnalysisRun.dataset_id,
               DataAnalysisRun.status,
               DataAnalysisRun.result_sha256, DataAnalysisRun.error,
               DataAnalysisRun.created_at)
        .where(DataAnalysisRun.user_id == user.id)
        .order_by(desc(DataAnalysisRun.created_at))
        .limit(max(1, min(limit, 500))))).all()
    steps_by_run: dict[str, dict] = {row.id: {} for row in rows}
    if rows:
        from sqlalchemy import text as _text  # noqa: PLC0415

        placeholders = ", ".join(f":r{i}" for i in range(len(rows)))
        status_rows = (await db.execute(_text(
            "SELECT r.id, entry.key, "
            "json_extract(entry.value, '$.status'), "
            "json_type(entry.value, '$.status') "
            "FROM data_analysis_runs AS r, json_each("
            "CASE WHEN json_valid(r.steps_json) = 1 THEN "
            "CASE WHEN json_type(r.steps_json) = 'object' "
            "THEN r.steps_json ELSE '{}' END "
            "ELSE '{}' END) AS entry "
            f"WHERE r.id IN ({placeholders}) "
            "AND entry.type = 'object'"),
            {f"r{i}": row.id for i, row in enumerate(rows)})).all()
        for run_id, name, value, value_type in status_rows:
            if value_type in ("object", "array"):
                try:
                    value = json.loads(value)
                except (ValueError, TypeError):
                    value = None
            elif value_type == "true":
                value = True
            elif value_type == "false":
                value = False
            elif value_type in (None, "null"):
                value = None
            steps_by_run[run_id][name] = {"status": value}
    return {"runs": [{
        "id": row.id, "dataset_id": row.dataset_id,
        "status": row.status,
        "steps": steps_by_run[row.id],
        "result_sha256": row.result_sha256, "error": row.error,
        "created_at": (row.created_at.isoformat()
                       if row.created_at else None),
    } for row in rows]}


@router.get("/data-analysis/runs/{run_id}")
async def get_run(run_id: str, request: Request = None,
                  db: AsyncSession = Depends(get_db),
                  user=Depends(get_current_user)):
    # P42-PERF: the workspace polls this every second while a run
    # executes and the payload carries steps + result/chart; an
    # unchanged run revalidates by ETag (304, no body), P40 pattern.
    # FIX45-D: fingerprint from light columns first — the old path
    # hauled steps/method/result whole, parsed all three,
    # re-serialised and hashed on every 1 s tick to earn the 304
    # (1.2 MB payload in the bench: ~41 ms, 3.6 MB peak, per
    # unchanged poll). Every writer bumps updated_at; length +
    # head/tail of each heavy column ride along. A changed poll
    # serves _run_out whole, byte-identical.
    etag = None
    if request is not None:
        heavy = (DataAnalysisRun.steps_json,
                 DataAnalysisRun.method_json,
                 DataAnalysisRun.result_json)
        light = (await db.execute(select(
            DataAnalysisRun.id, DataAnalysisRun.dataset_id,
            DataAnalysisRun.status, DataAnalysisRun.result_sha256,
            DataAnalysisRun.error, DataAnalysisRun.created_at,
            DataAnalysisRun.updated_at,
            *[expr for col in heavy for expr in (
                func.length(func.coalesce(col, "")),
                func.substr(col, 1, 128),
                func.substr(col, -128))]).where(
            DataAnalysisRun.id == run_id,
            DataAnalysisRun.user_id == user.id))).one_or_none()
        if light is None:
            raise HTTPException(
                status_code=404, detail="Analysis run not found")
        etag = light_fingerprint_etag(light)
        unchanged = not_modified(request, etag)
        if unchanged is not None:
            return unchanged
    return conditional_json(
        request, _run_out(await _get_owned_run(db, run_id, user.id)),
        etag=etag)


@router.post("/data-analysis/runs/{run_id}/rerun", status_code=202)
async def rerun(run_id: str, background_tasks: BackgroundTasks,
                db: AsyncSession = Depends(get_db),
                user=Depends(get_current_user)):
    """Replay the same spec over the same dataset (SG-0707).

    The engine is deterministic, so the rerun's result hash must equal
    the original's — the test asserts exactly that.
    """
    original = await _get_owned_run(db, run_id, user.id)
    run = DataAnalysisRun(
        id=new_id(), user_id=user.id, dataset_id=original.dataset_id,
        spec_json=original.spec_json,
        steps_json=json.dumps({name: {"status": "pending"} for name in STEP_NAMES}))
    db.add(run)
    await db.commit()
    await db.refresh(run)
    background_tasks.add_task(_execute_run, run.id)
    return _run_out(run)


@router.post("/data-analysis/runs/{run_id}/artifact", status_code=201)
async def create_run_artifact(run_id: str, db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    """Data-analysis output pipeline (SG-0340, D-DOC-6): a completed run's
    output becomes an artifact — a chart artifact from the run's
    recommended chart, or a doc artifact with the run report when the run
    produced no chart."""
    from backend.artifact_staging import ArtifactIn, stage_artifact

    from ..artifact_capability import validate_chart_content

    run = await _get_owned_run(db, run_id, user.id)
    if run.status != "done" or not run.result_json:
        raise HTTPException(status_code=409, detail="This analysis is not finished yet. Wait for it to finish, then try again.")
    # D-STAB6-3: the corrupt blob IS the content here — no honest
    # degraded value exists (an empty artifact would fabricate an
    # analysis), so this one read fails with a named 422, not a 500.
    result = loads_or(run.result_json, None)
    if result is None or not isinstance(result, dict):
        raise HTTPException(
            status_code=422,
            detail="This analysis could not be read, so no document was made. Run the analysis again.")
    dataset = await db.get(DataAnalysisDataset, run.dataset_id)
    name = dataset.name if dataset else "Analysis"
    chart = result.get("chart") or {}
    chart_payload = chart.get("chart") if isinstance(chart, dict) else None
    if chart_payload:
        try:
            clean = validate_chart_content(json.dumps(chart_payload, ensure_ascii=False))
        except Exception:  # noqa: BLE001 — fall back to the report artifact
            clean = None
        if clean is not None:
            art, ver = stage_artifact(
                db, user.id, ArtifactIn(title=f"Chart — {name}", type="chart",
                                        content=json.dumps(clean, ensure_ascii=False)))
            await db.commit()
            return {"id": art.id, "version": ver.version, "type": "chart", "run_id": run.id}
    art, ver = stage_artifact(
        db, user.id, ArtifactIn(title=f"Analysis — {name}", type="doc",
                                content=result.get("report", "")))
    await db.commit()
    return {"id": art.id, "version": ver.version, "type": "doc", "run_id": run.id}


@router.get("/data-analysis/runs/{run_id}/report")
async def download_report(run_id: str, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Download the run's Markdown report (SG-0708)."""
    run = await _get_owned_run(db, run_id, user.id)
    if run.status != "done" or not run.result_json:
        raise HTTPException(status_code=409, detail="This analysis is not finished yet. Wait for it to finish, then try again.")
    # D-STAB6-3: the corrupt blob IS the report — named 422, not a 500.
    result = loads_or(run.result_json, None)
    # RAF-D: an empty or non-text stored report downloaded as a
    # 0-byte success (or crashed) instead of the plain refusal.
    if result is None or not isinstance(result, dict) \
            or not isinstance(result.get("report"), str) \
            or not result["report"].strip():
        raise HTTPException(
            status_code=422,
            detail="This analysis report could not be read, so there is nothing to download. Run the analysis again.")
    return PlainTextResponse(result["report"], media_type="text/markdown",
                             headers={"Content-Disposition":
                                      f"attachment; filename=analysis-{run.id}.md"})


@router.get("/data-analysis/runs/{run_id}/dataset.csv")
async def download_dataset(run_id: str, db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Download the transformed dataset as CSV (SG-0708)."""
    run = await _get_owned_run(db, run_id, user.id)
    if run.status != "done" or not run.result_json:
        raise HTTPException(status_code=409, detail="This analysis is not finished yet. Wait for it to finish, then try again.")
    # D-STAB6-3: the corrupt blob IS the dataset — named 422, not a 500.
    result = loads_or(run.result_json, None)
    if result is None or not isinstance(result, dict) \
            or not isinstance(result.get("transformed_csv"), str) \
            or not result["transformed_csv"].strip():
        raise HTTPException(
            status_code=422,
            detail="This analysis dataset could not be read, so there is nothing to download. Run the analysis again.")
    return PlainTextResponse(result["transformed_csv"], media_type="text/csv",
                             headers={"Content-Disposition":
                                      f"attachment; filename=analysis-{run.id}.csv"})
