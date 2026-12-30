"""SB-02 (SAFE-0 Batch 1 remainder): workflow execution approval
+ disabled-means-disabled.

Law under test: an already-armed workflow's send steps fire only
under the persisted owner ack bound to the exact current send
effects (scheduled/unattended included); a switched-off workflow
or automation does not run via owner run/app/bulk/replay/rerun/
resume/redirect/run-now; playground/test-node send steps need the
exact ack; the enable-toggle preview names recipient/destination.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.effect_kernel import (  # noqa: E402
    workflow_effect_binding,
    workflow_send_authorized,
)

SEND_DEF = {"nodes": [{"id": "m", "type": "email", "config": {
    "to": "a@example.com", "subject": "hi", "body": "x",
    "mode": "send", "confirm_send": True}}], "edges": []}
TEXT_DEF = {"nodes": [{"id": "t", "type": "text", "config": {
    "template": "hello"}}], "edges": []}
NOTIFY_DEF = {"nodes": [{"id": "n", "type": "notify", "config": {
    "channel": "webhook", "url": "https://hooks.example/x",
    "title": "t", "message": "m"}}], "edges": []}


def _ack(definition):
    return workflow_effect_binding(definition).binding_hash


# --- kernel / engine gate --------------------------------------------------

def test_send_authorized_exact_only():
    assert workflow_send_authorized(TEXT_DEF, None)
    assert workflow_send_authorized(SEND_DEF, _ack(SEND_DEF))
    assert not workflow_send_authorized(SEND_DEF, None)
    assert not workflow_send_authorized(SEND_DEF, "0" * 64)
    edited = {"nodes": [{"id": "m", "type": "email", "config": {
        "to": "b@example.com", "subject": "hi", "body": "x",
        "mode": "send", "confirm_send": True}}], "edges": []}
    assert not workflow_send_authorized(edited, _ack(SEND_DEF))
    # Runtime bookkeeping / canvas position do not invalidate.
    moved = {"nodes": [{**SEND_DEF["nodes"][0], "x": 99, "y": 42}],
             "edges": [],
             "settings": {"_trigger_state": "fingerprint"}}
    assert workflow_send_authorized(moved, _ack(SEND_DEF))


def test_execute_definition_refuses_unacked_send():
    from backend.workflows import WorkflowError, execute_definition

    async def _run():
        try:
            await execute_definition(SEND_DEF, {})
        except WorkflowError as exc:
            return str(exc)
        return ""

    refusal = asyncio.run(_run())
    assert "a@example.com" in refusal
    assert "nothing was sent" in refusal


def test_execute_definition_pinned_send_needs_no_ack():
    from backend.workflows import execute_definition

    pinned = {"nodes": [{**SEND_DEF["nodes"][0],
                         "pinned_output": {"id": "mock"}}],
              "edges": []}
    outputs, results, error = asyncio.run(
        execute_definition(pinned, {}))
    assert error is None
    assert results["m"]["pinned"] is True


def test_test_single_node_send_needs_ack():
    from backend.workflows import WorkflowError, test_single_node

    async def _run():
        try:
            await test_single_node(SEND_DEF["nodes"][0], {})
        except WorkflowError as exc:
            return str(exc)
        return ""

    assert "a@example.com" in asyncio.run(_run())


# --- API anchors -----------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/sb02-test.db")
    reset_engine_for_testing()
    engine = get_engine()

    async def _create():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="sb02_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _make(client, h, name, definition, *, enabled=False, ack=None):
    body = {"name": name, "definition": definition,
            "enabled": enabled}
    if ack:
        body["effect_ack_hash"] = ack
    r = client.post("/api/workflows", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_disabled_workflow_run_paths_refuse(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    wf = _make(client, h, "off-flow", TEXT_DEF)
    assert wf["enabled"] is False
    for path, body in [
            (f"/api/workflows/{wf['id']}/run", {"input": {}}),
            (f"/api/workflows/{wf['id']}/bulk-run",
             {"inputs": [{}]}),
            (f"/api/workflows/{wf['id']}/app/run",
             {"inputs": {}})]:
        r = client.post(path, json=body, headers=h)
        assert r.status_code == 409, (path, r.text)
        assert "switched off" in r.json()["detail"]


def test_enabled_text_workflow_runs_and_replay_disabled_refuses(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    wf = _make(client, h, "on-flow", TEXT_DEF, enabled=True)
    r = client.post(f"/api/workflows/{wf['id']}/run",
                    json={"input": {}}, headers=h)
    assert r.status_code == 202, r.text
    run_id = r.json()["id"]
    # Switch off: replay/rerun/resume refuse, nothing executes.
    r = client.put(f"/api/workflows/{wf['id']}", json={
        "name": "on-flow", "definition": TEXT_DEF,
        "enabled": False}, headers=h)
    assert r.status_code == 200
    for path in [f"/api/workflows/{wf['id']}/runs/{run_id}/replay",
                 f"/api/workflows/{wf['id']}/runs/{run_id}/rerun-changed",
                 f"/api/workflows/{wf['id']}/runs/{run_id}/resume"]:
        r = client.post(path, json={}, headers=h)
        assert r.status_code == 409, (path, r.text)


def test_armed_send_persists_ack_and_preview_names_recipient(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    wf = _make(client, h, "sender", SEND_DEF)
    preview = client.get(
        f"/api/workflows/{wf['id']}/effect-preview",
        headers=h).json()
    assert "a@example.com" in preview["summary"]
    assert preview["effect_ack_hash"] == _ack(SEND_DEF)
    assert preview["effect_ack_current"] is False
    r = client.put(f"/api/workflows/{wf['id']}", json={
        "name": "sender", "definition": SEND_DEF, "enabled": True,
        "effect_ack_hash": preview["effect_ack_hash"]}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["effect_ack_current"] is True
    # Editing the recipient while armed without a fresh ack refuses.
    edited = {"nodes": [{"id": "m", "type": "email", "config": {
        "to": "b@example.com", "subject": "hi", "body": "x",
        "mode": "send", "confirm_send": True}}], "edges": []}
    r = client.put(f"/api/workflows/{wf['id']}", json={
        "name": "sender", "definition": edited, "enabled": True},
        headers=h)
    assert r.status_code == 422
    assert "b@example.com" in r.json()["detail"]


def test_legacy_armed_without_ack_send_refuses_at_execution(
        tmp_path, monkeypatch):
    """A workflow armed before SB-02 (enabled, no stored ack) must
    not send unattended: the run fails closed naming the effect."""
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    wf = _make(client, h, "legacy", SEND_DEF, enabled=True,
               ack=_ack(SEND_DEF))

    async def _strip_ack():
        from backend.database import AsyncSessionLocal
        from backend.models import Workflow

        async with AsyncSessionLocal() as db:
            row = await db.get(Workflow, wf["id"])
            row.effect_ack_hash = None
            await db.commit()

    asyncio.run(_strip_ack())
    got = client.get(f"/api/workflows/{wf['id']}", headers=h).json()
    assert got["enabled"] is True
    assert got["effect_ack_current"] is False
    r = client.post(f"/api/workflows/{wf['id']}/run",
                    json={"input": {}}, headers=h)
    assert r.status_code == 202, r.text
    run = client.get(
        f"/api/workflows/{wf['id']}/runs/{r.json()['id']}",
        headers=h).json()
    assert run["status"] == "failed", run
    assert "a@example.com" in (run["error"] or "")


def test_playground_and_test_node_send_need_ack(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/workflows/playground/step", json={
        "definition": NOTIFY_DEF, "input": {}, "steps": 1},
        headers=h)
    assert r.status_code == 422, r.text
    assert "hooks.example" in r.json()["detail"]
    r = client.post("/api/workflows/test-node", json={
        "node": NOTIFY_DEF["nodes"][0], "input": {}}, headers=h)
    assert r.status_code == 422, r.text
    assert "hooks.example" in r.json()["detail"]
    # Definition preview gives the exact ack for the confirm dialog.
    preview = client.post("/api/workflows/effect-preview", json={
        "definition": NOTIFY_DEF}, headers=h).json()
    assert preview["effect_ack_hash"] == _ack(NOTIFY_DEF)


def test_disabled_automation_run_now_refuses(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", json={
        "name": "brief", "trigger": "daily", "action": "briefing",
        "config": {"include": ["tasks"]}}, headers=h)
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]
    r = client.post(f"/api/automations/{auto_id}/run", json={},
                    headers=h)
    assert r.status_code == 409, r.text
    assert "switched off" in r.json()["detail"]
