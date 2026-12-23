"""P3-11 tests: live run board + approval gates + replay + pre-run estimate.

Covers the board derivation from recorded steps (lifecycle + loop
shapes, with non-vacuity: the board follows the steps exactly — a
board that rendered stages without reading them fails here), step
timestamps + replay order, the stage-gate pause/approve/deny/cancel
flows through a scripted loop, the board + estimate API endpoints
(scores asserted to be the real routing scores, recomputed in-test),
and the decide endpoint's edit-and-continue.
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

from backend.model_routing import estimate_run_cost_usd, select_model  # noqa: E402
from backend.run_board import derive_run_board  # noqa: E402
from backend.run_history import append_step  # noqa: E402

# ---------------------------------------------------------------------------
# (a) Board derivation from recorded steps
# ---------------------------------------------------------------------------

def _lifecycle_steps():
    return [
        {"kind": "stage", "content": "Lifecycle started: clarify",
         "stage": "clarify", "stage_status": "started",
         "ts": "2026-12-10T00:00:01+00:00"},
        {"kind": "stage", "content": "Stage completed: clarify — goal confirmed",
         "stage": "clarify", "stage_status": "completed",
         "ts": "2026-12-10T00:00:02+00:00"},
        {"kind": "thought", "content": "designing",
         "ts": "2026-12-10T00:00:03+00:00"},
        {"kind": "stage", "content": "Stage started: design",
         "stage": "design", "stage_status": "started",
         "ts": "2026-12-10T00:00:04+00:00"},
    ]


def _board(steps, **kwargs):
    params = {"run_id": "run-test", "kind": "code-agent",
              "title": "Lifecycle: Add a greeting helper",
              "model": "mock::smoke-test", "status": "running",
              "tokens": 120, "cost_usd": 0.004}
    params.update(kwargs)
    return derive_run_board(steps, **params)


def test_lifecycle_board_derives_stages_from_recorded_steps():
    board = _board(_lifecycle_steps())
    assert board["shape"] == "Approval pauses work only"
    assert [s["id"] for s in board["stages"]] == [
        "clarify", "design", "plan", "build", "test", "review", "finish"]
    by_id = {s["id"]: s for s in board["stages"]}
    assert by_id["clarify"]["status"] == "done"
    assert by_id["clarify"]["outputs"] == "goal confirmed"
    assert by_id["design"]["status"] == "active"
    # Inputs are the previous stage's recorded output.
    assert by_id["design"]["inputs"] == "goal confirmed"
    assert by_id["build"]["status"] == "pending"
    assert by_id["build"]["outputs"] is None
    # Provider + cost so far ride on every card (cumulative, never split).
    assert by_id["clarify"]["provider"] == "mock::smoke-test"
    assert by_id["clarify"]["cost_usd_so_far"] == 0.004
    # Timeline is the recorded order.
    assert [t["kind"] for t in board["timeline"]] == [
        "stage", "stage", "thought", "stage"]
    assert board["timeline"][1]["ts"] == "2026-12-10T00:00:02+00:00"


def test_board_without_steps_shows_all_pending():
    board = _board([])
    assert board["shape"] == "loop"
    assert all(s["status"] == "pending" for s in board["stages"])
    assert board["waiting"] is None
    assert board["replayable"] is False


def test_board_follows_steps_not_wishes():
    """Non-vacuity: the stage set changes when the steps change.

    A board that rendered stages without reading the step records
    would return the same board for both inputs and fail here.
    """
    empty = _board([])
    one_thought = _board([{"kind": "thought", "content": "hmm"}])
    assert [s["status"] for s in empty["stages"]] == ["pending"] * 3
    assert [s["status"] for s in one_thought["stages"]] == [
        "active", "pending", "pending"]
    # No stage steps anywhere -> loop shape, never lifecycle.
    loop_only = _board([
        {"kind": "thought", "content": "hmm"},
        {"kind": "tool_call", "tool": "read_file", "content": "read"},
        {"kind": "answer", "content": "done"},
    ], status="done")
    assert loop_only["shape"] == "loop"
    assert [s["status"] for s in loop_only["stages"]] == [
        "done", "done", "done"]


def test_loop_board_derives_think_act_answer():
    board = _board([
        {"kind": "thought", "content": "thinking"},
        {"kind": "tool_call", "tool": "read_file", "content": "read"},
        {"kind": "tool_result", "tool": "read_file", "content": "ok"},
    ], status="running")
    assert board["shape"] == "loop"
    by_id = {s["id"]: s for s in board["stages"]}
    assert by_id["think"]["status"] == "done"
    assert by_id["act"]["status"] == "active"
    assert by_id["answer"]["status"] == "pending"


def test_terminated_run_with_started_stage_reports_interrupted():
    steps = _lifecycle_steps()
    board = _board(steps, status="error")
    by_id = {s["id"]: s for s in board["stages"]}
    # clarify completed before the failure; design started but never
    # completed, and the run is over — interrupted, not "active".
    assert by_id["clarify"]["status"] == "done"
    assert by_id["design"]["status"] == "interrupted"
    assert board["replayable"] is True


def test_finished_no_tool_run_skips_never_reached_stages():
    """P4-A4 (F-P2-27): a finished run shows no stage as "pending".

    A run that answers without calling a tool records thought + answer
    steps and no tool_call step, so Act never appeared — and the board
    showed it "pending" in a run whose outcome was "done". The
    derivation is provider-agnostic (only a real tool call lights Act),
    so this is not a mock-only artifact: any provider answering without
    tools records the same step shape. The same holds for a lifecycle
    run whose later stages never started.
    """
    board = _board([
        {"kind": "thought", "content": "thinking"},
        {"kind": "answer", "content": "hello"},
    ], status="done")
    assert board["shape"] == "loop"
    assert [s["status"] for s in board["stages"]] == ["done", "skipped", "done"]
    # A live run keeps "pending" — the stage may still happen.
    live = _board([
        {"kind": "thought", "content": "thinking"},
        {"kind": "answer", "content": "hello"},
    ], status="running")
    assert [s["status"] for s in live["stages"]] == ["done", "pending", "active"]
    # Lifecycle: stages never started in a finished run are skipped too.
    life = _board(_lifecycle_steps(), status="done")
    by_id = {s["id"]: s for s in life["stages"]}
    assert by_id["clarify"]["status"] == "done"
    assert by_id["design"]["status"] == "interrupted"  # started, not finished
    assert by_id["plan"]["status"] == "skipped"  # never started


def test_waiting_from_unresolved_approval_step():
    steps = [
        {"kind": "thought", "content": "hmm"},
        {"kind": "approval_needed", "content": "Approval needed: run_bash",
         "tool": "run_bash", "approval_id": "appr-abc"},
    ]
    board = _board(steps, status="running")
    assert board["waiting"] is not None
    assert board["waiting"]["approval_id"] == "appr-abc"
    # A finished run's approval step is history, not a wait.
    done = _board(steps, status="done")
    assert done["waiting"] is None


def test_test_stage_carries_recorded_test_status_only():
    steps = [
        {"kind": "stage", "content": "Stage completed: test — 4 passed",
         "stage": "test", "stage_status": "completed"},
        {"kind": "tool_result", "tool": "run_bash",
         "content": "4 passed, 0 failed"},
    ]
    board = _board(steps, status="done")
    by_id = {s["id"]: s for s in board["stages"]}
    assert by_id["test"]["quality"] == {"test_status": "passed"}
    # No test evidence anywhere -> no quality claim is invented.
    bare = _board([
        {"kind": "stage", "content": "Stage completed: test — no tests run",
         "stage": "test", "stage_status": "completed"},
    ], status="done")
    assert {s["id"]: s for s in bare["stages"]}["test"]["quality"] is None


def test_append_step_stamps_timestamp_and_replay_follows_recorded_order():
    steps: list[dict] = []
    append_step(steps, {"kind": "stage", "content": "Stage started: clarify",
                        "stage": "clarify", "stage_status": "started"})
    append_step(steps, {"kind": "stage", "content": "Stage completed: clarify — ok",
                        "stage": "clarify", "stage_status": "completed"})
    append_step(steps, {"kind": "stage", "content": "Stage started: design",
                        "stage": "design", "stage_status": "started"})
    assert all(s.get("ts") for s in steps)
    assert [s["ts"] for s in steps] == sorted(s["ts"] for s in steps)
    # Replay: the stage sequence across prefixes matches recorded order.
    seen: list[str] = []
    for n in range(1, len(steps) + 1):
        board = _board(steps[:n], status="running")
        done_now = [s["id"] for s in board["stages"]
                    if s["status"] == "done"]
        for stage in done_now:
            if stage not in seen:
                seen.append(stage)
    assert seen == ["clarify"]
    full = _board(steps, status="running")
    assert [s["id"] for s in full["stages"]
            if s["status"] in ("done", "active")] == ["clarify", "design"]
    # Steps recorded before this batch have no ts: replay falls back
    # to index order with null timestamps, never invented times.
    legacy = _board([
        {"kind": "stage", "content": "Stage completed: clarify — ok",
         "stage": "clarify", "stage_status": "completed"},
    ], status="done")
    assert legacy["timeline"][0]["ts"] is None
    assert legacy["replayable"] is True


# ---------------------------------------------------------------------------
# (b) Routing scores are the real ranking (audit log)
# ---------------------------------------------------------------------------

_CATALOG = [
    {"id": "fast-cheap", "input_price_per_token_usd": 0.000001,
     "output_price_per_token_usd": 0.000002,
     "capabilities": {"tools": True, "reasoning": True},
     "context_window": 100000},
    {"id": "slow-pricey", "input_price_per_token_usd": 0.00001,
     "output_price_per_token_usd": 0.00002,
     "capabilities": {"tools": True, "reasoning": True},
     "context_window": 200000},
    {"id": "no-price", "capabilities": {"tools": True},
     "context_window": 50000},
]
_STATS = {
    "fast-cheap": {"avg_duration_ms": 800.0, "runs": 5},
    "slow-pricey": {"avg_duration_ms": 400.0, "runs": 3},
}


def test_select_model_scores_are_the_ranking():
    decision = select_model(
        _CATALOG, _STATS, required_capabilities=("tools", "reasoning"),
        prefer="latency")
    scores = decision["scores"]
    # Rank order: capability matches first, then latency.
    assert [s["model"] for s in scores] == [
        "slow-pricey", "fast-cheap", "no-price"]
    assert decision["model_id"] == scores[0]["model"]
    # Every score is recomputable from the inputs — nothing invented.
    for row in scores:
        candidate = next(c for c in _CATALOG if c["id"] == row["model"])
        assert row["estimated_cost_usd"] == estimate_run_cost_usd(candidate)
        assert row["avg_duration_ms"] == (
            _STATS.get(row["model"]) or {}).get("avg_duration_ms")
        assert row["runs"] == (_STATS.get(row["model"]) or {}).get("runs", 0)
    # Unknown price -> unknown cost, never a made-up rate.
    assert next(s for s in scores
                if s["model"] == "no-price")["estimated_cost_usd"] is None


# ---------------------------------------------------------------------------
# (c) Approval gates: pause / approve / deny / cancel, via a scripted loop
# ---------------------------------------------------------------------------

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


async def _drive_lifecycle(monkeypatch, **kwargs):
    """Run the lifecycle in a background task, collecting steps."""
    import backend.code_agent as ca

    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    collected: list = []

    async def _collect():
        async for step in ca.run_lifecycle_agent(
                "Add a greeting helper", "mock::smoke-test", db=None,
                **kwargs):
            collected.append(step)

    task = asyncio.create_task(_collect())
    return fake, collected, task


async def _wait_for_step(collected, kind, timeout=10.0):
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        for step in collected:
            if step.kind == kind:
                return step
        await asyncio.sleep(0.05)
    raise AssertionError(f"no {kind!r} step arrived; got "
                         f"{[s.kind for s in collected]}")


@pytest.mark.asyncio
async def test_gated_run_pauses_and_approves(monkeypatch):
    import backend.code_agent as ca

    fake, collected, task = await _drive_lifecycle(
        monkeypatch, approval_gates=["build"])
    gate = await _wait_for_step(collected, "approval_needed")
    assert gate.stage == "build"
    assert gate.approval_id.startswith("appr-")
    assert "build" in gate.content
    # The run is genuinely paused: no build stage step has arrived.
    assert not [s for s in collected
                if s.kind == "stage" and s.stage == "build"]
    assert ca.resolve_approval(gate.approval_id, True, owner_id=None) is True
    await asyncio.wait_for(task, timeout=10.0)
    completed = [s.stage for s in collected
                 if s.kind == "stage" and s.stage_status == "completed"]
    from backend.agent_runtime.lifecycle import STAGE_IDS
    assert completed == list(STAGE_IDS)
    assert not [s for s in collected if s.kind in ("denied", "error")]
    # The board derivation over the recorded steps shows the gate wait.
    recorded = []
    from backend.run_history import append_step as _append
    from backend.run_history import step_to_dict as _to_dict
    for step in collected:
        _append(recorded, _to_dict(step))
    board = _board(recorded, status="done")
    assert [s["id"] for s in board["stages"]
            if s["status"] == "done"] == list(STAGE_IDS)


@pytest.mark.asyncio
async def test_gated_run_approve_with_edits_passes_direction(monkeypatch):
    import backend.code_agent as ca

    fake, collected, task = await _drive_lifecycle(
        monkeypatch, approval_gates=["build"])
    gate = await _wait_for_step(collected, "approval_needed")
    edit = "Use the existing greeting helper for the farewell."
    assert ca.resolve_approval(
        gate.approval_id, True, owner_id=None,
        edited_instruction=edit) is True
    await asyncio.wait_for(task, timeout=10.0)
    build_calls = [c for c in fake.calls if "Stage: Build" in c["task"]]
    assert len(build_calls) == 1
    assert edit in build_calls[0]["task"]
    assert "Reviewer direction before the build stage" in build_calls[0]["task"]


@pytest.mark.asyncio
async def test_gated_run_reject_ends_denied(monkeypatch):
    import backend.code_agent as ca

    fake, collected, task = await _drive_lifecycle(
        monkeypatch, approval_gates=["build"])
    gate = await _wait_for_step(collected, "approval_needed")
    assert ca.resolve_approval(
        gate.approval_id, False, reason="not now", owner_id=None) is True
    await asyncio.wait_for(task, timeout=10.0)
    denied = [s for s in collected if s.kind == "denied"]
    assert len(denied) == 1
    assert "build" in denied[0].content
    completed = [s.stage for s in collected
                 if s.kind == "stage" and s.stage_status == "completed"]
    assert completed == ["clarify", "design", "plan"]
    assert not [s for s in collected
                if s.kind == "stage" and s.stage in ("test", "review", "finish")]


# ---------------------------------------------------------------------------
# (d) Gates against the real database: inbox row + cancel while waiting
# ---------------------------------------------------------------------------

def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p11-test.db")
    reset_engine_for_testing()
    engine = get_engine()

    async def _create_all():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app())


async def _setup_db_async(tmp_path, monkeypatch):
    """The same DB setup, awaitable (async tests cannot asyncio.run)."""
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p11-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def _api_client_async(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    await _setup_db_async(tmp_path, monkeypatch)
    return TestClient(create_app())


def _auth_headers(client, username="p11_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _user_id_async(username="p11_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        row = (await db.execute(
            select(User).where(User.username == username))).scalars().first()
        return row.id if row else ""


def _user_id(username="p11_user"):
    return asyncio.run(_user_id_async(username))


def _make_run(client, headers, steps, status="done", **kwargs):
    payload = {"kind": "code-agent", "title": "Lifecycle: Add a greeting helper",
               "model": "mock::smoke-test", "status": status,
               "tokens": 900, "cost_usd": 0.002, "steps": steps}
    payload.update(kwargs)
    r = client.post("/api/runs", headers=headers, json=payload)
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.mark.asyncio
async def test_gate_row_recorded_and_listed_in_inbox(tmp_path, monkeypatch):
    """A gated run's wait is a durable stage-gate row the inbox lists."""
    import backend.code_agent as ca
    from backend.database import AsyncSessionLocal
    from backend.hooks import AgentApproval

    client = await _api_client_async(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    user_id = await _user_id_async()
    run_id = _make_run(client, headers, [], status="running")
    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    collected: list = []

    async def _collect():
        async with AsyncSessionLocal() as db:
            async for step in ca.run_lifecycle_agent(
                    "Add a greeting helper", "mock::smoke-test", db=db,
                    user_id=user_id, run_id=run_id,
                    approval_gates=["build"]):
                collected.append(step)

    task = asyncio.create_task(_collect())
    gate = await _wait_for_step(collected, "approval_needed")
    # The durable row exists while the run waits — same table, same
    # inbox as the tool-call approvals.
    async with AsyncSessionLocal() as db:
        row = await db.get(AgentApproval, gate.approval_id)
        assert row is not None
        assert row.tool == "stage_gate"
        assert row.run_id == run_id
        assert row.status == "pending"
        assert json.loads(row.args_json)["stage"] == "build"
    # The inbox lists it (read-only check; the wake stays in-process
    # so the live gate is resolved on the loop that created it).
    inbox = client.get("/api/approvals/pending", headers=headers).json()
    listed = [a for a in inbox["approvals"] if a["id"] == gate.approval_id]
    assert len(listed) == 1
    assert listed[0]["run_id"] == run_id
    assert ca.resolve_approval(gate.approval_id, True,
                               owner_id=user_id) is True
    await asyncio.wait_for(task, timeout=10.0)
    async with AsyncSessionLocal() as db:
        row = await db.get(AgentApproval, gate.approval_id)
        assert row.status == "approved"
    # The lifecycle passed run_id into its inner turns, so the run's
    # tool approvals would carry the link too (P3-3 gap closed).
    assert all("run_id" in c for c in fake.calls)
    assert all(c["run_id"] == run_id for c in fake.calls)


@pytest.mark.asyncio
async def test_gated_run_cancelled_via_api_ends_cancelled(tmp_path, monkeypatch):
    """Cancelling the run row while it waits at a gate ends the run."""
    import backend.code_agent as ca
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun

    client = await _api_client_async(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    user_id = await _user_id_async()
    run_id = _make_run(client, headers, [], status="running")
    fake = _FakeLoop()
    monkeypatch.setattr(ca, "run_agent", fake)
    collected: list = []

    async def _collect():
        async with AsyncSessionLocal() as db:
            async for step in ca.run_lifecycle_agent(
                    "Add a greeting helper", "mock::smoke-test", db=db,
                    user_id=user_id, run_id=run_id,
                    approval_gates=["build"], gate_poll_interval_s=0.05):
                collected.append(step)

    task = asyncio.create_task(_collect())
    await _wait_for_step(collected, "approval_needed")
    # Cancel via a second session, the way the API cancel endpoint does.
    async with AsyncSessionLocal() as db:
        row = await db.get(AgentRun, run_id)
        row.status = "cancelled"
        await db.commit()
    await asyncio.wait_for(task, timeout=10.0)
    cancelled = [s for s in collected if s.kind == "cancelled"]
    assert len(cancelled) == 1
    assert "build" in cancelled[0].content
    assert not [s for s in collected
                if s.kind == "stage" and s.stage == "build"
                and s.stage_status == "completed"]


# ---------------------------------------------------------------------------
# (e) Board + estimate API endpoints
# ---------------------------------------------------------------------------

def test_board_endpoint_lifecycle_and_loop(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    run_id = _make_run(client, headers, _lifecycle_steps(), status="running")
    board = client.get(f"/api/runs/{run_id}/board", headers=headers)
    assert board.status_code == 200, board.text
    body = board.json()
    assert body["shape"] == "Approval pauses work only"
    assert body["run_id"] == run_id
    assert [s["id"] for s in body["stages"] if s["status"] == "done"] == ["clarify"]
    assert [s["id"] for s in body["stages"] if s["status"] == "active"] == ["design"]
    assert body["band"]["tokens"] == 900
    assert body["replayable"] is False  # still running
    loop_id = _make_run(client, headers, [
        {"kind": "thought", "content": "hmm"},
        {"kind": "tool_call", "tool": "read_file", "content": "read"},
        {"kind": "answer", "content": "done"},
    ], status="done")
    loop = client.get(f"/api/runs/{loop_id}/board", headers=headers).json()
    assert loop["shape"] == "loop"
    assert [s["status"] for s in loop["stages"]] == ["done"] * 3
    assert loop["replayable"] is True


def test_board_endpoint_waiting_gate_from_row(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    run_id = _make_run(client, headers, [
        {"kind": "stage", "content": "Stage completed: plan — tasks listed",
         "stage": "plan", "stage_status": "completed"},
        {"kind": "approval_needed", "content": "Approval gate before the build stage",
         "tool": "stage_gate", "approval_id": "appr-gate1",
         "stage": "build", "stage_status": "waiting"},
    ], status="running")

    async def _insert_gate():
        from backend.database import AsyncSessionLocal
        from backend.hooks import AgentApproval

        async with AsyncSessionLocal() as db:
            db.add(AgentApproval(
                id="appr-gate1", run_id=run_id, tool="stage_gate",
                args_json=json.dumps({
                    "stage": "build",
                    "reason": "Approval gate before the Build stage",
                    "previous_output": "tasks listed"}),
                status="pending"))
            await db.commit()

    asyncio.run(_insert_gate())
    board = client.get(f"/api/runs/{run_id}/board", headers=headers).json()
    assert board["waiting"] is not None
    assert board["waiting"]["approval_id"] == "appr-gate1"
    assert board["waiting"]["stage"] == "build"
    assert "Build" in board["waiting"]["reason"]
    assert board["waiting"]["detail"] == "tasks listed"


def test_board_endpoint_404s(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    assert client.get("/api/runs/run-nope/board", headers=headers).status_code == 404
    # A well-formed id that is not the caller's run -> 404 (the
    # ownership branch shares this line with not-found; a second
    # account cannot be registered in this single-user app, so the
    # cross-user case is the same 404 by construction).
    assert client.get("/api/runs/run-otheruser01/board",
                      headers=headers).status_code == 404


def test_estimate_returns_real_routing_scores(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    payload = {"candidates": [
        {"id": "fast-cheap", "input_price_per_token_usd": 0.000001,
         "output_price_per_token_usd": 0.000002,
         "capabilities": {"tools": True, "reasoning": True}},
        {"id": "slow-pricey", "input_price_per_token_usd": 0.00001,
         "output_price_per_token_usd": 0.00002,
         "capabilities": {"tools": True, "reasoning": True}},
    ], "max_cost_usd": 0.01}
    r = client.post("/api/runs/estimate", headers=headers, json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    expected = select_model(
        [dict(c) for c in payload["candidates"]], {},
        max_cost_usd=0.01)
    # The endpoint's audit log IS the routing selection's scores.
    assert body["scores"] == expected["scores"]
    assert body["model_id"] == expected["model_id"]
    assert body["estimated_cost_usd"] == expected["estimated_cost_usd"]
    # Non-vacuity: changing a price changes the choice. Repricing
    # fast-cheap to $2.00/run (over the $0.05 cap) leaves slow-pricey
    # ($0.02/run) as the winner.
    payload["candidates"][0]["input_price_per_token_usd"] = 0.001
    payload["candidates"][0]["output_price_per_token_usd"] = 0.002
    payload["max_cost_usd"] = 0.05
    again = client.post("/api/runs/estimate", headers=headers,
                        json=payload).json()
    assert again["model_id"] == "slow-pricey"
    assert again["estimated_cost_usd"] != body["estimated_cost_usd"]


def test_estimate_refuses_over_cap_and_unknown_price_is_null(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    r = client.post("/api/runs/estimate", headers=headers, json={
        "candidates": [
            {"id": "pricey", "input_price_per_token_usd": 0.01,
             "output_price_per_token_usd": 0.01}],
        "max_cost_usd": 0.0001})
    assert r.status_code == 200, r.text
    assert r.json()["refused"] is True
    assert r.json()["model_id"] is None
    r = client.post("/api/runs/estimate", headers=headers, json={
        "candidates": [{"id": "no-price"}]})
    assert r.status_code == 200, r.text
    assert r.json()["model_id"] == "no-price"
    assert r.json()["estimated_cost_usd"] is None
    assert r.json()["scores"][0]["estimated_cost_usd"] is None


def test_decide_with_edited_instruction(tmp_path, monkeypatch):
    from backend.run_board import EDITED_PREFIX

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    run_id = _make_run(client, headers, [], status="running")

    async def _insert():
        from backend.database import AsyncSessionLocal
        from backend.hooks import AgentApproval

        async with AsyncSessionLocal() as db:
            db.add(AgentApproval(
                id="appr-edit1", run_id=run_id, tool="stage_gate",
                args_json=json.dumps({"stage": "build", "reason": "gate",
                                      "previous_output": ""}),
                status="pending"))
            await db.commit()

    asyncio.run(_insert())
    r = client.post("/api/approvals/appr-edit1/decide", headers=headers,
                    json={"approved": True,
                          "edited_instruction": "Use the existing helper."})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved"

    async def _read():
        from backend.database import AsyncSessionLocal
        from backend.hooks import AgentApproval

        async with AsyncSessionLocal() as db:
            row = await db.get(AgentApproval, "appr-edit1")
            return row.status, row.reason

    status, reason = asyncio.run(_read())
    assert status == "approved"
    assert reason.startswith(EDITED_PREFIX)
    assert "Use the existing helper." in reason
    # Decisions apply once.
    again = client.post("/api/approvals/appr-edit1/decide", headers=headers,
                        json={"approved": False})
    assert again.status_code == 409


def test_code_agent_run_gate_validation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    base = {"task": "Add a greeting helper", "model": "mock::smoke-test"}
    # Gates without a lifecycle run: 422, not silently accepted.
    r = client.post("/api/code-agent/run", headers=headers, json={
        **base, "approval_gates": ["build"]})
    assert r.status_code == 422, r.text
    assert "Approval pauses work only" in r.text
    # An unknown stage name: 422.
    r = client.post("/api/code-agent/run", headers=headers, json={
        **base, "Approval pauses work only": True, "approval_gates": ["nope"]})
    assert r.status_code == 422, r.text
    # P51B59-B plain words: no echo of the bad stage name.
    assert "Approval pauses work only" in r.text


def test_finish_run_denied_status(tmp_path, monkeypatch):
    """A gate-denied run closes with durable status "denied"."""
    from backend.run_history import RunOutcome, begin_run, finish_run

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    user_id = _user_id()
    run_id = asyncio.run(begin_run(
        user_id=user_id, kind="code-agent", title="Lifecycle: gated",
        model="mock::smoke-test"))
    assert run_id
    asyncio.run(finish_run(
        run_id=run_id, user_id=user_id,
        outcome=RunOutcome(status="denied", error="denied by user",
                           steps=[{"kind": "denied",
                                   "content": "Run stopped at the build gate"}])))
    got = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert got["status"] == "denied"
    assert got["steps"][0]["kind"] == "denied"
