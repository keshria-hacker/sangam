"""
api_routes/engineering_routes.py — Batch 5: engineering pipeline API.

Routes (mounted under /api via the shared router; importing this module
from api.py registers them AND registers the pipeline tables):

  POST /engineering                    create {title, goal}
  GET  /engineering                    list pipelines
  GET  /engineering/{id}               one pipeline + stages
  POST /engineering/{id}/advance       {stage, artifact, verdict?,
                                         prerequisite_artifact_id?}
                                         (422 on out-of-order / missing
                                         prerequisite / unfinished reviews)
  GET  /engineering/{id}/stages        stage list with artifacts
"""
from __future__ import annotations

from backend.run_history import scrub_replay_value
from backend.single_call_once import KeyedIn, PreEffectRefusal, run_create_once
from backend.spec_chain import CHAIN_BUSY
from fastapi import Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import pipeline_agents
from ..auth import tool_owner_id
from ..database import get_db
from ..engineering_pipeline import (
    EngineeringPipeline,
    EngineeringStage,
    advance_pipeline,
    get_visible_pipeline,
    list_stages,
    new_pipeline_id,
    next_stage,
    pipeline_out,
    produce_subagent_output,
)
from ..spec_chain import (
    ChainReview,
    PipelineTaskRun,
    ReviewPackage,
    SpecChainArtifact,
    advance_chain,
    chain_out,
    list_chain,
    list_reviews,
    list_task_runs,
    new_chain_id,
    parse_tasks,
    sha,
    task_briefs,
)
from .common import router


class PipelineIn(KeyedIn):
    title: str = Field(min_length=1, max_length=200)
    # FIX38-D: goal/artifact were unbounded on write and the list
    # shipped both whole for every pipeline (see list_pipelines).
    goal: str = Field(default="", max_length=10_000)


class AdvanceIn(KeyedIn):
    stage: str = Field(max_length=32)
    artifact: str = Field(default="", max_length=100_000)
    verdict: str | None = Field(default=None, max_length=32)
    prerequisite_artifact_id: str | None = Field(
        default=None, max_length=64)


# P42-AUTO-AGENT: one chain mutation per pipeline at a time
# across different intents; P43 shares the set with the
# spec-workflow routes via spec_chain.CHAIN_BUSY.
_CHAIN_BUSY = CHAIN_BUSY


def _owner(pipe: EngineeringPipeline | None = None) -> str:
    return tool_owner_id.get() or (pipe.user_id if pipe else None) or ""


async def _get_pipe(db: AsyncSession, pid: str) -> EngineeringPipeline:
    # P5-C: owner-or-legacy; wrong-owner is a 404, same as missing.
    pipe = await get_visible_pipeline(db, pid, tool_owner_id.get())
    if pipe is None:
        raise HTTPException(404, "Engineering pipeline not found")
    return pipe


@router.post("/engineering", status_code=201)
async def create_pipeline(payload: PipelineIn, db: AsyncSession = Depends(get_db)):
    shown_once: dict = {}

    async def _produce():
        pipe = EngineeringPipeline(
            id=new_pipeline_id(), title=payload.title,
            goal=payload.goal or "", user_id=tool_owner_id.get())
        db.add(pipe)
        await db.commit()
        out = {"id": pipe.id, "title": pipe.title, "goal": pipe.goal,
               "current_stage": None, "next_stage": "grill",
               "stages": []}
        shown_once.update(out)
        return out

    return await run_create_once(
        _owner(), scope="engineering-create",
        label="engineering pipeline", kind="engineering",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once)


@router.get("/engineering")
async def list_pipelines(db: AsyncSession = Depends(get_db)):
    owner = tool_owner_id.get()
    # FIX38-D: light list — the screen shows title/goal/stage and
    # artifact[:1000] per stage, but every pipeline shipped its
    # goal plus every stage artifact whole (100 pipelines x 8
    # stages x 20 KB in the bench: 16.1 MB), with no row limit.
    # Goal/artifact are substr-capped in SQL at the write cap /
    # shown slice (+1 keeps the ellipsis decision exact); the
    # detail route still returns both whole.
    pipes = (await db.execute(
        select(EngineeringPipeline.id, EngineeringPipeline.title,
               func.substr(EngineeringPipeline.goal, 1, 10_000)
               .label("goal"),
               EngineeringPipeline.current_stage)
        .where(EngineeringPipeline.user_id.is_(None)
               | (EngineeringPipeline.user_id == owner))
        .order_by(desc(EngineeringPipeline.created_at))
        .limit(200))).all()
    stages_by_pipe: dict[str, list] = {p.id: [] for p in pipes}
    if pipes:
        # FIX20-SPEED: one stages query for the whole list (was
        # one per pipeline — 101 queries for 100 pipelines).
        stage_rows = (await db.execute(
            select(EngineeringStage.id,
                   EngineeringStage.pipeline_id,
                   EngineeringStage.stage,
                   func.substr(EngineeringStage.artifact, 1, 1001)
                   .label("artifact"),
                   EngineeringStage.verdict,
                   EngineeringStage.source)
            .where(EngineeringStage.pipeline_id.in_(
                [p.id for p in pipes]))
            .order_by(EngineeringStage.pipeline_id,
                      EngineeringStage.position))).all()
        for row in stage_rows:
            stages_by_pipe[row.pipeline_id].append(row)
    return [pipeline_out(pipe, stages_by_pipe[pipe.id])
            for pipe in pipes]


@router.get("/engineering/{pid}")
async def get_pipeline(pid: str, db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)
    return pipeline_out(pipe, await list_stages(db, pid))


@router.get("/engineering/{pid}/stages")
async def get_pipeline_stages(pid: str, db: AsyncSession = Depends(get_db)):
    await _get_pipe(db, pid)  # 404 when missing; the row itself is unused here
    stages = await list_stages(db, pid)
    return [{"id": s.id, "stage": s.stage, "artifact": s.artifact,
             "verdict": s.verdict, "source": s.source} for s in stages]


@router.post("/engineering/{pid}/advance")
async def advance_stage(pid: str, payload: AdvanceIn,  # noqa: PLR0915 — claim + produce in one handler (helper precedent)
                        request: Request,
                        db: AsyncSession = Depends(get_db)):
    # FIX23-SEC: advancing into the subagent stage starts agent
    # runs (one per chain task) — session-only for a PAT, like the
    # chain task run. Recording other stages stays admin-lite.
    if payload.stage == "subagent":
        from ..account_security import request_is_pat

        if request_is_pat(request):
            raise HTTPException(
                status_code=403,
                detail="This API token cannot start the subagent "
                       "stage. Sign in to do that.")
    pipe = await _get_pipe(db, pid)
    # P42-AUTO-AGENT: reserve the subagent stage's worst case
    # (one agent run per chain task, 12 iterations each) before
    # the claim; other stages spend nothing. Ordering is checked
    # inside produce, before any spend, as a pre-effect refusal.
    model_id, calls, text = None, 1, payload.artifact
    if payload.stage == "subagent":
        chain = await list_chain(db, pid)
        by_stage = {c.stage: c for c in chain}
        if "tasks" in by_stage:
            try:
                parsed = parse_tasks(by_stage["tasks"].artifact)
            except ValueError:
                parsed = []
            if parsed:
                from .. import llm  # noqa: PLC0415 — lazy provider graph

                try:
                    model_id = await llm.default_model_id(db)
                except Exception:  # noqa: BLE001 — no model, handoff lane
                    model_id = None
                calls = len(parsed) * 12
                text = pipe.goal + by_stage["tasks"].artifact
    shown_once: dict = {}

    async def _produce():  # noqa: PLR0912, PLR0915 — produce body
        if pid in _CHAIN_BUSY:
            raise PreEffectRefusal(
                409, "This pipeline is already advancing; wait for "
                     "that to finish.")
        _CHAIN_BUSY.add(pid)
        try:
            fresh = await _get_pipe(db, pid)
            expected = next_stage(fresh.current_stage or "")
            if expected is None:
                raise PreEffectRefusal(
                    422, "Pipeline is already finished")
            if payload.stage != expected:
                raise PreEffectRefusal(
                    422, f"Out of order: next stage is '{expected}', "
                         f"not '{payload.stage}'")
            artifact, source = payload.artifact, "user"
            if payload.stage == "subagent":
                prior = await list_stages(db, pid)
                prior_text = "\n\n".join(
                    f"## {st.stage}\n{st.artifact}" for st in prior)
                # Real per-task runs when this pipeline has a
                # spec-chain tasks artifact; otherwise the v1 call
                # below (team/handoff). The 3-arg call is preserved
                # when no chain tasks exist so existing
                # callers/mocks of produce_subagent_output keep
                # working.
                chain_tasks: list[dict] | None = None
                chain = await list_chain(db, pid)
                chain_by_stage = {c.stage: c for c in chain}
                if "tasks" in chain_by_stage:
                    try:
                        parsed = parse_tasks(
                            chain_by_stage["tasks"].artifact)
                        if parsed:
                            if "spec" in chain_by_stage:
                                briefs = task_briefs(
                                    chain_by_stage["spec"].artifact,
                                    chain_by_stage["tasks"].artifact)
                            else:
                                briefs = [{
                                    "task_id": t["id"],
                                    "files": t["files"],
                                    "brief": f"Implement task {t['id']}: "
                                             f"{t['title']}"}
                                    for t in parsed]
                            chain_tasks = briefs
                    except ValueError:
                        chain_tasks = None
                if chain_tasks:
                    artifact, source = await produce_subagent_output(
                        fresh.goal, prior_text, db, tasks=chain_tasks)
                else:
                    artifact, source = await produce_subagent_output(
                        fresh.goal, prior_text, db)
                # A caller-supplied note is kept as a prefix, never
                # as fake output.
                if payload.artifact.strip():
                    artifact = (f"Request note: "
                                f"{payload.artifact.strip()}\n\n{artifact}")
            try:
                row = await advance_pipeline(
                    db, fresh, payload.stage, artifact,
                    verdict=payload.verdict,
                    prerequisite_artifact_id=(
                        payload.prerequisite_artifact_id),
                    source=source)
            except ValueError as exc:
                if "changed while advancing" in str(exc):
                    raise HTTPException(409, str(exc)) from exc
                raise PreEffectRefusal(422, str(exc)) from exc
            out = {"id": row.id, "stage": row.stage,
                   "artifact": row.artifact, "verdict": row.verdict,
                   "source": row.source,
                   "current_stage": fresh.current_stage}
        finally:
            _CHAIN_BUSY.discard(pid)
        shown_once.update(out)
        return out

    return await run_create_once(
        _owner(pipe), scope=f"engineering-advance-{pid}",
        label="engineering advance", kind="engineering",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200, text=text,
        model_id=model_id, calls=calls, output_tokens=4096)


# ------------------------------------------------------------------ spec chain
# Served on the already-mounted engineering router (no api.py change).
# Order is enforced in spec_chain.advance_chain; every 422 below is a
# structural gate, not an LLM judgement.


class ChainAdvanceIn(KeyedIn):
    stage: str
    artifact: str = ""
    clarifications: list[dict] | None = None


class TaskRunIn(KeyedIn):
    test_command: str = ""
    model: str | None = None
    fresh_context: bool = False


class ReviewIn(KeyedIn):
    verdict: str
    artifact: str = ""
    review_package_id: str


class FixIn(KeyedIn):
    task_id: str | None = None
    test_command: str = ""
    model: str | None = None


class ChainFinishIn(KeyedIn):
    artifact: str = ""


async def _chain_view(db: AsyncSession, pid: str) -> dict:
    chain = await list_chain(db, pid)
    runs = await list_task_runs(db, pid)
    rows = await db.execute(
        select(ReviewPackage).where(ReviewPackage.pipeline_id == pid)
        .order_by(ReviewPackage.created_at))
    packages = list(rows.scalars().all())
    reviews = await list_reviews(db, pid)
    return chain_out(chain, runs, packages, reviews)


def _latest_runs(runs: list[PipelineTaskRun]) -> dict[str, PipelineTaskRun]:
    latest: dict[str, PipelineTaskRun] = {}
    for r in runs:
        latest[r.task_id] = r
    return latest


def _sequential_halt(tasks: list[dict], latest: dict[str, PipelineTaskRun],
                     task_id: str) -> str | None:
    """Return a halt reason, or None if the task may run.

    A non-[P] task needs every earlier task passed. A [P] task may run
    any time, unless an earlier non-[P] task failed (the sequential
    chain it depends on is broken). A failing implement stage halts
    the pipeline instead of proceeding.
    """
    idx = next((i for i, t in enumerate(tasks) if t["id"] == task_id), None)
    if idx is None:
        return f"unknown task {task_id}"
    task = tasks[idx]
    for earlier in tasks[:idx]:
        row = latest.get(earlier["id"])
        if row is not None and not row.test_passed and not earlier["parallel"]:
            return (f"halted: earlier sequential task {earlier['id']} "
                    "failed its tests")
        if not task["parallel"] and (row is None or not row.test_passed):
            return (f"halted: earlier task {earlier['id']} has not passed "
                    "its tests yet")
    return None


@router.post("/engineering/{pid}/chain/advance")
async def chain_advance(pid: str, payload: ChainAdvanceIn,
                        db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)
    shown_once: dict = {}

    async def _produce():
        if pid in _CHAIN_BUSY:
            raise PreEffectRefusal(
                409, "This chain is already advancing; wait for "
                     "that to finish.")
        _CHAIN_BUSY.add(pid)
        try:
            try:
                row = await advance_chain(
                    db, pid, payload.stage, artifact=payload.artifact,
                    clarifications=payload.clarifications)
            except ValueError as exc:
                raise PreEffectRefusal(422, str(exc)) from exc
            out = {"id": row.id, "stage": row.stage,
                   "artifact": row.artifact}
        finally:
            _CHAIN_BUSY.discard(pid)
        shown_once.update(out)
        return out

    return await run_create_once(
        _owner(pipe), scope=f"engineering-chain-advance-{pid}",
        label="chain advance", kind="engineering",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200)


@router.get("/engineering/{pid}/chain")
async def get_chain(pid: str, db: AsyncSession = Depends(get_db)):
    await _get_pipe(db, pid)
    return await _chain_view(db, pid)


@router.post("/engineering/{pid}/chain/tasks/{task_id}/run")
async def chain_run_task(pid: str, task_id: str, payload: TaskRunIn,
                         db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)
    model_id = payload.model
    if not model_id:
        from .. import llm  # noqa: PLC0415 — lazy provider graph

        try:
            model_id = await llm.default_model_id(db)
        except Exception:  # noqa: BLE001
            model_id = None
    shown_once: dict = {}

    async def _produce():
        if pid in _CHAIN_BUSY:
            raise PreEffectRefusal(
                409, "This chain is already running a task; wait "
                     "for that to finish.")
        _CHAIN_BUSY.add(pid)
        try:
            chain = await list_chain(db, pid)
            by_stage = {c.stage: c for c in chain}
            if "tasks" not in by_stage:
                raise PreEffectRefusal(
                    422, "no stored tasks stage: advance the chain first")
            try:
                tasks = parse_tasks(by_stage["tasks"].artifact)
                briefs = (task_briefs(
                    by_stage["spec"].artifact,
                    by_stage["tasks"].artifact)
                    if "spec" in by_stage else [])
            except ValueError as exc:
                raise PreEffectRefusal(422, str(exc)) from exc
            task = next((t for t in tasks if t["id"] == task_id), None)
            if task is None:
                raise PreEffectRefusal(404, f"Unknown task {task_id}")
            runs = await list_task_runs(db, pid)
            halt = _sequential_halt(tasks, _latest_runs(runs), task_id)
            if halt:
                raise PreEffectRefusal(422, halt)
            brief = next(
                (b["brief"] for b in briefs if b["task_id"] == task_id),
                f"Implement task {task_id}: {task['title']}")
            if not model_id:
                raise PreEffectRefusal(
                    422, "no model configured: cannot run a real agent")
            result = await pipeline_agents.run_task_agent(
                task_id, brief, model_id, db, files=task["files"],
                fresh_context=payload.fresh_context)
            error = str(scrub_replay_value(result.error or ""))
            if result.error:
                passed, test_out = False, f"agent error: {error}"
            else:
                passed, test_out = pipeline_agents.run_tests(
                    payload.test_command)
            row = PipelineTaskRun(
                id=new_chain_id("taskrun"), pipeline_id=pipe.id,
                task_id=task_id, brief=brief, agent_source="agent",
                diff=result.diff, test_command=payload.test_command,
                test_passed=1 if passed else 0, test_output=test_out,
                fix_round=0,
                fresh_context=1 if payload.fresh_context else 0,
                error=error)
            db.add(row)
            await db.commit()
            await db.refresh(row)
            out = {"id": row.id, "task_id": task_id,
                   "test_passed": passed, "diff": result.diff,
                   "test_output": test_out,
                   "error": error}
        finally:
            _CHAIN_BUSY.discard(pid)
        shown_once.update(out)
        return out

    return await run_create_once(
        _owner(pipe), scope=f"engineering-chain-run-{pid}-{task_id}",
        label="chain task run", kind="engineering",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=payload.test_command, model_id=model_id, calls=12,
        output_tokens=4096)


@router.post("/engineering/{pid}/chain/review-package")
async def chain_review_package(pid: str,
                               payload: KeyedIn | None = None,
                               db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)
    shown_once: dict = {}

    async def _produce():
        if pid in _CHAIN_BUSY:
            raise PreEffectRefusal(
                409, "This chain is busy; wait for that to finish.")
        _CHAIN_BUSY.add(pid)
        try:
            chain = await list_chain(db, pid)
            by_stage = {c.stage: c for c in chain}
            if "tasks" not in by_stage:
                raise PreEffectRefusal(422, "no stored tasks stage")
            runs = _latest_runs(await list_task_runs(db, pid))
            diffs = []
            for task_id in sorted(runs):
                if runs[task_id].diff:
                    diffs.append(
                        f"## Task {task_id}\n{runs[task_id].diff}")
            if not diffs:
                raise PreEffectRefusal(
                    422, "review package requires a non-empty diff: "
                         "no task run has produced file changes yet")
            diff = "\n\n".join(diffs)
            pkg = ReviewPackage(
                id=new_chain_id("revpkg"), pipeline_id=pipe.id,
                base_ref=sha(by_stage["tasks"].artifact),
                head_ref=sha(diff), diff=diff, fix_rounds=0)
            db.add(pkg)
            await db.commit()
            await db.refresh(pkg)
            out = {"id": pkg.id, "base_ref": pkg.base_ref,
                   "head_ref": pkg.head_ref, "diff": pkg.diff}
        finally:
            _CHAIN_BUSY.discard(pid)
        shown_once.update(out)
        return out

    return await run_create_once(
        _owner(pipe), scope=f"engineering-review-package-{pid}",
        label="review package", kind="engineering",
        key=payload.idempotency_key if payload else None,
        produce=_produce, shown_once=shown_once, status_code=200)


@router.post("/engineering/{pid}/chain/review/{axis}")
async def chain_review(pid: str, axis: str, payload: ReviewIn,
                       db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)
    if axis not in ("spec", "quality"):
        raise HTTPException(422, "review axis must be 'spec' or 'quality'")
    if payload.verdict not in ("pass", "fail"):
        raise HTTPException(422, "review verdict must be 'pass' or 'fail'")
    if payload.review_package_id not in (payload.artifact or ""):
        raise HTTPException(
            422, "review artifact must reference its review_package_id")
    shown_once: dict = {}

    async def _produce():
        if pid in _CHAIN_BUSY:
            raise PreEffectRefusal(
                409, "This chain is busy; wait for that to finish.")
        _CHAIN_BUSY.add(pid)
        try:
            rows = await db.execute(
                select(ReviewPackage).where(
                    ReviewPackage.id == payload.review_package_id))
            pkg = rows.scalars().first()
            if pkg is None or pkg.pipeline_id != pid:
                raise PreEffectRefusal(
                    422, "review_package_id must be a package of "
                         "this pipeline")
            # The teeth: the verdict must reference the review
            # package. Pasted text alone (no package id) cannot
            # satisfy a review, or finish.
            row = ChainReview(
                id=new_chain_id("review"), pipeline_id=pid, axis=axis,
                verdict=payload.verdict,
                review_package_id=payload.review_package_id,
                artifact=payload.artifact)
            db.add(row)
            await db.commit()
            await db.refresh(row)
            out = {"id": row.id, "axis": axis,
                   "verdict": payload.verdict,
                   "review_package_id": payload.review_package_id}
        finally:
            _CHAIN_BUSY.discard(pid)
        shown_once.update(out)
        return out

    return await run_create_once(
        _owner(pipe), scope=f"engineering-review-{pid}-{axis}",
        label="chain review", kind="engineering",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200)


@router.post("/engineering/{pid}/chain/review/{axis}/fix")
async def chain_fix(pid: str, axis: str, payload: FixIn,  # noqa: PLR0915 — claim + produce in one handler
                    db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)
    if axis not in ("spec", "quality"):
        raise HTTPException(422, "review axis must be 'spec' or 'quality'")
    model_id = payload.model
    if not model_id:
        from .. import llm  # noqa: PLC0415 — lazy provider graph

        try:
            model_id = await llm.default_model_id(db)
        except Exception:  # noqa: BLE001
            model_id = None
    shown_once: dict = {}

    async def _produce():  # noqa: PLR0912, PLR0915 — produce body
        if pid in _CHAIN_BUSY:
            raise PreEffectRefusal(
                409, "This chain is already running a fix; wait "
                     "for that to finish.")
        _CHAIN_BUSY.add(pid)
        try:
            reviews = await list_reviews(db, pid)
            axis_reviews = [r for r in reviews if r.axis == axis]
            if not axis_reviews or axis_reviews[-1].verdict != "fail":
                raise PreEffectRefusal(
                    422, f"fix requires a latest '{axis}' verdict "
                         "of 'fail'")
            rows = await db.execute(
                select(ReviewPackage)
                .where(ReviewPackage.pipeline_id == pid)
                .order_by(ReviewPackage.created_at.desc()))
            pkg = rows.scalars().first()
            if pkg is None:
                raise PreEffectRefusal(
                    422, "fix requires a review package")
            new_round = pkg.fix_rounds + 1
            if new_round > 5:
                raise PreEffectRefusal(
                    422, "fix loop cap reached: 5 rounds maximum")
            chain = await list_chain(db, pid)
            by_stage = {c.stage: c for c in chain}
            if "tasks" not in by_stage:
                raise PreEffectRefusal(422, "no stored tasks stage")
            tasks = parse_tasks(by_stage["tasks"].artifact)
            runs = _latest_runs(await list_task_runs(db, pid))
            task_id = payload.task_id
            if task_id is None:
                failed = [t["id"] for t in tasks
                          if t["id"] in runs
                          and not runs[t["id"]].test_passed]
                if not failed:
                    raise PreEffectRefusal(
                        422, "no failed task to fix; pass task_id")
                task_id = failed[0]
            task = next((t for t in tasks if t["id"] == task_id), None)
            if task is None:
                raise PreEffectRefusal(404, f"Unknown task {task_id}")
            briefs = (task_briefs(
                by_stage["spec"].artifact, by_stage["tasks"].artifact)
                if "spec" in by_stage else [])
            brief = next(
                (b["brief"] for b in briefs if b["task_id"] == task_id),
                f"Implement task {task_id}: {task['title']}")
            brief += (f"\n\nReview findings ({axis}, package "
                      f"{pkg.id}):\n{axis_reviews[-1].artifact}")
            if not model_id:
                raise PreEffectRefusal(
                    422, "no model configured: cannot run a real agent")
            # P42-AUTO-AGENT: consume the fix round with one
            # conditional UPDATE before any spend — concurrent
            # fixes cannot both take the same round or pass the
            # 5-round cap together.
            claimed = await db.execute(
                update(ReviewPackage)
                .where(ReviewPackage.id == pkg.id,
                       ReviewPackage.fix_rounds == pkg.fix_rounds)
                .values(fix_rounds=new_round)
                .execution_options(synchronize_session=False))
            if not claimed.rowcount:
                await db.rollback()
                raise PreEffectRefusal(
                    409, "Another fix round started first; reload "
                         "the chain and try again.")
            await db.commit()
            fresh = new_round >= 4  # rounds 4-5 fresh context
            result = await pipeline_agents.run_task_agent(
                task_id, brief, model_id, db, files=task["files"],
                fresh_context=fresh)
            error = str(scrub_replay_value(result.error or ""))
            if result.error:
                passed = False
            else:
                passed, _test_out = pipeline_agents.run_tests(
                    payload.test_command)
            row = PipelineTaskRun(
                id=new_chain_id("taskrun"), pipeline_id=pipe.id,
                task_id=task_id, brief=brief, agent_source="agent",
                diff=result.diff, test_command=payload.test_command,
                test_passed=1 if passed else 0,
                test_output=(f"agent error: {error}" if result.error
                             else _test_out),
                fix_round=new_round,
                fresh_context=1 if fresh else 0, error=error)
            db.add(row)
            await db.commit()
            await db.refresh(row)
            out = {"id": row.id, "task_id": task_id,
                   "fix_round": new_round, "fresh_context": fresh,
                   "test_passed": passed, "diff": result.diff,
                   "error": error}
        finally:
            _CHAIN_BUSY.discard(pid)
        shown_once.update(out)
        return out

    return await run_create_once(
        _owner(pipe), scope=f"engineering-chain-fix-{pid}-{axis}",
        label="chain fix", kind="engineering",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=payload.test_command, model_id=model_id, calls=12,
        output_tokens=4096)


@router.post("/engineering/{pid}/chain/finish")
async def chain_finish(pid: str, payload: ChainFinishIn,
                       db: AsyncSession = Depends(get_db)):
    pipe = await _get_pipe(db, pid)
    shown_once: dict = {}

    async def _produce():
        if pid in _CHAIN_BUSY:
            raise PreEffectRefusal(
                409, "This chain is busy; wait for that to finish.")
        _CHAIN_BUSY.add(pid)
        try:
            chain = await list_chain(db, pid)
            stages = [c.stage for c in chain]
            if "converge" not in stages:
                raise PreEffectRefusal(
                    422, "chain finish requires the converge stage")
            if "finish" in stages:
                raise PreEffectRefusal(
                    422, "Spec chain is already finished")
            rows = await db.execute(
                select(ReviewPackage)
                .where(ReviewPackage.pipeline_id == pid)
                .order_by(ReviewPackage.created_at.desc()))
            pkg = rows.scalars().first()
            if pkg is None:
                raise PreEffectRefusal(
                    422, "chain finish requires a review package")
            reviews = await list_reviews(db, pid)
            latest: dict[str, ChainReview] = {}
            for r in reviews:
                latest[r.axis] = r
            for axis in ("spec", "quality"):
                rev = latest.get(axis)
                if rev is None or rev.verdict != "pass":
                    raise PreEffectRefusal(
                        422, f"chain finish requires a 'pass' verdict "
                             f"from the '{axis}' reviewer")
                if rev.review_package_id != pkg.id:
                    raise PreEffectRefusal(
                        422, f"chain finish requires the '{axis}' pass "
                             "to reference the latest review package")
            by_stage = {c.stage: c for c in chain}
            tasks = (parse_tasks(by_stage["tasks"].artifact)
                     if "tasks" in by_stage else [])
            latest_runs = _latest_runs(await list_task_runs(db, pid))
            failed = [t["id"] for t in tasks
                      if t["id"] not in latest_runs
                      or not latest_runs[t["id"]].test_passed]
            if failed:
                raise PreEffectRefusal(
                    422, "chain finish blocked: tasks without "
                         f"passing tests: {', '.join(failed)}")
            summary = (payload.artifact or
                       "Chain finished: converge done, spec+quality "
                       f"passes on package {pkg.id}, all tasks green.")
            row = SpecChainArtifact(
                id=new_chain_id("chain"), pipeline_id=pipe.id,
                stage="finish", artifact=summary, position=len(chain))
            db.add(row)
            await db.commit()
            await db.refresh(row)
            out = {"finished": True, "review_package_id": pkg.id,
                   "summary": summary}
        finally:
            _CHAIN_BUSY.discard(pid)
        shown_once.update(out)
        return out

    return await run_create_once(
        _owner(pipe), scope=f"engineering-chain-finish-{pid}",
        label="chain finish", kind="engineering",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200)
