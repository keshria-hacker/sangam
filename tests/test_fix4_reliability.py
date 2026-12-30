"""FIX4-REL (fix-and-perfect round 4, reliability): regression pins.

Defects found by the sweep and fixed here:
1. Blob bytes in TEXT/VARCHAR columns 500'd list/detail/export
   (FIX3's recorded leftover): tolerant String/Text read side +
   tolerant connection text_factory for CAST reads.
2. Corrupt account-budget caps read as "no cap" and paid calls
   preflighted allowed unbounded: enforcement fails closed, valid
   caps keep enforcing, local-free still works, re-save heals.
3. Disk-full / read-only / locked / damaged DB and unique-write
   races answered generic 500: plain 507/503/409 recovery wording.
4. Provider timeout/network/etc. surfaced raw OS/provider text:
   plain recovery messages.

SAFETY: per-test tmp_path SQLite file, TEST_MODE=1 before backend
imports (test_fix3_reliability.py pattern).
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import httpx  # noqa: E402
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
    db_path = tmp_path / "fix4.db"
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
        ac.fix4_db_path = db_path  # type: ignore[attr-defined]
        ac.fix4_app = app  # type: ignore[attr-defined]
        yield ac
    await engine.dispose()


@pytest.fixture
async def alice(client):
    resp = await client.post("/api/auth/register", json={
        "username": "alice_fix4", "password": "TestPass123!"})
    assert resp.status_code == 201, resp.text
    client.headers["X-CSRF-Token"] = client.cookies.get("sangam_csrf") or ""
    return client


def _sql(db_path, *statements):
    con = sqlite3.connect(db_path)
    try:
        for stmt in statements:
            con.execute(stmt)
        con.commit()
    finally:
        con.close()


# ------------------------------------------------------- blob-in-TEXT

def test_parse_stored_text_never_returns_bytes():
    from backend.tolerant_types import _parse_stored_text

    assert _parse_stored_text("hello") == "hello"
    assert _parse_stored_text(b"\xff\xfeA\x00B") == "\ufffd\ufffdA\x00B"
    assert _parse_stored_text(42) == "42"


def test_all_metadata_text_columns_are_tolerant():
    """No raw String/Text column may creep back in (the class)."""
    from backend.tolerant_types import TolerantString, TolerantText
    from sqlalchemy import String, Text

    create_app()  # registers every model module
    raw, tolerant = [], 0
    for table in Base.metadata.tables.values():
        for col in table.columns:
            if isinstance(col.type, (TolerantString, TolerantText)):
                tolerant += 1
            elif isinstance(col.type, (String, Text)):
                raw.append(f"{table.name}.{col.name}")
    assert tolerant >= 1000, tolerant
    assert raw == [], raw


async def test_blob_bytes_in_text_columns_do_not_500(alice):
    note = await alice.post("/api/quick-notes",
                            json={"title": "n1", "body": "hello"})
    assert note.status_code == 201, note.text
    chat = await alice.post("/api/chats",
                            json={"model": "mock::smoke-test",
                                  "title": "c1"})
    assert chat.status_code in (200, 201), chat.text
    chat_id = chat.json()["id"]
    _sql(alice.fix4_db_path,
         "UPDATE quick_notes SET title=X'FFFE410042', "
         "body=X'FFFE410042'",
         "UPDATE chats SET title=X'FFFE410042'")
    for url in ("/api/quick-notes", "/api/chats",
                f"/api/chats/{chat_id}",
                f"/api/chats/{chat_id}/export?format=md"):
        resp = await alice.get(url)
        assert resp.status_code == 200, (url, resp.text[:200])


# ------------------------------------------------- budget fail-closed

def test_policy_to_dict_names_corrupt_caps_keeps_valid():
    from backend.budgets import policy_to_dict
    from backend.tolerant_types import JunkFloat

    row = SimpleNamespace(
        daily_soft_usd=None, daily_hard_usd=5.0, monthly_soft_usd=None,
        monthly_hard_usd=JunkFloat(0.0), on_hard_cap="refuse",
        unknown_price="bogus!!",
        per_provider_json='{"openai": {"daily_hard_usd": "lots"},'
                          ' "groq": {"daily_hard_usd": 2.0}}',
        per_model_json="{corrupt")
    policy = policy_to_dict(row)
    assert policy["daily_hard_usd"] == 5.0
    assert policy["per_provider"] == {
        "groq": {"daily_hard_usd": 2.0, "monthly_hard_usd": None}}
    assert policy["unknown_price"] == "refuse"
    assert set(policy["corrupt_caps"]) == {
        "monthly_hard_usd", "unknown_price",
        "per_provider.openai", "per_model"}


async def _preflight(alice, model="openai::gpt-4o"):
    resp = await alice.post("/api/budgets/preflight", json={
        "model": model, "prompt_chars": 4000, "max_tokens": 1000})
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.parametrize("corruption", [
    "UPDATE account_budgets SET daily_hard_usd='junk!!'",
    "UPDATE account_budgets SET daily_hard_usd=-5",
    "UPDATE account_budgets SET daily_hard_usd=9e999",
    "UPDATE account_budgets SET daily_hard_usd=NULL, "
    "per_provider_json='{corrupt'",
    "UPDATE account_budgets SET unknown_price='bogus!!'",
])
async def test_corrupt_budget_cap_refuses_paid_call(alice, corruption):
    resp = await alice.put("/api/budgets", json={
        "daily_hard_usd": 5.0, "unknown_price": "refuse",
        "per_provider": {"openai": {"daily_hard_usd": 1.0}}})
    assert resp.status_code == 200, resp.text
    _sql(alice.fix4_db_path, corruption)
    verdict = await _preflight(alice)
    assert verdict["allowed"] is False, verdict
    assert verdict["refusal"]["kind"] == "corrupt_cap"
    assert "Settings" in verdict["refusal"]["message"]
    # Known-free local fallback is never bricked by a damaged cap.
    local = await _preflight(alice, model="ollama::llama3")
    assert local["allowed"] is True, local
    # Re-saving the budget heals the row.
    resp = await alice.put("/api/budgets", json={"daily_hard_usd": 5.0})
    assert resp.status_code == 200, resp.text
    assert (await _preflight(alice))["allowed"] is True


async def test_corrupt_soft_cap_only_warns(alice):
    resp = await alice.put("/api/budgets", json={
        "daily_soft_usd": 1.0, "daily_hard_usd": 50.0})
    assert resp.status_code == 200, resp.text
    _sql(alice.fix4_db_path,
         "UPDATE account_budgets SET daily_soft_usd='junk!!'")
    verdict = await _preflight(alice)
    assert verdict["allowed"] is True, verdict
    assert any("soft" in w for w in verdict["warnings"])


async def test_corrupt_ledger_spend_refuses_paid_call(alice):
    resp = await alice.put("/api/budgets",
                           json={"daily_hard_usd": 50.0})
    assert resp.status_code == 200, resp.text
    con = sqlite3.connect(alice.fix4_db_path)
    uid = con.execute("SELECT id FROM users").fetchone()[0]
    con.execute(
        "INSERT INTO usage_ledger (id, user_id, modality, provider, "
        "model, status, estimated_cost_usd, created_at) VALUES "
        "('fix4row', ?, 'chat', 'openai', 'gpt-4o', 'ok', 'junk!!', "
        "datetime('now'))", (uid,))
    con.commit()
    con.close()
    verdict = await _preflight(alice)
    assert verdict["allowed"] is False, verdict
    assert verdict["refusal"]["kind"] == "corrupt_cap"


# ---------------------------------------------- plain storage recovery

def test_plain_db_error_classes():
    from backend.database import plain_db_error

    cases = [
        ("database or disk is full", 507, "disk is full"),
        ("attempt to write a readonly database", 503, "read-only"),
        ("database is locked", 503, "busy"),
        ("database disk image is malformed", 503, "damaged"),
        ("unable to open database file", 503, "could not open"),
        ("no such table: chats", 503, "Restart Sangam"),
    ]
    for text, status, needle in cases:
        plain = plain_db_error(Exception(text))
        assert plain is not None and plain[0] == status, text
        assert needle in plain[1], text
    assert plain_db_error(Exception("something else")) is None


async def test_disk_full_save_is_plain_507(alice):
    from sqlalchemy import event

    engine = get_engine()
    con = sqlite3.connect(alice.fix4_db_path)
    page_count = con.execute("PRAGMA page_count").fetchone()[0]
    con.close()

    @event.listens_for(engine.sync_engine, "connect")
    def _cap(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute(f"PRAGMA max_page_count={page_count + 1}")
        cur.close()

    await engine.dispose()  # pooled conns reopen under the cap
    resp = await alice.post("/api/quick-notes", json={
        "title": "big", "body": "y" * 200_000})
    assert resp.status_code == 507, resp.text
    assert "disk is full" in resp.json()["detail"]
    assert resp.json()["error"]["code"] == "insufficient_storage"
    # Reads still work; nothing half-saved.
    resp = await alice.get("/api/quick-notes")
    assert resp.status_code == 200, resp.text


async def test_concurrent_same_username_register_no_500(client):
    async def register():
        async with AsyncClient(
                transport=ASGITransport(
                    app=client.fix4_app, raise_app_exceptions=False),
                base_url="http://test") as ac:
            return await ac.post("/api/auth/register", json={
                "username": "racer_fix4", "password": "TestPass123!"})

    results = await asyncio.gather(*[register() for _ in range(6)])
    statuses = [r.status_code for r in results]
    assert statuses.count(201) == 1, statuses
    assert all(s < 500 for s in statuses), statuses


async def test_init_db_disk_full_plain_error(tmp_path, monkeypatch):
    from backend import database

    db_path = tmp_path / "full.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{db_path}"
    reset_engine_for_testing()
    engine = get_engine()
    from sqlalchemy import event

    @event.listens_for(engine.sync_engine, "connect")
    def _cap(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA max_page_count=10")
        cur.close()

    with pytest.raises(RuntimeError, match="could not start its database"):
        await database.init_db()
    await engine.dispose()


# -------------------------------------------- plain provider messages

def test_provider_errors_plain_recovery_messages():
    from backend.response_events import normalize_error

    def http_error(status):
        return httpx.HTTPStatusError(
            f"{status} raw provider text password=hunter2",
            request=httpx.Request("POST", "https://provider.invalid"),
            response=httpx.Response(status))

    cases = [
        (httpx.ReadTimeout("timed out"), "timed out"),
        (httpx.ConnectError("Name or service not known"),
         "could not reach the provider"),
        (http_error(401), "Check the API key"),
        (http_error(404), "not available"),
        (http_error(500), "having trouble"),
        (http_error(400), "refused this request as invalid"),
    ]
    for exc, needle in cases:
        err = normalize_error(exc)
        assert needle in err.message, (exc, err.message)
        assert "hunter2" not in err.message
        assert "Name or service" not in err.message


def test_local_model_plain_words_survive_normalize():
    """FIX4 seam: P38 Ollama next-step words keep message + category."""
    from backend.response_events import normalize_error

    err = normalize_error(RuntimeError(
        "The local model 'smollm2:360m' is not downloaded in Ollama "
        "yet (model not found). Download it in Settings, or run "
        "`ollama pull smollm2:360m` in a terminal."))
    assert err.category.value == "model_not_found"
    assert "ollama pull smollm2:360m" in err.message

    err = normalize_error(RuntimeError(
        "Sangam could not connect to Ollama on this computer — the "
        "connection was refused. Start the Ollama app (or run "
        "`ollama serve` in a terminal)."))
    assert err.category.value == "network_error"
    assert err.retryable is True
    assert "ollama serve" in err.message

    err = normalize_error(RuntimeError(
        "Ollama on this computer took too long to answer."))
    assert err.category.value == "timeout"
    assert err.retryable is True
