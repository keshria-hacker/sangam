"""P3-31 tests: team mailbox + kanban board + live per-agent monitor.

Non-vacuity throughout:
* a message posted to agent B's inbox is visible to B and NOT to agent A
  (inbox + unread count + outbox all checked, plus a second account
  sees nothing of the first account's mailbox);
* moving a card doing -> done changes the underlying task row and a
  second read shows it; illegal moves (blocked -> done, done -> blocked,
  done on a still-running linked run) are refused with a reason;
* the monitor row shows REAL tokens from a real run (a crew worker whose
  fake runner reported 60 tokens — the row reads 60, and the context %
  moves with the token count, 60 -> 6.0% at a 1000-token window, not a
  fixture constant);
* restart actually creates a NEW run row (new id, old row untouched,
  worker reruns counter incremented, previous result kept).

Also verifies D-P331-1: the guardrails slice (per-agent overall word limits,
circuit breaker, permission inbox) is already built by P3-3 — these
tests assert its behaviour exists and is NOT re-implemented here.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.team_mailbox import (  # noqa: E402
    _context_pct,
    monitor_rows_for_crew,
    restart_crew_worker,
)

MOCK_MODEL = "mock::smoke-test"
TEAM = "research"  # researcher + fact-checker + coordinator


# ---------------------------------------------------------------------------
# Setup helpers (P3-16 pattern)
# ---------------------------------------------------------------------------

def _setup_db(tmp_path, monkeypatch):
    import backend.crew  # noqa: F401 — register crew_runs
    import backend.models  # noqa: F401 — register users / agent_runs
    import backend.run_guardrails  # noqa: F401 — register run_budgets
    import backend.team_mailbox  # noqa: F401 — register team_* tables
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p31-test.db")
    reset_engine_for_testing()
    engine = get_engine()

    async def _create_all():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return ws


async def _setup_db_async(tmp_path, monkeypatch):
    import backend.crew  # noqa: F401 — register crew_runs
    import backend.models  # noqa: F401 — register users / agent_runs
    import backend.run_guardrails  # noqa: F401 — register run_budgets
    import backend.team_mailbox  # noqa: F401 — register team_* tables
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", ws)
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p31-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return ws


def _api_client(tmp_path, monkeypatch):
    from backend.main import create_app
    from fastapi.testclient import TestClient

    ws = _setup_db(tmp_path, monkeypatch)
    return TestClient(create_app()), ws


def _auth_headers(client, username="p31_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _second_user_headers_async(client, username="p31_other"):
    """A second account's headers. Registration is single-account
    (the first register closes it), so the row is created directly
    with a real password hash and the login endpoint issues the token."""
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    salt = secrets.token_hex(16)
    async with AsyncSessionLocal() as db:
        db.add(User(username=username, password_salt=salt,
                    password_hash=_hash_password("StrongPass123!", salt)))
        await db.commit()
    r = client.post("/api/auth/login", json={
        "username": username, "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _user_id_async(username="p31_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        row = (await db.execute(
            select(User).where(User.username == username))).scalars().first()
        return row.id if row else ""


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   capture_output=True, text=True)


def _make_repo(ws: Path, name: str = "demo-repo") -> Path:
    repo = ws / name
    repo.mkdir(parents=True)
    _git("init", "-q", cwd=repo)
    _git("config", "user.email", "p31-test@example.com", cwd=repo)
    _git("config", "user.name", "P31 Test", cwd=repo)
    (repo / "greet.py").write_text(
        "def greet(name):\n    return f'Hello {name}'\n", encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-qm", "initial", cwd=repo)
    return repo


def _fake_runner_factory(tokens_per_worker=60, seen=None):
    async def _runner(*, subtask, worktree_path, worktree_rel, branch,
                      model_id, db, user_id, run_id, max_tokens, **kw):
        if seen is not None:
            seen.append({"subtask": subtask, "model_id": model_id})
        marker = Path(worktree_path) / "result.md"
        marker.write_text(f"# {subtask}\n", encoding="utf-8")
        return {"result": f"did: {subtask}", "steps": [],
                "tokens": tokens_per_worker, "cost_usd": 0.001,
                "error": None}

    return _runner


async def _fake_completer(model_id, messages, db, user_id=None):
    return "Merged: both workers done."


# ---------------------------------------------------------------------------
# (a) D-P331-1 — guardrails slice is already built by P3-3 (verify, don't rebuild)
# ---------------------------------------------------------------------------

def test_guardrails_slice_already_built_by_p3_3():
    """The survey sketch's slice (1) exists in run_guardrails — P3-31
    must not rebuild it. Token caps, loop/error-storm breaker, spend
    ceiling, and the durable permission inbox are all present."""
    from backend.hooks import AgentApproval, record_approval_row
    from backend.run_guardrails import (
        CircuitBreaker,
        RunBudget,
        check_budget,
        tightest_token_cap,
    )

    # Circuit breaker: 5 identical tool calls trip the loop detector.
    breaker = CircuitBreaker(max_tokens=100, max_cost_usd=1.0)
    for _ in range(4):
        assert breaker.record_tool_call("search", {"q": "x"}) is None
    assert "kept repeating the same step" in (breaker.record_tool_call("search", {"q": "x"}) or "")
    # Error storm trips at 5 consecutive errors; a success resets it.
    breaker2 = CircuitBreaker()
    for _ in range(4):
        assert breaker2.record_error() is None
    assert "stopped after 5 failures in a row" in (breaker2.record_error() or "")
    breaker2.record_success()
    assert breaker2.record_error() is None
    # Token / spend ceilings trip; unknown cost never trips on cost.
    assert breaker.check_budgets(99, None) is None
    assert "word limit" in (breaker.check_budgets(100, None) or "")
    assert "spending limit" in (breaker.check_budgets(10, 1.5) or "")
    assert breaker.check_budgets(10, None) is None
    # The budget table + helpers and the permission-inbox row exist.
    assert RunBudget.__tablename__ == "run_budgets"
    assert callable(check_budget) and callable(tightest_token_cap)
    assert AgentApproval.__tablename__ == "agent_approvals"
    assert callable(record_approval_row)


@pytest.mark.asyncio
async def test_guardrails_budget_refuses_over_cap(tmp_path, monkeypatch):
    """Non-vacuity for the P3-3 budget: a spent global budget refuses
    the next check — the cap is enforced, not just declared."""
    await _setup_db_async(tmp_path, monkeypatch)
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from backend.run_guardrails import check_budget, record_run_spend

    async with AsyncSessionLocal() as db:
        user = User(username="p31_guard", password_salt="s",
                    password_hash="h")
        db.add(user)
        await db.commit()
        uid = user.id
    from backend.run_guardrails import RunBudget
    async with AsyncSessionLocal() as db:
        db.add(RunBudget(id="bud-p31", user_id=uid, scope="global",
                         scope_id="", token_cap=10, cost_cap_usd=0.0,
                         spent_tokens=0, spent_cost_usd=0.0))
        await db.commit()
    await record_run_spend(uid, "global", None, 10, 0.0)
    async with AsyncSessionLocal() as db:
        verdict = await check_budget(db, uid, "global", None)
    assert verdict.allowed is False
    assert "overall word limit" in verdict.reason


# ---------------------------------------------------------------------------
# (b) Mailbox — inbox/outbox semantics, owner-scoped, per-agent visibility
# ---------------------------------------------------------------------------

def test_mailbox_inbox_visible_to_recipient_only(tmp_path, monkeypatch):
    client, _ws = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    # Researcher posts to the fact-checker, linked to no run.
    r = client.post(f"/api/teams/{TEAM}/mailbox/messages", headers=h, json={
        "sender_agent": "researcher", "recipient_agent": "fact-checker",
        "subject": "Verify this claim", "body": "The claim needs a source."})
    assert r.status_code == 201, r.text
    msg = r.json()
    assert msg["status"] == "unread"
    # Fact-checker's inbox: the message + unread count 1.
    inbox = client.get(f"/api/teams/{TEAM}/mailbox/inbox",
                       params={"agent_id": "fact-checker"}, headers=h).json()
    assert inbox["unread_count"] == 1
    assert [m["id"] for m in inbox["messages"]] == [msg["id"]]
    assert inbox["messages"][0]["subject"] == "Verify this claim"
    # Researcher's inbox: NOT visible. Researcher's outbox: visible.
    inbox_a = client.get(f"/api/teams/{TEAM}/mailbox/inbox",
                         params={"agent_id": "researcher"}, headers=h).json()
    assert inbox_a["unread_count"] == 0
    assert inbox_a["messages"] == []
    outbox = client.get(f"/api/teams/{TEAM}/mailbox/outbox",
                        params={"agent_id": "researcher"}, headers=h).json()
    assert [m["id"] for m in outbox["messages"]] == [msg["id"]]
    # Mark read (recipient only): unread drops to 0, status flips.
    r = client.post(
        f"/api/teams/{TEAM}/mailbox/messages/{msg['id']}/read",
        params={"agent_id": "fact-checker"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "read"
    inbox = client.get(f"/api/teams/{TEAM}/mailbox/inbox",
                       params={"agent_id": "fact-checker"}, headers=h).json()
    assert inbox["unread_count"] == 0
    # The sender cannot mark the recipient's message read.
    r = client.post(
        f"/api/teams/{TEAM}/mailbox/messages/{msg['id']}/read",
        params={"agent_id": "researcher"}, headers=h)
    assert r.status_code == 404, r.text


def test_mailbox_owner_scoped_and_validated(tmp_path, monkeypatch):
    client, _ws = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    client.post(f"/api/teams/{TEAM}/mailbox/messages", headers=h, json={
        "sender_agent": "researcher", "recipient_agent": "fact-checker",
        "subject": "s", "body": "b"})
    # Unknown agent, self-message, empty body, unknown team: all refused.
    # (Checked before the second login: logging the second account in
    # swaps the TestClient's session cookie, and the first account's
    # CSRF header would then be rejected with 403.)
    for payload, team in [
            ({"sender_agent": "ghost", "recipient_agent": "fact-checker",
              "subject": "s", "body": "b"}, TEAM),
            ({"sender_agent": "researcher", "recipient_agent": "researcher",
              "subject": "s", "body": "b"}, TEAM),
            ({"sender_agent": "researcher", "recipient_agent": "fact-checker",
              "subject": "s", "body": "  "}, TEAM),
            ({"sender_agent": "researcher", "recipient_agent": "fact-checker",
              "subject": "s", "body": "b"}, "no-such-team")]:
        r = client.post(f"/api/teams/{team}/mailbox/messages",
                        headers=h, json=payload)
        assert r.status_code in (404, 422), (payload, r.status_code, r.text)
    # A second account sees nothing of the first account's mailbox.
    h2 = asyncio.run(_second_user_headers_async(client))
    inbox = client.get(f"/api/teams/{TEAM}/mailbox/inbox",
                       params={"agent_id": "fact-checker"}, headers=h2).json()
    assert inbox["messages"] == [] and inbox["unread_count"] == 0


def test_mailbox_message_links_to_run(tmp_path, monkeypatch):
    client, _ws = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    run = client.post("/api/runs", headers=h, json={
        "kind": "team", "title": "Research run", "model": MOCK_MODEL,
        "status": "done", "tokens": 42}).json()
    r = client.post(f"/api/teams/{TEAM}/mailbox/messages", headers=h, json={
        "sender_agent": "coordinator", "recipient_agent": "researcher",
        "subject": "Run finished", "body": "See the run.",
        "run_id": run["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["run_id"] == run["id"]
    # A run belonging to nobody / another account cannot be linked.
    r = client.post(f"/api/teams/{TEAM}/mailbox/messages", headers=h, json={
        "sender_agent": "coordinator", "recipient_agent": "researcher",
        "subject": "x", "body": "y", "run_id": "run-doesnotexist"})
    assert r.status_code == 404, r.text


# ---------------------------------------------------------------------------
# (c) Kanban board — moves update the underlying task row
# ---------------------------------------------------------------------------

def test_board_move_changes_underlying_state(tmp_path, monkeypatch):
    client, _ws = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post(f"/api/teams/{TEAM}/board/tasks", headers=h, json={
        "title": "Draft the brief", "owner_agent": "researcher"})
    assert r.status_code == 201, r.text
    task = r.json()
    assert task["column"] == "todo"

    def _column(task_id):
        board = client.get(f"/api/teams/{TEAM}/board", headers=h).json()
        for col in board["columns"]:
            for card in col["cards"]:
                if card["id"] == task_id:
                    return col["id"]
        return None

    assert _column(task["id"]) == "todo"
    # Move doing -> done: the second read shows the new column.
    r = client.post(f"/api/teams/{TEAM}/board/tasks/{task['id']}/move",
                    headers=h, json={"column": "doing"})
    assert r.status_code == 200 and r.json()["column"] == "doing", r.text
    assert _column(task["id"]) == "doing"
    r = client.post(f"/api/teams/{TEAM}/board/tasks/{task['id']}/move",
                    headers=h, json={"column": "done"})
    assert r.status_code == 200 and r.json()["column"] == "done", r.text
    assert _column(task["id"]) == "done"
    # Illegal moves are refused, with a reason, and change nothing.
    r = client.post(f"/api/teams/{TEAM}/board/tasks/{task['id']}/move",
                    headers=h, json={"column": "blocked"})
    assert r.status_code == 422 and "Cannot move" in r.text, r.text
    assert _column(task["id"]) == "done"
    # Blocked -> done is refused too (unblock first).
    r = client.post(f"/api/teams/{TEAM}/board/tasks", headers=h, json={
        "title": "Blocked work", "owner_agent": "fact-checker",
        "column": "blocked"})
    blocked = r.json()
    r = client.post(f"/api/teams/{TEAM}/board/tasks/{blocked['id']}/move",
                    headers=h, json={"column": "done"})
    assert r.status_code == 422, r.text
    assert _column(blocked["id"]) == "blocked"
    # Unknown owner / column / team refused.
    r = client.post(f"/api/teams/{TEAM}/board/tasks", headers=h, json={
        "title": "x", "owner_agent": "ghost"})
    assert r.status_code == 422, r.text


def test_board_run_linked_card_cannot_finish_early(tmp_path, monkeypatch):
    client, _ws = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    run = client.post("/api/runs", headers=h, json={
        "kind": "team", "title": "Still running", "model": MOCK_MODEL,
        "status": "running", "tokens": 0}).json()
    r = client.post(f"/api/teams/{TEAM}/board/tasks", headers=h, json={
        "title": "Linked work", "owner_agent": "researcher",
        "column": "doing", "run_id": run["id"]})
    assert r.status_code == 201, r.text
    task = r.json()
    # The run is still running: done is refused (409, with the reason).
    r = client.post(f"/api/teams/{TEAM}/board/tasks/{task['id']}/move",
                    headers=h, json={"column": "done"})
    assert r.status_code == 409 and "still running" in r.text, r.text
    # Flip the run to done directly, then done succeeds — and going
    # back to doing is refused (the run already finished).
    asyncio.run(_set_run_status(run["id"], "done"))
    r = client.post(f"/api/teams/{TEAM}/board/tasks/{task['id']}/move",
                    headers=h, json={"column": "done"})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/teams/{TEAM}/board/tasks/{task['id']}/move",
                    headers=h, json={"column": "doing"})
    assert r.status_code == 409 and "already finished" in r.text, r.text


async def _set_run_status(run_id: str, status: str) -> None:
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun

    async with AsyncSessionLocal() as db:
        row = await db.get(AgentRun, run_id)
        row.status = status
        await db.commit()


# ---------------------------------------------------------------------------
# (d) Monitor — real tokens, context %, switch-model, restart
# ---------------------------------------------------------------------------

def test_context_pct_moves_with_tokens_not_a_constant():
    assert _context_pct(60, 1000) == 6.0
    assert _context_pct(120, 1000) == 12.0
    assert _context_pct(60, None) is None
    assert _context_pct(None, 1000) is None
    assert _context_pct(2000, 1000) == 100.0  # capped, never over 100


def test_team_monitor_rows_and_switch_model(tmp_path, monkeypatch):
    client, _ws = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    mon = client.get(f"/api/teams/{TEAM}/monitor", headers=h).json()
    by_id = {a["agent_id"]: a for a in mon["agents"]}
    assert set(by_id) == {"researcher", "fact-checker", "coordinator"}
    # No run recorded yet: idle, no tokens, model is the default.
    assert by_id["researcher"]["state"] == "idle"
    assert by_id["researcher"]["tokens"] is None
    assert by_id["researcher"]["context_pct"] is None
    # Switch to an unknown model is refused; to the mock model sticks.
    r = client.post(f"/api/teams/{TEAM}/monitor/researcher/switch-model",
                    headers=h, json={"model": "nope::ghost"})
    assert r.status_code == 422, r.text
    r = client.post(f"/api/teams/{TEAM}/monitor/researcher/switch-model",
                    headers=h, json={"model": MOCK_MODEL})
    assert r.status_code == 200, r.text
    mon = client.get(f"/api/teams/{TEAM}/monitor", headers=h).json()
    by_id = {a["agent_id"]: a for a in mon["agents"]}
    assert by_id["researcher"]["model"] == MOCK_MODEL


def test_team_monitor_restart_creates_new_run_row(tmp_path, monkeypatch):
    client, _ws = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post(f"/api/teams/{TEAM}/monitor/researcher/restart",
                    headers=h, json={"task": "Say hello in one short line.",
                                     "model": MOCK_MODEL})
    assert r.status_code == 200, r.text
    first = r.json()
    assert first["status"] == "done", first
    assert first["output"], first  # a real mock completion, not empty
    assert first["run_id"].startswith("run-")
    # The monitor now shows that run for the researcher...
    mon = client.get(f"/api/teams/{TEAM}/monitor", headers=h).json()
    by_id = {a["agent_id"]: a for a in mon["agents"]}
    assert by_id["researcher"]["run_id"] == first["run_id"]
    assert by_id["researcher"]["state"] == "done"
    # ...and a second restart creates a DIFFERENT new run row.
    r = client.post(f"/api/teams/{TEAM}/monitor/researcher/restart",
                    headers=h, json={"task": "Say hello in one short line.",
                                     "model": MOCK_MODEL})
    assert r.status_code == 200, r.text
    second = r.json()
    assert second["run_id"] != first["run_id"]
    run = client.get(f"/api/runs/{second['run_id']}", headers=h).json()
    assert run["status"] == "done" and run["model"] == MOCK_MODEL
    # The coordinator cannot be restarted standalone (it synthesizes).
    r = client.post(f"/api/teams/{TEAM}/monitor/coordinator/restart",
                    headers=h, json={"task": "x", "model": MOCK_MODEL})
    assert r.status_code == 409, r.text


@pytest.mark.asyncio
async def test_crew_monitor_shows_real_worker_tokens(tmp_path, monkeypatch):
    """Crew monitor: the row's tokens come from the worker's real
    AgentRun row (fake runner reported 60) and the context % follows
    the catalog window (60/1000 = 6.0%)."""
    ws = await _setup_db_async(tmp_path, monkeypatch)
    repo = _make_repo(ws)
    uid = await _make_user_async()
    from backend.crew import run_crew
    from backend.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        crew = await run_crew(
            user_id=uid, task="Add a farewell helper", repo=str(repo),
            subtasks=["Write the farewell helper",
                      "Add a test for the farewell helper"],
            model_id=MOCK_MODEL, db=db, keep_worktrees=True,
            worker_runner=_fake_runner_factory(tokens_per_worker=60),
            completer=_fake_completer)
    assert crew["status"] == "done"
    workers = crew["workers"]
    assert [w["tokens"] for w in workers] == [60, 60]
    assert [w["status"] for w in workers] == ["done", "done"]

    # Patch the model catalog so the mock model has a known window.
    import backend.llm as llm_mod
    from backend.providers.base import ModelInfo

    async def _fake_list_models(db, *, incomplete=None, user_id=None):
        return [ModelInfo(id=MOCK_MODEL, name="Mock", provider_id="mock",
                          provider_label="Mock", context_window=1000)]

    monkeypatch.setattr(llm_mod, "list_models", _fake_list_models)
    async with AsyncSessionLocal() as db:
        mon = await monitor_rows_for_crew(db, user_id=uid, crew_id=crew["id"])
    by_id = {a["agent_id"]: a for a in mon["agents"]}
    w1 = by_id[workers[0]["id"]]
    assert w1["tokens"] == 60  # real, from the worker's AgentRun row
    assert w1["context_pct"] == 6.0
    assert w1["context_window"] == 1000
    assert w1["state"] == "done"
    assert w1["model"] == MOCK_MODEL
    assert by_id["coordinator"]["state"] == "done"


async def _make_user_async(username: str = "p31_user") -> str:
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async with AsyncSessionLocal() as db:
        user = User(username=username, password_salt="test-salt",
                    password_hash="test-hash")
        db.add(user)
        await db.commit()
        return user.id


@pytest.mark.asyncio
async def test_crew_restart_creates_new_run_row(tmp_path, monkeypatch):
    """Crew restart (P3-16 rerun seam): a new AgentRun row appears,
    the old run id is replaced on the worker, reruns increments, and
    the previous result is kept — not overwritten."""
    ws = await _setup_db_async(tmp_path, monkeypatch)
    repo = _make_repo(ws)
    uid = await _make_user_async()
    from backend.crew import run_crew
    from backend.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        crew = await run_crew(
            user_id=uid, task="Add a farewell helper", repo=str(repo),
            subtasks=["Write the farewell helper"],
            model_id=MOCK_MODEL, db=db, keep_worktrees=True,
            worker_runner=_fake_runner_factory(tokens_per_worker=60),
            completer=_fake_completer)
    worker = crew["workers"][0]
    old_run_id = worker["run_id"]
    assert old_run_id

    async with AsyncSessionLocal() as db:
        out = await restart_crew_worker(
            db, user_id=uid, crew_id=crew["id"], worker_id=worker["id"],
            model=MOCK_MODEL,
            worker_runner=_fake_runner_factory(tokens_per_worker=45),
            completer=_fake_completer)
    assert out["run_id"] != old_run_id
    assert out["old_run_id"] == old_run_id
    assert out["reruns"] == 1
    assert out["status"] == "done"
    # The worker record kept the previous result and the new run row exists.
    from backend.crew import load_crew_for_user
    fresh = await load_crew_for_user(crew["id"], uid)
    w = fresh.workers()[0]
    assert w["run_id"] == out["run_id"]
    assert w["previous_results"] == ["did: Write the farewell helper"]
    assert w["tokens"] == 45
    from backend.models import AgentRun
    async with AsyncSessionLocal() as db:
        new_row = await db.get(AgentRun, out["run_id"])
        old_row = await db.get(AgentRun, old_run_id)
    assert new_row is not None and new_row.status == "done"
    assert new_row.tokens == 45
    assert old_row is not None and old_row.status == "done"


def test_crew_monitor_api_and_restart_via_mock(tmp_path, monkeypatch):
    """End to end through the API with the REAL mock loop: a crew run
    lands, its monitor rows carry the workers' real run rows, and a
    restart creates a new run row."""
    client, ws = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    _make_repo(ws)
    payload = {"task": "Add a farewell helper", "repo": "demo-repo",
               "subtasks": ["Write the farewell helper"],
               "model": MOCK_MODEL, "keep_worktrees": True}
    r = client.post("/api/crew/runs", headers=h, json=payload)
    assert r.status_code == 201, r.text
    crew = r.json()
    assert crew["status"] == "done"
    worker = crew["workers"][0]
    mon = client.get(f"/api/crew/runs/{crew['id']}/monitor", headers=h).json()
    by_id = {a["agent_id"]: a for a in mon["agents"]}
    assert worker["id"] in by_id
    row = by_id[worker["id"]]
    assert row["run_id"] == worker["run_id"]
    assert row["state"] == "done"
    assert isinstance(row["tokens"], int)  # real recorded tokens, >= 0
    assert row["tokens"] >= 0
    # Restart through the API (real mock runner in the kept worktree).
    r = client.post(
        f"/api/crew/runs/{crew['id']}/monitor/{worker['id']}/restart",
        headers=h, json={"model": MOCK_MODEL})
    assert r.status_code == 200, r.text
    restarted = r.json()
    assert restarted["run_id"] != worker["run_id"]
    assert restarted["status"] == "done"
    mon = client.get(f"/api/crew/runs/{crew['id']}/monitor", headers=h).json()
    by_id = {a["agent_id"]: a for a in mon["agents"]}
    assert by_id[worker["id"]]["run_id"] == restarted["run_id"]
    assert by_id[worker["id"]]["reruns"] == 1
