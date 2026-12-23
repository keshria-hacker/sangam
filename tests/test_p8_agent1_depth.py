"""P8-AGENT-1: skill bindings, tiers, versions, bundles, routing, stats."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/a.db")
    reset_engine_for_testing()
    import asyncio

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, name="p8agent1_user"):
    creds = {"username": name, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_pure_helpers():
    from backend.agent_depth import (
        effective_tools,
        route_agents,
        run_stats,
        skill_context,
        validate_bundle,
    )

    # SB-08: web_search egress is ask-tier now, so read-only strips it too.
    assert effective_tools("read_only",
                           ["read_file", "web_search", "write_file", "run_bash"]) == ["read_file"]
    assert effective_tools("default", ["write_file"]) == ["write_file"]
    block, applied, missing = skill_context(["debugging", "no-such-skill"])
    assert applied == ["debugging"] and missing == ["no-such-skill"]
    assert "Skill:" in block
    clean, report = validate_bundle({"agent": {
        "name": "X", "tool_names": ["web_search", "bogus"],
        "skill_names": ["debugging", "ghost-skill"],
        "approval_policy": "nonsense", "mcp_enabled": True}},
        {"web_search"})
    assert clean["tool_names"] == ["web_search"]
    assert clean["approval_policy"] == "default"
    assert clean["mcp_enabled"] is False
    assert report["dropped_tools"] == ["bogus"]
    assert report["missing_skills"] == ["ghost-skill"]
    assert validate_bundle({"format": "other"}, set())[0] is None
    ranked = route_agents("review my api design", [
        {"id": "1", "name": "API Reviewer", "tags": ["api"],
         "skill_names": ["api-design"], "description": "", "suggested_prompts": []},
        {"id": "2", "name": "Poet", "tags": [], "skill_names": [],
         "description": "verse", "suggested_prompts": []}])
    assert [r["agent_id"] for r in ranked] == ["1"] and ranked[0]["reasons"]
    assert run_stats([])["success_rate"] is None


def test_agent_depth_api(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/agents", json={
        "name": "API Reviewer", "description": "Reviews API design",
        "tool_names": ["web_search", "write_file"],
        "skill_names": ["api-design", "ghost-skill", "BAD ID!"],
        "tags": ["api", "review"],
        "suggested_prompts": ["Review my API"],
        "approval_policy": "read_only"}, headers=h)
    assert r.status_code == 200, r.text
    agent = r.json()
    assert agent["skill_names"] == ["api-design", "ghost-skill"]
    assert agent["config_version"] == 1 and agent["tags"] == ["api", "review"]
    aid = agent["id"]

    # update bumps version; history + restore (name/MCP kept)
    r = client.put(f"/api/agents/{aid}", json={
        "name": "API Reviewer", "description": "Changed",
        "tool_names": [], "skill_names": [], "approval_policy": "default"},
        headers=h)
    assert r.json()["config_version"] == 2
    versions = client.get(f"/api/agents/{aid}/versions", headers=h).json()
    assert [v["version"] for v in versions["versions"]] == [2, 1]
    r = client.post(f"/api/agents/{aid}/versions/1/restore", headers=h)
    assert r.json()["config_version"] == 3
    assert r.json()["skill_names"] == ["api-design", "ghost-skill"]
    assert r.json()["approval_policy"] == "read_only"

    # duplicate (MCP off), export, dry-run, import with suffix
    dup = client.post(f"/api/agents/{aid}/duplicate", headers=h)
    assert dup.status_code == 201 and dup.json()["name"] == "API Reviewer copy"
    assert dup.json()["mcp_enabled"] is False
    bundle = client.get(f"/api/agents/{aid}/export", headers=h).json()
    assert bundle["format"] == "sangam-agent-bundle"
    assert {s["id"]: s["installed"] for s in bundle["skills"]} == {
        "api-design": True, "ghost-skill": False}
    dry = client.post("/api/agents/import/dry-run",
                      json={"bundle": bundle}, headers=h).json()
    assert dry["ok"] and dry["name_taken"] is True
    assert dry["missing_skills"] == ["ghost-skill"]
    imp = client.post("/api/agents/import", json={"bundle": bundle}, headers=h)
    assert imp.status_code == 201
    assert imp.json()["agent"]["name"] == "API Reviewer (2)"
    bad = client.post("/api/agents/import",
                      json={"bundle": {"format": "nope"}}, headers=h)
    assert bad.status_code == 422

    # routing + skill usage + stats (no runs yet)
    ranked = client.post("/api/agents/route",
                         json={"task": "review api design"}, headers=h).json()
    assert ranked["suggestions"][0]["agent_id"] == aid
    usage = client.get("/api/agents/skill-usage", headers=h).json()["skills"]
    ghost = [u for u in usage if u["id"] == "ghost-skill"][0]
    assert ghost["stale"] is True and ghost["bindings"] >= 2
    stats = client.get(f"/api/agents/{aid}/stats", headers=h).json()
    assert stats["runs"] == 0 and stats["success_rate"] is None

    # ownership: an agent owned by someone else is invisible (404)
    import asyncio

    from backend.database import AsyncSessionLocal
    from backend.models import CustomAgent, User

    async def seed_ghost():
        async with AsyncSessionLocal() as db:
            db.add(User(id="ghostuser001", username="ghost",
                        password_salt="x", password_hash="y"))
            await db.flush()
            db.add(CustomAgent(id="ghostagent01", user_id="ghostuser001",
                               name="Ghost", config_version=1))
            await db.commit()

    asyncio.run(seed_ghost())
    assert client.get("/api/agents/ghostagent01/export", headers=h).status_code == 404
    assert client.get("/api/agents/ghostagent01/stats", headers=h).status_code == 404
    assert client.post("/api/agents/ghostagent01/duplicate",
                       headers=h).status_code == 404


def test_stats_count_recorded_runs(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    aid = client.post("/api/agents", json={"name": "Runner"},
                      headers=h).json()["id"]
    import asyncio
    import json as _json

    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun, User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            uid = (await db.scalars(select(User.id))).first()
            db.add_all([
                AgentRun(id="run-a1", user_id=uid, kind="agent", agent_id=aid,
                         title="t", status="done", tokens=10, cost_usd=0.1,
                         steps_json=_json.dumps(
                             [{"kind": "tool_call"}, {"kind": "approval_needed"}])),
                AgentRun(id="run-a2", user_id=uid, kind="delegated", agent_id=aid,
                         title="t", status="error", tokens=5, cost_usd=0.05,
                         steps_json=_json.dumps([{"kind": "error"}])),
                AgentRun(id="run-a3", user_id=uid, kind="agent", agent_id=None,
                         title="t", status="done", tokens=99, cost_usd=9.0,
                         steps_json="[]"),
            ])
            await db.commit()

    asyncio.run(seed())
    stats = client.get(f"/api/agents/{aid}/stats", headers=h).json()
    assert stats["runs"] == 2 and stats["success_rate"] == 0.5
    assert stats["tokens"] == 15 and stats["tool_calls"] == 1
    assert stats["approvals_asked"] == 1 and stats["error_steps"] == 1
