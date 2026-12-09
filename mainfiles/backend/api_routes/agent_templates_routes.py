"""
api_routes/agent_templates_routes.py — agent persona templates + team rosters (P3-13).

Sangam-native; no external product names in the API. Templates are a
static catalogue (backend/agent_templates.py); instantiating one creates
a row in the existing custom_agents table. Team rosters are JSON
({format: "sangam-team-roster", version: 1, name, agents: [{slug, name}]}):
export builds one from the caller's agents, import is two-step — a
dry-run preview first (returns would_create / already_exists / unknown
+ a preview token), then the import, which requires the token for
exactly that roster. Importing without a dry-run preview fails with
422 by design, and an import whose roster still has unknown entries
is refused.
"""

from __future__ import annotations

import json

from backend.agent_templates import (
    ROSTER_FORMAT,
    TEAM_TEMPLATES,
    build_system_prompt,
    classify_roster,
    get_team_template,
    get_template,
    get_template_by_name,
    list_templates,
    preview_token,
    team_template_to_dict,
    template_to_dict,
    validate_roster,
)
from backend.api_routes.agents_routes import _out as _agent_out
from backend.api_routes.common import router
from backend.auth import get_current_user
from backend.database import get_db
from backend.models import CustomAgent
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class ExportIn(BaseModel):
    agent_ids: list[str] = Field(default_factory=list)


class ImportIn(BaseModel):
    roster: dict
    preview_token: str | None = Field(default=None)


async def _existing_names(db: AsyncSession, user_id: str) -> set[str]:
    rows = (
        (await db.execute(select(CustomAgent.name).where(CustomAgent.user_id == user_id)))
        .scalars()
        .all()
    )
    return set(rows)


async def _agent_by_name(db: AsyncSession, user_id: str, name: str):
    return await db.scalar(
        select(CustomAgent).where(CustomAgent.user_id == user_id, CustomAgent.name == name)
    )


async def _instantiate_template(db: AsyncSession, user_id: str, template):
    """Create the agent for a template, or return the existing one with
    the same name (idempotent: same name = same agent)."""
    existing = await _agent_by_name(db, user_id, template.name)
    if existing is not None:
        return _agent_out(existing), False
    agent = CustomAgent(
        user_id=user_id,
        name=template.name,
        description=template.tagline,
        system_prompt=build_system_prompt(template),
        model_id=None,
        tool_names=json.dumps(list(template.suggested_tools)),
        max_steps=template.suggested_max_steps,
        approval_policy=template.suggested_approval_policy,
        cost_budget=0.0,
    )
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    return _agent_out(agent), True


@router.get("/agent-templates")
async def list_agent_templates(division: str | None = None, current_user=Depends(get_current_user)):
    """List the curated agent-template catalogue, optionally by division."""
    if division and division.strip().lower() not in (
        "engineering",
        "testing",
        "security",
        "research",
    ):
        raise HTTPException(status_code=422, detail="Unknown division")
    return [template_to_dict(t) for t in list_templates(division)]


@router.get("/agent-templates/{slug}")
async def get_agent_template(slug: str, current_user=Depends(get_current_user)):
    template = get_template(slug)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    return template_to_dict(template)


@router.post("/agent-templates/{slug}/instantiate")
async def instantiate_agent_template(
    slug: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)
):
    """Create a custom agent from a template. Idempotent: a second call
    returns the existing agent with created=false."""
    template = get_template(slug)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found")
    agent, created = await _instantiate_template(db, current_user.id, template)
    return {"agent": agent, "created": created, "template_slug": template.slug}


@router.get("/team-templates")
async def list_team_templates(current_user=Depends(get_current_user)):
    return [team_template_to_dict(t) for t in TEAM_TEMPLATES]


@router.get("/team-templates/{slug}")
async def get_team_template_endpoint(slug: str, current_user=Depends(get_current_user)):
    team = get_team_template(slug)
    if team is None:
        raise HTTPException(status_code=404, detail="Team template not found")
    return team_template_to_dict(team)


@router.post("/team-templates/{slug}/instantiate")
async def instantiate_team_template(
    slug: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)
):
    """Instantiate a ready-made team: one custom agent per member
    template. Members the caller already has (by name) are skipped and
    reported, never duplicated."""
    team = get_team_template(slug)
    if team is None:
        raise HTTPException(status_code=404, detail="Team template not found")
    created: list[dict] = []
    already_existed: list[dict] = []
    for member_slug in team.members:
        template = get_template(member_slug)
        agent, was_created = await _instantiate_template(db, current_user.id, template)
        (created if was_created else already_existed).append(agent)
    return {"team_template": team.slug, "created": created, "already_existed": already_existed}


@router.post("/teams/export")
async def export_team_roster(
    payload: ExportIn, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)
):
    """Export the caller's agents (the named ids, or all of them) as a
    portable JSON roster. A template slug is recovered when the agent's
    name matches a template exactly; otherwise the entry is name-only."""
    query = select(CustomAgent).where(CustomAgent.user_id == current_user.id)
    if payload.agent_ids:
        query = query.where(CustomAgent.id.in_(payload.agent_ids))
    agents = (await db.execute(query.order_by(CustomAgent.name))).scalars().all()
    if payload.agent_ids and len(agents) != len(set(payload.agent_ids)):
        raise HTTPException(status_code=404, detail="One or more agents not found")
    entries = []
    for agent in agents:
        template = get_template_by_name(agent.name or "")
        entries.append({"slug": template.slug if template else None, "name": agent.name})
    return {"format": ROSTER_FORMAT, "version": 1, "name": "My team", "agents": entries}


@router.post("/teams/import/dry-run")
async def dry_run_team_import(
    payload: ImportIn, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)
):
    """Preview a roster import without writing anything: what would be
    created, what already exists, and what is unknown. Returns the
    preview token the real import must present."""
    roster, errors = validate_roster(payload.roster)
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))
    classification = classify_roster(roster, await _existing_names(db, current_user.id))
    return {
        "roster": roster,
        **classification,
        "preview_token": preview_token(roster, current_user.id),
    }


@router.post("/teams/import")
async def import_team_roster(
    payload: ImportIn, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)
):
    """Import a roster. Requires the preview token from a dry-run of
    exactly this roster (importing without a dry-run preview fails with
    422), and refuses when the roster still contains unknown entries."""
    roster, errors = validate_roster(payload.roster)
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))
    if not payload.preview_token or payload.preview_token != preview_token(roster, current_user.id):
        raise HTTPException(
            status_code=422, detail="Run a dry-run preview first and pass its preview_token"
        )
    classification = classify_roster(roster, await _existing_names(db, current_user.id))
    if classification["unknown"]:
        raise HTTPException(
            status_code=422,
            detail="Roster has unknown entries: "
            + ", ".join(e["name"] for e in classification["unknown"]),
        )
    created: list[dict] = []
    already_existed: list[dict] = []
    for entry in classification["would_create"]:
        template = get_template(entry["slug"])
        agent, was_created = await _instantiate_template(db, current_user.id, template)
        (created if was_created else already_existed).append(agent)
    for entry in classification["already_exists"]:
        agent = await _agent_by_name(db, current_user.id, entry["name"])
        if agent is not None:
            already_existed.append(_agent_out(agent))
    return {"roster_name": roster["name"], "created": created, "already_existed": already_existed}
