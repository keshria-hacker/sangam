"""api_routes/failure_modes_routes.py — Phase 3 P3-54: grill + glossary +
diagnosing-bugs + handoff (mattpocock/skills failure-mode fixes, adapted).

* ``POST /api/projects/{id}/grill`` — start a grill interview (hard
  round cap: 10, D-P54-1); ``POST .../grill/{sid}/answer`` asks the
  next question; ``POST .../grill/{sid}/finish`` writes the glossary
  + ADR notes as versioned project artifacts.
* ``GET/PUT /api/projects/{id}/glossary`` — the per-project
  GLOSSARY.md (versioned artifact, D-P54-2).
* ``POST /api/projects/{id}/diagnose`` + ``.../diagnose/{sid}/advance``
  — the phase-gated diagnosing-bugs loop; a fix before a red
  reproduction is rejected (409, D-P54-3).
* ``POST /api/projects/{id}/handoff`` — write the structured handoff
  doc artifact; ``GET .../handoff/latest`` returns the parsed resume
  context a fresh run starts from.

Grill / diagnose sessions live in-process, owner-scoped (like the
browser paused sessions); only their outputs are durable artifacts.
No new tables.
"""
from __future__ import annotations

import json

from backend.auth import get_current_user
from backend.database import get_db
from backend.failure_modes import (
    ADR_TITLE_PREFIX,
    DIAGNOSE_PHASES,
    HANDOFF_TITLE,
    DiagnosingBugsSession,
    FailureModeError,
    Glossary,
    GlossaryTerm,
    GrillSession,
    build_handoff,
    load_project_artifact_text,
    load_project_glossary,
    parse_handoff,
    resume_prompt,
    save_project_glossary,
    store_project_artifact,
)
from backend.models import AgentRun, Project
from backend.project_access import lock_owned_project
from backend.single_call_once import (
    CrossLoopLock,
    KeyedIn,
    PreEffectRefusal,
    rollback_on_error,
    run_create_once,
)
from fastapi import Depends, HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .common import router

_GRILL_SESSIONS: dict[str, dict] = {}
_DIAGNOSE_SESSIONS: dict[str, dict] = {}
_MAX_SESSIONS = 512
# P51-AUTO-AGENT: serialises session check+mutate across loops
# (threaded clients); sessions are in-process by design.
_SESSION_LOCK = CrossLoopLock()


def _remember_session(store: dict, session_id: str, entry: dict) -> None:
    """Register an in-memory session, evicting oldest past the cap
    (P9-BACKEND: these stores previously grew for the process life)."""
    store[session_id] = entry
    while len(store) > _MAX_SESSIONS:
        store.pop(next(iter(store)), None)


async def _owned_project(db: AsyncSession, user_id: str, project_id: str) -> Project:
    project = await db.scalar(select(Project).where(
        Project.id == project_id, Project.user_id == user_id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _get_session(store: dict, session_id: str, user_id: str, project_id: str):
    entry = store.get(session_id)
    if entry is None or entry["user_id"] != user_id or entry["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Session not found")
    return entry["session"]


# ---------------------------------------------------------------------------
# Grill
# ---------------------------------------------------------------------------

class GrillStartIn(KeyedIn):
    topic: str = Field(min_length=1, max_length=500)


class GrillAnswerIn(KeyedIn):
    answer: str = Field(min_length=1, max_length=5000)
    expected_rounds: int | None = Field(default=None, ge=0)
    terms: list[dict] = Field(default_factory=list)
    decision: str | None = None
    alternatives: list[str] = Field(default_factory=list)
    # True when the answer was vague: the branch is re-asked next
    # round (a clarification round, still counted against the cap).
    follow_up: bool = False


@router.post("/projects/{project_id}/grill", status_code=201)
async def start_grill(project_id: str, payload: GrillStartIn,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    """Start a grill interview on a topic. Returns the first question
    and the hard round cap (10, D-P54-1)."""
    await _owned_project(db, user.id, project_id)
    shown_once: dict = {}

    async def _produce():
        session = GrillSession(topic=payload.topic.strip())
        _remember_session(_GRILL_SESSIONS, session.id, {
            "user_id": user.id, "project_id": project_id,
            "session": session})
        out = session.to_dict()
        shown_once.update(out)
        return out

    # P51-AUTO-AGENT: one intent per start — a retry used to
    # mint a second orphan session. Topic rides shown_once;
    # the stored replay is secret-scrubbed.
    return await run_create_once(
        user.id, scope=f"project-grill-start:{project_id}",
        label="grill start", kind="project",
        key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


@router.get("/projects/{project_id}/grill/{session_id}")
async def get_grill(project_id: str, session_id: str,
                    db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    await _owned_project(db, user.id, project_id)
    return _get_session(_GRILL_SESSIONS, session_id, user.id, project_id).to_dict()


@router.post("/projects/{project_id}/grill/{session_id}/answer")
async def answer_grill(project_id: str, session_id: str, payload: GrillAnswerIn,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Answer the current grill question; returns the next question
    (null when the interview is complete or capped)."""
    await _owned_project(db, user.id, project_id)
    shown_once: dict = {}

    async def _produce():
        # P51-AUTO-AGENT: round CAS under the session lock —
        # concurrent different-intent answers to the same round
        # land exactly one; a same-intent retry replays instead
        # of answering the next question with the old answer.
        async with _SESSION_LOCK:
            try:
                session = _get_session(
                    _GRILL_SESSIONS, session_id, user.id, project_id)
            except HTTPException as exc:
                raise PreEffectRefusal(
                    exc.status_code, exc.detail) from exc
            if payload.expected_rounds is not None \
                    and payload.expected_rounds != session.rounds_used:
                raise PreEffectRefusal(
                    409, "This grill has moved on — reload it "
                         "before answering.")
            try:
                terms = [t for t in payload.terms
                         if isinstance(t, dict)]
                session.answer(payload.answer, terms=terms,
                               decision=payload.decision,
                               alternatives=payload.alternatives,
                               follow_up=payload.follow_up)
            except FailureModeError as exc:
                raise PreEffectRefusal(409, str(exc)) from exc
            out = session.to_dict()
            shown_once.update(out)
            return out

    return await run_create_once(
        user.id,
        scope=f"project-grill-answer:{project_id}:{session_id}",
        label="grill answer", kind="project",
        key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once, status_code=200)


@router.post("/projects/{project_id}/grill/{session_id}/finish")
async def finish_grill(project_id: str, session_id: str,
                       payload: KeyedIn | None = None,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Finish the grill and write its outputs as versioned project
    artifacts: GLOSSARY.md (terms collected) + ADR notes (decisions
    + any branches the round cap left open).

    P46-AUTO-AGENT: one claimed intent per finish — a retry used
    to append another glossary + ADR version pair. The project
    lock also serialises the version appends across intents
    (concurrent first writes could mint two artifacts or the
    same version number). A missing session refuses pre-effect."""
    shown_once: dict = {}

    async def _produce():
        try:
            await lock_owned_project(db, project_id, user.id)
            session = _get_session(
                _GRILL_SESSIONS, session_id, user.id, project_id)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, exc.detail) from exc
        glossary = Glossary(session.terms)
        glossary_art, glossary_ver = await save_project_glossary(
            db, user.id, project_id, glossary)
        adr_art, adr_ver = await store_project_artifact(
            db, user.id, project_id,
            f"{ADR_TITLE_PREFIX}{session.topic[:120]}",
            session.to_adr_markdown())
        await db.commit()
        out = {
            "id": session.id, "topic": session.topic,
            "status": session.status,
            "rounds_used": session.rounds_used,
            "open_branches": session.open_branches(),
            "glossary_artifact_id": glossary_art.id,
            "glossary_version": glossary_ver.version,
            "adr_artifact_id": adr_art.id,
            "adr_version": adr_ver.version,
        }
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"project-grill-finish:{project_id}:{session_id}",
        label="grill finish", kind="project",
        key=payload.idempotency_key if payload else None,
        produce=rollback_on_error(db, _produce), shown_once=shown_once, status_code=200)


# ---------------------------------------------------------------------------
# Glossary
# ---------------------------------------------------------------------------

class GlossaryPutIn(KeyedIn):
    terms: list[dict] | None = None
    markdown: str | None = None
    expected_version: int | None = Field(default=None, ge=0)


@router.get("/projects/{project_id}/glossary")
async def get_glossary(project_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """The project's glossary: terms + latest GLOSSARY.md version
    (version 0 / artifact null when the project has none yet)."""
    await _owned_project(db, user.id, project_id)
    glossary = await load_project_glossary(db, user.id, project_id)
    _, version, artifact_id = await load_project_artifact_text(
        db, user.id, project_id, "GLOSSARY.md")
    return {"terms": [t.to_dict() for t in glossary.terms],
            "markdown": glossary.to_markdown(),
            "version": version, "artifact_id": artifact_id}


@router.put("/projects/{project_id}/glossary")
async def put_glossary(project_id: str, payload: GlossaryPutIn,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """Replace the project's glossary (terms list, or raw markdown).
    Every save appends a new GLOSSARY.md version."""
    # P46-AUTO-AGENT: parse/validate before the claim (refusals
    # burn no intent), then one claimed intent per save — a
    # retry used to append a duplicate GLOSSARY.md version. The
    # project lock serialises appends across intents, so
    # concurrent saves land as unique sequential versions on
    # one artifact instead of racing the version counter.
    await _owned_project(db, user.id, project_id)
    if payload.markdown is not None:
        glossary = Glossary.from_markdown(payload.markdown)
    elif payload.terms is not None:
        glossary = Glossary()
        for raw in payload.terms:
            if not isinstance(raw, dict) or not raw.get("term"):
                raise HTTPException(status_code=422,
                                    detail="Each glossary term needs a term and a definition.")
            try:
                glossary.add_term(str(raw["term"]), str(raw.get("definition") or ""))
            except FailureModeError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
    else:
        raise HTTPException(status_code=422,
                            detail="Provide terms or markdown.")
    shown_once: dict = {}

    async def _produce():
        try:
            await lock_owned_project(db, project_id, user.id)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, exc.detail) from exc
        # P51-AUTO-AGENT: expected-version CAS inside produce
        # under the project lock — a stale editor refuses plainly
        # (intent released) instead of silently overwriting the
        # newer glossary; the winning intent replays stored.
        if payload.expected_version is not None:
            _, current, _ = await load_project_artifact_text(
                db, user.id, project_id, "GLOSSARY.md")
            if payload.expected_version != current:
                raise PreEffectRefusal(
                    409, "The glossary has changed since you "
                         "loaded it — reload before saving.")
        art, version = await save_project_glossary(
            db, user.id, project_id, glossary)
        await db.commit()
        out = {"terms": [t.to_dict() for t in glossary.terms],
               "markdown": glossary.to_markdown(),
               "version": version.version, "artifact_id": art.id}
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"project-glossary-save:{project_id}",
        label="glossary save", kind="project",
        key=payload.idempotency_key, produce=rollback_on_error(db, _produce),
        shown_once=shown_once, status_code=200)


# ---------------------------------------------------------------------------
# Diagnosing bugs
# ---------------------------------------------------------------------------

class DiagnoseStartIn(KeyedIn):
    bug: str = Field(min_length=1, max_length=2000)


class DiagnoseAdvanceIn(KeyedIn):
    phase: str = Field(min_length=1, max_length=32)
    evidence: dict = Field(default_factory=dict)
    expected_phase: str | None = Field(default=None, max_length=32)


@router.post("/projects/{project_id}/diagnose", status_code=201)
async def start_diagnose(project_id: str, payload: DiagnoseStartIn,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Start a diagnosing-bugs run: the phase-gated loop
    reproduce → minimise → hypothesise → instrument → fix →
    regression-test (D-P54-3)."""
    await _owned_project(db, user.id, project_id)
    shown_once: dict = {}

    async def _produce():
        session = DiagnosingBugsSession(bug=payload.bug.strip())
        _remember_session(_DIAGNOSE_SESSIONS, session.id, {
            "user_id": user.id, "project_id": project_id,
            "session": session})
        out = session.to_dict()
        shown_once.update(out)
        return out

    # P51-AUTO-AGENT: one intent per start (grill sibling).
    return await run_create_once(
        user.id, scope=f"project-diagnose-start:{project_id}",
        label="diagnose start", kind="project",
        key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


@router.get("/projects/{project_id}/diagnose/{session_id}")
async def get_diagnose(project_id: str, session_id: str,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    await _owned_project(db, user.id, project_id)
    return _get_session(_DIAGNOSE_SESSIONS, session_id, user.id, project_id).to_dict()


@router.post("/projects/{project_id}/diagnose/{session_id}/advance")
async def advance_diagnose(project_id: str, session_id: str, payload: DiagnoseAdvanceIn,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Record one phase's evidence. Out-of-order phases, a reproduce
    step that never went red, a fix before a red reproduction, and a
    regression step that did not pass are all rejected (409)."""
    await _owned_project(db, user.id, project_id)
    if payload.phase not in DIAGNOSE_PHASES:
        raise HTTPException(status_code=422,
                            detail="That diagnose step is not supported. Use reproduce, minimise, hypothesise, instrument, fix or regression.")  # P51B56-B plain words
    shown_once: dict = {}

    async def _produce():
        # P51-AUTO-AGENT: phase CAS under the session lock; a
        # same-intent retry replays the recorded phase instead
        # of 409-ing as out-of-order, and evidence rides
        # shown_once so the stored replay is secret-scrubbed.
        async with _SESSION_LOCK:
            try:
                session = _get_session(
                    _DIAGNOSE_SESSIONS, session_id, user.id, project_id)
            except HTTPException as exc:
                raise PreEffectRefusal(
                    exc.status_code, exc.detail) from exc
            if payload.expected_phase is not None \
                    and payload.expected_phase != session.current_phase:
                raise PreEffectRefusal(
                    409, "This diagnosis has moved on — reload "
                         "it before advancing.")
            try:
                out = session.advance(
                    payload.phase, evidence=payload.evidence)
            except FailureModeError as exc:
                raise PreEffectRefusal(409, str(exc)) from exc
            shown_once.update(out)
            return out

    return await run_create_once(
        user.id,
        scope=f"project-diagnose-advance:{project_id}:{session_id}",
        label="diagnose advance", kind="project",
        key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce),
        shown_once=shown_once, status_code=200)


# ---------------------------------------------------------------------------
# Handoff
# ---------------------------------------------------------------------------

class HandoffIn(KeyedIn):
    goal: str | None = None
    done: list[str] = Field(default_factory=list)
    pending: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    glossary_terms: list[dict] | None = None
    next_step: str | None = None
    run_id: str | None = None


@router.post("/projects/{project_id}/handoff", status_code=201)
async def create_handoff(project_id: str, payload: HandoffIn,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Compact the work into a structured handoff doc artifact
    (goal / decisions / done / pending / glossary terms / next step).
    When ``run_id`` is given and the caller omits goal/done, they
    are derived from the run's record (title + step kinds); the
    caller's lists always win when supplied."""
    # P46-AUTO-AGENT: one claimed intent per handoff — a retry
    # used to append a duplicate handoff version. A missing run
    # refuses pre-effect; the project lock serialises version
    # appends across intents (see glossary save). Exact markdown
    # rides shown_once; the stored replay is secret-scrubbed.
    shown_once: dict = {}

    async def _produce():
        try:
            await lock_owned_project(db, project_id, user.id)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, exc.detail) from exc
        return await _create_handoff_once(
            db, user, project_id, payload, shown_once)

    return await run_create_once(
        user.id, scope=f"project-handoff-create:{project_id}",
        label="project handoff", kind="project",
        key=payload.idempotency_key, produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


async def _create_handoff_once(db, user, project_id, payload, shown_once):
    goal = (payload.goal or "").strip()
    done = list(payload.done)
    if payload.run_id:
        run = await db.get(AgentRun, payload.run_id)
        if run is None or run.user_id != user.id:
            raise PreEffectRefusal(404, "Run not found")
        if not goal:
            goal = run.title or ""
        if not done:
            steps: list = []
            try:
                steps = json.loads(run.steps_json or "[]")
            except (ValueError, TypeError, RecursionError):
                steps = []
            done = [f"Run {run.title} ({run.status})"]
            for step in steps:
                if not isinstance(step, dict):
                    continue
                if step.get("kind") == "tool_call" and step.get("tool") in ("write_file", "edit_file"):
                    args = step.get("tool_args") or {}
                    path = args.get("path") if isinstance(args, dict) else None
                    if path:
                        done.append(f"Wrote {path}")
            if run.status in ("interrupted", "error") and not payload.pending:
                payload.pending.append(
                    f"Run {run.id} ended {run.status}: resume it before continuing.")
    if payload.glossary_terms is None:
        glossary = await load_project_glossary(db, user.id, project_id)
        terms = glossary.terms
    else:
        terms = [GlossaryTerm(term=str(t.get("term")), definition=str(t.get("definition") or ""))
                 for t in payload.glossary_terms
                 if isinstance(t, dict) and t.get("term")]
    markdown = build_handoff(
        goal=goal, done=done, pending=list(payload.pending),
        decisions=list(payload.decisions), glossary_terms=terms,
        next_step=payload.next_step or "")
    art, version = await store_project_artifact(
        db, user.id, project_id, HANDOFF_TITLE, markdown)
    await db.commit()
    out = {"artifact_id": art.id, "version": version.version,
           "markdown": markdown, "parsed": parse_handoff(markdown)}
    shown_once.update(out)
    return out


@router.get("/projects/{project_id}/handoff/latest")
async def latest_handoff(project_id: str, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """The latest handoff doc, parsed into the structured resume
    context a fresh run starts from (plus the resume prompt)."""
    await _owned_project(db, user.id, project_id)
    content, version, artifact_id = await load_project_artifact_text(
        db, user.id, project_id, HANDOFF_TITLE)
    if content is None:
        raise HTTPException(status_code=404, detail="No handoff written for this project yet")
    parsed = parse_handoff(content)
    return {"artifact_id": artifact_id, "version": version,
            "markdown": content, "parsed": parsed,
            "resume_prompt": resume_prompt(parsed)}
