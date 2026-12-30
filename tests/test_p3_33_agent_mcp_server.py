"""P3-33 tests: one Sangam agent exposed as an MCP server.

Non-vacuity is the point — a test that only checks "200 OK" would
pass on a stub that lists every tool or executes nothing:

* ``tools/list`` returns EXACTLY the agent's allowed tools (and NOT
  a tool outside its contract, e.g. ``read_file`` for an agent that
  only has ``execute_code`` + ``web_search``);
* ``tools/call`` really executes — ``execute_code`` runs real Python
  (``print(6 * 7)`` -> ``42`` in stdout) through the registry +
  executor — and the call lands in the P3-3 tool-call journal under
  an ``agent-mcp`` run record;
* a call for a tool outside the contract is refused (-32602) with NO
  run started and NO journal entry;
* a disabled agent answers 404 with no run started; an
  unauthenticated call answers 401; another account's agent id
  answers 404.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/p333.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client, username="p333_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _make_agent(client, headers, **overrides):
    payload = {"name": "MCP Agent", "tool_names": ["execute_code", "web_search"],
               "mcp_enabled": True}
    payload.update(overrides)
    r = client.post("/api/agents", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _mcp(client, agent_id, message, headers=None):
    return client.post(f"/mcp/agents/{agent_id}", json=message,
                       headers=headers or {})


def _journal_rows():
    from backend.database import AsyncSessionLocal
    from backend.models import AgentRun
    from backend.run_guardrails import ToolCallJournal
    from sqlalchemy import select

    async def _query():
        async with AsyncSessionLocal() as db:
            journals = (await db.execute(select(ToolCallJournal))).scalars().all()
            runs = (await db.execute(select(AgentRun))).scalars().all()
        return ([{"key": j.key, "run_id": j.run_id, "tool": j.tool,
                  "status": j.status, "user_id": j.user_id} for j in journals],
                [{"id": r.id, "kind": r.kind, "title": r.title,
                  "status": r.status} for r in runs])

    return asyncio.run(_query())


@pytest.fixture(autouse=True)
def _clean_code_exec_scratch():
    # execute_code leaves an (empty) .tmp_code_exec dir under the
    # workspace root; remove it when empty so a direct pytest run
    # does not dirty the tree. The isolated runner snapshots the
    # tree, so there it is harmless either way.
    yield
    from backend.config import settings

    scratch = Path(settings.WORKSPACE_ROOT) / ".tmp_code_exec"
    try:
        if scratch.is_dir() and not any(scratch.iterdir()):
            shutil.rmtree(scratch)
    except OSError:
        pass


def test_mcp_initialize_and_tools_list_is_exact(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    agent = _make_agent(client, h)
    aid = agent["id"]
    assert agent["mcp_enabled"] is True

    r = _mcp(client, aid, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2025-06-18",
                                      "capabilities": {},
                                      "clientInfo": {"name": "test-client",
                                                     "version": "0.1"}}},
             headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["jsonrpc"] == "2.0" and body["id"] == 1
    result = body["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["capabilities"] == {"tools": {}, "resources": {}}  # P8-GAP-2 app resource
    assert result["serverInfo"]["name"] == "sangam"

    r = _mcp(client, aid, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
             headers=h)
    assert r.status_code == 200, r.text
    tools = r.json()["result"]["tools"]
    # EXACTLY the agent's allowed tools, in the agent's order — and
    # NOT read_file / list_files / write_file, which are real
    # registered tools outside this agent's contract.
    assert [t["name"] for t in tools] == ["execute_code", "web_search"]
    assert all(t["name"] != "read_file" for t in tools)
    assert all(t["inputSchema"]["type"] == "object" for t in tools)
    execute_code = tools[0]
    assert "code" in execute_code["inputSchema"]["properties"]


def test_mcp_initialize_negotiates_unknown_version(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    agent = _make_agent(client, h)
    r = _mcp(client, agent["id"],
             {"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2099-01-01"}},
             headers=h)
    assert r.json()["result"]["protocolVersion"] == "2025-06-18"


def test_mcp_tools_call_executes_and_journals(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    # SB-07: execute_code is ask-tier under the default policy and
    # an MCP tools/call now waits for owner approval; automatic
    # (non-destructive tool) executes directly.
    agent = _make_agent(client, h, approval_policy="automatic")
    aid = agent["id"]

    r = _mcp(client, aid, {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                           "params": {"name": "execute_code",
                                      "arguments": {"code": "print(6 * 7)",
                                                    "language": "python"}}},
             headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == 7 and "error" not in body
    result = body["result"]
    assert result["isError"] is False
    text = result["content"][0]["text"]
    # Real execution, not a stub: the code actually ran.
    payload = json.loads(text)
    assert payload["stdout"] == "42\n"
    assert payload["returncode"] == 0

    journals, runs = _journal_rows()
    assert len(journals) == 1, journals
    entry = journals[0]
    assert entry["tool"] == "execute_code"
    assert entry["status"] == "completed"
    assert entry["key"].startswith(entry["run_id"] + ":mcp-")
    mcp_runs = [run for run in runs if run["kind"] == "agent-mcp"]
    assert len(mcp_runs) == 1, runs
    assert mcp_runs[0]["id"] == entry["run_id"]
    assert mcp_runs[0]["status"] == "done"
    assert mcp_runs[0]["title"].startswith("MCP (")


def test_mcp_tools_call_outside_contract_refused_without_run(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    agent = _make_agent(client, h)
    aid = agent["id"]

    r = _mcp(client, aid, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                           "params": {"name": "read_file",
                                      "arguments": {"path": "README.md"}}},
             headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["error"]["code"] == -32602
    assert "read_file" in body["error"]["message"]

    # The refusal happened before any run started: no run record, no
    # journal entry. A bypass that executed anyway would leave both.
    journals, runs = _journal_rows()
    assert journals == [] and runs == []


def test_mcp_disabled_agent_404_no_run(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    agent = _make_agent(client, h, mcp_enabled=False)
    aid = agent["id"]
    assert agent["mcp_enabled"] is False

    r = _mcp(client, aid, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2025-06-18"}},
             headers=h)
    assert r.status_code == 404, r.text
    r = _mcp(client, aid, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
             headers=h)
    assert r.status_code == 404
    journals, runs = _journal_rows()
    assert journals == [] and runs == []


def test_mcp_unauthenticated_401(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    agent = _make_agent(client, h)
    # Drop the session cookie the register call left in the jar: a
    # truly unauthenticated caller (no cookie, no Bearer) must get
    # 401 from get_current_user, not the CSRF 403 a stale cookie
    # without its header would trigger first.
    client.cookies.clear()
    r = _mcp(client, agent["id"],
             {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401, r.text


def test_mcp_other_account_agent_404(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)

    # Registration closes once the first account exists, so the
    # second account's agent is seeded directly (same pattern as
    # test_agents.test_agent_ownership) — an MCP-enabled agent owned
    # by a ghost user.
    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.models import CustomAgent
        from sqlalchemy import text
        async with AsyncSessionLocal() as db:
            await db.execute(text("PRAGMA foreign_keys=OFF"))
            db.add(CustomAgent(id="otheragent1", user_id="ghost-user-99",
                               name="Theirs",
                               tool_names=json.dumps(["execute_code"]),
                               max_steps=8, mcp_enabled=True))
            await db.commit()
            await db.execute(text("PRAGMA foreign_keys=ON"))

    asyncio.run(_seed())
    r = _mcp(client, "otheragent1",
             {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
             headers=h)
    assert r.status_code == 404, r.text
    journals, runs = _journal_rows()
    assert journals == [] and runs == []


def test_mcp_unknown_method_and_notification(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    agent = _make_agent(client, h)
    aid = agent["id"]

    # P8-GAP-2: resources/list now serves the agent's ui:// app
    # resource (advertised in capabilities above).
    r = _mcp(client, aid, {"jsonrpc": "2.0", "id": 9,
                           "method": "resources/list", "params": {}},
             headers=h)
    resources = r.json()["result"]["resources"]
    assert len(resources) == 1
    assert resources[0]["uri"].startswith("ui://sangam/agent/")
    assert resources[0]["mimeType"] == "text/html;profile=mcp-app"

    # A genuinely unknown method is still method-not-found.
    r = _mcp(client, aid, {"jsonrpc": "2.0", "id": 10,
                           "method": "prompts/list", "params": {}},
             headers=h)
    assert r.json()["error"]["code"] == -32601

    # A bare notification is answered 202 with an empty body.
    r = _mcp(client, aid, {"jsonrpc": "2.0",
                           "method": "notifications/initialized"},
             headers=h)
    assert r.status_code == 202 and r.content == b""

    # Malformed JSON is a JSON-RPC parse error, not a 500.
    r = client.post(f"/mcp/agents/{aid}", content=b"{not json",
                    headers={**h, "Content-Type": "application/json"})
    assert r.status_code == 200
    assert r.json()["error"]["code"] == -32700


def test_mcp_toggle_round_trips_through_agents_api(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth_headers(client)
    agent = _make_agent(client, h, mcp_enabled=False)
    aid = agent["id"]
    r = client.put(f"/api/agents/{aid}", json={
        "name": "MCP Agent", "tool_names": ["execute_code"],
        "max_steps": 8, "mcp_enabled": True}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["mcp_enabled"] is True
    r = _mcp(client, aid, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
             headers=h)
    assert r.status_code == 200
    assert [t["name"] for t in r.json()["result"]["tools"]] == ["execute_code"]
