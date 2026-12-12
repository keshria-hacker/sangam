"""Feature tools (P9-AGENT-LIVE) — the agent does Sangam live.

Abhishek (2026-12-12): "if the AI agent is capable, just give a prompt
and the LLM performs every Sangam feature live — not only one model,
many models can perform in Sangam."

Until this batch the chat/agent tool surface covered web, files, code,
charts, calendar, email (draft-only), git, ask/wait/diary and motion
scenes — but not memory, knowledge search, notes, documents/diagrams/
design artifacts, automations/workflows, life entries, budgets,
models/providers, connectors, agents/skills, voice, publish or evals.
These twenty tools close that gap as thin owner-scoped wrappers over
the same service functions and validators the HTTP routes use (the
P7-8 calendar / P7-9 email precedent in ``builtin.py``):

- Owner scope comes from ``tool_owner_id`` (set by auth for the
  signed-in account); no owner, no action — an honest error dict,
  never a silent write. Another account's rows are invisible.
- Reads are allow-tier; every write is ask-tier
  (``permission_policy.PERMISSION_MATRIX`` + ``DEFAULT_APPROVAL_TOOLS``)
  and ``requires_confirmation``. There is deliberately no email-send,
  no settings-write, no provider-key or gateway-key tool: secrets and
  sending stay user-only actions.
- Safe defaults: an automation created by the agent is a disabled
  draft until the user turns it on; an eval task is created
  unapproved (creating is never approval to spend); publishing is
  ask-tier and the link expires.
- Results carry the created thing's id/title so the chat activity
  card can link to it and offer undo where that is safe.
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from sqlalchemy import desc, or_, select

from ..auth import tool_owner_id
from ..database import AsyncSessionLocal
from .schemas import ToolDefinition

_OWNER_ERROR = "This needs a signed-in account."


def _owner() -> str | None:
    return tool_owner_id.get()


def _cap(limit: int | None, default: int = 20, maximum: int = 50) -> int:
    try:
        return max(1, min(int(limit or default), maximum))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Memory
# ---------------------------------------------------------------------------

async def memory_recall_handler(query: str, limit: int = 5) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..memory.retrieval import recall

    records = await recall(query, user_id=owner_id, top_k=_cap(limit, 5, 20))
    return {"memories": [{
        "id": r.id, "content": r.content,
        "kind": str(getattr(r, "kind", "") or ""),
    } for r in records], "count": len(records)}


memory_recall_tool = ToolDefinition(
    name="memory_recall",
    description="Recall what Sangam remembers about the user for a query (their own memories only).",
    parameters={"type": "object", "properties": {
        "query": {"type": "string"},
        "limit": {"type": "integer", "default": 5, "minimum": 1, "maximum": 20}},
        "required": ["query"], "additionalProperties": False},
    handler=memory_recall_handler, capabilities=["memory_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def memory_save_handler(content: str, kind: str = "episodic") -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..memory.store import save_memory

    record = await save_memory(
        content, kind=kind if kind in ("episodic", "semantic", "procedural")
        else "episodic",
        user_id=owner_id, defense_scan=True, origin="agent")
    if record is None:
        return {"error": "That memory could not be saved."}
    return {"ok": True, "memory_id": record.id, "content": record.content}


memory_save_tool = ToolDefinition(
    name="memory_save",
    description="Save one fact to the user's long-term memory so future chats remember it. Requires user approval.",
    parameters={"type": "object", "properties": {
        "content": {"type": "string"},
        "kind": {"type": "string",
                 "enum": ["episodic", "semantic", "procedural"],
                 "default": "episodic"}},
        "required": ["content"], "additionalProperties": False},
    handler=memory_save_handler, capabilities=["memory_write"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


# ---------------------------------------------------------------------------
# Knowledge + chats search
# ---------------------------------------------------------------------------

async def knowledge_search_handler(query: str, limit: int = 10) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..api_routes.knowledge_routes import search_knowledge

    async with AsyncSessionLocal() as db:
        response = await search_knowledge(
            q=query, db=db, user=SimpleNamespace(id=owner_id),
            limit=_cap(limit, 10, 50), types=None, fuzzy=False,
            note_type="", tag="", linked_to="")
    payload = json.loads(response.body)
    results = [{
        "type": r.get("type", ""), "id": str(r.get("id", "")),
        "label": r.get("label", ""), "score": r.get("score", 0),
    } for r in payload.get("results", [])]
    return {"query": query, "results": results, "count": len(results)}


knowledge_search_tool = ToolDefinition(
    name="knowledge_search",
    description="Search the user's own knowledge: memories, uploaded documents and chats. Returns matching items, not full text.",
    parameters={"type": "object", "properties": {
        "query": {"type": "string"},
        "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 50}},
        "required": ["query"], "additionalProperties": False},
    handler=knowledge_search_handler, capabilities=["knowledge_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def search_chats_handler(query: str, limit: int = 10) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..models import Chat

    like = f"%{query.strip()}%"
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(Chat).where(
                Chat.visible_to(owner_id),
                or_(Chat.title.ilike(like), Chat.summary.ilike(like),
                    Chat.key_topics.ilike(like)))
            .order_by(desc(Chat.updated_at)).limit(_cap(limit, 10, 50)))
        ).scalars().all()
    return {"chats": [{
        "id": c.id, "title": c.title or "Chat",
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    } for c in rows], "count": len(rows)}


search_chats_tool = ToolDefinition(
    name="search_chats",
    description="Search the user's past chats by title, summary or topics.",
    parameters={"type": "object", "properties": {
        "query": {"type": "string"},
        "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 50}},
        "required": ["query"], "additionalProperties": False},
    handler=search_chats_handler, capabilities=["chat_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------

async def list_notes_handler(query: str | None = None,
                             limit: int = 20) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..quick_notes import QuickNote, note_out

    stmt = select(QuickNote).where(QuickNote.user_id == owner_id)
    if query:
        like = f"%{query.strip()}%"
        stmt = stmt.where(or_(QuickNote.title.ilike(like),
                              QuickNote.body.ilike(like)))
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(stmt.order_by(
            QuickNote.pinned.desc(), desc(QuickNote.updated_at))
            .limit(_cap(limit)))).scalars().all()
    notes = [{k: note_out(n)[k] for k in ("id", "title", "pinned", "updated_at")}
             for n in rows]
    return {"notes": notes, "count": len(notes)}


list_notes_tool = ToolDefinition(
    name="list_notes",
    description="List or search the user's quick notes (titles only).",
    parameters={"type": "object", "properties": {
        "query": {"type": "string"},
        "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 50}},
        "required": [], "additionalProperties": False},
    handler=list_notes_handler, capabilities=["notes_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def create_note_handler(title: str = "", body: str = "",
                              pinned: bool = False) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..quick_notes import QuickNote, note_out, validate_note

    try:
        clean_title, clean_body = validate_note(title, body)
    except ValueError as exc:
        return {"error": str(exc)}
    async with AsyncSessionLocal() as db:
        note = QuickNote(user_id=owner_id, title=clean_title,
                         body=clean_body, pinned=bool(pinned))
        db.add(note)
        await db.commit()
        await db.refresh(note)
        return {"ok": True, "note": note_out(note)}


create_note_tool = ToolDefinition(
    name="create_note",
    description="Save a quick note for the user. Requires user approval.",
    parameters={"type": "object", "properties": {
        "title": {"type": "string"}, "body": {"type": "string"},
        "pinned": {"type": "boolean", "default": False}},
        "required": [], "additionalProperties": False},
    handler=create_note_handler, capabilities=["notes_write"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


# ---------------------------------------------------------------------------
# Artifacts: documents, diagrams, design, posters, code, html, spec
# ---------------------------------------------------------------------------

_ARTIFACT_TOOL_TYPES = ("doc", "diagram", "code", "html", "design", "spec", "poster")


async def list_artifacts_handler(type: str | None = None,
                                 limit: int = 20) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..models import Artifact

    stmt = select(Artifact).where(Artifact.user_id == owner_id)
    if type:
        stmt = stmt.where(Artifact.type == type)
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(stmt.order_by(desc(Artifact.updated_at))
                                 .limit(_cap(limit)))).scalars().all()
    return {"artifacts": [{
        "id": a.id, "title": a.title, "type": a.type,
        "language": a.language,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    } for a in rows], "count": len(rows)}


list_artifacts_tool = ToolDefinition(
    name="list_artifacts",
    description="List the user's saved documents, diagrams, designs and other artifacts, optionally by type.",
    parameters={"type": "object", "properties": {
        "type": {"type": "string", "enum": list(_ARTIFACT_TOOL_TYPES)},
        "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 50}},
        "required": [], "additionalProperties": False},
    handler=list_artifacts_handler, capabilities=["artifacts_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def create_artifact_handler(title: str, content: str,
                                  type: str = "doc",
                                  language: str | None = None) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    if type not in _ARTIFACT_TOOL_TYPES:
        return {"error": f"type must be one of {', '.join(_ARTIFACT_TOOL_TYPES)}"}
    if not (title or "").strip():
        return {"error": "title is required"}
    if len(content or "") > 500_000:
        return {"error": "content is too large (500k characters max)"}
    warnings: list[str] = []
    if type == "poster":
        # P10-DESIGN: the agent makes posters through the same design
        # JSON the hand editor saves — validated/canonicalised here so
        # a broken design is an honest error, never a saved artifact
        # that fails at export. The user can then open and edit it in
        # Create > Poster.
        from ..poster_design import PosterDesignError, canonical_poster_content

        try:
            content = canonical_poster_content(content or "")
        except PosterDesignError as exc:
            return {"error": f"poster content must be design JSON: {exc}"}
    if type == "diagram":
        from ..diagrams import lint_mermaid

        warnings = [str(i.get("message") or i) for i in lint_mermaid(content)]
    from ..models import Artifact, ArtifactVersion

    now = datetime.now(UTC)
    artifact = Artifact(id=f"art-{uuid.uuid4().hex[:12]}", user_id=owner_id,
                        title=title.strip()[:200], type=type,
                        language=language, created_at=now, updated_at=now)
    artifact.versions.append(ArtifactVersion(
        id=f"ver-{uuid.uuid4().hex[:12]}", version=1,
        content=content or "", created_at=now))
    async with AsyncSessionLocal() as db:
        db.add(artifact)
        await db.commit()
    return {"ok": True,
            "artifact": {"id": artifact.id, "title": artifact.title,
                         "type": artifact.type, "version": 1},
            "warnings": warnings}


create_artifact_tool = ToolDefinition(
    name="create_artifact",
    description="Create a saved document, diagram (Mermaid), design (HTML), poster (design JSON: canvas width/height, background hex or null, layers of text/shape/image — editable by hand in Create > Poster, exportable as PNG/SVG), code file, web page or spec for the user. Requires user approval.",
    parameters={"type": "object", "properties": {
        "title": {"type": "string"},
        "content": {"type": "string",
                    "description": "Full content: Markdown for doc/spec, Mermaid for diagram, HTML for design/html, design JSON for poster"},
        "type": {"type": "string", "enum": list(_ARTIFACT_TOOL_TYPES),
                 "default": "doc"},
        "language": {"type": "string"}},
        "required": ["title", "content"], "additionalProperties": False},
    handler=create_artifact_handler, capabilities=["artifacts_write"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


# ---------------------------------------------------------------------------
# Automations + workflows
# ---------------------------------------------------------------------------

def _automation_out(auto: Any) -> dict[str, Any]:
    return {
        "id": auto.id, "name": auto.name, "trigger": auto.trigger,
        "action": auto.action, "enabled": bool(auto.enabled),
        "next_run": auto.next_run.isoformat() if auto.next_run else None,
    }


async def list_automations_handler(limit: int = 20) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..models import Automation, Workflow

    async with AsyncSessionLocal() as db:
        autos = (await db.execute(
            select(Automation).where(Automation.user_id == owner_id)
            .order_by(desc(Automation.created_at)).limit(_cap(limit)))
        ).scalars().all()
        flows = (await db.execute(
            select(Workflow).where(Workflow.user_id == owner_id)
            .order_by(desc(Workflow.updated_at)).limit(_cap(limit)))
        ).scalars().all()
    return {
        "automations": [_automation_out(a) for a in autos],
        "workflows": [{"id": w.id, "name": w.name, "trigger": w.trigger,
                       "enabled": bool(w.enabled)} for w in flows],
        "count": len(autos),
    }


list_automations_tool = ToolDefinition(
    name="list_automations",
    description="List the user's automations and workflows with their schedule and on/off state.",
    parameters={"type": "object", "properties": {
        "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 50}},
        "required": [], "additionalProperties": False},
    handler=list_automations_handler, capabilities=["automations_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def create_automation_handler(name: str, trigger: str, task: str,
                                    action: str = "chat",
                                    enabled: bool = False) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..automations import (
        compute_next_run,
        config_timezone,
        validate_automation,
        validate_briefing_config,
        validate_check_config,
    )
    from ..models import Automation

    config: dict[str, Any] = {"task": task}
    for error in (validate_automation(trigger, action),
                  validate_check_config(config),
                  validate_briefing_config(config) if action == "briefing"
                  else None):
        if error:
            return {"error": error}
    if not (name or "").strip() or not (task or "").strip():
        return {"error": "name and task are required"}
    auto = Automation(
        id=f"auto-{uuid.uuid4().hex[:12]}", user_id=owner_id,
        name=name.strip()[:200], trigger=trigger, action=action,
        config_json=json.dumps(config), enabled=bool(enabled),
        created_at=datetime.now(UTC))
    auto.next_run = compute_next_run(
        trigger, None, tz_name=config_timezone(config))
    async with AsyncSessionLocal() as db:
        db.add(auto)
        await db.commit()
    return {"ok": True, "automation": _automation_out(auto),
            "note": ("Automation is on." if auto.enabled else
                     "Saved as a draft (off). The user can turn it on in "
                     "Work > Agents.")}


create_automation_tool = ToolDefinition(
    name="create_automation",
    description="Create a scheduled automation draft (off by default; the user turns it on). trigger: hourly|daily|weekly|weekdays|weekends[@HH:MM]|cron expression. Requires user approval.",
    parameters={"type": "object", "properties": {
        "name": {"type": "string"},
        "trigger": {"type": "string",
                    "description": "e.g. daily@08:00, weekdays@09:00, hourly"},
        "task": {"type": "string",
                 "description": "What Sangam should do when it runs"},
        "action": {"type": "string", "enum": ["chat", "agent", "briefing"],
                   "default": "chat"},
        "enabled": {"type": "boolean", "default": False,
                    "description": "Leave false for a draft"}},
        "required": ["name", "trigger", "task"],
        "additionalProperties": False},
    handler=create_automation_handler, capabilities=["automations_write"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


# ---------------------------------------------------------------------------
# Life entries
# ---------------------------------------------------------------------------

async def list_life_entries_handler(kind: str | None = None,
                                    limit: int = 20) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..life_data import KINDS, LifeEntry, entry_out

    if kind is not None and kind not in KINDS:
        return {"error": f"kind must be one of {', '.join(KINDS)}"}
    stmt = select(LifeEntry).where(LifeEntry.user_id == owner_id)
    if kind:
        stmt = stmt.where(LifeEntry.kind == kind)
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(stmt.order_by(desc(LifeEntry.created_at))
                                 .limit(_cap(limit)))).scalars().all()
    return {"entries": [entry_out(r) for r in rows], "count": len(rows)}


list_life_entries_tool = ToolDefinition(
    name="list_life_entries",
    description="List the user's life entries: reminders, expenses, income, shopping, places, health notes.",
    parameters={"type": "object", "properties": {
        "kind": {"type": "string",
                 "enum": ["reminder", "expense", "income", "shopping",
                          "place", "health"]},
        "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 50}},
        "required": [], "additionalProperties": False},
    handler=list_life_entries_handler, capabilities=["life_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def add_life_entry_handler(kind: str, title: str, note: str = "",
                                 amount: float | None = None,
                                 currency: str = "",
                                 due_at: str | None = None) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..life_data import LifeEntry, entry_out, validate_entry

    try:
        clean_kind, clean_title, clean_amount, clean_currency = validate_entry(
            kind, title, amount, currency)
    except ValueError as exc:
        return {"error": str(exc)}
    due = None
    if due_at:
        try:
            due = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
        except ValueError:
            return {"error": "due_at must be an ISO date/time"}
        if due.tzinfo is not None:
            due = due.astimezone(UTC).replace(tzinfo=None)
    async with AsyncSessionLocal() as db:
        entry = LifeEntry(user_id=owner_id, kind=clean_kind,
                          title=clean_title, note=(note or "").strip()[:2000],
                          amount=clean_amount, currency=clean_currency,
                          due_at=due)
        db.add(entry)
        await db.commit()
        await db.refresh(entry)
        return {"ok": True, "entry": entry_out(entry)}


add_life_entry_tool = ToolDefinition(
    name="add_life_entry",
    description="Add a life entry for the user: a reminder, expense, income, shopping item, place or health note. Requires user approval.",
    parameters={"type": "object", "properties": {
        "kind": {"type": "string",
                 "enum": ["reminder", "expense", "income", "shopping",
                          "place", "health"]},
        "title": {"type": "string"}, "note": {"type": "string"},
        "amount": {"type": "number"}, "currency": {"type": "string"},
        "due_at": {"type": "string", "description": "ISO date/time"}},
        "required": ["kind", "title"], "additionalProperties": False},
    handler=add_life_entry_handler, capabilities=["life_write"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


# ---------------------------------------------------------------------------
# Budgets, models, connectors, agents/skills (read-only status)
# ---------------------------------------------------------------------------

async def budget_status_handler() -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..budgets import load_policy, spend_status

    async with AsyncSessionLocal() as db:
        return {"ok": True, "spend": await spend_status(db, owner_id),
                "policy": await load_policy(db, owner_id)}


budget_status_tool = ToolDefinition(
    name="budget_status",
    description="Show the user's AI spend so far and their budget caps. Read-only; budgets are changed by the user in Settings.",
    parameters={"type": "object", "properties": {},
                "required": [], "additionalProperties": False},
    handler=budget_status_handler, capabilities=["budgets_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def list_models_status_handler(limit: int = 50) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from .. import llm

    async with AsyncSessionLocal() as db:
        models = await llm.list_models(db, user_id=owner_id)
    out = []
    for model in models[:_cap(limit, 50, 100)]:
        provider = getattr(model, "provider_id", "") or \
            getattr(model, "provider", "")
        can_drive = bool(getattr(getattr(model, "capabilities", None),
                                 "tools", False))
        if provider == "anthropic" and not can_drive:
            # Native Claude tool use covers every offered Sangam tool
            # (P9-AGENT-LIVE), not charts only.
            from ..providers.anthropic import anthropic_chat_efforts

            can_drive = bool(anthropic_chat_efforts(
                getattr(model, "litellm_id", None) or model.id))
        out.append({
            "id": model.id, "name": model.name, "provider": provider,
            "can_drive_tools": can_drive,
            "note": ("Can drive Sangam tools live." if can_drive else
                     "Chat only in Sangam (no native tool calling; the "
                     "structured fallback still lets it request actions)."),
        })
    return {"models": out, "count": len(out)}


list_models_status_tool = ToolDefinition(
    name="list_models_status",
    description="List the user's connected/local models and whether each can drive Sangam tools live or is chat only. Never shows keys.",
    parameters={"type": "object", "properties": {
        "limit": {"type": "integer", "default": 50, "minimum": 1, "maximum": 100}},
        "required": [], "additionalProperties": False},
    handler=list_models_status_handler, capabilities=["models_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def list_connectors_status_handler() -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..api_routes.connectors_routes import list_connectors

    async with AsyncSessionLocal() as db:
        payload = await list_connectors(db=db, user=SimpleNamespace(id=owner_id))
    connectors = [{
        "name": c.get("name", ""), "label": c.get("label", ""),
        "connected": bool(c.get("connected")),
        "configured": bool(c.get("configured")),
        "backend": c.get("backend", ""),
    } for c in payload.get("connectors", [])]
    return {"connectors": connectors, "count": len(connectors)}


list_connectors_status_tool = ToolDefinition(
    name="list_connectors_status",
    description="List connectors and whether each is connected for the user. Read-only; connecting stays a user action.",
    parameters={"type": "object", "properties": {},
                "required": [], "additionalProperties": False},
    handler=list_connectors_status_handler, capabilities=["connectors_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def list_agents_skills_handler(limit: int = 20) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..models import CustomAgent

    async with AsyncSessionLocal() as db:
        agents = (await db.execute(
            select(CustomAgent).where(CustomAgent.user_id == owner_id)
            .order_by(desc(CustomAgent.created_at)).limit(_cap(limit)))
        ).scalars().all()
    skills: list[dict[str, Any]] = []
    try:
        from ..skills.registry import get_registry

        skills = [{"id": s.id, "name": s.name,
                   "description": (s.description or "")[:200]}
                  for s in list(get_registry().skills.values())[:_cap(limit)]]
    except Exception:  # noqa: BLE001 — skills list degrades, agents still answer
        skills = []
    return {
        "agents": [{"id": a.id, "name": a.name,
                    "description": (a.description or "")[:200],
                    "model_id": a.model_id} for a in agents],
        "skills": skills,
        "count": len(agents),
    }


list_agents_skills_tool = ToolDefinition(
    name="list_agents_skills",
    description="List the user's saved agents and the available skills.",
    parameters={"type": "object", "properties": {
        "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 50}},
        "required": [], "additionalProperties": False},
    handler=list_agents_skills_handler, capabilities=["agents_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


# ---------------------------------------------------------------------------
# Voice, publish, evals (ask-tier writes)
# ---------------------------------------------------------------------------

async def speak_text_handler(text: str, voice: str | None = None) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    if not (text or "").strip():
        return {"error": "text is required"}
    import asyncio

    from ..voice import service as voice_service

    try:
        audio, mime = await asyncio.to_thread(
            voice_service.synthesize, text[:4000], voice)
    except Exception as exc:  # noqa: BLE001 — honest engine error to the model
        return {"error": f"Voice is not available right now: {exc}"}
    from ..api_routes.media_routes import save_media_file
    from ..budgets import record_usage

    ext = "wav" if "wav" in mime else mime.rsplit("/", 1)[-1] or "wav"
    attachment = save_media_file(audio, f"speech.{ext}", mime,
                                 owner_id=owner_id)
    async with AsyncSessionLocal() as db:
        # Engine price is not reported to Sangam — unknown, never invented.
        await record_usage(db, owner_id, modality="voice_tts",
                           provider="voice",
                           input_tokens=max(1, len(text) // 4),
                           estimated_cost_usd=None)
    return {"ok": True,
            "audio": {"id": attachment.id, "url": attachment.url,
                      "filename": attachment.filename,
                      "mime_type": attachment.mime_type},
            "note": "Speech saved to the user's media."}


speak_text_tool = ToolDefinition(
    name="speak_text",
    description="Read text aloud: synthesise speech and save it as an audio file for the user. Requires user approval.",
    parameters={"type": "object", "properties": {
        "text": {"type": "string"}, "voice": {"type": "string"}},
        "required": ["text"], "additionalProperties": False},
    handler=speak_text_handler, capabilities=["voice_tts"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True, cost_tier="compute")


async def publish_artifact_handler(artifact_id: str,
                                   expires_in_hours: int = 168) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..distribution import (
        MAX_SNAPSHOT_CHARS,
        PAGE_TOKEN_PREFIX,
        PublishedPage,
        issue_token,
    )
    from ..models import Artifact, ArtifactVersion
    from ..token_hash import hash_token

    hours = max(0, min(int(expires_in_hours or 168), 24 * 365))
    async with AsyncSessionLocal() as db:
        artifact = await db.get(Artifact, artifact_id)
        if artifact is None or artifact.user_id != owner_id:
            return {"error": "Artifact not found"}
        version = (await db.execute(
            select(ArtifactVersion)
            .where(ArtifactVersion.artifact_id == artifact.id)
            .order_by(desc(ArtifactVersion.version)).limit(1))
        ).scalar_one_or_none()
        content = version.content if version else ""
        if not content.strip():
            return {"error": "There is no content to publish."}
        if len(content) > MAX_SNAPSHOT_CHARS:
            return {"error": "This content is too large to publish."}
        content_type = {"html": "html", "code": "code",
                        "doc": "markdown"}.get(artifact.type or "doc", "text")
        raw_token = issue_token(PAGE_TOKEN_PREFIX)
        expires_at = None if hours == 0 else \
            datetime.now(UTC) + timedelta(hours=hours)
        page = PublishedPage(
            user_id=owner_id, kind="artifact", source_id=artifact.id,
            title=artifact.title[:200], description="",
            content_type=content_type, language=artifact.language,
            content=content, token_hash=hash_token(raw_token),
            expires_at=expires_at)
        db.add(page)
        await db.commit()
        await db.refresh(page)
        return {"ok": True,
                "page": {"id": page.id, "title": page.title,
                         "expires_at": expires_at.isoformat()
                         if expires_at else None},
                # Fragment keeps the token out of server logs/referrers;
                # shown once, only its hash is stored.
                "url": f"/api/public/page#{raw_token}",
                "note": "Anyone with this link can view the page until "
                        "it expires or is revoked."}


publish_artifact_tool = ToolDefinition(
    name="publish_artifact",
    description="Publish one of the user's artifacts as a shareable page link (expires; revocable). This makes content visible to anyone with the link. Requires user approval.",
    parameters={"type": "object", "properties": {
        "artifact_id": {"type": "string"},
        "expires_in_hours": {"type": "integer", "default": 168,
                             "minimum": 0, "maximum": 8760}},
        "required": ["artifact_id"], "additionalProperties": False},
    handler=publish_artifact_handler, capabilities=["publish"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


async def list_eval_tasks_handler(limit: int = 20) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    from ..models import EvalTask

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(EvalTask).where(EvalTask.user_id == owner_id)
            .order_by(desc(EvalTask.created_at)).limit(_cap(limit)))
        ).scalars().all()
    return {"eval_tasks": [{"id": t.id, "name": t.name,
                            "approved": bool(t.approved)} for t in rows],
            "count": len(rows)}


list_eval_tasks_tool = ToolDefinition(
    name="list_eval_tasks",
    description="List the user's eval tasks and whether each is approved to run.",
    parameters={"type": "object", "properties": {
        "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 50}},
        "required": [], "additionalProperties": False},
    handler=list_eval_tasks_handler, capabilities=["evals_read"],
    category="general", safety_level="safe", read_only=True,
    requires_confirmation=False)


async def create_eval_task_handler(name: str, prompt: str,
                                   expected_contains: str | None = None) -> dict[str, Any]:
    owner_id = _owner()
    if not owner_id:
        return {"error": _OWNER_ERROR}
    if not (name or "").strip() or not (prompt or "").strip():
        return {"error": "name and prompt are required"}
    from ..models import EvalTask

    async with AsyncSessionLocal() as db:
        task = EvalTask(user_id=owner_id, name=name.strip()[:120],
                        prompt=prompt,
                        expected_contains=(expected_contains or None),
                        approved=False)
        db.add(task)
        await db.commit()
        await db.refresh(task)
        return {"ok": True,
                "eval_task": {"id": task.id, "name": task.name,
                              "approved": False},
                "note": "Created unapproved: it will not run or spend "
                        "anything until the user approves it."}


create_eval_task_tool = ToolDefinition(
    name="create_eval_task",
    description="Create an eval task (a prompt to test models against). It is created unapproved and never runs or spends until the user approves. Requires user approval.",
    parameters={"type": "object", "properties": {
        "name": {"type": "string"}, "prompt": {"type": "string"},
        "expected_contains": {"type": "string"}},
        "required": ["name", "prompt"], "additionalProperties": False},
    handler=create_eval_task_handler, capabilities=["evals_write"],
    category="general", safety_level="caution", read_only=False,
    requires_confirmation=True)


FEATURE_TOOLS = [
    memory_recall_tool, memory_save_tool, knowledge_search_tool,
    search_chats_tool, list_notes_tool, create_note_tool,
    list_artifacts_tool, create_artifact_tool, list_automations_tool,
    create_automation_tool, list_life_entries_tool, add_life_entry_tool,
    budget_status_tool, list_models_status_tool,
    list_connectors_status_tool, list_agents_skills_tool, speak_text_tool,
    publish_artifact_tool, list_eval_tasks_tool, create_eval_task_tool,
]
