"""Phase 3 P3-4 tests: agent-run lifecycle, reuse-first prompt, review/audit modes, cost/reuse band.

Covers the lifecycle state machine (stage order, recorded outputs,
skips, finish gate), the reuse ladder in the code-agent system prompt,
the lifecycle orchestrator (one bounded turn per stage, skips cost no
model call, plain turns unaffected), the review/audit run modes, the
band calculator, stage-step recording, and the band on GET /runs/{id}.

The orchestrator tests fake ``run_agent`` (capturing its kwargs) so
they are deterministic; one test drives the real loop through the mock
provider against a fixture workspace where the code already exists.
"""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# --------------------------------------------------------------------------
# Lifecycle state machine
# --------------------------------------------------------------------------

def test_lifecycle_stages_in_order_and_outputs_recorded():
    from backend.agent_runtime.lifecycle import STAGE_IDS, RunLifecycle
    lc = RunLifecycle()
    assert [s.id for s in lc.stages] == list(STAGE_IDS)
    first = lc.start()
    assert first.id == "clarify" and first.status == "active"
    assert lc.current.id == "clarify"
    done = lc.complete_stage("clarify", "Stage output: build a greeter")
    assert done.status == "done"
    assert done.output == "build a greeter"
    assert lc.current.id == "design"
    assert lc.progress == pytest.approx(1 / 7)


def test_lifecycle_skip_upfront_and_mid_run():
    from backend.agent_runtime.lifecycle import RunLifecycle
    lc = RunLifecycle(skip_stages=["design", "finish"])
    first = lc.start()
    assert first.id == "clarify"
    assert lc.by_id("design").status == "skipped"
    assert lc.by_id("finish").status == "skipped"
    assert lc.by_id("design").skip_reason
    lc.complete_stage("clarify", "goal confirmed")
    assert lc.current.id == "plan"
    skipped = lc.skip_stage("plan", "no plan needed for a one-liner")
    assert skipped.status == "skipped"
    assert skipped.skip_reason == "no plan needed for a one-liner"
    assert lc.current.id == "build"


def test_lifecycle_finish_gate_and_illegal_transitions():
    from backend.agent_runtime.lifecycle import RunLifecycle
    lc = RunLifecycle()
    with pytest.raises(ValueError):
        lc.complete_stage("clarify", "too early")  # not started yet
    with pytest.raises(ValueError):
        RunLifecycle(skip_stages=["not-a-stage"])
    all_stages = ["clarify", "design", "plan", "build", "test", "review", "finish"]
    with pytest.raises(ValueError, match="no stages to run"):
        RunLifecycle(skip_stages=all_stages).start()
    lc.start()
    with pytest.raises(ValueError):
        lc.finish()  # stages still pending
    with pytest.raises(ValueError):
        lc.start()  # already started
    for stage in ["clarify", "design", "plan", "build", "test", "review"]:
        lc.complete_stage(stage, f"{stage} done")
    assert lc.current.id == "finish"
    lc.complete_stage("finish", "all verified")
    assert lc.done and lc.progress == 1.0
    assert lc.current is None
    finished = lc.finish()
    assert finished["done"] is True
    assert [s["status"] for s in finished["stages"]] == ["done"] * 7
    with pytest.raises(ValueError):
        lc.skip_stage("finish", "too late")


def test_lifecycle_stage_prompt_and_output_extraction():
    from backend.agent_runtime.lifecycle import (
        extract_stage_output,
        stage_prompt,
    )
    for stage in ["clarify", "design", "plan", "build", "test", "review", "finish"]:
        prompt = stage_prompt(stage)
        assert "Stage output:" in prompt
    assert stage_prompt("clarify").startswith("Stage: Clarify.")
    assert stage_prompt("test").startswith("Stage: Test (test-first).")
    with pytest.raises(ValueError):
        stage_prompt("nope")
    assert extract_stage_output("Blah blah\nStage output: the goal is X") == "the goal is X"
    assert extract_stage_output("") == "(no output recorded)"
    assert extract_stage_output("   ") == "(no output recorded)"
    assert extract_stage_output("plain answer") == "plain answer"
    assert len(extract_stage_output("x" * 5000)) == 2000


# --------------------------------------------------------------------------
# Reuse-first ladder in the system prompt
# --------------------------------------------------------------------------

def test_reuse_ladder_in_code_agent_prompt_not_chat_prompt():
    from backend.agent_runtime.lifecycle import REUSE_FIRST
    from backend.code_agent import CHAT_AGENT_SYSTEM, CODE_AGENT_SYSTEM
    # All seven rungs, in order, in the code-agent prompt.
    rungs = [
        "Does this need to exist at all?",
        "Is it already in this codebase?",
        "Is it in the standard library?",
        "Is it a native platform feature?",
        "Is it in an installed dependency?",
        "Can it be one line?",
        "Only then write the minimum that works",
    ]
    positions = [CODE_AGENT_SYSTEM.index(r) for r in rungs]
    assert positions == sorted(positions)
    assert "never about reading" in CODE_AGENT_SYSTEM
    assert "never cuts validation, error handling" in CODE_AGENT_SYSTEM
    assert "what you skipped" in CODE_AGENT_SYSTEM
    assert "shortcut:" in CODE_AGENT_SYSTEM
    # The ladder is code-agent only: plain chat turns are untouched.
    for rung in rungs:
        assert rung not in CHAT_AGENT_SYSTEM
    assert "shortcut:" not in CHAT_AGENT_SYSTEM
    # No source-project names or branding leak into the product prompt.
    assert "superpowers" not in CODE_AGENT_SYSTEM.lower()
    assert "ponytail" not in CODE_AGENT_SYSTEM.lower()
    assert "Reuse-first" in REUSE_FIRST


# --------------------------------------------------------------------------
# Orchestrator (fake run_agent)
# --------------------------------------------------------------------------

class _FakeLoop:
    """Stand-in for run_agent: records calls, yields thought + answer."""

    def __init__(self, answers=None):
        self.calls: list[dict] = []
        self.answers = list(answers or [])

    async def __call__(self, task, model_id, db, **kwargs):  # noqa: ARG002 — fake must keep the real run_agent signature
        self.calls.append({"task": task, "model_id": model_id, **kwargs})
        from backend.code_agent import AgentStep
        yield AgentStep(kind="thought", content="working")
        answer = (self.answers.pop(0) if self.answers
                  else "Stage output: fake stage work done")
        yield AgentStep(kind="answer", content=answer)


@pytest.mark.asyncio
async def test_lifecycle_orchestrator_runs_each_stage_once(monkeypatch):
    import backend.code_agent as ca
    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    steps = [s async for s in ca.run_lifecycle_agent(
        "Add a greeting helper", "mock::smoke-test", db=None)]
    stage_steps = [s for s in steps if s.kind == "stage"]
    # One started + one completed per stage, in order.
    started = [s.stage for s in stage_steps if s.stage_status == "started"]
    completed = [s.stage for s in stage_steps if s.stage_status == "completed"]
    from backend.agent_runtime.lifecycle import STAGE_IDS
    assert started == list(STAGE_IDS)
    assert completed == list(STAGE_IDS)
    assert not any(s.stage_status == "skipped" for s in stage_steps)
    assert len(fake.calls) == 7  # one bounded turn per stage
    # Each stage turn carries that stage's guidance + prior outputs.
    assert "Stage: Clarify." in fake.calls[0]["task"]
    assert "Stage: Finish." in fake.calls[-1]["task"]
    assert "fake stage work done" in fake.calls[1]["task"]  # design sees clarify
    # Every stage turn runs with the code-agent prompt (reuse ladder in it).
    assert all(c["system_prompt"] is ca.CODE_AGENT_SYSTEM for c in fake.calls)
    # The final step summarises the finished lifecycle.
    assert steps[-1].kind == "done"
    assert "Lifecycle finished" in steps[-1].content
    assert "clarify=done" in steps[-1].content


@pytest.mark.asyncio
async def test_lifecycle_orchestrator_skips_cost_no_model_call(monkeypatch):
    import backend.code_agent as ca
    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    steps = [s async for s in ca.run_lifecycle_agent(
        "Add a greeting helper", "mock::smoke-test", db=None,
        skip_stages=["design", "review"])]
    stage_steps = [s for s in steps if s.kind == "stage"]
    assert [s.stage for s in stage_steps if s.stage_status == "skipped"] == [
        "design", "review"]
    assert len(fake.calls) == 5  # skipped stages never call the model
    assert not any("Stage: Design." in c["task"] for c in fake.calls)
    assert not any("Stage: Review." in c["task"] for c in fake.calls)


@pytest.mark.asyncio
async def test_lifecycle_orchestrator_tdd_stage_and_plan_tasks(monkeypatch):
    import backend.code_agent as ca
    fake = _FakeLoop(answers=[
        "Stage output: goal confirmed",
        "Stage output: two components",
        "Stage output:\n1. Add greet() to greet.py\n2. Add a test for greet()\n",
        "Stage output: implemented",
        "Stage output: 2 passed",
        "Stage output: no critical issues",
        "Stage output: verified",
    ])
    monkeypatch.setattr(ca, "run_agent", fake)
    steps = [s async for s in ca.run_lifecycle_agent(
        "Add a greeting helper", "mock::smoke-test", db=None)]
    # The test stage runs with the TDD instruction.
    test_call = next(c for c in fake.calls if "Stage: Test" in c["task"])
    assert "TDD MODE" in test_call["extra_system"]
    # The plan stage's tasks survive into the final summary.
    assert "Plan tasks: 2" in steps[-1].content
    # Stage outputs are recorded on the completed steps.
    completed = [s for s in steps if s.kind == "stage" and s.stage_status == "completed"]
    assert completed[0].content.endswith("goal confirmed")
    assert completed[4].content.endswith("2 passed")


@pytest.mark.asyncio
async def test_plain_run_agent_has_no_lifecycle_steps(monkeypatch):
    """Plain turns are unaffected: no stage steps, no lifecycle import."""
    import backend.code_agent as ca
    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    steps = [s async for s in ca.run_code_agent(
        "Add a greeting helper", "mock::smoke-test", db=None)]
    assert not any(s.kind == "stage" for s in steps)
    assert fake.calls[0]["system_prompt"] is ca.CODE_AGENT_SYSTEM


# --------------------------------------------------------------------------
# Review / audit modes
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_review_and_audit_modes_use_their_prompts(monkeypatch):
    import backend.code_agent as ca
    from backend.agent_runtime.lifecycle import AUDIT_SYSTEM, REVIEW_SYSTEM
    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    steps = [s async for s in ca.run_review_agent(
        "Review the change to greet.py", "mock::smoke-test", db=None)]
    assert len(fake.calls) == 1
    assert fake.calls[0]["system_prompt"] is REVIEW_SYSTEM
    assert "what happens if it is skipped" in REVIEW_SYSTEM
    assert "critical" in REVIEW_SYSTEM.lower()
    assert steps[-1].kind == "done"  # answer maps to done, as in run_code_agent

    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    [s async for s in ca.run_audit_agent(
        "Audit the workspace", "mock::smoke-test", db=None)]
    assert fake.calls[0]["system_prompt"] is AUDIT_SYSTEM
    assert "most-important-first" in AUDIT_SYSTEM
    assert "superpowers" not in REVIEW_SYSTEM.lower()
    assert "ponytail" not in AUDIT_SYSTEM.lower()


# --------------------------------------------------------------------------
# Cost / reuse band
# --------------------------------------------------------------------------

def _step(kind, tool="", content="", tool_args=None):
    step = {"kind": kind, "content": content}
    if tool:
        step["tool"] = tool
    if tool_args:
        step["tool_args"] = tool_args
    return step


def test_band_reuse_rate_from_read_then_write():
    from backend.agent_runtime.lifecycle import compute_run_band
    steps = [
        _step("tool_call", "read_file", 'read_file({"path": "greet.py"})',
              {"path": "greet.py"}),
        _step("tool_result", "read_file", "def greet(): ..."),
        _step("tool_call", "edit_file", 'edit_file({"path": "greet.py"})',
              {"path": "greet.py"}),
        _step("tool_call", "write_file", 'write_file({"path": "new_mod.py"})',
              {"path": "new_mod.py"}),
    ]
    band = compute_run_band(steps, tokens=1200, cost_usd=0.004, agent_time_s=42.5)
    assert band["reuse_rate"] == pytest.approx(0.5)
    assert band["files_written"] == 2 and band["files_reused"] == 1
    assert band["reuse_seeking_calls"] == 1
    assert band["tokens"] == 1200 and band["cost_usd"] == pytest.approx(0.004)
    assert band["agent_time_s"] == pytest.approx(42.5)
    assert band["test_status"] == "unknown"


def test_band_no_writes_is_none_not_zero_and_created_then_edited_stays_new():
    from backend.agent_runtime.lifecycle import compute_run_band
    # No writes at all: reuse is unknown, not 0%.
    assert compute_run_band([_step("thought", content="hi")])["reuse_rate"] is None
    # A file this run created and then edited again still counts as new.
    steps = [
        _step("tool_call", "write_file", 'write_file({"path": "a.py"})', {"path": "a.py"}),
        _step("tool_call", "edit_file", 'edit_file({"path": "a.py"})', {"path": "a.py"}),
    ]
    band = compute_run_band(steps)
    assert band["reuse_rate"] == pytest.approx(0.0)
    assert band["files_written"] == 1 and band["files_reused"] == 0


def test_band_test_status_conservative():
    from backend.agent_runtime.lifecycle import compute_run_band
    passing = [_step("tool_result", "run_bash", "3 passed, 0 failed in 1.2s")]
    assert compute_run_band(passing)["test_status"] == "passed"
    failing = [_step("tool_result", "run_bash", "1 failed, 2 passed")]
    assert compute_run_band(failing)["test_status"] == "failed"
    zero_failed = [_step("tool_result", "run_bash", "5 passed, 0 failed")]
    assert compute_run_band(zero_failed)["test_status"] == "passed"
    vague = [_step("tool_result", "run_bash", "ran the suite, see log")]
    assert compute_run_band(vague)["test_status"] == "unknown"
    assert compute_run_band([])["test_status"] == "unknown"


def test_band_content_shape_path_fallback():
    """Older recorded steps carry no tool_args: the path parses from content."""
    from backend.agent_runtime.lifecycle import compute_run_band
    steps = [
        _step("tool_call", "read_file", 'read_file({"path": "old.py"})'),
        _step("tool_call", "edit_file", 'edit_file({"path": "old.py"})'),
    ]
    band = compute_run_band(steps)
    assert band["reuse_rate"] == pytest.approx(1.0)


# --------------------------------------------------------------------------
# Stage-step recording
# --------------------------------------------------------------------------

def test_append_step_records_stage_steps_and_tool_args():
    from backend.code_agent import AgentStep
    from backend.run_history import append_step, step_to_dict
    steps: list[dict] = []
    append_step(steps, step_to_dict(AgentStep(
        kind="stage", content="Stage completed: build — done",
        stage="build", stage_status="completed")))
    append_step(steps, step_to_dict(AgentStep(
        kind="tool_call", content='read_file({"path": "greet.py"})',
        tool_name="read_file", tool_args={"path": "greet.py"})))
    append_step(steps, {"kind": "usage", "content": ""})  # not a step: dropped
    assert len(steps) == 2
    # P3-11: recorded steps carry their timestamp ("ts") for replay;
    # the rest of the recorded shape is unchanged.
    assert steps[0]["ts"] and steps[0]["ts"].endswith("+00:00")
    assert {k: v for k, v in steps[0].items() if k != "ts"} == {
        "kind": "stage", "content": "Stage completed: build — done",
        "stage": "build", "stage_status": "completed"}
    assert steps[1]["tool_args"] == {"path": "greet.py"}


# --------------------------------------------------------------------------
# Real loop through the mock provider (fixture where the code exists)
# --------------------------------------------------------------------------

def _enable_mock(monkeypatch):
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")


@pytest.mark.asyncio
async def test_lifecycle_end_to_end_with_mock_provider(monkeypatch, tmp_path):
    """The real loop drives all seven stages; with the code already in
    the workspace, the build stage's turn reads the existing file
    before writing anything (reuse-first, witnessed, not assumed)."""
    _enable_mock(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root",
                        lambda: tmp_path)
    (tmp_path / "greet.py").write_text("def greet(name):\n    return f'Hello {name}'\n", encoding="utf-8")
    import backend.code_agent as ca
    task = ("Read file greet.py and use the existing greeting helper to "
            "add a farewell helper beside it.")
    steps = [s async for s in ca.run_lifecycle_agent(
        task, "mock::smoke-test", db=None, max_iterations_per_stage=3)]
    kinds = [s.kind for s in steps]
    assert "stage" in kinds
    assert not any(s.kind == "error" for s in steps)
    completed = [s.stage for s in steps
                 if s.kind == "stage" and s.stage_status == "completed"]
    from backend.agent_runtime.lifecycle import STAGE_IDS
    assert completed == list(STAGE_IDS)
    # The build turn read the existing file first (mock heuristic fires
    # on the task text); nothing was written before that read.
    tool_calls = [s for s in steps if s.kind == "tool_call"]
    assert tool_calls and tool_calls[0].tool_name == "read_file"
    assert (tmp_path / "greet.py").read_text(encoding="utf-8").startswith("def greet(")


# --------------------------------------------------------------------------
# Band on GET /runs/{id}
# --------------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p34.db")
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "p34_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_get_run_returns_band_and_stage_steps(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    steps = [
        {"kind": "stage", "content": "Stage started: clarify",
         "stage": "clarify", "stage_status": "started"},
        {"kind": "stage", "content": "Stage completed: clarify — goal confirmed",
         "stage": "clarify", "stage_status": "completed"},
        {"kind": "tool_call", "tool": "read_file",
         "content": 'read_file({"path": "greet.py"})',
         "tool_args": {"path": "greet.py"}},
        {"kind": "tool_call", "tool": "edit_file",
         "content": 'edit_file({"path": "greet.py"})',
         "tool_args": {"path": "greet.py"}},
        {"kind": "tool_result", "tool": "run_bash",
         "content": "4 passed, 0 failed"},
    ]
    created = client.post("/api/runs", headers=headers, json={
        "kind": "code-agent", "title": "Lifecycle: Add a greeting helper",
        "model": "mock::smoke-test", "status": "done",
        "tokens": 900, "cost_usd": 0.002, "steps": steps})
    assert created.status_code == 201, created.text
    run_id = created.json()["id"]
    got = client.get(f"/api/runs/{run_id}", headers=headers)
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["band"]["reuse_rate"] == pytest.approx(1.0)
    assert body["band"]["test_status"] == "passed"
    assert body["band"]["tokens"] == 900
    # POST /runs mirrors the run onto the live plane, so the live
    # record exists and the band carries a real (here near-zero)
    # elapsed time — a number, never a fabricated estimate.
    assert body["band"]["agent_time_s"] is not None
    assert body["band"]["agent_time_s"] >= 0
    stage_steps = [s for s in body["steps"] if s["kind"] == "stage"]
    assert len(stage_steps) == 2
    assert stage_steps[1]["stage"] == "clarify"
    assert stage_steps[1]["stage_status"] == "completed"
