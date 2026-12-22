"""
spec_workflow.py — Phase 3 P3-12: the user-facing, per-project spec
workflow (reference #14 spec-kit, ADAPT, idea-level only).

What this adds on top of the existing spec chain (``spec_chain.py``):

* A **Spec** in a project: one ``EngineeringPipeline`` (the workflow
  engine) plus one versioned ``Artifact`` of new type ``"spec"`` per
  chain stage (constitution / spec / plan / tasks / converge-report),
  linked to the project via ``ProjectDocument``. The project ->
  pipeline link lives in the artifact itself as a footer comment
  ``<!-- spec-pipeline: eng-… -->`` — no new column, no new table,
  no Alembic revision.
* A **convergence loop**: re-runs the project's checks (coverage
  from the stored spec + tasks, latest ledger verdicts per task,
  review status) and re-executes the recorded test command for every
  task that is failing or unrun, appending a fresh append-only
  ``PipelineTaskRun`` row (``agent_source="recheck"``) per
  re-measurement. Stops on ``converged``, on the round cap, or when a
  round's check signature is identical to the previous round's
  (``stalled`` — no progress is possible without new work landing).
* A **bug-fix flow** (assess -> fix -> verify, verdict
  verified/partial/failed) and an **idea assessment flow** (intake ->
  research -> define -> shape -> decide go/needs-clarification/kill),
  both stored as one ``SpecChainArtifact`` row per event (stage
  ``"bugfix"`` / ``"idea"``); the latest row per bug/idea id is the
  current state. Same reuse-no-migration rule as above.

Nothing here calls an LLM and nothing fabricates: the loop only
re-measures recorded state and recorded test commands, and a task
with neither a passing run nor a stored command blocks convergence
as "not run". The loop never auto-generates tasks for uncovered FRs
— a generated task would need a real file path, which cannot be
invented — so uncovered FRs are reported and the loop stalls until
real tasks land via the existing chain routes.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import pipeline_agents
from .models import Artifact, ArtifactVersion, ProjectDocument
from .spec_chain import (
    PipelineTaskRun,
    ReviewPackage,
    SpecChainArtifact,
    analyze_coverage,
    build_spec,
    list_chain,
    list_reviews,
    list_task_runs,
    new_chain_id,
    parse_tasks,
    render_plan,
    render_tasks,
    spec_markers,
    uncovered_frs,
)

MAX_CONVERGE_ROUNDS = 3
MAX_BUG_FIX_ROUNDS = 5
CONVERGE_TEST_TIMEOUT = 120
IDEA_STAGES = ["intake", "research", "define", "shape", "decide"]
IDEA_DECISIONS = ("go", "needs-clarification", "kill")
BUG_VERDICTS = ("verified", "partial", "failed")
PIPELINE_FOOTER_RE = re.compile(r"<!--\s*spec-pipeline:\s*(eng-[0-9a-f]+)\s*-->")
BUG_HEAD_RE = re.compile(r"^Bug:\s*(\S+)\s*$", re.MULTILINE)
IDEA_HEAD_RE = re.compile(r"^Idea:\s*(\S+)\s*$", re.MULTILINE)
STATUS_RE = re.compile(r"^Status:\s*(\S+)\s*$", re.MULTILINE)
STAGE_RE = re.compile(r"^Stage:\s*(\S+)\s*$", re.MULTILINE)
VERDICT_RE = re.compile(r"^Verdict:\s*(\S+)\s*$", re.MULTILINE)
DECISION_RE = re.compile(r"^Decision:\s*(\S+)\s*$", re.MULTILINE)
TITLE_RE = re.compile(r"^# (?:Bug|Idea) \S+:\s*(.*)$", re.MULTILINE)
FIX_ATTEMPT_RE = re.compile(r"^-\s*Fix \d+:.*$", re.MULTILINE)
SIGNATURE_RE = re.compile(r"<!--\s*converge-signature:\s*([0-9a-f]+)\s*-->")


def spec_footer(pipeline_id: str) -> str:
    return f"\n<!-- spec-pipeline: {pipeline_id} -->\n"


def pipeline_id_from_artifact(content: str) -> str | None:
    m = PIPELINE_FOOTER_RE.search(content or "")
    return m.group(1) if m else None


def _sig(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------ rendering
def render_constitution(principles: list[str]) -> str:
    lines = ["# Constitution", "", "## Principles"]
    for p in principles:
        lines.append(f"- Principle: {p}")
    return "\n".join(lines) + "\n"


def render_tasks_with_checks(items: list[dict]) -> str:
    """The canonical tasks artifact plus a ``## Checks`` section
    naming each task's test command (``- T1: `cmd```). ``parse_tasks``
    ignores the section, so existing task validation is untouched."""
    text = render_tasks(items)
    checks = [(f"T{i + 1}", (item.get("test_command") or "").strip())
              for i, item in enumerate(items)]
    checks = [(tid, cmd) for tid, cmd in checks if cmd]
    if checks:
        text += "\n## Checks\n"
        text += "\n".join(f"- {tid}: `{cmd}`" for tid, cmd in checks) + "\n"
    return text


def parse_task_checks(tasks_text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in re.finditer(r"^-\s*(T\d+):\s*`([^`]*)`\s*$",
                         tasks_text or "", re.MULTILINE):
        out[m.group(1)] = m.group(2).strip()
    return out


def render_spec_from_inputs(title: str, problem: str, goals: list[str],
                            constraints: list[str]) -> str:
    return build_spec(title, problem, goals, constraints, [], [])


def render_plan_with_markers(spec: str, research: str, data_model: str,
                             contracts: str, quickstart: str) -> str:
    """Plan research names every marker left in the spec verbatim, so
    ``validate_plan`` resolves deterministically (see D-P312-2)."""
    markers = spec_markers(spec)
    research_text = research or ""
    if markers:
        research_text += ("\n\nMarkers resolved in this plan:\n" +
                          "\n".join(f"- {m}" for m in markers))
    return render_plan(research_text, data_model, contracts, quickstart)


def render_convergence_report(  # noqa: PLR0913, PLR0917 — the report
        round_no: int, uncovered: list[str],  # is one flat row of checks
        
                              failing: list[str], not_run: list[str],
                              rechecked: list[str], reviews: str,
                              converged: bool, signature: str) -> str:
    def _fmt(items: list[str]) -> str:
        return "none" if not items else ", ".join(items)
    return (
        f"# Convergence report — round {round_no}\n\n"
        f"- Status: {'Converged' if converged else 'Not converged'}\n"
        f"- Uncovered FRs: {_fmt(uncovered)}\n"
        f"- Failing tasks: {_fmt(failing)}\n"
        f"- Tasks not run: {_fmt(not_run)}\n"
        f"- Re-checked this round: {_fmt(rechecked)}\n"
        f"- Reviews: {reviews}\n"
        f"<!-- converge-signature: {signature} -->\n"
    )


# ------------------------------------------------------------------ bug records
def new_bug_id() -> str:
    return f"bug-{uuid.uuid4().hex[:12]}"


def render_bug_record(  # noqa: PLR0913, PLR0917 — a bug record is one
        bug_id: str, title: str, status: str,  # flat row; keyword callers
        
                      symptoms: str = "", reproduction: str = "",
                      fix_attempts: list[str] | None = None,
                      verdict: str | None = None,
                      evidence: str = "") -> str:
    lines = [f"# Bug {bug_id}: {title}", "", f"Bug: {bug_id}",
             f"Status: {status}"]
    if verdict:
        lines.append(f"Verdict: {verdict}")
    lines += ["", "## Symptoms", symptoms or "_Not recorded_", "",
              "## Reproduction", reproduction or "_Not recorded_", "",
              "## Fix attempts"]
    lines += fix_attempts or ["_None yet_"]
    if evidence:
        lines += ["", "## Verification evidence", evidence]
    return "\n".join(lines) + "\n"


def parse_bug_records(rows: list[SpecChainArtifact]) -> dict[str, dict]:
    """Latest row per bug id wins; rows are append-only events."""
    out: dict[str, dict] = {}
    for row in rows:
        text = row.artifact or ""
        m = BUG_HEAD_RE.search(text)
        if not m:
            continue
        bug_id = m.group(1)
        title_m = TITLE_RE.search(text)
        status_m = STATUS_RE.search(text)
        verdict_m = VERDICT_RE.search(text)
        out[bug_id] = {
            "id": bug_id,
            "title": (title_m.group(1).strip() if title_m else ""),
            "status": (status_m.group(1) if status_m else "assessed"),
            "verdict": (verdict_m.group(1) if verdict_m else None),
            "fix_attempts": FIX_ATTEMPT_RE.findall(text),
            "artifact": text,
        }
    return out


# ----------------------------------------------------------------- idea records
def new_idea_id() -> str:
    return f"idea-{uuid.uuid4().hex[:12]}"


def render_idea_record(  # noqa: PLR0913, PLR0917 — an idea record is
        idea_id: str, title: str, stage: str,  # one flat row; keyword callers
        
                       problem: str = "", artifact: str = "",
                       decision: str | None = None,
                       rationale: str = "") -> str:
    lines = [f"# Idea {idea_id}: {title}", "", f"Idea: {idea_id}",
             f"Stage: {stage}"]
    if decision:
        lines.append(f"Decision: {decision}")
    lines += ["", "## Problem", problem or "_Not recorded_", "",
              f"## {stage.capitalize()}", artifact or "_Not recorded_"]
    if rationale:
        lines += ["", "## Decision rationale", rationale]
    return "\n".join(lines) + "\n"


def parse_idea_records(rows: list[SpecChainArtifact]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in rows:
        text = row.artifact or ""
        m = IDEA_HEAD_RE.search(text)
        if not m:
            continue
        idea_id = m.group(1)
        title_m = TITLE_RE.search(text)
        stage_m = STAGE_RE.search(text)
        decision_m = DECISION_RE.search(text)
        out[idea_id] = {
            "id": idea_id,
            "title": (title_m.group(1).strip() if title_m else ""),
            "stage": (stage_m.group(1) if stage_m else "intake"),
            "decision": (decision_m.group(1) if decision_m else None),
            "artifact": text,
        }
    return out


# ------------------------------------------------------------------ convergence
async def _review_state(db: AsyncSession, pid: str) -> str:
    rows = await db.execute(
        select(ReviewPackage).where(ReviewPackage.pipeline_id == pid)
        .order_by(ReviewPackage.created_at))
    packages = list(rows.scalars().all())
    if not packages:
        return "no review package yet"
    latest_pkg = packages[-1]
    reviews = await list_reviews(db, pid)
    latest: dict[str, str] = {}
    for r in reviews:
        if r.review_package_id == latest_pkg.id:
            latest[r.axis] = r.verdict
    spec_v = latest.get("spec", "missing")
    quality_v = latest.get("quality", "missing")
    return f"spec: {spec_v}, quality: {quality_v} (package {latest_pkg.id})"


async def run_convergence_round(db: AsyncSession, pid: str,
                                round_no: int) -> dict:
    """One re-check round: recompute coverage, re-execute the recorded
    test command of every failing/unrun task that has one (appending a
    fresh ledger row per re-measurement), recompute review state, and
    store the round report. Raises ValueError when the chain has no
    stored analyze/tasks stage yet."""
    chain = await list_chain(db, pid)
    by_stage = {c.stage: c for c in chain}
    if "spec" not in by_stage or "tasks" not in by_stage:
        raise ValueError(
            "convergence requires stored spec and tasks stages")
    tasks = parse_tasks(by_stage["tasks"].artifact)
    checks = parse_task_checks(by_stage["tasks"].artifact)
    uncovered = uncovered_frs(
        analyze_coverage(by_stage["spec"].artifact,
                         by_stage["tasks"].artifact))
    runs = await list_task_runs(db, pid)
    latest: dict[str, PipelineTaskRun] = {}
    for r in runs:
        latest[r.task_id] = r
    not_run: list[str] = []
    rechecked: list[str] = []
    for t in tasks:
        row = latest.get(t["id"])
        cmd = checks.get(t["id"], "")
        if not cmd:
            # No stored check to re-run: the latest ledger row stands
            # (a pass counts, a fail or a missing row blocks).
            if row is None:
                not_run.append(t["id"])
            continue
        # Every round re-measures every stored check — a check that
        # passed before can fail now (the code moved), and only
        # re-measuring everything lets the loop observe oscillation
        # (the cap-reached case) instead of only monotonic improvement.
        passed, out = pipeline_agents.run_tests(
            cmd, timeout=CONVERGE_TEST_TIMEOUT)
        new_row = PipelineTaskRun(
            id=new_chain_id("taskrun"), pipeline_id=pid, task_id=t["id"],
            brief=f"Convergence re-check (round {round_no})",
            agent_source="recheck", diff="", test_command=cmd,
            test_passed=1 if passed else 0, test_output=out,
            fix_round=round_no, fresh_context=0, error="")
        db.add(new_row)
        latest[t["id"]] = new_row
        rechecked.append(t["id"])
    reviews = await _review_state(db, pid)
    failed_after = [t["id"] for t in tasks
                    if t["id"] not in latest or not latest[t["id"]].test_passed]
    converged = not uncovered and not failed_after
    signature = _sig({"uncovered": uncovered, "failing": sorted(failed_after),
                      "reviews": reviews})
    report = render_convergence_report(
        round_no, uncovered, sorted(failed_after), sorted(not_run),
        sorted(rechecked), reviews, converged, signature)
    db.add(SpecChainArtifact(
        id=new_chain_id("chain"), pipeline_id=pid, stage="converge-report",
        artifact=report, position=len(chain)))
    await db.commit()
    # P3-51 (D-P51-4): the report is also a named, versioned artifact
    # in the project — one artifact per spec, a new version per round
    # — so it shows up in the project's spec list next to the
    # constitution / spec / plan / tasks artifacts.
    project = await resolve_spec_project(db, pid)
    report_artifact_id = None
    if project is not None:
        report_artifact_id = await publish_spec_artifact_version(
            db, project["user_id"], project["project_id"],
            f"Spec: {project['title']} — converge-report",
            report + spec_footer(pid))
    return {"round": round_no, "converged": converged,
            "uncovered_frs": uncovered, "failing_tasks": sorted(failed_after),
            "not_run_tasks": sorted(not_run),
            "rechecked_tasks": sorted(rechecked), "reviews": reviews,
            "signature": signature, "report": report,
            "report_artifact_id": report_artifact_id}


async def latest_convergence_report(db: AsyncSession,
                                    pid: str) -> dict | None:
    chain = await list_chain(db, pid)
    reports = [c for c in chain if c.stage == "converge-report"]
    if not reports:
        return None
    text = reports[-1].artifact or ""
    sig_m = SIGNATURE_RE.search(text)
    status = ("converged" if "- Status: Converged" in text
              else "not-converged")
    return {"status": status, "report": text,
            "signature": sig_m.group(1) if sig_m else None}


async def converge_loop(db: AsyncSession, pid: str) -> dict:
    """Repeat re-check rounds until converged, the cap, or a stall
    (a round whose check signature matches the previous round's —
    no progress is possible without new work landing)."""
    chain = await list_chain(db, pid)
    stages = {c.stage for c in chain}
    if "spec" not in stages or "tasks" not in stages:
        raise ValueError(
            "convergence requires stored spec and tasks stages")
    previous = await latest_convergence_report(db, pid)
    prev_sig = previous["signature"] if previous else None
    rounds: list[dict] = []
    for round_no in range(1, MAX_CONVERGE_ROUNDS + 1):
        result = await run_convergence_round(db, pid, round_no)
        rounds.append(result)
        if result["converged"]:
            return {"status": "converged", "rounds": rounds}
        if result["signature"] == prev_sig:
            return {"status": "stalled", "rounds": rounds}
        prev_sig = result["signature"]
    return {"status": "cap-reached", "rounds": rounds}


# ------------------------------------------- publishing as named artifacts
# P3-51 (D-P51-4): convergence reports, bug records and decided ideas
# are published as versioned Markdown artifacts in the project, on
# top of the chain rows (which stay the source of truth). No new
# table or column: a new version is an ArtifactVersion row on the
# existing artifact, and the project link is a ProjectDocument row —
# the same shapes stage_artifact / update_artifact use in
# artifacts_routes.py, re-implemented here to avoid an import cycle
# (artifacts_routes is imported by the routes layer, not the other
# way round).


async def resolve_spec_project(db: AsyncSession,
                               pid: str) -> dict | None:
    """Find the project + owner + spec title for a pipeline from its
    footer-linked published spec artifacts. Returns None when the
    pipeline was never published as a spec (e.g. created directly
    via the engineering routes) — callers then publish nothing."""
    rows = await db.execute(
        select(Artifact.id, Artifact.user_id, Artifact.title)
        .join(ArtifactVersion,
              ArtifactVersion.artifact_id == Artifact.id)
        .where(Artifact.type == "spec",
               ArtifactVersion.content.like(f"%spec-pipeline: {pid}%"))
        .order_by(Artifact.created_at, Artifact.id))
    first = rows.first()
    if first is None:
        return None
    artifact_id, user_id, title = first
    project_id = await db.scalar(
        select(ProjectDocument.project_id)
        .where(ProjectDocument.artifact_id == artifact_id).limit(1))
    if project_id is None:
        return None
    spec_title = (title[len("Spec: "):].rsplit(" — ", 1)[0]
                  if title.startswith("Spec: ") else title)
    return {"project_id": project_id, "user_id": user_id,
            "title": spec_title}


async def find_spec_artifact_id(db: AsyncSession, project_id: str,
                                user_id: str, title: str) -> str | None:
    return await db.scalar(
        select(Artifact.id)
        .join(ProjectDocument,
              ProjectDocument.artifact_id == Artifact.id)
        .where(ProjectDocument.project_id == project_id,
               Artifact.user_id == user_id, Artifact.type == "spec",
               Artifact.title == title)
        .order_by(Artifact.created_at, Artifact.id).limit(1))


async def find_spec_artifact_ids(db: AsyncSession, project_id: str,
                                 user_id: str,
                                 titles: list[str]) -> dict[str, str]:
    """FIX31-C: batched find_spec_artifact_id for the bug/idea lists.

    The lists resolved each record's artifact with its own query
    (N+1: one round-trip per bug/idea). One query per 500 titles;
    the first artifact per title by (created_at, id) wins, exactly
    as the single-title lookup's ORDER BY + LIMIT 1 picked it.
    Titles with no artifact are absent from the result.
    """
    found: dict[str, str] = {}
    unique = list(dict.fromkeys(titles))
    for start in range(0, len(unique), 500):
        chunk = unique[start:start + 500]
        rows = (await db.execute(
            select(Artifact.title, Artifact.id)
            .join(ProjectDocument,
                  ProjectDocument.artifact_id == Artifact.id)
            .where(ProjectDocument.project_id == project_id,
                   Artifact.user_id == user_id, Artifact.type == "spec",
                   Artifact.title.in_(chunk))
            .order_by(Artifact.created_at, Artifact.id))).all()
        for title, artifact_id in rows:
            found.setdefault(title, artifact_id)
    return found


async def publish_spec_artifact_version(
        db: AsyncSession, user_id: str, project_id: str, title: str,
        content: str) -> str:
    """Publish ``content`` as a versioned 'spec' artifact in the
    project: append a new version when an artifact with this title
    already exists there, else create it (v1) and link it via
    ProjectDocument. Commits. Returns the artifact id."""
    now = datetime.now(UTC)
    existing_id = await find_spec_artifact_id(db, project_id, user_id,
                                              title)
    if existing_id is not None:
        latest = await db.scalar(
            select(ArtifactVersion)
            .where(ArtifactVersion.artifact_id == existing_id)
            .order_by(ArtifactVersion.version.desc(),
                      ArtifactVersion.created_at.desc(),
                      ArtifactVersion.id.desc()).limit(1))
        next_version = (latest.version + 1) if latest else 1
        db.add(ArtifactVersion(
            id=f"ver-{uuid.uuid4().hex[:12]}", artifact_id=existing_id,
            version=next_version, content=content, created_at=now))
        art = await db.get(Artifact, existing_id)
        if art is not None:
            art.updated_at = now
        await db.commit()
        return existing_id
    art = Artifact(
        id=f"art-{uuid.uuid4().hex[:12]}", user_id=user_id,
        title=title[:200], type="spec", language=None,
        created_at=now, updated_at=now)
    ver = ArtifactVersion(
        id=f"ver-{uuid.uuid4().hex[:12]}", version=1, content=content,
        created_at=now)
    art.versions.append(ver)
    db.add(art)
    db.add(ProjectDocument(project_id=project_id, artifact_id=art.id))
    await db.commit()
    return art.id


async def _stage_rows(db: AsyncSession, pid: str,
                      stage: str) -> list[SpecChainArtifact]:
    rows = await db.execute(
        select(SpecChainArtifact).where(
            SpecChainArtifact.pipeline_id == pid,
            SpecChainArtifact.stage == stage).order_by(
                SpecChainArtifact.position))
    return list(rows.scalars().all())


async def publish_bug_artifact(db: AsyncSession, pid: str,
                               bug_id: str) -> str | None:
    """Publish the latest record of one bug as a versioned artifact
    in the project-local bugs folder (title ``Bugs/<bug-id> — <title>``).
    Returns the artifact id, or None when the pipeline has no
    published spec to resolve a project from."""
    project = await resolve_spec_project(db, pid)
    if project is None:
        return None
    bugs = parse_bug_records(await _stage_rows(db, pid, "bugfix"))
    bug = bugs.get(bug_id)
    if bug is None:
        return None
    return await publish_spec_artifact_version(
        db, project["user_id"], project["project_id"],
        f"Bugs/{bug_id} — {bug['title']}",
        (bug["artifact"] or "") + spec_footer(pid))


async def publish_idea_artifact(db: AsyncSession, pid: str,
                                idea_id: str) -> str | None:
    """Publish a decided idea as a versioned artifact in the project
    (title ``Ideas/<idea-id> — <title>``). Returns the artifact id,
    or None when the pipeline has no published spec to resolve a
    project from."""
    project = await resolve_spec_project(db, pid)
    if project is None:
        return None
    ideas = parse_idea_records(await _stage_rows(db, pid, "idea"))
    idea = ideas.get(idea_id)
    if idea is None:
        return None
    return await publish_spec_artifact_version(
        db, project["user_id"], project["project_id"],
        f"Ideas/{idea_id} — {idea['title']}",
        (idea["artifact"] or "") + spec_footer(pid))


# ------------------------------------------------------------- project listing
SPEC_STAGE_TITLES = ("constitution", "spec", "plan", "tasks",
                     "converge-report")


async def list_project_specs(db: AsyncSession, project_id: str,
                             user_id: str) -> list[dict]:
    """The project's specs: one entry per pipeline, grouping the
    per-stage spec artifacts published for it, with live chain state
    resolved from the pipeline id in each artifact's footer. An
    artifact whose footer was edited away lists under
    ``pipeline_id: null`` with unknown workflow state (D-P312-1)."""
    rows = await db.execute(
        select(Artifact)
        .join(ProjectDocument, ProjectDocument.artifact_id == Artifact.id)
        .where(ProjectDocument.project_id == project_id,
               Artifact.user_id == user_id, Artifact.type == "spec")
        .order_by(Artifact.created_at, Artifact.id))
    artifacts = list(rows.scalars().all())
    # FIX8-PERF: latest version per artifact in one batched query
    # (narrow columns, newest first, first row per artifact wins —
    # same tie-breaks as the old per-artifact LIMIT 1), and chain
    # state for every pipeline in one IN query below. Was 1 + 2
    # queries per artifact/pipeline.
    latest_content: dict[str, str] = {}
    if artifacts:
        version_rows = (await db.execute(
            select(ArtifactVersion.artifact_id, ArtifactVersion.content)
            .where(ArtifactVersion.artifact_id.in_(
                [art.id for art in artifacts]))
            .order_by(ArtifactVersion.version.desc(),
                      ArtifactVersion.created_at.desc(),
                      ArtifactVersion.id.desc()))).all()
        for artifact_id, content in version_rows:
            latest_content.setdefault(artifact_id, content or "")
    grouped: dict[str | None, dict] = {}
    order: list[str | None] = []
    for art in artifacts:
        content = latest_content.get(art.id, "")
        pid = pipeline_id_from_artifact(content)
        stage = "unknown"
        for candidate in SPEC_STAGE_TITLES:
            if art.title.endswith(f" — {candidate}"):
                stage = candidate
                break
        if pid not in grouped:
            grouped[pid] = {"pipeline_id": pid, "title": None,
                            "artifacts": [], "state": None}
            order.append(pid)
        entry = grouped[pid]
        entry["artifacts"].append(
            {"artifact_id": art.id, "title": art.title, "stage": stage})
        if entry["title"] is None and stage in SPEC_STAGE_TITLES:
            entry["title"] = art.title.rsplit(f" — {stage}", 1)[0]
    chains: dict[str, list] = {}
    pids = [pid for pid in order if pid]
    if pids:
        chain_rows = (await db.execute(
            select(SpecChainArtifact).where(
                SpecChainArtifact.pipeline_id.in_(pids))
            .order_by(SpecChainArtifact.position))).scalars().all()
        for chain_row in chain_rows:
            chains.setdefault(chain_row.pipeline_id, []).append(chain_row)
    out: list[dict] = []
    for pid in order:
        entry = grouped[pid]
        if entry["title"] is None:
            entry["title"] = entry["artifacts"][0]["title"]
        if pid:
            chain = chains.get(pid, [])
            stages = [c.stage for c in chain]
            reports = [c for c in chain if c.stage == "converge-report"]
            convergence = None
            if reports:
                text = reports[-1].artifact or ""
                convergence = ("converged"
                               if "- Status: Converged" in text
                               else "not-converged")
            entry["state"] = {
                "current_stage": stages[-1] if stages else None,
                "finished": "finish" in stages,
                "stages": stages,
                "convergence": convergence,
            }
        out.append(entry)
    return out
