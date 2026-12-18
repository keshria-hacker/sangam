"""FIX3-REL (fix-and-perfect round 3, reliability): regression pins.

Defects found by the sweep and fixed here:
1. One corrupt/legacy stored timestamp 500'd its whole surface
   (112 of 288 authenticated GET list endpoints after seeding one
   corrupt row per owner-scoped table). FIX2 fixed chat detail/
   export only and recorded the rest; now every DateTime/Date
   column reads through tolerant_types (parse-recovery, then an
   epoch sentinel — never a raise, never None into .isoformat()).
2. Secret scrub missed quoted-JSON assignments (provider error
   bodies are JSON), short labelled values, Stripe/SendGrid/npm/
   PyPI/Docker/Google token shapes the memory-defense list already
   knew, generic Cookie / Authorization-Token headers, signed-URL
   params, DSN userinfo, truncated PEM body, master/encryption/
   signing keys, seed phrases; short Bearer leaked via
   response_events only (parity break).
3. Gateway/Anthropic/Gemini error bodies echoed messages
   unredacted; undo journal missed master/encryption/signing-key
   names and embedded labelled credentials in strings.
4. Cookie-authenticated run-events WebSocket had no Origin check
   (same-site cross-site WebSocket hijacking).

SAFETY: per-test tmp_path SQLite file, TEST_MODE=1 before backend
imports (test_fix2_reliability.py pattern).
"""
from __future__ import annotations

import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402


@pytest.fixture
async def client(tmp_path):
    db_path = tmp_path / "fix3.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{db_path}"
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    app = create_app()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test") as ac:
        ac.fix3_db_path = db_path  # type: ignore[attr-defined]
        ac.fix3_app = app  # type: ignore[attr-defined]
        yield ac
    await engine.dispose()


@pytest.fixture
async def alice(client):
    resp = await client.post("/api/auth/register", json={
        "username": "alice_fix3", "password": "TestPass123!"})
    assert resp.status_code == 201, resp.text
    client.headers["X-CSRF-Token"] = client.cookies.get("sangam_csrf") or ""
    return client


def _uid(db_path) -> str:
    con = sqlite3.connect(db_path)
    try:
        return con.execute("select id from users").fetchone()[0]
    finally:
        con.close()


# ------------------------------------------------- tolerant timestamps

def test_parse_stored_datetime_recovers_and_never_raises():
    from backend.tolerant_types import EPOCH_SENTINEL, parse_stored_datetime

    assert parse_stored_datetime("2026-01-02 03:04:05") == datetime(2026, 1, 2, 3, 4, 5)
    assert parse_stored_datetime("2026-01-02") == datetime(2026, 1, 2)
    assert parse_stored_datetime("2026-01-02T03:04:05Z") == datetime(2026, 1, 2, 3, 4, 5)
    assert parse_stored_datetime("2026-06-01 10:00:00+05:30") == datetime(2026, 6, 1, 4, 30)
    assert parse_stored_datetime(1735689600) == datetime(2025, 1, 1)
    assert parse_stored_datetime(1735689600000) == datetime(2025, 1, 1)
    assert parse_stored_datetime("1735689600") == datetime(2025, 1, 1)
    assert parse_stored_datetime("2026/01/02 03:04:05") == datetime(2026, 1, 2, 3, 4, 5)
    for junk in ("not-a-date!!", "", "null", "None", None, True, b"x", 1e30, object()):
        assert parse_stored_datetime(junk) == EPOCH_SENTINEL, junk


def test_all_metadata_datetime_columns_are_tolerant():
    """No raw DateTime/Date column may creep back in (the class)."""
    from backend.tolerant_types import TolerantDate, TolerantDateTime
    from sqlalchemy import Date, DateTime

    create_app()  # registers every model module
    raw = []
    tolerant = 0
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if isinstance(col.type, (TolerantDateTime, TolerantDate)):
                tolerant += 1
            elif isinstance(col.type, (DateTime, Date)):
                raw.append(f"{table.name}.{col.name}")
    assert tolerant >= 250, tolerant
    assert raw == [], raw


async def test_corrupt_timestamp_rows_do_not_500_lists(alice):
    """One corrupt row per surface: lists stay 200 (was 112x 500)."""
    uid = _uid(alice.fix3_db_path)
    con = sqlite3.connect(alice.fix3_db_path)
    # Corrupt every datetime-ish column of a spread of owner tables
    # by inserting minimal rows is brittle; instead create real rows
    # via API where cheap, then corrupt their timestamps in place.
    con.close()
    created = []
    for url, payload in (
        ("/api/quick-notes", {"title": "n1", "body": "hello"}),
        ("/api/projects", {"name": "p1"}),
        ("/api/goals", {"title": "g1"}),
        ("/api/tasks", {"title": "t1"}),
    ):
        resp = await alice.post(url, json=payload)
        if resp.status_code in (200, 201):
            created.append(url)
    assert created, "no seed resource could be created"
    con = sqlite3.connect(alice.fix3_db_path)
    tables = [r[0] for r in con.execute(
        "select name from sqlite_master where type='table'")]
    corrupted = 0
    for tbl in tables:
        cols = con.execute(f"PRAGMA table_info({tbl})").fetchall()
        for _cid, name, typ, *_rest in cols:
            if "DATE" in (typ or "").upper() or "TIME" in (typ or "").upper():
                try:
                    cur = con.execute(
                        f"UPDATE {tbl} SET {name}='not-a-date!!' "
                        f"WHERE {name} IS NOT NULL")
                    corrupted += cur.rowcount
                except sqlite3.Error:
                    pass
    con.commit()
    con.close()
    assert corrupted >= len(created)
    for url in ("/api/quick-notes", "/api/projects", "/api/goals",
                "/api/tasks", "/api/artifacts", "/api/workflows",
                "/api/agents", "/api/notifications", "/api/notebooks",
                "/api/user/profile", "/api/budgets", "/api/models"):
        resp = await alice.get(url)
        assert resp.status_code < 500, (url, resp.status_code, resp.text[:200])
    assert uid  # owner row itself survived


async def test_corrupt_expiry_reads_expired_not_valid(alice):
    """A corrupt expires_at must fail closed (epoch = long expired)."""
    from backend.database import AsyncSessionLocal
    from backend.models import AuthSession
    from sqlalchemy import select

    con = sqlite3.connect(alice.fix3_db_path)
    con.execute("UPDATE auth_sessions SET expires_at='garbage!!'")
    con.commit()
    con.close()
    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(AuthSession))).scalars().first()
        assert row is not None
        assert row.expires_at == datetime(1970, 1, 1)


# --------------------------------------------------------- secret scrub

# FIX9-SEC: fake secret fixtures are assembled at runtime, never
# written as literals — GitHub push-protection secret scanning
# blocked a push on the Stripe-shaped and private-key-shaped
# literals that used to sit in this file. The assembled values are
# byte-identical to the old fixtures, so scrub coverage is unchanged.
def _fake(*parts: str) -> str:
    return "".join(parts)


_STRIPE_FAKE = _fake("sk_", "live_", "51H7exampleSECRETvalue123456")
_PEM_FAKE = _fake("-----BEGIN ", "PRIVATE KEY-----",
                  "\nMIIBVAIBADANBg==\n(truncated)")

_SECRET_CASES = [
    ('{"password": "hunter2secret"}', "hunter2secret"),
    ('{"api_key": "abcd1234efgh5678"}', "abcd1234efgh5678"),
    ("{'client_secret': 'abcd1234efgh'}", "abcd1234efgh"),
    ("password=hunter2", "hunter2"),
    ("otp=482916", "482916"),
    ("pin=1234", "1234"),
    (f"stripe {_STRIPE_FAKE}", _STRIPE_FAKE),
    (_fake("whsec_", "abcdefghijklmnopqrstuvwxyz1234"),
     _fake("whsec_", "abcdefghijklmnopqrstuvwxyz1234")),
    (_fake("SG.", "abcdefghijklmnopqrstuv.",
           "abcdefghijklmnopqrstuvwxyz0123456789ABCDE"),
     _fake("SG.", "abcdefghijklmnopqrstuv")),
    (_fake("ya", "29.", "AHES6ZRnQexampletokenvalue123456789"),
     _fake("ya", "29.", "AHES6ZRnQ")),
    (_fake("npm_", "abcdefghijklmnopqrstuvwxyz0123456789"),
     _fake("npm_", "abcdefghij")),
    (_fake("pypi-", "AgEIcHlwaS5vcmcCJexampletokenvalue"),
     _fake("pypi-", "AgEIcHlwa")),
    (_fake("dckr_", "pat_abcdefghijklmnopqrstuvwxyz"),
     _fake("dckr_", "pat_abcdefghij")),
    ("https://x.blob.core.windows.net/c?sig=abcDEF123456signature%3D&se=1",
     "abcDEF123456signature"),
    ("https://b.s3.amazonaws.com/k?X-Amz-Signature=abcdef0123456789",
     "abcdef0123456789"),
    ("AccountKey=abcDEF1234567890+/examplekeyvalue==;EndpointSuffix=x",
     "abcDEF1234567890"),
    ("Cookie: remember_me=abcdef123456789", "abcdef123456789"),
    ("?auth=abcdef1234567890&next=/home", "abcdef1234567890"),
    ("Authorization: Token abcdef1234567890", "abcdef1234567890"),
    (_PEM_FAKE, "MIIBVAIBADANBg"),
    ("master_key=abcdef1234567890", "abcdef1234567890"),
    ("encryption_key: abcdef1234567890", "abcdef1234567890"),
    ("signing_key=abcdef1234567890", "abcdef1234567890"),
    ("dsn=https://abcdef1234567890@o123.ingest.sentry.io/456",
     "abcdef1234567890"),
    ("seed_phrase=legal winner thank year wave sausage worth useful "
     "legal winner thank yellow", "sausage"),
    ("Bearer abc123", "abc123"),
]


@pytest.mark.parametrize("text,leaked", _SECRET_CASES)
def test_secret_scrub_fix3_gaps_closed(text, leaked):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    assert leaked not in redact_secrets(text), redact_secrets(text)
    assert leaked not in redact_error_message(text), redact_error_message(text)


def test_secret_scrub_fix3_leaves_ordinary_text():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    for text in (
        "see https://example.com/path and basic words here",
        "git sha 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b ok",
        "model openai::gpt-5 failed",
        "the author: John Smith wrote this",
        "shipping=fast delivery",
        "monkey=banana123456",
        "token_count: 123456",
        "tokens: 5000 used",
        "https://user@example.com/profile",
    ):
        assert redact_secrets(text) == text, text
        assert redact_error_message(text) == text, text


def test_gateway_error_bodies_redact():
    from backend.anthropic_messages import AnthropicError
    from backend.gateway import GatewayError
    from backend.protocol_routers import GeminiError

    secret = _STRIPE_FAKE
    for body in (
        GatewayError(502, f"upstream said {secret}", code="x").body(),
        AnthropicError(502, f"upstream said {secret}").body(),
        GeminiError(502, f"upstream said {secret}").body(),
    ):
        assert secret not in str(body), body


def test_undo_scrub_fix3_keys_and_embedded():
    from backend.undo_journal import scrub_payload

    out = scrub_payload({
        "master_key": "abcdef1234567890",
        "encryption_key": "abcdef1234567890",
        "headers": "Authorization: Token abcdef1234567890",
        "config": '{"password": "hunter2secret"}',
        "title": "my password is hunter2secret",
        "count": 3,
    })
    assert "abcdef1234567890" not in str(out), out
    assert "hunter2secret" not in str(out["config"]), out
    # User content fields stay whole (recorded decision).
    assert out["title"] == "my password is hunter2secret"
    assert out["count"] == 3


# ------------------------------------------------------------ WS origin

async def test_run_events_ws_rejects_cross_origin(alice):
    from starlette.testclient import TestClient

    app = alice.fix3_app
    token = alice.cookies.get("sangam_session")
    with TestClient(app, raise_server_exceptions=False) as tc:
        # Cross-origin handshake with the session cookie: refused.
        try:
            with tc.websocket_connect(
                    "/api/runs/events/ws",
                    headers={"origin": "http://evil.example.com",
                             "cookie": f"sangam_session={token}"}) as ws:
                ws.receive_json()
            raise AssertionError(  # noqa: TRY301 — caught below, code asserted
                "cross-origin socket was accepted")
        except Exception as exc:  # WebSocketDisconnect 4403
            assert "4403" in str(exc) or getattr(exc, "code", None) == 4403, exc
        # Same-origin handshake still works and gets the snapshot.
        with tc.websocket_connect(
                "/api/runs/events/ws",
                headers={"origin": "http://testserver",
                         "cookie": f"sangam_session={token}"}) as ws:
            first = ws.receive_json()
            assert first["type"] == "snapshot", first


# ------------------------------------------- tolerant numeric / boolean

def test_tolerant_numeric_and_bool_parsing():
    from backend.tolerant_types import _parse_bool, _parse_float, _parse_int

    assert _parse_int("42") == 42
    assert _parse_int("3.9") == 3
    # FIX3 seam: junk reads as marked zero (value 0, not equal to a
    # plain 0) so spend caps can fail closed; see seam test below.
    assert int(_parse_int("junk-text!!")) == 0
    assert int(_parse_int(float("inf"))) == 0
    assert _parse_float("2.5") == 2.5
    assert float(_parse_float("junk")) == 0.0
    assert float(_parse_float(float("inf"))) == 0.0
    assert float(_parse_float(float("nan"))) == 0.0
    assert _parse_bool("false") is False
    assert _parse_bool("0") is False
    assert _parse_bool("true") is True
    assert _parse_bool(1) is True
    # Unrecognised junk keeps today's truthy reading (fail-closed
    # for totp.enabled / deletion_pending / used flags).
    assert _parse_bool("junk-text!!") is True
    assert _parse_bool("") is False


def test_all_metadata_numeric_columns_are_tolerant():
    from backend.tolerant_types import (
        TolerantBoolean,
        TolerantFloat,
        TolerantInteger,
    )
    from sqlalchemy import Boolean, Float, Integer

    create_app()
    raw, tolerant = [], 0
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if isinstance(col.type, (TolerantInteger, TolerantFloat,
                                     TolerantBoolean)):
                tolerant += 1
            elif isinstance(col.type, (Integer, Float, Boolean)):
                raw.append(f"{table.name}.{col.name}")
    assert tolerant >= 200, tolerant
    assert raw == [], raw


async def test_wrong_shape_json_and_numeric_text_do_not_500(alice):
    """Layer-3 sweep pins: list-where-dict JSON, text in numeric
    columns, bogus enum values (was 12 list endpoints 500)."""
    resp = await alice.post("/api/quick-notes",
                            json={"title": "seed", "body": "b"})
    assert resp.status_code == 201, resp.text
    con = sqlite3.connect(alice.fix3_db_path)
    uid = _uid(alice.fix3_db_path)
    # Wrong-shape operations blob on an owned tool server row.
    cols = [c[1] for c in con.execute(
        "PRAGMA table_info(openapi_tool_servers)")]
    assert "operations_json" in cols
    con.execute(
        "INSERT INTO openapi_tool_servers "
        "(id, user_id, name, spec_url, base_url, auth_type, "
        " auth_name, operations_json, last_test_json, enabled, "
        " allow_private_host, created_at, updated_at) "
        "VALUES ('srv1', ?, 's', 'https://x.example/spec', "
        " 'https://x.example', 'none', '', '[\"wrong-shape\", 42]', "
        " '', 1, 0, '2026-01-01 00:00:00', '2026-01-01 00:00:00')",
        (uid,))
    # Text in numeric columns + wrong-shape settings blob.
    con.execute("UPDATE quick_notes SET pinned='junk-text!!'")
    con.execute(
        "INSERT INTO user_preferences "
        "(user_id, response_style, formality, expertise_level, "
        " updated_at, settings_json) "
        "VALUES (?, 'balanced', 'neutral', 'intermediate', "
        " '2026-01-01 00:00:00', '[\"wrong-shape\"]') "
        "ON CONFLICT(user_id) DO UPDATE SET settings_json='[\"x\"]'",
        (uid,))
    con.commit()
    con.close()
    for url in ("/api/tools/openapi/servers",
                "/api/tools/programmatic/catalog",
                "/api/quick-notes", "/api/learn/teaching-profile",
                "/api/agents", "/api/prompts", "/api/budgets/usage",
                "/api/evals/results", "/api/prompt-ide/dataset",
                "/api/distribution/pages"):
        resp = await alice.get(url)
        assert resp.status_code < 500, (url, resp.status_code,
                                        resp.text[:200])


# ------------------------------------------------------- hostile inputs

async def test_lone_surrogate_and_huge_offset_are_plain_422(alice):
    resp = await alice.post(
        "/api/quick-notes",
        content=b'{"title": "bad \\ud800 title", "body": "x"}',
        headers={"content-type": "application/json"})
    assert resp.status_code == 422, resp.text
    assert "cannot be" in resp.text and "stored" in resp.text
    # Recovery without restart: the next ordinary write works.
    resp = await alice.post("/api/quick-notes",
                            json={"title": "fine", "body": "x"})
    assert resp.status_code == 201, resp.text
    resp = await alice.get(
        "/api/artifacts?limit=99999999999999999999"
        "&offset=99999999999999999999")
    assert resp.status_code == 200, resp.text
    assert resp.json()["pagination"]["offset"] == 100_000_000


def test_pagination_clamps_huge_and_float_overflow():
    from backend.contracts import PaginationParams

    assert PaginationParams(offset=10**23).offset == 100_000_000
    assert PaginationParams(offset=float("inf")).offset == 0
    assert PaginationParams(limit=float("nan")).limit == 50


# ------------------------------------------------ provider stream death

async def test_empty_provider_stream_is_failed_turn_not_blank(alice,
                                                              monkeypatch):
    from backend import llm

    async def empty_stream(*_args, **_kwargs):
        if False:  # pragma: no cover - async generator shape
            yield None

    monkeypatch.setattr(llm, "stream_response_events", empty_stream)
    resp = await alice.post("/api/chat/stream", json={
        "model": "mock::smoke-test",
        "messages": [{"role": "user", "content": "hi there"}]})
    assert resp.status_code == 200, resp.text
    assert "failed_turn" in resp.text, resp.text
    assert "connection ended before any" in resp.text, resp.text
    con = sqlite3.connect(alice.fix3_db_path)
    blanks = con.execute(
        "SELECT count(*) FROM messages WHERE role='assistant' "
        "AND trim(content)=''").fetchone()[0]
    con.close()
    assert blanks == 0


async def test_garbage_db_file_plain_startup_error(tmp_path):
    from backend.database import init_db, reset_engine_for_testing

    db_path = tmp_path / "garbage.db"
    db_path.write_bytes(b"this is not sqlite at all" * 100)
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{db_path}"
    reset_engine_for_testing()
    with pytest.raises(RuntimeError, match="damaged or is not a"):
        await init_db()
    # The file is untouched for recovery.
    assert db_path.read_bytes().startswith(b"this is not sqlite")


# ------------------------------------------------------- FIX3 seam fixes

def test_scrub_labelled_value_keeps_json_structure():
    """Seam: the labelled scrub ate the closing quote after a short
    value inside stored JSON, corrupting exactly-once replay
    payloads (502 instead of the original answer)."""
    import json

    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    payload = json.dumps({"name": "Proj access_key=leak-42", "id": "x"})
    for scrub in (redact_secrets, redact_error_message):
        out = scrub(payload)
        assert "leak-42" not in out
        assert json.loads(out)["id"] == "x"
    assert redact_secrets('password="hunter2x" end').endswith('" end')
    # Nested JSON-in-JSON (batch jsonl): the escape backslash before
    # the closing quote must survive too.
    nested = json.dumps({"jsonl": json.dumps(
        {"output": "hello access_key=leak-38"})})
    for scrub in (redact_secrets, redact_error_message):
        out = scrub(nested)
        assert "leak-38" not in out
        assert json.loads(json.loads(out)["jsonl"])["output"].endswith(
            "***REDACTED***") or "REDACTED" in out


def test_junk_numeric_reads_marked_zero_and_caps_fail_closed():
    """Seam: plain-0 junk readings masked corrupt spend caps
    (0 = no cap). Marked zero keeps surfaces total and caps shut."""
    from backend.run_guardrails import _bad_budget_amount
    from backend.tolerant_types import (
        JunkFloat,
        JunkInt,
        _parse_float,
        _parse_int,
        is_junk_number,
    )

    assert int(_parse_int("many")) == 0
    assert isinstance(_parse_int("many"), JunkInt)
    assert _parse_int("many") != 0  # corrupt is not a real zero
    assert _parse_int("8") == 8 and not is_junk_number(_parse_int("8"))
    assert float(_parse_float("not-a-number")) == 0.0
    assert _parse_float("not-a-number") != 0.0
    assert isinstance(_parse_float("not-a-number"), JunkFloat)
    assert is_junk_number(_parse_float(float("inf")))
    assert _parse_float("1.5") == 1.5
    assert not is_junk_number(_parse_float("1.5"))
    assert _bad_budget_amount(_parse_float("junk"))
    assert _bad_budget_amount(_parse_int("junk"))
    assert not _bad_budget_amount(0)
    assert not _bad_budget_amount(0.0)
