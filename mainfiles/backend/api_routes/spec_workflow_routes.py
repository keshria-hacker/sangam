"""
api_routes/spec_workflow_routes.py — Phase 3 P3-12: spec-driven
workflow routes (reference #14 spec-kit, ADAPT, idea-level only).

  POST /api/projects/{project_id}/specs
  GET  /api/projects/{project_id}/specs
  POST /api/engineering/{pid}/chain/converge
  GET  /api/engineering/{pid}/chain/converge
  POST /api/engineering/{pid}/chain/bugs
  GET  /api/engineering/{pid}/chain/bugs
  POST /api/engineering/{pid}/chain/bugs/{bug_id}/fix
  POST /api/engineering/{pid}/chain/bugs/{bug_id}/verify
  POST /api/engineering/{pid}/chain/ideas
  GET  /api/engineering/{pid}/chain/ideas
  POST /api/engineering/{pid}/chain/ideas/{idea_id}/advance

Project routes are owner-only (``_owned_project``); chain routes
are owner-or-legacy scoped through ``_get_pipe`` (P5-C, same as
``engineering_routes``).

P43-AUTO-AGENT: every mutation claims one client intent
(``idempotency_key``, P32 claim via ``single_call_once``) so a
double-click, lost response or restored draft cannot duplicate a
spec/bug/idea row or re-execute a recorded test command; state
refusals are pre-effect (intent unburned, replay still answers
after state moves). One chain mutation per pipeline at a time
across intents, shared with the engineering routes
(``spec_chain.CHAIN_BUSY``). A verified bug is closed: the same
verdict answers the record, a different one is a plain 409.
"""
from __future__ import annotations

from backend import pipeline_agents
from backend.artifact_staging import ArtifactIn, stage_artifact
from backend.auth import get_current_user, tool_owner_id
from backend.database import get_db
from backend.engineering_pipeline import (
    EngineeringPipeline,
    get_visible_pipeline,
    new_pipeline_id,
)
from backend.models import ProjectDocument
from backend.run_history import scrub_replay_value
from backend.single_call_once import (
    KeyedIn,
    PreEffectRefusal,
    run_create_once,
)
from backend.spec_chain import (
    CHAIN_BUSY,
    SpecChainArtifact,
    advance_chain,
    list_chain,
    new_chain_id,
    spec_markers,
)
from backend.spec_workflow import (
    BUG_VERDICTS,
    IDEA_DECISIONS,
    IDEA_STAGES,
    MAX_BUG_FIX_ROUNDS,
    converge_loop,
    find_spec_artifact_id,
    find_spec_artifact_ids,
    latest_convergence_report,
    list_project_specs,
    new_bug_id,
    new_idea_id,
    parse_bug_records,
    parse_idea_records,
    publish_bug_artifact,
    publish_idea_artifact,
    render_bug_record,
    render_constitution,
    render_idea_record,
    render_plan_with_markers,
    render_spec_from_inputs,
    render_tasks_with_checks,
    resolve_spec_project,
    spec_footer,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .common import router
from ..project_access import _owned_project, lock_owned_project


class SpecTaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    files: list[str] = Field(min_length=1, max_length=20)
    parallel: bool = False
    covers: list[str] = []
    test_command: str = ""


class SpecPlanIn(BaseModel):
    research: str = ""
    data_model: str = ""
    contracts: str = ""
    quickstart: str = ""


class SpecCreateIn(KeyedIn):
    title: str = Field(min_length=1, max_length=200)
    problem: str = ""
    goals: list[str] = Field(default_factory=list, max_length=50)
    constraints: list[str] = Field(default_factory=list, max_length=50)
    principles: list[str] = Field(min_length=1, max_length=50)
    plan: SpecPlanIn = SpecPlanIn()
    tasks: list[SpecTaskIn] = Field(min_length=1, max_length=100)


class BugIn(KeyedIn):
    title: str = Field(min_length=1, max_length=200)
    symptoms: str = ""
    reproduction: str = ""


class BugFixIn(KeyedIn):
    test_command: str = Field(min_length=1, max_length=500)
    note: str = ""


class BugVerifyIn(KeyedIn):
    verdict: str
    evidence: str = ""


class IdeaIn(KeyedIn):
    title: str = Field(min_length=1, max_length=200)
    problem: str = ""


class IdeaAdvanceIn(KeyedIn):
    stage: str
    artifact: str = ""
    decision: str | None = None
    rationale: str = ""


async def _get_pipe(db: AsyncSession, pid: str) -> EngineeringPipeline:
    # P5-C: owner-or-legacy; wrong-owner is a 404, same as missing.
    pipe = await get_visible_pipeline(db, pid, tool_owner_id.get())
    if pipe is None:
        raise HTTPException(404, "Engineering pipeline not found")
    return pipe


def _owner(pipe: EngineeringPipeline | None = None) -> str:
    return tool_owner_id.get() or (pipe.user_id if pipe else None) or ""


def _claim_chain(pid: str) -> None:
    """One chain mutation per pipeline at a time across intents
    (P43, shared with engineering routes). Refused before any
    effect, so the caller's intent is not burned."""
    if pid in CHAIN_BUSY:
        raise PreEffectRefusal(
            409, "This pipeline is busy with another step; wait for "
                 "that to finish, then try again.")
    CHAIN_BUSY.add(pid)


async def _publish_stage(  # noqa: PLR0913, PLR0917 — one call per stage;
        db: AsyncSession, user_id: str, project_id: str,  # with the ids
        pipe_id: str, spec_title: str, stage: str,  # it needs; a dict
        content: str) -> str:  # would hide the required fields
    """Publish one chain stage as a versioned 'spec' artifact in the
    project, footer-linked to the pipeline (D-P312-1)."""
    art, _ver = stage_artifact(
        db, user_id, ArtifactIn(
            title=f"Spec: {spec_title} — {stage}", type="spec",
            content=content + spec_footer(pipe_id)))
    db.add(ProjectDocument(project_id=project_id, artifact_id=art.id))
    await db.commit()
    return art.id


def _bug_rows(pid: str):
    return select(SpecChainArtifact).where(
        SpecChainArtifact.pipeline_id == pid,
        SpecChainArtifact.stage == "bugfix").order_by(
            SpecChainArtifact.position)


def _idea_rows(pid: str):
    return select(SpecChainArtifact).where(
        SpecChainArtifact.pipeline_id == pid,
        SpecChainArtifact.stage == "idea").order_by(
            SpecChainArtifact.position)


async def _add_chain_row(db: AsyncSession, pid: str, stage: str,
                         artifact: str) -> SpecChainArtifact:
    chain = await list_chain(db, pid)
    row = SpecChainArtifact(
        id=new_chain_id("chain"), pipeline_id=pid, stage=stage,
        artifact=artifact, position=len(chain))
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


# --------------------------------------------------------------------- specs
@router.post("/projects/{project_id}/specs", status_code=201)
async def create_project_spec(project_id: str, payload: SpecCreateIn,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    # Read-only ownership check before the claim: the write lock
    # (an UPDATE) must not be held across the claim, whose insert
    # runs on another connection and would wait on SQLite forever.
    await _owned_project(db, project_id, user.id)
    shown_once: dict = {}

    async def _produce():
        try:
            await lock_owned_project(db, project_id, user.id)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, exc.detail) from exc
        pipe = EngineeringPipeline(id=new_pipeline_id(), title=payload.title,
                                   goal=payload.problem or "",
                                   user_id=user.id)
        db.add(pipe)
        await db.commit()
        spec_text = render_spec_from_inputs(
            payload.title, payload.problem, payload.goals, payload.constraints)
        plan_text = render_plan_with_markers(
            spec_text, payload.plan.research, payload.plan.data_model,
            payload.plan.contracts, payload.plan.quickstart)
        tasks_text = render_tasks_with_checks(
            [{"title": t.title, "files": t.files, "parallel": t.parallel,
              "covers": t.covers, "test_command": t.test_command}
             for t in payload.tasks])
        stages = [
            ("constitution", render_constitution(payload.principles)),
            ("spec", spec_text),
            ("plan", plan_text),
            ("tasks", tasks_text),
        ]
        published: dict[str, str] = {}
        try:
            await advance_chain(db, pipe.id, "constitution",
                                artifact=stages[0][1])
            published["constitution"] = await _publish_stage(
                db, user.id, project_id, pipe.id, payload.title,
                "constitution", stages[0][1])
            await advance_chain(db, pipe.id, "spec", artifact=spec_text)
            # The chain orders clarify between spec and plan. Clarify
            # resolves the spec's own markers (at most 5 per the chain's
            # cap — any remainder is resolved by the plan's research,
            # which names every marker verbatim); a marker-free spec
            # records that there was nothing to clarify. The published
            # spec artifact is the clarified spec, matching the chain's
            # stored row.
            markers = spec_markers(spec_text)
            clarifications = (
                [{"question": m,
                  "answer": "Resolved during planning — see the plan's "
                            "research section."} for m in markers[:5]]
                if markers else
                [{"question": "Are there open questions in this spec?",
                  "answer": "No — the spec carries no "
                            "[NEEDS CLARIFICATION] markers."}])
            await advance_chain(db, pipe.id, "clarify", artifact="",
                                clarifications=clarifications)
            chain = await list_chain(db, pipe.id)
            clarified = next(c.artifact for c in chain if c.stage == "spec")
            published["spec"] = await _publish_stage(
                db, user.id, project_id, pipe.id, payload.title,
                "spec", clarified)
            for stage, artifact in stages[2:]:
                await advance_chain(db, pipe.id, stage, artifact=artifact)
                published[stage] = await _publish_stage(
                    db, user.id, project_id, pipe.id, payload.title, stage,
                    artifact)
        except ValueError as exc:
            # A partial chain is legitimate in-progress state (D-P312-2);
            # the caller gets the pipeline id to continue stage by stage.
            raise HTTPException(422, f"{exc} (pipeline {pipe.id}, "
                                     f"published stages: "
                                     f"{', '.join(published) or 'none'})") from exc
        shown_once["title"] = payload.title
        return {"pipeline_id": pipe.id, "title": payload.title,
                "stages": list(published), "artifacts": published}

    return await run_create_once(
        user.id, scope=f"spec-create-{project_id}",
        label="spec create", kind="engineering",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=201)


@router.get("/projects/{project_id}/specs")
async def get_project_specs(project_id: str,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    await _owned_project(db, project_id, user.id)
    return await list_project_specs(db, project_id, user.id)


# ----------------------------------------------------------------- convergence
@router.post("/engineering/{pid}/chain/converge")
async def chain_converge(pid: str, payload: KeyedIn | None = None,
                         db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)

    async def _produce():
        _claim_chain(pid)
        try:
            try:
                return await converge_loop(db, pid)
            except ValueError as exc:
                # No spec/tasks yet: refused before any command ran.
                raise PreEffectRefusal(422, str(exc)) from exc
        finally:
            CHAIN_BUSY.discard(pid)

    return await run_create_once(
        _owner(pipe), scope=f"spec-converge-{pid}",
        label="convergence check", kind="engineering",
        key=payload.idempotency_key if payload else None,
        produce=_produce, status_code=200)


@router.get("/engineering/{pid}/chain/converge")
async def get_chain_converge(pid: str, db: AsyncSession = Depends(get_db)):
    await _get_pipe(db, pid)
    report = await latest_convergence_report(db, pid)
    if report is None:
        raise HTTPException(404, "No convergence round has run yet")
    return report


# ----------------------------------------------------------------------- bugs
@router.post("/engineering/{pid}/chain/bugs", status_code=201)
async def create_bug(pid: str, payload: BugIn,
                     db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)

    async def _produce():
        _claim_chain(pid)
        try:
            bug_id = new_bug_id()
            row = await _add_chain_row(
                db, pid, "bugfix",
                render_bug_record(bug_id, payload.title, "assessed",
                                  symptoms=payload.symptoms,
                                  reproduction=payload.reproduction))
            # P3-51 (D-P51-4): the bug record is also a versioned
            # artifact in the project-local bugs folder; None when
            # the pipeline has no published spec to resolve a
            # project from.
            artifact_id = await publish_bug_artifact(db, pid, bug_id)
            return {"id": bug_id, "status": "assessed", "row_id": row.id,
                    "artifact_id": artifact_id}
        finally:
            CHAIN_BUSY.discard(pid)

    return await run_create_once(
        _owner(pipe), scope=f"spec-bug-create-{pid}",
        label="bug record", kind="engineering",
        key=payload.idempotency_key, produce=_produce, status_code=201)


@router.get("/engineering/{pid}/chain/bugs")
async def list_bugs(pid: str, db: AsyncSession = Depends(get_db)):
    await _get_pipe(db, pid)
    rows = await db.execute(_bug_rows(pid))
    bugs = parse_bug_records(list(rows.scalars().all()))
    project = await resolve_spec_project(db, pid)
    # FIX31-C: one batched artifact lookup, not one query per bug.
    artifact_ids = {}
    if project is not None and bugs:
        artifact_ids = await find_spec_artifact_ids(
            db, project["project_id"], project["user_id"],
            [f"Bugs/{b['id']} — {b['title']}" for b in bugs.values()])
    return [{"id": b["id"], "title": b["title"],
             "status": b["status"], "verdict": b["verdict"],
             "fix_attempts": len(b["fix_attempts"]),
             "artifact_id": artifact_ids.get(
                 f"Bugs/{b['id']} — {b['title']}")}
            for b in bugs.values()]


@router.post("/engineering/{pid}/chain/bugs/{bug_id}/fix")
async def fix_bug(pid: str, bug_id: str, payload: BugFixIn,
                  db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)

    async def _produce():
        _claim_chain(pid)
        try:
            rows = await db.execute(_bug_rows(pid))
            bugs = parse_bug_records(list(rows.scalars().all()))
            bug = bugs.get(bug_id)
            if bug is None:
                raise PreEffectRefusal(404, f"Unknown bug {bug_id}")
            if bug["status"] == "verified":
                raise PreEffectRefusal(
                    422, "Bug is already verified (closed); a "
                         "regression is a new bug")
            if len(bug["fix_attempts"]) >= MAX_BUG_FIX_ROUNDS:
                raise PreEffectRefusal(
                    422, f"fix loop cap reached: "
                         f"{MAX_BUG_FIX_ROUNDS} rounds maximum")
            passed, out = pipeline_agents.run_tests(payload.test_command)
            # P43: output and note are scrubbed before they are
            # stored in the chain row or returned (run_tests already
            # scrubs at the source; this covers the note and any
            # other runner).
            out = scrub_replay_value(out or "")
            note = scrub_replay_value(payload.note or "")
            attempt_no = len(bug["fix_attempts"]) + 1
            # One line per attempt (output flattened) so the latest
            # row stays self-contained: the attempt regex captures
            # the whole attempt.
            out_flat = " ".join(out.split())[-500:]
            attempt = (f"- Fix {attempt_no}: `{payload.test_command}` → "
                       f"{'passed' if passed else 'failed'}"
                       + (f" — {note}" if note else "")
                       + (f" — output: {out_flat}" if out_flat else ""))
            attempts = bug["fix_attempts"] + [attempt]
            row = await _add_chain_row(
                db, pid, "bugfix",
                render_bug_record(bug_id, bug["title"], "fix-attempted",
                                  symptoms=_symptoms_of(bug),
                                  fix_attempts=attempts))
            artifact_id = await publish_bug_artifact(db, pid, bug_id)
            return {"id": bug_id, "fix_round": attempt_no,
                    "test_passed": passed, "test_output": out,
                    "row_id": row.id, "artifact_id": artifact_id}
        finally:
            CHAIN_BUSY.discard(pid)

    return await run_create_once(
        _owner(pipe), scope=f"spec-bug-fix-{pid}-{bug_id}",
        label="bug fix attempt", kind="engineering",
        key=payload.idempotency_key, produce=_produce, status_code=200)


def _symptoms_of(bug: dict) -> str:
    """Carry the assessed symptoms forward into later bug events so
    the latest row stays self-contained."""
    text = bug.get("artifact") or ""
    if "## Symptoms" not in text:
        return ""
    body = text.split("## Symptoms", 1)[1].split("## ", 1)[0]
    return body.strip() or ""


@router.post("/engineering/{pid}/chain/bugs/{bug_id}/verify")
async def verify_bug(pid: str, bug_id: str, payload: BugVerifyIn,
                     db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)
    if payload.verdict not in BUG_VERDICTS:
        raise HTTPException(
            422, "verdict must be 'verified', 'partial' or 'failed'")

    async def _produce():
        _claim_chain(pid)
        try:
            rows = list((await db.execute(
                _bug_rows(pid))).scalars().all())
            bugs = parse_bug_records(rows)
            bug = bugs.get(bug_id)
            if bug is None:
                raise PreEffectRefusal(404, f"Unknown bug {bug_id}")
            if bug["status"] == "verified":
                # P43 approval integrity: verified is closed. The
                # same verdict answers the existing record (no new
                # row or artifact version); a different verdict
                # cannot flip it — a regression is a new bug.
                if payload.verdict != "verified":
                    raise PreEffectRefusal(
                        409, "Bug is already verified (closed); a "
                             "regression is a new bug")
                row_id = next(
                    (r.id for r in reversed(rows)
                     if f"Bug: {bug_id}" in (r.artifact or "")), None)
                artifact_id = None
                project = await resolve_spec_project(db, pid)
                if project is not None:
                    artifact_id = await find_spec_artifact_id(
                        db, project["project_id"], project["user_id"],
                        f"Bugs/{bug_id} — {bug['title']}")
                return {"id": bug_id, "status": "verified",
                        "verdict": "verified", "row_id": row_id,
                        "artifact_id": artifact_id}
            if not bug["fix_attempts"]:
                raise PreEffectRefusal(
                    422, "verify requires at least one fix attempt first")
            row = await _add_chain_row(
                db, pid, "bugfix",
                render_bug_record(
                    bug_id, bug["title"], payload.verdict,
                    symptoms=_symptoms_of(bug),
                    fix_attempts=bug["fix_attempts"],
                    verdict=payload.verdict,
                    evidence=scrub_replay_value(payload.evidence or "")))
            artifact_id = await publish_bug_artifact(db, pid, bug_id)
            return {"id": bug_id, "status": payload.verdict,
                    "verdict": payload.verdict, "row_id": row.id,
                    "artifact_id": artifact_id}
        finally:
            CHAIN_BUSY.discard(pid)

    return await run_create_once(
        _owner(pipe), scope=f"spec-bug-verify-{pid}-{bug_id}",
        label="bug verdict", kind="engineering",
        key=payload.idempotency_key, produce=_produce, status_code=200)


# ---------------------------------------------------------------------- ideas
@router.post("/engineering/{pid}/chain/ideas", status_code=201)
async def create_idea(pid: str, payload: IdeaIn,
                      db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)

    async def _produce():
        _claim_chain(pid)
        try:
            idea_id = new_idea_id()
            row = await _add_chain_row(
                db, pid, "idea",
                render_idea_record(idea_id, payload.title, "intake",
                                   problem=payload.problem))
            return {"id": idea_id, "stage": "intake", "row_id": row.id}
        finally:
            CHAIN_BUSY.discard(pid)

    return await run_create_once(
        _owner(pipe), scope=f"spec-idea-create-{pid}",
        label="idea record", kind="engineering",
        key=payload.idempotency_key, produce=_produce, status_code=201)


@router.get("/engineering/{pid}/chain/ideas")
async def list_ideas(pid: str, db: AsyncSession = Depends(get_db)):
    await _get_pipe(db, pid)
    rows = await db.execute(_idea_rows(pid))
    ideas = parse_idea_records(list(rows.scalars().all()))
    project = await resolve_spec_project(db, pid)
    # FIX31-C: one batched artifact lookup, not one query per idea.
    artifact_ids = {}
    if project is not None and ideas:
        artifact_ids = await find_spec_artifact_ids(
            db, project["project_id"], project["user_id"],
            [f"Ideas/{i['id']} — {i['title']}" for i in ideas.values()])
    return [{"id": i["id"], "title": i["title"],
             "stage": i["stage"], "decision": i["decision"],
             "artifact_id": artifact_ids.get(
                 f"Ideas/{i['id']} — {i['title']}")}
            for i in ideas.values()]


@router.post("/engineering/{pid}/chain/ideas/{idea_id}/advance")
async def advance_idea(pid: str, idea_id: str, payload: IdeaAdvanceIn,
                       db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)
    if payload.stage not in IDEA_STAGES or payload.stage == "intake":
        raise HTTPException(
            422, "stage must be research, define, shape or decide")

    async def _produce():
        _claim_chain(pid)
        try:
            rows = await db.execute(_idea_rows(pid))
            ideas = parse_idea_records(list(rows.scalars().all()))
            idea = ideas.get(idea_id)
            if idea is None:
                raise PreEffectRefusal(404, f"Unknown idea {idea_id}")
            expected = IDEA_STAGES[IDEA_STAGES.index(idea["stage"]) + 1] \
                if IDEA_STAGES.index(idea["stage"]) + 1 < len(IDEA_STAGES) \
                else None
            if expected is None:
                raise PreEffectRefusal(
                    422, "Idea assessment is already decided")
            if payload.stage != expected:
                raise PreEffectRefusal(
                    422, f"Out of order: next idea stage is "
                         f"'{expected}', not '{payload.stage}'")
            decision = None
            if payload.stage == "decide":
                if payload.decision not in IDEA_DECISIONS:
                    raise PreEffectRefusal(
                        422, "decide requires decision 'go', "
                             "'needs-clarification' or 'kill'")
                if not payload.rationale.strip():
                    raise PreEffectRefusal(
                        422, "decide requires a rationale")
                decision = payload.decision
            # Carry the problem statement forward so the latest row
            # stays self-contained.
            problem = ""
            text = idea.get("artifact") or ""
            if "## Problem" in text:
                problem = text.split("## Problem", 1)[1] \
                    .split("## ", 1)[0].strip()
            row = await _add_chain_row(
                db, pid, "idea",
                render_idea_record(idea_id, idea["title"], payload.stage,
                                   problem=problem,
                                   artifact=payload.artifact,
                                   decision=decision,
                                   rationale=payload.rationale))
            # P3-51 (D-P51-4): a decide is published as a versioned
            # artifact in the project; earlier stages stay chain
            # rows only.
            artifact_id = (await publish_idea_artifact(db, pid, idea_id)
                           if payload.stage == "decide" else None)
            return {"id": idea_id, "stage": payload.stage,
                    "decision": decision, "row_id": row.id,
                    "artifact_id": artifact_id}
        finally:
            CHAIN_BUSY.discard(pid)

    return await run_create_once(
        _owner(pipe), scope=f"spec-idea-advance-{pid}-{idea_id}",
        label="idea advance", kind="engineering",
        key=payload.idempotency_key, produce=_produce, status_code=200)
