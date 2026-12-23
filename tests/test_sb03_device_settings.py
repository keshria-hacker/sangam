"""SB-03 (SAFE-0): paired-device full scope reduction, settings
PUT stale-value CAS, dangerous-capability default audit.

Law under test: a paired phone is not the owner session — blanket
approvals, workflow/automation arming, settings authority,
provider keys/budgets, publishing, host code execution and bulk
export are refused with plain 403s (including via the /api/v1
mirror), while ordinary use and the owner session are unaffected.
A settings save that names a stale base revision conflicts (409,
nothing stored); omission keeps the legacy save and the
omission-carry law. Dangerous settings defaults are pinned by
scripts/audit_settings_defaults.py.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.effect_kernel import (  # noqa: E402
    paired_device_allows,
    paired_device_refusal,
)

REFUSED = [
    # Blanket approvals.
    ("PUT", "/api/permissions/tools/run_bash"),
    ("POST", "/api/approvals/x/always"),
    ("PUT", "/api/connectors/foo/permissions"),
    ("POST", "/api/connectors/foo/import"),
    # Workflow/automation arming and planting.
    ("POST", "/api/workflows"),
    ("PUT", "/api/workflows/x"),
    ("DELETE", "/api/workflows/x"),
    ("POST", "/api/workflows/import-bundle"),
    ("POST", "/api/workflows/x/versions/y/restore"),
    ("PUT", "/api/workflows/external/config"),
    ("POST", "/api/automations"),
    ("PUT", "/api/automations/x"),
    ("POST", "/api/run-triggers"),
    ("POST", "/api/automation-integrations"),
    # Settings authority / provider keys / budgets.
    ("PUT", "/api/settings/providers/openai/key"),
    ("DELETE", "/api/settings/providers/openai/key"),
    ("PUT", "/api/budgets"),
    ("POST", "/api/run-budgets"),
    ("PUT", "/api/night/settings"),
    ("PUT", "/api/telling/settings"),
    ("POST", "/api/gateway/config"),
    # Publishing / sharing.
    ("POST", "/api/distribution/pages"),
    ("POST", "/api/distribution/pages/x/republish"),
    ("PUT", "/api/chats/x/share"),
    ("POST", "/api/skills/creator/publish"),
    ("POST", "/api/artifacts/x/signed-url"),
    # Host code execution / install.
    ("POST", "/api/chat/code-run"),
    ("POST", "/api/code-agent/run"),
    ("POST", "/api/code-agent/workspace/run"),
    ("POST", "/api/code-agent/git/pr"),
    ("POST", "/api/extensions/foo/enable"),
    ("POST", "/api/mcp-servers"),
    ("POST", "/api/skills/import/install"),
    # Bulk/secret export, reads included.
    ("GET", "/api/user/data-export"),
    ("POST", "/api/user/data-import"),
    ("GET", "/api/backups"),
    ("POST", "/api/backups/run"),
    ("GET", "/api/workflows/x/bundle"),
    ("GET", "/api/memory/export"),
    # The /api/v1 mirror must not widen scope.
    ("POST", "/api/v1/security/api-tokens"),
    ("PUT", "/api/v1/workflows/x"),
    ("GET", "/api/v1/user/data-export"),
]

ALLOWED = [
    ("POST", "/api/chats"),
    ("GET", "/api/chats"),
    ("POST", "/api/approvals/x/decide"),
    ("POST", "/api/approvals/x/answer"),
    ("POST", "/api/workflows/x/run"),
    ("POST", "/api/workflows/x/runs/y/cancel"),
    ("POST", "/api/automations/x/run"),
    ("GET", "/api/workflows"),
    ("GET", "/api/user/settings"),
    ("PUT", "/api/user/settings"),  # authority keys judged in-handler
    ("GET", "/api/budgets"),
    ("POST", "/api/budgets/preflight"),
    ("GET", "/api/settings/providers"),
    ("GET", "/api/security/api-tokens"),
    ("GET", "/api/code-agent/git/status"),
    ("POST", "/api/artifacts"),
    ("GET", "/api/chats/x/export"),
]


def test_paired_refusal_table_unit():
    for method, path in REFUSED:
        reason = paired_device_refusal(method, path)
        assert reason, (method, path)
        assert not paired_device_allows(method, path)
    for method, path in ALLOWED:
        assert paired_device_allows(method, path), (method, path)
    assert not paired_device_allows(None, "/api/chats")
    assert not paired_device_allows("POST", None)


def test_settings_defaults_audit_clean():
    spec = importlib.util.spec_from_file_location(
        "audit_settings_defaults",
        _ROOT / "scripts" / "audit_settings_defaults.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows, problems = module.audit()
    assert problems == []
    assert len(rows) == len(module.SETTINGS_TABLE) >= 181
    # The SB-03 flip: MCP writes ask by default, everywhere.
    assert module.SETTINGS_TABLE["requireApproval"]["default"] == [
        "write_file", "run_bash", "mcp_write"]
    for rel in ("mainfiles/frontend/js/shared/settings_schema.js",
                "mainfiles/frontend/js/shared/settings_core.js"):
        assert "mcp_write" in (_ROOT / rel).read_text(encoding="utf-8")


# --- API anchors -----------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/sb03-test.db")
    reset_engine_for_testing()
    engine = get_engine()

    async def _create():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="sb03_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _paired(client, h, username="sb03_user"):
    cur = client.get("/api/user/settings", headers=h).json()["settings"]
    r = client.put("/api/user/settings",
                   json={"settings": {**cur, "LAN_ENABLED": True}},
                   headers=h)
    assert r.status_code == 200, r.text

    async def _plant():
        from datetime import UTC, datetime, timedelta

        from backend.database import AsyncSessionLocal
        from backend.lan_pairing import PairedDevice
        from backend.models import User
        from backend.token_hash import hash_token
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User).where(
                User.username == username))).scalars().first()
            db.add(PairedDevice(
                id="dev-sb03", user_id=user.id, device_name="phone",
                token_hash=hash_token("sb03-device-token"),
                expires_at=datetime.now(UTC) + timedelta(days=30)))
            await db.commit()

    asyncio.run(_plant())
    return {"Authorization": "Bearer sb03-device-token"}


def test_paired_device_scope_api(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    device_h = _paired(client, h)
    # The phone has no browser session cookie; drop the test
    # client's jar so device calls authenticate by token alone.
    client.cookies.clear()
    # Ordinary use still works from the phone.
    assert client.get("/api/automations",
                      headers=device_h).status_code == 200
    # Each refused class: plain 403 naming the phone limit.
    for method, path, body in [
        ("POST", "/api/workflows",
         {"name": "x", "definition": {"nodes": [], "edges": []}}),
        ("PUT", "/api/budgets", {}),
        ("PUT", "/api/settings/providers/openai/key",
         {"api_key": "sk-test"}),
        ("POST", "/api/chat/code-run", {"code": "print(1)"}),
        ("GET", "/api/user/data-export", None),
        ("POST", "/api/v1/security/api-tokens",
         {"name": "x", "scopes": ["read"]}),
    ]:
        r = client.request(method, path, json=body, headers=device_h)
        assert r.status_code == 403, (method, path, r.text)
        assert "paired phone" in r.json()["detail"]
    # Settings authority judged by changed keys: ordinary theme
    # change passes, LAN/approval authority does not.
    cur = client.get("/api/user/settings",
                     headers=device_h).json()["settings"]
    r = client.put("/api/user/settings",
                   json={"settings": {**cur, "theme": "dark"}},
                   headers=device_h)
    assert r.status_code == 200, r.text
    r = client.put("/api/user/settings",
                   json={"settings": {**cur, "theme": "dark",
                                      "requireApproval": []}},
                   headers=device_h)
    assert r.status_code == 403, r.text
    assert "requireApproval" in r.json()["detail"]
    # Owner session unaffected by all of the above.
    r = client.post("/api/workflows", json={
        "name": "owner",
        "definition": {"nodes": [{"id": "m", "type": "email",
                                  "config": {
                                      "to": "a@example.com",
                                      "subject": "hi", "body": "x",
                                      "mode": "draft"}}],
                       "edges": []}},
        headers=h)
    assert r.status_code == 201, r.text
    assert client.get("/api/user/data-export",
                      headers=h).status_code == 200


def test_settings_put_cas(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    got = client.get("/api/user/settings", headers=h).json()
    revision = got["revision"]
    assert revision
    # Matching base revision saves and returns the new revision.
    r = client.put("/api/user/settings", json={
        "settings": {**got["settings"], "theme": "dark"},
        "base_revision": revision}, headers=h)
    assert r.status_code == 200, r.text
    new_revision = r.json()["revision"]
    assert new_revision and new_revision != revision
    # The now-stale revision conflicts plainly; nothing is stored.
    r = client.put("/api/user/settings", json={
        "settings": {**got["settings"], "theme": "light"},
        "base_revision": revision}, headers=h)
    assert r.status_code == 409, r.text
    assert "another window" in r.json()["detail"]
    got = client.get("/api/user/settings", headers=h).json()
    assert got["settings"]["theme"] == "dark"
    assert got["revision"] == new_revision
    # If-Match carries the same CAS; stale header conflicts too.
    r = client.put("/api/user/settings", json={
        "settings": {**got["settings"], "theme": "light"}},
        headers={**h, "If-Match": f'"{revision}"'})
    assert r.status_code == 409, r.text
    r = client.put("/api/user/settings", json={
        "settings": {**got["settings"], "theme": "light"}},
        headers={**h, "If-Match": f'"{new_revision}"'})
    assert r.status_code == 200, r.text
    # Omission keeps the legacy save, and omission-carry still
    # protects safety keys from a stale empty blob.
    cur = client.get("/api/user/settings", headers=h).json()["settings"]
    r = client.put("/api/user/settings", json={
        "settings": {**cur, "LAN_ENABLED": True}}, headers=h)
    assert r.status_code == 200, r.text
    r = client.put("/api/user/settings",
                   json={"settings": {}}, headers=h)
    assert r.status_code == 200, r.text
    got = client.get("/api/user/settings", headers=h).json()["settings"]
    assert got.get("LAN_ENABLED") is True
