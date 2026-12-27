"""Permission matrix + once / always-allow / deny (D-WF-9, SG-0638, SG-0639).

The matrix maps every registered built-in tool to a tier (drift test
pins coverage); stored per-tool choices (ask / allow_always /
deny_always) persist owner-scoped and feed RiskPolicy.evaluate with
precedence blacklist > stored deny > stored allow > whitelist >
policy default. The agent-loop wiring is proven by driving run_agent
with a stubbed provider (pattern from test_phase3.py).
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.permission_policy import DEFAULT_POLICY, PERMISSION_MATRIX


def test_matrix_covers_every_registered_tool():
    """SG-0638: the matrix has exactly one tier per registered tool —
    adding a tool without a tier fails this test."""
    from backend.tools import builtin  # noqa: F401 — registers the tools
    from backend.tools.registry import registry

    assert set(PERMISSION_MATRIX) == set(registry.list_all())
    assert set(PERMISSION_MATRIX.values()) <= {"ask", "allow", "deny"}
    assert PERMISSION_MATRIX["write_file"] == "ask"
    assert PERMISSION_MATRIX["run_bash"] == "ask"
    assert PERMISSION_MATRIX["execute_code"] == "ask"
    assert PERMISSION_MATRIX["generate_image"] == "ask"
    assert PERMISSION_MATRIX["read_file"] == "allow"
    assert PERMISSION_MATRIX["web_search"] == "ask"  # SB-08 confirmed egress


def test_matrix_tiers_ask_and_allow_under_default_policy():
    """SG-0638: ask-tier tools ask, allow-tier tools allow, under the
    default policy; a blacklisted call is denied even under automatic."""
    for tool in ("write_file", "edit_file", "run_bash", "execute_code", "generate_image"):
        assert DEFAULT_POLICY.evaluate(tool, {}).decision == "ask", tool
    for tool in ("read_file", "list_files", "code_map",
                 "calculate_arithmetic", "create_bar_chart", "create_line_chart"):
        assert DEFAULT_POLICY.evaluate(tool, {}).decision == "allow", tool
    denied = DEFAULT_POLICY.evaluate(
        "run_bash", {"command": "rm -rf /"}, approval_policy="automatic")
    assert denied.decision == "deny"
    assert denied.rule_id == "destructive-bash/rm-root"


def test_stored_choice_precedence():
    """SG-0639: stored deny wins even under automatic; stored allow
    skips asking but never skips a blacklist denial; stored ask
    forces asking even under automatic."""
    assert DEFAULT_POLICY.evaluate(
        "write_file", {"path": "notes.txt"},
        approval_policy="automatic",
        stored_choice="deny_always").decision == "deny"
    # RZ-E: a write with no readable path fails closed (asks);
    # stored allow covers an ordinary workspace write.
    assert DEFAULT_POLICY.evaluate(
        "write_file", {}, stored_choice="allow_always").decision == "ask"
    assert DEFAULT_POLICY.evaluate(
        "write_file", {"path": "notes.txt"},
        stored_choice="allow_always").decision == "allow"
    denied = DEFAULT_POLICY.evaluate(
        "run_bash", {"command": "rm -rf /"}, stored_choice="allow_always")
    assert denied.decision == "deny"
    assert DEFAULT_POLICY.evaluate(
        "web_search", {}, approval_policy="automatic",
        stored_choice="ask").decision == "ask"
    # SB-08: confirmed egress asks even under automatic.
    assert DEFAULT_POLICY.evaluate(
        "web_search", {}, approval_policy="automatic").decision == "ask"


def _api_client(tmp_path, monkeypatch, db_name="perm-matrix.db"):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    reset_engine_for_testing()
    import asyncio as _a

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    _a.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="perm_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _auth_other(client, username="perm_other"):
    """Second account: registration is single-user (a second register
    403s), so seed the user directly in the DB, then log in on a
    SEPARATE TestClient — sharing one client's cookie jar would
    rotate the first account's session and invalidate its CSRF token.
    Returns (other_client, headers)."""
    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = "00"
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other_client = TestClient(client.app)
    return other_client, _auth(other_client, username)


def test_permission_choices_api_round_trip_and_scoping(tmp_path, monkeypatch):
    """SG-0639: choices persist, are owner-scoped, and validate."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    other_client, other = _auth_other(client)
    tools = client.get("/api/permissions/tools", headers=h).json()["tools"]
    assert {t["tool"] for t in tools} == set(PERMISSION_MATRIX)
    assert all(t["choice"] == "ask" for t in tools)
    assert next(t for t in tools if t["tool"] == "write_file")["tier"] == "ask"
    r = client.put("/api/permissions/tools/write_file", json={"choice": "allow_always"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == {"tool": "write_file", "tier": "ask", "choice": "allow_always"}
    tools = client.get("/api/permissions/tools", headers=h).json()["tools"]
    assert next(t for t in tools if t["tool"] == "write_file")["choice"] == "allow_always"
    # Another account sees its own (unset) choices, never the owner's.
    other_tools = other_client.get("/api/permissions/tools", headers=other).json()["tools"]
    assert next(t for t in other_tools if t["tool"] == "write_file")["choice"] == "ask"
    # Validation.
    assert client.put("/api/permissions/tools/nope", json={"choice": "ask"}, headers=h).status_code == 404
    assert client.put("/api/permissions/tools/write_file",
                      json={"choice": "allow_once"}, headers=h).status_code == 422


def _fake_llm_for(tool_name, arguments):
    async def fake_llm(model_id, messages, tools, db, user_id=None):
        if not any(m.get("role") == "tool" for m in messages):
            class M(dict):
                def get(self, k, d=None):
                    return super().get(k, d)

            class C:
                def __init__(self, m):
                    self.message = m

            class R:
                def __init__(self, m):
                    self.choices = [C(m)]

            return R(M({"content": "", "tool_calls": [
                {"id": "1", "function": {"name": tool_name, "arguments": arguments}}]}))
        class M(dict):
            def get(self, k, d=None):
                return super().get(k, d)

        class C:
            def __init__(self, m):
                self.message = m

        class R:
            def __init__(self, m):
                self.choices = [C(m)]

        return R(M({"content": "Done", "tool_calls": []}))

    return fake_llm


def _run_agent_with_choice(tmp_path, monkeypatch, choice, username, tool="write_file"):
    """Drive run_agent with a stubbed provider and a stored choice;
    returns (steps, tool_was_executed). Each call uses its own user
    (the calls share one test DB file, so choices must not collide)."""
    import backend.code_agent as ca
    from backend.database import AsyncSessionLocal

    # Fresh DB per call: registration is single-user, so each call
    # needs its own first account (and its own stored choices).
    client = _api_client(tmp_path, monkeypatch, db_name=f"perm-matrix-{username}.db")
    _auth(client, username)
    user_id = asyncio.run(_get_user_id(username))
    if choice is not None:
        asyncio.run(_set_choice(user_id, tool, choice))
    monkeypatch.setattr(ca, "_llm_with_tools", _fake_llm_for(tool, '{"path": "x.txt", "content": "hi"}'))
    executed = []

    async def fake_tool(name, args):
        executed.append(name)
        return {"ok": True}

    monkeypatch.setattr(ca, "_execute_tool", fake_tool)
    monkeypatch.setattr("backend.instincts.get_relevant_instincts", lambda _task, _limit=4: [])
    steps = []

    async def collect():
        async with AsyncSessionLocal() as db:
            async for s in ca.run_agent("write x", "openai::gpt-4o", db,
                                        user_id=user_id, tool_names=[tool],
                                        approval_timeout=5.0):
                steps.append(s)

    asyncio.run(collect())
    return steps, bool(executed)


async def _get_user_id(username):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


async def _set_choice(user_id, tool, choice):
    import uuid

    from backend.database import AsyncSessionLocal
    from backend.models import ToolPermission

    async with AsyncSessionLocal() as db:
        db.add(ToolPermission(id=f"tperm-{uuid.uuid4().hex[:12]}",
                              user_id=user_id, tool=tool, choice=choice))
        await db.commit()


def test_agent_loop_honours_stored_deny_and_allow(tmp_path, monkeypatch):
    """SG-0639 in the agent loop: stored deny_always denies the call
    without executing it (no approval gate); stored allow_always runs
    it without asking; unset asks (the gate appears)."""
    steps, executed = _run_agent_with_choice(tmp_path, monkeypatch, "deny_always", "perm_deny")
    kinds = [s.kind for s in steps]
    assert "tool_call" not in kinds
    assert not executed
    assert any(s.kind == "tool_result" and "Denied by policy" in s.content for s in steps)

    steps, executed = _run_agent_with_choice(tmp_path, monkeypatch, "allow_always", "perm_allow")
    kinds = [s.kind for s in steps]
    assert "approval_needed" not in kinds
    assert "tool_call" in kinds
    assert executed

    steps, executed = _run_agent_with_choice(tmp_path, monkeypatch, None, "perm_unset")
    kinds = [s.kind for s in steps]
    assert "approval_needed" in kinds
    assert "tool_call" not in kinds  # gate never answered in this test
    assert not executed
