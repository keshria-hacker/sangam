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
