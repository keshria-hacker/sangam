"""P47-WORKFLOW-AGENT (REQ-C P0, worst gap #1): workflow tools.

The assistant can create/edit/run/test the 46-step workflow graph
from a prompt: draft-first (never auto-activate), approval on
activate/delete/spend/edit/run/test, exactly-once + budget reserve
where spend, undo (delete draft / restore previous definition),
visible activity + result-card data, weak/local-model friendly
(strict small schemas, shape-slip repair, deterministic
pre-routing). Mock/fixture evidence only — no live-provider claim.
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

NEW_READ = {"get_workflow"}
NEW_WRITE = {"create_workflow", "update_workflow",
             "set_workflow_enabled", "delete_workflow",
             "run_workflow", "test_workflow_node"}
CHAT_GATED_NEW = {"update_workflow", "set_workflow_enabled",
                  "delete_workflow", "run_workflow",
                  "test_workflow_node"}

DEFN = {"nodes": [
    {"id": "start", "type": "trigger", "config": {"kind": "manual"}},
    {"id": "say", "type": "text",
     "config": {"template": "Hello {{input.name}}"}},
    {"id": "shout", "type": "transform",
     "config": {"op": "upper", "source": "nodes.say"}},
], "edges": [{"from": "start", "to": "say"},
             {"from": "say", "to": "shout"}]}


def _api_client(tmp_path, monkeypatch, db_name="p47wf.db"):
    import backend.models  # noqa: F401
    import backend.workflow_models  # noqa: F401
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


def _setup(tmp_path, monkeypatch, db_name, username="p47_user"):
    client = _api_client(tmp_path, monkeypatch, db_name)
    headers = _auth(client, username)
    return client, headers, _owner_id(username)


# ---------------------------------------------------------------------------
# Registration: every registry in sync, tiers, gates, undo coverage
# ---------------------------------------------------------------------------

def test_tools_registered_everywhere_with_tiers():
    from backend.agent_runtime.tool_audit import audit_tool_surface
    from backend.capability_orchestration import BUILTIN_TOOL_NAMES
    from backend.code_agent import CHAT_AGENT_TOOLS
    from backend.permission_policy import (
        DEFAULT_APPROVAL_TOOLS,
        PERMISSION_MATRIX,
    )
    from backend.providers import CHAT_APPROVAL_TOOLS
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS
    from backend.tools.undo import UNDO_SPECS

    names = set(registry.list_all())
    assert names >= NEW_READ | NEW_WRITE
    assert len(names) == 94  # 65 + P47 workflow x7 + surface/settings x5 + what_needs_me + P48 undo x2 + delegate x4 + night x2 (merged) + P50-JARVIS x4 + P51-JARVIS x4
    assert frozenset(names) == BUILTIN_TOOL_NAMES
    assert set(PERMISSION_MATRIX) == names
    assert set(TOOL_RESULT_SCHEMAS) == names
    assert set(CHAT_AGENT_TOOLS) >= NEW_READ | NEW_WRITE
    for tool in NEW_READ:
        assert PERMISSION_MATRIX[tool] == "allow", tool
        assert registry.get(tool).read_only is True, tool
    for tool in NEW_WRITE:
        assert PERMISSION_MATRIX[tool] == "ask", tool
        assert tool in DEFAULT_APPROVAL_TOOLS, tool
        assert registry.get(tool).read_only is False, tool
        assert registry.get(tool).requires_confirmation is True, tool
        # Every mutating tool declares undo or honest cannot-undo.
        assert tool in UNDO_SPECS, tool
    # Chat gate: activate/delete/spend/edit/run/test wait for Allow;
    # creating a draft (off) and reading run live with undo.
    assert set(CHAT_APPROVAL_TOOLS) >= CHAT_GATED_NEW
    assert "create_workflow" not in CHAT_APPROVAL_TOOLS
    assert "get_workflow" not in CHAT_APPROVAL_TOOLS
    audit = audit_tool_surface()
    verdicts = {t["name"]: t["verdict"] for t in audit["tools"]}
    for tool in NEW_READ | NEW_WRITE:
        assert verdicts[tool] == "keep", tool


def test_deterministic_pre_routing_offers_workflow_tools():
    from backend.capability_orchestration import detect_capability_signals

    cases = {
        "Make a workflow that summarises my calendar":
            "explicit_create_workflow",
        "Run my morning workflow": "explicit_run_workflow",
        "Turn on my morning workflow":
            "explicit_set_workflow_enabled",
        "Delete my old workflow": "explicit_delete_workflow",
        "Edit my workflow to add a step": "explicit_update_workflow",
        "Test this step with sample input":
            "explicit_test_workflow_node",
    }
    for prompt, signal in cases.items():
        signals = detect_capability_signals(prompt, None, None)
        assert signals.get(signal) is True, (prompt, signal)
    # A signalless prompt offers none of them.
    signals = detect_capability_signals("Hello, how are you?", None, None)
    assert not any(signals.get(s) for s in cases.values())


# ---------------------------------------------------------------------------
# Create: draft-first, never auto-activate, validation, weak shapes
# ---------------------------------------------------------------------------

def test_create_draft_off_even_when_enabled_true(tmp_path, monkeypatch):
    from backend.tools.feature_tools import create_workflow_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p47a.db")
    out = _run_as(owner, create_workflow_handler(
        name="Morning", definition=DEFN, trigger="weekdays@08:00",
        enabled=True))
    assert out["ok"] is True, out
    wf = out["workflow"]
    assert wf["enabled"] is False  # never auto-activates
    assert wf["node_count"] == 3
    assert "ignored" in out["note"]
    # No webhook secret ever reaches the model.
    assert "webhook" not in str(out)
    # Visible in the real API, still off.
    rows = client.get("/api/workflows", headers=headers).json()
    mine = [w for w in rows["workflows"] if w["id"] == wf["id"]]
    assert mine and mine[0]["enabled"] is False


def test_create_invalid_definition_saves_nothing(tmp_path, monkeypatch):
    from backend.tools.feature_tools import create_workflow_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p47b.db")
    out = _run_as(owner, create_workflow_handler(
        name="Broken", definition={"nodes": [
            {"id": "x", "type": "nope", "config": {}}], "edges": []}))
    assert "error" in out and "nothing was saved" in out["error"]
    rows = client.get("/api/workflows", headers=headers).json()
    assert rows["workflows"] == []
    # Neither definition nor description: plain teachable error.
    out = _run_as(owner, create_workflow_handler(name="Empty"))
    assert "error" in out


def test_create_weak_model_shapes_repaired(tmp_path, monkeypatch):
    """Mini-model-shaped calls: steps/connections, numeric ids,
    cased types, config as a JSON string, edge pairs."""
    from backend.tools.feature_tools import create_workflow_handler

    _client, _headers, owner = _setup(tmp_path, monkeypatch, "p47c.db")
    weak = {"steps": [
        {"id": 1, "type": "Trigger", "config": '{"kind": "manual"}'},
        {"id": 2, "type": "text", "config": {"template": "hi"}},
    ], "connections": [[1, 2]]}
    # Edge endpoints numeric too — repaired before validation.
    out = _run_as(owner, create_workflow_handler(
        name="Weak", definition=weak))
    assert out["ok"] is True, out
    assert out["workflow"]["enabled"] is False
    assert out["workflow"]["steps"] == [
        {"id": "1", "type": "trigger"}, {"id": "2", "type": "text"}]


def test_create_by_description_exactly_once(tmp_path, monkeypatch):
    """Description drafting reuses ai_assist, saves OFF, and a keyed
    retry replays instead of drafting/spending/creating again."""
    from backend import llm, workflows
    from backend.tools.feature_tools import create_workflow_handler

    client, headers, owner = _setup(tmp_path, monkeypatch, "p47d.db")
    calls = {"draft": 0}

    async def fake_default_model(db, user_id=None):
        return "ollama::qwen2.5:0.5b"  # local: never cap-refused

    async def fake_ai_assist(mode, description, definition=None,
                             db=None, user_id=None):
        calls["draft"] += 1
        assert mode == "draft"
        return {"mode": mode, "name": "Drafted", "definition": DEFN,
                "saved": False, "activated": False}

    monkeypatch.setattr(llm, "default_model_id", fake_default_model)
    monkeypatch.setattr(workflows, "ai_assist", fake_ai_assist)

    kwargs = {"description": "every weekday summarise my calendar",
              "idempotency_key": "p47-draft-1"}
    first = _run_as(owner, create_workflow_handler(**kwargs))
    assert first["ok"] is True, first
    assert first["workflow"]["enabled"] is False
    assert first["drafted_from_description"] is True
    second = _run_as(owner, create_workflow_handler(**kwargs))
    assert second["ok"] is True, second
    assert second.get("deduplicated") is True
    assert second["workflow"]["id"] == first["workflow"]["id"]
    assert calls["draft"] == 1  # spent once
    rows = client.get("/api/workflows", headers=headers).json()
    assert len(rows["workflows"]) == 1  # created once


def test_create_by_description_no_model_honest(tmp_path, monkeypatch):
    from backend import llm
    from backend.tools.feature_tools import create_workflow_handler

    _client, _headers, owner = _setup(tmp_path, monkeypatch, "p47e.db")

    async def no_model(db, user_id=None):
        return None

    monkeypatch.setattr(llm, "default_model_id", no_model)
    out = _run_as(owner, create_workflow_handler(
        description="do a thing every morning"))
    assert "No model is connected" in out["error"]


# ---------------------------------------------------------------------------
# Update + undo restore; enabled untouched
# ---------------------------------------------------------------------------

def test_update_snapshots_and_undo_restores(tmp_path, monkeypatch):
    from backend.tools.feature_tools import (
        create_workflow_handler,
        get_workflow_handler,
        update_workflow_handler,
    )
    from backend.tools.undo import undo_descriptor

    client, headers, owner = _setup(tmp_path, monkeypatch, "p47f.db")
    created = _run_as(owner, create_workflow_handler(
        name="Flow", definition=DEFN))
    wf_id = created["workflow"]["id"]

    new_defn = {"nodes": [
        {"id": "start", "type": "trigger",
         "config": {"kind": "manual"}},
        {"id": "say", "type": "text", "config": {"template": "Changed"}},
    ], "edges": [{"from": "start", "to": "say"}]}
    out = _run_as(owner, update_workflow_handler(
        workflow_id=wf_id, definition=new_defn))
    assert out["ok"] is True, out
    assert out["workflow"]["enabled"] is False  # edit never activates
    assert out["workflow"]["version"] == 2
    assert out["previous_version"] == 1
    assert out["diff"]["removed_nodes"] == ["shout"]

    # Undo descriptor is a real restore route; using it (as the
    # result card does) puts the previous definition back.
    descriptor = undo_descriptor("update_workflow", out)
    assert descriptor["kind"] == "restore"
    assert descriptor["method"] == "POST"
    resp = client.post(f"/api{descriptor['path']}",
                       headers=headers, json={})
    assert resp.status_code == 200, resp.text
    restored = _run_as(owner, get_workflow_handler(wf_id))
    assert restored["definition"] == DEFN
    assert restored["workflow"]["enabled"] is False


def test_create_undo_deletes_draft(tmp_path, monkeypatch):
    from backend.tools.feature_tools import create_workflow_handler
    from backend.tools.undo import undo_descriptor

    client, headers, owner = _setup(tmp_path, monkeypatch, "p47g.db")
    created = _run_as(owner, create_workflow_handler(
        name="Draft", definition=DEFN))
    descriptor = undo_descriptor("create_workflow", created)
    # P48-UNDO: the card Undo now POSTs the journal entry
    # (exactly-once), which deletes the draft.
    assert descriptor["kind"] == "restore"
    assert descriptor["method"] == "POST"
    assert descriptor["path"].startswith("/undo/")
    resp = client.post(f"/api{descriptor['path']}", headers=headers)
    assert resp.status_code == 200, resp.text
    rows = client.get("/api/workflows", headers=headers).json()
    assert rows["workflows"] == []


# ---------------------------------------------------------------------------
# Activation approval: denial prevents activation, approval allows
# ---------------------------------------------------------------------------

def test_approval_denial_prevents_activation(tmp_path, monkeypatch):
    from backend.agent_runtime.approval import CHANNEL
    from backend.database import AsyncSessionLocal
    from backend.providers import _chat_approval
    from backend.tools.feature_tools import (
        create_workflow_handler,
        get_workflow_handler,
        set_workflow_enabled_handler,
    )

    _client, _headers, owner = _setup(tmp_path, monkeypatch, "p47h.db")
    created = _run_as(owner, create_workflow_handler(
        name="Gate", definition=DEFN, trigger="daily@08:00"))
    wf_id = created["workflow"]["id"]

    async def _gated(decide_approved):
        """Mirror the provider loop: handler runs only if allowed."""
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
                name="set_workflow_enabled",
                arguments={"workflow_id": wf_id, "enabled": True},
                id=f"c-{decide_approved}")
            allowed = await _chat_approval(call, db=db, user_id=owner)
        await task
        if allowed:
            from backend.auth import tool_owner_id
            token = tool_owner_id.set(owner)
            try:
                await set_workflow_enabled_handler(wf_id, True)
            finally:
                tool_owner_id.reset(token)
        return allowed

    assert asyncio.run(_gated(False)) is False
    state = _run_as(owner, get_workflow_handler(wf_id))
    assert state["workflow"]["enabled"] is False  # denial held

    assert asyncio.run(_gated(True)) is True
    state = _run_as(owner, get_workflow_handler(wf_id))
    assert state["workflow"]["enabled"] is True
    assert state["workflow"]["next_run"] is not None


# ---------------------------------------------------------------------------
# Run + test node: outcome, exactly-once, budget refusal, owner scope
# ---------------------------------------------------------------------------

def test_run_workflow_outcome_and_exactly_once(tmp_path, monkeypatch):
    from backend.tools.feature_tools import (
        create_workflow_handler,
        get_workflow_handler,
        run_workflow_handler,
    )

    client, headers, owner = _setup(tmp_path, monkeypatch, "p47i.db")
    created = _run_as(owner, create_workflow_handler(
        name="Run me", definition=DEFN))
    wf_id = created["workflow"]["id"]
    # SB-02: disabled means disabled — switch it on to run it.
    from backend.tools.feature_tools import set_workflow_enabled_handler

    # Lane C: a model step is a spend effect, so the agent cannot
    # arm it (an agent approval is not the owner's exact-effect
    # acknowledgement); the owner arms it in the UI with the ack.
    refused = _run_as(owner, set_workflow_enabled_handler(wf_id, True))
    assert "error" in refused, refused
    preview = client.get(f"/api/workflows/{wf_id}/effect-preview",
                         headers=headers).json()
    armed = client.put(f"/api/workflows/{wf_id}", headers=headers,
                       json={"name": "Spendy", "definition": spend_defn,
                             "trigger": "manual", "enabled": True,
                             "effect_ack_hash":
                                 preview["effect_ack_hash"]})
    assert armed.status_code == 200, armed.text

    out = _run_as(owner, run_workflow_handler(
        workflow_id=wf_id, input={"name": "Abhi"},
        idempotency_key="p47-run-1"))
    assert out["ok"] is True, out
    assert out["run"]["status"] == "succeeded", out
    assert out["run"]["output"]["shout"] == "HELLO ABHI"
    # Running once does not change the on/off state.
    state = _run_as(owner, get_workflow_handler(wf_id))
    assert state["workflow"]["enabled"] is True

    again = _run_as(owner, run_workflow_handler(
        workflow_id=wf_id, input={"name": "Abhi"},
        idempotency_key="p47-run-1"))
    assert again["run"]["id"] == out["run"]["id"]
    assert again["run"]["deduplicated"] is True
    runs = client.get(f"/api/workflows/{wf_id}/runs",
                      headers=headers).json()["runs"]
    assert len(runs) == 1  # executed exactly once


def test_run_budget_refusal_spends_nothing(tmp_path, monkeypatch):
    from backend import run_guardrails as guardrails
    from backend.tools.feature_tools import (
        create_workflow_handler,
        run_workflow_handler,
    )

    client, headers, owner = _setup(tmp_path, monkeypatch, "p47j.db")
    spend_defn = {"nodes": [
        {"id": "ask", "type": "llm",
         "config": {"prompt": "hi", "model": "openai::gpt-4o"}},
    ], "edges": []}
    created = _run_as(owner, create_workflow_handler(
        name="Spendy", definition=spend_defn))
    wf_id = created["workflow"]["id"]
    from backend.tools.feature_tools import set_workflow_enabled_handler

    # Lane C: a model step is a spend effect, so the agent cannot
    # arm it (an agent approval is not the owner's exact-effect
    # acknowledgement); the owner arms it in the UI with the ack.
    refused = _run_as(owner, set_workflow_enabled_handler(wf_id, True))
    assert "error" in refused, refused
    preview = client.get(f"/api/workflows/{wf_id}/effect-preview",
                         headers=headers).json()
    armed = client.put(f"/api/workflows/{wf_id}", headers=headers,
                       json={"name": "Spendy", "definition": spend_defn,
                             "trigger": "manual", "enabled": True,
                             "effect_ack_hash":
                                 preview["effect_ack_hash"]})
    assert armed.status_code == 200, armed.text

    async def refuse(*args, **kwargs):
        return SimpleNamespace(
            allowed=False, reservation_ids=(),
            reason="Budget cap reached.")

    monkeypatch.setattr(guardrails, "reserve_budget", refuse)
    out = _run_as(owner, run_workflow_handler(workflow_id=wf_id))
    assert "Budget cap reached" in out["error"]
    runs = client.get(f"/api/workflows/{wf_id}/runs",
                      headers=headers).json()["runs"]
    assert runs == []  # nothing ran


def test_test_workflow_node_saved_and_object(tmp_path, monkeypatch):
    from backend.tools.feature_tools import (
        create_workflow_handler,
        test_workflow_node_handler,
    )

    _client, _headers, owner = _setup(tmp_path, monkeypatch, "p47k.db")
    created = _run_as(owner, create_workflow_handler(
        name="Steps", definition=DEFN))
    wf_id = created["workflow"]["id"]

    out = _run_as(owner, test_workflow_node_handler(
        workflow_id=wf_id, node_id="say", input={"name": "Abhi"}))
    assert out["ok"] is True, out
    assert out["result"]["status"] == "succeeded"
    assert out["result"]["output"] == "Hello Abhi"

    out = _run_as(owner, test_workflow_node_handler(
        node={"id": "t", "type": "text",
              "config": {"template": "abc"}}))
    assert out["ok"] is True, out
    assert out["result"]["output"] == "abc"

    out = _run_as(owner, test_workflow_node_handler(
        workflow_id=wf_id, node_id="missing"))
    assert "no step" in out["error"]
    out = _run_as(owner, test_workflow_node_handler(
        node={"id": "x", "type": "nope", "config": {}}))
    assert "error" in out and "Nothing ran" in out["error"]


def test_test_spend_node_exactly_once(tmp_path, monkeypatch):
    from backend import llm, workflows
    from backend.tools.feature_tools import test_workflow_node_handler

    _client, _headers, owner = _setup(tmp_path, monkeypatch, "p47l.db")
    calls = {"test": 0}

    async def fake_default_model(db, user_id=None):
        return "ollama::qwen2.5:0.5b"

    async def fake_test_single_node(node, run_input, node_outputs=None,
                                    db=None, user_id=None):
        calls["test"] += 1
        return {"status": "succeeded", "output": "model said hi",
                "error": None}

    monkeypatch.setattr(llm, "default_model_id", fake_default_model)
    monkeypatch.setattr(workflows, "test_single_node",
                        fake_test_single_node)
    kwargs = {
        "node": {"id": "ask", "type": "llm",
              "config": {"prompt": "hi"}},
        "idempotency_key": "p47-test-1"}
    first = _run_as(owner, test_workflow_node_handler(**kwargs))
    assert first["ok"] is True, first
    second = _run_as(owner, test_workflow_node_handler(**kwargs))
    assert second["ok"] is True, second
    assert second.get("deduplicated") is True
    assert calls["test"] == 1  # spend step tested exactly once


def test_owner_scoping_and_delete(tmp_path, monkeypatch):
    from backend.tools.feature_tools import (
        create_workflow_handler,
        delete_workflow_handler,
        get_workflow_handler,
        run_workflow_handler,
        set_workflow_enabled_handler,
        update_workflow_handler,
    )

    _client, _headers, owner = _setup(tmp_path, monkeypatch, "p47m.db")
    created = _run_as(owner, create_workflow_handler(
        name="Mine", definition=DEFN))
    wf_id = created["workflow"]["id"]
    other = "someone-else"
    for coro in (
            get_workflow_handler(wf_id),
            update_workflow_handler(workflow_id=wf_id, name="Hacked"),
            set_workflow_enabled_handler(wf_id, True),
            run_workflow_handler(workflow_id=wf_id),
            delete_workflow_handler(wf_id)):
        out = _run_as(other, coro)
        assert "not found" in out["error"].lower(), out
    # No owner at all: honest refusal, never a silent write.
    out = asyncio.run(create_workflow_handler(
        name="Anon", definition=DEFN))
    assert "signed-in" in out["error"]

    out = _run_as(owner, delete_workflow_handler(wf_id))
    assert out["ok"] is True and out["deleted"]["name"] == "Mine"
    out = _run_as(owner, get_workflow_handler(wf_id))
    assert "not found" in out["error"].lower()


def test_executor_mini_model_call_with_undo_and_card_data(
        tmp_path, monkeypatch):
    """Through the real executor: argument repair, result shape,
    undo descriptor attached for the result card."""
    from backend.auth import tool_owner_id
    from backend.tools import builtin  # noqa: F401 — registers tools
    from backend.tools.executor import executor
    from backend.tools.schemas import ToolCall

    _client, _headers, owner = _setup(tmp_path, monkeypatch, "p47n.db")

    async def _call():
        token = tool_owner_id.set(owner)
        try:
            return await executor.execute(ToolCall(
                id="mini-1", name="create_workflow",
                arguments={"name": "Mini", "definition": DEFN,
                           "enabled": True}))
        finally:
            tool_owner_id.reset(token)

    result = asyncio.run(_call())
    assert result.is_error is False, result.content
    assert result.data["workflow"]["enabled"] is False
    # P48-UNDO: journal-backed one-click undo.
    assert result.data["undo"]["kind"] == "restore"
    assert result.data["undo"]["path"].startswith("/undo/")
