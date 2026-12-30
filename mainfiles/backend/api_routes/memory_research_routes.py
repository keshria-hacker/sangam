"""
api_routes/memory_research_routes.py — Batch 9: Unified Memory +
Research (memory-research deep-read batch).

All routes mount on the shared router (importing this module
registers them AND the Observation / ResearchJob tables on
Base.metadata, following the Batch 4 precedent). Same auth + error
envelope as the rest of the API; single-user, no new destination.

  Observations (the observation ledger-inspired ledger):
    GET    /memory/observations            list (kind filter, closed opt-in)
    GET    /memory/observations/{id}
    POST   /memory/observations            mint (defense-scanned; block -> 422)
    POST   /memory/observations/{id}/refine  supports|contradicts|extends
    POST   /memory/observations/{id}/supersede
    GET    /memory/observations-context    chat-recall block (same text chat injects)
  Memory ops (memory-op ADD/UPDATE/DELETE/NONE):
    POST   /memory/ops/preview             never writes
    POST   /memory/ops/apply               writes only with confirm=true
  Memory-as-Markdown notes (iwe contract):
    GET    /memory/notes
    GET    /memory/notes/{filename}
    POST   /memory/notes                   write dated typed note
    POST   /memory/notes/normalize         merge duplicates, report what merged
  Research jobs (deep-research-inspired state machine):
    POST   /research/jobs                  create (planned, plan preview)
    GET    /research/jobs/{id}
    POST   /research/jobs/{id}/plan/decide annotate the plan before it runs
    POST   /research/jobs/{id}/run         execute; mirrored to Runs on done
    POST   /research/jobs/{id}/report      cited report; 422 on uncited claims
    GET    /research/jobs/{id}/source-graph  own-sources-only sketch
    POST   /research/jobs/{id}/slides      guarded slide/lesson outline
    POST   /notebooks/{nb_id}/deep-research notebook-scoped job
    GET    /notebooks/{nb_id}/timeline     source timeline (added order)
  Packs (the workspace pack-style) + code memory + catalogue:
    POST   /knowledge/packs                workspace-gated pack
    POST   /knowledge/code-map/refresh     rebuild code graph only if stale
    POST   /knowledge/code-map/change-impact
    POST   /knowledge/code-map/analysis    hubs + cross-layer links
    GET    /knowledge/catalogue            curated MCP/pattern catalogue

Honest limits:
- The research planner is a deterministic template planner and the
  depth follow-ups are keyword-derived; no LLM is involved, and no
  route pretends otherwise. A model-backed planner is a future
  upgrade, not a hidden behaviour.
- Pack token counts are chars/4 estimates.
- Catalogue entries are a curated snapshot (2026-10-26), not a live
  index, and install routes are documentation — nothing here
  installs or executes a remote server.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from backend.plan_annotation import apply_annotations
from backend.research.deep_research import (
    plan_queries,
    plan_status,
    plan_steps_for,
)
from backend.research.deep_research import load_ledger, upsert_ledger
from backend.research.pipeline_upgrade import (
    build_llm_planner,
    list_research_source_plugins,
    record_cost,
    score_claim_confidence,
)
from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import websearch
from ..auth import get_current_user
from ..database import get_db
from ..jsonutil import loads_or
from ..memory import defense
from ..memory.markdown_notes import (
    list_memory_notes,
    normalize_memory_notes,
    read_memory_note,
    write_memory_note,
)
from ..memory.observations import (
    list_observation_previews,
    mint_observation,
    observation_context_block,
    observation_out,
    refine_observation,
    supersede_observation,
    Observation,
)
from ..memory.ops import apply_ops, preview_ops
from ..memory.store import list_memories
from ..models import AgentRun, Chat, Notebook, NotebookSource
from ..pixel_rag import pixel_read_page
from backend.research.depth_widgets import (
    depth_mode_or_default,
    resolve_depth_mode,
    validate_domains,
)
from ..research import catalogue as catalogue_mod
from ..research import code_memory
from ..research import pack as pack_mod
from ..research.deep_research import (
    UncitedClaimError,
    ResearchJob,
    assess_claim_support,
    report_to_slides,
    research_job_out,
    run_job,
    source_graph,
    validate_report_checklist,
    write_report,
)
from .common import account_allows_pixel_rag, account_allows_web_search, router
from .memory_access import visible_memory_filters

__all__ = [
    "list_observation_rows", "get_observation", "create_observation",
    "refine_observation_endpoint", "supersede_observation_endpoint",
    "observation_context_endpoint", "preview_memory_ops", "apply_memory_ops",
    "list_note_rows", "get_note_row", "create_note_row", "normalize_note_rows",
    "create_research_job", "get_research_job", "decide_research_plan",
    "run_research_job",
    "report_research_job", "research_source_graph", "research_slides",
    "research_source_plugins",
    "notebook_deep_research", "notebook_timeline", "create_pack",
    "refresh_code_map", "code_change_impact", "code_map_analysis",
    "search_catalogue_endpoint",
]


def _uid(user) -> str:
    return str(user.id)


async def _get_job(db: AsyncSession, user_id: str, job_id: str) -> ResearchJob:
    job = await db.get(ResearchJob, job_id)
    if job is None or job.user_id != user_id:
        raise HTTPException(status_code=404, detail="Research job not found")
    return job


# ------------------------------------------------------------- observations

@router.get("/memory/observations")
async def list_observation_rows(kind: str | None = None,
                                include_closed: bool = False,
                                limit: int = 50,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    rows = await list_observation_previews(
        db, _uid(user), kind=kind,
        include_closed=include_closed, limit=limit)
    return {"observations": rows}


# NOTE: the literal /memory/observations-context route MUST register
# before /memory/observations/{observation_id}, or FastAPI matches
# "observations-context" as an id and the context endpoint 404s.
@router.get("/memory/observations-context")
async def observation_context_endpoint(limit: int = 3,
                                       db: AsyncSession = Depends(get_db),
                                       user=Depends(get_current_user)):
    block, ids = await observation_context_block(db, _uid(user), limit=limit)
    return {"context_block": block, "observation_ids": ids}


@router.get("/memory/observations/{observation_id}")
async def get_observation(observation_id: str,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    row = await db.get(Observation, observation_id)
    if row is None or row.user_id != _uid(user):
        raise HTTPException(status_code=404, detail="Observation not found")
    return observation_out(row)


class ObservationIn(BaseModel):
    kind: str = "fact"
    claim: str
    evidence: list[dict] = Field(default_factory=list)
    expires_at: str | None = None


@router.post("/memory/observations", status_code=201)
async def create_observation(payload: ObservationIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    scan = defense.scan_text(payload.claim)
    if scan["action"] == "block":
        raise HTTPException(
            status_code=422,
            detail="Observation refused: claim looks like it contains a credential or private key.")
    claim = scan["redacted_text"]
    expires = None
    if payload.expires_at:
        try:
            expires = datetime.fromisoformat(payload.expires_at)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="expires_at must be ISO-8601") from exc
    try:
        row, created = await mint_observation(
            db, _uid(user), payload.kind, claim, payload.evidence, expires_at=expires)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    out = observation_out(row)
    out["created"] = created
    out["redacted"] = scan["action"] == "redact"
    return out


class RefineIn(BaseModel):
    evidence: list[dict] = Field(default_factory=list)
    verdict: str


@router.post("/memory/observations/{observation_id}/refine")
async def refine_observation_endpoint(observation_id: str, payload: RefineIn,
                                     db: AsyncSession = Depends(get_db),
                                     user=Depends(get_current_user)):
    try:
        row = await refine_observation(db, _uid(user), observation_id,
                                       payload.evidence, payload.verdict)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return observation_out(row)


class SupersedeIn(BaseModel):
    replacement_id: str | None = None


@router.post("/memory/observations/{observation_id}/supersede")
async def supersede_observation_endpoint(observation_id: str, payload: SupersedeIn,
                                        db: AsyncSession = Depends(get_db),
                                        user=Depends(get_current_user)):
    try:
        row = await supersede_observation(db, _uid(user), observation_id,
                                          payload.replacement_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return observation_out(row)


# --------------------------------------------------------------- memory ops

class OpsPreviewIn(BaseModel):
    content: str


@router.post("/memory/ops/preview")
async def preview_memory_ops(payload: OpsPreviewIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    existing = await list_memories(limit=50, **await visible_memory_filters(db, user.id))
    return {"decisions": preview_ops(payload.content, existing),
            "note": "Preview only — nothing was written."}


class OpsApplyIn(BaseModel):
    decisions: list[dict] = Field(default_factory=list)
    confirm: StrictBool = False


@router.post("/memory/ops/apply")
async def apply_memory_ops(payload: OpsApplyIn,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    existing = await list_memories(limit=50, **await visible_memory_filters(db, user.id))
    known = {r.id for r in existing}
    try:
        result = await apply_ops(payload.decisions, known, confirm=payload.confirm, user_id=user.id, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


# ------------------------------------------------------- markdown notes

@router.get("/memory/notes")
async def list_note_rows(user=Depends(get_current_user)):
    # FIX49-D: directory scan + head reads are threadpool work —
    # on the loop they froze chat streaming behind a notes open
    # (the learnings-list precedent).
    from starlette.concurrency import run_in_threadpool

    notes = await run_in_threadpool(list_memory_notes, owner_id=user.id)
    if not notes:
        return {"notes": [], "empty_state": (
            "No memory notes yet. Save a memory and it appears here "
            "as a dated note.")}
    return {"notes": notes}


@router.get("/memory/notes/{filename}")
async def get_note_row(filename: str, user=Depends(get_current_user)):
    note = read_memory_note(filename, owner_id=user.id)
    if note is None:
        raise HTTPException(status_code=404, detail="That note could not be found. It may have been deleted.")  # P51B114-F
    return note


class NoteIn(BaseModel):
    type: str = "note"
    title: str | None = None  # P51B114-F plain refusal below
    body: str = ""
    source: str = ""


@router.post("/memory/notes", status_code=201)
async def create_note_row(payload: NoteIn, user=Depends(get_current_user)):
    if payload.title is None:  # P51B114-F
        raise HTTPException(status_code=422,
                            detail="Enter a note title.")
    try:
        return write_memory_note(payload.type, payload.title, payload.body,
                                 source=payload.source, owner_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/memory/notes/normalize")
async def normalize_note_rows(user=Depends(get_current_user)):
    return normalize_memory_notes(owner_id=user.id)


# ------------------------------------------------------------ research jobs

class ResearchJobIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    breadth: int = 4
    depth: int = 2
    word_budget: int = 2000
    notebook_id: str | None = None
    # P3-40: depth dial + domain scope. An explicit depth_mode sets
    # breadth/depth/word_budget from the mapping (D-P340-8); explicit
    # breadth/depth/word_budget alongside it is a 422.
    depth_mode: str = "balanced"
    domains: list[str] = Field(default_factory=list, max_length=10)


def _depth_settings(payload: ResearchJobIn) -> tuple[int, int, int, str, list[str]]:
    """Resolve a job-create payload to (breadth, depth, word_budget,
    depth_mode, domains). Raises ValueError (route -> 422) on an
    unknown mode, a bad domain, or mode + explicit ints together."""
    fields = payload.model_fields_set
    domains = validate_domains(payload.domains)
    if "depth_mode" in fields:
        clashing = {"breadth", "depth", "word_budget"} & fields
        if clashing:
            raise ValueError(
                "choose either depth_mode or explicit "
                + ", ".join(sorted(clashing))
                + " — not both"
            )
        cfg = resolve_depth_mode(payload.depth_mode)
        return cfg["breadth"], cfg["depth"], cfg["word_budget"], cfg["mode"], domains
    breadth = min(max(1, payload.breadth), 8)
    depth = min(max(1, payload.depth), 4)
    word_budget = min(max(100, payload.word_budget), 20000)
    # Legacy ints with no dial: the stored mode is always the
    # default, balanced — the mode is NEVER inferred from the ints.
    # (Inferring "speed" from breadth=2/depth=1 would silently
    # switch a legacy job to a summary report and change existing
    # behaviour; the run keeps the job's own ints for planning and
    # the balanced caps, and both are visible in the job output.)
    return breadth, depth, word_budget, "balanced", domains


class ResearchRunIn(BaseModel):
    expected_search_provider: websearch.WebSearchProvider | None = None
    # P3-8: "standard" is the Batch 9 pipeline with the planner /
    # filter / cost / publisher upgrades; "deep" is the recursive
    # tree mode (depth/breadth caps clamped server-side). Unknown
    # modes are rejected, never silently downgraded. None (default)
    # means "the job's depth mode decides" (P3-40).
    mode: str | None = None
    # P3-40: run-time depth-mode override (validated; applies to
    # this run only, the stored mode is unchanged) and domain
    # allow-list override (validated; None = the job's stored list).
    depth_mode: str | None = None
    domains: list[str] | None = None
    # P3-8: opt-in LLM planner. Off by default: the template planner
    # plans, and a run never pays for (or fails on) a model call it
    # did not ask for. On: the planner seam asks the configured
    # model for sub-questions and falls back to the template on any
    # failure or unparseable reply.
    use_llm_planner: StrictBool = False  # FIX49-B
    # P3-27: opt-in pixel read. Off by default (and gated on the
    # pixelRagEnabled setting — the route 403s when the setting is
    # off). On: sources whose text fetch came back thin are also read
    # as screenshot tiles by the vision model (at most 3 pages per
    # run); any pixel failure degrades to text RAG, never a
    # fabricated answer.
    pixel_read: StrictBool = False  # FIX49-B
    # P8-RESEARCH-1 (C14): source focus shaping this run's queries.
    focus: str | None = None


@router.get("/research/search-provider")
async def research_search_provider(
    response: Response, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    response.headers["Cache-Control"] = "no-store"
    return {
        "provider": websearch.configured_search_provider(),
        "enabled": await account_allows_web_search(db, _uid(user)),
    }


# Round R-B: planning is idempotent. Re-creating the same
# not-started plan (review after a reload, a double submit the
# in-page guard cannot see) used to pile identical "planned" rows
# into Recent research. The lock serialises check+insert in this
# process (Sangam is one local backend), so two racing creates
# cannot both mint a copy.
_PLAN_CREATE_LOCK = asyncio.Lock()


def _plan_question_key(question: str) -> str:
    return " ".join((question or "").casefold().split())


async def _create_or_reuse_planned_job(
        db: AsyncSession, *, user_id: str, notebook_id: str | None,
        question: str, breadth: int, depth: int, word_budget: int,
        depth_mode: str, domains: list[str]) -> tuple[ResearchJob, bool]:
    """Return (job, reused). An identical still-planned job for the
    same owner/notebook/shape is returned as-is — its plan review
    state (edits, skips, a rejection) is kept, never reset. A job
    that already ran does not block a fresh plan."""
    async with _PLAN_CREATE_LOCK:
        query = select(ResearchJob).where(
            ResearchJob.user_id == user_id,
            ResearchJob.status == "planned",
            ResearchJob.breadth == breadth,
            ResearchJob.depth == depth,
            ResearchJob.word_budget == word_budget,
            ResearchJob.depth_mode == depth_mode,
            ResearchJob.notebook_id.is_(None) if notebook_id is None
            else ResearchJob.notebook_id == notebook_id,
        ).order_by(ResearchJob.created_at, ResearchJob.id)
        key = _plan_question_key(question)
        matches = [
            row for row in (await db.scalars(query)).all()
            if _plan_question_key(row.question) == key
            and sorted(loads_or(row.domains_json, [])) == sorted(domains)
        ]
        if matches:
            # Pre-fix duplicates may exist: prefer one the user
            # already reviewed (their edits live there), else the
            # earliest. The rest stay listed for the user to delete
            # — never silently deleted here.
            matches.sort(key=lambda row: plan_status(row) == "unreviewed")
            return matches[0], True
        job = ResearchJob(
            id=f"rj-{uuid.uuid4().hex[:12]}", user_id=user_id,
            notebook_id=notebook_id, question=question,
            breadth=breadth, depth=depth, word_budget=word_budget,
            depth_mode=depth_mode, domains_json=json.dumps(domains),
            # P18-PLAN: the search plan is visible (and annotatable)
            # before anything runs — the same deterministic template
            # plan the run would use unreviewed.
            plan_json=json.dumps(plan_queries(question, breadth)),
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)
        return job, False


@router.post("/research/jobs", status_code=201)
async def create_research_job(payload: ResearchJobIn,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    if not payload.question.strip():
        raise HTTPException(status_code=422, detail="Write what you want researched first." )
    if payload.notebook_id:
        notebook = await db.get(Notebook, payload.notebook_id)
        if notebook is None or notebook.user_id != _uid(user):
            raise HTTPException(status_code=404, detail="Notebook not found")
    try:
        breadth, depth, word_budget, depth_mode, domains = _depth_settings(payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    job, reused = await _create_or_reuse_planned_job(
        db, user_id=_uid(user), notebook_id=payload.notebook_id,
        question=payload.question.strip(), breadth=breadth, depth=depth,
        word_budget=word_budget, depth_mode=depth_mode, domains=domains)
    out = research_job_out(job)
    out["reused_existing"] = reused
    return out


@router.get("/research/jobs")
async def list_research_jobs(q: str = "", limit: int = 50, offset: int = 0,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """Recent jobs, newest first. P13-CAPABILITY: ``q`` searches the
    question text (case-insensitive, wildcards literal) before the
    50-row cap, so an old job is findable by what it asked.
    P14-CAPABILITY: the report, learnings and sources match too —
    people remember a finding or a source, not the exact question.
    P15-CAPABILITY: ``limit``/``offset`` page past the first 50
    (older research was unreachable when a search matched more);
    ``total``/``has_more`` say honestly whether more remain."""
    if not 1 <= limit <= 50 or offset < 0:
        raise HTTPException(
            status_code=422,
            detail="limit must be 1-50 and offset must not be negative")
    offset = min(offset, 100_000_000)  # FIX30-BACKEND: SQLite overflow
    needle = q.strip()
    if len(needle) > 200:
        raise HTTPException(status_code=422,
                            detail="Search text is too long (200 max)")
    # FIX32-C: light columns — the list shows id/question/status,
    # but the full entity hauled report_md + plan/queries/sources/
    # learnings/citations/evidence JSON for every listed job (and
    # the count subquery selected them all again for every match).
    # Search predicates still read those columns inside SQLite.
    query = select(ResearchJob.id, ResearchJob.question,
                   ResearchJob.status).where(
        ResearchJob.user_id == _uid(user))
    if needle:
        query = query.where(or_(
            ResearchJob.question.icontains(needle, autoescape=True),
            ResearchJob.report_md.icontains(needle, autoescape=True),
            ResearchJob.learnings_json.icontains(needle, autoescape=True),
            ResearchJob.sources_json.icontains(needle, autoescape=True),
        ))
    from sqlalchemy import func

    total = (await db.execute(
        query.with_only_columns(func.count()))).scalar() or 0
    rows = (await db.execute(query.order_by(
        ResearchJob.updated_at.desc(), ResearchJob.id)
        .limit(limit).offset(offset))).all()
    return {"jobs": [{"id": job.id, "question": job.question,
                      "status": job.status} for job in rows],
            "total": total, "has_more": offset + len(rows) < total}


@router.delete("/research/jobs/{job_id}")
async def delete_research_job(job_id: str,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    """P13-CAPABILITY: delete one of your research jobs and its ledger
    row. Another account's job is the same 404 as a missing one.
    Round T-B: the whole job + ledger journal in the same
    transaction, so Undo brings it back whole — this delete used
    to be permanent with no Undo, unlike calendar/life/habit/
    email-draft deletes. Undo never re-runs or re-spends."""
    from backend.research.deep_research import ResearchRunLedger

    from ..undo_journal import journal_add, research_job_snapshot

    job = await _get_job(db, _uid(user), job_id)
    ledger = await db.get(ResearchRunLedger, job.id)
    entry = await journal_add(
        db, _uid(user), action="delete_research_job",
        surface="research",
        label=f"Deleted research '{job.question[:80]}'",
        inverse_kind="research_job_restore",
        payload={"job": research_job_snapshot(job, ledger)},
        actor="user")
    if ledger is not None:
        await db.delete(ledger)
    await db.delete(job)
    await db.commit()
    out = {"ok": True, "id": job_id}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.get("/research/jobs/{job_id}")
async def get_research_job(job_id: str,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    job = await _get_job(db, _uid(user), job_id)
    return research_job_out(job, await load_ledger(db, job.id))


class ResearchPlanAnnotationIn(BaseModel):
    step_id: str
    text: str | None = Field(default=None, max_length=500)
    comment: str = Field(default="", max_length=500)
    skipped: bool = False


class ResearchPlanDecideIn(BaseModel):
    decision: str  # approve | reject
    annotations: list[ResearchPlanAnnotationIn] = Field(
        default_factory=list, max_length=30)


@router.post("/research/jobs/{job_id}/plan/decide")
async def decide_research_plan(job_id: str,
                               payload: ResearchPlanDecideIn,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Annotate a research plan before it runs (Phase 18 P18-PLAN).

    The steps are read back from the owner's stored plan — never
    trusted from the client — so another account's job is a uniform
    404. Edit replaces a search, a note joins that search, skip
    removes it; approving makes the reviewed plan authoritative at
    run time (no planner replaces it), rejecting blocks the run.
    Nothing has run yet, so re-annotating a planned (or failed) job
    is allowed; a job that already ran cannot be re-planned (409).
    This endpoint itself searches nothing.
    """
    job = await _get_job(db, _uid(user), job_id)
    if job.status not in ("planned", "failed"):
        raise HTTPException(
            status_code=409,
            detail="This research already ran, so its plan can no "
                   "longer be changed. Create a new job to research "
                   "with a different plan.")
    try:
        result = apply_annotations(
            task=job.question, steps=plan_steps_for(job),
            decision=payload.decision,
            annotations=[a.model_dump() for a in payload.annotations])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    job.plan_json = json.dumps(
        {"status": result["status"], "steps": result["steps"]})
    job.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(job)
    out = research_job_out(job, await load_ledger(db, job.id))
    return out


@router.get("/research/source-plugins")
async def research_source_plugins(user=Depends(get_current_user)):
    """P3-8: the research-source plugin shape (see
    ``research.pipeline_upgrade``). Sangam's own web search is the
    only verified source; the federated scholar and verified-claims
    entries are ``planned`` pointers from #68 — no MCP server is
    vendored or called, and the federated integration is a
    follow-up (own survey + live service)."""
    return {"plugins": list_research_source_plugins(),
            "note": ("Plugin shapes only — nothing here installs or "
                     "calls a remote server.")}


async def _default_search(query: str, *, provider: websearch.WebSearchProvider) -> list[dict]:
    results = await websearch.web_search(query, max_results=5, provider=provider)
    # SG-0300 (D-RV-2): propagate the publication date so the curator's
    # recency bonus sees real dates end-to-end instead of only fixtures.
    return [{"title": r.title, "url": r.url, "snippet": r.snippet or "",
             "published_at": r.published_at}
            for r in results]


async def _default_fetch(url: str) -> str:
    from ..ingest_url import fetch_page_text

    # fetch_page_text returns (text, content_type) — P9-BACKEND: this
    # used to return the content type as if it were the page text.
    text, _content_type = await fetch_page_text(url)
    return text


def _build_pixel_reader(db: AsyncSession, user_id: str):
    """P3-27: the run_job pixel seam — one page rendered to tiles and
    read by the vision model. The reader resolves the model per call
    (``pixel_read_page``'s contract); a missing model yields a
    ``no_vision_model`` status, never a fabricated reading. Kept as a
    module-level factory so tests can monkeypatch ``pixel_read_page``
    on this module, the P3-8 seam pattern."""
    async def _pixel_read(url: str, question: str) -> dict:
        return await pixel_read_page(url, question, db=db, user_id=user_id)

    return _pixel_read


class PixelReadIn(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    question: str = Field(min_length=1, max_length=2000)


@router.post("/research/pixel-read")
async def pixel_read_endpoint(
    payload: PixelReadIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P3-27: read one page as screenshot tiles (reference #87
    PixelRAG, stage 1). Renders the URL in the headless browser,
    slices the full-page screenshot into tiles, and asks the
    configured vision-capable chat model to read the tiles for the
    question. Returns the tiles (base64 PNGs) + the vision reading,
    or an honest status: ``no_vision_model`` (no chat model
    configured — the render still happened), ``render_failed`` /
    ``vision_failed`` (the cause in ``error``). A rejected URL
    (non-http(s), credentials, private/loopback host) is a 422.
    Requires the ``pixelRagEnabled`` Research setting."""
    if not await account_allows_pixel_rag(db, _uid(user)):
        raise HTTPException(403, "Pixel RAG is off in Research settings.")
    from ..ingest_url import IngestUrlError  # noqa: PLC0415 — lazy

    try:
        return await pixel_read_page(payload.url, payload.question,
                                     db=db, user_id=_uid(user))
    except IngestUrlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/research/jobs/{job_id}/run")
async def run_research_job(
    job_id: str,
    payload: ResearchRunIn | None = None,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    job = await _get_job(db, _uid(user), job_id)
    if job.status == "done":
        return research_job_out(job, await load_ledger(db, job.id))
    # P18-PLAN: a rejected plan never runs — the user reviews it
    # again (or creates a new job) first.
    if plan_status(job) == "rejected":
        raise HTTPException(
            status_code=409,
            detail="This research plan was rejected, so it will not "
                   "run. Review the plan again or create a new job.")
    if not await account_allows_web_search(db, _uid(user)):
        raise HTTPException(403, "Web search is off in Research settings.")
    # P3-40: the run mode comes from the payload when given, else
    # from the job's depth dial; a run-time depth_mode override is
    # validated and applies to this run only. Unknown values 422.
    try:
        effective_depth = resolve_depth_mode(
            payload.depth_mode if payload and payload.depth_mode is not None
            else getattr(job, "depth_mode", None)
        )
        effective_domains = (
            validate_domains(payload.domains)
            if payload and payload.domains is not None
            else loads_or(getattr(job, "domains_json", "[]"), [])
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    mode = (payload.mode if payload else None) or effective_depth["run_mode"]
    if mode not in ("standard", "deep"):
        raise HTTPException(status_code=422, detail="mode must be 'standard' or 'deep'")
    provider = websearch.configured_search_provider()
    if (
        payload
        and payload.expected_search_provider
        and payload.expected_search_provider != provider
    ):
        raise HTTPException(
            409, "The web search provider changed. Review the new provider and run research again."
        )
    from ..research.focus import adaptive_stop, normalize_focus, shape_query
    try:
        run_focus = normalize_focus(payload.focus if payload else None)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    planner_fn = build_llm_planner(db, _uid(user)) if payload and payload.use_llm_planner else None
    pixel_read_fn = None
    if payload and payload.pixel_read:
        if not await account_allows_pixel_rag(db, _uid(user)):
            raise HTTPException(403, "Pixel RAG is off in Research settings.")
        pixel_read_fn = _build_pixel_reader(db, _uid(user))
    async def _search(q: str) -> list[dict]:
        results = await _default_search(shape_query(q, run_focus),
                                        provider=provider)
        if run_focus == "discussions":
            # P16-REF: real discussion sources, engagement-scored inside
            # a 30-day window, merged ahead of ordinary web results.
            # Sources down -> [] and the web results stand alone.
            from ..research.discussion_rank import (  # noqa: PLC0415
                as_search_results, fetch_discussions)
            discussions = as_search_results(await fetch_discussions(q))
            seen = {r["url"] for r in discussions}
            results = discussions + [r for r in results
                                     if r["url"] not in seen]
        return results

    job = await run_job(
        db,
        job,
        search_fn=_search,
        fetch_fn=_default_fetch,
        planner_fn=planner_fn,
        mode=mode,
        pixel_read_fn=pixel_read_fn,
        # P3-40: the dial's caps + scope ride into the runner. The
        # depth_mode override is passed only when the caller gave
        # one — otherwise the runner plans from the job's own ints
        # and takes only the caps from the stored mode (legacy jobs
        # keep their behaviour).
        depth_mode=(
            effective_depth["mode"]
            if payload and payload.depth_mode is not None else None
        ),
        domains=effective_domains,
    )
    ledger = await load_ledger(db, job.id)
    if job.status == "done":
        # the runs mirror governance: research jobs surface in the Runs centre.
        tokens = 0
        if ledger is not None:
            cost = loads_or(ledger.cost_json, {}) or {}
            tokens = int(cost.get("total_tokens") or 0)
        db.add(
            AgentRun(
                id=f"run-{uuid.uuid4().hex[:12]}",
                user_id=_uid(user),
                kind="research",
                title=f"Research: {job.question[:150]}",
                status="done",
                tokens=tokens,
                steps_json=json.dumps(
                    [{"status": job.status, "sources": len(loads_or(job.sources_json, []))}]
                ),
                created_at=datetime.now(UTC),
            )
        )
        await db.commit()
    out = research_job_out(job, ledger)
    out["focus"] = run_focus
    out["adaptive_stop"] = adaptive_stop(
        loads_or(job.learnings_json, []), loads_or(job.sources_json, []),
        loads_or(job.queries_json, []))
    return out


class ReportIn(BaseModel):
    claims: list[dict] = Field(default_factory=list)


@router.post("/research/jobs/{job_id}/report")
async def report_research_job(
    job_id: str,
    payload: ReportIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    job = await _get_job(db, _uid(user), job_id)
    # D-STAB6-3: corrupt learnings degrade to [] — the endpoint
    # then 422s honestly ("no learnings yet") instead of 500ing.
    learnings = loads_or(job.learnings_json, [])
    if not learnings:
        raise HTTPException(
            status_code=422, detail="Job has no learnings yet — run it before writing a report."
        )
    ledger = await load_ledger(db, job.id)
    ledger_fields = {}
    if ledger is not None:
        ledger_fields = {
            "sections": loads_or(ledger.sections_json, []),
            "cost": loads_or(ledger.cost_json, {}) or None,
        }
    # P3-8: claim confidence — each claim's band from how many cited
    # sources agree with it (never from assertiveness). The report
    # gains a "Claim confidence" section; the response carries the
    # per-claim entries for the UI.
    support = assess_claim_support(payload.claims, learnings)
    claim_confidence = [
        score_claim_confidence(claim, learnings, [support[i]])
        for i, claim in enumerate(payload.claims)
    ]
    try:
        report = write_report(
            job.question,
            learnings,
            payload.claims,
            sections=ledger_fields.get("sections"),
            cost=ledger_fields.get("cost"),
            claim_confidence=claim_confidence,
            # P3-40: a speed job gets a summary report (no Synthesis
            # / per-question sections); balanced/deep get the full one.
            detail=depth_mode_or_default(
                getattr(job, "depth_mode", None))["report_detail"],
        )
    except UncitedClaimError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # P3-22: evidence-traceable-writing validation checklist — the
    # report step is not done until the skill's checklist passes.
    # A failed gate 422s and the report is NOT saved (the job keeps
    # its previous report_md, if any). The gate enforces the existing
    # contracts (flag-not-drop, disclosure of conflicts/thin
    # evidence), so a properly flagged unsupported claim still passes.
    gate = validate_report_checklist(
        report, learnings, payload.claims, support=support
    )
    if not gate["complete"]:
        failed = "; ".join(
            f"{item.get('key') or item.get('index')}: {item.get('reason', '')}"
            for item in gate["failed"]
        )
        raise HTTPException(
            status_code=422,
            detail=(
                "Report failed the evidence-traceable-writing "
                f"validation checklist: {failed}"
            ),
        ) from None
    job.report_md = report
    job.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(job)
    if ledger is not None:
        # P3-8: the cost ledger's completion side is the report just
        # written (prompt side: question + queries + kept passages).
        prompt_text = "\n".join(
            [
                job.question,
                *loads_or(job.queries_json, []),
                *(item.get("text", "") for item in learnings),
            ]
        )
        await upsert_ledger(
            db,
            job,
            claim_confidence=claim_confidence,
            cost=record_cost(
                prompt_text, report, model=(ledger_fields.get("cost") or {}).get("model", "mock")
            ),
        )
    return {
        "job_id": job.id,
        "report": report,
        "citations": loads_or(job.citations_json, []),
        # P3-22: the validation-checklist gate result, so the caller
        # can show which checks passed for this report.
        "checklist": gate,
        # SG-0302 (D-RV-4): semantic support per claim, so the
        # caller can review unsupported citations without parsing
        # the report's Evidence status section.
        "claim_support": support,
        "claim_confidence": claim_confidence,
    }


@router.get("/research/jobs/{job_id}/source-graph")
async def research_source_graph(job_id: str,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    job = await _get_job(db, _uid(user), job_id)
    sources = loads_or(job.sources_json, [])
    return source_graph(sources)


@router.post("/research/jobs/{job_id}/slides")
async def research_slides(job_id: str,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    job = await _get_job(db, _uid(user), job_id)
    if not job.report_md:
        raise HTTPException(
            status_code=422,
            detail="Job has no report yet — write a cited report first.")
    return report_to_slides(job.report_md, loads_or(job.citations_json, []))


@router.post("/notebooks/{notebook_id}/deep-research", status_code=201)
async def notebook_deep_research(notebook_id: str, payload: ResearchJobIn,
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    notebook = await db.get(Notebook, notebook_id)
    if notebook is None or notebook.user_id != _uid(user):
        raise HTTPException(status_code=404, detail="Notebook not found")
    try:
        breadth, depth, word_budget, depth_mode, domains = _depth_settings(payload)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    job, reused = await _create_or_reuse_planned_job(
        db, user_id=_uid(user), notebook_id=notebook_id,
        question=payload.question.strip(), breadth=breadth, depth=depth,
        word_budget=word_budget, depth_mode=depth_mode, domains=domains)
    out = research_job_out(job)
    out["reused_existing"] = reused
    return out


@router.get("/notebooks/{notebook_id}/timeline")
async def notebook_timeline(notebook_id: str,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    notebook = await db.get(Notebook, notebook_id)
    if notebook is None or notebook.user_id != _uid(user):
        raise HTTPException(status_code=404, detail="Notebook not found")
    rows = (await db.execute(
        select(NotebookSource).where(NotebookSource.notebook_id == notebook_id)
        .order_by(NotebookSource.created_at)
    )).scalars().all()
    events = [{
        "event": "source_added", "source_id": row.id, "kind": row.kind,
        "ref": row.ref, "context_mode": row.context_mode,
        "ingest_status": row.ingest_status,
        "at": row.created_at.isoformat() if row.created_at else None,
    } for row in rows]
    return {"notebook_id": notebook_id, "events": events}


# ------------------------------------------------- packs / code map / catalogue

class PackIn(BaseModel):
    path: str = ""
    max_tokens: int = 8000


@router.post("/knowledge/packs")
async def create_pack(payload: PackIn, user=Depends(get_current_user)):
    from ..tools.builtin import _get_workspace_root, _is_path_allowed

    root = _get_workspace_root()
    target = Path(payload.path) if payload.path else root
    if not target.is_absolute():
        target = root / target
    try:
        resolved = target.resolve()
    except (OSError, ValueError) as exc:  # ValueError: NUL byte (FIX18)
        raise HTTPException(status_code=422, detail=f"unresolvable path: {exc}") from exc
    if not _is_path_allowed(resolved):
        raise HTTPException(
            status_code=403,
            detail="Pack path must stay inside the workspace root.")
    try:
        # FIX35-D: the walk + per-file defense scan is sync CPU/IO
        # and ran on the event loop, stalling every chat stream
        # for the whole pack (the code-map refresh precedent).
        return await asyncio.to_thread(
            pack_mod.pack_directory, resolved,
            max_tokens=payload.max_tokens)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class CodeMapIn(BaseModel):
    path: str = ""


@router.post("/knowledge/code-map/refresh")
async def refresh_code_map(payload: CodeMapIn, user=Depends(get_current_user)):
    from ..tools.builtin import _get_workspace_root, _is_path_allowed

    root = _get_workspace_root()
    target = Path(payload.path) if payload.path else root
    if not target.is_absolute():
        target = root / target
    if not _is_path_allowed(target):  # FIX18: helper resolves; NUL-safe
        raise HTTPException(status_code=403, detail="Path must stay inside the workspace root.")
    # OPT-1 (D-OPT1-1): a manual refresh keeps its synchronous-refresh
    # semantics (the caller waits for the fresh graph) but the build
    # runs in a threadpool, never on the event loop.
    return await asyncio.to_thread(code_memory.refresh_if_stale, target)


class ChangeImpactIn(BaseModel):
    symbol: str
    path: str = ""


@router.post("/knowledge/code-map/change-impact")
async def code_change_impact(payload: ChangeImpactIn, user=Depends(get_current_user)):
    from .. import code_graph
    from ..tools.builtin import _get_workspace_root, _is_path_allowed

    root = _get_workspace_root()
    target = Path(payload.path) if payload.path else root
    if not target.is_absolute():
        target = root / target
    if not _is_path_allowed(target):  # FIX18: helper resolves; NUL-safe
        raise HTTPException(status_code=403, detail="Path must stay inside the workspace root.")
    # OPT-1 (D-OPT1-1): the build never runs on the event loop — a
    # stale graph is served at once while the rebuild runs behind it.
    graph, _warning = await code_graph.ensure_fresh_graph_async(target)
    if graph is None:
        raise HTTPException(status_code=422, detail="Code graph could not be built.")
    return code_memory.change_impact(payload.symbol, graph)


@router.post("/knowledge/code-map/analysis")
async def code_map_analysis(payload: CodeMapIn, user=Depends(get_current_user)):
    from .. import code_graph
    from ..tools.builtin import _get_workspace_root, _is_path_allowed

    root = _get_workspace_root()
    target = Path(payload.path) if payload.path else root
    if not target.is_absolute():
        target = root / target
    if not _is_path_allowed(target):  # FIX18: helper resolves; NUL-safe
        raise HTTPException(status_code=403, detail="Path must stay inside the workspace root.")
    # OPT-1 (D-OPT1-1): off the event loop, stale served meanwhile.
    graph, _warning = await code_graph.ensure_fresh_graph_async(target)
    if graph is None:
        raise HTTPException(status_code=422, detail="Code graph could not be built.")
    return {"hubs": code_memory.detect_hubs(graph),
            "surprising_links": code_memory.surprising_links(graph)}


@router.get("/knowledge/catalogue")
async def search_catalogue_endpoint(q: str = "", category: str = "",
                                    kind: str = "",
                                    user=Depends(get_current_user)):
    entries = catalogue_mod.search_catalogue(q=q, category=category, kind=kind)
    if not entries:
        return {"entries": [], "empty_state": (
            "No catalogue entries match. Try a broader search, or browse "
            "all MCP servers and LLM patterns with an empty query."),
            "catalogue_version": catalogue_mod.CATALOGUE_VERSION,
            "curated_on": catalogue_mod.CURATED_ON,
            "note": ("Curated snapshot — verify upstream before installing "
                     "anything. Nothing here installs itself.")}
    return {"entries": entries,
            "catalogue_version": catalogue_mod.CATALOGUE_VERSION,
            "curated_on": catalogue_mod.CURATED_ON,
            "note": ("Curated snapshot — verify upstream before installing "
                     "anything. Nothing here installs itself.")}


# ------------------------------------------- P8-RESEARCH-1 (C14 depth)

class ClarifyIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


@router.post("/research/clarify")
async def research_clarify(payload: ClarifyIn, user=Depends(get_current_user)):
    """Optional clarifying questions before searching; never blocks."""
    from ..research.focus import clarifying_questions

    return clarifying_questions(payload.question)


@router.get("/research/focuses")
async def research_focuses(user=Depends(get_current_user)):
    from ..research.focus import FOCUSES, focus_info

    return {"focuses": [focus_info(f) for f in FOCUSES]}


class DoubleCheckIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    job_id: str | None = None
    sources: list[dict] = Field(default_factory=list, max_length=50)


@router.post("/research/double-check")
async def research_double_check(payload: DoubleCheckIn,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Check an answer's claims against a job's learnings or supplied
    sources: supported / contradicted / unsupported, with spans."""
    from ..research.focus import double_check

    sources = list(payload.sources)
    if payload.job_id:
        job = await _get_job(db, _uid(user), payload.job_id)
        sources = loads_or(job.learnings_json, []) + sources
    if not sources:
        raise HTTPException(
            status_code=422,
            detail="Give a research job_id or sources to check against.")
    return double_check(payload.text, sources)


@router.get("/research/suggestions")
async def research_suggestions(q: str = "",
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Search suggestions from your own research + chat titles only."""
    from ..research.focus import rank_suggestions

    questions = (await db.scalars(select(ResearchJob.question).where(
        ResearchJob.user_id == _uid(user)).limit(200))).all()
    titles = (await db.scalars(select(Chat.title).where(
        Chat.owner_id == _uid(user)).limit(200))).all()
    return {"suggestions": rank_suggestions(
        q, [*(questions or []), *(titles or [])]),
        "note": "From your own history on this account; nothing is "
                "sent to an external suggest service."}
