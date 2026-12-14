"""Phase 3 P3-12 tests: per-project spec workflow (reference #14
spec-kit, ADAPT, idea-level only).

Covers: spec creation publishing versioned 'spec' artifacts into a
project (constitution -> spec -> plan -> tasks), the convergence loop
(converged / stalled / cap-reached, with real test-command
re-execution and append-only recheck rows), the bug-fix flow
(assess -> fix -> verify with recorded verdicts), the idea
assessment flow (intake -> ... -> decide), and the new 'spec'
artifact type.

Pattern follows test_deep_pipeline.py: fresh SQLite DB per test,
TestClient, real routes; the agent runner is faked at the
pipeline_agents seam only where a model would otherwise be needed —
convergence re-checks always execute the real recorded command.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.engineering_routes  # noqa: E402,F401 — registers tables
import backend.api_routes.spec_routes  # noqa: E402,F401
import backend.api_routes.spec_workflow_routes  # noqa: E402,F401
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.spec_chain import analyze_coverage  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod
    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p312.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "p312_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _project(client, h, name="P312 project"):
    r = client.post("/api/projects", json={"name": name}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


SPEC_PAYLOAD = {
    "title": "Login + export",
    "problem": "Users need to log in and export their data.",
    "goals": ["Log in with email and password", "Export data as CSV"],
    "constraints": ["No new tables"],
    "principles": ["Tests before code", "No silent failures"],
    "plan": {
        "research": "Login via the existing session scheme; export as CSV.",
        "data_model": "User(id, email); Export(id, user_id, format)",
        "contracts": "POST /api/export -> CSV file download",
        "quickstart": "1. Register 2. Log in 3. GET /api/export",
    },
    "tasks": [
        {"title": "Implement login", "files": ["src/auth.py"],
         "parallel": False, "covers": ["FR-001"],
         "test_command": "true"},
        {"title": "Implement export", "files": ["src/export.py"],
         "parallel": True, "covers": ["FR-002", "FR-003"],
         "test_command": "true"},
    ],
}


def _create_spec(client, h, project_id, payload=None):
    r = client.post(f"/api/projects/{project_id}/specs",
                    json=payload or SPEC_PAYLOAD, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _fake_agent(monkeypatch):
    import backend.pipeline_agents as pagents
    from backend.pipeline_agents import TaskAgentResult

    async def fake_run(task_id, brief, model_id, db, *, files=None,
                       fresh_context=False):
        diff = ""
        for f in (files or []):
            diff += f"--- a/{f}\n+++ b/{f}\n+new code for {task_id}\n"
        return TaskAgentResult(task_id=task_id, diff=diff, answer="done")
    monkeypatch.setattr(pagents, "run_task_agent", fake_run)


def _chain(client, pid, stage, artifact="", headers=None, **kw):
    body = {"stage": stage, "artifact": artifact}
    body.update(kw)
    return client.post(f"/api/engineering/{pid}/chain/advance", json=body,
                       headers=headers)


def _run_task(client, pid, task_id, test_command="true", headers=None):
    return client.post(
        f"/api/engineering/{pid}/chain/tasks/{task_id}/run",
        json={"test_command": test_command, "model": "test-model"},
        headers=headers)


def _chain_to_analyze(client, pid, monkeypatch, spec_payload=None,
                      headers=None):
    """Drive a created spec's chain to the analyze stage: fake agent
    runs each task with a passing command, then implement + analyze."""
    _fake_agent(monkeypatch)
    payload = spec_payload or SPEC_PAYLOAD
    for i, _t in enumerate(payload["tasks"], 1):
        r = _run_task(client, pid, f"T{i}", "true", headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["test_passed"] is True
    r = _chain(client, pid, "implement", "All tasks green.",
               headers=headers)
    assert r.status_code == 200, r.text
    chain = client.get(f"/api/engineering/{pid}/chain").json()
    stages = {s["stage"]: s["artifact"] for s in chain["stages"]}
    analysis = analyze_coverage(
        stages["spec"], stages["tasks"])
    r = _chain(client, pid, "analyze", analysis, headers=headers)
    assert r.status_code == 200, r.text


def _recheck_rows(tmp_path, pid):
    con = sqlite3.connect(str(tmp_path / "p312.db"))
    try:
        rows = con.execute(
            "SELECT task_id, agent_source, test_passed, test_command, "
            "test_output, fix_round FROM pipeline_task_runs "
            "WHERE pipeline_id = ? AND agent_source = 'recheck' "
            "ORDER BY fix_round, task_id", (pid,)).fetchall()
        return rows
    finally:
        con.close()


# ----------------------------------------------------------------------- pure
def test_constitution_tasks_checks_round_trip():
    from backend.spec_chain import validate_tasks
    from backend.spec_workflow import (
        parse_task_checks,
        render_constitution,
        render_tasks_with_checks,
    )

    constitution = render_constitution(["Tests before code"])
    assert "- Principle: Tests before code" in constitution
    text = render_tasks_with_checks([
        {"title": "Do it", "files": ["src/a.py"], "parallel": False,
         "covers": ["FR-001"], "test_command": "pytest -q"},
        {"title": "Do that", "files": ["src/b.py"], "parallel": True,
         "covers": ["FR-002"], "test_command": ""},
    ])
    # The Checks section is invisible to the task parser.
    tasks = validate_tasks(text)
    assert [t["id"] for t in tasks] == ["T1", "T2"]
    assert parse_task_checks(text) == {"T1": "pytest -q"}


def test_bug_and_idea_records_round_trip():
    from backend.spec_workflow import (
        parse_bug_records,
        parse_idea_records,
        render_bug_record,
        render_idea_record,
    )

    bug = render_bug_record(
        "bug-abc", "Crash on save", "fix-attempted", symptoms="boom",
        fix_attempts=["- Fix 1: `true` → passed"])
    bugs = parse_bug_records([type("R", (), {"artifact": bug})()])
    assert bugs["bug-abc"]["status"] == "fix-attempted"
    assert len(bugs["bug-abc"]["fix_attempts"]) == 1
    idea = render_idea_record(
        "idea-abc", "Dark mode", "decide", problem="Too bright",
        artifact="Ship it", decision="go", rationale="Users asked")
    ideas = parse_idea_records([type("R", (), {"artifact": idea})()])
    assert ideas["idea-abc"]["stage"] == "decide"
    assert ideas["idea-abc"]["decision"] == "go"


# ------------------------------------------------------------ spec creation
def test_create_spec_publishes_versioned_artifacts(client, tmp_path):
    h = _auth_headers(client)
    project_id = _project(client, h)
    created = _create_spec(client, h, project_id)
    pid = created["pipeline_id"]
    assert created["stages"] == ["constitution", "spec", "plan", "tasks"]
    assert len(created["artifacts"]) == 4

    specs = client.get(f"/api/projects/{project_id}/specs",
                       headers=h).json()
    assert len(specs) == 1
    spec = specs[0]
    assert spec["pipeline_id"] == pid
    assert spec["title"] == "Spec: Login + export"
    assert [a["stage"] for a in spec["artifacts"]] == [
        "constitution", "spec", "plan", "tasks"]
    assert spec["state"]["current_stage"] == "tasks"
    assert spec["state"]["finished"] is False
    assert spec["state"]["convergence"] is None

    # The published spec artifact is a real versioned 'spec' artifact
    # carrying the pipeline footer — the project -> pipeline link.
    art_id = spec["artifacts"][1]["artifact_id"]
    art = client.get(f"/api/artifacts/{art_id}", headers=h).json()
    assert art["type"] == "spec"
    assert f"<!-- spec-pipeline: {pid} -->" in art["content"]
    assert "FR-001" in art["content"]
    versions = client.get(f"/api/artifacts/{art_id}/versions",
                          headers=h).json()
    assert len(versions["versions"]) >= 1


def test_create_spec_validation_errors(client):
    h = _auth_headers(client)
    project_id = _project(client, h)
    base = dict(SPEC_PAYLOAD)

    no_principles = dict(base, principles=[])
    r = client.post(f"/api/projects/{project_id}/specs",
                    json=no_principles, headers=h)
    assert r.status_code == 422, r.text

    no_tasks = dict(base, tasks=[])
    r = client.post(f"/api/projects/{project_id}/specs",
                    json=no_tasks, headers=h)
    assert r.status_code == 422, r.text

    no_files = dict(base, tasks=[{"title": "No files", "files": []}])
    r = client.post(f"/api/projects/{project_id}/specs",
                    json=no_files, headers=h)
    assert r.status_code == 422, r.text

    # A constraint carrying a [NEEDS CLARIFICATION] marker is resolved
    # by the plan renderer — creation succeeds, no manual research edit.
    marked = dict(base, constraints=[
        "Export format is [NEEDS CLARIFICATION: export format]"])
    r = client.post(f"/api/projects/{project_id}/specs",
                    json=marked, headers=h)
    assert r.status_code == 201, r.text

    r = client.post("/api/projects/does-not-exist/specs",
                    json=base, headers=h)
    assert r.status_code == 404, r.text


def test_spec_artifact_type_crud_and_regenerate(client):
    h = _auth_headers(client)
    r = client.post("/api/artifacts", json={
        "title": "A spec doc", "type": "spec",
        "content": "# Spec\n\nSome text.\n\n\nExtra blanks.\n"}, headers=h)
    assert r.status_code == 201, r.text
    art_id = r.json()["id"]
    r = client.post(f"/api/artifacts/{art_id}/regenerate",
                    json={}, headers=h)
    assert r.status_code == 201, r.text
    art = client.get(f"/api/artifacts/{art_id}", headers=h).json()
    assert art["type"] == "spec"
    assert art["content"].startswith("# Spec\n")

    r = client.post("/api/artifacts", json={
        "title": "Nope", "type": "nope", "content": "x"}, headers=h)
    assert r.status_code == 422, r.text


# ------------------------------------------------------------------ converge
def test_converge_converged_round_one(client, tmp_path, monkeypatch):
    h = _auth_headers(client)
    project_id = _project(client, h)
    payload = dict(SPEC_PAYLOAD)
    payload["tasks"] = [
        {"title": "Implement login", "files": ["src/auth.py"],
         "parallel": False, "covers": ["FR-001"],
         "test_command": (
             f"{sys.executable} -c \"print('p312-marker-login')\"")},
        {"title": "Implement export", "files": ["src/export.py"],
         "parallel": True, "covers": ["FR-002", "FR-003"],
         "test_command": "true"},
    ]
    pid = _create_spec(client, h, project_id, payload)["pipeline_id"]
    _chain_to_analyze(client, pid, monkeypatch, payload, headers=h)

    r = client.post(f"/api/engineering/{pid}/chain/converge", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "converged"
    assert len(body["rounds"]) == 1
    round_one = body["rounds"][0]
    assert round_one["converged"] is True
    assert round_one["uncovered_frs"] == []
    assert round_one["failing_tasks"] == []
    assert round_one["rechecked_tasks"] == ["T1", "T2"]
    assert "Converged" in round_one["report"]

    # Non-vacuity: the recheck rows are real executions — the marker
    # printed by T1's command is in the stored test output.
    rows = _recheck_rows(tmp_path, pid)
    assert len(rows) == 2
    assert all(source == "recheck" and passed == 1 for
               _tid, source, passed, _cmd, _out, _fr in rows)
    assert any("p312-marker-login" in out for
               _tid, _s, _p, _c, out, _fr in rows)

    r = client.get(f"/api/engineering/{pid}/chain/converge")
    assert r.status_code == 200
    assert r.json()["status"] == "converged"


def test_converge_stalled_when_check_keeps_failing(client, monkeypatch):
    h = _auth_headers(client)
    project_id = _project(client, h)
    payload = dict(SPEC_PAYLOAD)
    payload["tasks"] = [
        {"title": "Implement login", "files": ["src/auth.py"],
         "parallel": False, "covers": ["FR-001"],
         "test_command": "false"},
        {"title": "Implement export", "files": ["src/export.py"],
         "parallel": True, "covers": ["FR-002", "FR-003"],
         "test_command": "true"},
    ]
    pid = _create_spec(client, h, project_id, payload)["pipeline_id"]
    _chain_to_analyze(client, pid, monkeypatch, payload, headers=h)

    r = client.post(f"/api/engineering/{pid}/chain/converge", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    # Round 1 fails on T1; round 2 re-measures the same failure, the
    # signature is identical, so the loop stalls instead of spinning.
    assert body["status"] == "stalled"
    assert len(body["rounds"]) == 2
    assert body["rounds"][0]["failing_tasks"] == ["T1"]
    assert body["rounds"][1]["failing_tasks"] == ["T1"]
    assert body["rounds"][0]["signature"] == body["rounds"][1]["signature"]


def test_converge_cap_reached_on_oscillating_checks(client, tmp_path,
                                                    monkeypatch):
    h = _auth_headers(client)
    project_id = _project(client, h)

    def _script(name, odd_exit):
        path = tmp_path / name
        path.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            f"counter = Path(r'{tmp_path / (name + '.count')}')\n"
            "n = int(counter.read_text()) + 1 if counter.exists() else 1\n"
            "counter.write_text(str(n))\n"
            f"sys.exit({odd_exit} if n % 2 == 1 else {1 - odd_exit})\n", encoding="utf-8")
        return f"{sys.executable} {path}"

    payload = dict(SPEC_PAYLOAD)
    payload["tasks"] = [
        {"title": "Implement login", "files": ["src/auth.py"],
         "parallel": False, "covers": ["FR-001"],
         "test_command": _script("check_a.py", 1)},
        {"title": "Implement export", "files": ["src/export.py"],
         "parallel": True, "covers": ["FR-002", "FR-003"],
         "test_command": _script("check_b.py", 0)},
    ]
    pid = _create_spec(client, h, project_id, payload)["pipeline_id"]
    _chain_to_analyze(client, pid, monkeypatch, payload, headers=h)

    r = client.post(f"/api/engineering/{pid}/chain/converge", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    # A fails odd / passes even; B passes odd / fails even — the
    # failing set changes every round, so the loop runs out the cap.
    assert body["status"] == "cap-reached"
    assert len(body["rounds"]) == 3
    assert [rnd["failing_tasks"] for rnd in body["rounds"]] == [
        ["T1"], ["T2"], ["T1"]]


def test_converge_requires_spec_and_tasks_and_reports_not_run(client):
    h = _auth_headers(client)
    r = client.post("/api/engineering",
                    json={"title": "Bare", "goal": "Nothing yet"},
                    headers=h)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    r = client.post(f"/api/engineering/{pid}/chain/converge", headers=h)
    assert r.status_code == 422, r.text

    # A spec whose task has no stored check and no ledger row blocks
    # convergence as "not run".
    project_id = _project(client, h, "Not-run project")
    payload = dict(SPEC_PAYLOAD)
    payload["tasks"] = [
        {"title": "Implement login", "files": ["src/auth.py"],
         "parallel": False, "covers": ["FR-001"], "test_command": ""},
    ]
    pid2 = _create_spec(client, h, project_id, payload)["pipeline_id"]
    r = client.post(f"/api/engineering/{pid2}/chain/converge", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] in ("stalled", "cap-reached")
    assert body["rounds"][0]["not_run_tasks"] == ["T1"]
    assert body["rounds"][0]["converged"] is False


def test_converge_uncovered_fr_blocks(client, tmp_path, monkeypatch):
    h = _auth_headers(client)
    project_id = _project(client, h)
    payload = dict(SPEC_PAYLOAD)
    payload["tasks"] = [
        {"title": "Implement login", "files": ["src/auth.py"],
         "parallel": False, "covers": ["FR-001"],
         "test_command": "true"},
    ]
    pid = _create_spec(client, h, project_id, payload)["pipeline_id"]
    _chain_to_analyze(client, pid, monkeypatch, payload, headers=h)
    r = client.post(f"/api/engineering/{pid}/chain/converge", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "stalled"
    assert body["rounds"][0]["uncovered_frs"] == ["FR-002", "FR-003"]
    assert body["rounds"][0]["converged"] is False


# ----------------------------------------------------------------------- bugs
def test_bug_flow_assess_fix_verify(client):
    h = _auth_headers(client)
    r = client.post("/api/engineering",
                    json={"title": "Buggy", "goal": "Has bugs"}, headers=h)
    pid = r.json()["id"]

    r = client.post(f"/api/engineering/{pid}/chain/bugs", json={
        "title": "Crash on save", "symptoms": "500 on save",
        "reproduction": "Click save twice"}, headers=h)
    assert r.status_code == 201, r.text
    bug_id = r.json()["id"]

    # Verify needs a fix attempt first.
    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/verify",
        json={"verdict": "verified", "evidence": "none"}, headers=h)
    assert r.status_code == 422, r.text

    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/fix",
        json={"test_command": "false", "note": "first try"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["test_passed"] is False
    assert r.json()["fix_round"] == 1

    # Non-vacuity: the fix really executes its command — the marker
    # printed by it lands in the returned test output.
    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/fix",
        json={"test_command":
              f"{sys.executable} -c \"print('p312-bug-marker')\""},
        headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["test_passed"] is True
    assert "p312-bug-marker" in r.json()["test_output"]

    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/verify",
        json={"verdict": "partial", "evidence": "passes locally"},
        headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["verdict"] == "partial"

    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/verify",
        json={"verdict": "bogus", "evidence": "x"}, headers=h)
    assert r.status_code == 422, r.text

    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/verify",
        json={"verdict": "verified", "evidence": "green on CI"},
        headers=h)
    assert r.status_code == 200, r.text
    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/fix",
        json={"test_command": "true"}, headers=h)
    assert r.status_code == 422, r.text  # verified bugs are closed

    bugs = client.get(f"/api/engineering/{pid}/chain/bugs").json()
    assert len(bugs) == 1
    assert bugs[0]["status"] == "verified"
    assert bugs[0]["fix_attempts"] == 2

    r = client.post(f"/api/engineering/{pid}/chain/bugs/nope/fix",
                    json={"test_command": "true"}, headers=h)
    assert r.status_code == 404, r.text


def test_bug_fix_cap_is_five(client):
    h = _auth_headers(client)
    r = client.post("/api/engineering",
                    json={"title": "Stubborn", "goal": "Won't fix"},
                    headers=h)
    pid = r.json()["id"]
    bug_id = client.post(f"/api/engineering/{pid}/chain/bugs", json={
        "title": "Flaky", "symptoms": "sometimes"}, headers=h).json()["id"]
    for _ in range(5):
        r = client.post(
            f"/api/engineering/{pid}/chain/bugs/{bug_id}/fix",
            json={"test_command": "false"}, headers=h)
        assert r.status_code == 200, r.text
    r = client.post(
        f"/api/engineering/{pid}/chain/bugs/{bug_id}/fix",
        json={"test_command": "false"}, headers=h)
    assert r.status_code == 422, r.text


# ---------------------------------------------------------------------- ideas
def test_idea_flow_intake_to_decide(client):
    h = _auth_headers(client)
    r = client.post("/api/engineering",
                    json={"title": "Ideas", "goal": "New things"},
                    headers=h)
    pid = r.json()["id"]
    idea_id = client.post(f"/api/engineering/{pid}/chain/ideas", json={
        "title": "Dark mode", "problem": "Too bright at night"},
        headers=h).json()["id"]

    # Out of order: decide is not next after intake.
    r = client.post(
        f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
        json={"stage": "decide", "decision": "go", "rationale": "x"},
        headers=h)
    assert r.status_code == 422, r.text

    for stage in ("research", "define", "shape"):
        r = client.post(
            f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
            json={"stage": stage, "artifact": f"{stage} notes"},
            headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["stage"] == stage

    r = client.post(
        f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
        json={"stage": "decide", "decision": "maybe",
              "rationale": "unsure"}, headers=h)
    assert r.status_code == 422, r.text
    r = client.post(
        f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
        json={"stage": "decide", "decision": "go", "rationale": ""},
        headers=h)
    assert r.status_code == 422, r.text
    r = client.post(
        f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
        json={"stage": "decide", "decision": "go",
              "rationale": "Users asked for it; cheap to build"},
        headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["decision"] == "go"

    r = client.post(
        f"/api/engineering/{pid}/chain/ideas/{idea_id}/advance",
        json={"stage": "research", "artifact": "again"}, headers=h)
    assert r.status_code == 422, r.text  # already decided

    ideas = client.get(f"/api/engineering/{pid}/chain/ideas").json()
    assert len(ideas) == 1
    assert ideas[0]["stage"] == "decide"
    assert ideas[0]["decision"] == "go"
