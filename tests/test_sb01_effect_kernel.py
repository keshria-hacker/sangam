"""SB-01 (SAFE-0 Batch 1 slice): effect/approval kernel.

Law under test: email never auto-sends, AI automations never
auto-activate, delete/publish/spend/send always ask (blanket
allow_always/automatic never cover them), approvals bind to the
server-computed exact effect, claim-before-effect idempotency,
disabled run-trigger webhook does not fire, paired devices cannot
mint credentials, defaults are off, scheduler state is truthful,
restore quarantines authority, stale settings PUT cannot silently
reset safety keys.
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
    EffectClaimStore,
    classify_tool_effect,
    effect_summary,
    paired_device_allows,
    verify_approval_binding,
    workflow_effect_binding,
    workflow_send_effects,
)
from backend.permission_policy import DEFAULT_POLICY  # noqa: E402

SEND_DEF = {"nodes": [{"id": "m", "type": "email", "config": {
    "to": "a@example.com", "subject": "hi", "body": "x",
    "mode": "send", "confirm_send": True}}], "edges": []}
DRAFT_DEF = {"nodes": [{"id": "m", "type": "email", "config": {
    "to": "a@example.com", "subject": "hi", "body": "x",
    "mode": "draft"}}], "edges": []}


# --- kernel unit -----------------------------------------------------------

def test_floor_classification():
    assert classify_tool_effect("delete_note") == "delete"
    assert classify_tool_effect("publish_artifact") == "publish"
    assert classify_tool_effect("generate_image") == "spend"
    assert classify_tool_effect("run_workflow") == "spend"
    assert classify_tool_effect("create_automation") == "send"
    assert classify_tool_effect("set_workflow_enabled",
                                {"enabled": True}) == "send"
    assert classify_tool_effect("set_workflow_enabled",
                                {"enabled": False}) is None
    assert classify_tool_effect("set_workflow_enabled", {}) == "send"
    assert classify_tool_effect("run_bash",
                                {"command": "rm ./build"}) == "delete"
    assert classify_tool_effect("run_bash",
                                {"command": "git push origin x"}) == "publish"
    assert classify_tool_effect("run_bash", {"command": "ls"}) is None
    assert classify_tool_effect("email_create_draft") is None
    assert classify_tool_effect("mcp_delete_record") == "delete"
    assert classify_tool_effect("connector_send_message") == "send"
    assert classify_tool_effect("web_search") == "send"  # SB-08 egress
    assert classify_tool_effect(None) == "send"  # fail closed


def test_never_always_floor_beats_blanket_policies():
    for tool, args in [("delete_note", {}), ("publish_artifact", {}),
                       ("generate_image", {}), ("run_automation_now", {}),
                       ("create_workflow", {})]:
        for kwargs in ({"stored_choice": "allow_always"},
                       {"approval_policy": "automatic"},
                       {"approval_policy": "automatic",
                        "stored_choice": "allow_always"},
                       {"require_approval": []}):
            decision = DEFAULT_POLICY.evaluate(tool, args, **kwargs)
            assert decision.decision == "ask", (tool, kwargs)
            assert decision.rule_id.startswith("never-always/")
    # Non-floor tools keep their old blanket behaviour.
    assert DEFAULT_POLICY.evaluate(
        "create_note", {}, stored_choice="allow_always").decision == "allow"
    # SB-08: web egress joined the floor (send).
    assert DEFAULT_POLICY.evaluate(
        "web_search", {}, approval_policy="automatic").decision == "ask"
    # Deny still wins over the floor.
    assert DEFAULT_POLICY.evaluate(
        "delete_note", {}, stored_choice="deny_always").decision == "deny"


def test_approval_binding_is_exact_and_redacted():
    summary = effect_summary(
        "delete_note", {"id": "n1", "api_key": "sekrit-value"})
    assert "sekrit-value" not in summary.summary
    assert verify_approval_binding(
        summary.binding_hash, "delete_note",
        {"id": "n1", "api_key": "sekrit-value"})
    # Edited effect does not verify; junk fails closed.
    assert not verify_approval_binding(
        summary.binding_hash, "delete_note", {"id": "n2"})
    assert not verify_approval_binding("nope", "delete_note", {"id": "n1"})
    assert not verify_approval_binding(None, "delete_note", {"id": "n1"})


def test_claim_before_effect():
    store = EffectClaimStore()
    assert store.claim("k1", "h1") == "claimed"
    assert store.claim("k1", "h1") == "duplicate"
    assert store.claim("k1", "h2") == "conflict"
    store.release("k1")
    assert store.claim("k1", "h2") == "claimed"
    store.complete("k1")
    store.release("k1")  # completed claims never release
    assert store.claim("k1", "h2") == "duplicate"
    assert store.claim("", "h") == "conflict"


def test_workflow_send_effects_and_binding():
    assert [e["node"] for e in workflow_send_effects(SEND_DEF)] == ["m"]
    assert workflow_send_effects(DRAFT_DEF) == []
    assert workflow_send_effects({"nodes": [{"id": "n", "type": "notify",
        "config": {"channel": "inbox", "title": "t"}}]}) == []
    assert workflow_send_effects({"nodes": [{"id": "n", "type": "notify",
        "config": {"channel": "webhook", "url": "https://x.example",
                   "title": "t"}}]})
    assert workflow_send_effects({"nodes": [{"id": "h",
        "type": "http_request",
        "config": {"method": "GET", "url": "https://x.example"}}]}) == []
    assert workflow_send_effects({"nodes": [{"id": "h",
        "type": "http_request",
        "config": {"method": "POST", "url": "https://x.example"}}]})
    assert workflow_send_effects("junk")  # fail closed
    binding = workflow_effect_binding(SEND_DEF)
    assert "a@example.com" in binding.summary
    changed = {"nodes": [{"id": "m", "type": "email", "config": {
        "to": "b@example.com", "subject": "hi", "body": "x",
        "mode": "send", "confirm_send": True}}], "edges": []}
    assert workflow_effect_binding(changed).binding_hash != \
        binding.binding_hash


def test_paired_device_scope_unit():
    assert not paired_device_allows("POST", "/api/security/api-tokens")
    assert not paired_device_allows("DELETE", "/api/security/api-tokens/x")
    assert not paired_device_allows("POST", "/api/devices/pairing/y/approve")
    assert not paired_device_allows("PUT", "/api/permissions/tools/delete_note")
    assert not paired_device_allows("POST", "/api/approvals/z/always")
    # RAJ-A: credential inventory is owner-session only,
    # like its POST/DELETE doors.
    assert not paired_device_allows("GET", "/api/security/api-tokens")
    assert paired_device_allows("POST", "/api/chats")
    assert paired_device_allows("POST", "/api/approvals/z/decide")
    assert not paired_device_allows(None, "/api/chats")


# --- API anchors -----------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/sb01-test.db")
    reset_engine_for_testing()
    engine = get_engine()

    async def _create():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="sb01_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_workflow_default_off_and_send_ack(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    # Born off, even with send steps.
    r = client.post("/api/workflows", json={
        "name": "sender", "definition": SEND_DEF}, headers=h)
    assert r.status_code == 201, r.text
    wf = r.json()
    assert wf["enabled"] is False
    assert wf["scheduler_enabled"] is False
    assert wf["effectively_enabled"] is False
    # Arming without the exact ack refuses and names the effect.
    r = client.put(f"/api/workflows/{wf['id']}", json={
        "name": "sender", "definition": SEND_DEF, "enabled": True},
        headers=h)
    assert r.status_code == 422, r.text
    assert "a@example.com" in r.json()["detail"]
    # Wrong ack refuses; exact ack arms.
    ack = workflow_effect_binding(SEND_DEF).binding_hash
    r = client.put(f"/api/workflows/{wf['id']}", json={
        "name": "sender", "definition": SEND_DEF, "enabled": True,
        "effect_ack_hash": "0" * 64}, headers=h)
    assert r.status_code == 422
    r = client.put(f"/api/workflows/{wf['id']}", json={
        "name": "sender", "definition": SEND_DEF, "enabled": True,
        "effect_ack_hash": ack}, headers=h)
    assert r.status_code == 200 and r.json()["enabled"] is True
    # Draft-only workflow arms without an ack.
    r = client.post("/api/workflows", json={
        "name": "drafter", "definition": DRAFT_DEF, "enabled": True},
        headers=h)
    assert r.status_code == 201 and r.json()["enabled"] is True


def test_workflow_restore_quarantines(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    ack = workflow_effect_binding(SEND_DEF).binding_hash
    r = client.post("/api/workflows", json={
        "name": "sender", "definition": SEND_DEF, "enabled": True,
        "effect_ack_hash": ack}, headers=h)
    wf = r.json()
    # Edit to draft-only (snapshots the send version), still armed.
    r = client.put(f"/api/workflows/{wf['id']}", json={
        "name": "sender", "definition": DRAFT_DEF, "enabled": True},
        headers=h)
    assert r.status_code == 200 and r.json()["enabled"] is True
    versions = client.get(
        f"/api/workflows/{wf['id']}/versions", headers=h).json()
    version_id = versions["versions"][0]["id"]
    r = client.post(
        f"/api/workflows/{wf['id']}/versions/{version_id}/restore",
        headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False  # authority not revived


def test_automation_default_off_scheduler_truth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", json={
        "name": "brief", "trigger": "daily", "action": "briefing",
        "config": {"include": ["tasks"]}}, headers=h)
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]
    got = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert got["enabled"] is False
    assert got["scheduler_enabled"] is False
    assert got["effectively_enabled"] is False


def test_permissions_allow_always_floor_refused(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.put("/api/permissions/tools/delete_note",
                   json={"choice": "allow_always"}, headers=h)
    assert r.status_code == 422
    r = client.put("/api/permissions/tools/create_note",
                   json={"choice": "allow_always"}, headers=h)
    assert r.status_code == 200


def test_disabled_run_trigger_webhook_and_idempotency(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", json={
        "name": "brief", "trigger": "daily", "action": "briefing",
        "config": {"include": ["tasks"]}, "enabled": True}, headers=h)
    auto_id = r.json()["id"]
    r = client.post("/api/run-triggers", json={
        "name": "hook", "kind": "webhook",
        "target_kind": "automation", "target_id": auto_id}, headers=h)
    hook = r.json()
    raw = hook["webhook_token"]
    from backend.main import create_app
    from fastapi.testclient import TestClient

    outside = TestClient(create_app())
    url = f"/api/run-triggers/{hook['id']}/webhook?token={raw}"
    # Disabled: public webhook must not fire (workflow webhook twin).
    assert outside.post(url).status_code == 409
    # Enable, then fire once; idempotent re-delivery does not re-fire.
    r = client.put(f"/api/run-triggers/{hook['id']}", json={
        "name": "hook", "kind": "webhook",
        "target_kind": "automation", "target_id": auto_id,
        "enabled": True}, headers=h)
    assert r.status_code == 200, r.text
    key = {"Idempotency-Key": "sb01-delivery-1"}
    assert outside.post(url, headers=key).status_code == 201
    assert outside.post(url, headers=key).status_code == 409


def test_paired_device_cannot_mint_pat(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    cur = client.get("/api/user/settings", headers=h).json()["settings"]
    r = client.put("/api/user/settings",
                   json={"settings": {**cur, "LAN_ENABLED": True}},
                   headers=h)
    assert r.status_code == 200, r.text

    async def _plant_device():
        from datetime import UTC, datetime, timedelta

        from backend.database import AsyncSessionLocal
        from backend.lan_pairing import PairedDevice
        from backend.models import User
        from backend.token_hash import hash_token
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User).where(
                User.username == "sb01_user"))).scalars().first()
            db.add(PairedDevice(
                id="dev-sb01", user_id=user.id, device_name="phone",
                token_hash=hash_token("sb01-device-token"),
                expires_at=datetime.now(UTC) + timedelta(days=30)))
            await db.commit()

    asyncio.run(_plant_device())
    device_h = {"Authorization": "Bearer sb01-device-token"}
    # Ordinary read works; credential minting is refused.
    assert client.get("/api/automations",
                      headers=device_h).status_code == 200
    r = client.post("/api/security/api-tokens", json={
        "name": "phone-minted", "scopes": ["admin-lite"]},
        headers=device_h)
    assert r.status_code == 403, r.text
    # Owner session can still mint.
    r = client.post("/api/security/api-tokens", json={
        "name": "owner-minted", "scopes": ["read"]}, headers=h)
    assert r.status_code == 201, r.text


def test_settings_put_omission_keeps_safety_keys(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    cur = client.get("/api/user/settings", headers=h).json()["settings"]
    r = client.put("/api/user/settings", json={
        "settings": {**cur, "LAN_ENABLED": True,
                     "requireApproval": ["write_file"]}}, headers=h)
    assert r.status_code == 200, r.text
    # Stale window omits the safety keys: they must not reset.
    r = client.put("/api/user/settings",
                   json={"settings": {}}, headers=h)
    assert r.status_code == 200, r.text
    got = client.get("/api/user/settings", headers=h).json()["settings"]
    assert got.get("LAN_ENABLED") is True
    assert got.get("requireApproval") == ["write_file"]
