"""P8-BIG-1: MCP catalogue, delegate surface, code-agent guarantee,
OpenSearch suggestions, egress beyond chat turns."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch, name="p8big1.db"):
    import backend.ledgers  # noqa: F401 — registers tables
    import backend.mcp_catalogue  # noqa: F401
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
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
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------------- MCP catalogue

def test_mcp_catalogue_add_approve_connect(tmp_path, monkeypatch):
    from backend.mcp import bridge

    connected = {}

    async def fake_register(cfg):
        connected[cfg.name] = cfg
        return 3

    async def fake_unregister(name, *, owner_key):
        assert connected[name].owner_key == owner_key
        connected.pop(name)
        return True

    monkeypatch.setattr(bridge, "register_mcp_server", fake_register)
    monkeypatch.setattr(bridge, "unregister_mcp_server", fake_unregister)

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "mcpuser")

    cat = client.get("/api/mcp-catalogue", headers=h)
    assert cat.status_code == 200
    ids = {e["id"] for e in cat.json()["catalogue"]}
    assert {"filesystem", "fetch", "github"} <= ids

    # Add from catalogue: created disabled, nothing connected.
    resp = client.post("/api/mcp-servers/from-catalogue", headers=h, json={
        "catalogue_id": "filesystem", "values": {"folder": "/tmp/docs"}})
    assert resp.status_code == 201, resp.text
    srv = resp.json()
    assert srv["enabled"] is False and srv["connected"] is False
    assert "/tmp/docs" in srv["approval_target"]
    assert "download:" in srv["approval_target"]
    assert "(pinned)" in srv["approval_target"]
    assert connected == {}

    # Wrong approval text is refused; still nothing runs.
    bad = client.post(f"/api/mcp-servers/{srv['id']}/enable", headers=h,
                      json={"confirm": "npx something-else"})
    assert bad.status_code == 422
    assert connected == {}

    # Exact approval connects.
    ok = client.post(f"/api/mcp-servers/{srv['id']}/enable", headers=h,
                     json={"confirm": srv["approval_target"]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["enabled"] is True and ok.json()["tool_count"] == 3
    assert "filesystem" in connected

    # Editing what runs disables + disconnects until re-approved.
    upd = client.put(f"/api/mcp-servers/{srv['id']}", headers=h, json={
        "command": ["npx", "-y", "@modelcontextprotocol/server-filesystem@2.5.0", "/tmp/other"]})
    assert upd.status_code == 200, upd.text
    assert upd.json()["enabled"] is False and upd.json()["approved"] is False
    assert connected == {}


def test_mcp_custom_validation_and_secret_hiding(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "p8big1b.db")
    h = _auth(client, "mcpuser2")

    # Launcher allowlist.
    bad = client.post("/api/mcp-servers", headers=h, json={
        "name": "evil", "transport": "stdio", "command": ["bash", "-c", "id"]})
    assert bad.status_code == 422

    # Plain http off-machine refused; localhost allowed.
    bad2 = client.post("/api/mcp-servers", headers=h, json={
        "name": "remote", "transport": "http", "url": "http://example.com/mcp"})
    assert bad2.status_code == 422
    ok = client.post("/api/mcp-servers", headers=h, json={
        "name": "local", "transport": "http", "url": "http://localhost:8765/mcp",
        "env": {"MY_API_KEY": "super-secret-value"}})
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["env_keys"] == ["MY_API_KEY"]
    assert "super-secret-value" not in json.dumps(body)

    listed = client.get("/api/mcp-servers", headers=h).json()["servers"]
    assert "super-secret-value" not in json.dumps(listed)


def test_mcp_owner_isolation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "p8big1c.db")
    h1 = _auth(client, "owner1")
    resp = client.post("/api/mcp-servers/from-catalogue", headers=h1,
                       json={"catalogue_id": "time"})
    srv = resp.json()

    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="owner2", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())
    h2 = _auth(client, "owner2")
    assert client.get("/api/mcp-servers", headers=h2).json()["servers"] == []
    assert client.post(f"/api/mcp-servers/{srv['id']}/enable", headers=h2,
                       json={"confirm": srv["approval_target"]}).status_code == 404
    assert client.delete(f"/api/mcp-servers/{srv['id']}", headers=h2).status_code == 404


# ------------------------------------------------------------- delegate + egress

def test_delegate_runs_in_background_and_records_egress(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "p8big1d.db")
    client.__enter__()  # keep the portal loop alive for the bg task
    h = _auth(client, "delegateuser")

    agent = client.post("/api/agents", headers=h, json={
        "name": "Helper", "system_prompt": "Be helpful.",
        "model_id": "mock::smoke-test", "tool_names": []})
    assert agent.status_code in (200, 201), agent.text
    agent_id = agent.json()["id"]

    resp = client.post(f"/api/agents/{agent_id}/delegate", headers=h,
                       json={"task": "Say hello"})
    assert resp.status_code == 202, resp.text
    run_id = resp.json()["run_id"]
    assert run_id

    deadline = time.time() + 30
    status = "running"
    while time.time() < deadline:
        runs = client.get("/api/delegated-runs", headers=h).json()["runs"]
        mine = [r for r in runs if r["id"] == run_id]
        assert mine, runs
        status = mine[0]["status"]
        if status != "running":
            break
        time.sleep(0.3)
    assert status in ("done", "error"), status

    # Egress ledger has an agent-run record (beyond chat turns).
    events = client.get("/api/ledgers/egress/events", headers=h)
    assert events.status_code == 200, events.text
    payload = events.json()
    rows = payload.get("events") or payload.get("items") or []
    assert any(r.get("run_kind") == "agent" and r.get("run_ref") == run_id
               for r in rows), rows


# ------------------------------------------------------------- code-agent guarantee

def _fake_loop(steps):
    async def fake_run_agent(task, model_id, db, **kwargs):
        for step in steps:
            yield step
    return fake_run_agent


def test_guarantee_shell_edit_triggers_gate_and_done_states_outcome(tmp_path, monkeypatch):
    import backend.code_agent as ca

    (tmp_path / "package.json").write_text(json.dumps(
        {"scripts": {"test": "true"}}), encoding="utf-8")
    steps = [
        ca.AgentStep(kind="tool_call", content="", tool_name="run_bash",
                     tool_args={"command": "sed -i s/a/b/ app.py"}),
        ca.AgentStep(kind="answer", content="All done."),
    ]
    monkeypatch.setattr(ca, "run_agent", _fake_loop(steps))

    async def collect():
        return [s async for s in ca.run_code_agent(
            "fix it", "mock::smoke-test", None, workspace_root=tmp_path)]

    out = asyncio.run(collect())
    kinds = [s.kind for s in out]
    assert "test_gate" in kinds, kinds
    gate = next(s for s in out if s.kind == "test_gate")
    assert gate.tool_args["status"] == "passed"
    done = out[-1]
    assert done.kind == "done"
    assert "Tests: passed" in done.content


def test_guarantee_untested_and_no_workspace_are_stated(tmp_path, monkeypatch):
    import backend.code_agent as ca

    steps = [
        ca.AgentStep(kind="tool_call", content="", tool_name="write_file"),
        ca.AgentStep(kind="answer", content="Done."),
    ]
    monkeypatch.setattr(ca, "run_agent", _fake_loop(steps))

    async def collect(root):
        return [s async for s in ca.run_code_agent(
            "fix it", "mock::smoke-test", None, workspace_root=root)]

    # No declared test command -> untested, stated in done.
    out = asyncio.run(collect(tmp_path))
    gate = next(s for s in out if s.kind == "test_gate")
    assert gate.tool_args["status"] == "untested"
    assert "Tests: not run" in out[-1].content

    # Edited with no workspace -> explicit untested gate step.
    out2 = asyncio.run(collect(None))
    gate2 = next(s for s in out2 if s.kind == "test_gate")
    assert gate2.tool_args["status"] == "untested"
    assert gate2.tool_args["reason"] == "no_workspace"
    assert "Tests: not run" in out2[-1].content


# ------------------------------------------------------------- OpenSearch suggestions

def test_opensearch_suggestions_owner_only(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch, "p8big1e.db")

    # Anonymous: empty, never data.
    anon = client.get("/api/opensearch-suggest", params={"q": "backup"})
    assert anon.status_code == 200
    assert anon.json() == ["backup", []]

    _auth(client, "searchuser")
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, User
    from sqlalchemy import select

    async def seed_chat():
        async with AsyncSessionLocal() as db:
            uid = await db.scalar(select(User.id).where(
                User.username == "searchuser"))
            db.add(Chat(id="abc123abc123", title="Backup plan for photos",
                        owner_id=uid, model="mock::smoke-test"))
            await db.commit()

    asyncio.run(seed_chat())

    xml = client.get("/api/opensearch.xml")
    assert "opensearch-suggest" in xml.text
    assert 'rel="suggestions"' in xml.text

    # Cookie-authenticated browser request gets own titles.
    cookies = {c.name: c.value for c in client.cookies.jar}
    resp = client.get("/api/opensearch-suggest", params={"q": "backup"},
                      cookies=cookies)
    assert resp.status_code == 200
    assert resp.json()[0] == "backup"
    assert any("Backup plan" in s for s in resp.json()[1]), resp.json()
