"""Agent Hub tests: CustomAgent model, CRUD API, ownership, run endpoint."""
from __future__ import annotations

import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/agents.db")
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "agent_hub_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}



def test_agent_crud(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)

    # Create
    r = client.post("/api/agents", json={
        "name": "Test Agent",
        "description": "A test",
        "system_prompt": "Be helpful.",
        "model_id": "openai::gpt-4o",
        "tool_names": ["web_search", "bogus_tool"],
        "max_steps": 5,
    }, headers=h)
    assert r.status_code == 200, r.text
    agent = r.json()
    assert agent["name"] == "Test Agent"
    assert agent["tool_names"] == ["web_search"]  # bogus filtered
    aid = agent["id"]

    # List
    r = client.get("/api/agents", headers=h)
    assert r.status_code == 200
    assert len(r.json()) == 1

    # Get one
    r = client.get(f"/api/agents/{aid}", headers=h)
    assert r.status_code == 200
    assert r.json()["system_prompt"] == "Be helpful."

    # Update
    r = client.put(f"/api/agents/{aid}", json={
        "name": "Renamed", "tool_names": [], "max_steps": 3,
    }, headers=h)
    assert r.status_code == 200
    assert r.json()["name"] == "Renamed"
    assert r.json()["max_steps"] == 3

    # Delete
    r = client.delete(f"/api/agents/{aid}", headers=h)
    assert r.status_code == 200
    assert client.get("/api/agents", headers=h).json() == []


def test_agent_ownership(tmp_path, monkeypatch):
    """Ownership enforced at the DB level: users only see their own agents."""
    import asyncio
    import json as _json

    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)

    r = client.post("/api/agents", json={"name": "Mine"}, headers=h)
    aid = r.json()["id"]

    # Insert an agent for a different user directly in the DB
    # (bypass FK by using SQLite; user_id just needs to differ)
    async def _seed():
        from backend.database import AsyncSessionLocal, get_engine
        from backend.models import CustomAgent
        from sqlalchemy import text
        async with AsyncSessionLocal() as db:
            # Get the real user id first
            from backend.models import User
            from sqlalchemy import select
            me = (await db.execute(select(User))).scalars().first()
            assert me is not None
            # Temporarily disable FK enforcement for the seed
            await db.execute(text("PRAGMA foreign_keys=OFF"))
            db.add(CustomAgent(id="otheragent01", user_id="ghost-user-99",
                               name="Theirs", tool_names=_json.dumps([]), max_steps=8))
            await db.commit()
            await db.execute(text("PRAGMA foreign_keys=ON"))
    asyncio.run(_seed())

    # List only returns the caller's agent
    agents = client.get("/api/agents", headers=h).json()
    assert [a["id"] for a in agents] == [aid]
    # Direct access to another user's agent -> 404
    assert client.get("/api/agents/otheragent01", headers=h).status_code == 404
    assert client.delete("/api/agents/otheragent01", headers=h).status_code == 404
    # Owner can still delete their own
    assert client.delete(f"/api/agents/{aid}", headers=h).status_code == 200


def test_agent_endpoints_require_auth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    assert client.get("/api/agents").status_code == 401
    assert client.post("/api/agents", json={"name": "x"}).status_code == 401


def test_agent_run_validation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post("/api/agents", json={"name": "Runner"}, headers=h)
    aid = r.json()["id"]
    # Empty task -> 422
    r = client.post(f"/api/agents/{aid}/run", json={"task": "  "}, headers=h)
    assert r.status_code == 422
    # Nonexistent agent -> 404
    r = client.post("/api/agents/doesnotexist/run", json={"task": "hi"}, headers=h)
    assert r.status_code == 404


def test_agent_approval_policy_and_budget(tmp_path, monkeypatch):
    """Approval policy + cost budget persist, validate, and reach the engine."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)

    r = client.post("/api/agents", json={
        "name": "Gated",
        "approval_policy": "always_ask",
        "cost_budget": 0.5,
    }, headers=h)
    assert r.status_code == 200, r.text
    agent = r.json()
    assert agent["approval_policy"] == "always_ask"
    assert agent["cost_budget"] == 0.5
    aid = agent["id"]

    # Invalid policy -> 422
    r = client.put(f"/api/agents/{aid}", json={
        "name": "Gated", "approval_policy": "chaos",
    }, headers=h)
    assert r.status_code == 422

    # Update policy + budget
    r = client.put(f"/api/agents/{aid}", json={
        "name": "Gated", "approval_policy": "automatic", "cost_budget": 2.25,
    }, headers=h)
    assert r.status_code == 200
    assert r.json()["approval_policy"] == "automatic"
    assert r.json()["cost_budget"] == 2.25

    # Run must pass policy + budget to run_agent
    import backend.api_routes.agents_routes as ar

    async def fake_run(task, model_id, db, **kwargs):
        assert kwargs.get("require_approval") == []  # automatic -> no approvals
        assert kwargs.get("max_cost_usd") == 2.25
        from backend.code_agent import AgentStep
        yield AgentStep(kind="done", content="ok")
        yield AgentStep(kind="end", content="")

    monkeypatch.setattr(ar, "run_agent", fake_run)
    async def fake_default(db, user_id=None):
        return "openai::gpt-4o"
    import backend.llm as llm_mod
    monkeypatch.setattr(llm_mod, "default_model_id", fake_default)

    r = client.post(f"/api/agents/{aid}/run", json={"task": "go"}, headers=h)
    assert r.status_code == 200
    assert '"kind": "done"' in r.text


def test_policy_mapping(tmp_path, monkeypatch):
    """_policy_to_require_approval maps the three saved policies."""
    from backend.api_routes.agents_routes import _policy_to_require_approval

    assert _policy_to_require_approval("default", ["web_search"]) is None
    assert _policy_to_require_approval("automatic", []) == []
    assert _policy_to_require_approval("always_ask", ["web_search", "run_bash"]) == [
        "web_search", "run_bash"]
    # Unknown/legacy values fall back to engine defaults
    assert _policy_to_require_approval("", []) is None
    assert _policy_to_require_approval("weird", []) is None


def test_agent_run_streams_sse(tmp_path, monkeypatch):
    """Run endpoint streams SSE with mocked run_agent."""
    import backend.api_routes.agents_routes as ar

    async def fake_run(task, model_id, db, **kwargs):
        assert kwargs.get("system_prompt") == "Custom prompt."
        assert kwargs.get("max_iterations") == 4
        from backend.code_agent import AgentStep
        yield AgentStep(kind="thought", content="thinking")
        yield AgentStep(kind="done", content="finished")

    monkeypatch.setattr(ar, "run_agent", fake_run)
    # Avoid needing a real model
    async def fake_default(db, user_id=None):
        return "openai::gpt-4o"
    import backend.llm as llm_mod
    monkeypatch.setattr(llm_mod, "default_model_id", fake_default)

    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post("/api/agents", json={
        "name": "Streamer", "system_prompt": "Custom prompt.", "max_steps": 4,
    }, headers=h)
    aid = r.json()["id"]
    r = client.post(f"/api/agents/{aid}/run", json={"task": "do it"}, headers=h)
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    assert '"kind": "thought"' in r.text
    assert '"kind": "end"' in r.text


def test_agent_run_explicit_empty_tool_list(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from backend import code_agent

    calls = []
    blocked_tool = {
        "id": "unexpected", "function": {"name": "web_search", "arguments": "{}"},
    }

    async def fake_llm(model_id, messages, tools, db, user_id=None):
        calls.append(tools)
        if len(calls) == 1:
            message = {"tool_calls": [blocked_tool]}
        else:
            assert messages[-1]["tool_call_id"] == "unexpected"
            assert "unavailable" in messages[-1]["content"]
            message = {"content": "Draft complete."}
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    async def unexpected_tool(name, args):
        pytest.fail(f"Tool-free run executed {name}")

    monkeypatch.setattr(code_agent, "_llm_with_tools", fake_llm)
    monkeypatch.setattr(code_agent, "_execute_tool", unexpected_tool)
    monkeypatch.setattr("backend.instincts.get_relevant_instincts", lambda task: [])
    client = _api_client(tmp_path, monkeypatch)
    response = client.post("/api/agent/run", headers=_auth_headers(client), json={
        "message": "Draft a note.",
        "model": "openai::gpt-4o",
        "tools": [],
    })
    assert response.status_code == 200
    assert calls == [[], []]
    assert "unavailable for the current Agent run" in response.text
    assert '"kind": "answer", "content": "Draft complete."' in response.text


def test_agent_run_model_override(tmp_path, monkeypatch):
    """SG-0045 (D-P0X-7): the Hub run-panel picker override wins over the
    agent's saved model; omitted it falls back to the agent model, then
    to the default. No new gate: an override is accepted as-is, exactly
    like a saved model_id."""
    import backend.api_routes.agents_routes as ar

    seen = []

    async def fake_run(task, model_id, db, **kwargs):
        seen.append(model_id)
        from backend.code_agent import AgentStep
        yield AgentStep(kind="done", content="ok")
        yield AgentStep(kind="end", content="")

    monkeypatch.setattr(ar, "run_agent", fake_run)

    async def fake_default(db, user_id=None):
        return "openai::gpt-4o-mini"

    import backend.llm as llm_mod
    monkeypatch.setattr(llm_mod, "default_model_id", fake_default)

    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    r = client.post("/api/agents", json={
        "name": "Pinned", "model_id": "openai::gpt-4o",
    }, headers=h)
    assert r.status_code == 200, r.text
    pinned = r.json()["id"]
    r = client.post("/api/agents", json={"name": "Defaulted"}, headers=h)
    assert r.status_code == 200, r.text
    defaulted = r.json()["id"]

    # Override wins over the agent's saved model.
    r = client.post(f"/api/agents/{pinned}/run",
                    json={"task": "go", "model": "anthropic::claude-x"},
                    headers=h)
    assert r.status_code == 200, r.text
    assert seen[-1] == "anthropic::claude-x"
    # Omitted -> the agent's saved model.
    r = client.post(f"/api/agents/{pinned}/run", json={"task": "go"}, headers=h)
    assert r.status_code == 200, r.text
    assert seen[-1] == "openai::gpt-4o"
    # Omitted + no saved model -> the default.
    r = client.post(f"/api/agents/{defaulted}/run", json={"task": "go"}, headers=h)
    assert r.status_code == 200, r.text
    assert seen[-1] == "openai::gpt-4o-mini"
    # Empty-string override is falsy -> the agent's saved model.
    r = client.post(f"/api/agents/{pinned}/run",
                    json={"task": "go", "model": ""}, headers=h)
    assert r.status_code == 200, r.text
    assert seen[-1] == "openai::gpt-4o"
