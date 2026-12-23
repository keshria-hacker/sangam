"""P48-DELEGATE (REQ-C build order #2): agents delegable from
chat/voice as a first-class flow.

Four tools (list_agents / delegate_to_agent / get_delegation /
cancel_delegation) over the existing HTTP delegate path — same
registry chat and voice share, approval on spend, exactly-once
with a key, budget reserve (local/free never cap-refused),
visible run record, result returned or told on completion,
cancel stops the real work. Mock model only — no live claim.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

NEW_READ = {"list_agents", "get_delegation"}
NEW_WRITE = {"delegate_to_agent", "cancel_delegation"}
LOCAL_MODEL = "ollama::qwen2.5:0.5b"


def _api_client(tmp_path, monkeypatch, db_name="p48del.db"):
    import backend.models  # noqa: F401
    import backend.telling_models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        async def _seed():
            from backend.auth import _hash_password
            from backend.database import AsyncSessionLocal
            from backend.models import User

            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt="00",
                            password_hash=_hash_password(
                                "StrongPass123!", "00")))
                await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _owner_id(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def _lookup():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            return user.id

    return asyncio.run(_lookup())


def _run_as(owner_id, coro):
    from backend.auth import tool_owner_id

    async def _wrap():
        token = tool_owner_id.set(owner_id)
        try:
            return await coro
        finally:
            tool_owner_id.reset(token)

    return asyncio.run(_wrap())


def _setup(tmp_path, monkeypatch, db_name, username="p48_user"):
    client = _api_client(tmp_path, monkeypatch, db_name)
    headers = _auth(client, username)
    return client, headers, _owner_id(username)


def _make_agent(client, headers, name="Researcher", **kw):
    body = {"name": name, "description": "Researches topics deeply",
            "model_id": LOCAL_MODEL, **kw}
    resp = client.post("/api/agents", headers=headers, json=body)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _fake_agent(monkeypatch, *, answer="Done: the answer is 42.",
                delay=0.0, error=None, calls=None):
    """Replace the loop the delegated runner drives (mock model)."""
    from backend.api_routes import agents_routes
    from backend.code_agent import AgentStep

    async def _run(task, model_id, db, user_id=None, tool_names=None,  # noqa: PLR0917 — mirrors run_agent
                   max_iterations=8, **kwargs):
        from backend.auth import delegation_depth, tool_owner_id

        if calls is not None:
            calls.append({
                "task": task, "model": model_id, "user_id": user_id,
                "depth": delegation_depth.get(),
                "owner": tool_owner_id.get(),
                "max_cost_usd": kwargs.get("max_cost_usd"),
                "tools": list(tool_names or []),
            })
        if delay:
            await asyncio.sleep(delay)
        if error:
            yield AgentStep(kind="error", content=error)
            return
        if kwargs.get("on_usage_detail"):
            kwargs["on_usage_detail"](
                {"total_tokens": 120, "cost_usd": 0.0})
        yield AgentStep(kind="answer", content=answer)

    monkeypatch.setattr(agents_routes, "run_agent", _run)
    return calls


def _rows(model, **where):
    from backend.database import AsyncSessionLocal
    from sqlalchemy import select

    async def _q():
        async with AsyncSessionLocal() as db:
            stmt = select(model)
            for key, value in where.items():
                stmt = stmt.where(getattr(model, key) == value)
            return list((await db.execute(stmt)).scalars().all())

    return asyncio.run(_q())


# ---------------------------------------------------------------------------
# Registration / tiers / gates / manifest / voice parity
# ---------------------------------------------------------------------------

def test_registration_tiers_gates_voice_manifest():
    from backend.capability_manifest import TOOL_SURFACE
    from backend.capability_orchestration import BUILTIN_TOOL_NAMES
    from backend.code_agent import CHAT_AGENT_TOOLS
    from backend.permission_policy import (
        DEFAULT_APPROVAL_TOOLS,
        PERMISSION_MATRIX,
    )
    from backend.providers import CHAT_APPROVAL_TOOLS
    from backend.tools import builtin  # noqa: F401 — registers tools
    from backend.tools.registry import registry
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS
    from backend.tools.undo import UNDO_SPECS, undo_descriptor
    from backend.voice.session import is_sensitive_tool

    names = set(registry.list_all())
    assert names >= NEW_READ | NEW_WRITE
    assert len(names) == 94  # 78 + P48 delegate x4 + undo x2 + night x2 + P50-JARVIS x4 + P51-JARVIS x4
    assert frozenset(names) == BUILTIN_TOOL_NAMES
    assert set(PERMISSION_MATRIX) == names
    assert set(TOOL_RESULT_SCHEMAS) == names
    assert set(TOOL_SURFACE) == names
    assert set(CHAT_AGENT_TOOLS) >= NEW_READ | NEW_WRITE
    for tool in NEW_READ:
        assert PERMISSION_MATRIX[tool] == "allow", tool
        assert registry.get(tool).read_only is True, tool
    for tool in NEW_WRITE:
        assert PERMISSION_MATRIX[tool] == "ask", tool
        assert tool in DEFAULT_APPROVAL_TOOLS, tool
        assert registry.get(tool).read_only is False, tool
        assert registry.get(tool).requires_confirmation is True, tool
        assert tool in UNDO_SPECS, tool
    # Spend gates in chat + voice (tap Allow, never voice-only);
    # stopping never waits for approval.
    assert "delegate_to_agent" in CHAT_APPROVAL_TOOLS
    assert is_sensitive_tool("delegate_to_agent") is True
    assert "cancel_delegation" not in CHAT_APPROVAL_TOOLS
    assert is_sensitive_tool("cancel_delegation") is False
    assert TOOL_SURFACE["delegate_to_agent"] == "work.agents"
    assert TOOL_SURFACE["get_delegation"] == "work.activity"
    # Undo on a delegation stops the run (real cancel route).
    descriptor = undo_descriptor(
        "delegate_to_agent",
        {"ok": True, "delegation": {"id": "run-abc"}})
    assert descriptor["kind"] == "restore"
    assert descriptor["path"] == "/runs/run-abc/cancel"
    assert descriptor["method"] == "POST"


def test_pre_routing_signals():
    from backend.capability_orchestration import detect_capability_signals

    cases = [
        ("Delegate this research to my Researcher agent",
         "explicit_delegate_to_agent"),
        ("Ask my agent to summarise these notes",
         "explicit_delegate_to_agent"),
        ("Is my agent done yet?", "explicit_get_delegation"),
        ("Cancel the delegation please", "explicit_cancel_delegation"),
        ("Which agents do I have?", "explicit_list_agents"),
    ]
    for prompt, signal in cases:
        signals = detect_capability_signals(prompt, None, None)
        assert signals.get(signal) is True, (prompt, signals)


# ---------------------------------------------------------------------------
# List + resolve by name
# ---------------------------------------------------------------------------

def test_list_agents_and_name_resolution(tmp_path, monkeypatch):
    from backend.tools.feature_tools import (
        delegate_to_agent_handler,
        list_agents_handler,
    )

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48a.db")
    # No agents yet: plain words, no fake delegation.
    out = _run_as(owner, list_agents_handler())
    assert out["count"] == 0 and "No saved agents" in out["note"]
    out = _run_as(owner, delegate_to_agent_handler(
        agent="Researcher", task="look into X"))
    assert "no saved agents" in out["error"]

    _make_agent(client, headers, "Researcher")
    _make_agent(client, headers, "Research Writer")
    out = _run_as(owner, list_agents_handler())
    assert out["count"] == 2
    assert {a["name"] for a in out["agents"]} == {
        "Researcher", "Research Writer"}
    assert out["agents"][0]["model_id"] == LOCAL_MODEL

    _fake_agent(monkeypatch)
    # Ambiguous partial name: a question back, never a guess.
    out = _run_as(owner, delegate_to_agent_handler(
        agent="Research", task="look into X"))
    assert "More than one agent" in out["error"]
    # Unknown name lists the real ones.
    out = _run_as(owner, delegate_to_agent_handler(
        agent="Chef", task="cook"))
    assert "No agent called 'Chef'" in out["error"]
    assert "Researcher" in out["error"]
    # Exact name (case-insensitive) resolves and runs.
    out = _run_as(owner, delegate_to_agent_handler(
        agent="researcher", task="look into X"))
    assert out["ok"] is True, out
    assert out["delegation"]["status"] == "done"


# ---------------------------------------------------------------------------
# Happy path: result returned, run record, telling event
# ---------------------------------------------------------------------------

def test_delegate_returns_result_and_tells(tmp_path, monkeypatch):
    from backend.models import AgentRun, Notification
    from backend.telling_models import TellingEvent
    from backend.tools.feature_tools import delegate_to_agent_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48b.db")
    _make_agent(client, headers)
    calls = _fake_agent(monkeypatch, calls=[])

    out = _run_as(owner, delegate_to_agent_handler(
        agent="Researcher", task="What is the answer?",
        goal="curiosity", checklist="check twice",
        max_cost_usd=1.5))
    assert out["ok"] is True, out
    delegation = out["delegation"]
    assert delegation["status"] == "done"
    assert delegation["result"] == "Done: the answer is 42."
    assert delegation["agent_name"] == "Researcher"
    assert delegation["tokens"] == 120
    assert "finished" in out["note"]
    # The agent ran as the owner at depth 1 (no nested delegation),
    # with the per-delegation cap applied.
    assert calls[0]["depth"] == 1
    assert calls[0]["owner"] == owner
    assert calls[0]["max_cost_usd"] == 1.5
    assert "Why this matters: curiosity" in calls[0]["task"]
    assert "- [ ] check twice" in calls[0]["task"]
    # Visible run record + notification + telling event.
    runs = _rows(AgentRun, kind="delegated")
    assert len(runs) == 1 and runs[0].status == "done"
    # The notification/telling land just after the run row closes
    # (cancel safety) — poll briefly instead of racing it.
    import time

    notes = []
    for _ in range(50):
        notes = _rows(Notification, user_id=owner)
        if notes:
            break
        time.sleep(0.1)
    assert [n.kind for n in notes] == ["delegated_run_completed"]
    tellings = _rows(TellingEvent, user_id=owner)
    assert len(tellings) == 1
    assert tellings[0].source == "job"
    assert tellings[0].importance == "info"
    assert "Researcher finished" in tellings[0].title


def test_delegate_exactly_once_with_key(tmp_path, monkeypatch):
    from backend.models import AgentRun
    from backend.tools.feature_tools import delegate_to_agent_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48c.db")
    _make_agent(client, headers)
    calls = _fake_agent(monkeypatch, calls=[])
    body = {"agent": "Researcher", "task": "summarise",
            "idempotency_key": "p48-key-1"}
    first = _run_as(owner, delegate_to_agent_handler(**body))
    again = _run_as(owner, delegate_to_agent_handler(**body))
    assert first["delegation"]["id"] == again["delegation"]["id"]
    assert again["delegation"]["deduplicated"] is True
    assert "already handed over" in again["note"]
    assert len(calls) == 1  # spent once
    assert len(_rows(AgentRun, kind="delegated")) == 1


def test_background_then_get_delegation(tmp_path, monkeypatch):
    from backend.tools.feature_tools import (
        delegate_to_agent_handler,
        get_delegation_handler,
    )

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48d.db")
    _make_agent(client, headers)
    _fake_agent(monkeypatch, delay=0.4, answer="Slow answer.")

    async def _probe():
        # One loop for delegate + fetch, like the real chat loop
        # (asyncio.run per call would cancel the background task).
        from backend.auth import tool_owner_id

        token = tool_owner_id.set(owner)
        try:
            out = await delegate_to_agent_handler(
                agent="Researcher", task="slow work", wait_seconds=0)
            got = await get_delegation_handler(
                run_id=out["delegation"]["id"], wait_seconds=10)
            listed = await get_delegation_handler()
            return out, got, listed
        finally:
            tool_owner_id.reset(token)

    out, got, listed = asyncio.run(_probe())
    assert out["delegation"]["status"] == "running"
    assert out["delegation"]["result"] is None  # never faked
    assert "tell you when it is done" in out["note"]
    assert got["delegation"]["status"] == "done"
    assert got["delegation"]["result"] == "Slow answer."
    # Recent list, newest first.
    assert listed["count"] == 1
    assert listed["delegations"][0]["id"] == out["delegation"]["id"]


def test_failed_delegation_tells_needs_you(tmp_path, monkeypatch):
    from backend.telling_models import TellingEvent
    from backend.tools.feature_tools import delegate_to_agent_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48e.db")
    _make_agent(client, headers)
    _fake_agent(monkeypatch, error="something went wrong in Sangam")
    out = _run_as(owner, delegate_to_agent_handler(
        agent="Researcher", task="boom"))
    assert out["delegation"]["status"] == "error"
    assert out["delegation"]["result"] is None
    assert "something went wrong in Sangam" in out["delegation"]["error"]
    import time

    tellings = []
    for _ in range(50):
        tellings = _rows(TellingEvent, user_id=owner)
        if tellings:
            break
        time.sleep(0.1)
    assert len(tellings) == 1
    assert tellings[0].importance == "needs-you"


# ---------------------------------------------------------------------------
# Cancel stops the real work (tool + runs route)
# ---------------------------------------------------------------------------

def test_cancel_delegation_stops_live_work(tmp_path, monkeypatch):
    from backend.models import AgentRun
    from backend.tools.feature_tools import (
        cancel_delegation_handler,
        delegate_to_agent_handler,
    )

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48f.db")
    _make_agent(client, headers)
    _fake_agent(monkeypatch, delay=30)

    async def _probe():
        from backend.auth import tool_owner_id

        token = tool_owner_id.set(owner)
        try:
            out = await delegate_to_agent_handler(
                agent="Researcher", task="long work", wait_seconds=0)
            assert out["delegation"]["status"] == "running"
            cancelled = await cancel_delegation_handler(
                out["delegation"]["id"])
            again = await cancel_delegation_handler(
                out["delegation"]["id"])
            return out, cancelled, again
        finally:
            tool_owner_id.reset(token)

    _out, cancelled, again = asyncio.run(_probe())
    assert cancelled["ok"] is True, cancelled
    assert cancelled["delegation"]["status"] == "cancelled"
    assert "already cancelled" in again["error"]
    runs = _rows(AgentRun, kind="delegated")
    assert runs[0].status == "cancelled"


def test_runs_cancel_route_stops_delegated_task(tmp_path, monkeypatch):
    from backend.models import AgentRun

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48g.db")
    agent = _make_agent(client, headers)
    _fake_agent(monkeypatch, delay=30)
    # Context manager keeps one portal/loop across requests, like
    # the real server (per-request portals cancel background work).
    with client:
        resp = client.post(f"/api/agents/{agent['id']}/delegate",
                           headers=headers,
                           json={"task": "long work"})
        assert resp.status_code == 202, resp.text
        run_id = resp.json()["run_id"]
        resp = client.post(f"/api/runs/{run_id}/cancel",
                           headers=headers)
        assert resp.status_code == 200, resp.text
    runs = _rows(AgentRun, kind="delegated")
    assert runs[0].status == "cancelled"


# ---------------------------------------------------------------------------
# No model / budget cap / local-free / owner scope / depth
# ---------------------------------------------------------------------------

def test_no_model_plain_refusal(tmp_path, monkeypatch):
    from backend.api_routes import agents_routes
    from backend.models import AgentRun
    from backend.tools.feature_tools import delegate_to_agent_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48h.db")
    _make_agent(client, headers, model_id=None)

    async def _no_default(db, user_id=None):
        return None

    monkeypatch.setattr(agents_routes.llm, "default_model_id",
                        _no_default)
    out = _run_as(owner, delegate_to_agent_handler(
        agent="Researcher", task="anything"))
    assert "No model available" in out["error"]
    assert "not started" in out["error"]
    assert _rows(AgentRun, kind="delegated") == []


def test_budget_cap_refusal_and_claim_release(tmp_path, monkeypatch):
    from backend.models import AgentRun
    from backend.providers import pricing
    from backend.tools.feature_tools import delegate_to_agent_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48i.db")
    _make_agent(client, headers, model_id="openai::paid-x")
    monkeypatch.setattr(
        pricing, "_cost_table",
        lambda: {"paid-x": {"input_cost_per_token": 0.001,
                            "output_cost_per_token": 0.001}})
    calls = _fake_agent(monkeypatch, calls=[])
    out = _run_as(owner, delegate_to_agent_handler(
        agent="Researcher", task="expensive " * 50,
        max_cost_usd=0.01, idempotency_key="p48-cap-1"))
    assert "over the $0.01 cap" in out["error"]
    assert "not started" in out["error"]
    assert calls == []
    assert _rows(AgentRun, kind="delegated") == []
    # The refusal burned no intent: same key, sane cap, runs.
    out = _run_as(owner, delegate_to_agent_handler(
        agent="Researcher", task="expensive " * 50,
        max_cost_usd=50, idempotency_key="p48-cap-1"))
    assert out["ok"] is True, out
    assert out["delegation"]["status"] == "done"
    assert len(calls) == 1


def test_local_free_never_cap_refused(tmp_path, monkeypatch):
    from backend.run_guardrail_models import RunBudget
    from backend.tools.feature_tools import delegate_to_agent_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48j.db")
    _make_agent(client, headers, cost_budget=0.0001)
    _fake_agent(monkeypatch)
    # A crossed global hard-stop budget must not refuse the
    # no-money local path.
    async def _seed_budget():
        from backend.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            db.add(RunBudget(
                id="rb-p48", user_id=owner, scope="global",
                scope_id="", token_cap=1, cost_cap_usd=0.01,
                hard_stop=True, spent_tokens=999999,
                spent_cost_usd=99.0))
            await db.commit()

    asyncio.run(_seed_budget())
    out = _run_as(owner, delegate_to_agent_handler(
        agent="Researcher", task="free work", max_cost_usd=0.0001))
    assert out["ok"] is True, out
    assert out["delegation"]["status"] == "done"


def test_owner_scoping(tmp_path, monkeypatch):
    from backend.tools.feature_tools import (
        cancel_delegation_handler,
        delegate_to_agent_handler,
        get_delegation_handler,
        list_agents_handler,
    )

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48k.db")
    _make_agent(client, headers)
    _fake_agent(monkeypatch, delay=30)
    other_headers = _auth(client, "p48_other")
    other = _owner_id("p48_other")
    assert other_headers  # second account exists

    async def _probe():
        from backend.auth import tool_owner_id

        token = tool_owner_id.set(owner)
        try:
            out = await delegate_to_agent_handler(
                agent="Researcher", task="mine", wait_seconds=0)
            run_id = out["delegation"]["id"]
        finally:
            tool_owner_id.reset(token)
        token = tool_owner_id.set(other)
        try:
            return run_id, (
                await list_agents_handler(),
                await get_delegation_handler(run_id=run_id),
                await cancel_delegation_handler(run_id),
                await delegate_to_agent_handler(
                    agent="Researcher", task="theirs"),
            )
        finally:
            tool_owner_id.reset(token)

    run_id, (listed, got, cancelled, delegated) = asyncio.run(_probe())
    assert listed["count"] == 0
    assert "not found" in got["error"]
    assert "not found" in cancelled["error"]
    assert "no saved agents" in delegated["error"]
    # Clean up the still-running delegation.
    _run_as(owner, cancel_delegation_handler(run_id))


def test_depth_guard_and_weak_shapes(tmp_path, monkeypatch):
    from backend.auth import delegation_depth
    from backend.tools.feature_tools import delegate_to_agent_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48l.db")
    _make_agent(client, headers)
    _fake_agent(monkeypatch)

    async def _nested():
        from backend.auth import tool_owner_id

        owner_token = tool_owner_id.set(owner)
        depth_token = delegation_depth.set(1)
        try:
            return await delegate_to_agent_handler(
                agent="Researcher", task="nested")
        finally:
            delegation_depth.reset(depth_token)
            tool_owner_id.reset(owner_token)

    out = asyncio.run(_nested())
    assert "cannot delegate further" in out["error"]
    # Weak-model shapes repaired; bad types plainly refused.
    out = _run_as(owner, delegate_to_agent_handler(
        agent={"name": "Researcher"}, task="shaped",
        checklist="one item", wait_seconds="soon"))
    assert "wait_seconds must be a number" in out["error"]
    out = _run_as(owner, delegate_to_agent_handler(
        agent={"name": "Researcher"}, task="shaped",
        checklist="one item", max_cost_usd=-5))
    assert "max_cost_usd" in out["error"]
    out = _run_as(owner, delegate_to_agent_handler(
        agent={"name": "Researcher"}, task="shaped",
        checklist="one item"))
    assert out["ok"] is True, out
    out = _run_as(owner, delegate_to_agent_handler(
        agent="Researcher", task=""))
    assert "task must be text" in out["error"]


# ---------------------------------------------------------------------------
# Approval denial prevents delegation; executor mini-model call
# ---------------------------------------------------------------------------

def test_approval_denial_prevents_delegation(tmp_path, monkeypatch):
    from backend.agent_runtime.approval import CHANNEL
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun
    from backend.providers import _chat_approval
    from backend.tools.feature_tools import delegate_to_agent_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48m.db")
    _make_agent(client, headers)
    calls = _fake_agent(monkeypatch, calls=[])

    async def _gated(decide_approved):
        async def _decide():
            for _ in range(200):
                pending = CHANNEL.pending(owner_id=owner,
                                          filter_owner=True)
                if pending:
                    CHANNEL.decide(pending[0].id, decide_approved,
                                   owner_id=owner, filter_owner=True)
                    return
                await asyncio.sleep(0.01)

        task = asyncio.create_task(_decide())
        async with AsyncSessionLocal() as db:
            call = SimpleNamespace(
                name="delegate_to_agent",
                arguments={"agent": "Researcher", "task": "gated"},
                id=f"c-{decide_approved}")
            allowed = await _chat_approval(call, db=db, user_id=owner)
        await task
        if allowed:
            from backend.auth import tool_owner_id

            token = tool_owner_id.set(owner)
            try:
                await delegate_to_agent_handler(
                    agent="Researcher", task="gated")
            finally:
                tool_owner_id.reset(token)
        return allowed

    assert asyncio.run(_gated(False)) is False
    assert calls == []
    assert _rows(AgentRun, kind="delegated") == []
    assert asyncio.run(_gated(True)) is True
    assert len(calls) == 1


def test_executor_mini_model_call_with_undo(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.tools import builtin  # noqa: F401 — registers tools
    from backend.tools.executor import executor
    from backend.tools.schemas import ToolCall

    client, headers, owner = _setup(tmp_path, monkeypatch, "p48n.db")
    _make_agent(client, headers)
    _fake_agent(monkeypatch)

    async def _call():
        token = tool_owner_id.set(owner)
        try:
            return await executor.execute(ToolCall(
                id="mini-1", name="delegate_to_agent",
                arguments={"agent": "Researcher",
                           "task": "mini model task"}))
        finally:
            tool_owner_id.reset(token)

    result = asyncio.run(_call())
    assert result.is_error is False, result.content
    assert result.data["delegation"]["status"] == "done"
    assert result.data["undo"]["kind"] == "restore"
    assert result.data["undo"]["path"].endswith("/cancel")
