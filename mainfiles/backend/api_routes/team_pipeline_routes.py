"""
api_routes/team_pipeline_routes.py — Phase 3 P3-65: teams-first orchestration API.

Gated end-to-end by FEATURE_MULTI_AGENT (the teams flag), like
``teams_routes``. The staged team pipeline, structured-verdict
reviewers, persistent (Ralph) mode, goal artifacts, Lookout scan
and skill-extraction proposals live in ``backend.team_pipeline``;
this module is the HTTP surface over it.

Routes (all owner-scoped; literal paths are registered BEFORE the
``{run_id}`` paths so Starlette never matches "goals" as a run id):

  POST /teams/pipeline/lookout            scan a briefing (advisory)
  POST /teams/pipeline                    run the staged pipeline
  GET  /teams/pipeline/goals              list the caller's goal artifacts
  POST /teams/pipeline/goals              create an artifact (no loop started)
  GET  /teams/pipeline/goals/{id}         one artifact
  GET  /teams/pipeline/goals/{id}/export  handoff export (JSON)
  POST /teams/pipeline/goals/import       import an export, resume from checkpoints
  PATCH /teams/pipeline/goals/{id}/checkpoints  update checkpoints (coerced)
  GET  /teams/pipeline/skill-proposals    list the caller's proposals
  POST /teams/pipeline/skill-proposals/{id}/approve  approve -> draft only
  GET  /teams/pipeline/{run_id}/verdicts  verdicts recorded on a run
  GET  /teams/pipeline/{run_id}/goal      the run's goal artifact
  GET  /teams/pipeline/{run_id}/skill-proposals  proposals from a run

A ``block`` Lookout outcome requires explicit user confirmation:
``POST /teams/pipeline`` with ``lookout_confirmed: false`` (the
default) returns 409 with the scan instead of creating a run.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from backend.api_routes.common import router
from backend.auth import get_current_user
from backend.database import get_db
from backend.feature_flags import is_enabled
from backend.team_pipeline import (
    TeamGoalArtifact,
    TeamLookoutScan,
    TeamPipelineRun,
    TeamSkillProposal,
    TeamVerdict,
    coerce_checkpoints,
    execute_team_pipeline,
    export_goal_artifact,
    goal_artifact_to_dict,
    import_goal_artifact,
    scan_briefing,
    skill_draft_markdown,
    skill_proposal_to_dict,
    validate_goal_artifact,
    verdict_to_dict,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession


def _require_teams() -> None:
    if not is_enabled("multi_agent"):
        raise HTTPException(status_code=404, detail="Multi-agent teams are not enabled")


def _proposal_list_stmt():
    """FIX45-D: light proposal list columns. The library screen
    shows name + scope[:200] + trigger[:200] + run_ref, but every
    listed row hauled and shipped pattern and skill_draft whole
    (unbounded Text; 50 proposals in the bench: 1.46 MB). Those
    two are omitted, not emptied; scope/trigger ride as 201-char
    previews with truncated flags (the screen's 200-char slice
    renders identically); approve still returns the draft whole."""
    return select(
        TeamSkillProposal.id, TeamSkillProposal.run_ref,
        TeamSkillProposal.name,
        func.substr(TeamSkillProposal.scope, 1, 201).label("scope"),
        (func.length(func.coalesce(TeamSkillProposal.scope, "")) > 200)
        .label("scope_truncated"),
        func.substr(TeamSkillProposal.trigger, 1, 201).label("trigger"),
        (func.length(func.coalesce(TeamSkillProposal.trigger, "")) > 200)
        .label("trigger_truncated"),
        TeamSkillProposal.status, TeamSkillProposal.created_at)


def _proposal_list_out(row) -> dict:
    return {
        "id": row.id, "run_ref": row.run_ref, "name": row.name,
        "scope": row.scope or "",
        "scope_truncated": bool(row.scope_truncated),
        "trigger": row.trigger or "",
        "trigger_truncated": bool(row.trigger_truncated),
        "status": row.status,
        "created_at": row.created_at.isoformat()
        if row.created_at else None,
    }


class LookoutIn(BaseModel):
    briefing: str = Field(min_length=1, max_length=8000)


class CriterionIn(BaseModel):
    step: str = Field(min_length=1, max_length=500)
    verify: str = Field(min_length=1, max_length=500)


class PipelineRunIn(BaseModel):
    briefing: str = Field(min_length=1, max_length=8000)
    team_id: str = Field(default="code", min_length=1, max_length=64)
    fix_bound: int = Field(default=3, ge=1, le=10)
    persistent: StrictBool = False  # FIX50-B
    criteria: list[CriterionIn] | None = None
    lookout_confirmed: StrictBool = False
    model: str | None = None


class CheckpointIn(BaseModel):
    label: str = Field(min_length=1, max_length=500)
    status: str = Field(default="pending", min_length=1, max_length=32)
    evidence_ref: str | None = Field(default=None, max_length=500)


class GoalArtifactIn(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)
    checkpoints: list[CheckpointIn] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)
    run_ref: str | None = None


class GoalImportIn(BaseModel):
    artifact: dict
    run_ref: str | None = None


class CheckpointsPatchIn(BaseModel):
    checkpoints: list[CheckpointIn]


async def _store_scan(
    db: AsyncSession, user_id: str, scan: dict, confirmed: bool
) -> TeamLookoutScan:
    row = TeamLookoutScan(
        user_id=user_id,
        briefing_ref=scan["briefing_ref"],
        outcome=scan["outcome"],
        signals_json=json.dumps(scan["signals"]),
        confirmed=confirmed,
    )
    db.add(row)
    await db.commit()
    return row


def _scan_out(scan: dict, scan_id: str | None = None) -> dict:
    return {
        "scan_id": scan_id,
        "outcome": scan["outcome"],
        "signals": scan["signals"],
        "briefing_ref": scan["briefing_ref"],
    }


# --- Lookout ----------------------------------------------------------------


@router.post("/teams/pipeline/lookout")
async def lookout_endpoint(
    payload: LookoutIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Pre-flight danger scan of a task briefing (advisory only)."""
    _require_teams()
    scan = scan_briefing(payload.briefing)
    row = await _store_scan(db, user.id, scan, confirmed=False)
    return _scan_out(scan, row.id)


# --- Goal artifacts (literal paths first — see module docstring) ------------


@router.get("/teams/pipeline/goals")
async def list_goal_artifacts(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """List the caller's goal artifacts, newest first.

    FIX47-D: light list — every row hauled, parsed and shipped
    checkpoints_json + evidence_json whole (50 artifacts in the
    bench: 1.09 MB) although no screen reads them from the list.
    Counts ride instead (SQL json length; a corrupt/non-array
    blob counts 0, matching goal_artifact_to_dict's fallback);
    checkpoints/evidence are omitted, not emptied. Detail,
    export and create still return them whole."""
    _require_teams()

    def _count(column):
        # json_valid first: json_type raises on a corrupt blob,
        # and CASE short-circuits in SQLite.
        return case(
            (func.json_valid(column)
             & (func.json_type(column) == "array"),
             func.json_array_length(column)),
            else_=0)

    rows = (await db.execute(
        select(TeamGoalArtifact.id, TeamGoalArtifact.run_ref,
               TeamGoalArtifact.goal,
               _count(TeamGoalArtifact.checkpoints_json)
               .label("checkpoint_count"),
               _count(TeamGoalArtifact.evidence_json)
               .label("evidence_count"),
               TeamGoalArtifact.created_at,
               TeamGoalArtifact.updated_at)
        .where(TeamGoalArtifact.user_id == user.id)
        .order_by(desc(TeamGoalArtifact.created_at))
        .limit(50))).all()
    return {"artifacts": [{
        "id": r.id, "run_ref": r.run_ref, "goal": r.goal,
        "checkpoint_count": int(r.checkpoint_count or 0),
        "evidence_count": int(r.evidence_count or 0),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    } for r in rows]}


@router.post("/teams/pipeline/goals", status_code=201)
async def create_goal_artifact(
    payload: GoalArtifactIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Create a goal artifact WITHOUT starting a loop (the safe
    fallback for handoffs and audits)."""
    _require_teams()
    try:
        artifact = validate_goal_artifact(
            {
                "goal": payload.goal,
                "run_ref": payload.run_ref,
                "checkpoints": [c.model_dump() for c in payload.checkpoints],
                "evidence": payload.evidence,
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    row = TeamGoalArtifact(
        user_id=user.id,
        run_ref=artifact["run_ref"],
        goal=artifact["goal"],
        checkpoints_json=json.dumps(artifact["checkpoints"]),
        evidence_json=json.dumps(artifact["evidence"]),
    )
    db.add(row)
    await db.commit()
    return goal_artifact_to_dict(row)


@router.get("/teams/pipeline/goals/{artifact_id}")
async def get_goal_artifact(
    artifact_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """One goal artifact (404 for another user's artifact)."""
    _require_teams()
    row = await db.get(TeamGoalArtifact, artifact_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="That goal artifact could not be found. "
            "It may have been deleted.")
    return goal_artifact_to_dict(row)


@router.get("/teams/pipeline/goals/{artifact_id}/export")
async def export_goal_artifact_endpoint(
    artifact_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Handoff export of a goal artifact (plain JSON)."""
    _require_teams()
    row = await db.get(TeamGoalArtifact, artifact_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="That goal artifact could not be found. "
            "It may have been deleted.")
    return {"artifact": export_goal_artifact(goal_artifact_to_dict(row))}


@router.post("/teams/pipeline/goals/import", status_code=201)
async def import_goal_artifact_endpoint(
    payload: GoalImportIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Import a handoff export; the artifact resumes from its
    checkpoints (a ``done``-without-evidence checkpoint still lands
    as ``unverified``)."""
    _require_teams()
    try:
        artifact = import_goal_artifact(payload.artifact, run_ref=payload.run_ref)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    row = TeamGoalArtifact(
        user_id=user.id,
        run_ref=artifact["run_ref"],
        goal=artifact["goal"],
        checkpoints_json=json.dumps(artifact["checkpoints"]),
        evidence_json=json.dumps(artifact["evidence"]),
    )
    db.add(row)
    await db.commit()
    return goal_artifact_to_dict(row)


@router.patch("/teams/pipeline/goals/{artifact_id}/checkpoints")
async def update_goal_checkpoints(
    artifact_id: str,
    payload: CheckpointsPatchIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Replace an artifact's checkpoints (the write path coerces
    ``done``-without-evidence to ``unverified``)."""
    _require_teams()
    row = await db.get(TeamGoalArtifact, artifact_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="That goal artifact could not be found. "
            "It may have been deleted.")
    try:
        checkpoints = coerce_checkpoints([c.model_dump() for c in payload.checkpoints])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    row.checkpoints_json = json.dumps(checkpoints)
    row.updated_at = datetime.now(UTC)
    await db.commit()
    return goal_artifact_to_dict(row)


# --- Skill proposals (literal paths first) ----------------------------------


@router.get("/teams/pipeline/skill-proposals")
async def list_skill_proposals(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
    status: str | None = None,
):
    """List the caller's skill-extraction proposals (proposed first)."""
    _require_teams()
    stmt = _proposal_list_stmt().where(
        TeamSkillProposal.user_id == user.id)
    if status:
        stmt = stmt.where(TeamSkillProposal.status == status)
    rows = (await db.execute(
        stmt.order_by(desc(TeamSkillProposal.created_at)).limit(50))).all()
    return {"proposals": [_proposal_list_out(r) for r in rows]}


@router.post("/teams/pipeline/skill-proposals/{proposal_id}/approve")
async def approve_skill_proposal(
    proposal_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Approve a proposal: marks it approved and returns the skill
    draft. Draft only — approving writes no skill file (the existing
    ``POST /skills/scaffold`` / install flow owns file writing)."""
    _require_teams()
    row = await db.get(TeamSkillProposal, proposal_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="Skill proposal not found")
    if row.status != "proposed":
        raise HTTPException(status_code=409, detail=f"Proposal is already {row.status}")
    proposal = skill_proposal_to_dict(row)
    draft = skill_draft_markdown(proposal)
    # P39-STRESS: conditional claim — a concurrent approve loses
    # with 409 instead of both answering approved.
    from sqlalchemy import update as _update  # noqa: PLC0415

    claimed = await db.execute(
        _update(TeamSkillProposal)
        .where(TeamSkillProposal.id == row.id,
               TeamSkillProposal.user_id == user.id,
               TeamSkillProposal.status == "proposed")
        .values(status="approved", skill_draft=draft)
        .execution_options(synchronize_session=False))
    if not claimed.rowcount:
        await db.rollback()
        raise HTTPException(status_code=409,
                            detail="Proposal is already approved")
    row.status = "approved"
    row.skill_draft = draft
    await db.commit()
    return skill_proposal_to_dict(row)


# --- The pipeline run --------------------------------------------------------


@router.post("/teams/pipeline")
async def run_pipeline_endpoint(
    payload: PipelineRunIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Run the staged team pipeline: plan -> spec -> execute ->
    verify -> fix (loop, bounded). A ``block`` Lookout outcome
    without explicit confirmation returns 409 and creates no run.
    """
    _require_teams()
    from backend.llm import default_model_id  # noqa: PLC0415 — lazy: same trap as teams_routes

    scan = scan_briefing(payload.briefing)
    if scan["outcome"] == "block" and not payload.lookout_confirmed:
        row = await _store_scan(db, user.id, scan, confirmed=False)
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Lookout blocked this briefing; confirm explicitly to proceed.",
                "lookout": _scan_out(scan, row.id),
            },
        )
    await _store_scan(db, user.id, scan, confirmed=payload.lookout_confirmed)
    model_id = payload.model or await default_model_id(db, user_id=user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail="No model available.")
    try:
        summary = await execute_team_pipeline(
            db=db,
            user_id=user.id,
            briefing=payload.briefing,
            team_id=payload.team_id,
            model_id=model_id,
            fix_bound=payload.fix_bound,
            persistent=payload.persistent,
            criteria=[c.model_dump() for c in (payload.criteria or [])],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return summary


# --- Per-run reads -----------------------------------------------------------


@router.get("/teams/pipeline/{run_id}/verdicts")
async def get_run_verdicts(
    run_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Structured verdicts recorded on one pipeline run."""
    _require_teams()
    rows = (
        (
            await db.execute(
                select(TeamVerdict)
                .where(TeamVerdict.user_id == user.id, TeamVerdict.run_ref == run_id)
                .order_by(TeamVerdict.created_at)
            )
        )
        .scalars()
        .all()
    )
    pipeline_row = await db.get(TeamPipelineRun, run_id)
    fix = None
    if pipeline_row is not None and pipeline_row.user_id == user.id:
        try:
            unmet = json.loads(pipeline_row.unmet_goals_json or "[]")
        except (ValueError, RecursionError):
            unmet = []
        fix = {
            "iterations": pipeline_row.fix_iterations,
            "bound": pipeline_row.fix_bound,
            "status": pipeline_row.status,
            "unmet_goals": unmet,
        }
    return {"run_id": run_id, "verdicts": [verdict_to_dict(r) for r in rows], "fix": fix}


@router.get("/teams/pipeline/{run_id}/goal")
async def get_run_goal_artifact(
    run_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """The goal artifact created for one pipeline run (404 when the
    run has none — e.g. a run created before this batch)."""
    _require_teams()
    row = (
        (
            await db.execute(
                select(TeamGoalArtifact)
                .where(TeamGoalArtifact.user_id == user.id, TeamGoalArtifact.run_ref == run_id)
                .order_by(desc(TeamGoalArtifact.created_at))
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="This run has no goal artifact yet.")
    return goal_artifact_to_dict(row)


@router.get("/teams/pipeline/{run_id}/skill-proposals")
async def get_run_skill_proposals(
    run_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Skill-extraction proposals from one pipeline run."""
    _require_teams()
    rows = (await db.execute(
        _proposal_list_stmt()
        .where(TeamSkillProposal.user_id == user.id,
               TeamSkillProposal.run_ref == run_id)
        .order_by(TeamSkillProposal.created_at))).all()
    return {"run_id": run_id,
            "proposals": [_proposal_list_out(r) for r in rows]}
