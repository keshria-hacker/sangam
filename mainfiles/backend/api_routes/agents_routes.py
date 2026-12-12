"""
api_routes/agents_routes.py — Agent Hub: custom agents CRUD + runs (Phase 3).

Sangam-native; no external product names in the API.
"""
import asyncio
import json

from backend.run_history import RunOutcome, append_step, begin_run, close_run, step_to_dict
from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import llm
from ..auth import get_current_user
from ..code_agent import CHAT_AGENT_TOOLS, CODE_AGENT_TOOLS, run_agent
from ..agent_templates import agent_to_dict
from ..database import get_db
from ..agent_depth import (
    APPROVAL_POLICIES as DEPTH_POLICIES,
)
from ..agent_depth import (
    agent_snapshot, clean_skill_names, clean_str_list, effective_tools,
    export_bundle, parse_json_list, route_agents, run_stats, skill_context,
    validate_bundle,
)
from ..models import (
    AgentRun, CustomAgent, CustomAgentKnowledgeSource, CustomAgentVersion,
    Project, ProjectFile, UploadedFile,
)
from .common import router

ALL_TOOLS = sorted(set(CHAT_AGENT_TOOLS) | set(CODE_AGENT_TOOLS))

# SG-0720 (D-WF2-3): per-source excerpt cap and total knowledge budget
# for the context block prepended to a custom agent's system prompt.
AGENT_KNOWLEDGE_SOURCE_CHARS = 2000
AGENT_KNOWLEDGE_TOTAL_CHARS = 8000
KNOWLEDGE_SOURCE_KINDS = {"file", "project", "notebook"}


APPROVAL_POLICIES = DEPTH_POLICIES  # + read_only (P8-AGENT-1)


class AgentIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    system_prompt: str | None = None
    model_id: str | None = Field(default=None, max_length=128)
    tool_names: list[str] | None = None
    max_steps: int = Field(default=8, ge=1, le=25)
    approval_policy: str = Field(default="default", max_length=20)
    # 0 = no cap; otherwise a rough USD budget applied to each run
    cost_budget: float = Field(default=0.0, ge=0, le=100)
    # P3-33: expose this agent as an MCP server (default off).
    mcp_enabled: bool = False
    # P8-AGENT-1: bound skills, tags, suggested prompts.
    skill_names: list[str] | None = None
    tags: list[str] | None = None
    suggested_prompts: list[str] | None = None


class AgentRunIn(BaseModel):
    task: str = Field(min_length=1)
    # SG-0045 (D-P0X-7): per-run model override from the Hub run-panel
    # picker. None means the agent's saved model (or the default).
    model: str | None = None
    # P3-3: the id of the run this run resumes (from POST
    # /runs/{id}/resume). Recorded as a RunResumeLink once the new
    # run starts; the old run keeps its checkpointed steps.
    resumed_from: str | None = None


def _policy_to_require_approval(policy: str, tool_names: list[str]) -> list[str] | None:
    """Map a saved approval policy to the engine's require_approval argument.

    - 'default'    -> None (engine gates its sensitive default tools)
    - 'automatic'  -> [] (no tool requires approval)
    - 'always_ask' -> the agent's own tool list (every call asks)
    """
    p = (policy or "default").strip().lower()
    if p == "read_only":
        return []  # write tools are stripped by effective_tools first
    if p in ("automatic", "auto", "never"):
        return []
    if p in ("always_ask", "ask_all", "always"):
        return tool_names or list(CHAT_AGENT_TOOLS)
    return None


async def _get_owned(agent_id: str, user_id: str, db: AsyncSession) -> CustomAgent:
    agent = await db.get(CustomAgent, agent_id)
    if not agent or agent.user_id != user_id:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


async def _snapshot_version(db: AsyncSession, agent: CustomAgent) -> None:
    """Append the agent's current config as its config_version row."""
    existing = await db.scalar(select(CustomAgentVersion).where(
        CustomAgentVersion.agent_id == agent.id,
        CustomAgentVersion.version == int(agent.config_version or 1)))
    if existing is None:
        db.add(CustomAgentVersion(
            agent_id=agent.id, user_id=agent.user_id,
            version=int(agent.config_version or 1),
            snapshot_json=json.dumps(agent_snapshot(agent))))


def _apply_payload(agent: CustomAgent, payload: AgentIn) -> None:
    policy = (payload.approval_policy or "default").strip().lower()
    if policy not in APPROVAL_POLICIES:
        raise HTTPException(status_code=422,
                            detail=f"approval_policy must be one of {sorted(APPROVAL_POLICIES)}")
    agent.name = payload.name.strip()
    agent.description = (payload.description or "").strip() or None
    agent.system_prompt = (payload.system_prompt or "").strip() or None
    agent.model_id = (payload.model_id or "").strip() or None
    agent.tool_names = json.dumps(
        [t for t in (payload.tool_names or []) if t in ALL_TOOLS])
    agent.skill_names = json.dumps(clean_skill_names(payload.skill_names))
    agent.tags = json.dumps(clean_str_list(payload.tags, cap=12, max_len=40))
    agent.suggested_prompts = json.dumps(
        clean_str_list(payload.suggested_prompts, cap=8, max_len=300))
    agent.max_steps = payload.max_steps
    agent.approval_policy = policy
    agent.cost_budget = payload.cost_budget
    agent.mcp_enabled = bool(payload.mcp_enabled)


class KnowledgeSourceIn(BaseModel):
    kind: str = Field(max_length=16)  # file | project | notebook
    ref: str = Field(min_length=1, max_length=64)  # the source id


def _knowledge_source_out(source: CustomAgentKnowledgeSource) -> dict:
    return {
        "id": source.id,
        "agent_id": source.agent_id,
        "kind": source.kind,
        "ref": source.ref,
        "created_at": source.created_at.isoformat() if source.created_at else None,
    }


async def _validate_knowledge_source(db: AsyncSession, kind: str, ref: str,
                                     user_id: str) -> str:
    """Return the source's display title, or raise 422.

    The source must exist AND be owned by the caller (D-WF2-2).
    Legacy-visible files are NOT attachable.
    """
    if kind == "file":
        row = await db.scalar(select(UploadedFile).where(
            UploadedFile.id == ref, UploadedFile.owner_id == user_id,
            UploadedFile.deletion_pending.is_(False)))
        if row is None:
            raise HTTPException(status_code=422, detail="File not found or not owned by you")
        return row.filename
    if kind == "project":
        row = await db.scalar(select(Project).where(
            Project.id == ref, Project.user_id == user_id))
        if row is None:
            raise HTTPException(status_code=422, detail="Project not found or not owned by you")
        return row.name
    if kind == "notebook":
        from ..models import Notebook
        row = await db.scalar(select(Notebook).where(
            Notebook.id == ref, Notebook.user_id == user_id))
        if row is None:
            raise HTTPException(status_code=422, detail="Notebook not found or not owned by you")
        return row.name
    raise HTTPException(status_code=422, detail="kind must be file, project, or notebook")


async def agent_knowledge_context(db: AsyncSession, agent: CustomAgent,
                                  user_id: str,
                                  budget: int = AGENT_KNOWLEDGE_TOTAL_CHARS) -> list[dict]:
    """Resolve an agent's attached knowledge sources to bounded excerpts (D-WF2-3).

    Ownership is re-checked at build time and missing/inaccessible
    sources are skipped, so a source that was deleted or claimed away
    after attach never leaks into a run. Returns a list of
    {kind, ref, title, text} in attach order, capped per source and in
    total. Pure read — no model call.
    """
    rows = (await db.execute(
        select(CustomAgentKnowledgeSource)
        .where(CustomAgentKnowledgeSource.agent_id == agent.id,
               CustomAgentKnowledgeSource.user_id == user_id)
        .order_by(CustomAgentKnowledgeSource.created_at, CustomAgentKnowledgeSource.id)
    )).scalars().all()
    from ..models import Notebook, NotebookNote, NotebookSource
    out: list[dict] = []
    remaining = budget
    for source in rows:
        if remaining <= 0:
            break
        text = ""
        title = source.ref
        if source.kind == "file":
            row = await db.scalar(select(UploadedFile).where(
                UploadedFile.id == source.ref, UploadedFile.owner_id == user_id,
                UploadedFile.deletion_pending.is_(False)))
            if row is None:
                continue
            title = row.filename
            text = row.extracted_text or ""
        elif source.kind == "project":
            project = await db.scalar(select(Project).where(
                Project.id == source.ref, Project.user_id == user_id))
            if project is None:
                continue
            title = project.name
            file_ids = (await db.scalars(select(ProjectFile.file_id).where(
                ProjectFile.project_id == project.id))).all()
            parts = []
            if file_ids:
                files = (await db.execute(select(UploadedFile).where(
                    UploadedFile.id.in_(file_ids), UploadedFile.owner_id == user_id,
                    UploadedFile.deletion_pending.is_(False)))).scalars().all()
                for f in files:
                    if f.extracted_text:
                        parts.append(f"{f.filename}:\n{f.extracted_text}")
            text = "\n\n".join(parts)
        elif source.kind == "notebook":
            notebook = await db.scalar(select(Notebook).where(
                Notebook.id == source.ref, Notebook.user_id == user_id))
            if notebook is None:
                continue
            title = notebook.name
            notes = (await db.execute(select(NotebookNote).where(
                NotebookNote.notebook_id == notebook.id,
                NotebookNote.user_id == user_id))).scalars().all()
            sources = (await db.execute(select(NotebookSource).where(
                NotebookSource.notebook_id == notebook.id,
                NotebookSource.user_id == user_id))).scalars().all()
            parts = [f"{n.title}:\n{n.content}" for n in notes if n.content]
            parts += [s.summary_text for s in sources if s.summary_text]
            text = "\n\n".join(parts)
        else:
            continue
        text = (text or "").strip()
        if not text:
            continue
        cap = min(AGENT_KNOWLEDGE_SOURCE_CHARS, remaining)
        out.append({"kind": source.kind, "ref": source.ref, "title": title,
                    "text": text[:cap]})
        remaining -= min(len(text), cap)
    return out


def format_agent_knowledge_context(sources: list[dict]) -> str:
    """Render resolved knowledge excerpts as a system-prompt block."""
    if not sources:
        return ""
    blocks = []
    for s in sources:
        blocks.append(f"[{s['kind']}: {s['title']}]\n{s['text']}")
    return ("Assistant knowledge — use these attached sources when they "
            "are relevant to the task:\n\n" + "\n\n".join(blocks))


@router.get("/agents/{agent_id}/knowledge-sources")
async def list_knowledge_sources(agent_id: str, db: AsyncSession = Depends(get_db),
                                 current_user=Depends(get_current_user)):
    """List the knowledge sources attached to the caller's agent."""
    agent = await _get_owned(agent_id, current_user.id, db)
    rows = (await db.execute(
        select(CustomAgentKnowledgeSource)
        .where(CustomAgentKnowledgeSource.agent_id == agent.id,
               CustomAgentKnowledgeSource.user_id == current_user.id)
        .order_by(CustomAgentKnowledgeSource.created_at, CustomAgentKnowledgeSource.id)
    )).scalars().all()
    return {"knowledge_sources": [_knowledge_source_out(r) for r in rows]}


@router.post("/agents/{agent_id}/knowledge-sources", status_code=201)
async def attach_knowledge_source(agent_id: str, payload: KnowledgeSourceIn,
                                  db: AsyncSession = Depends(get_db),
                                  current_user=Depends(get_current_user)):
    """Attach a caller-owned file, project, or notebook to an agent.

    Idempotent: attaching the same source twice returns the existing
    row with 200. Other accounts' sources are rejected with 422.
    """
    agent = await _get_owned(agent_id, current_user.id, db)
    kind = (payload.kind or "").strip().lower()
    if kind not in KNOWLEDGE_SOURCE_KINDS:
        raise HTTPException(status_code=422, detail="kind must be file, project, or notebook")
    await _validate_knowledge_source(db, kind, payload.ref.strip(), current_user.id)
    existing = await db.scalar(select(CustomAgentKnowledgeSource).where(
        CustomAgentKnowledgeSource.agent_id == agent.id,
        CustomAgentKnowledgeSource.kind == kind,
        CustomAgentKnowledgeSource.ref == payload.ref.strip()))
    if existing is not None:
        # Idempotent re-attach: the existing row, with 200 (not 201).
        return JSONResponse(_knowledge_source_out(existing), status_code=200)
    source = CustomAgentKnowledgeSource(
        agent_id=agent.id, user_id=current_user.id, kind=kind, ref=payload.ref.strip())
    db.add(source)
    await db.commit()
    await db.refresh(source)
    return _knowledge_source_out(source)


@router.delete("/agents/{agent_id}/knowledge-sources/{source_id}")
async def detach_knowledge_source(agent_id: str, source_id: str,
                                  db: AsyncSession = Depends(get_db),
                                  current_user=Depends(get_current_user)):
    """Detach a knowledge source from the caller's agent."""
    agent = await _get_owned(agent_id, current_user.id, db)
    source = await db.get(CustomAgentKnowledgeSource, source_id)
    if not source or source.agent_id != agent.id or source.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Knowledge source not found")
    await db.delete(source)
    await db.commit()
    return {"ok": True}


@router.get("/agents")
async def list_agents(db: AsyncSession = Depends(get_db),
                      current_user=Depends(get_current_user)):
    """List the caller's custom agents."""
    res = await db.execute(
        select(CustomAgent).where(CustomAgent.user_id == current_user.id)
        .order_by(CustomAgent.updated_at.desc())
    )
    return [agent_to_dict(a) for a in res.scalars().all()]


@router.post("/agents")
async def create_agent(payload: AgentIn, db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    """Create a custom agent."""
    agent = CustomAgent(user_id=current_user.id, name=payload.name.strip(),
                        config_version=1)
    _apply_payload(agent, payload)
    db.add(agent)
    await db.flush()
    await _snapshot_version(db, agent)
    await db.commit()
    await db.refresh(agent)
    return agent_to_dict(agent)



@router.get("/agents/skill-usage")
async def skill_usage(db: AsyncSession = Depends(get_db),
                      current_user=Depends(get_current_user)):
    """Which skills my agents bind, and which bindings are stale
    (skill not installed/enabled). Usage = bindings, honestly labelled."""
    from ..agent_depth import skill_refs

    rows = (await db.scalars(select(CustomAgent).where(
        CustomAgent.user_id == current_user.id))).all()
    counts: dict[str, list[str]] = {}
    for a in rows:
        for sid in parse_json_list(a.skill_names):
            counts.setdefault(sid, []).append(a.name)
    refs = {r["id"]: r for r in skill_refs(sorted(counts))}
    return {"skills": [
        {"id": sid, "bound_agents": names, "bindings": len(names),
         "installed": refs[sid]["installed"], "version": refs[sid]["version"],
         "stale": not refs[sid]["installed"]}
        for sid, names in sorted(counts.items())]}


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: str, db: AsyncSession = Depends(get_db),
                    current_user=Depends(get_current_user)):
    return agent_to_dict(await _get_owned(agent_id, current_user.id, db))


@router.put("/agents/{agent_id}")
async def update_agent(agent_id: str, payload: AgentIn, db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    agent = await _get_owned(agent_id, current_user.id, db)
    _apply_payload(agent, payload)
    agent.config_version = int(agent.config_version or 1) + 1
    await db.flush()
    await _snapshot_version(db, agent)
    await db.commit()
    await db.refresh(agent)
    return agent_to_dict(agent)


@router.delete("/agents/{agent_id}")
async def delete_agent(agent_id: str, db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    agent = await _get_owned(agent_id, current_user.id, db)
    await db.delete(agent)
    await db.commit()
    return {"ok": True}



# ------------------------------------------------- P8-AGENT-1 depth
# Duplicate / bundle export-import (dry-run first) / config versions /
# run-quality stats / suggest-only routing. Bundles carry skill
# references only; import never installs code and never enables MCP.

class ImportIn(BaseModel):
    bundle: dict
    name: str | None = Field(default=None, max_length=100)


class RouteIn(BaseModel):
    task: str = Field(min_length=1, max_length=2000)


@router.post("/agents/route")
async def route_task(payload: RouteIn, db: AsyncSession = Depends(get_db),
                     current_user=Depends(get_current_user)):
    """Which of my agents fits this task? Suggest-only, with reasons."""
    rows = (await db.scalars(select(CustomAgent).where(
        CustomAgent.user_id == current_user.id))).all()
    return {"suggestions": route_agents(
        payload.task, [agent_to_dict(a) for a in rows])}


@router.post("/agents/import/dry-run")
async def import_agent_dry_run(payload: ImportIn,
                               db: AsyncSession = Depends(get_db),
                               current_user=Depends(get_current_user)):
    clean, report = validate_bundle(payload.bundle, set(ALL_TOOLS))
    if clean is not None:
        name = (payload.name or clean["name"]).strip()
        taken = await db.scalar(select(CustomAgent).where(
            CustomAgent.user_id == current_user.id, CustomAgent.name == name))
        report["name"] = name
        report["name_taken"] = taken is not None
        if taken is not None:
            report["warnings"].append(
                f'An agent named "{name}" already exists; import will '
                "create a copy with a suffix unless you rename it.")
        report["agent"] = clean
    return {"ok": clean is not None, **report}


@router.post("/agents/import", status_code=201)
async def import_agent(payload: ImportIn, db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    clean, report = validate_bundle(payload.bundle, set(ALL_TOOLS))
    if clean is None:
        raise HTTPException(status_code=422,
                            detail="; ".join(report["errors"]) or "Invalid bundle")
    name = (payload.name or clean["name"]).strip()[:100]
    base, suffix = name, 2
    while await db.scalar(select(CustomAgent).where(
            CustomAgent.user_id == current_user.id,
            CustomAgent.name == name)) is not None:
        name = f"{base} ({suffix})"[:100]
        suffix += 1
    agent = CustomAgent(
        user_id=current_user.id, name=name, config_version=1,
        description=clean["description"], system_prompt=clean["system_prompt"],
        model_id=clean["model_id"], tool_names=json.dumps(clean["tool_names"]),
        skill_names=json.dumps(clean["skill_names"]),
        tags=json.dumps(clean["tags"]),
        suggested_prompts=json.dumps(clean["suggested_prompts"]),
        max_steps=clean["max_steps"], approval_policy=clean["approval_policy"],
        cost_budget=clean["cost_budget"], mcp_enabled=False)
    db.add(agent)
    await db.flush()
    await _snapshot_version(db, agent)
    await db.commit()
    await db.refresh(agent)
    return {"agent": agent_to_dict(agent), **report}


@router.post("/agents/{agent_id}/duplicate", status_code=201)
async def duplicate_agent(agent_id: str, db: AsyncSession = Depends(get_db),
                          current_user=Depends(get_current_user)):
    src = await _get_owned(agent_id, current_user.id, db)
    base = f"{src.name} copy"[:100]
    name, suffix = base, 2
    while await db.scalar(select(CustomAgent).where(
            CustomAgent.user_id == current_user.id,
            CustomAgent.name == name)) is not None:
        name = f"{base} {suffix}"[:100]
        suffix += 1
    agent = CustomAgent(
        user_id=current_user.id, name=name, config_version=1,
        description=src.description, system_prompt=src.system_prompt,
        model_id=src.model_id, tool_names=src.tool_names,
        skill_names=src.skill_names, tags=src.tags,
        suggested_prompts=src.suggested_prompts, max_steps=src.max_steps,
        approval_policy=src.approval_policy, cost_budget=src.cost_budget,
        mcp_enabled=False)  # a copy never inherits MCP exposure
    db.add(agent)
    await db.flush()
    # Knowledge sources copy too (same owner, re-validated by FK scope).
    sources = (await db.scalars(select(CustomAgentKnowledgeSource).where(
        CustomAgentKnowledgeSource.agent_id == src.id,
        CustomAgentKnowledgeSource.user_id == current_user.id))).all()
    for s in sources:
        db.add(CustomAgentKnowledgeSource(
            agent_id=agent.id, user_id=current_user.id, kind=s.kind, ref=s.ref))
    await _snapshot_version(db, agent)
    await db.commit()
    await db.refresh(agent)
    return agent_to_dict(agent)


@router.get("/agents/{agent_id}/export")
async def export_agent(agent_id: str, db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    agent = await _get_owned(agent_id, current_user.id, db)
    return export_bundle(agent)


@router.get("/agents/{agent_id}/versions")
async def list_agent_versions(agent_id: str, db: AsyncSession = Depends(get_db),
                              current_user=Depends(get_current_user)):
    agent = await _get_owned(agent_id, current_user.id, db)
    rows = (await db.scalars(select(CustomAgentVersion).where(
        CustomAgentVersion.agent_id == agent.id,
        CustomAgentVersion.user_id == current_user.id)
        .order_by(CustomAgentVersion.version.desc()))).all()
    out = []
    for r in rows:
        try:
            snap = json.loads(r.snapshot_json)
        except (ValueError, TypeError):
            snap = {}
        out.append({"version": r.version, "name": snap.get("name"),
                    "approval_policy": snap.get("approval_policy"),
                    "skill_names": snap.get("skill_names", []),
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                    "current": r.version == int(agent.config_version or 1)})
    return {"versions": out, "current_version": int(agent.config_version or 1)}


@router.post("/agents/{agent_id}/versions/{version}/restore")
async def restore_agent_version(agent_id: str, version: int,
                                db: AsyncSession = Depends(get_db),
                                current_user=Depends(get_current_user)):
    agent = await _get_owned(agent_id, current_user.id, db)
    row = await db.scalar(select(CustomAgentVersion).where(
        CustomAgentVersion.agent_id == agent.id,
        CustomAgentVersion.user_id == current_user.id,
        CustomAgentVersion.version == version))
    if row is None:
        raise HTTPException(status_code=404, detail="Version not found")
    try:
        snap = json.loads(row.snapshot_json)
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="Version snapshot is unreadable")
    clean, _report = validate_bundle({"agent": snap}, set(ALL_TOOLS))
    if clean is None:
        raise HTTPException(status_code=422, detail="Version snapshot is invalid")
    agent.description = clean["description"]
    agent.system_prompt = clean["system_prompt"]
    agent.model_id = clean["model_id"]
    agent.tool_names = json.dumps(clean["tool_names"])
    agent.skill_names = json.dumps(clean["skill_names"])
    agent.tags = json.dumps(clean["tags"])
    agent.suggested_prompts = json.dumps(clean["suggested_prompts"])
    agent.max_steps = clean["max_steps"]
    agent.approval_policy = clean["approval_policy"]
    agent.cost_budget = clean["cost_budget"]
    # Name and MCP exposure are identity, not config: restore keeps both.
    agent.config_version = int(agent.config_version or 1) + 1
    await db.flush()
    await _snapshot_version(db, agent)
    await db.commit()
    await db.refresh(agent)
    return agent_to_dict(agent)


@router.get("/agents/{agent_id}/stats")
async def agent_stats(agent_id: str, db: AsyncSession = Depends(get_db),
                      current_user=Depends(get_current_user)):
    agent = await _get_owned(agent_id, current_user.id, db)
    rows = (await db.scalars(select(AgentRun).where(
        AgentRun.user_id == current_user.id,
        AgentRun.agent_id == agent.id)
        .order_by(AgentRun.created_at.desc()).limit(500))).all()
    return {"agent_id": agent.id, **run_stats(list(rows))}


@router.post("/agents/{agent_id}/run")
async def run_custom_agent(agent_id: str, payload: AgentRunIn,  # noqa: PLR0915 — one linear SSE loop + run recording; splitting would scatter the disconnect path
                           db: AsyncSession = Depends(get_db),
                           current_user=Depends(get_current_user)):
    """Run a custom agent on a task. Streams SSE: thought, tool_call, tool_result, answer, done, error."""
    agent = await _get_owned(agent_id, current_user.id, db)
    task = (payload.task or "").strip()
    if not task:
        raise HTTPException(status_code=422, detail="Task is required")

    # SG-0045 (D-P0X-7): a per-run picker override wins; otherwise the
    # agent's saved model, otherwise the default. No tool-support gate
    # here by design — the Hub pre-check is the gate, /agent/run's 422 is
    # the safety net for built-ins.
    model_id = payload.model or agent.model_id or await llm.default_model_id(db, user_id=current_user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail="No model available")
    try:
        tool_names = json.loads(agent.tool_names) if agent.tool_names else []
    except (ValueError, TypeError):
        tool_names = []
    tool_names = [t for t in tool_names if t in ALL_TOOLS] or CHAT_AGENT_TOOLS
    # P8-AGENT-1: read_only tier strips write tools before the loop.
    tool_names = effective_tools(agent.approval_policy, tool_names)
    max_steps = max(1, min(int(agent.max_steps or 8), 25))

    # P3-3 budget hard stops: the agent-scope and global budgets are
    # checked BEFORE the stream starts (a 429 here is a clean refusal;
    # raising inside the generator could not become one). A warn-only
    # budget is surfaced as a first thought step instead of refusing.
    from ..run_guardrails import (
        check_budget, record_resume_link, record_run_spend,
        tightest_token_cap, worst_case_estimate,
    )

    # P3-71: worst-case estimate for the whole run (prompt re-sent
    # each step + per-step output ceiling, priced from the model's
    # real rates) — a hard-stop budget refuses before any model call
    # when spent + estimate would cross its cap.
    _estimate = worst_case_estimate(
        "\n".join(part for part in
                  (agent.system_prompt or "", task) if part),
        steps=max_steps, model_id=model_id)
    budget_warnings: list[str] = []
    for _scope, _scope_id in (("agent", agent.id), ("global", None)):
        _verdict = await check_budget(
            db, current_user.id, _scope, _scope_id,
            estimated_tokens=_estimate["estimated_tokens"],
            estimated_cost_usd=_estimate["estimated_cost_usd"])
        if not _verdict.allowed:
            raise HTTPException(status_code=429, detail=_verdict.reason)
        if _verdict.warning:
            budget_warnings.append(_verdict.warning)
    max_tokens = await tightest_token_cap(
        db, current_user.id, agent_id=agent.id)

    # SG-0720 (D-WF2-4): the agent's attached knowledge sources are
    # resolved (owner re-checked, bounded) and prepended to the system
    # prompt. The run itself still needs a live model; live-run
    # acceptance stays BLOCKED in the SG-0720 row.
    knowledge = await agent_knowledge_context(db, agent, current_user.id)
    knowledge_block = format_agent_knowledge_context(knowledge)
    # P8-AGENT-1: bound skills ride in the system prompt; missing
    # (uninstalled/disabled) skills are named, never silently dropped.
    skills_block, _applied, _missing = skill_context(
        parse_json_list(agent.skill_names))
    if _missing:
        skills_block = (skills_block + "\n\n" if skills_block else "") + (
            "Note: these bound skills are not available right now: "
            + ", ".join(_missing))

    async def _stream():
        kwargs = {}
        if agent.system_prompt and agent.system_prompt.strip():
            kwargs["system_prompt"] = agent.system_prompt.strip()
        for block in (knowledge_block, skills_block):
            if block:
                base = kwargs.get("system_prompt", "")
                kwargs["system_prompt"] = (f"{base}\n\n{block}" if base
                                           else block)
        # Approval policy + cost budget come from the saved agent config.
        kwargs["require_approval"] = _policy_to_require_approval(
            agent.approval_policy, tool_names)
        kwargs["max_cost_usd"] = float(agent.cost_budget or 0.0)
        # T9: the loop reports a cumulative cost snapshot after every
        # model response; keep the latest and emit it as a final
        # 'usage' event so the UI can show tokens/cost for the run.
        latest_usage: dict = {}
        kwargs["on_usage_detail"] = lambda snap: latest_usage.update(snap)
        # OPT-5 (D-OPT5-2): record the run in the durable run history
        # (Activity) from the start, so a run that fails mid-way is
        # visible too. Recording never breaks the stream.
        run_id = await begin_run(
            user_id=current_user.id, kind="agent",
            title=f"{agent.name} — {task}", model=model_id,
            agent_id=agent.id)
        # P3-3: resume link + guardrail wiring for the loop. The link
        # is recorded once the new run actually exists; the loop gets
        # the run id (approval rows + tool-call journal) and the
        # tightest token cap from the applicable budgets.
        if payload.resumed_from:
            await record_resume_link(run_id or "", payload.resumed_from,
                                     current_user.id)
        kwargs["run_id"] = run_id
        kwargs["max_tokens"] = max_tokens
        steps: list[dict] = []
        status = "done"
        error: str | None = None
        if budget_warnings:
            warn_data = {"kind": "thought",
                         "content": "Budget warning: " + "; ".join(budget_warnings)}
            yield f"data: {json.dumps(warn_data)}\\n\\n"
        checkpoint_at = 0
        try:
            async for step in run_agent(task, model_id, db,
                                        user_id=current_user.id,
                                        tool_names=tool_names,
                                        max_iterations=max_steps,
                                        **kwargs):
                data = step_to_dict(step)
                append_step(steps, data)
                # P3-3: checkpoint the durable run every 5 steps and
                # on error/approval steps, so a reload loses at most
                # the steps since the last checkpoint (never the
                # composer prompt — D-P33-1).
                if (len(steps) - checkpoint_at >= 5
                        or data["kind"] in ("error", "approval_needed")):
                    checkpoint_at = len(steps)
                    from backend.run_history import checkpoint_run

                    await checkpoint_run(
                        run_id, current_user.id, steps,
                        tokens=int(latest_usage.get("total_tokens") or 0),
                        cost_usd=float(latest_usage.get("cost_usd") or 0.0))
                if step.kind == "error":
                    status = "error"
                    error = step.content
                yield f"data: {json.dumps(data)}\n\n"
            if latest_usage:
                yield f"data: {json.dumps({'kind': 'usage', 'content': '', 'usage': latest_usage})}\n\n"
            yield "data: {\"kind\": \"end\"}\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            status = "cancelled"
            error = "Run stopped (client disconnected)"
            raise
        except Exception as exc:  # noqa: BLE001 — the loop raising still ends the run
            status = "error"
            error = str(exc)
            raise
        finally:
            await close_run(run_id, current_user.id,
                            RunOutcome(status=status, error=error, steps=steps),
                            latest_usage)
            # P3-3: accumulate this run's spend into the agent + global
            # budget ledgers (no-op when no budget row exists).
            _tokens = int(latest_usage.get("total_tokens") or 0)
            _cost = float(latest_usage.get("cost_usd") or 0.0)
            await record_run_spend(current_user.id, "agent", agent.id,
                                   _tokens, _cost)
            await record_run_spend(current_user.id, "global", None,
                                   _tokens, _cost)
            # P8-BIG-1: egress ledger beyond chat turns.
            from ..ledgers import record_agent_run_egress
            await record_agent_run_egress(
                user_id=current_user.id, run_id=run_id or "",
                model_id=model_id, task_chars=len(task),
                tool_names=tool_names)

    return StreamingResponse(_stream(), media_type="text/event-stream")


# ------------------------------------------------------------- delegate
# P8-BIG-1: hand a task to a saved agent and walk away. Same loop,
# budgets, approval policy and run recording as the foreground run —
# the only difference is nobody has to keep the tab open. A
# notification lands when it finishes; the full record is in Runs.

_delegated_tasks: set = set()


class DelegateIn(BaseModel):
    task: str = Field(min_length=1, max_length=20000)
    model: str | None = None
    # P8-AGENT-1: why this matters (goal ancestry) + a checklist the
    # agent works through and reports against.
    goal: str | None = Field(default=None, max_length=1000)
    checklist: list[str] | None = None


async def _run_delegated(*, agent_id: str, user_id: str, task: str,
                         model_id: str, run_id: str | None) -> None:
    from ..database import AsyncSessionLocal
    from ..ledgers import record_agent_run_egress
    from ..run_guardrails import record_run_spend, tightest_token_cap

    steps: list[dict] = []
    status, error = "done", None
    latest_usage: dict = {}
    agent_name = "Agent"
    tool_names: list[str] = []
    try:
        async with AsyncSessionLocal() as db:
            agent = await db.get(CustomAgent, agent_id)
            if agent is None or agent.user_id != user_id:
                status, error = "error", "Agent no longer exists"
            else:
                agent_name = agent.name
                try:
                    tool_names = json.loads(agent.tool_names) if agent.tool_names else []
                except (ValueError, TypeError):
                    tool_names = []
                tool_names = [t for t in tool_names if t in ALL_TOOLS] or CHAT_AGENT_TOOLS
                tool_names = effective_tools(agent.approval_policy, tool_names)
                knowledge = await agent_knowledge_context(db, agent, user_id)
                knowledge_block = format_agent_knowledge_context(knowledge)
                kwargs: dict = {
                    "require_approval": _policy_to_require_approval(
                        agent.approval_policy, tool_names),
                    "max_cost_usd": float(agent.cost_budget or 0.0),
                    "on_usage_detail": lambda snap: latest_usage.update(snap),
                    "run_id": run_id,
                    "max_tokens": await tightest_token_cap(db, user_id, agent_id=agent.id),
                }
                system = (agent.system_prompt or "").strip()
                skills_block, _a, _m = skill_context(
                    parse_json_list(agent.skill_names))
                for block in (knowledge_block, skills_block):
                    if block:
                        system = f"{system}\n\n{block}" if system else block
                if system:
                    kwargs["system_prompt"] = system
                max_steps = max(1, min(int(agent.max_steps or 8), 25))
                async for step in run_agent(task, model_id, db, user_id=user_id,
                                            tool_names=tool_names,
                                            max_iterations=max_steps, **kwargs):
                    data = step_to_dict(step)
                    append_step(steps, data)
                    if step.kind == "error":
                        status, error = "error", step.content
    except asyncio.CancelledError:
        status, error = "cancelled", "Delegated run stopped (server shutting down)"
    except Exception as exc:  # noqa: BLE001 — terminal record must still land
        status, error = "error", str(exc)
    finally:
        await close_run(run_id, user_id,
                        RunOutcome(status=status, error=error, steps=steps),
                        latest_usage)
        _tokens = int(latest_usage.get("total_tokens") or 0)
        _cost = float(latest_usage.get("cost_usd") or 0.0)
        await record_run_spend(user_id, "agent", agent_id, _tokens, _cost)
        await record_run_spend(user_id, "global", None, _tokens, _cost)
        await record_agent_run_egress(
            user_id=user_id, run_id=run_id or "", model_id=model_id,
            task_chars=len(task), tool_names=tool_names)
        try:
            from ..database import AsyncSessionLocal as _ASL
            from ..notifications import record_notification
            async with _ASL() as db:
                await record_notification(
                    db, user_id=user_id,
                    dedup_key=f"delegated:{run_id}", kind="delegated_run",
                    title=(f"{agent_name} finished your task" if status == "done"
                           else f"{agent_name} could not finish your task"),
                    body=(error or task)[:200],
                    source_type="agent_run", source_id=run_id or "",
                    run_id=run_id)
                await db.commit()
        except Exception:  # noqa: BLE001 — notification never breaks the run record
            pass


@router.post("/agents/{agent_id}/delegate", status_code=202)
async def delegate_task(agent_id: str, payload: DelegateIn,
                        db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    """Delegate a task to a saved agent; it runs in the background.

    Budget hard-stops are checked before anything starts (same as
    the foreground run). Returns the run id to follow in Runs."""
    agent = await _get_owned(agent_id, current_user.id, db)
    task = (payload.task or "").strip()
    if not task:
        raise HTTPException(status_code=422, detail="Task is required")
    model_id = payload.model or agent.model_id or await llm.default_model_id(
        db, user_id=current_user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail="No model available")
    from ..run_guardrails import check_budget, worst_case_estimate

    max_steps = max(1, min(int(agent.max_steps or 8), 25))
    estimate = worst_case_estimate(
        "\n".join(p for p in (agent.system_prompt or "", task) if p),
        steps=max_steps, model_id=model_id)
    for scope, scope_id in (("agent", agent.id), ("global", None)):
        verdict = await check_budget(
            db, current_user.id, scope, scope_id,
            estimated_tokens=estimate["estimated_tokens"],
            estimated_cost_usd=estimate["estimated_cost_usd"])
        if not verdict.allowed:
            raise HTTPException(status_code=429, detail=verdict.reason)
    full_task = task
    if payload.goal and payload.goal.strip():
        full_task = f"Why this matters: {payload.goal.strip()}\n\n{full_task}"
    items = clean_str_list(payload.checklist, cap=20, max_len=300)
    if items:
        full_task += "\n\nWork through this checklist and report each item:\n" + "\n".join(
            f"- [ ] {i}" for i in items)
    run_id = await begin_run(user_id=current_user.id, kind="delegated",
                             title=f"Delegated · {agent.name} — {task}",
                             model=model_id, agent_id=agent.id)
    bg = asyncio.create_task(_run_delegated(
        agent_id=agent.id, user_id=current_user.id, task=full_task,
        model_id=model_id, run_id=run_id))
    _delegated_tasks.add(bg)
    bg.add_done_callback(_delegated_tasks.discard)
    return JSONResponse(status_code=202, content={
        "run_id": run_id, "status": "running", "agent_id": agent.id,
        "message": f"{agent.name} is on it. You can close this tab — "
                   "the result will be in Runs and you'll get a notification."})


@router.get("/delegated-runs")
async def list_delegated_runs(db: AsyncSession = Depends(get_db),
                              current_user=Depends(get_current_user)):
    from ..models import AgentRun

    rows = (await db.scalars(select(AgentRun).where(
        AgentRun.user_id == current_user.id,
        AgentRun.kind == "delegated").order_by(
        AgentRun.created_at.desc()).limit(20))).all()
    return {"runs": [{
        "id": r.id, "title": r.title, "status": r.status,
        "model": r.model, "tokens": r.tokens, "cost_usd": r.cost_usd,
        "error": r.error,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}
