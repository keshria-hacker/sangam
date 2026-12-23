"""FIX5-SEC regression tests (phases stopped, fix only).

Each test pins a defect from the round-5 security hunt; every
credential below is synthetic. See docs/planning/fix5/SECURITY.md.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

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


def _auth(client, name="fix5_user"):
    creds = {"username": name, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _db_value(tmp_path, sql):
    with sqlite3.connect(tmp_path / "a.db") as conn:
        row = conn.execute(sql).fetchone()
    return row[0] if row else None


# ------------------------------------------------- secrets at rest

def test_secret_helpers_roundtrip_and_legacy(monkeypatch):
    from backend import security
    from backend.config import settings

    stored = security.encrypt_webhook_secret("raw-hmac-secret")
    assert stored.startswith("enc:v1:")
    assert "raw-hmac-secret" not in stored
    assert security.decrypt_webhook_secret(stored) == "raw-hmac-secret"
    # Legacy plaintext still verifies (back-compat).
    assert security.decrypt_webhook_secret("legacy-plain") == "legacy-plain"
    assert security.decrypt_webhook_secret(None) is None
    hashed = security.hash_share_token("raw-share-token")
    assert hashed.startswith("sha256:") and len(hashed) == 71
    assert "raw-share-token" not in hashed

    # No usable MASTER_KEY: encrypt fails closed, try_ returns None.
    monkeypatch.setattr(settings, "MASTER_KEY", None)
    security._get_fernet.cache_clear()
    try:
        assert security.try_encrypt_webhook_secret("x") is None
        try:
            security.encrypt_webhook_secret("x")
        except security.EncryptionError:
            pass
        else:  # pragma: no cover
            raise AssertionError("encrypt must fail closed")
    finally:
        security._get_fernet.cache_clear()


def test_startup_sweep_upgrades_legacy_rows(tmp_path):
    from backend.database import _protect_legacy_secrets
    from sqlalchemy.ext.asyncio import create_async_engine

    async def _run():
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{tmp_path}/legacy.db")
        try:
            async with engine.begin() as conn:
                from sqlalchemy import text
                await conn.execute(text(
                    "CREATE TABLE workflows (id TEXT, webhook_secret TEXT)"))
                await conn.execute(text(
                    "CREATE TABLE custom_agents (id TEXT, share_token TEXT)"))
                await conn.execute(text(
                    "INSERT INTO workflows VALUES ('w1', 'legacy-secret')"))
                await conn.execute(text(
                    "INSERT INTO workflows VALUES ('w2', 'enc:v1:keep')"))
                await conn.execute(text(
                    "INSERT INTO custom_agents VALUES "
                    "('a1', 'legacy-share-token-1234567890')"))
                await conn.execute(text(
                    "INSERT INTO custom_agents VALUES ('a2', :h)"),
                    {"h": "a" * 64})
                await _protect_legacy_secrets(conn)
                await _protect_legacy_secrets(conn)  # idempotent
        finally:
            await engine.dispose()

    asyncio.run(_run())
    with sqlite3.connect(tmp_path / "legacy.db") as conn:
        wf = dict(conn.execute("SELECT id, webhook_secret FROM workflows"))
        ag = dict(conn.execute("SELECT id, share_token FROM custom_agents"))
    assert wf["w1"].startswith("enc:v1:") and "legacy-secret" not in wf["w1"]
    assert wf["w2"] == "enc:v1:keep"
    assert ag["a1"] == "sha256:" + hashlib.sha256(
        b"legacy-share-token-1234567890").hexdigest()
    assert ag["a2"] == "sha256:" + "a" * 64


def test_webhook_secret_and_share_token_at_rest(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # Workflow create: raw secret shown once, ciphertext stored.
    wf = client.post("/api/workflows", json={
        "name": "Fix5",
        "definition": {"nodes": [{"id": "a", "type": "text",
                                  "config": {"template": "hi"}}],
                       "edges": []},
        "trigger": "manual", "enabled": True,  # SB-01: born off
    }, headers=h).json()
    secret = wf["webhook_secret"]
    stored = _db_value(
        tmp_path, "SELECT webhook_secret FROM workflows LIMIT 1")
    assert stored.startswith("enc:v1:") and secret not in stored
    body = b"{}"
    sig = "sha256=" + hmac.new(
        secret.encode(), body, hashlib.sha256).hexdigest()
    client.cookies.clear()
    r = client.post(f"/api/workflows/{wf['id']}/webhook", content=body,
                    headers={"Content-Type": "application/json",
                             "X-Sangam-Signature": sig})
    assert r.status_code == 201, r.text

    # Legacy plaintext secret: still verifies, upgrades on use.
    with sqlite3.connect(tmp_path / "a.db") as conn:
        conn.execute("UPDATE workflows SET webhook_secret = ?",
                     ("legacy-plain-secret",))
        conn.commit()
    sig = "sha256=" + hmac.new(
        b"legacy-plain-secret", body, hashlib.sha256).hexdigest()
    r = client.post(f"/api/workflows/{wf['id']}/webhook", content=body,
                    headers={"Content-Type": "application/json",
                             "X-Sangam-Signature": sig})
    assert r.status_code == 201, r.text
    stored = _db_value(
        tmp_path, "SELECT webhook_secret FROM workflows LIMIT 1")
    assert stored.startswith("enc:v1:")
    assert "legacy-plain-secret" not in stored

    # Agent share: hash stored, card reachable with NO sign-in.
    agent = client.post("/api/agents", json={
        "name": "Fix5 Helper", "description": "d",
        "system_prompt": "SECRET PROMPT", "tool_names": [],
    }, headers=h).json()
    share = client.post(f"/api/agents/{agent['id']}/share",
                        json={"visibility": "link"}, headers=h).json()
    raw_token = share["share_path"].rsplit("#", 1)[-1]  # SB-08 fragment
    stored = _db_value(
        tmp_path, "SELECT share_token FROM custom_agents LIMIT 1")
    assert stored.startswith("sha256:") and raw_token not in stored
    client.cookies.clear()
    card = client.post("/api/agents/shared", content=raw_token)
    assert card.status_code == 200, card.text
    assert card.json()["name"] == "Fix5 Helper"
    assert "SECRET PROMPT" not in card.text
    assert card.headers["cache-control"] == "private, no-store"
    assert card.headers["referrer-policy"] == "no-referrer"

    # Re-share without rotate cannot re-show the link; it still works.
    again = client.post(f"/api/agents/{agent['id']}/share",
                        json={"visibility": "link"}, headers=h).json()
    assert again["share_path"] is None
    assert client.post("/api/agents/shared", content=raw_token).status_code == 200

    # SB-08: legacy plaintext/path link is dead, not upgraded —
    # it already rode in URL paths and logs.
    legacy = "legacy-share-token-1234567890abcd"
    with sqlite3.connect(tmp_path / "a.db") as conn:
        conn.execute("UPDATE custom_agents SET share_token = ?", (legacy,))
        conn.commit()
    client.cookies.clear()
    assert client.get(f"/api/agents/shared/{legacy}").status_code == 404
    assert client.post("/api/agents/shared",
                       content=legacy).status_code == 404

    # Revoke kills the link.
    client.post(f"/api/agents/{agent['id']}/share",
                json={"visibility": "private"}, headers=h)
    client.cookies.clear()
    assert client.post("/api/agents/shared",
                       content=legacy).status_code == 404

    # Shared note page carries the private headers its siblings do.
    note = client.post("/api/quick-notes", json={
        "title": "n", "body": "hello"}, headers=h).json()
    note_share = client.post(
        f"/api/quick-notes/{note['id']}/share", json={}, headers=h).json()
    client.cookies.clear()
    page = client.post("/api/notes/shared",
                       content=note_share["url"].split("#")[1])
    assert page.status_code == 200
    assert page.headers["cache-control"] == "private, no-store"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "noindex" in page.headers["x-robots-tag"]


# ------------------------------------------- docs / health / LAN

def test_trusted_loopback_matrix():
    from backend.lan_pairing import is_trusted_loopback

    assert is_trusted_loopback("127.0.0.1", "127.0.0.1:8001")
    assert is_trusted_loopback("::1", "[::1]:8001")
    assert is_trusted_loopback("127.0.0.1", "localhost:8001")
    assert is_trusted_loopback("testclient", "testserver")
    # DNS rebinding: loopback peer, attacker Host.
    assert not is_trusted_loopback("127.0.0.1", "evil.example:8001")
    # LAN peer, even naming loopback in Host.
    assert not is_trusted_loopback("192.168.1.50", "127.0.0.1:8001")
    assert not is_trusted_loopback("192.168.1.50", "192.168.1.10:8001")
    assert not is_trusted_loopback("127.0.0.1", None)
    assert not is_trusted_loopback("127.0.0.1", "testserver")
    assert not is_trusted_loopback(
        "127.0.0.1", "127.0.0.1.evil.example:8001")


def test_docs_and_health_loopback_only(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    _auth(client)
    client.cookies.clear()

    # Owner on the laptop (TestClient synthetic loopback) keeps docs.
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    detailed = client.get("/health")
    assert detailed.status_code == 200
    assert "database" in detailed.json()

    # FIX6-SEC: a rebinding Host is now refused 400 whole-app,
    # before the docs gate. A LAN-IP Host (allowed shape, not
    # trusted loopback) still proves the FIX5 behaviour: docs
    # dark, health minimal, no docs pointer.
    evil = {"host": "evil.example:8001"}
    assert client.get("/docs", headers=evil).status_code == 400
    assert client.get("/health", headers=evil).status_code == 400
    lan = {"host": "192.168.1.10:8001"}
    assert client.get("/docs", headers=lan).status_code == 404
    assert client.get("/docs/", headers=lan).status_code == 404
    assert client.get("/redoc", headers=lan).status_code == 404
    assert client.get("/openapi.json", headers=lan).status_code == 404
    minimal = client.get("/health", headers=lan)
    assert minimal.status_code == 200
    assert minimal.json() == {"status": "ok", "app": "Sangam"}
    root = client.get("/", headers={**lan, "accept": "application/json"})
    assert "docs" not in root.json()


def test_lan_gate_docs_dark_when_lan_on(monkeypatch):
    """LAN peer + LAN on: docs 404, ordinary paths pass through."""
    import backend.lan_pairing as lp

    async def _flags(port=None):
        return True, False

    monkeypatch.setattr(lp, "_lan_gate_flags", _flags)
    seen = []

    async def inner(scope, receive, send):
        seen.append(scope["path"])
        await send({"type": "http.response.start", "status": 200,
                    "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    gate = lp.LanGateMiddleware(inner)

    async def call(path):
        sent = []
        scope = {"type": "http", "method": "GET", "path": path,
                 "client": ("192.168.1.50", 12345),
                 "server": ("192.168.1.10", 8001), "scheme": "http",
                 "headers": [(b"host", b"192.168.1.10:8001"),
                             (b"accept", b"application/json")]}
        await gate(scope, AsyncMock(), lambda m: _collect(sent, m))
        return sent[0]["status"]

    async def _collect(sent, message):
        sent.append(message)

    assert asyncio.run(call("/openapi.json")) == 404
    assert asyncio.run(call("/docs")) == 404
    assert asyncio.run(call("/api/health")) == 200
    assert seen == ["/api/health"]


# ------------------------------------------------ forgot password

def test_forgot_password_token_loopback_only(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    _auth(client)
    client.cookies.clear()
    # FIX6-SEC: rebinding Host refused whole-app; LAN-IP Host
    # (allowed shape) still gets the FIX5 vague answer below.
    evil = {"host": "evil.example:8001"}
    assert client.post("/api/auth/forgot-password",
                       json={"username": "fix5_user"},
                       headers=evil).status_code == 400
    evil = {"host": "192.168.1.10:8001"}

    # LAN-shaped caller: no token, vague answer, and the
    # same answer for a username that does not exist.
    r = client.post("/api/auth/forgot-password",
                    json={"username": "fix5_user"}, headers=evil)
    assert r.status_code == 200 and r.json()["reset_token"] is None
    r2 = client.post("/api/auth/forgot-password",
                     json={"username": "no_such_user"}, headers=evil)
    assert r2.json() == r.json()

    # Owner on the laptop: token shown inline as before, and a
    # newer token invalidates the earlier one.
    first = client.post("/api/auth/forgot-password",
                        json={"username": "fix5_user"}).json()
    assert first["reset_token"]
    second = client.post("/api/auth/forgot-password",
                         json={"username": "fix5_user"}).json()
    assert second["reset_token"] != first["reset_token"]
    stale = client.post("/api/auth/reset-password", json={
        "reset_token": first["reset_token"],
        "new_password": "NewStrongPass456!"})
    assert stale.status_code == 400
    fresh = client.post("/api/auth/reset-password", json={
        "reset_token": second["reset_token"],
        "new_password": "NewStrongPass456!"})
    assert fresh.status_code == 200, fresh.text


def test_session_cookie_secure_on_https():
    from backend.auth import _create_session

    captured = {}
    response = MagicMock()
    response.set_cookie = lambda **kw: captured.setdefault(
        kw["key"], kw)
    db = MagicMock()
    db.execute = AsyncMock(return_value=MagicMock(
        scalars=lambda: MagicMock(all=lambda: [])))
    db.commit = AsyncMock()
    db.add = MagicMock()
    user = SimpleNamespace(id="u1", username="fix5_user")
    request = SimpleNamespace(url=SimpleNamespace(scheme="https"))
    asyncio.run(_create_session(user, db, response, request=request))
    assert captured["sangam_session"]["secure"] is True
    assert captured["sangam_csrf"]["secure"] is True


def test_csrf_v1_auth_entry_points_skip_like_api():
    from backend.auth import verify_csrf

    class Req:
        method = "POST"
        cookies = {"sangam_session": "tok"}
        headers = {}

        def __init__(self, path):
            self.url = SimpleNamespace(path=path)

    for path in ("/api/v1/auth/login", "/api/v1/auth/forgot-password"):
        asyncio.run(verify_csrf(Req(path)))  # no raise


# ------------------------------------------------------- scrubbing

def test_scrub_cli_and_query_shapes():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    cases = [
        "sshpass -pSyntheticPass1 ssh host",
        "sshpass -p SyntheticPass1 ssh host",
        "mysql -u root -pSyntheticPass1 db",
        "tool --password SyntheticPass1 run",
        "tool --token=SyntheticToken123 run",
        "https://x.test/?key=SyntheticKey1234567890&theme=dark",
        "key is " + "A" * 43 + "=",
        "AGE-SECRET-KEY-1" + "Q" * 40,
    ]
    for text in cases:
        for scrub in (redact_error_message, redact_secrets):
            out = scrub(text)
            assert "Synthetic" not in out, (text, out)
            assert "A" * 43 not in out
            assert "AGE-SECRET-KEY" not in out
    # Ordinary text survives.
    for text in ("key=theme", "theme=dark", "mysql --port=3306",
                 "git " + "a" * 40, "the --token is required"):
        assert redact_error_message(text) == text, text
        assert redact_secrets(text) == text, text


def test_http_error_body_detail_is_redacted():
    from backend.contracts import http_error_body, plain_http_message

    body = http_error_body(
        502, "provider said sg_pat_SyntheticToken123456 failed",
        correlation_id="c1")
    assert "SyntheticToken" not in json.dumps(body)
    # Stronger than the old "[REDACTED] rides in the sentence"
    # shape: P51B122-A treats a redaction marker in a raw detail
    # as jargon and replaces the whole provider text with the
    # plain status sentence (pinned in test_p51b122_a), so
    # neither the secret nor the provider's wording survives.
    assert "sg_pat_" not in json.dumps(body)
    assert "provider said" not in body["detail"]
    assert "[REDACTED]" not in body["detail"]
    assert body["detail"] == plain_http_message(502)
    assert body["detail"] == body["error"]["message"]

    body = http_error_body(503, {
        "code": "file_cleanup_pending",
        "message": "token=SyntheticToken123456",
        "unvalidated": [{"id": "f1", "why": "password=SyntheticPass1"}],
    }, correlation_id="c2")
    assert "Synthetic" not in json.dumps(body)
    assert body["detail"]["code"] == "file_cleanup_pending"
    assert body["detail"]["unvalidated"][0]["id"] == "f1"
    # Structured dict details keep the redaction marker (the
    # reader needs the shape); only the human message goes plain.
    assert "[REDACTED]" in body["detail"]["unvalidated"][0]["why"]
