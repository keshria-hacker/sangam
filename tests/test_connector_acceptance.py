"""Connector programme acceptance (SG-0660–SG-0673, D-CONN-1–D-CONN-12).

Every capability is proven by an executed test against mock connectors
running through the REAL code paths: install via ``POST /connectors``,
OAuth via a LOCAL mock OAuth server (stdlib http.server on 127.0.0.1 —
the callback's real httpx token exchange hits it over real HTTP, no
httpx patching), read/search/action via the real HTTP routes against
in-memory ``MockConnectorBackend``s, permissions enforced server-side,
health via the real endpoint, audit via the real endpoint, multi-app
search via the real endpoint, and the unified tool interface via the
real ``ToolExecutor``.

No external network, no real credentials, no live service is ever
called: live external-service acceptance stays BLOCKED (see the rows'
decision text).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.connector_service import (
    ConnectorItem,
    MockConnectorBackend,
    clear_mock_backends,
    register_mock_backend,
)
from backend.connectors import validate_manifest

# ---------------------------------------------------------------------------
# Local mock OAuth server (D-CONN-1): stands in for the provider.
# ---------------------------------------------------------------------------

class _MockOAuthHandler(BaseHTTPRequestHandler):
    requests: list[dict] = []

    def log_message(self, *args):  # silence stderr noise
        pass

    def do_POST(self):  # noqa: N802 - http.server naming
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode()
        _MockOAuthHandler.requests.append({"path": self.path, "body": raw})
        if self.path != "/token":
            self.send_response(404)
            self.end_headers()
            return
        fields = dict(p.split("=", 1) for p in raw.split("&") if "=" in p)
        if not fields.get("code") or not fields.get("client_id"):
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": "missing code/client_id"}).encode())
            return
        payload = {"access_token": f"mock-access-{fields['code']}",
                   "refresh_token": "mock-refresh",
                   "expires_in": 3600, "token_type": "Bearer"}
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def mock_oauth_server():
    _MockOAuthHandler.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockOAuthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(autouse=True)
def _master_key(monkeypatch):
    from backend.config import settings as _settings
    from backend.security import _get_fernet
    from cryptography.fernet import Fernet

    monkeypatch.setattr(_settings, "MASTER_KEY", Fernet.generate_key().decode())
    _get_fernet.cache_clear()
    monkeypatch.setenv("OAUTH_MOCK_CLIENT_ID", "mock-cid")
    monkeypatch.setenv("OAUTH_MOCK_CLIENT_SECRET", "mock-csecret")
    yield
    clear_mock_backends()


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/conn-acc.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="conn_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client, username):
    """Seed a second account directly: registration is single-account
    (403 once any account exists), so a second account is created in
    the DB and signed in — the pattern from test_provider_keys_scoping.
    Returns a SEPARATE TestClient: logging in on the shared client
    would rotate its session cookie and invalidate the first user's
    CSRF token."""
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    other = TestClient(client.app)
    other.__enter__()
    r = other.post("/api/auth/login",
                   json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    return other, {"Authorization": f"Bearer {data['access_token']}",
                   "X-CSRF-Token": data["csrf_token"]}


def _uniq(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:6]}"


def _manifest(name: str, oauth_base: str, capabilities=("search", "read", "action"),
              permissions=("read", "write")) -> dict:
    return {
        "name": name, "label": f"Mock {name}",
        "authorize_url": f"{oauth_base}/authorize",
        "token_url": f"{oauth_base}/token",
        "scopes": ["read"],
        "permissions": list(permissions),
        "capabilities": list(capabilities),
        "client_id_env": "OAUTH_MOCK_CLIENT_ID",
        "client_secret_env": "OAUTH_MOCK_CLIENT_SECRET",
    }


def _install(client, headers, name, oauth_base, **kwargs):
    r = client.post("/api/connectors", json=_manifest(name, oauth_base, **kwargs), headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _connect(client, headers, name):
    r = client.get(f"/api/connectors/{name}/authorize", headers=headers)
    assert r.status_code == 200, r.text
    state = r.json()["state"]
    r = client.get(f"/api/connectors/{name}/callback",
                   params={"code": "code-123", "state": state})
    assert r.status_code == 200, r.text
    assert r.json()["connected"] is True


def _notes_backend() -> MockConnectorBackend:
    return MockConnectorBackend([
        ConnectorItem(id="n1", title="Sangam launch notes",
                      body="launch plan for Sangam", kind="note"),
        ConnectorItem(id="n2", title="Shopping list",
                      body="oats and coffee", kind="note"),
    ])


def _tasks_backend() -> MockConnectorBackend:
    return MockConnectorBackend([
        ConnectorItem(id="t1", title="Sangam launch checklist",
                      body="ship the connector batch", kind="task"),
    ])


def _setup_connected(client, headers, name, oauth_base, backend, **kwargs):
    _install(client, headers, name, oauth_base, **kwargs)
    register_mock_backend(name, backend)
    _connect(client, headers, name)
    return backend


# ---------------------------------------------------------------------------
# SG-0672: manifest validation (pure)
# ---------------------------------------------------------------------------

def test_manifest_validation_rejects_bad_manifests(mock_oauth_server):
    good = _manifest("goodname", mock_oauth_server)
    assert validate_manifest(good).name == "goodname"
    with pytest.raises(ValueError, match="must be a JSON object"):
        validate_manifest("not-a-dict")
    with pytest.raises(ValueError, match="name must match"):
        validate_manifest({**good, "name": "Bad Name!"})
    with pytest.raises(ValueError, match="name must match"):
        validate_manifest({**good, "name": "a" * 25})
    with pytest.raises(ValueError, match="label must be"):
        validate_manifest({**good, "label": "  "})
    with pytest.raises(ValueError, match="token_url must be"):
        validate_manifest({**good, "token_url": "ftp://x/token"})
    with pytest.raises(ValueError, match="permissions must be"):
        validate_manifest({**good, "permissions": ["admin"]})
    with pytest.raises(ValueError, match="permissions must be"):
        validate_manifest({**good, "permissions": []})
    with pytest.raises(ValueError, match="capabilities must be"):
        validate_manifest({**good, "capabilities": ["delete"]})
    with pytest.raises(ValueError, match="client_id_env must be"):
        validate_manifest({**good, "client_id_env": "lowercase"})
    with pytest.raises(ValueError):
        validate_manifest({"name": "x"})


# ---------------------------------------------------------------------------
# SG-0664: discovery + installation
# ---------------------------------------------------------------------------

def test_install_lists_and_409_and_422(tmp_path, monkeypatch, mock_oauth_server):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    name = _uniq("notes")
    backend = _notes_backend()
    _install(client, h, name, mock_oauth_server)
    register_mock_backend(name, backend)
    r = client.get("/api/connectors", headers=h)
    assert r.status_code == 200, r.text
    entry = next(c for c in r.json()["connectors"] if c["name"] == name)
    assert entry["source"] == "custom"
    assert entry["capabilities"] == ["search", "read", "action"]
    assert entry["permissions"] == ["read", "write"]
    assert entry["granted_permissions"] is None  # not connected yet
    assert entry["connected"] is False
    assert entry["backend"] == "mock"
    # Builtins are still listed with their declared permissions.
    github = next(c for c in r.json()["connectors"] if c["name"] == "github")
    assert github["source"] == "builtin" and github["permissions"] == ["read", "write"]
    # P8-CONN-2: builtins now declare live-backend capabilities.
    assert github["capabilities"] == ["search", "read", "action"]
    # Re-install is a 409; a bad manifest is a 422 naming the reason.
    r = client.post("/api/connectors", json=_manifest(name, mock_oauth_server), headers=h)
    assert r.status_code == 409, r.text
    r = client.post("/api/connectors",
                    json=_manifest(_uniq("bad"), mock_oauth_server, permissions=["admin"]),
                    headers=h)
    assert r.status_code == 422 and "permissions must be" in r.text, r.text


# ---------------------------------------------------------------------------
# SG-0660: OAuth connect through the local mock OAuth server
# ---------------------------------------------------------------------------

def test_oauth_connect_via_local_mock_server(tmp_path, monkeypatch, mock_oauth_server):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    name = _uniq("notes")
    _install(client, h, name, mock_oauth_server)
    register_mock_backend(name, _notes_backend())
    r = client.get(f"/api/connectors/{name}/authorize", headers=h)
    assert r.status_code == 200, r.text
    assert mock_oauth_server + "/authorize" in r.json()["authorize_url"]
    state = r.json()["state"]
    # Wrong state is rejected before any token exchange.
    assert client.get(f"/api/connectors/{name}/callback",
                      params={"code": "x", "state": "bad.state"}).status_code == 403
    assert _MockOAuthHandler.requests == []
    # The real callback performs a real HTTP token exchange with the
    # local mock server — no httpx patching anywhere in this file.
    r = client.get(f"/api/connectors/{name}/callback",
                   params={"code": "code-123", "state": state})
    assert r.status_code == 200, r.text
    # P4-B1 (P1-5): the callback now reports whether the connector's
    # tools registered, so a silent tools failure is visible.
    assert r.json() == {"connected": True, "connector": name, "tools_registered": True}
    assert len(_MockOAuthHandler.requests) == 1
    assert "code=code-123" in _MockOAuthHandler.requests[0]["body"]
    r = client.get("/api/connectors", headers=h)
    entry = next(c for c in r.json()["connectors"] if c["name"] == name)
    assert entry["connected"] is True
    assert entry["granted_permissions"] == ["read", "write"]
    r = client.delete(f"/api/connectors/{name}", headers=h)
    assert r.status_code == 200
    assert client.delete(f"/api/connectors/{name}", headers=h).status_code == 404


# ---------------------------------------------------------------------------
# SG-0661: read + search through the real routes
# ---------------------------------------------------------------------------

def test_search_and_read_through_real_routes(tmp_path, monkeypatch, mock_oauth_server):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    name = _uniq("notes")
    _setup_connected(client, h, name, mock_oauth_server, _notes_backend())
    try:
        r = client.get(f"/api/connectors/{name}/search", params={"q": "sangam"}, headers=h)
        assert r.status_code == 200, r.text
        results = r.json()["results"]
        assert [x["id"] for x in results] == ["n1"]
        assert results[0]["source"] == name  # source attribution (SG-0673)
        assert results[0]["title"] == "Sangam launch notes"
        r = client.get(f"/api/connectors/{name}/search", params={"q": "zzz"}, headers=h)
        assert r.json()["results"] == []
        r = client.get(f"/api/connectors/{name}/items/n2", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["item"]["title"] == "Shopping list"
        assert r.json()["item"]["source"] == name
        assert client.get(f"/api/connectors/{name}/items/nope", headers=h).status_code == 404
        assert client.get("/api/connectors/unknown/search", params={"q": "x"},
                          headers=h).status_code == 404
    finally:
        client.delete(f"/api/connectors/{name}", headers=h)


# ---------------------------------------------------------------------------
# SG-0662: authorized action mutates, read back proves it
# ---------------------------------------------------------------------------

def test_authorized_action_mutates_and_reads_back(tmp_path, monkeypatch, mock_oauth_server):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    name = _uniq("notes")
    _setup_connected(client, h, name, mock_oauth_server, _notes_backend())
    try:
        r = client.post(f"/api/connectors/{name}/actions",
                        json={"action": "archive", "item_id": "n1"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["item"]["archived"] is True
        assert r.json()["item"]["source"] == name
        r = client.get(f"/api/connectors/{name}/items/n1", headers=h)
        assert r.json()["item"]["archived"] is True
        r = client.post(f"/api/connectors/{name}/actions",
                        json={"action": "unarchive", "item_id": "n1"}, headers=h)
        assert r.json()["item"]["archived"] is False
    finally:
        client.delete(f"/api/connectors/{name}", headers=h)


def test_unknown_action_422_and_unsupported_capability_422(tmp_path, monkeypatch,
                                                           mock_oauth_server):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    name = _uniq("notes")
    _setup_connected(client, h, name, mock_oauth_server, _notes_backend())
    try:
        r = client.post(f"/api/connectors/{name}/actions",
                        json={"action": "explode", "item_id": "n1"}, headers=h)
        assert r.status_code == 422, r.text
        # A read-only connector cannot serve actions at all.
        readonly = _uniq("ro")
        _setup_connected(client, h, readonly, mock_oauth_server, _notes_backend(),
                         capabilities=["search", "read"], permissions=["read"])
        try:
            r = client.post(f"/api/connectors/{readonly}/actions",
                            json={"action": "archive", "item_id": "n1"}, headers=h)
            assert r.status_code == 422 and "does not support action" in r.text, r.text
            # ...but its search still works.
            r = client.get(f"/api/connectors/{readonly}/search", params={"q": "sangam"},
                           headers=h)
            assert r.status_code == 200 and len(r.json()["results"]) == 1
        finally:
            client.delete(f"/api/connectors/{readonly}", headers=h)
        # A builtin with no wired backend offers no capability.
        r = client.get("/api/connectors/github/search", params={"q": "x"}, headers=h)
        assert r.status_code == 404  # not connected, so no connection at all
    finally:
        client.delete(f"/api/connectors/{name}", headers=h)


# ---------------------------------------------------------------------------
# SG-0665: per-connector permissions, enforced server-side
# ---------------------------------------------------------------------------

def test_permission_revocation_blocks_search_read_action(tmp_path, monkeypatch,
                                                        mock_oauth_server):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    name = _uniq("notes")
    backend = _setup_connected(client, h, name, mock_oauth_server, _notes_backend())
    try:
        # Revoke read: search + read are 403 and the backend is never called.
        r = client.put(f"/api/connectors/{name}/permissions",
                       json={"permissions": ["write"]}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["granted_permissions"] == ["write"]
        assert client.get(f"/api/connectors/{name}/search", params={"q": "sangam"},
                          headers=h).status_code == 403
        assert client.get(f"/api/connectors/{name}/items/n1", headers=h).status_code == 403
        assert backend.calls["search"] == 0 and backend.calls["read"] == 0
        # Write still works while read is revoked.
        r = client.post(f"/api/connectors/{name}/actions",
                        json={"action": "archive", "item_id": "n1"}, headers=h)
        assert r.status_code == 200, r.text
        assert backend.calls["action"] == 1
        # Revoke write: the action is now 403 and the counter is frozen.
        r = client.put(f"/api/connectors/{name}/permissions",
                       json={"permissions": ["read"]}, headers=h)
        assert r.status_code == 200, r.text
        assert client.post(f"/api/connectors/{name}/actions",
                           json={"action": "archive", "item_id": "n1"},
                           headers=h).status_code == 403
        assert backend.calls["action"] == 1
        # Widening beyond the declared set is a 422 and stores nothing.
        r = client.put(f"/api/connectors/{name}/permissions",
                       json={"permissions": ["read", "admin"]}, headers=h)
        assert r.status_code == 422, r.text
        r = client.get("/api/connectors", headers=h)
        entry = next(c for c in r.json()["connectors"] if c["name"] == name)
        assert entry["granted_permissions"] == ["read"]
        # Restoring the full set works again.
        r = client.put(f"/api/connectors/{name}/permissions",
                       json={"permissions": ["read", "write"]}, headers=h)
        assert r.status_code == 200, r.text
        assert client.get(f"/api/connectors/{name}/search", params={"q": "sangam"},
                          headers=h).status_code == 200
    finally:
        client.delete(f"/api/connectors/{name}", headers=h)


# ---------------------------------------------------------------------------
# SG-0667: connection health monitoring
# ---------------------------------------------------------------------------

def test_health_healthy_degraded_unavailable(tmp_path, monkeypatch, mock_oauth_server):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    name = _uniq("notes")
    backend = _setup_connected(client, h, name, mock_oauth_server, _notes_backend())
    try:
        r = client.get(f"/api/connectors/{name}/health", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "healthy"
        assert r.json()["checks"] == {"configured": True, "connected": True,
                                      "token_present": True, "backend_reachable": True}
        assert r.json()["backend"] == "mock"
        assert "mock-access" not in r.text  # no token material in health
        backend.available = False
        r = client.get(f"/api/connectors/{name}/health", headers=h)
        assert r.json()["status"] == "unavailable"
        assert r.json()["checks"]["backend_reachable"] is False
        backend.available = True
    finally:
        client.delete(f"/api/connectors/{name}", headers=h)
    r = client.get(f"/api/connectors/{name}/health", headers=h)
    assert r.json()["status"] == "degraded"
    assert r.json()["checks"]["connected"] is False
    assert client.get("/api/connectors/unknown/health", headers=h).status_code == 404


# ---------------------------------------------------------------------------
# SG-0669: connector-specific, owner-scoped audit logs
# ---------------------------------------------------------------------------

def test_connector_audit_owner_scoped(tmp_path, monkeypatch, mock_oauth_server):
    client = _api_client(tmp_path, monkeypatch)
    h1 = _auth(client, "conn_user_a")
    client2, h2 = _second_auth(client, "conn_user_b")
    name = _uniq("notes")
    _setup_connected(client, h1, name, mock_oauth_server, _notes_backend())
    try:
        client.get(f"/api/connectors/{name}/search", params={"q": "sangam"}, headers=h1)
        client.get(f"/api/connectors/{name}/items/n1", headers=h1)
        client.post(f"/api/connectors/{name}/actions",
                    json={"action": "archive", "item_id": "n1"}, headers=h1)
        # One denied attempt, then the audit must show it too.
        client.put(f"/api/connectors/{name}/permissions",
                   json={"permissions": ["read"]}, headers=h1)
        assert client.post(f"/api/connectors/{name}/actions",
                           json={"action": "archive", "item_id": "n1"},
                           headers=h1).status_code == 403
        r = client.get(f"/api/connectors/{name}/audit", headers=h1)
        assert r.status_code == 200, r.text
        actions = [row["action"] for row in r.json()["audit"]]
        for expected in ("connector.search", "connector.read", "connector.action",
                         "connector.permissions_changed", "connector.permission_denied"):
            assert expected in actions, actions
        assert all(a.startswith("connector.") for a in actions)  # no provider_key.* rows
        assert all(name in row["summary"] for row in r.json()["audit"])
        assert "mock-access" not in r.text  # no token material in audit
        # The second account sees none of the first account's rows.
        r = client2.get(f"/api/connectors/{name}/audit", headers=h2)
        assert r.status_code == 200, r.text
        assert r.json()["audit"] == []
    finally:
        client.delete(f"/api/connectors/{name}", headers=h1)


# ---------------------------------------------------------------------------
# SG-0670 + SG-0673: multi-app search, permission-aware, source-attributed
# ---------------------------------------------------------------------------

def test_multi_app_search_sources_and_exclusions(tmp_path, monkeypatch, mock_oauth_server):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    notes = _uniq("notes")
    tasks = _uniq("tasks")
    notes_backend = _setup_connected(client, h, notes, mock_oauth_server, _notes_backend())
    tasks_backend = _setup_connected(client, h, tasks, mock_oauth_server, _tasks_backend())
    try:
        r = client.get("/api/connectors/search", params={"q": "sangam"}, headers=h)
        assert r.status_code == 200, r.text
        results = r.json()["results"]
        assert sorted(x["source"] for x in results) == sorted([notes, tasks])
        assert sorted(x["id"] for x in results) == ["n1", "t1"]
        assert r.json()["connectors"] == sorted([notes, tasks]) or set(
            r.json()["connectors"]) == {notes, tasks}
        assert r.json()["errors"] == []
        # A disconnected connector contributes nothing.
        assert client.delete(f"/api/connectors/{tasks}", headers=h).status_code == 200
        r = client.get("/api/connectors/search", params={"q": "sangam"}, headers=h)
        assert [x["source"] for x in r.json()["results"]] == [notes]
        assert tasks_backend.calls["search"] == 1  # not called again
        # Reconnect it, revoke read on notes: notes drops out.
        _connect(client, h, tasks)
        client.put(f"/api/connectors/{notes}/permissions",
                   json={"permissions": ["write"]}, headers=h)
        r = client.get("/api/connectors/search", params={"q": "sangam"}, headers=h)
        assert [x["source"] for x in r.json()["results"]] == [tasks]
        assert notes_backend.calls["search"] == 2  # not called again
        # One backend failing is recorded, never fatal.
        client.put(f"/api/connectors/{notes}/permissions",
                   json={"permissions": ["read", "write"]}, headers=h)
        tasks_backend.available = False
        r = client.get("/api/connectors/search", params={"q": "sangam"}, headers=h)
        assert [x["source"] for x in r.json()["results"]] == [notes]
        assert r.json()["errors"] == [{"connector": tasks, "error": "mock backend unavailable"}]
        tasks_backend.available = True
    finally:
        client.delete(f"/api/connectors/{notes}", headers=h)
        client.delete(f"/api/connectors/{tasks}", headers=h)


# ---------------------------------------------------------------------------
# SG-0671: unified tool interface — same registry + executor as builtins/MCP
# ---------------------------------------------------------------------------

def test_connector_tools_via_executor(tmp_path, monkeypatch, mock_oauth_server):
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import registry
    from backend.tools.schemas import ToolCall

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    name = _uniq("notes")
    backend = _setup_connected(client, h, name, mock_oauth_server, _notes_backend())
    try:
        # Connect registered the tools in the global registry.
        for capability in ("search", "read", "action"):
            assert registry.get(f"connector_{name}_{capability}") is not None
        result = asyncio.run(ToolExecutor().execute(ToolCall(
            id="c1", name=f"connector_{name}_search", arguments={"query": "sangam"})))
        assert result.is_error is False, result.content
        assert result.data["results"][0]["id"] == "n1"
        assert result.data["results"][0]["source"] == name
        result = asyncio.run(ToolExecutor().execute(ToolCall(
            id="c2", name=f"connector_{name}_action",
            arguments={"action": "archive", "item_id": "n1"})))
        assert result.is_error is False, result.content
        assert result.data["archived"] is True
        assert backend.calls["action"] == 1
        # A permission-denied tool call errors through the service path.
        client.put(f"/api/connectors/{name}/permissions",
                   json={"permissions": ["read"]}, headers=h)
        result = asyncio.run(ToolExecutor().execute(ToolCall(
            id="c3", name=f"connector_{name}_action",
            arguments={"action": "archive", "item_id": "n1"})))
        assert result.is_error is True
        assert "write" in (result.error or "")
        assert backend.calls["action"] == 1  # never invoked
    finally:
        client.delete(f"/api/connectors/{name}", headers=h)
    # Disconnect unregisters the tools again.
    for capability in ("search", "read", "action"):
        assert registry.get(f"connector_{name}_{capability}") is None


def test_disconnect_removes_connection_and_tools(tmp_path, monkeypatch, mock_oauth_server):
    from backend.tools.registry import registry

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    name = _uniq("notes")
    _setup_connected(client, h, name, mock_oauth_server, _notes_backend())
    assert registry.get(f"connector_{name}_search") is not None
    r = client.delete(f"/api/connectors/{name}", headers=h)
    assert r.status_code == 200
    assert registry.get(f"connector_{name}_search") is None
    r = client.get("/api/connectors", headers=h)
    entry = next(c for c in r.json()["connectors"] if c["name"] == name)
    assert entry["connected"] is False and entry["granted_permissions"] is None
    assert client.get(f"/api/connectors/{name}/search", params={"q": "x"},
                      headers=h).status_code == 404
    assert client.delete(f"/api/connectors/{name}", headers=h).status_code == 404
