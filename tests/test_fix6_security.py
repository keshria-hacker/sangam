"""FIX6-SEC regression tests (phases stopped, fix only).

Pins the round-6 security fixes: whole-app Host validation, CSP
tightening, cookie attributes. Every credential is synthetic.
See docs/planning/fix6/FIX6-SEC.md.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock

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

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


# ------------------------------------------------------- Host validation

def test_allowed_host_shapes():
    from backend.lan_pairing import is_allowed_host

    for host in (
        None, "",  # missing: non-browser, not a rebinding vector
        "localhost", "localhost:8001", "localhost.", "app.localhost",
        "127.0.0.1", "127.0.0.1:8001", "127.5.0.9", "[::1]:8001",
        "192.168.1.42:8001", "10.0.0.5", "172.16.3.4",
        "169.254.1.2",  # link-local
        "100.101.102.103:8001",  # Tailscale CGNAT
        "[fd7a:115c:a1e0::1]:8001",  # Tailscale IPv6 ULA
        "[fe80::1]:8001",
        "203.0.113.9:8001",  # public IP literal: navigated to directly
        "my-pc", "my-pc:8001", "my_pc", "testserver", "test",
        "laptop.local", "laptop.local:8001", "my_pc.local",
        "sangam.lan", "sangam.home", "sangam.home.arpa",
        "sangam.internal", "sangam.localdomain",
        "laptop.tail1234.ts.net", "laptop.tail1234.ts.net:8001",
        "sangam.test",
    ):
        assert is_allowed_host(host), host


def test_rejected_host_shapes():
    from backend.lan_pairing import is_allowed_host

    for host in (
        "evil.example.com", "evil.example.com:8001", "evil.example",
        "x.invalid",
        "127.0.0.1.evil.example.com",  # prefix trick
        "localhost.evil.example.com",
        "sangam.example.org", "my.ddns.net", "xn--nxasmq6b.example.com",
        "evil.com.", "a.b.c.d.example.com",
        # malformed authority
        "evil example.com", "user@evil.example.com",
        "evil.example.com/path", "evil.example.com:99999",
        "evil.example.com:abc", "evil.example.com:",
        "[not-an-ip]:8001", "[::1", "::1", "a..b.local",
        "-bad.local", "bad-.local", "%6cocalhost",
        "under_score.example.com",
    ):
        assert not is_allowed_host(host), host


def test_allowed_hosts_operator_entries(monkeypatch):
    from backend.lan_pairing import allowed_hosts_from_env, is_allowed_host

    monkeypatch.setenv(
        "SANGAM_ALLOWED_HOSTS",
        "sangam.example.org, *.corp.example.org, "
        "https://pasted.example.org:8443/ui, *")
    allowed = allowed_hosts_from_env(
        extra_origins=["http://ddns.example.net:8001"],
        config_origins=["http://localhost:5500"])
    assert is_allowed_host("sangam.example.org", allowed)
    assert is_allowed_host("sangam.example.org:8001", allowed)
    assert is_allowed_host("a.corp.example.org", allowed)
    assert not is_allowed_host("corp.example.org", allowed)
    assert is_allowed_host("pasted.example.org", allowed)
    assert is_allowed_host("ddns.example.net", allowed)
    # Bare * was dropped, not widened.
    assert not is_allowed_host("anything.example.com", allowed)


def test_host_middleware_rejects_rebinding_everywhere(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    evil = {"host": "evil.example.com:8001"}
    for method, path in (
        ("GET", "/"), ("GET", "/api/health"), ("GET", "/health"),
        ("GET", "/docs"), ("GET", "/openapi.json"),
        ("POST", "/api/auth/login"),
        ("POST", "/api/devices/pair/request"),
        ("GET", "/api/public/anything"),
    ):
        r = client.request(method, path, headers=evil)
        assert r.status_code == 400, (method, path, r.status_code)
        assert r.json()["error"]["code"] == "invalid_host"
        assert "SANGAM_ALLOWED_HOSTS" in r.json()["detail"]
    # The owner's real shapes still work.
    for host in ("127.0.0.1:8001", "localhost:8001",
                 "192.168.1.42:8001", "laptop.local:8001",
                 "laptop.tail1234.ts.net:8001", "my-pc:8001"):
        r = client.get("/api/health", headers={"host": host})
        assert r.status_code == 200, host


def test_host_middleware_websocket_and_duplicate():
    from backend.lan_pairing import HostValidationMiddleware

    seen = []

    async def inner(scope, receive, send):
        seen.append(scope["type"])

    gate = HostValidationMiddleware(inner)

    async def call(scope):
        sent = []

        async def send(message):
            sent.append(message)

        await gate(scope, AsyncMock(), send)
        return sent

    ws_evil = {"type": "websocket",
               "headers": [(b"host", b"evil.example.com")]}
    sent = asyncio.run(call(ws_evil))
    assert sent == [{"type": "websocket.close", "code": 4400}]
    assert seen == []

    dup = {"type": "http", "method": "GET", "path": "/",
           "headers": [(b"host", b"127.0.0.1"), (b"host", b"evil.example.com")]}
    sent = asyncio.run(call(dup))
    assert sent[0]["status"] == 400
    assert seen == []

    ok = {"type": "http", "method": "GET", "path": "/",
          "headers": [(b"host", b"192.168.1.42:8001")]}
    asyncio.run(call(ok))
    assert seen == ["http"]


# ------------------------------------------------------------- CSP/headers

def test_csp_tightened_no_cdn_no_eval_no_bare_ws():
    from backend.lan_pairing import app_content_security_policy

    csp = app_content_security_policy(
        ["http://192.168.1.42:8001", "https://sangam.example.org"])
    assert "cdnjs" not in csp and "jsdelivr" not in csp
    assert "unsafe-eval" not in csp
    assert "script-src 'self' 'unsafe-inline'" in csp
    assert "style-src 'self' 'unsafe-inline'" in csp
    # connect-src: no bare ws:/wss: scheme-wide allowance.
    connect = csp.split("connect-src ")[1].split(";")[0].split()
    assert "ws:" not in connect and "wss:" not in connect
    assert "ws://127.0.0.1:8001" in connect
    assert "ws://192.168.1.42:8001" in connect  # extra origin twin
    assert "wss://sangam.example.org" in connect
    for directive in ("default-src 'self'", "object-src 'none'",
                      "frame-ancestors 'none'", "base-uri 'self'",
                      "form-action 'self'", "worker-src 'self' blob:",
                      "manifest-src 'self'",
                      "media-src 'self' data: blob:",
                      "frame-src 'self' blob: data:"):
        assert directive in csp, directive


def test_no_eval_or_new_function_in_frontend():
    """The 'unsafe-eval' removal is only safe while this holds."""
    import re

    js_root = _ROOT / "mainfiles" / "frontend" / "js"
    offenders = []
    for path in js_root.rglob("*.js"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "new Function" in text:
            offenders.append(f"{path.name}: new Function")
        for _match in re.finditer(r"(?<![\w$.])eval\s*\(", text):
            # learn.js names eval() in a warning label/regex only.
            if path.name == "learn.js":
                continue
            offenders.append(f"{path.name}: eval(")
            break
    assert offenders == []


def test_csp_and_headers_on_document_api_and_docs(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)

    doc = client.get("/", headers={"accept": "text/html"})
    assert doc.status_code == 200
    csp = doc.headers["content-security-policy"]
    assert "unsafe-eval" not in csp and "cdnjs" not in csp
    assert "microphone=(self)" in doc.headers["permissions-policy"]
    assert doc.headers["x-frame-options"] == "DENY"

    api = client.get("/api/health")
    assert api.headers["content-security-policy"] == csp
    assert api.headers["x-xss-protection"] == "0"
    assert "microphone=(self)" in api.headers["permissions-policy"]

    # Loopback docs keep a policy their jsdelivr UI can run under;
    # the app policy itself never names the CDN.
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "cdn.jsdelivr.net" in docs.headers["content-security-policy"]
    assert "jsdelivr" in docs.text  # the UI really loads from there


def test_frontend_inline_handler_and_print_script_removed():
    view = (_ROOT / "mainfiles/frontend/js/features/chat/message_view.js"
            ).read_text(encoding="utf-8")
    assert "onerror=" not in view
    for rel in ("js/features/create/hub.js",
                "js/features/create/spreadsheet.js"):
        text = (_ROOT / "mainfiles/frontend" / rel).read_text(
            encoding="utf-8")
        assert "<script>window.onload" not in text, rel
        assert "win.onload = () => win.print()" in text, rel


# ----------------------------------------------------------------- cookies

def test_session_cookie_strict_and_logout_deletion(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    creds = {"username": "fix6_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    set_cookies = r.headers.get_list("set-cookie")
    auth_cookie = next(c for c in set_cookies
                       if c.startswith("sangam_session="))
    assert "HttpOnly" in auth_cookie
    assert "SameSite=strict" in auth_cookie
    # Plain http (LAN shape): no Secure — the browser would drop
    # it and the phone could never stay signed in.
    assert "Secure" not in auth_cookie

    headers = {"Authorization": f"Bearer {r.json()['access_token']}",
               "X-CSRF-Token": r.json()["csrf_token"]}
    out = client.post("/api/auth/logout", headers=headers)
    assert out.status_code == 204, out.text
    deletions = out.headers.get_list("set-cookie")
    auth_del = next(c for c in deletions
                    if c.startswith("sangam_session="))
    assert "SameSite=strict" in auth_del and "HttpOnly" in auth_del
    assert "Max-Age=0" in auth_del or "expires=" in auth_del.lower()


def test_session_cookie_secure_over_https(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/a.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(create_app(), base_url="https://127.0.0.1:8001")
    r = client.post("/api/auth/register",
                    json={"username": "fix6_tls",
                          "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    auth_cookie = next(c for c in r.headers.get_list("set-cookie")
                       if c.startswith("sangam_session="))
    assert "Secure" in auth_cookie and "SameSite=strict" in auth_cookie


def test_concurrent_first_registers_create_one_account(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from httpx import ASGITransport, AsyncClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/a.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    app = create_app()

    async def race():
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport,
                               base_url="http://testserver") as client:
            return await asyncio.gather(*(
                client.post("/api/auth/register",
                            json={"username": name,
                                  "password": "StrongPass123!"})
                for name in ("racer_one", "racer_two")))

    responses = asyncio.run(race())
    assert sorted(r.status_code for r in responses) == [201, 403]
