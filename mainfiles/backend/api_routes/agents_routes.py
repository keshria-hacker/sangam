"""
api_routes/agents_routes.py — Agent Hub: custom agents CRUD + runs (Phase 3).

Sangam-native; no external product names in the API.
"""
import asyncio
import json

from backend.run_guardrails import (
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    release_run_idempotency,
    set_run_idempotency_resource,
    settle_and_release_claim,
)
from backend.single_call_once import (
    CrossLoopLock,
    KeyedIn,
    PreEffectRefusal,
    run_create_once,
)
from backend.run_history import (
    RunOutcome,
    append_step,
    begin_run,
    close_run,
    plain_run_error,
    replay_stream_events,
    step_to_dict,
)
from backend.conditional_json import (
    conditional_json,
    light_fingerprint_etag,
    not_modified,
    presented_etags,
)
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StrictBool, field_validator
from sqlalchemy import case, func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from .. import llm
from ..agent_access import _get_owned  # noqa: F401 — re-export (Q3-PERF)
from ..agent_depth import (
    APPROVAL_POLICIES as DEPTH_POLICIES,
)
from ..agent_depth import (
    agent_snapshot,
    clean_skill_names,
    clean_str_list,
    effective_tools,
    export_bundle,
    parse_json_list,
    route_agents,
    skill_context,
    validate_bundle,
)
from ..agent_depth2 import (
    DIARY_KINDS,
    SHARE_VISIBILITIES,
    clean_avatar,
    diary_context,
    freshness_report,
    new_share_token,
    share_card,
    skill_graph,
    two_axis_review,
)
from ..agent_templates import agent_to_dict
from ..auth import get_current_user
from ..code_agent import CHAT_AGENT_TOOLS, CODE_AGENT_TOOLS, run_agent
from ..database import get_db
from ..models import (
    AgentRun,
    CustomAgent,
    CustomAgentDiaryEntry,
    CustomAgentKnowledgeSource,
    CustomAgentVersion,
    ModelSkillBinding,
    Project,
    ProjectFile,
    UploadedFile,
)
from ..security import hash_share_token, is_hashed_share_token
from .common import public_router, router

ALL_TOOLS = sorted(set(CHAT_AGENT_TOOLS) | set(CODE_AGENT_TOOLS))

# SG-0720 (D-WF2-3): per-source excerpt cap and total knowledge budget
# for the context block prepended to a custom agent's system prompt.
AGENT_KNOWLEDGE_SOURCE_CHARS = 2000
AGENT_KNOWLEDGE_TOTAL_CHARS = 8000
KNOWLEDGE_SOURCE_KINDS = {"file", "project", "notebook"}


APPROVAL_POLICIES = DEPTH_POLICIES  # + read_only (P8-AGENT-1)

# P51B23-B: plain words for the approval policy, stored canonical
# (the project-task/artifact precedent). "Ask me first" used to be
# refused with the jargon list; junk still refuses naming choices.
_APPROVAL_WORDS = {
    "default": "default", "normal": "default",
    "standard": "default",
    "automatic": "automatic", "auto": "automatic",
    "never ask": "automatic", "never": "automatic",
    "dont ask": "automatic", "do not ask": "automatic",
    "always ask": "always_ask", "ask": "always_ask",
    "ask me": "always_ask", "ask me first": "always_ask",
    "read only": "read_only", "readonly": "read_only",
    "look only": "read_only",
}


def _clean_approval_policy(value) -> str | None:
    word = " ".join(
        str(value or "default").strip().lower()
        .replace("-", " ").replace("_", " ").replace("'", "")
        .split())
    return _APPROVAL_WORDS.get(word)

# P44-AUTO-AGENT: serialise the check-then-write agent mutations
# that different intents can still race (knowledge-source attach
# upsert, share rotate, config_version bump + snapshot, import/
# duplicate name-suffix allocation). In-process, like the chain
# busy guard (single-process desktop shape); same-intent twins are
# claimed durably by run_create_once before produce.
_AGENT_MUTATION_LOCK = CrossLoopLock()

async def _allocate_agent_name(db, user_id: str, base: str,
                               style: str) -> str:
    """First free agent name for ``base`` (FIX16-SPEED).

    The old allocation queried one FULL CustomAgent row (system
    prompt included) per suffix tried — importing/duplicating when
    50 copies already existed cost 51 queries — and a 100-char base
    truncated the suffix away entirely, so the loop re-queried the
    same taken name forever. One light name-only query now, and the
    base is truncated to fit the suffix instead of the other way
    round. Names for bases under the cap are byte-identical to
    before ("Name", "Name (2)" / "Name copy", "Name copy 2").
    """
    base = base[:100]
    prefix = base[:80].replace("\\", "\\\\").replace(
        "%", "\\%").replace("_", "\\_")
    taken = set((await db.scalars(select(CustomAgent.name).where(
        CustomAgent.user_id == user_id,
        CustomAgent.name.like(prefix + "%", escape="\\")))).all())
    if base not in taken:
        return base
    suffix = 2
    while True:
        tail = f" ({suffix})" if style == "paren" else f" {suffix}"
        candidate = base[:100 - len(tail)] + tail
        if candidate not in taken:
            return candidate
        suffix += 1



class AgentIn(KeyedIn):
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
    # FIX47-B: MCP exposure must not turn on from "yes"/1.
    mcp_enabled: StrictBool = False
    # P8-AGENT-1: bound skills, tags, suggested prompts.
    skill_names: list[str] | None = None
    tags: list[str] | None = None
    suggested_prompts: list[str] | None = None
    # P8-AGENT-2 workspace-agent shape (share state has its own
    # endpoints; it is never set through the general form).
    avatar_initials: str | None = Field(default=None, max_length=4)
    avatar_color: str | None = Field(default=None, max_length=16)
    background: str | None = Field(default=None, max_length=32)
    voice_id: str | None = Field(default=None, max_length=64)


class AgentRunIn(BaseModel):
    # P33-AUTO-AGENT: bounded like delegate (20k) — an unbounded
    # task was a flood the estimate/loop had to swallow whole.
    task: str = Field(min_length=1, max_length=20000)
    # SG-0045 (D-P0X-7): per-run model override from the Hub run-panel
    # picker. None means the agent's saved model (or the default).
    model: str | None = None
    # P3-3: the id of the run this run resumes (from POST
    # /runs/{id}/resume). Recorded as a RunResumeLink once the new
    # run starts; the old run keeps its checkpointed steps.
    resumed_from: str | None = None
    # P33-AUTO-AGENT: one key per user intent; a replay re-streams
    # the original run's stored steps instead of running again.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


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


def _agent_tool_names(agent) -> list[str]:
    """Stored tool list, fail-closed (FIX4-JARVIS).

    Empty/absent means the default chat tools (creation semantics).
    A corrupt stored list — broken JSON, a non-list, unhashable
    entries — used to fall back to the FULL default tool set, so a
    restricted agent silently gained every tool. It now refuses
    plainly until the agent is fixed, like a corrupt cost cap.
    """
    raw = agent.tool_names
    if not raw:
        return list(CHAT_AGENT_TOOLS)
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        raise ValueError(
            "This agent's tool list is damaged, so the task was "
            "not started. Fix it in the agent settings.") from None
    if not isinstance(parsed, list) or not all(
            isinstance(t, str) for t in parsed):
        raise ValueError(
            "This agent's tool list is damaged, so the task was "
            "not started. Fix it in the agent settings.")
    known = [t for t in parsed if t in ALL_TOOLS]
    if parsed and not known:
        # FIX32-BACKEND: a non-empty list naming only unknown
        # tools (renamed/removed in an upgrade, a typo'd import)
        # fell back to the FULL default set — the fail-open twin
        # of the corrupt-list case above. Empty stays default
        # (creation semantics); unknown-only refuses plainly.
        raise ValueError(
            "This agent's tool list names no known tools, so the "
            "task was not started. Fix it in the agent settings.")
    return known or list(CHAT_AGENT_TOOLS)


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
    policy = _clean_approval_policy(payload.approval_policy)
    if policy is None:
        raise HTTPException(
            status_code=422,
            detail="Approval must be one of: default, automatic, "
                   "always ask, or read only.")
    # FIX16: whitespace-only name trimmed to "" and saved — a
    # nameless agent in every list/picker. Refuse plainly.
    if not payload.name.strip():
        raise HTTPException(status_code=422,
                            detail="Enter an agent name.")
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
    for key, value in clean_avatar(
            agent.name, payload.avatar_initials, payload.avatar_color,
            payload.background, payload.voice_id).items():
        setattr(agent, key, value)


def _pat_agent_guard(request, *, mcp_enabled=False,
                     approval_policy="default") -> None:
    """FIX24-SEC: a PAT may draft an ordinary agent for the owner
    to review, but it may not expose one as an MCP server (the
    endpoint executes the agent's tools for whoever holds a
    credential) nor set the approval policy to automatic (no tool
    ever asks — self-granted execution authority, the
    requireApproval-settings precedent). Session-only shapes;
    create/update/import/duplicate/restore all pass here."""
    from ..account_security import request_is_pat

    if not request_is_pat(request):
        return
    if mcp_enabled:
        raise HTTPException(
            status_code=403,
            detail="An API token cannot expose an agent as an MCP "
                   "server — the owner must switch that on in a "
                   "signed-in session.")
    if _clean_approval_policy(approval_policy) == "automatic":
        raise HTTPException(
            status_code=403,
            detail="An API token cannot set an agent to run tools "
                   "without asking — the owner must choose that "
                   "in a signed-in session.")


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

    FIX9-SPEED: sources resolve in a handful of batched queries
    (was one per file source, three per project/notebook) and text
    columns are substr-capped in SQL (was the full extracted text
    of every file for a 2,000-char excerpt). The cap is generous
    (8,192) and a whitespace-heavy text whose stripped excerpt
    could reach past it falls back to the full read for that one
    source, so excerpts stay byte-identical.
    """
    rows = (await db.execute(
        select(CustomAgentKnowledgeSource)
        .where(CustomAgentKnowledgeSource.agent_id == agent.id,
               CustomAgentKnowledgeSource.user_id == user_id)
        .order_by(CustomAgentKnowledgeSource.created_at, CustomAgentKnowledgeSource.id)
    )).scalars().all()
    if not rows or budget <= 0:
        return []
    from ..models import Notebook, NotebookNote, NotebookSource

    fetch = AGENT_KNOWLEDGE_SOURCE_CHARS * 4 + 192

    def capped(column):
        return func.substr(column, 1, fetch), func.length(column)

    file_refs = [r.ref for r in rows if r.kind == "file"]
    project_refs = [r.ref for r in rows if r.kind == "project"]
    notebook_refs = [r.ref for r in rows if r.kind == "notebook"]

    files: dict[str, tuple] = {}
    if file_refs:
        text, text_len = capped(UploadedFile.extracted_text)
        for row in (await db.execute(select(
                UploadedFile.id, UploadedFile.filename, text, text_len)
                .where(UploadedFile.id.in_(file_refs),
                       UploadedFile.owner_id == user_id,
                       UploadedFile.deletion_pending.is_(False)))).all():
            files[row[0]] = row[1:]

    projects: dict[str, str] = {}
    project_parts: dict[str, list] = {}
    project_truncated: set[str] = set()
    if project_refs:
        for pid, name in (await db.execute(select(Project.id, Project.name)
                .where(Project.id.in_(project_refs),
                       Project.user_id == user_id))).all():
            projects[pid] = name
        if projects:
            links = (await db.execute(select(
                ProjectFile.project_id, ProjectFile.file_id).where(
                ProjectFile.project_id.in_(list(projects))))).all()
            file_ids = list({fid for _pid, fid in links})
            pfiles: dict[str, tuple] = {}
            if file_ids:
                text, text_len = capped(UploadedFile.extracted_text)
                for row in (await db.execute(select(
                        UploadedFile.id, UploadedFile.filename,
                        text, text_len).where(
                        UploadedFile.id.in_(file_ids),
                        UploadedFile.owner_id == user_id,
                        UploadedFile.deletion_pending.is_(False)))).all():
                    pfiles[row[0]] = row[1:]
            # Preserve the old scan order of the files query: parts
            # follow pfiles insertion order within each project.
            # FIX26-B: one pass over pfiles (was projects x files).
            projects_by_file: dict[str, list[str]] = {}
            for pid, fid in links:
                projects_by_file.setdefault(fid, []).append(pid)
                project_parts.setdefault(pid, [])
            for fid, (filename, text, text_len) in pfiles.items():
                if not text:
                    continue
                for pid in projects_by_file.get(fid, ()):
                    if text_len and text_len > fetch:
                        project_truncated.add(pid)
                    project_parts[pid].append(f"{filename}:\n{text}")

    notebooks: dict[str, str] = {}
    notebook_parts: dict[str, list] = {}
    notebook_truncated: set[str] = set()
    if notebook_refs:
        for nid, name in (await db.execute(select(Notebook.id, Notebook.name)
                .where(Notebook.id.in_(notebook_refs),
                       Notebook.user_id == user_id))).all():
            notebooks[nid] = name
        if notebooks:
            text, text_len = capped(NotebookNote.content)
            notes_by: dict[str, list] = {}
            for row in (await db.execute(select(
                    NotebookNote.notebook_id, NotebookNote.title,
                    text, text_len).where(
                    NotebookNote.notebook_id.in_(list(notebooks)),
                    NotebookNote.user_id == user_id))).all():
                if row[2]:
                    if row[3] and row[3] > fetch:
                        notebook_truncated.add(row[0])
                    notes_by.setdefault(row[0], []).append(
                        f"{row[1]}:\n{row[2]}")
            text, text_len = capped(NotebookSource.summary_text)
            sources_by: dict[str, list] = {}
            for row in (await db.execute(select(
                    NotebookSource.notebook_id, text, text_len).where(
                    NotebookSource.notebook_id.in_(list(notebooks)),
                    NotebookSource.user_id == user_id))).all():
                if row[1]:
                    if row[2] and row[2] > fetch:
                        notebook_truncated.add(row[0])
                    sources_by.setdefault(row[0], []).append(row[1])
            for nid in notebooks:
                notebook_parts[nid] = (notes_by.get(nid, [])
                                       + sources_by.get(nid, []))

    async def full_text(source) -> str | None:
        """Rare fallback: the exact pre-FIX9 full read, only when a
        capped fetch cannot prove the stripped excerpt."""
        if source.kind == "file":
            row = await db.scalar(select(UploadedFile).where(
                UploadedFile.id == source.ref,
                UploadedFile.owner_id == user_id,
                UploadedFile.deletion_pending.is_(False)))
            return None if row is None else (row.extracted_text or "")
        if source.kind == "project":
            file_ids = (await db.scalars(select(ProjectFile.file_id).where(
                ProjectFile.project_id == source.ref))).all()
            parts = []
            if file_ids:
                full = (await db.execute(select(UploadedFile).where(
                    UploadedFile.id.in_(file_ids),
                    UploadedFile.owner_id == user_id,
                    UploadedFile.deletion_pending.is_(False)))).scalars().all()
                parts = [f"{f.filename}:\n{f.extracted_text}"
                         for f in full if f.extracted_text]
            return "\n\n".join(parts)
        notes = (await db.execute(select(NotebookNote).where(
            NotebookNote.notebook_id == source.ref,
            NotebookNote.user_id == user_id))).scalars().all()
        sources = (await db.execute(select(NotebookSource).where(
            NotebookSource.notebook_id == source.ref,
            NotebookSource.user_id == user_id))).scalars().all()
        parts = [f"{n.title}:\n{n.content}" for n in notes if n.content]
        parts += [s.summary_text for s in sources if s.summary_text]
        return "\n\n".join(parts)

    out: list[dict] = []
    remaining = budget
    for source in rows:
        if remaining <= 0:
            break
        truncated = False
        if source.kind == "file":
            found = files.get(source.ref)
            if found is None:
                continue
            title, text, text_len = found
            text = text or ""
            truncated = bool(text_len and text_len > fetch)
        elif source.kind == "project":
            if source.ref not in projects:
                continue
            title = projects[source.ref]
            text = "\n\n".join(project_parts.get(source.ref, []))
            truncated = source.ref in project_truncated
        elif source.kind == "notebook":
            if source.ref not in notebooks:
                continue
            title = notebooks[source.ref]
            text = "\n\n".join(notebook_parts.get(source.ref, []))
            truncated = source.ref in notebook_truncated
        else:
            continue
        cap = min(AGENT_KNOWLEDGE_SOURCE_CHARS, remaining)
        stripped = text.strip()
        if truncated and len(stripped) < cap:
            # Whitespace ate the capped fetch; the true excerpt may
            # sit past it. Exact full read for this source only.
            exact = await full_text(source)
            if exact is None:
                continue
            stripped = exact.strip()
        if not stripped:
            continue
        out.append({"kind": source.kind, "ref": source.ref, "title": title,
                    "text": stripped[:cap]})
        remaining -= min(len(stripped), cap)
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
    # FIX44-D: id-only ownership + light columns (the whole agent
    # and each source's user_id hauled for a five-field list).
    owned_id = await _owned_agent_id(db, agent_id, current_user.id)
    rows = (await db.execute(
        select(CustomAgentKnowledgeSource.id,
               CustomAgentKnowledgeSource.agent_id,
               CustomAgentKnowledgeSource.kind,
               CustomAgentKnowledgeSource.ref,
               CustomAgentKnowledgeSource.created_at)
        .where(CustomAgentKnowledgeSource.agent_id == owned_id,
               CustomAgentKnowledgeSource.user_id == current_user.id)
        .order_by(CustomAgentKnowledgeSource.created_at, CustomAgentKnowledgeSource.id)
    )).all()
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
    # P44-AUTO-AGENT: the upsert check and insert are one critical
    # section — concurrent attaches used to insert duplicate rows.
    # first() (not scalar) also survives duplicates written before
    # this guard instead of crashing on them.
    async with _AGENT_MUTATION_LOCK:
        existing = (await db.scalars(select(CustomAgentKnowledgeSource).where(
            CustomAgentKnowledgeSource.agent_id == agent.id,
            CustomAgentKnowledgeSource.kind == kind,
            CustomAgentKnowledgeSource.ref == payload.ref.strip())
            .order_by(CustomAgentKnowledgeSource.created_at,
                      CustomAgentKnowledgeSource.id))).first()
        if existing is not None:
            # Idempotent re-attach: the existing row, with 200.
            return JSONResponse(_knowledge_source_out(existing),
                                status_code=200)
        source = CustomAgentKnowledgeSource(
            agent_id=agent.id, user_id=current_user.id, kind=kind,
            ref=payload.ref.strip())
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
    """List the caller's custom agents.

    FIX36-D: light list — the hub cards and delegate picker read
    name/description/tools/skills/tags/prompts and load the chosen
    agent whole from the detail route to edit it, but every row
    hauled and shipped system_prompt (unbounded Text; 100 agents
    in the bench: 1.05 MB payload). ``system_prompt`` is omitted,
    not emptied; the detail route still returns it.
    """
    rows = (await db.execute(
        select(
            CustomAgent.id, CustomAgent.name, CustomAgent.description,
            literal(None).label("system_prompt"), CustomAgent.model_id,
            CustomAgent.tool_names, CustomAgent.max_steps,
            CustomAgent.approval_policy, CustomAgent.cost_budget,
            CustomAgent.mcp_enabled, CustomAgent.skill_names,
            CustomAgent.tags, CustomAgent.suggested_prompts,
            CustomAgent.config_version, CustomAgent.avatar_initials,
            CustomAgent.avatar_color, CustomAgent.background,
            CustomAgent.voice_id, CustomAgent.share_visibility,
            CustomAgent.created_at, CustomAgent.updated_at)
        .where(CustomAgent.user_id == current_user.id)
        .order_by(CustomAgent.updated_at.desc())
    )).all()
    out = []
    for row in rows:
        item = agent_to_dict(row)
        item.pop("system_prompt", None)
        out.append(item)
    return out


@router.post("/agents")
async def create_agent(payload: AgentIn, request: Request,
                       db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    """Create a custom agent.

    P44-AUTO-AGENT: one claimed intent per create — a double-click
    or lost response used to duplicate the agent (and its version
    snapshot). The approval-policy refusal is pre-effect, so it
    burns no intent; the exact prompt rides shown_once and the
    stored replay is secret-scrubbed. No model spend, so no budget
    reservation (nothing to gate)."""
    if not payload.name.strip():
        raise HTTPException(status_code=422,
                            detail="Enter an agent name.")
    if _clean_approval_policy(payload.approval_policy) is None:
        raise HTTPException(
            status_code=422,
            detail="Approval must be one of: default, automatic, "
                   "always ask, or read only.")
    _pat_agent_guard(request, mcp_enabled=payload.mcp_enabled,
                     approval_policy=payload.approval_policy)
    shown_once: dict = {}

    async def _produce():
        agent = CustomAgent(user_id=current_user.id,
                            name=payload.name.strip(), config_version=1)
        _apply_payload(agent, payload)
        db.add(agent)
        await db.flush()
        await _snapshot_version(db, agent)
        await db.commit()
        await db.refresh(agent)
        out = agent_to_dict(agent)
        shown_once.update(out)
        return out

    return await run_create_once(
        current_user.id, scope="agent-create", label="agent",
        kind="agent", key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200)



@router.get("/agents/skill-usage")
async def skill_usage(db: AsyncSession = Depends(get_db),
                      current_user=Depends(get_current_user)):
    """Which skills my agents bind, and which bindings are stale
    (skill not installed/enabled). Usage = bindings, honestly labelled."""
    from ..agent_depth import skill_refs

    # FIX13-PERF: two columns — hydrating every agent whole dragged
    # each system prompt/config along to count skill bindings.
    rows = (await db.execute(select(
        CustomAgent.name, CustomAgent.skill_names).where(
        CustomAgent.user_id == current_user.id))).all()
    counts: dict[str, list[str]] = {}
    for name, skill_names in rows:
        for sid in parse_json_list(skill_names):
            counts.setdefault(sid, []).append(name)
    refs = {r["id"]: r for r in skill_refs(sorted(counts))}
    return {"skills": [
        {"id": sid, "bound_agents": names, "bindings": len(names),
         "installed": refs[sid]["installed"], "version": refs[sid]["version"],
         "stale": not refs[sid]["installed"]}
        for sid, names in sorted(counts.items())]}


# ------------------------------------------------- P8-AGENT-2 depth
# Workspace-agent share shape, per-agent diary, per-model skill
# bindings, skill graph, registry freshness, dry-route preview and
# two-axis code review. Static paths are declared before
# /agents/{agent_id} so they are never swallowed by it.

async def _model_bound_skills(db: AsyncSession, user_id: str,
                              model_id: str | None) -> list[str]:
    if not model_id:
        return []
    row = await db.scalar(select(ModelSkillBinding).where(
        ModelSkillBinding.user_id == user_id,
        ModelSkillBinding.model_id == model_id))
    return parse_json_list(row.skill_names) if row else []


async def _owned_agent_id(db: AsyncSession, agent_id: str,
                          user_id: str) -> str:
    """Ownership check that hauls the id only (FIX44-D: the diary
    and knowledge-source lists loaded the whole agent — system
    prompt included — just to prove it exists). Same 404 as
    ``_get_owned`` for another account's agent."""
    owned = await db.scalar(select(CustomAgent.id).where(
        CustomAgent.id == agent_id, CustomAgent.user_id == user_id))
    if owned is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return owned


async def _diary_entries(db: AsyncSession, agent_id: str, user_id: str,
                         limit: int = 50) -> list:
    # FIX44-D: light columns, body substr-capped at the 4,000
    # write bound in SQL (legacy rows) — user_id never hauled.
    return list((await db.execute(
        select(CustomAgentDiaryEntry.id,
               CustomAgentDiaryEntry.agent_id,
               CustomAgentDiaryEntry.kind,
               CustomAgentDiaryEntry.title,
               func.substr(CustomAgentDiaryEntry.body, 1, 4000)
               .label("body"),
               CustomAgentDiaryEntry.created_at).where(
            CustomAgentDiaryEntry.agent_id == agent_id,
            CustomAgentDiaryEntry.user_id == user_id)
        .order_by(CustomAgentDiaryEntry.created_at.desc(),
                  CustomAgentDiaryEntry.id.desc()).limit(limit))).all())


def _diary_out(entry) -> dict:
    return {"id": entry.id, "agent_id": entry.agent_id, "kind": entry.kind,
            "title": entry.title, "body": entry.body,
            "created_at": entry.created_at.isoformat()
            if entry.created_at else None}


def _diary_writer(agent_id: str, user_id: str):
    """Async diary writer for the agent loop (own session: the run's
    request session is busy streaming)."""
    async def write(title: str, body: str) -> dict:
        from ..database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            entry = CustomAgentDiaryEntry(
                agent_id=agent_id, user_id=user_id, kind="note",
                title=title[:200], body=(body or "")[:4000])
            db.add(entry)
            await db.commit()
            await db.refresh(entry)
            return {"ok": True, "diary_entry_id": entry.id}
    return write


async def _record_run_diary(agent_id: str, user_id: str, task: str,
                            status: str) -> None:
    """Automatic run summary in the agent's diary (best effort)."""
    try:
        from ..database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            db.add(CustomAgentDiaryEntry(
                agent_id=agent_id, user_id=user_id, kind="run",
                title=f"Run {status}: {task[:160]}",
                body=f"Task: {task[:1000]}\nOutcome: {status}"))
            await db.commit()
    except Exception:  # noqa: BLE001 — diary never breaks a run record
        pass


@public_router.get("/agents/shared")
async def shared_agent_shell():
    """SB-08 shell: token rides in the fragment, POSTed below."""
    from ..share_pages import share_shell

    return share_shell("agent")


@public_router.post("/agents/shared")
async def shared_agent_card(request: Request,
                            db: AsyncSession = Depends(get_db)):
    """Public read-only card for a link-shared agent (no sign-in).

    SB-08: the token arrives in the POST body (fragment link),
    never the URL path, and the link must carry a live expiry —
    pre-SB-08 eternal/path links are dead. Only when the owner
    turned link sharing on; the card excludes the system prompt,
    tools, skills and knowledge (see share_card). Turning sharing
    off clears the token, so old links die at once.
    """
    from datetime import UTC, datetime

    from ..share_pages import invalid_share, read_share_token, share_json

    token = await read_share_token(request)
    if not token or len(token) > 200:
        return invalid_share("agent")
    agent = await db.scalar(select(CustomAgent).where(
        CustomAgent.share_token == hash_share_token(token),
        CustomAgent.share_visibility == "link"))
    if agent is None:
        return invalid_share("agent")
    expires = agent.share_expires_at
    if expires is None:
        return invalid_share("agent")
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= datetime.now(UTC):
        return invalid_share("agent")
    card = share_card(agent)
    card["expires_at"] = expires.isoformat()
    return share_json(card)


@router.get("/agents/skill-graph")
async def agent_skill_graph(db: AsyncSession = Depends(get_db),
                            current_user=Depends(get_current_user)):
    """Skill graph: skills, packs, my agents and model bindings as
    nodes/edges. Missing bound skills stay visible as missing."""
    from ..skills.packs import list_packs
    from ..skills.registry import get_registry

    # FIX26-B: first registry load + pack manifest reads are disk
    # work; keep them off the event loop.
    registry = await asyncio.to_thread(get_registry)
    skills = [{"id": s.id, "name": s.name,
               "dependencies": list(getattr(s, "dependencies", []) or [])}
              for s in registry.skills.values()]
    # FIX20-SPEED: light columns — the graph reads id/name/
    # skill_names only; full rows hauled every system prompt.
    agents = (await db.execute(select(
        CustomAgent.id, CustomAgent.name, CustomAgent.skill_names).where(
        CustomAgent.user_id == current_user.id))).all()
    bindings = (await db.execute(select(
        ModelSkillBinding.model_id, ModelSkillBinding.skill_names).where(
        ModelSkillBinding.user_id == current_user.id))).all()
    return skill_graph(
        skills=skills,
        agents=[{"id": a.id, "name": a.name,
                 "skill_names": parse_json_list(a.skill_names)}
                for a in agents],
        model_bindings=[{"model_id": b.model_id,
                         "skill_names": parse_json_list(b.skill_names)}
                        for b in bindings],
        packs=[{"name": p.name, "skills": p.skills, "enabled": p.enabled}
               for p in await asyncio.to_thread(list_packs)])


@router.get("/agents/registry-freshness")
async def registry_freshness(db: AsyncSession = Depends(get_db),
                             current_user=Depends(get_current_user)):
    """Local freshness check: pack pins vs on-disk versions and
    bound-but-missing skills. No network, nothing installed."""
    from ..skills.packs import list_packs
    from ..skills.registry import get_registry

    registry = await asyncio.to_thread(get_registry)
    # FIX20-SPEED: skill_names only (was full agents + bindings).
    agents = (await db.execute(select(CustomAgent.skill_names).where(
        CustomAgent.user_id == current_user.id))).all()
    bindings = (await db.execute(
        select(ModelSkillBinding.skill_names).where(
            ModelSkillBinding.user_id == current_user.id))).all()
    bound = [sid for a in agents for sid in parse_json_list(a.skill_names)]
    bound += [sid for b in bindings
              for sid in parse_json_list(b.skill_names)]
    return freshness_report(
        packs=[p.to_dict() for p in await asyncio.to_thread(list_packs)],
        skill_count=len(registry.skills), bound_skill_ids=bound,
        installed_skill_ids=set(registry.skills))


@router.post("/agents/registry-freshness/refresh")
async def registry_freshness_refresh(db: AsyncSession = Depends(get_db),
                                     current_user=Depends(get_current_user)):
    """Reload the local skill registry from disk, then re-check.
    Still local only — refreshing never fetches or installs."""
    from ..skills.registry import reload_registry

    # FIX26-B: full disk rescan + YAML parse of every skill ran
    # inline on the event loop.
    await asyncio.to_thread(reload_registry)
    return await registry_freshness(db, current_user)


class ModelSkillsIn(BaseModel):
    model_id: str = Field(min_length=1, max_length=128)
    skill_names: list[str] | None = None


@router.get("/agents/model-skills")
async def list_model_skills(db: AsyncSession = Depends(get_db),
                            current_user=Depends(get_current_user)):
    rows = (await db.scalars(select(ModelSkillBinding).where(
        ModelSkillBinding.user_id == current_user.id)
        .order_by(ModelSkillBinding.model_id))).all()
    return {"bindings": [{"model_id": r.model_id,
                          "skill_names": parse_json_list(r.skill_names)}
                         for r in rows]}


@router.put("/agents/model-skills")
async def put_model_skills(payload: ModelSkillsIn,
                           db: AsyncSession = Depends(get_db),
                           current_user=Depends(get_current_user)):
    """Bind skills to a model: every agent run resolving to that
    model gets these skills joined to the agent's own bindings."""
    model_id = payload.model_id.strip()
    skills = clean_skill_names(payload.skill_names)
    row = await db.scalar(select(ModelSkillBinding).where(
        ModelSkillBinding.user_id == current_user.id,
        ModelSkillBinding.model_id == model_id))
    if row is None:
        row = ModelSkillBinding(user_id=current_user.id, model_id=model_id)
        db.add(row)
    row.skill_names = json.dumps(skills)
    await db.commit()
    return {"model_id": model_id, "skill_names": skills}


@router.delete("/agents/model-skills/{model_id}")
async def delete_model_skills(model_id: str,
                              db: AsyncSession = Depends(get_db),
                              current_user=Depends(get_current_user)):
    row = await db.scalar(select(ModelSkillBinding).where(
        ModelSkillBinding.user_id == current_user.id,
        ModelSkillBinding.model_id == model_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Binding not found")
    await db.delete(row)
    await db.commit()
    return {"ok": True}


async def _route_candidates(db: AsyncSession, user_id: str) -> list[dict]:
    """FIX28-B: routing scores name/description/tags/skills/prompts
    only, but both route endpoints hydrated every agent whole and
    ran agent_to_dict over it — system_prompt (Text) and the tool
    list hauled+parsed per agent to rank five suggestions. Light
    columns + agent_to_dict's exact list parsing for the three
    scored list fields; suggestions are identical."""
    def _lst(raw):
        try:
            value = json.loads(raw) if raw else []
        except (ValueError, TypeError):
            value = []
        return value if isinstance(value, list) else []

    rows = (await db.execute(select(
        CustomAgent.id, CustomAgent.name, CustomAgent.description,
        CustomAgent.tags, CustomAgent.skill_names,
        CustomAgent.suggested_prompts).where(
        CustomAgent.user_id == user_id))).all()
    return [{"id": row.id, "name": row.name,
             "description": row.description, "tags": _lst(row.tags),
             "skill_names": _lst(row.skill_names),
             "suggested_prompts": _lst(row.suggested_prompts)}
            for row in rows]


class DryRouteIn(BaseModel):
    task: str = Field(min_length=1, max_length=2000)


@router.post("/agents/route/dry-run")
async def route_dry_run(payload: DryRouteIn,
                        db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    """Dry-route preview: who would run this, with what model, tools,
    skills and budget — without running anything."""
    if not payload.task.strip():
        raise HTTPException(
            status_code=422,
            detail="Describe the task so Sangam can suggest "
                   "an agent.")
    suggestions = route_agents(
        payload.task.strip(),
        await _route_candidates(db, current_user.id))
    preview = None
    agent = None
    if suggestions:
        # Only the chosen agent's preview fields are fetched (light
        # columns; system_prompt/share token stay in the DB).
        agent = (await db.execute(select(
            CustomAgent.id, CustomAgent.name, CustomAgent.model_id,
            CustomAgent.tool_names, CustomAgent.skill_names,
            CustomAgent.approval_policy, CustomAgent.max_steps,
            CustomAgent.cost_budget).where(
            CustomAgent.id == suggestions[0]["agent_id"],
            CustomAgent.user_id == current_user.id))).first()
    if suggestions and agent is not None:
        model_id = agent.model_id or await llm.default_model_id(
            db, user_id=current_user.id)
        try:
            tools = _agent_tool_names(agent)
        except ValueError:
            tools = []  # preview matches the fail-closed run
        bound = parse_json_list(agent.skill_names)
        model_bound = await _model_bound_skills(db, current_user.id, model_id)
        _block, applied, missing = skill_context(
            list(dict.fromkeys(bound + model_bound)))
        knowledge = await agent_knowledge_context(db, agent, current_user.id)
        diary = await _diary_entries(db, agent.id, current_user.id, limit=5)
        preview = {
            "agent_id": agent.id, "agent_name": agent.name,
            "model_id": model_id,
            "tools": effective_tools(agent.approval_policy, tools),
            "approval_policy": agent.approval_policy or "default",
            "max_steps": max(1, min(int(agent.max_steps or 8), 25)),
            "cost_budget": float(agent.cost_budget or 0.0),
            "skills_applied": applied, "skills_missing": missing,
            "model_bound_skills": model_bound,
            "knowledge_sources": len(knowledge),
            "diary_entries_used": len(diary),
        }
    return {"dry_run": True, "suggestions": suggestions,
            "would_run": preview,
            "note": "Preview only — nothing was run."}


class TwoAxisIn(KeyedIn):
    diff: str = Field(min_length=1, max_length=60000)
    spec: str = Field(min_length=1, max_length=8000)
    standards: str = Field(default="", max_length=8000)
    model: str | None = None


@router.post("/agents/code-review/two-axis")
async def code_review_two_axis(payload: TwoAxisIn,
                               db: AsyncSession = Depends(get_db),
                               current_user=Depends(get_current_user)):
    """Two-axis code review: Standards and Spec judged in parallel,
    reported side by side, never averaged into one score."""
    model_id = payload.model or await llm.default_model_id(
        db, user_id=current_user.id)
    shown_once: dict = {}

    async def _produce():
        if not model_id:
            raise PreEffectRefusal(422, "No model configured")

        async def complete(messages: list[dict]) -> str:
            # FIX15-BACKEND: both axes run in parallel; sharing the
            # request session across legs is concurrent AsyncSession
            # use (compare/multi-ask precedent: one session per leg).
            from ..database import AsyncSessionLocal

            parts: list[str] = []
            async with AsyncSessionLocal() as leg_db:
                async for chunk in llm.stream_completion(
                        model_id, messages, leg_db, temperature=0.3,
                        user_id=current_user.id):
                    parts.append(chunk if isinstance(chunk, str)
                                 else (getattr(chunk, "text", None) or ""))
            return "".join(parts)

        result = await two_axis_review(
            complete, diff=payload.diff, spec=payload.spec,
            standards=payload.standards)
        out = {"model_id": model_id, **result}
        shown_once.update(out)
        return out

    return await run_create_once(
        current_user.id, scope="agents-code-review-two-axis",
        label="code review", kind="agent",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=payload.diff + payload.spec + payload.standards,
        model_id=model_id, calls=2, output_tokens=4096)


class ShareIn(KeyedIn):
    visibility: str = Field(max_length=16)
    rotate: StrictBool = False  # FIX48-B
    days: int = 30  # SB-08 link lifetime, 1-90 (checked plainly)


@router.post("/agents/{agent_id}/share")
async def set_agent_share(agent_id: str, payload: ShareIn,
                          db: AsyncSession = Depends(get_db),
                          current_user=Depends(get_current_user)):
    """Turn link sharing on/off (or rotate the link). Off clears the
    token — every previously shared link stops working at once.

    P44-AUTO-AGENT: a rotate retry used to mint a fresh token,
    killing the link just shown. One claimed intent mints once;
    the share path rides shown_once (never stored, so a replay
    cannot re-show it) and different intents serialise on the
    mutation lock so two rotates cannot both show a live link.
    FIX5-SEC: the token is hashed at rest and shown once; turning
    sharing on again without rotate returns share_path=None (the
    existing link still works, it just cannot be re-shown — turn
    sharing off and on, or rotate, for a fresh link).
    SB-08: the link carries the token in its fragment (never the
    URL path) and expires after ``days`` (default 30); an expired
    or pre-SB-08 no-expiry link is replaced on the next share-on,
    never revived."""
    agent = await _get_owned(agent_id, current_user.id, db)
    visibility = (payload.visibility or "").strip().lower()
    if visibility not in SHARE_VISIBILITIES:
        raise HTTPException(
            status_code=422,
            detail="That sharing choice is not supported. "
            "Choose who can see this agent.")  # P51B62-B plain words
    if visibility == "link" and not 1 <= payload.days <= 90:
        raise HTTPException(
            status_code=422,
            detail="Share links last between 1 and 90 days. "
                   "Choose how many days the link should work.")
    shown_once: dict = {}

    async def _produce():
        from datetime import UTC, datetime, timedelta

        async with _AGENT_MUTATION_LOCK:
            fresh = await _get_owned(agent_id, current_user.id, db)
            fresh.share_visibility = visibility
            raw_token = None
            now = datetime.now(UTC)
            expires = fresh.share_expires_at
            if expires is not None and expires.tzinfo is None:
                expires = expires.replace(tzinfo=UTC)
            live = bool(fresh.share_token and expires and expires > now
                        and is_hashed_share_token(fresh.share_token))
            if visibility == "private":
                fresh.share_token = None
                fresh.share_expires_at = None
            elif payload.rotate or not live:
                # FIX5-SEC: only the hash is stored; the raw link
                # is shown once in this response, like every other
                # share token. It cannot be re-shown later.
                raw_token = new_share_token()
                fresh.share_token = hash_share_token(raw_token)
                fresh.share_expires_at = (
                    now + timedelta(days=payload.days)).replace(
                        tzinfo=None)
            await db.commit()
            await db.refresh(fresh)
            shown_once["share_path"] = (
                f"/api/agents/shared#{raw_token}" if raw_token else None)
            shown_once["share_expires_at"] = (
                fresh.share_expires_at.isoformat() + "Z"
                if fresh.share_expires_at else None)
            return {"agent_id": fresh.id,
                    "visibility": fresh.share_visibility}

    return await run_create_once(
        current_user.id, scope=f"agent-share:{agent.id}",
        label="share change", kind="agent",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200)


class DiaryIn(KeyedIn):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=4000)
    kind: str = Field(default="note", max_length=16)


@router.get("/agents/{agent_id}/diary")
async def list_diary(agent_id: str, db: AsyncSession = Depends(get_db),
                     current_user=Depends(get_current_user)):
    owned_id = await _owned_agent_id(db, agent_id, current_user.id)
    entries = await _diary_entries(db, owned_id, current_user.id)
    return {"entries": [_diary_out(e) for e in entries]}


@router.post("/agents/{agent_id}/diary", status_code=201)
async def add_diary(agent_id: str, payload: DiaryIn,
                    db: AsyncSession = Depends(get_db),
                    current_user=Depends(get_current_user)):
    agent = await _get_owned(agent_id, current_user.id, db)
    # P51B23-B: a whitespace title stored an empty diary entry.
    if not payload.title.strip():
        raise HTTPException(status_code=422,
                            detail="Give the diary entry a title.")
    kind = (payload.kind or "note").strip().lower()
    if kind not in DIARY_KINDS:
        raise HTTPException(
            status_code=422,
            detail="Diary kind must be one of: "
                   + ", ".join(sorted(DIARY_KINDS)) + ".")
    shown_once: dict = {}

    async def _produce():
        # Re-check ownership inside produce: a vanished agent is a
        # pre-effect refusal, not a burned intent.
        try:
            fresh = await _get_owned(agent_id, current_user.id, db)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, str(exc.detail)) from exc
        entry = CustomAgentDiaryEntry(
            agent_id=fresh.id, user_id=current_user.id, kind=kind,
            title=payload.title.strip(),
            body=(payload.body or "").strip())
        db.add(entry)
        await db.commit()
        await db.refresh(entry)
        out = _diary_out(entry)
        shown_once.update(out)
        return out

    return await run_create_once(
        current_user.id, scope=f"agent-diary:{agent.id}",
        label="diary entry", kind="agent",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once)


@router.delete("/agents/{agent_id}/diary/{entry_id}")
async def delete_diary(agent_id: str, entry_id: str,
                       db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    agent = await _get_owned(agent_id, current_user.id, db)
    entry = await db.get(CustomAgentDiaryEntry, entry_id)
    if not entry or entry.agent_id != agent.id \
            or entry.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Diary entry not found")
    await db.delete(entry)
    await db.commit()
    return {"ok": True}


@router.get("/agents/{agent_id}")
async def get_agent(agent_id: str, db: AsyncSession = Depends(get_db),
                    current_user=Depends(get_current_user)):
    return agent_to_dict(await _get_owned(agent_id, current_user.id, db))


@router.put("/agents/{agent_id}")
async def update_agent(agent_id: str, payload: AgentIn, request: Request,
                       db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    # P44-AUTO-AGENT: read-bump-snapshot is one critical section —
    # concurrent updates used to land on the same config_version
    # and lose a snapshot. The read is inside the lock so each
    # writer bumps the version the previous writer committed.
    _pat_agent_guard(request, mcp_enabled=payload.mcp_enabled,
                     approval_policy=payload.approval_policy)
    async with _AGENT_MUTATION_LOCK:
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
    # FIX23-E2E: journal the delete like automation/document/
    # note deletes — before this, undo after deleting an agent
    # undid an older action and the agent stayed gone.
    from ..undo_journal import agent_snapshot, journal_add
    entry = await journal_add(
        db, current_user.id, action="delete_agent",
        surface="work.agents",
        label=f"Deleted agent '{agent.name}'",
        inverse_kind="agent_restore",
        payload={"mode": "recreate", "agent_id": agent.id,
                 "agent": agent_snapshot(agent)},
        actor="user")
    await db.delete(agent)
    await db.commit()
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out



# ------------------------------------------------- P8-AGENT-1 depth
# Duplicate / bundle export-import (dry-run first) / config versions /
# run-quality stats / suggest-only routing. Bundles carry skill
# references only; import never installs code and never enables MCP.

class ImportIn(KeyedIn):
    bundle: dict
    name: str | None = Field(default=None, max_length=100)


class RouteIn(BaseModel):
    task: str = Field(min_length=1, max_length=2000)


@router.post("/agents/route")
async def route_task(payload: RouteIn, db: AsyncSession = Depends(get_db),
                     current_user=Depends(get_current_user)):
    """Which of my agents fits this task? Suggest-only, with reasons."""
    if not payload.task.strip():
        raise HTTPException(
            status_code=422,
            detail="Describe the task so Sangam can suggest "
                   "an agent.")
    return {"suggestions": route_agents(
        payload.task.strip(),
        await _route_candidates(db, current_user.id))}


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
async def import_agent(payload: ImportIn, request: Request,
                       db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    # P44-AUTO-AGENT: bundle validation is pre-effect (a refusal
    # burns no intent), then one claimed intent per import — a
    # retry used to create a second suffixed copy. Name-suffix
    # allocation serialises so different intents cannot both pick
    # the same suffix. Import still never enables MCP or sharing.
    clean, report = validate_bundle(payload.bundle, set(ALL_TOOLS))
    if clean is None:
        raise HTTPException(status_code=422,
                            detail=" ".join(report["errors"]) or "That agent file could not be read. Nothing was imported.")
    _pat_agent_guard(request, approval_policy=clean["approval_policy"])
    shown_once: dict = {}

    async def _produce():
        async with _AGENT_MUTATION_LOCK:
            name = await _allocate_agent_name(
                db, current_user.id,
                (payload.name or clean["name"]).strip()[:100], "paren")
            agent = CustomAgent(
                user_id=current_user.id, name=name, config_version=1,
                description=clean["description"],
                system_prompt=clean["system_prompt"],
                model_id=clean["model_id"],
                tool_names=json.dumps(clean["tool_names"]),
                skill_names=json.dumps(clean["skill_names"]),
                tags=json.dumps(clean["tags"]),
                suggested_prompts=json.dumps(clean["suggested_prompts"]),
                max_steps=clean["max_steps"],
                # SAFE-0: an imported agent never revives
                # automatic approval; owner re-chooses it here.
                approval_policy=("default" if clean["approval_policy"]
                                 == "automatic"
                                 else clean["approval_policy"]),
                cost_budget=clean["cost_budget"], mcp_enabled=False,
                avatar_initials=clean.get("avatar_initials"),
                avatar_color=clean.get("avatar_color"),
                background=clean.get("background"),
                voice_id=clean.get("voice_id"),
                share_visibility="private", share_token=None)
            db.add(agent)
            await db.flush()
            await _snapshot_version(db, agent)
            await db.commit()
            await db.refresh(agent)
            out = {"agent": agent_to_dict(agent), **report}
            shown_once.update(out)
            return out

    return await run_create_once(
        current_user.id, scope="agent-import", label="agent import",
        kind="agent", key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once)


@router.post("/agents/{agent_id}/duplicate", status_code=201)
async def duplicate_agent(agent_id: str, request: Request,
                          payload: KeyedIn | None = None,
                          db: AsyncSession = Depends(get_db),
                          current_user=Depends(get_current_user)):
    # P44-AUTO-AGENT: one claimed intent per duplicate (no body
    # still works as before); suffix allocation serialises with
    # import so concurrent copies get distinct names. A copy still
    # never inherits MCP exposure or a share link.
    src = await _get_owned(agent_id, current_user.id, db)
    _pat_agent_guard(request, approval_policy=src.approval_policy)
    shown_once: dict = {}

    async def _produce():
        async with _AGENT_MUTATION_LOCK:
            try:
                fresh = await _get_owned(agent_id, current_user.id, db)
            except HTTPException as exc:
                raise PreEffectRefusal(
                    exc.status_code, str(exc.detail)) from exc
            name = await _allocate_agent_name(
                db, current_user.id, f"{fresh.name} copy"[:100], "space")
            agent = CustomAgent(
                user_id=current_user.id, name=name, config_version=1,
                description=fresh.description,
                system_prompt=fresh.system_prompt,
                model_id=fresh.model_id, tool_names=fresh.tool_names,
                skill_names=fresh.skill_names, tags=fresh.tags,
                suggested_prompts=fresh.suggested_prompts,
                max_steps=fresh.max_steps,
                approval_policy=fresh.approval_policy,
                cost_budget=fresh.cost_budget,
                avatar_initials=fresh.avatar_initials,
                avatar_color=fresh.avatar_color,
                background=fresh.background, voice_id=fresh.voice_id,
                share_visibility="private", share_token=None,
                mcp_enabled=False)
            db.add(agent)
            await db.flush()
            # Knowledge sources copy too (same owner, re-validated
            # by FK scope).
            sources = (await db.scalars(
                select(CustomAgentKnowledgeSource).where(
                    CustomAgentKnowledgeSource.agent_id == fresh.id,
                    CustomAgentKnowledgeSource.user_id
                    == current_user.id))).all()
            for source in sources:
                db.add(CustomAgentKnowledgeSource(
                    agent_id=agent.id, user_id=current_user.id,
                    kind=source.kind, ref=source.ref))
            await _snapshot_version(db, agent)
            await db.commit()
            await db.refresh(agent)
            out = agent_to_dict(agent)
            shown_once.update(out)
            return out

    return await run_create_once(
        current_user.id, scope=f"agent-duplicate:{src.id}",
        label="agent copy", kind="agent",
        key=payload.idempotency_key if payload else None,
        produce=_produce, shown_once=shown_once)


@router.get("/agents/{agent_id}/export")
async def export_agent(agent_id: str, db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    agent = await _get_owned(agent_id, current_user.id, db)
    return export_bundle(agent)


@router.get("/agents/{agent_id}/versions")
async def list_agent_versions(agent_id: str, limit: int = 100,
                              db: AsyncSession = Depends(get_db),
                              current_user=Depends(get_current_user)):
    # FIX30-C: config_version only for the agent, and the three
    # shown snapshot fields extracted in SQL — the list hauled and
    # JSON-parsed every snapshot whole (system prompt included,
    # 200 x 60 KB in the bench) for name/policy/skills. Corrupt or
    # non-object snapshots degrade exactly as the parse did.
    config_version = await db.scalar(select(
        CustomAgent.config_version).where(
        CustomAgent.id == agent_id,
        CustomAgent.user_id == current_user.id))
    if config_version is None and await db.scalar(select(
            CustomAgent.id).where(
            CustomAgent.id == agent_id,
            CustomAgent.user_id == current_user.id)) is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    snap = CustomAgentVersion.snapshot_json
    # One multi-path extract (types preserved in the JSON array)
    # plus the skill_names type, which alone distinguishes a
    # missing key (default []) from an explicit null.
    fields = case(
        (func.json_valid(snap) == 1,
         case((func.json_type(snap) == "object",
               func.json_extract(snap, "$.name", "$.approval_policy",
                                 "$.skill_names")), else_=None)),
        else_=None)
    skills_type = case(
        (func.json_valid(snap) == 1,
         case((func.json_type(snap) == "object",
               func.json_type(snap, "$.skill_names")), else_=None)),
        else_=None)
    rows = (await db.execute(select(
        CustomAgentVersion.version, CustomAgentVersion.created_at,
        fields, skills_type).where(
        CustomAgentVersion.agent_id == agent_id,
        CustomAgentVersion.user_id == current_user.id)
        .order_by(CustomAgentVersion.version.desc())
        .limit(max(1, min(limit, 500))))).all()
    current = int(config_version or 1)
    out = []
    for version, created_at, raw_fields, raw_skills_type in rows:
        name = policy = None
        skills = []
        if raw_fields:
            try:
                name, policy, skills = json.loads(raw_fields)
            except (ValueError, TypeError):
                name = policy = None
                skills = []
            if raw_skills_type is None:
                skills = []
        out.append({
            "version": version, "name": name,
            "approval_policy": policy, "skill_names": skills,
            "created_at": created_at.isoformat() if created_at else None,
            "current": version == current,
        })
    return {"versions": out, "current_version": current}


@router.post("/agents/{agent_id}/versions/{version}/restore")
async def restore_agent_version(agent_id: str, version: int,
                                request: Request,
                                db: AsyncSession = Depends(get_db),
                                current_user=Depends(get_current_user)):
    # P44-AUTO-AGENT: restore bumps config_version like update;
    # same critical section, read inside the lock.
    async with _AGENT_MUTATION_LOCK:
        return await _restore_agent_version_locked(
            agent_id, version, db, current_user, request)


async def _restore_agent_version_locked(agent_id, version, db, current_user,
                                        request=None):
    agent = await _get_owned(agent_id, current_user.id, db)
    row = await db.scalar(select(CustomAgentVersion).where(
        CustomAgentVersion.agent_id == agent.id,
        CustomAgentVersion.user_id == current_user.id,
        CustomAgentVersion.version == version))
    if row is None:
        raise HTTPException(status_code=404, detail="Version not found")
    try:
        snap = json.loads(row.snapshot_json)
    except (ValueError, TypeError, RecursionError):
        raise HTTPException(status_code=422, detail="That saved version could not be read, so nothing was restored. Choose another version.") from None
    clean, _report = validate_bundle({"agent": snap}, set(ALL_TOOLS))
    if clean is None:
        raise HTTPException(status_code=422, detail="That saved version could not be read, so nothing was restored. Choose another version.")
    if request is not None:
        _pat_agent_guard(request,
                         approval_policy=clean["approval_policy"])
    agent.description = clean["description"]
    agent.system_prompt = clean["system_prompt"]
    agent.model_id = clean["model_id"]
    agent.tool_names = json.dumps(clean["tool_names"])
    agent.skill_names = json.dumps(clean["skill_names"])
    agent.tags = json.dumps(clean["tags"])
    agent.suggested_prompts = json.dumps(clean["suggested_prompts"])
    agent.max_steps = clean["max_steps"]
    # SAFE-0 restore quarantine: automatic approval does not
    # come back with a restored version.
    agent.approval_policy = ("default" if clean["approval_policy"]
                             == "automatic" else clean["approval_policy"])
    agent.cost_budget = clean["cost_budget"]
    agent.avatar_initials = clean.get("avatar_initials")
    agent.avatar_color = clean.get("avatar_color")
    agent.background = clean.get("background")
    agent.voice_id = clean.get("voice_id")
    # Name, MCP exposure and share state are identity, not config:
    # restore keeps all three.
    agent.config_version = int(agent.config_version or 1) + 1
    await db.flush()
    await _snapshot_version(db, agent)
    await db.commit()
    await db.refresh(agent)
    return agent_to_dict(agent)


@router.get("/agents/{agent_id}/stats")
async def agent_stats(agent_id: str, db: AsyncSession = Depends(get_db),
                      current_user=Depends(get_current_user)):
    # FIX21-SPEED: existence/ownership needs the id only (the full
    # agent row hauls its system prompt), and the rollup is SQL
    # aggregates over the latest 500 runs — before, every run's
    # steps_json was hauled and JSON-parsed in Python just to count
    # step kinds (500 runs x ~15 KB of steps). The json_valid /
    # json_type guard keeps corrupt or non-list steps at zero,
    # exactly as run_stats' parse-and-isinstance check did; a
    # non-object step counts nowhere (step.type guard:
    # json_extract on a scalar step value is malformed JSON).
    owned = await db.scalar(select(CustomAgent.id).where(
        CustomAgent.id == agent_id,
        CustomAgent.user_id == current_user.id))
    if owned is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    latest = (
        select(AgentRun.id, AgentRun.status, AgentRun.tokens,
               AgentRun.cost_usd, AgentRun.created_at)
        .where(AgentRun.user_id == current_user.id,
               AgentRun.agent_id == agent_id)
        .order_by(AgentRun.created_at.desc()).limit(500)
        .subquery())
    agg = (await db.execute(select(
        func.count(),
        func.coalesce(func.sum(case(
            (latest.c.status == "done", 1), else_=0)), 0),
        func.coalesce(func.sum(case(
            (latest.c.status.in_(("error", "interrupted")), 1),
            else_=0)), 0),
        func.coalesce(func.sum(case(
            (latest.c.status.in_(("cancelled", "denied")), 1),
            else_=0)), 0),
        func.coalesce(func.sum(case(
            (latest.c.status == "running", 1), else_=0)), 0),
        func.coalesce(func.sum(latest.c.tokens), 0),
        func.coalesce(func.sum(latest.c.cost_usd), 0.0),
        func.max(latest.c.created_at),
    ).select_from(latest))).one()
    kind_rows = (await db.execute(text(
        # IN-subquery, not a JOIN: SQLite flattening a join
        # evaluates json_each on corrupt steps_json rows before
        # the CASE guard can exclude them (malformed JSON error).
        "SELECT CASE WHEN step.type = 'object' "
        "THEN json_extract(step.value, '$.kind') END, count(*) "
        "FROM agent_runs, "
        "json_each(CASE WHEN json_valid(agent_runs.steps_json) "
        "THEN CASE WHEN json_type(agent_runs.steps_json) = 'array' "
        "THEN agent_runs.steps_json ELSE '[]' END "
        "ELSE '[]' END) AS step "
        "WHERE agent_runs.id IN ("
        "  SELECT id FROM agent_runs "
        "  WHERE user_id = :user_id AND agent_id = :agent_id "
        "  ORDER BY created_at DESC LIMIT 500) "
        "GROUP BY 1"),
        {"user_id": current_user.id, "agent_id": agent_id})).all()
    kinds = {kind: int(count) for kind, count in kind_rows}
    (total, done, errors, cancelled, running, tokens, cost,
     last) = agg
    finished = int(done) + int(errors) + int(cancelled)
    return {
        "agent_id": agent_id,
        "runs": int(total), "done": int(done),
        "errors": int(errors), "cancelled": int(cancelled),
        "running": int(running),
        "success_rate": round(int(done) / finished, 3)
        if finished else None,
        "tokens": int(tokens or 0),
        "cost_usd": round(float(cost or 0.0), 4),
        "tool_calls": kinds.get("tool_call", 0),
        "approvals_asked": kinds.get("approval_needed", 0),
        "error_steps": kinds.get("error", 0),
        "last_run_at": last.isoformat() if last else None,
    }


@router.post("/agents/{agent_id}/run")
async def run_custom_agent(agent_id: str, payload: AgentRunIn,  # noqa: PLR0912, PLR0915 — one linear SSE loop + run recording; splitting would scatter the disconnect path
                           db: AsyncSession = Depends(get_db),
                           current_user=Depends(get_current_user)):
    """Run a custom agent on a task. Streams SSE: thought, tool_call, tool_result, answer, done, error.

    P33-AUTO-AGENT: with an idempotency key the intent is claimed
    (naming the run id minted here) before any reservation, so a
    double-click, a lost response retried by hand, or a concurrent
    replay re-streams the original run's stored steps
    (``deduplicated``) instead of spending a second time.
    Pre-effect refusals release the claim for a real retry.
    """
    agent = await _get_owned(agent_id, current_user.id, db)
    task = (payload.task or "").strip()
    if not task:
        raise HTTPException(status_code=422, detail="Write the task first.")

    # SG-0045 (D-P0X-7): a per-run picker override wins; otherwise the
    # agent's saved model, otherwise the default. No tool-support gate
    # here by design — the Hub pre-check is the gate, /agent/run's 422 is
    # the safety net for built-ins.
    model_id = payload.model or agent.model_id or await llm.default_model_id(db, user_id=current_user.id)
    if not model_id:
        raise HTTPException(status_code=400, detail=(
            "No model available. Add a provider key or start a "
            "local model, then try again."))
    try:
        tool_names = _agent_tool_names(agent)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # P8-AGENT-1: read_only tier strips write tools before the loop.
    tool_names = effective_tools(agent.approval_policy, tool_names)
    # P33-AUTO-AGENT: corrupt stored caps fail closed here too
    # (P32 fixed delegate; this path still crashed on a text
    # max_steps and spent with a NaN cost cap that never fired).
    try:
        max_steps, cost_budget = _agent_run_shape(agent)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    import uuid as _uuid

    minted_run_id = f"run-{_uuid.uuid4().hex[:12]}"
    claim = None
    if payload.idempotency_key:
        try:
            claim, is_new = await claim_run_idempotency(
                current_user.id, f"agent-run:{agent.id}",
                payload.idempotency_key, resource_id=minted_run_id)
        except RuntimeError as exc:
            raise HTTPException(status_code=503,
                                detail=str(exc)) from exc
        if not is_new:
            events = await replay_stream_events(
                claim, current_user.id, "agent run")

            async def _replay():
                for event in events:
                    yield f"data: {json.dumps(event)}\n\n"

            return StreamingResponse(_replay(),
                                     media_type="text/event-stream")
    claim_id = claim["id"] if claim else None

    # P3-3 budget hard stops: the agent-scope and global budgets are
    # checked BEFORE the stream starts (a 429 here is a clean refusal;
    # raising inside the generator could not become one). A warn-only
    # budget is surfaced as a first thought step instead of refusing.
    from ..run_guardrails import (
        record_resume_link,
        reserve_budget,
        settle_budget_reservations,
        tightest_token_cap,
        worst_case_estimate,
    )

    # P3-71: worst-case estimate for the whole run (prompt re-sent
    # each step + per-step output ceiling, priced from the model's
    # real rates) — a hard-stop budget refuses before any model call
    # when spent + estimate would cross its cap.
    _estimate = worst_case_estimate(
        "\n".join(part for part in
                  (agent.system_prompt or "", task) if part),
        steps=max_steps, model_id=model_id)
    # P30-AUTO-AGENT: reserve the worst case atomically on both
    # scopes (a check alone raced concurrent runs past the cap);
    # settled with actual usage in the stream's finally. A denial
    # on the second scope releases the first.
    budget_warnings: list[str] = []
    budget_reservation_ids: list[str] = []
    for _scope, _scope_id in (("agent", agent.id), ("global", None)):
        _verdict = await reserve_budget(
            current_user.id, _scope, _scope_id,
            estimated_tokens=_estimate["estimated_tokens"],
            estimated_cost_usd=_estimate["estimated_cost_usd"])
        if not _verdict.allowed:
            await settle_budget_reservations(
                budget_reservation_ids, 0, 0.0)
            await release_run_idempotency(claim_id)
            raise HTTPException(status_code=429, detail=_verdict.reason)
        budget_reservation_ids.extend(_verdict.reservation_ids)
        if _verdict.warning:
            budget_warnings.append(_verdict.warning)
    # P31-AUTO-AGENT: setup after the reserve must release it on
    # failure — a knowledge/diary error leaked the worst-case
    # hold for 24 h and blocked later runs against the cap.
    try:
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
        # P8-AGENT-2: per-model bindings join the agent's own skills.
        _bound = parse_json_list(agent.skill_names)
        _model_bound = await _model_bound_skills(db, current_user.id, model_id)
        skills_block, _applied, _missing = skill_context(
            list(dict.fromkeys(_bound + _model_bound)))
        if _missing:
            skills_block = (skills_block + "\n\n" if skills_block else "") + (
                "Note: these bound skills are not available right now: "
                + ", ".join(_missing))
        # P8-AGENT-2: the agent's diary (its own home) rides along.
        diary_block = diary_context(
            await _diary_entries(db, agent.id, current_user.id, limit=5))

    except Exception:
        await settle_budget_reservations(
            budget_reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise

    latest_usage: dict = {}

    async def _stream_inner():
        kwargs = {}
        if agent.system_prompt and agent.system_prompt.strip():
            kwargs["system_prompt"] = agent.system_prompt.strip()
        for block in (knowledge_block, skills_block, diary_block):
            if block:
                base = kwargs.get("system_prompt", "")
                kwargs["system_prompt"] = (f"{base}\n\n{block}" if base
                                           else block)
        kwargs["diary_writer"] = _diary_writer(agent.id, current_user.id)
        kwargs["approval_policy"] = agent.approval_policy or "default"
        # Approval policy + cost budget come from the saved agent config.
        kwargs["require_approval"] = _policy_to_require_approval(
            agent.approval_policy, tool_names)
        kwargs["max_cost_usd"] = cost_budget
        # T9: the loop reports a cumulative cost snapshot after every
        # model response; keep the latest and emit it as a final
        # 'usage' event so the UI can show tokens/cost for the run.
        kwargs["on_usage_detail"] = lambda snap: latest_usage.update(snap)
        # OPT-5 (D-OPT5-2): record the run in the durable run history
        # (Activity) from the start, so a run that fails mid-way is
        # visible too. Recording never breaks the stream.
        run_id = await begin_run(
            user_id=current_user.id, kind="agent",
            title=f"{agent.name} — {task}", model=model_id,
            agent_id=agent.id, run_id=minted_run_id)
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
            yield f"data: {json.dumps(warn_data)}\n\n"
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
                    error = data["content"]
                yield f"data: {json.dumps(data)}\n\n"
            if latest_usage:
                yield f"data: {json.dumps({'kind': 'usage', 'content': '', 'usage': latest_usage})}\n\n"
            yield "data: {\"kind\": \"end\"}\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            status = "cancelled"
            error = plain_run_error("client disconnected")
            raise
        except Exception as exc:  # noqa: BLE001 — plain error event, never a truncated stream
            status = "error"
            error = plain_run_error(exc)
            import logging as _logging  # noqa: PLC0415
            _logging.getLogger("sangam.agents_routes").warning(
                "agent run stream failed", exc_info=True)
            yield f"data: {json.dumps({'kind': 'error', 'content': error})}\n\n"
            yield "data: {\"kind\": \"end\"}\n\n"
        finally:
            await close_run(run_id, current_user.id,
                            RunOutcome(status=status, error=error, steps=steps),
                            latest_usage)
            await _record_run_diary(agent.id, current_user.id, task, status)
            # P3-3: accumulate this run's spend into the agent + global
            # budget ledgers (no-op when no budget row exists).
            _tokens = int(latest_usage.get("total_tokens") or 0)
            _cost = float(latest_usage.get("cost_usd") or 0.0)
            await settle_budget_reservations(
                budget_reservation_ids, _tokens, _cost)
            # P8-BIG-1: egress ledger beyond chat turns.
            from ..ledgers import record_agent_run_egress
            await record_agent_run_egress(
                user_id=current_user.id, run_id=run_id or "",
                model_id=model_id, task_chars=len(task),
                tool_names=tool_names)
            # P33-AUTO-AGENT: close the intent claim with the
            # run's real outcome so a replay answers truthfully.
            await complete_run_idempotency(
                claim_id, "done" if status == "done" else "failed",
                resource_id=minted_run_id, outcome=status,
                detail=error or "")

    async def _stream():
        # P31-AUTO-AGENT: the inner finally only runs once the loop
        # starts; a begin_run failure or a disconnect at the budget-
        # warning yield leaked the reservation. This wrapper settles
        # on every exit (exactly-once makes the inner settle a
        # no-op second call), and the response background task below
        # covers a stream that is never iterated at all.
        try:
            async for chunk in _stream_inner():
                yield chunk
        finally:
            await settle_budget_reservations(
                budget_reservation_ids,
                int(latest_usage.get("total_tokens") or 0),
                float(latest_usage.get("cost_usd") or 0.0))

    return StreamingResponse(
        _stream(), media_type="text/event-stream",
        background=BackgroundTask(
            settle_and_release_claim, budget_reservation_ids,
            claim_id))


# ------------------------------------------------------------- delegate
# P8-BIG-1: hand a task to a saved agent and walk away. Same loop,
# budgets, approval policy and run recording as the foreground run —
# the only difference is nobody has to keep the tab open. A
# notification lands when it finishes; the full record is in Runs.

_delegated_tasks: set = set()
# P48-DELEGATE: run_id -> live background task, so cancel actually
# stops the work (the runs cancel route only marked the row; the
# delegated loop kept spending). In-process, like the set above —
# the single-process desktop shape. After a restart the registry
# is empty and cancel falls back to closing the row honestly.
_delegated_by_run: dict = {}


def delegated_task_for(run_id: str | None):
    """The live delegated task for a run id, or None."""
    if not run_id:
        return None
    task = _delegated_by_run.get(run_id)
    return task if task is not None and not task.done() else None


async def cancel_delegated_run(run_id: str | None,
                               wait_seconds: float = 10.0) -> bool:
    """Cancel a live delegated run and wait (bounded) for its
    terminal record. True when a live task was cancelled; False
    when this process holds no live task for the run (already
    finished, or started before a restart). The runner's own
    finally block writes the cancelled record, settles the budget
    hold and completes the idempotency claim — cancelling here
    never fabricates that record."""
    task = delegated_task_for(run_id)
    if task is None:
        return False
    task.cancel()
    try:
        await asyncio.wait_for(asyncio.shield(task),
                               timeout=max(0.1, wait_seconds))
    except (TimeoutError, asyncio.CancelledError):
        pass
    return True


class DelegateIn(BaseModel):
    task: str = Field(min_length=1, max_length=20000)
    model: str | None = None
    # P48-DELEGATE: a per-delegation spend cap in USD. It can only
    # tighten the agent's own cost_budget, never loosen it.
    max_cost_usd: float | None = Field(default=None, gt=0, le=100)
    # P8-AGENT-1: why this matters (goal ancestry) + a checklist the
    # agent works through and reports against.
    goal: str | None = Field(default=None, max_length=1000)
    checklist: list[str] | None = None
    # P32-AUTO-AGENT: one key per user intent; a replay returns
    # the original delegated run instead of starting a second.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


def _agent_run_shape(agent) -> tuple[int, float]:
    """Stored max_steps / cost_budget, fail-closed (P32).

    Save-time validation bounds both, but a hand-edited or legacy
    row can carry a NaN cost budget (compared false against every
    spend, so the per-agent cap silently never fired) or a
    non-numeric step count (a 500 before anything was recorded).
    A broken cap blocks the run plainly until the agent is fixed,
    like every other spend cap.
    """
    import math

    from ..tolerant_types import is_junk_number  # noqa: PLC0415

    raw_steps = agent.max_steps
    if is_junk_number(raw_steps) or isinstance(raw_steps, bool) \
            or not isinstance(raw_steps, int):
        raise ValueError(  # noqa: TRY004 — plain settings error, caught by caller
            "This agent's step limit is not a valid number, so "
            "the task was not started. Fix it in the agent "
            "settings.")
    raw_cost = agent.cost_budget
    if is_junk_number(raw_cost) or isinstance(raw_cost, bool) \
            or not isinstance(raw_cost, (int, float)) \
            or not math.isfinite(float(raw_cost)) \
            or float(raw_cost) < 0:
        raise ValueError(
            "This agent's cost budget is not a valid amount, so "
            "the task was not started. Fix it in the agent "
            "settings.")
    return max(1, min(raw_steps or 8, 25)), float(raw_cost)


async def _run_delegated(*, agent_id: str, user_id: str, task: str,  # noqa: PLR0913, PLR0915 — one delegated run, all inputs named
                         model_id: str, run_id: str | None,
                         budget_reservation_ids: tuple = (),
                         claim_id: str | None = None,
                         max_cost_usd: float | None = None) -> None:
    from ..auth import delegation_depth, tool_auth_kind, tool_owner_id
    from ..database import AsyncSessionLocal
    from ..ledgers import record_agent_run_egress
    from ..run_guardrails import settle_budget_reservations, tightest_token_cap

    # P48-DELEGATE: tools this agent calls run as the owner (so
    # owner-scoped handlers work inside a delegation), at depth 1
    # (so the agent cannot delegate further — see auth.py).
    _owner_token = tool_owner_id.set(user_id)
    _depth_token = delegation_depth.set(1)
    # RAA-F+G judge F1: a delegated run is unattended — it must
    # not inherit the owner-session kind (computer control).
    _kind_token = tool_auth_kind.set(None)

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
                tool_names = _agent_tool_names(agent)
                tool_names = effective_tools(agent.approval_policy, tool_names)
                # P32-AUTO-AGENT: a corrupt stored cap fails the
                # recorded run plainly instead of spending uncapped
                # (the agent may have been edited since delegating).
                _max_steps, _cost_budget = _agent_run_shape(agent)
                knowledge = await agent_knowledge_context(db, agent, user_id)
                knowledge_block = format_agent_knowledge_context(knowledge)
                # P48-DELEGATE: the per-delegation cap only ever
                # tightens the agent's own cost budget (0 = no cap
                # on either side).
                _caps = [c for c in (_cost_budget, max_cost_usd)
                         if c]
                kwargs: dict = {
                    "require_approval": _policy_to_require_approval(
                        agent.approval_policy, tool_names),
                    "max_cost_usd": min(_caps) if _caps else 0.0,
                    "on_usage_detail": lambda snap: latest_usage.update(snap),
                    "run_id": run_id,
                    "max_tokens": await tightest_token_cap(db, user_id, agent_id=agent.id),
                }
                system = (agent.system_prompt or "").strip()
                _bound = parse_json_list(agent.skill_names)
                _model_bound = await _model_bound_skills(db, user_id, model_id)
                skills_block, _a, _m = skill_context(
                    list(dict.fromkeys(_bound + _model_bound)))
                diary_block = diary_context(
                    await _diary_entries(db, agent.id, user_id, limit=5))
                kwargs["diary_writer"] = _diary_writer(agent.id, user_id)
                kwargs["approval_policy"] = agent.approval_policy or "default"
                for block in (knowledge_block, skills_block, diary_block):
                    if block:
                        system = f"{system}\n\n{block}" if system else block
                if system:
                    kwargs["system_prompt"] = system
                max_steps = _max_steps
                async for step in run_agent(task, model_id, db, user_id=user_id,
                                            tool_names=tool_names,
                                            max_iterations=max_steps, **kwargs):
                    data = step_to_dict(step)
                    append_step(steps, data)
                    if step.kind == "error":
                        status, error = "error", step.content
    except asyncio.CancelledError:
        # User cancel (P48) or server shutdown — either way the
        # run was stopped before it finished; say only that.
        status, error = "cancelled", "Delegated run stopped before it finished."
    except Exception as exc:  # noqa: BLE001 — terminal record must still land
        from ..contracts import plain_failure_message  # noqa: PLC0415

        status, error = "error", plain_failure_message(
            exc, "That delegated run stopped before it finished. "
            "Your task was kept — try again, or pick another model.")
    finally:
        # FIX4-JARVIS: each terminal step is isolated — one failing
        # (egress/close/diary/settle/claim) must not skip the rest
        # and leave the run "running", the budget hold leaked, or
        # the context tokens unreset.
        async def _step(coro) -> None:
            try:
                await coro
            except Exception:  # noqa: BLE001 — next step still runs
                pass

        async def _notify() -> None:
            from ..database import AsyncSessionLocal as _ASL
            from ..notifications import record_notification
            # P48-DELEGATE: outcome-specific kinds so the telling
            # engine can tell him (done = quiet update, failed =
            # needs-you); the old single "delegated_run" kind was
            # not in the telling map, so Sangam never told him.
            _kind = {"done": "delegated_run_completed",
                     "cancelled": "delegated_run_cancelled"}.get(
                         status, "delegated_run_failed")
            async with _ASL() as db:
                await record_notification(
                    db, user_id=user_id,
                    dedup_key=f"delegated:{run_id}", kind=_kind,
                    title=(f"{agent_name} finished your task" if status == "done"
                           else f"{agent_name} could not finish your task"),
                    body=(error or task)[:200],
                    source_type="agent_run", source_id=run_id or "",
                    run_id=run_id)
                await db.commit()

        try:
            # P32 seam: egress first — once close_run shows the run
            # done in Runs, its egress record must already exist.
            # FIX4-JARVIS: the notification/telling lands before
            # close_run too. It used to run after, so a waiter that
            # saw the terminal status (delegate handler, tab close,
            # loop shutdown) could cancel the background task before
            # Sangam ever told him — measured failing at base.
            await _step(record_agent_run_egress(
                user_id=user_id, run_id=run_id or "", model_id=model_id,
                task_chars=len(task), tool_names=tool_names))
            await _step(_notify())
            await _step(close_run(
                run_id, user_id,
                RunOutcome(status=status, error=error, steps=steps),
                latest_usage))
            await _step(_record_run_diary(agent_id, user_id, task, status))
            _tokens = int(latest_usage.get("total_tokens") or 0)
            _cost = float(latest_usage.get("cost_usd") or 0.0)
            await _step(settle_budget_reservations(
                budget_reservation_ids, _tokens, _cost))
            # P32-AUTO-AGENT: close the intent claim with the run's
            # real outcome so a later replay answers truthfully and
            # the claim can prune after retention.
            await _step(complete_run_idempotency(
                claim_id, "done" if status == "done" else "failed",
                resource_id=run_id, outcome=status,
                detail=error or ""))
        finally:
            delegation_depth.reset(_depth_token)
            tool_auth_kind.reset(_kind_token)
            tool_owner_id.reset(_owner_token)

@router.post("/agents/{agent_id}/delegate", status_code=202)
async def delegate_task(agent_id: str, payload: DelegateIn,  # noqa: PLR0912, PLR0915 — claim/validate/reserve/start in one route
                        db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    """Delegate a task to a saved agent; it runs in the background.

    Budget hard-stops are checked before anything starts (same as
    the foreground run). Returns the run id to follow in Runs.

    P32-AUTO-AGENT: with an idempotency key the intent is claimed
    before any reservation, so a double-click, a lost response
    retried by hand, or a concurrent replay returns the original
    delegated run (``deduplicated: true``) instead of starting —
    and spending on — a second one."""
    from ..run_guardrails import reserve_budget, settle_budget_reservations, worst_case_estimate

    claim = None
    if payload.idempotency_key:
        try:
            claim, is_new = await claim_run_idempotency(
                current_user.id, f"agent-delegate:{agent_id}",
                payload.idempotency_key)
        except RuntimeError as exc:
            raise HTTPException(status_code=503,
                                detail=str(exc)) from exc
        if not is_new:
            row = await db.get(AgentRun, claim["resource_id"]) \
                if claim.get("resource_id") else None
            if row is not None and row.user_id != current_user.id:
                row = None
            status = row.status if row is not None else (
                claim.get("outcome") or (
                    "error" if claim["status"] == "failed"
                    else "running"))
            return JSONResponse(status_code=202, content={
                "run_id": claim.get("resource_id"), "status": status,
                "agent_id": agent_id, "deduplicated": True,
                "message": ("That task was already handed over, so "
                            "it was not started again. Follow it "
                            "in Runs.")})
    claim_id = claim["id"] if claim else None
    budget_reservation_ids: list[str] = []
    run_id = None
    try:
        try:
            agent = await _get_owned(agent_id, current_user.id, db)
        except Exception:
            await release_run_idempotency(claim_id)
            raise
        task = (payload.task or "").strip()
        if not task:
            await release_run_idempotency(claim_id)
            raise HTTPException(status_code=422, detail="Write the task first.")
        try:
            max_steps, _cost_budget = _agent_run_shape(agent)
        except ValueError as exc:
            await release_run_idempotency(claim_id)
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        model_id = payload.model or agent.model_id or await llm.default_model_id(
            db, user_id=current_user.id)
        if not model_id:
            await release_run_idempotency(claim_id)
            # P48-DELEGATE: plain refusal, never a fake start — and
            # the next step in words a beginner can act on.
            raise HTTPException(
                status_code=400,
                detail=("No model available, so the task was not "
                        "started. Connect a model or start a local "
                        "one in Settings > Models, then try again."))
        estimate = worst_case_estimate(
            "\n".join(p for p in (agent.system_prompt or "", task) if p),
            steps=max_steps, model_id=model_id)
        from ..single_call_once import model_is_local_or_free

        _local_free = model_is_local_or_free(model_id)
        # P48-DELEGATE: the effective per-run cap (agent budget and
        # per-delegation cap, tightest wins) refuses before anything
        # starts when the worst case already exceeds it. A local/free
        # model bills nobody and is never cap-refused (P38/P42 rule).
        _caps = [c for c in (_cost_budget, payload.max_cost_usd) if c]
        _effective_cap = min(_caps) if _caps else 0.0
        if (_effective_cap and not _local_free
                and estimate["estimated_cost_usd"] is not None
                and estimate["estimated_cost_usd"] > _effective_cap):
            await release_run_idempotency(claim_id)
            raise HTTPException(
                status_code=429,
                detail=(f"This task could cost up to about "
                        f"${estimate['estimated_cost_usd']:.2f}, over "
                        f"the ${_effective_cap:.2f} cap for this "
                        f"delegation, so it was not started. Raise "
                        f"the cap or shorten the task."))
        # P30-AUTO-AGENT: reserve both scopes before the background
        # task starts; the runner settles with actual usage.
        # P48-DELEGATE: a local/free model is never cap-refused, so
        # it reserves nothing (the token axis otherwise refused the
        # no-money fallback under a crossed cap).
        budget_reservation_ids: list[str] = []
        for scope, scope_id in (() if _local_free else
                                (("agent", agent.id), ("global", None))):
            verdict = await reserve_budget(
                current_user.id, scope, scope_id,
                estimated_tokens=estimate["estimated_tokens"],
                estimated_cost_usd=estimate["estimated_cost_usd"])
            if not verdict.allowed:
                await settle_budget_reservations(
                    budget_reservation_ids, 0, 0.0)
                await release_run_idempotency(claim_id)
                raise HTTPException(status_code=429, detail=verdict.reason)
            budget_reservation_ids.extend(verdict.reservation_ids)
        full_task = task
        if payload.goal and payload.goal.strip():
            full_task = f"Why this matters: {payload.goal.strip()}\n\n{full_task}"
        items = clean_str_list(payload.checklist, cap=20, max_len=300)
        if items:
            full_task += "\n\nWork through this checklist and report each item:\n" + "\n".join(
                f"- [ ] {i}" for i in items)
        run_id = None
        try:
            run_id = await begin_run(user_id=current_user.id, kind="delegated",
                                     title=f"Delegated · {agent.name} — {task}",
                                     model=model_id, agent_id=agent.id)
            if run_id is None:
                # P32-AUTO-AGENT: recording failed, so the run could
                # not be followed, notified or deduplicated. Fail
                # closed instead of starting an untrackable run and
                # reporting success with a null run id.
                await settle_budget_reservations(
                    budget_reservation_ids, 0, 0.0)
                await release_run_idempotency(claim_id)
                raise HTTPException(
                    status_code=503,
                    detail=("Sangam could not record this delegated "
                            "run, so it was not started. Try again "
                            "in a moment."))
            await set_run_idempotency_resource(claim_id, run_id)
            bg = asyncio.create_task(_run_delegated(
                agent_id=agent.id, user_id=current_user.id, task=full_task,
                model_id=model_id, run_id=run_id,
                budget_reservation_ids=tuple(budget_reservation_ids),
                claim_id=claim_id, max_cost_usd=payload.max_cost_usd))
        except HTTPException:
            raise
        except Exception as exc:
            # P31-AUTO-AGENT: no runner will settle — release the hold.
            await settle_budget_reservations(budget_reservation_ids, 0, 0.0)
            if run_id is None:
                await release_run_idempotency(claim_id)
            else:
                # The run row exists but no runner started: close it
                # honestly instead of leaving it "running" forever,
                # and complete the claim so a replay says so.
                from ..contracts import plain_failure_message  # noqa: PLC0415

                plain_error = plain_failure_message(
                    exc, "That delegated run could not start. Your "
                    "task was kept — try again in a moment.")
                await close_run(run_id, current_user.id, RunOutcome(
                    status="error", error=plain_error, steps=[]))
                await complete_run_idempotency(
                    claim_id, "failed", resource_id=run_id,
                    outcome="error", detail=plain_error)
            raise
    except Exception:
        # FIX4-JARVIS: an unexpected failure after the claim (reserve,
        # estimate, record) leaked the idempotency claim (replay stuck
        # "running" forever) and any budget reservation. Pre-effect
        # refusals above already released; releasing again is a no-op
        # for a completed claim.
        from ..run_guardrails import settle_budget_reservations as _settle

        await _settle(budget_reservation_ids, 0, 0.0)
        if run_id is None:
            await release_run_idempotency(claim_id)
        raise
    _delegated_tasks.add(bg)
    bg.add_done_callback(_delegated_tasks.discard)
    # P48-DELEGATE: register by run id so cancel_delegation (and
    # the runs cancel route) stop the real work, not just the row.
    if run_id:
        _delegated_by_run[run_id] = bg
        bg.add_done_callback(
            lambda _t, _rid=run_id: _delegated_by_run.pop(_rid, None))
    return JSONResponse(status_code=202, content={
        "run_id": run_id, "status": "running", "agent_id": agent.id,
        "agent_name": agent.name, "model": model_id,
        "max_cost_usd": _effective_cap or None,
        "deduplicated": False,
        "message": f"{agent.name} is on it. You can close this tab — "
                   "the result will be in Runs and you'll get a notification."})


@router.get("/delegated-runs")
async def list_delegated_runs(request: Request,
                              db: AsyncSession = Depends(get_db),
                              current_user=Depends(get_current_user)):
    from ..models import AgentRun

    # FIX47-D: fingerprint light first when the client presents a
    # validator. The 5 s poll hauled every row's error whole (20 x
    # 50 KB in the bench: 1.0 MB body, ~3.9 MB peak) and hashed it
    # just to earn its 304. Length + head/tail of the text columns
    # plus every scalar fingerprint the payload; unchanged answers
    # 304 without error/title leaving SQLite, changed serves the
    # identical body below. First poll (no validator) is one query
    # as before, its ETag derived from the same light fields.
    def _light(text_value):
        value = text_value or ""
        return [len(value), value[:64], value[-64:]]

    def _etag(light_rows):
        return light_fingerprint_etag([
            [r[0], _light(r[1]), r[2], _light(r[3]), r[4], r[5],
             _light(r[6]), r[7]] for r in light_rows])

    if request is not None and presented_etags(request):
        light = (await db.execute(select(
            AgentRun.id,
            func.substr(AgentRun.title, 1, 64)
            .label("title_head"),
            AgentRun.status,
            func.substr(AgentRun.model, 1, 64).label("model_head"),
            AgentRun.tokens, AgentRun.cost_usd,
            func.substr(AgentRun.error, 1, 64).label("error_head"),
            AgentRun.created_at,
            func.length(func.coalesce(AgentRun.title, ""))
            .label("title_len"),
            func.substr(AgentRun.title, -64).label("title_tail"),
            func.length(func.coalesce(AgentRun.model, ""))
            .label("model_len"),
            func.substr(AgentRun.model, -64).label("model_tail"),
            func.length(func.coalesce(AgentRun.error, ""))
            .label("error_len"),
            func.substr(AgentRun.error, -64).label("error_tail"),
        ).where(
            AgentRun.user_id == current_user.id,
            AgentRun.kind == "delegated").order_by(
            AgentRun.created_at.desc()).limit(20))).all()
        etag = light_fingerprint_etag([[
            r.id, [r.title_len, r.title_head or "", r.title_tail or ""],
            r.status,
            [r.model_len, r.model_head or "", r.model_tail or ""],
            r.tokens, r.cost_usd,
            [r.error_len, r.error_head or "", r.error_tail or ""],
            r.created_at] for r in light])
        unchanged = not_modified(request, etag)
        if unchanged is not None:
            return unchanged
    # FIX19-SPEED: light columns — this 5 s poll never returns
    # steps_json, but the full entity hauled it (Text) for 20 runs
    # on every tick. error stays: it is part of the payload.
    rows = (await db.execute(select(
        AgentRun.id, AgentRun.title, AgentRun.status, AgentRun.model,
        AgentRun.tokens, AgentRun.cost_usd, AgentRun.error,
        AgentRun.created_at).where(
        AgentRun.user_id == current_user.id,
        AgentRun.kind == "delegated").order_by(
        AgentRun.created_at.desc()).limit(20))).all()
    # P51-PERF-MOBILE: the Agents panel re-polls every 5 s while a
    # delegated run works; unchanged rows revalidate to 304/0 B.
    return conditional_json(request, {"runs": [{
        "id": r.id, "title": r.title, "status": r.status,
        "model": r.model, "tokens": r.tokens, "cost_usd": r.cost_usd,
        "error": r.error,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]}, etag=_etag([
        (r.id, r.title, r.status, r.model, r.tokens, r.cost_usd,
         r.error, r.created_at) for r in rows])
        if request is not None else None)
