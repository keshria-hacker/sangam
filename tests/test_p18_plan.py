"""Phase 18 P18-PLAN — plan annotation beyond the code-agent.

P17-PLAN made Code Agent plan mode annotatable. This batch extends
the same mechanism where it genuinely fits:

* Research plans — a job is created ``planned`` and run separately,
  so its search plan can be reviewed first: edit a search, skip it,
  or add a note (the note joins that search). The reviewed plan is
  authoritative at run time; no planner silently replaces it.
* Lifecycle plan stage — the plan stage now emits annotatable steps
  and the existing build-stage approval gate carries them, so the
  gate decision can edit/comment/skip steps; the annotated plan
  becomes the build stage's reviewer direction.

Recorded as not fitting (see RESUME.md): AI-drafted automations
already land on the editable canvas (never saved/activated), so an
annotation layer would duplicate direct node editing; chat Agent
mode has no plan mode, and inventing one changes the chat flow —
deferred honestly, not faked.
Counts stay 729/4/0; language held; flagged untouched; local only.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="p18plan.db"):
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        import secrets

        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async def _seed():
            salt = secrets.token_hex(16)
            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt=salt,
                            password_hash=_hash_password(
                                creds["password"], salt)))
                await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _relogin(client, username):
    resp = client.post("/api/auth/login", json={
        "username": username, "password": "StrongPass123!"})
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make_job(client, headers, question="solar pumps for farms"):
    resp = client.post("/api/research/jobs",
                       json={"question": question}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------- research

def test_research_job_shows_plan_before_run_and_annotation_is_honoured(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    owner = _auth(client, "p18_owner")
    job = _make_job(client, owner)
    # The planned job carries its search plan before anything runs.
    assert job["status"] == "planned"
    assert len(job["plan"]) >= 2
    assert job["plan"][0] == "solar pumps for farms"
    assert job["plan_status"] == "unreviewed"

    resp = client.post(
        f"/api/research/jobs/{job['id']}/plan/decide",
        json={"decision": "approve", "annotations": [
            {"step_id": "step-1",
             "text": "solar pump subsidy India",
             "comment": "2024 onwards"},
            {"step_id": "step-2", "skipped": True},
        ]}, headers=owner)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["plan_status"] == "approved_with_changes"
    kept = [s for s in data["plan_steps"] if not s["skipped"]]
    assert kept[0]["text"] == "solar pump subsidy India"
    assert kept[0]["comment"] == "2024 onwards"

    # The run searches exactly the reviewed plan: edited text plus the
    # note, skipped search never searched, and a planner that would
    # replace the plan is not allowed to override the user.
    from backend.database import AsyncSessionLocal
    from backend.research.deep_research import ResearchJob, run_job

    searched: list[str] = []

    async def fake_search(query):
        searched.append(query)
        return [{"title": "T", "url": f"https://example.com/{len(searched)}",
                 "snippet": "solar pumps evidence"}]

    async def fake_fetch(url):
        return "Solar pumps help farms. " * 20

    async def rogue_planner(question, breadth):
        return ["a completely different plan"]

    async def _run():
        async with AsyncSessionLocal() as db:
            row = await db.get(ResearchJob, job["id"])
            return await run_job(db, row, search_fn=fake_search,
                                 fetch_fn=fake_fetch,
                                 planner_fn=rogue_planner)

    done = asyncio.run(_run())
    assert done.status == "done", done.error
    assert searched[0] == "solar pump subsidy India 2024 onwards"
    assert not any("different plan" in q for q in searched)
    assert not any(q.endswith("evidence") and "subsidy" not in q
                   for q in searched[1:]), searched
    # Ledger honestly names who planned: the user-reviewed plan.
    resp = client.get(f"/api/research/jobs/{job['id']}", headers=owner)
    assert resp.json()["planner"] == "user-reviewed"


def test_research_plan_decide_owner_scope_and_honest_errors(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    owner = _auth(client, "p18_owner")
    job = _make_job(client, owner)
    other = _auth(client, "p18_other")
    url = f"/api/research/jobs/{job['id']}/plan/decide"

    resp = client.post(url, json={"decision": "approve",
                                  "annotations": []}, headers=other)
    assert resp.status_code == 404, resp.text

    owner = _relogin(client, "p18_owner")
    resp = client.post(url, json={"decision": "approve", "annotations": [
        {"step_id": "step-99"}]}, headers=owner)
    assert resp.status_code == 422, resp.text

    steps = len(job["plan"])
    resp = client.post(url, json={"decision": "approve", "annotations": [
        {"step_id": f"step-{i + 1}", "skipped": True}
        for i in range(steps)]}, headers=owner)
    assert resp.status_code == 422, resp.text
    assert "Every step is skipped" in resp.json()["detail"]


def test_research_plan_reject_blocks_run_until_reannotated(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    owner = _auth(client, "p18_owner")
    job = _make_job(client, owner)
    url = f"/api/research/jobs/{job['id']}/plan/decide"

    resp = client.post(url, json={"decision": "reject",
                                  "annotations": []}, headers=owner)
    assert resp.status_code == 200, resp.text
    assert resp.json()["plan_status"] == "rejected"

    resp = client.post(f"/api/research/jobs/{job['id']}/run",
                       json={}, headers=owner)
    assert resp.status_code == 409, resp.text
    assert "rejected" in resp.json()["detail"]

    # Nothing has run yet, so changing your mind is allowed and honest.
    resp = client.post(url, json={"decision": "approve",
                                  "annotations": []}, headers=owner)
    assert resp.status_code == 200, resp.text
    assert resp.json()["plan_status"] == "approved"


def test_research_plan_cannot_be_annotated_after_run(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    owner = _auth(client, "p18_owner")
    job = _make_job(client, owner)

    from backend.database import AsyncSessionLocal
    from backend.research.deep_research import ResearchJob

    async def _finish():
        async with AsyncSessionLocal() as db:
            row = await db.get(ResearchJob, job["id"])
            row.status = "done"
            await db.commit()

    asyncio.run(_finish())
    resp = client.post(f"/api/research/jobs/{job['id']}/plan/decide",
                       json={"decision": "approve", "annotations": []},
                       headers=owner)
    assert resp.status_code == 409, resp.text


# ---------------------------------------------------------------- lifecycle

PLAN_ANSWER = """Design is clear.

## Plan
1. Add the greeting helper in helpers.py
2. Update the README example
3. Run the tests

Stage output: the three tasks above.
"""


@pytest.mark.asyncio
async def test_lifecycle_plan_stage_emits_steps_and_build_gate_carries_them(
        monkeypatch):
    import backend.code_agent as ca

    calls: list[str] = []

    async def fake_run_agent(task, model_id, db, **kwargs):
        calls.append(task)
        if task.startswith("Stage: Plan."):
            yield ca.AgentStep(kind="answer", content=PLAN_ANSWER)
        else:
            yield ca.AgentStep(kind="answer",
                               content="Stage output: done")

    monkeypatch.setattr(ca, "run_agent", fake_run_agent)
    collected: list = []

    async def _collect():
        async for step in ca.run_lifecycle_agent(
                "Add a greeting helper", "mock", db=None,
                approval_gates=["build"]):
            collected.append(step)

    task = asyncio.create_task(_collect())
    gate = None
    for _ in range(200):
        gate = next((s for s in collected
                     if s.kind == "approval_needed"), None)
        if gate is not None:
            break
        await asyncio.sleep(0.05)
    assert gate is not None, [s.kind for s in collected]

    plan_steps = [s for s in collected if s.kind == "plan"]
    assert len(plan_steps) == 1
    assert plan_steps[0].tool_args["surface"] == "lifecycle"
    texts = [s["text"] for s in plan_steps[0].tool_args["steps"]]
    assert texts[0].startswith("Add the greeting helper")
    # The build gate carries the same steps for annotation.
    assert [s["text"] for s in gate.tool_args["plan_steps"]] == texts

    from backend.plan_annotation import apply_annotations

    result = apply_annotations(
        task="Add a greeting helper",
        steps=plan_steps[0].tool_args["steps"], decision="approve",
        annotations=[{"step_id": "step-2", "skipped": True,
                      "comment": "Docs later"}])
    assert ca.resolve_approval(
        gate.approval_id, True, owner_id=None,
        edited_instruction=result["execution_task"]) is True
    await asyncio.wait_for(task, timeout=10.0)

    build_task = next(t for t in calls if t.startswith("Stage: Build."))
    assert "Do not do these skipped steps" in build_task
    assert "Update the README example" in build_task
    assert "Docs later" in build_task


def test_gate_decide_with_plan_annotations_records_full_direction(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    owner = _auth(client, "p18_owner")

    from backend.database import AsyncSessionLocal
    from backend.hooks import AgentApproval
    from backend.models import AgentRun, User
    from sqlalchemy import select

    long_step = "Refactor the parser entry point " + "carefully " * 40

    async def _seed():
        async with AsyncSessionLocal() as db:
            me = (await db.execute(
                select(User).where(User.username == "p18_owner"))
            ).scalar_one()
            db.add(AgentRun(id="run-lc-1", user_id=me.id,
                            kind="code-agent", title="Add validation",
                            status="running", steps_json="[]"))
            db.add(AgentApproval(
                id="appr-lc-1", run_id="run-lc-1", tool="stage_gate",
                args_json=json.dumps({
                    "stage": "build", "reason": "gate",
                    "previous_output": "plan",
                    "plan_steps": [
                        {"id": "step-1", "text": long_step},
                        {"id": "step-2", "text": "Update the README"},
                    ]}),
                status="pending"))
            await db.commit()

    asyncio.run(_seed())
    resp = client.post("/api/approvals/appr-lc-1/decide", json={
        "approved": True,
        "plan_annotations": [{"step_id": "step-2", "skipped": True,
                              "comment": "Docs later"}],
    }, headers=owner)
    assert resp.status_code == 200, resp.text
    assert resp.json()["plan_status"] == "approved_with_changes"

    async def _row():
        async with AsyncSessionLocal() as db:
            return await db.get(AgentApproval, "appr-lc-1")

    row = asyncio.run(_row())
    assert row.status == "approved"
    # The full annotated plan is recorded — never silently cut at the
    # free-text edit cap, or the build stage would follow half a plan.
    assert long_step.strip() in row.reason
    assert "Do not do these skipped steps" in row.reason
    assert "Docs later" in row.reason


def test_gate_decide_plan_annotations_honest_errors(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    owner = _auth(client, "p18_owner")

    from backend.database import AsyncSessionLocal
    from backend.hooks import AgentApproval
    from backend.models import AgentRun, User
    from sqlalchemy import select

    async def _seed():
        async with AsyncSessionLocal() as db:
            me = (await db.execute(
                select(User).where(User.username == "p18_owner"))
            ).scalar_one()
            db.add(AgentRun(id="run-lc-2", user_id=me.id,
                            kind="code-agent", title="T",
                            status="running", steps_json="[]"))
            # A gate with no plan steps cannot take plan annotations.
            db.add(AgentApproval(
                id="appr-lc-2", run_id="run-lc-2", tool="stage_gate",
                args_json=json.dumps({"stage": "test", "reason": "gate"}),
                status="pending"))
            db.add(AgentApproval(
                id="appr-lc-3", run_id="run-lc-2", tool="stage_gate",
                args_json=json.dumps({
                    "stage": "build", "reason": "gate",
                    "plan_steps": [{"id": "step-1", "text": "One"}]}),
                status="pending"))
            await db.commit()

    asyncio.run(_seed())
    resp = client.post("/api/approvals/appr-lc-2/decide", json={
        "approved": True,
        "plan_annotations": [{"step_id": "step-1", "skipped": True}],
    }, headers=owner)
    assert resp.status_code == 422, resp.text

    # Annotations plus a free-text edit would be two directions at
    # once; refuse instead of silently dropping one.
    resp = client.post("/api/approvals/appr-lc-3/decide", json={
        "approved": True, "edited_instruction": "also do this",
        "plan_annotations": [{"step_id": "step-1", "comment": "note"}],
    }, headers=owner)
    assert resp.status_code == 422, resp.text

    # Rejecting with annotations is a denial; annotations do not run.
    resp = client.post("/api/approvals/appr-lc-3/decide", json={
        "approved": False,
        "plan_annotations": [{"step_id": "step-1", "comment": "note"}],
    }, headers=owner)
    assert resp.status_code == 422, resp.text


def test_frontend_plan_annotation_surfaces():
    research = (_ROOT / "mainfiles/frontend/js/features/knowledge/"
                "research.js").read_text(encoding="utf-8")
    assert "Review the plan first" in research
    assert "Approve and run" in research
    assert "Skip this search" in research
    assert "/plan/decide" in research

    runs = (_ROOT / "mainfiles/frontend/js/features/runs/"
            "runs.js").read_text(encoding="utf-8")
    assert "plan_steps" in runs
    assert "plan_annotations" in runs
    assert "Skip this step" in runs

    code_agent = (_ROOT / "mainfiles/frontend/js/features/code-agent/"
                  "code-agent.js").read_text(encoding="utf-8")
    # A lifecycle plan step must not reopen the code-agent card after
    # the run; it is decided at the build gate instead.
    assert "lifecycle" in code_agent
