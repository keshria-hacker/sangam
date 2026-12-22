"""FIX2-REL (fix-and-perfect round 2, batch D): reliability sweep pins.

Defects found by the sweep and fixed here:
1. GET /api/artifacts?offset=-99 and GET /api/runs?offset=-1 -> 500
   (PaginationParams constructed in-handler; limit clamped, offset
   did not, and no global pydantic ValidationError handler).
2. Secret scrub gaps: Authorization Basic, session/CSRF cookies,
   URL userinfo password, secret_key=, and the PEM body rode through
   redact_secrets / redact_error_message verbatim.
3. Chat detail/export -> 500 on legacy/corrupt stored timestamps
   (list was fixed in P39; detail/export still loaded the ORM entity).

Plus pins for sweep areas that were already sound: unauthenticated
401, CSRF 403, SSRF 422, owner-scoping 404, corrupt settings blob
degrading to {}.

SAFETY: per-test tmp_path SQLite file, TEST_MODE=1 before backend
imports (test_design_ownership.py pattern).
"""
from __future__ import annotations

import os
import secrets
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402


@pytest.fixture
async def client(tmp_path):
    db_path = tmp_path / "fix2.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{db_path}"
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test") as ac:
        ac.fix2_db_path = db_path  # type: ignore[attr-defined]
        ac.fix2_app = app  # type: ignore[attr-defined]
        yield ac
    await engine.dispose()


@pytest.fixture
async def alice(client):
    resp = await client.post("/api/auth/register", json={
        "username": "alice_fix2", "password": "TestPass123!"})
    assert resp.status_code == 201, resp.text
    client.headers["X-CSRF-Token"] = client.cookies.get("sangam_csrf") or ""
    return client


async def _bob(alice):
    from backend.auth import _hash_password
    from backend.models import User

    async with AsyncSessionLocal() as db:
        salt = secrets.token_hex(16)
        db.add(User(username="bob_fix2", password_salt=salt,
                    password_hash=_hash_password("TestPass123!", salt)))
        await db.commit()
    other = AsyncClient(
        transport=alice._transport, base_url="http://test")
    login = await other.post("/api/auth/login", json={
        "username": "bob_fix2", "password": "TestPass123!"})
    assert login.status_code == 200, login.text
    other.headers["X-CSRF-Token"] = other.cookies.get("sangam_csrf") or ""
    return other


# ---------------------------------------------------------- pagination

def test_pagination_params_clamp_offset_like_limit():
    from backend.contracts import PaginationParams

    assert PaginationParams(limit=-5, offset=-99).offset == 0
    assert PaginationParams(limit=-5, offset=-99).limit == 1
    assert PaginationParams(limit="junk", offset="junk").offset == 0
    assert PaginationParams(limit=999999, offset=5).limit == 200


async def test_negative_offset_lists_are_not_500(alice):
    for url in ("/api/artifacts?limit=-1&offset=-99",
                "/api/runs?limit=0&offset=-1"):
        resp = await alice.get(url)
        assert resp.status_code == 200, (url, resp.text)
        assert resp.json()["pagination"]["offset"] == 0


async def test_handler_validation_error_is_plain_422(alice):
    """A pydantic model built from user input inside a handler must
    answer the plain 422 envelope, never 500 (whole class)."""
    # Direct handler call: injecting a route fights the lazy-router
    # catch-alls, and the handler is the unit under test.
    import json as _json

    from pydantic import BaseModel, Field, ValidationError
    from starlette.requests import Request

    class Strict(BaseModel):
        count: int = Field(ge=10)

    try:
        Strict(count=1)
        raise AssertionError("expected ValidationError")
    except ValidationError as exc:
        handler = alice.fix2_app.exception_handlers[ValidationError]
        request = Request({"type": "http", "method": "GET",
                           "path": "/x", "headers": []})
        resp = await handler(request, exc)
    assert resp.status_code == 422
    # P51B111-A: plain field sentence in the envelope.
    assert _json.loads(resp.body)["detail"] == (
        "Count must be at least 10.")


# ---------------------------------------------------------- secret scrub

@pytest.mark.parametrize("text,leaked", [
    ("Authorization: Basic dXNlcjpwYXNzd29yZA==", "dXNlcjpwYXNzd29yZA=="),
    ("Cookie: sangam_session=abc123def456ghi789; sangam_csrf=xyz789abc",
     "abc123def456ghi789"),
    ("https://user:SuperSecretPass123@example.com/path",
     "SuperSecretPass123"),
    ("secret_key = abcdefghijklmnopqrstuvwxyz", "abcdefghijklmnopqrstuvwxyz"),
    ("session_id=abcdefghijklmnopqrstuvwxyz123456",
     "abcdefghijklmnopqrstuvwxyz123456"),
    ("-----BEGIN " "RSA PRIVATE KEY-----\nMIIEsecretmaterialhere\n"
     "-----END " "RSA PRIVATE KEY-----", "MIIEsecretmaterialhere"),
])
def test_secret_scrub_gaps_closed(text, leaked):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    assert leaked not in redact_secrets(text)
    assert leaked not in redact_error_message(text)


def test_secret_scrub_leaves_ordinary_text():
    from backend.response_events import redact_secrets

    text = "see https://example.com/path and basic words here"
    assert redact_secrets(text) == text


# ------------------------------------------------- corrupt chat rows

async def test_corrupt_timestamp_chat_opens_and_exports(alice):
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        uid = (await db.scalar(
            select(User).where(User.username == "alice_fix2"))).id
    conn = sqlite3.connect(alice.fix2_db_path)
    conn.execute(
        "INSERT INTO chats (id,title,model,owner_id,created_at,updated_at)"
        " VALUES ('corruptchat1','','',?,'not-a-date','12345')", (uid,))
    conn.execute(
        "INSERT INTO messages (id,chat_id,role,content,file_ids,media_json,"
        "tool_calls_json,citations_json,artifacts_json,generation_json,"
        "labels_json,created_at) VALUES ('corruptmsg1','corruptchat1',"
        "'user','hello old','{bad','[unclosed','{\"x\":','not json','123',"
        "'\"str\"','{bad','garbage-date')")
    conn.commit()
    conn.close()

    resp = await alice.get("/api/chats/corruptchat1")
    assert resp.status_code == 200, resp.text
    assert resp.json()["messages"][0]["content"] == "hello old"

    for fmt in ("markdown", "txt", "json"):
        resp = await alice.get(f"/api/chats/corruptchat1/export?format={fmt}")
        assert resp.status_code == 200, (fmt, resp.text[:300])
        assert "hello old" in resp.text


# ------------------------------------------------------- sweep pins

async def test_unauthenticated_is_401_not_500(client):
    for url in ("/api/chats", "/api/artifacts", "/api/runs",
                "/api/user/settings"):
        resp = await client.get(url)
        assert resp.status_code == 401, (url, resp.status_code)


async def test_csrf_cookie_mutation_without_header_403(alice):
    bare = AsyncClient(transport=alice._transport, base_url="http://test")
    login = await bare.post("/api/auth/login", json={
        "username": "alice_fix2", "password": "TestPass123!"})
    assert login.status_code == 200
    resp = await bare.post("/api/chats", json={
        "title": "csrf", "model": "mock::smoke-test"})
    assert resp.status_code == 403, resp.text
    await bare.aclose()


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8001/api/auth/status",
    "http://[::1]/",
    "http://169.254.169.254/latest/meta-data/",
    "http://2130706433/",
    "file:///etc/passwd",
    "http://100.64.0.1/",
])
async def test_ssrf_ingest_url_rejected_plain(alice, url):
    resp = await alice.post("/api/knowledge/ingest-url", json={"url": url})
    assert resp.status_code == 422, (url, resp.text)


async def test_owner_scoping_other_user_404(alice):
    resp = await alice.post("/api/chats", json={
        "title": "Alice secret", "model": "mock::smoke-test",
        "idempotency_key": "fix2-owner-1"})
    assert resp.status_code == 200, resp.text
    chat_id = resp.json()["id"]
    # Sequential duplicate with same key: same chat, exactly once.
    again = await alice.post("/api/chats", json={
        "title": "Alice secret", "model": "mock::smoke-test",
        "idempotency_key": "fix2-owner-1"})
    assert again.json()["id"] == chat_id

    bob = await _bob(alice)
    for method, url in (("GET", f"/api/chats/{chat_id}"),
                        ("DELETE", f"/api/chats/{chat_id}"),
                        ("GET", f"/api/chats/{chat_id}/export")):
        resp = await bob.request(method, url)
        assert resp.status_code == 404, (method, url, resp.text)
    await bob.aclose()
    resp = await alice.get(f"/api/chats/{chat_id}")
    assert resp.status_code == 200


async def test_corrupt_settings_blob_degrades(alice):
    from backend.models import User, UserPreference
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        uid = (await db.scalar(
            select(User).where(User.username == "alice_fix2"))).id
        db.add(UserPreference(user_id=uid, settings_json="{corrupt!!"))
        await db.commit()
    resp = await alice.get("/api/user/settings")
    assert resp.status_code == 200, resp.text
    assert resp.json()["settings"] == {}
    resp = await alice.get("/api/chats")
    assert resp.status_code == 200
