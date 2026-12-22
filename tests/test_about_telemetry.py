"""Docs/process batch (SG-0173 / SG-0174, D-DOC2-1–D-DOC2-6).

SG-0173: the in-app About surface — GET /api/about (version, changelog
parsed live from the repo-root CHANGELOG.md, allowlisted in-repo documents,
honest support note) + GET /api/about/doc/{name} (allowlist only).
SG-0174: transparent, default-off opt-in for anonymous performance
telemetry — one shared opt-in helper, record_event off-by-default /
opted-out / opted-in behaviour, the ChatStreamSample declared-fields
schema, the in-memory ledger's declared fields, and the per-user
inspection endpoint GET /analytics/my-events. No telemetry is ever sent
anywhere: local recording only.

SAFETY: per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports. No public internet. No live provider.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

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
from fastapi.testclient import TestClient  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"


def _make_instance(base: Path, monkeypatch):
    """A fresh app instance on its own DB + uploads dir."""
    os.environ["CHROMA_DB_PATH"] = str(base / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    db_path = base / "test.db"
    uploads_dir = base / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", uploads_dir)
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app()), db_path, uploads_dir


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _user_id(username):
    from backend.models import User
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return (await db.scalar(select(User).where(User.username == username))).id

    return asyncio.run(_run())


def _second_account(client, username):
    """Second account: registration only creates the first account (the
    Phase 2 precedent), so seed the user in the DB, then log in."""
    import secrets as _secrets

    from backend.auth import _hash_password
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = _secrets.token_hex(16)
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


def _set_opt_in(user_id, value: bool):
    from backend.models import UserPreference

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UserPreference(user_id=user_id,
                                  settings_json=json.dumps({"analyticsOptIn": value})))
            await db.commit()

    asyncio.run(_run())


async def _db_session(db_file):
    """A real async SQLite session factory against a temp DB with all tables."""
    import backend.models  # noqa: F401 — registers tables on Base.metadata

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{db_file}"
    reset_engine_for_testing()

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(engine, expire_on_commit=False)


async def _make_user(db, username: str) -> str:
    from backend.models import User

    user = User(username=username, password_salt="s", password_hash="h")
    db.add(user)
    await db.flush()
    return user.id


# ------------------------------------------------------------------ SG-0173


def test_about_shape_and_changelog(tmp_path, monkeypatch):
    """SG-0173: GET /api/about returns version, changelog, documents, support."""
    client, _db, _uploads = _make_instance(tmp_path, monkeypatch)
    headers = _auth_headers(client, "about_user")
    r = client.get("/api/about", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["version"] == "1.0.0"
    assert data["update_available"] is False
    assert isinstance(data["changelog"], list) and data["changelog"]
    for entry in data["changelog"]:
        assert set(entry) == {"title", "body"}
        assert entry["title"]
    # The changelog is parsed from the real repo file, not hard-coded:
    # its first entry is the file's first ## section (the current
    # phase heading after each milestone consolidation).
    first_section = next(
        line[3:].strip()
        for line in (_ROOT / "CHANGELOG.md").read_text(
            encoding="utf-8").splitlines()
        if line.startswith("## "))
    assert data["changelog"][0]["title"] == first_section
    assert {d["id"] for d in data["documents"]} == {
        "changelog", "credits", "notice", "architecture"}
    for doc in data["documents"]:
        assert doc["title"] and doc["path"]
    assert data["support"]["repository_url"] == "https://github.com/keshria-hacker/sangam"
    assert "self-hosted" in data["support"]["note"]


def test_about_doc_allowlist(tmp_path, monkeypatch):
    """SG-0173: GET /api/about/doc/{name} serves allowlisted docs, 404s others."""
    client, _db, _uploads = _make_instance(tmp_path, monkeypatch)
    headers = _auth_headers(client, "about_doc_user")
    r = client.get("/api/about/doc/credits", headers=headers)
    assert r.status_code == 200, r.text
    assert "Third-party notices" in r.text
    r = client.get("/api/about/doc/changelog", headers=headers)
    assert r.status_code == 200, r.text
    assert "Sangam changelog" in r.text
    for bad in ("nonexistent", "config", "docs/planning/RESUME.md"):
        assert client.get(f"/api/about/doc/{bad}", headers=headers).status_code == 404, bad
    # No cookie jar on a fresh client: unauthenticated is 401, not a doc.
    fresh = TestClient(client.app)
    assert fresh.get("/api/about/doc/credits").status_code == 401
    # A ".." name never reaches the route through HTTP (clients normalize
    # dot segments), so pin the handler directly: it must refuse it.
    from backend.api_routes.providers_routes import about_document
    from fastapi import HTTPException as _HTTPException

    with pytest.raises(_HTTPException) as excinfo:
        asyncio.run(about_document(".."))
    assert excinfo.value.status_code == 404
    with pytest.raises(_HTTPException) as excinfo:
        asyncio.run(about_document("docs/planning/RESUME.md"))
    assert excinfo.value.status_code == 404


def test_parse_changelog_units():
    """SG-0173: the changelog parser takes ## sections, never invents entries."""
    from backend.api_routes.providers_routes import parse_changelog

    assert parse_changelog("") == []
    assert parse_changelog("# Title only\n\nNo sections.\n") == []
    entries = parse_changelog(
        "## 2026-12-05 — Docs batch\n\n- About surface added.\n- Telemetry opt-in.\n\n## 2026-12-04 — Older\n\n- Something else.\n")
    assert [e["title"] for e in entries] == ["2026-12-05 — Docs batch", "2026-12-04 — Older"]
    assert entries[0]["body"] == "- About surface added.\n- Telemetry opt-in."
    assert parse_changelog("## A\n\nx\n## B\n\ny\n## C\n\nz\n", limit=2) == [
        {"title": "A", "body": "x"}, {"title": "B", "body": "y"}]


# ------------------------------------------------------------------ SG-0174


@pytest.mark.parametrize("blob,expected", [
    (None, False),
    ("", False),
    ("not json", False),
    ("[]", False),
    ("{}", False),
    ('{"analyticsOptIn": false}', False),
    ('{"analyticsOptIn": 1}', False),
    ('{"analyticsOptIn": "true"}', False),
    ('{"analyticsOptIn": true}', True),
])
def test_is_telemetry_opted_in(blob, expected):
    """SG-0174: only an explicit boolean analyticsOptIn:true opts in."""
    from backend.analytics.events import is_telemetry_opted_in

    assert is_telemetry_opted_in(blob) is expected


@pytest.mark.asyncio
async def test_record_event_off_by_default(tmp_path, monkeypatch):
    """SG-0174: telemetry is off by default — flag off, no pref, opt-out."""
    from backend.analytics import events as ae
    from backend.analytics import record_event
    from backend.config import settings as _settings

    monkeypatch.setattr(_settings, "FEATURE_ANALYTICS", False)
    maker = await _db_session(tmp_path / "unit.db")
    async with maker() as db:
        uid = await _make_user(db, "telemetry_off_u1")
        # Flag off: nothing records, even with an opt-in preference.
        from backend.models import UserPreference

        db.add(UserPreference(user_id=uid,
                              settings_json=json.dumps({"analyticsOptIn": True})))
        await db.commit()
        assert await record_event(db, uid, ae.MESSAGE_SENT, {"model": "m1"}) is False
        # No user: never records.
        assert await record_event(db, None, ae.MESSAGE_SENT, {}) is False

    monkeypatch.setattr(_settings, "FEATURE_ANALYTICS", True)
    maker2 = await _db_session(tmp_path / "second.db")
    async with maker2() as db:
        uid = await _make_user(db, "telemetry_off_u2")
        # Flag on but no preference row at all: opted out.
        assert await record_event(db, uid, ae.MESSAGE_SENT, {"model": "m1"}) is False
        # Flag on, explicit opt-out: nothing records.
        from backend.models import UserPreference

        db.add(UserPreference(user_id=uid,
                              settings_json=json.dumps({"analyticsOptIn": False})))
        await db.commit()
        assert await record_event(db, uid, ae.MESSAGE_SENT, {"model": "m1"}) is False
        from backend.models import AnalyticsEvent
        from sqlalchemy import func, select

        assert await db.scalar(select(func.count()).select_from(AnalyticsEvent)) == 0


@pytest.mark.asyncio
async def test_record_event_opted_in_stores_only_declared_fields(tmp_path, monkeypatch):
    """SG-0174: opted-in recording stores exactly the declared properties."""
    from backend.analytics import events as ae
    from backend.analytics import record_event
    from backend.config import settings as _settings

    monkeypatch.setattr(_settings, "FEATURE_ANALYTICS", True)
    maker = await _db_session(tmp_path / "unit.db")
    async with maker() as db:
        uid = await _make_user(db, "telemetry_on_u1")
        from backend.models import UserPreference

        db.add(UserPreference(user_id=uid,
                              settings_json=json.dumps({"analyticsOptIn": True})))
        await db.commit()
        props = {"model": "m1", "input_tokens": 12, "output_tokens": 3}
        assert await record_event(db, uid, ae.MESSAGE_SENT, props) is True
        from backend.models import AnalyticsEvent
        from sqlalchemy import select

        row = (await db.execute(select(AnalyticsEvent))).scalars().one()
        assert row.user_id == uid
        assert row.event_type == ae.MESSAGE_SENT
        # Exactly what the caller declared — no content, no identifiers
        # added by the recording path itself.
        assert json.loads(row.properties) == props


@pytest.mark.asyncio
async def test_stream_telemetry_gate_resolves_opt_in(tmp_path):
    """SG-0174: the chat-stream gate reads the caller's opt-in, fails closed."""
    from backend.api_routes.chat_stream_routes import telemetry_opted_in_for_user

    maker = await _db_session(tmp_path / "gate.db")
    async with maker() as db:
        uid = await _make_user(db, "telemetry_gate_u1")
        # No preference row: opted out.
        assert await telemetry_opted_in_for_user(db, uid) is False
        from backend.models import UserPreference

        pref = UserPreference(user_id=uid,
                              settings_json=json.dumps({"analyticsOptIn": False}))
        db.add(pref)
        await db.commit()
        assert await telemetry_opted_in_for_user(db, uid) is False
        pref.settings_json = json.dumps({"analyticsOptIn": True})
        await db.commit()
        assert await telemetry_opted_in_for_user(db, uid) is True
        # A corrupt blob fails closed to opted out.
        pref.settings_json = "{not json"
        await db.commit()
        assert await telemetry_opted_in_for_user(db, uid) is False


def test_chat_stream_sample_rejects_undeclared_fields():
    """SG-0174: the persisted performance sample accepts only declared counts."""
    from backend.api_routes.analytics_routes import ChatStreamSample
    from pydantic import ValidationError

    ok = ChatStreamSample(missing_events=None, render_updates=10,
                          slow_render_updates=1, frame_samples=5, delayed_frames=1)
    assert ok.render_updates == 10
    with pytest.raises(ValidationError):
        # No message text, identifiers or raw timings can sneak in.
        ChatStreamSample(missing_events=None, render_updates=10,
                         slow_render_updates=1, prompt_text="hello")
    with pytest.raises(ValidationError):
        ChatStreamSample(missing_events=None, render_updates=10,
                         slow_render_updates=99)


def test_telemetry_ledger_declared_fields_only():
    """SG-0174: the in-memory ledger carries only the declared fields."""
    import dataclasses

    from backend.contracts import TelemetryLedger

    ledger = TelemetryLedger()
    record = ledger.record(provider="ollama", model="llama3", latency_ms=123.4,
                           input_tokens=10, output_tokens=5, correlation_id="req-1")
    fields = {f.name for f in dataclasses.fields(record)}
    assert fields == {"provider", "model", "latency_ms", "input_tokens",
                      "output_tokens", "cost_usd", "success", "error_category",
                      "correlation_id", "recorded_at"}
    assert record.provider == "ollama" and record.model == "llama3"
    assert record.latency_ms == 123.4 and record.cost_usd == 0.0
    assert not hasattr(record, "user_id") and not hasattr(record, "content")
    totals = ledger.totals("ollama")
    assert totals["calls"] == 1 and totals["input_tokens"] == 10
    assert totals["avg_latency_ms"] == 123.4


def test_my_events_inspection_path(tmp_path, monkeypatch):
    """SG-0174: GET /analytics/my-events inspects only the caller's own events."""
    from backend.config import settings as _settings

    monkeypatch.setattr(_settings, "FEATURE_ANALYTICS", True)
    client, _db, _uploads = _make_instance(tmp_path, monkeypatch)
    h_alice = _auth_headers(client, "alice_telemetry")
    bob_client, h_bob = _second_account(client, "bob_telemetry")
    alice_id = _user_id("alice_telemetry")
    _set_opt_in(alice_id, True)

    from backend.analytics import events as ae
    from backend.analytics import record_event

    async def _record():
        async with AsyncSessionLocal() as db:
            assert await record_event(db, alice_id, ae.MESSAGE_SENT,
                                      {"model": "m1"}) is True

    asyncio.run(_record())
    r = client.get("/api/analytics/my-events", headers=h_alice)
    assert r.status_code == 200, r.text
    events = r.json()["events"]
    assert len(events) == 1
    assert events[0]["event_type"] == ae.MESSAGE_SENT
    assert events[0]["properties"] == {"model": "m1"}
    assert events[0]["created_at"]
    # Another account sees none of Alice's events; limit clamps.
    assert bob_client.get("/api/analytics/my-events", headers=h_bob).json()["events"] == []
    assert client.get("/api/analytics/my-events?limit=500", headers=h_alice).json()["limit"] == 100
    # No cookie jar on a fresh client: unauthenticated is 401, not data.
    fresh = TestClient(client.app)
    assert fresh.get("/api/analytics/my-events").status_code == 401


def test_my_events_flag_off_404(tmp_path, monkeypatch):
    """SG-0174: the inspection path is 404 while the analytics flag is off."""
    client, _db, _uploads = _make_instance(tmp_path, monkeypatch)
    h = _auth_headers(client, "carol_telemetry")
    assert client.get("/api/analytics/my-events", headers=h).status_code == 404
