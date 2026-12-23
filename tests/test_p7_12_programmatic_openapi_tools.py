"""P7-12: sandboxed programmatic tool calling + OpenAPI tool import."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401 — registers tables
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p712.db")
    monkeypatch.setattr(settings, "MASTER_KEY", Fernet.generate_key().decode())
    from backend import security
    security._get_fernet.cache_clear()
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


def _auth_other(client, username):
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(seed())
    return _auth(client, username)


SPEC = {
    "openapi": "3.0.3",
    "info": {"title": "Weather Box", "version": "1.2"},
    "paths": {
        "/ping": {"get": {"operationId": "ping", "summary": "Health",
                          "responses": {"200": {"description": "ok"}}}},
        "/cities/{city}": {"get": {
            "operationId": "getCity", "summary": "One city",
            "parameters": [
                {"name": "city", "in": "path", "required": True,
                 "schema": {"type": "string"}},
                {"name": "units", "in": "query",
                 "schema": {"type": "string", "enum": ["c", "f"]}}],
            "responses": {"200": {"description": "ok"}}}},
        "/notes": {"post": {
            "operationId": "addNote", "summary": "Add a note",
            "requestBody": {"required": True, "content": {
                "application/json": {"schema": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"]}}}},
            "responses": {"201": {"description": "made"}}}},
        "/notes/{id}": {"delete": {
            "operationId": "deleteNote",
            "parameters": [{"name": "id", "in": "path", "required": True,
                            "schema": {"type": "string"}}],
            "responses": {"204": {"description": "gone"}}}},
    },
}


class _MockToolServer:
    def __init__(self):
        self.seen = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code, payload):
                body = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                outer.seen.append(("GET", self.path,
                                   self.headers.get("Authorization")))
                if self.path == "/openapi.json":
                    spec = dict(SPEC)
                    spec["servers"] = [{"url": outer.base}]
                    return self._reply(200, spec)
                if self.path == "/redir":
                    self.send_response(302)
                    self.send_header("Location", "/openapi.json")
                    self.end_headers()
                    return
                if self.path.startswith("/cities/"):
                    return self._reply(200, {"city": self.path, "temp": 21})
                return self._reply(200, {"pong": True})

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                outer.seen.append(("POST", self.path, body.decode()))
                return self._reply(201, {"saved": json.loads(body or b"{}")})

            def do_DELETE(self):
                outer.seen.append(("DELETE", self.path, None))
                return self._reply(200, {"deleted": self.path})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()


# ------------------------------------------------------------- programmatic
def test_programmatic_run_and_sandbox_escapes(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p712_prog")

    catalog = client.get("/api/tools/programmatic/catalog", headers=h).json()
    tiers = {t["name"]: t["tier"] for t in catalog["tools"]}
    assert tiers["calculate_arithmetic"] == "safe"
    assert tiers["run_bash"] == "blocked"
    assert tiers["execute_code"] == "blocked"
    assert tiers["run_programmatic_tools"] == "blocked"

    ok = client.post("/api/tools/programmatic/run", headers=h, json={
        "code": "a = tools.calculate_arithmetic(expression='6*7')\n"
                "print('computed')\n"
                "result = {'v': a['exact_result']}",
        "approved_tools": ["calculate_arithmetic"]})
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["ok"] and body["result"] == {"v": "42"}
    assert body["output"] == "computed\n"
    assert body["tool_calls"] == [{"name": "calculate_arithmetic", "ok": True}]

    # Unapproved tool: refused at the bridge, program sees ToolError.
    denied = client.post("/api/tools/programmatic/run", headers=h, json={
        "code": "result = tools.web_search(query='x')",
        "approved_tools": ["calculate_arithmetic"]}).json()
    assert not denied["ok"] and "not approved" in denied["error"]

    # Escape attempts are rejected before anything runs.
    for code in ("import os\nresult = 1",
                 "result = open('/etc/passwd').read()",
                 "result = (1).__class__",
                 "import socket\nresult = 1",
                 "result = eval('1+1')",
                 "x = '{0.__class__}'.format(1)\nresult = x"):
        r = client.post("/api/tools/programmatic/run", headers=h, json={
            "code": code, "approved_tools": []})
        assert r.status_code == 422, (code, r.text)

    # Blocked tools cannot be approved at all.
    r = client.post("/api/tools/programmatic/run", headers=h, json={
        "code": "result = 1", "approved_tools": ["run_bash"]})
    assert r.status_code == 422 and "never" in r.json()["detail"]

    # Confirm-tier needs elevated confirmation (calendar_delete_event).
    if tiers.get("calendar_delete_event") == "confirm":
        r = client.post("/api/tools/programmatic/run", headers=h, json={
            "code": "result = 1",
            "approved_tools": ["calendar_delete_event"]})
        assert r.status_code == 422 and "confirm" in r.json()["detail"]

    # Timeout kills an infinite loop; huge results are compacted.
    slow = client.post("/api/tools/programmatic/run", headers=h, json={
        "code": "while True:\n    pass", "approved_tools": [],
        "timeout_seconds": 1}).json()
    assert not slow["ok"] and "timed out" in slow["error"]
    big = client.post("/api/tools/programmatic/run", headers=h, json={
        "code": "result = [x * x for x in range(100000)]",
        "approved_tools": []}).json()
    assert big["ok"] and len(json.dumps(big["result"])) <= 17000

    # Unauthenticated refused.
    assert client.post("/api/tools/programmatic/run",
                       json={"code": "result=1"}).status_code in (401, 403)


def test_model_tool_is_safe_tier_only(tmp_path, monkeypatch):
    _api_client(tmp_path, monkeypatch)
    from backend.programmatic_tools import programmatic_tool_handler

    async def run():
        return await programmatic_tool_handler(
            "result = tools.calculate_arithmetic(expression='2+3')['exact_result']",
            ["calculate_arithmetic", "write_file", "run_bash"])

    out = asyncio.run(run())
    assert out["ok"] and out["result"] == "5"
    assert set(out["not_approved_for_model"]) == {"write_file", "run_bash"}


# ------------------------------------------------------------------ OpenAPI
def test_openapi_import_call_enable_disable(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "p712_api")
    mock = _MockToolServer()
    try:
        # Private host refused without the explicit opt-in (SSRF guard).
        r = client.post("/api/tools/openapi/servers", headers=h, json={
            "spec_url": f"{mock.base}/openapi.json"})
        assert r.status_code == 422 and ("private" in r.json()["detail"]
                                          or "inside this computer" in r.json()["detail"])

        # Redirects are not followed.
        r = client.post("/api/tools/openapi/servers", headers=h, json={
            "spec_url": f"{mock.base}/redir", "allow_private_host": True})
        assert r.status_code == 422 and "redirect" in r.json()["detail"].lower()

        # SB-07: import without preview/host confirmation is refused.
        payload = {
            "spec_url": f"{mock.base}/openapi.json",
            "allow_private_host": True,
            "auth_type": "bearer", "auth_secret": "sekret-token"}
        r = client.post("/api/tools/openapi/servers", headers=h,
                        json=payload)
        assert r.status_code == 422 and "Confirm the host" in r.json()["detail"]
        r = client.post("/api/tools/openapi/preview", headers=h,
                        json=payload)
        assert r.status_code == 200, r.text
        preview = r.json()
        assert preview["host"] == "127.0.0.1"
        assert preview["host_differs_from_spec"] is False
        assert all(o["enabled"] is False for o in preview["operations"])
        r = client.post("/api/tools/openapi/servers", headers=h, json={
            **payload, "preview_token": preview["preview_token"],
            "confirm_host": "evil.example.com"})
        assert r.status_code == 422
        # Import by URL with bearer auth, previewed + host confirmed.
        r = client.post("/api/tools/openapi/servers", headers=h, json={
            **payload, "preview_token": preview["preview_token"],
            "confirm_host": preview["host"]})
        assert r.status_code == 201, r.text
        server = r.json()
        assert server["name"] == "Weather Box"
        assert server["has_auth"] is True
        assert "sekret-token" not in r.text
        # SB-07 default-off: server and operations start disabled.
        assert server["enabled"] is False
        ops = {o["operation_id"]: o for o in server["operations"]}
        assert all(o["enabled"] is False for o in ops.values())
        assert ops["ping"]["tier"] == "safe"
        assert ops["addnote"]["tier"] == "caution"
        assert ops["deletenote"]["tier"] == "confirm"
        sid = server["id"]
        r = client.post(f"/api/tools/openapi/servers/{sid}/call",
                        headers=h, json={"operation_id": "ping",
                                         "arguments": {}})
        assert r.status_code == 409
        client.patch(f"/api/tools/openapi/servers/{sid}", headers=h,
                     json={"enabled": True})
        for op_id in ops:
            client.patch(
                f"/api/tools/openapi/servers/{sid}/operations/{op_id}",
                headers=h, json={"enabled": True})

        # Test call picks the parameter-free safe op; auth header sent.
        r = client.post(f"/api/tools/openapi/servers/{sid}/test",
                        headers=h, json={})
        assert r.status_code == 200, r.text
        assert r.json()["test"]["ok"] is True
        assert ("GET", "/ping", "Bearer sekret-token") in mock.seen

        # Direct call with path + query params; path arg is encoded.
        r = client.post(f"/api/tools/openapi/servers/{sid}/call", headers=h,
                        json={"operation_id": "getcity",
                              "arguments": {"city": "a/b?x=1", "units": "c"}})
        assert r.json()["ok"] and r.json()["data"]["temp"] == 21
        assert any(p.startswith("/cities/a%2Fb%3Fx%3D1") for _, p, _ in mock.seen)

        # Body call.
        r = client.post(f"/api/tools/openapi/servers/{sid}/call", headers=h,
                        json={"operation_id": "addnote",
                              "arguments": {"body": {"text": "hi"}}})
        assert r.json()["status"] == 201
        assert r.json()["data"]["saved"] == {"text": "hi"}

        # Programmatic bridge can call the imported safe op when approved.
        tool_name = ops["ping"]["tool_name"]
        r = client.post("/api/tools/programmatic/run", headers=h, json={
            "code": f"result = tools.call({tool_name!r}, {{}})",
            "approved_tools": [tool_name]})
        assert r.json()["ok"] and r.json()["result"]["data"] == {"pong": True}

        # Disable one operation -> call refused; disable server -> refused.
        client.patch(f"/api/tools/openapi/servers/{sid}/operations/ping",
                     headers=h, json={"enabled": False})
        r = client.post(f"/api/tools/openapi/servers/{sid}/call", headers=h,
                        json={"operation_id": "ping", "arguments": {}})
        assert r.status_code == 409
        client.patch(f"/api/tools/openapi/servers/{sid}/operations/ping",
                     headers=h, json={"enabled": True})
        client.patch(f"/api/tools/openapi/servers/{sid}",
                     headers=h, json={"enabled": False})
        r = client.post(f"/api/tools/openapi/servers/{sid}/call", headers=h,
                        json={"operation_id": "ping", "arguments": {}})
        assert r.status_code == 409

        # Another account: server is a plain 404 everywhere, and its
        # tools do not appear in their catalog.
        h2 = _auth_other(client, "p712_other")
        assert client.get("/api/tools/openapi/servers",
                          headers=h2).json()["servers"] == []
        assert client.patch(f"/api/tools/openapi/servers/{sid}",
                            headers=h2, json={"enabled": True}).status_code == 404
        assert client.delete(f"/api/tools/openapi/servers/{sid}",
                             headers=h2).status_code == 404
        catalog2 = client.get("/api/tools/programmatic/catalog",
                              headers=h2).json()
        assert tool_name not in {t["name"] for t in catalog2["tools"]}

        # Paste-spec import (YAML) + delete. (Second login rotated the
        # CSRF cookie; re-auth the first account.)
        h = _auth(client, "p712_api")
        yaml_spec = (
            "openapi: 3.0.0\ninfo: {title: Yaml Box, version: '1'}\n"
            f"servers: [{{url: '{mock.base}'}}]\n"
            "paths:\n  /ping:\n    get:\n      operationId: ping\n"
            "      responses: {'200': {description: ok}}\n")
        yaml_payload = {"spec_text": yaml_spec,
                        "allow_private_host": True}
        preview = client.post("/api/tools/openapi/preview", headers=h,
                              json=yaml_payload).json()
        r = client.post("/api/tools/openapi/servers", headers=h, json={
            **yaml_payload, "preview_token": preview["preview_token"],
            "confirm_host": preview["host"]})
        assert r.status_code == 201, r.text
        assert r.json()["name"] == "Yaml Box"
        assert client.delete(
            f"/api/tools/openapi/servers/{r.json()['id']}",
            headers=h).status_code == 200

        # Bad specs / SSRF shapes.
        for payload in ({"spec_text": "not a spec"},
                        {"spec_text": json.dumps({"openapi": "9.9", "paths": {}})},
                        {"spec_url": "file:///etc/passwd"},
                        {"spec_url": "http://169.254.169.254/latest/meta-data/",
                         "allow_private_host": True},
                        {"spec_url": "https://user:pass@example.com/openapi.json"}):
            r = client.post("/api/tools/openapi/servers", headers=h, json=payload)
            assert r.status_code == 422, (payload, r.text)
    finally:
        mock.stop()
