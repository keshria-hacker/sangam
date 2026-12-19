"""
api_routes/quality_loop_routes.py — Phase 3 P3-63: agent quality loop
(trace -> score -> dataset -> eval -> improve), ideas only from
overmind-core/overmind (AGPL-3.0, no code reused, no branding).

Endpoints are owner-scoped (another user's run / dataset / criteria
id returns 404, never a leak of its existence) and read-only over
the run history: scoring reads already-stored ``AgentRun`` steps —
``run_history.finish_run`` is never touched, and no hook into the
run-completion path is added (scoring is on-demand, after the fact).

A quality dataset is a versioned collection of scored traces; an
eval task (``eval_routes.py``) is a single evaluation job — the two
are different objects and are not merged here. Compare-models
re-scores recorded calls only: no live re-runs, no provider calls.
"""

from __future__ import annotations

import json

from backend.agent_runtime.tool_registry import AgentToolRegistry
from backend.auth import get_current_user
from backend.database import get_db
from backend.models import AgentRun
from backend.quality_loop import (
    QualityCriteria,
    QualityDataset,
    QualityMeasurement,
    build_dataset_entry,
    compare_models,
    derive_capability_graph,
    is_low_scoring,
    measure_improvement,
    score_dataset_entries,
    score_trace,
    validate_criteria,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, desc, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..jsonutil import loads_or  # P30-PERF: corrupt-blob-safe stored JSON
from .common import router

_MAX_DATASET_ENTRIES = 500
_MAX_RUNS_SCORED = 500


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------


class CriteriaIn(BaseModel):
    criteria: list[dict] = Field(min_length=1, max_length=50)

    @field_validator("criteria", mode="before")
    @classmethod
    def _check(cls, value):
        return validate_criteria(value)


class DatasetIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    created_from: str = Field(default="", max_length=200)

    @field_validator("name", "created_from", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value


class CollectIn(BaseModel):
    max_score: float = Field(default=1.0, ge=0.0, le=1.0)
    capability: str | None = Field(default=None, max_length=64)


class MeasurementIn(BaseModel):
    dataset_name: str = Field(min_length=1, max_length=120)
    dataset_version: int = Field(ge=1)
    label: str = Field(min_length=1, max_length=200)
    before_criteria: list[dict] = Field(min_length=1, max_length=50)
    after_criteria: list[dict] = Field(min_length=1, max_length=50)

    @field_validator("dataset_name", "label", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("before_criteria", "after_criteria", mode="before")
    @classmethod
    def _check_criteria(cls, value):
        return validate_criteria(value)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


# FIX19-SPEED: the trace reads these columns only; loading the full
# AgentRun entity hauled the error Text (up to 50 KB+ per run) for up
# to 500 runs on every capabilities/collect call (seeded probe:
# ~105 ms -> ~7.6 ms median). Row attribute names match the entity's,
# so _run_trace is unchanged in behaviour.
_RUN_TRACE_COLUMNS = (
    AgentRun.id, AgentRun.kind, AgentRun.model, AgentRun.status,
    AgentRun.tokens, AgentRun.cost_usd, AgentRun.steps_json,
    AgentRun.title, AgentRun.created_at,
)


def _run_trace(row) -> dict:
    try:
        steps = json.loads(row.steps_json or "[]")
    except (ValueError, TypeError, RecursionError):
        steps = []
    if not isinstance(steps, list):
        steps = []
    return {
        "run_id": row.id,
        "kind": row.kind,
        "model": row.model,
        "status": row.status,
        "tokens": row.tokens or 0,
        "cost_usd": row.cost_usd or 0.0,
        "steps": steps,
        "title": row.title,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _criteria_out(row: QualityCriteria) -> dict:
    return {
        "id": row.id,
        "capability": row.capability,
        "version": row.version,
        "criteria": loads_or(row.criteria_json, []),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _dataset_out(row: QualityDataset) -> dict:
    entries = loads_or(row.entries_json, [])
    return {
        "id": row.id,
        "name": row.name,
        "version": row.version,
        "entry_count": len(entries),
        "entries": entries,
        "created_from": row.created_from,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _measurement_out(row: QualityMeasurement) -> dict:
    return {
        "id": row.id,
        "dataset_name": row.dataset_name,
        "dataset_version": row.dataset_version,
        "label": row.label,
        "before": loads_or(row.before_json, {}),
        "after": loads_or(row.after_json, {}),
        "delta": row.delta,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def _latest_criteria(
    db: AsyncSession, user_id: str, capability: str
) -> QualityCriteria | None:
    rows = (
        (
            await db.execute(
                select(QualityCriteria)
                .where(QualityCriteria.user_id == user_id, QualityCriteria.capability == capability)
                .order_by(desc(QualityCriteria.version))
                .limit(1)
            )
        )
        .scalars()
        .all()
    )
    return rows[0] if rows else None


async def _latest_dataset(db: AsyncSession, user_id: str, name: str) -> QualityDataset | None:
    rows = (
        (
            await db.execute(
                select(QualityDataset)
                .where(QualityDataset.user_id == user_id, QualityDataset.name == name)
                .order_by(desc(QualityDataset.version))
                .limit(1)
            )
        )
        .scalars()
        .all()
    )
    return rows[0] if rows else None


async def _pinned_dataset(
    db: AsyncSession, user_id: str, name: str, version: int
) -> QualityDataset:
    rows = (
        (
            await db.execute(
                select(QualityDataset).where(
                    QualityDataset.user_id == user_id,
                    QualityDataset.name == name,
                    QualityDataset.version == version,
                )
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    return rows[0]


# ---------------------------------------------------------------------------
# (a) Capability graph — derived from recorded runs, never hand-authored
# ---------------------------------------------------------------------------


@router.get("/quality-loop/capabilities")
async def list_capabilities(
    kind: str | None = None,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """The per-user capability graph, derived deterministically from
    the user's recorded runs. A capability with no supporting traces
    is never shown. ``AgentRun`` carries no project column, so the
    graph is scoped by owner (and optionally run kind), not project.
    """
    query = (
        select(*_RUN_TRACE_COLUMNS)
        .where(AgentRun.user_id == user.id)
        .order_by(desc(AgentRun.created_at))
        .limit(_MAX_RUNS_SCORED)
    )
    if kind:
        query = query.where(AgentRun.kind == kind)
    rows = (await db.execute(query)).all()
    return derive_capability_graph([_run_trace(r) for r in rows])


# ---------------------------------------------------------------------------
# (b) Per-capability criteria + trace scoring
# ---------------------------------------------------------------------------


@router.post("/quality-loop/capabilities/{capability}/criteria", status_code=201)
async def set_criteria(
    capability: str,
    payload: CriteriaIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Define (or redefine) the eval criteria for one capability.
    Every change creates a new version; old versions are kept so a
    score's basis stays recoverable."""
    latest = await _latest_criteria(db, user.id, capability)
    version = (latest.version + 1) if latest else 1
    row = QualityCriteria(
        user_id=user.id,
        capability=capability,
        version=version,
        criteria_json=json.dumps(payload.criteria),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"criteria": _criteria_out(row)}


@router.get("/quality-loop/capabilities/{capability}/criteria")
async def get_criteria(
    capability: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """The latest criteria for a capability, or an honest
    ``defined: False`` — scoring without criteria is never invented."""
    latest = await _latest_criteria(db, user.id, capability)
    if latest is None:
        return {"capability": capability, "defined": False, "criteria": [], "version": 0}
    out = _criteria_out(latest)
    out["defined"] = True
    return out


@router.get("/quality-loop/runs/{run_id}/score")
async def score_run(
    run_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Score one finished run's trace against its capability's latest
    criteria. A running run scores nothing (its trace is not final);
    a capability with no criteria returns ``scored: False`` with the
    reason, never an invented score."""
    row = await db.get(AgentRun, run_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Run not found")
    if row.status == "running":
        raise HTTPException(status_code=409, detail="Run has not finished; its trace is not final")
    trace = _run_trace(row)
    criteria_row = await _latest_criteria(db, user.id, row.kind)
    if criteria_row is None:
        return {
            "scored": False,
            "run_id": run_id,
            "capability": row.kind,
            "reason": f"No eval criteria defined for capability {row.kind!r}",
        }
    criteria = loads_or(criteria_row.criteria_json, [])
    scored = score_trace(trace, criteria, row.kind, criteria_row.version)
    scored["scored"] = True
    scored["run_id"] = run_id
    return scored


# ---------------------------------------------------------------------------
# (c) Versioned eval dataset
# ---------------------------------------------------------------------------


@router.post("/quality-loop/datasets", status_code=201)
async def create_dataset(
    payload: DatasetIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Create a dataset at version 1 (empty). Appends come from
    ``collect``; a version is never mutated after creation."""
    existing = await _latest_dataset(db, user.id, payload.name)
    if existing is not None:
        raise HTTPException(status_code=409, detail="A dataset with that name already exists")
    row = QualityDataset(
        user_id=user.id,
        name=payload.name,
        version=1,
        entries_json="[]",
        created_from=payload.created_from or "manual",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"dataset": _dataset_out(row)}


@router.get("/quality-loop/datasets")
async def list_datasets(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Latest version of each of the user's datasets.

    FIX31-C: light list — the Quality panel shows name/version/
    entry_count/created_from and loads entries from the pinned
    version route, but every one of the 200 version rows hauled and
    parsed entries_json whole just to count it (and shipped the
    latest entries in the payload). entry_count is computed in SQL
    (array length; object key count and text length keep the old
    len(loads_or(...)) semantics, corrupt degrades to 0) and
    ``entries`` is omitted, not emptied. Selection (200 newest rows,
    latest version per name, first-seen order) is unchanged.
    """
    entry_count = literal_column(
        "CASE WHEN json_valid(quality_datasets.entries_json) = 1 THEN "
        "CASE json_type(quality_datasets.entries_json) "
        "WHEN 'array' THEN "
        "json_array_length(quality_datasets.entries_json) "
        "WHEN 'object' THEN (SELECT count(*) FROM "
        "json_each(quality_datasets.entries_json)) "
        "WHEN 'text' THEN "
        "length(json_extract(quality_datasets.entries_json, '$')) "
        "ELSE 0 END ELSE 0 END")
    rows = (await db.execute(
        select(QualityDataset.id, QualityDataset.name,
               QualityDataset.version, entry_count.label("entry_count"),
               QualityDataset.created_from, QualityDataset.created_at)
        .where(QualityDataset.user_id == user.id)
        .order_by(desc(QualityDataset.created_at))
        .limit(200)
    )).all()
    latest: dict[str, object] = {}
    for row in rows:
        if row.name not in latest or row.version > latest[row.name].version:
            latest[row.name] = row
    return {"datasets": [{
        "id": r.id, "name": r.name, "version": r.version,
        "entry_count": int(r.entry_count or 0),
        "created_from": r.created_from,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in latest.values()]}


@router.post("/quality-loop/datasets/{name}/collect")
async def collect_into_dataset(
    name: str,
    payload: CollectIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Append failed/low-scoring finished traces into a dataset as a
    NEW version (old versions are never mutated). Entries are
    redacted on the way in; already-collected traces are not
    duplicated. Creates no new version when nothing new qualifies.
    """
    latest = await _latest_dataset(db, user.id, name)
    if latest is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    entries = loads_or(latest.entries_json, [])
    seen = {e.get("trace_ref") for e in entries}
    query = (
        select(*_RUN_TRACE_COLUMNS)
        .where(AgentRun.user_id == user.id, AgentRun.status != "running")
        .order_by(desc(AgentRun.created_at))
        .limit(_MAX_RUNS_SCORED)
    )
    if payload.capability:
        query = query.where(AgentRun.kind == payload.capability)
    rows = (await db.execute(query)).all()
    added: list[dict] = []
    # FIX19-SPEED: criteria are per-kind, but this loop re-queried the
    # latest criteria for every one of up to 500 runs (N+1; kinds
    # repeat). Cache per kind for the request — same rows, same
    # scoring, at most one query per distinct kind.
    criteria_by_kind: dict[str, tuple[list, int] | None] = {}
    for row in rows:
        if row.id in seen or len(entries) + len(added) >= _MAX_DATASET_ENTRIES:
            continue
        trace = _run_trace(row)
        if row.kind not in criteria_by_kind:
            criteria_row = await _latest_criteria(db, user.id, row.kind)
            criteria_by_kind[row.kind] = None if criteria_row is None else (
                loads_or(criteria_row.criteria_json, []),
                criteria_row.version)
        cached = criteria_by_kind[row.kind]
        if cached is None:
            continue
        criteria, criteria_version = cached
        scored = score_trace(trace, criteria, row.kind, criteria_version)
        # A trace qualifies when it is low-scoring (any check failed
        # or the run itself failed); max_score only narrows further
        # (default 1.0 = no narrowing beyond low-scoring).
        if not is_low_scoring(trace, scored):
            continue
        if scored["score"] > payload.max_score:
            continue
        added.append(build_dataset_entry(trace, scored))
    if not added:
        return {
            "dataset": _dataset_out(latest),
            "added": 0,
            "version": latest.version,
            "note": "no new low-scoring traces",
        }
    new_row = QualityDataset(
        user_id=user.id,
        name=name,
        version=latest.version + 1,
        entries_json=json.dumps(entries + added),
        created_from="collect:low-scoring",
    )
    db.add(new_row)
    await db.commit()
    await db.refresh(new_row)
    return {"dataset": _dataset_out(new_row), "added": len(added), "version": new_row.version}


@router.get("/quality-loop/datasets/{name}/versions/{version}")
async def get_dataset_version(
    name: str,
    version: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Read one pinned dataset version (immutable — a version row is
    never written after creation)."""
    row = await _pinned_dataset(db, user.id, name, version)
    return {"dataset": _dataset_out(row)}


@router.post("/quality-loop/datasets/{name}/versions/{version}/score")
async def score_dataset_version(
    name: str,
    version: int,
    payload: CriteriaIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Re-score a pinned dataset version against supplied criteria —
    the measurement primitive. No live run, no provider call."""
    row = await _pinned_dataset(db, user.id, name, version)
    entries = loads_or(row.entries_json, [])
    aggregate = score_dataset_entries(entries, payload.criteria, name, 1)
    return {
        "dataset_name": name,
        "dataset_version": version,
        "capability": name,
        "aggregate": aggregate,
    }


# ---------------------------------------------------------------------------
# (d) Compare-models — re-scoring recorded calls only
# ---------------------------------------------------------------------------


@router.get("/quality-loop/compare-models")
async def compare_models_view(
    dataset: str,
    version: int,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """For a pinned dataset version, show the same recorded calls
    re-scored per provider/model from their recorded labels. Calls
    with no recorded label are counted under ``unlabelled`` and
    excluded from the per-model table — never guessed."""
    row = await _pinned_dataset(db, user.id, dataset, version)
    entries = loads_or(row.entries_json, [])
    result = compare_models(entries)
    result["dataset_name"] = dataset
    result["dataset_version"] = version
    return result


# ---------------------------------------------------------------------------
# (e) Improve measurement — before/after on the pinned version
# ---------------------------------------------------------------------------


@router.post("/quality-loop/measurements", status_code=201)
async def record_measurement(
    payload: MeasurementIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Record a prompt/template change's before-score and after-score
    on one pinned dataset version. Both aggregates are computed here
    by re-scoring that version (before criteria, then after criteria),
    so the stored numbers and the pinned version always agree. No
    automatic prompt rewriting — measurement only, the human decides.
    """
    row = await _pinned_dataset(db, user.id, payload.dataset_name, payload.dataset_version)
    entries = loads_or(row.entries_json, [])
    if not entries:
        raise HTTPException(
            status_code=409, detail="Cannot measure against an empty dataset version"
        )
    before = score_dataset_entries(entries, payload.before_criteria, payload.dataset_name, 1)
    after = score_dataset_entries(entries, payload.after_criteria, payload.dataset_name, 1)
    result = measure_improvement(
        before, after, payload.dataset_name, payload.dataset_version, payload.label
    )
    record = QualityMeasurement(
        user_id=user.id,
        dataset_name=payload.dataset_name,
        dataset_version=payload.dataset_version,
        label=payload.label,
        before_json=json.dumps(before),
        after_json=json.dumps(after),
        delta=result["delta"],
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return {"measurement": _measurement_out(record), **result}


@router.get("/quality-loop/measurements")
async def list_measurements(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """All recorded before/after measurements, newest first — each
    with the dataset version it was measured against.

    FIX40-D: light list — the Quality panel reads label/dataset/
    before.mean_score/after.mean_score/delta, but every row
    hauled, parsed and shipped both score blobs whole including
    per_entry (50 measurements x 200 entries = 23.8 MB in the
    bench). Aggregates are extracted in SQL (json_valid guards
    a corrupt blob to the old loads_or {} answer, as zeros);
    per_entry is omitted, not emptied. The record response
    still returns both blobs whole.
    """
    def _agg(col, key):
        return case((func.json_valid(col) == 1,
                     func.json_extract(col, f"$.{key}")), else_=None)

    cols = [QualityMeasurement.id, QualityMeasurement.dataset_name,
            QualityMeasurement.dataset_version, QualityMeasurement.label,
            QualityMeasurement.delta, QualityMeasurement.created_at]
    for col in (QualityMeasurement.before_json,
                QualityMeasurement.after_json):
        cols += [_agg(col, k) for k in
                 ("scored", "mean_score", "passed", "pass_rate")]
    rows = (await db.execute(
        select(*cols)
        .where(QualityMeasurement.user_id == user.id)
        .order_by(desc(QualityMeasurement.created_at))
        .limit(200))).all()

    def _side(vals):
        scored, mean, passed, rate = vals
        return {"scored": int(scored or 0),
                "mean_score": float(mean or 0.0),
                "passed": int(passed or 0),
                "pass_rate": float(rate or 0.0)}

    return {"measurements": [{
        "id": r[0], "dataset_name": r[1], "dataset_version": r[2],
        "label": r[3], "before": _side(r[6:10]),
        "after": _side(r[10:14]), "delta": r[4],
        "created_at": r[5].isoformat() if r[5] else None,
    } for r in rows]}


# ---------------------------------------------------------------------------
# D-P63-6 — tool cost tiers (destructiveness was already declared)
# ---------------------------------------------------------------------------


@router.get("/quality-loop/tools/costs")
async def tool_costs(user=Depends(get_current_user)):
    """Cost tier + destructiveness per registered tool.

    Destructiveness was already declared in the tree
    (``ToolDefinition.safety_level`` safe/caution/destructive, plus
    ``read_only`` / ``requires_confirmation``); this batch added only
    the missing cost tier (``free`` / ``compute`` / ``llm`` / ``gpu``)
    to ``ToolDefinition``. Defaults are ``free`` + the tool's own
    declared safety level — never guessed per tool.
    """
    registry = AgentToolRegistry()
    tools = []
    for name in sorted(registry.names()):
        tools.append(
            {
                "name": name,
                "cost_tier": registry.tool_cost_tier(name),
                "safety_level": registry.tool_safety_level(name),
            }
        )
    return {"tools": tools}
