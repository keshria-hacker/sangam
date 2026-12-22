"""P48-PERF: startup column scan, telling poll conditional + no
rewrite, concurrent/boundary stress, runbook pointer.

Measured before (shared throttled VM, existing-DB fixture,
interleaved A/B against the Phase 47 tree): _add_missing_columns
201 statements, median 75-272 ms across rounds; telling digest
with 50 already-shown pending events 3 statements including an
UPDATE of every row, 19,868 B body shipped on every 60 s poll.
After: 2 statements (BEGIN + one joined pragma_table_info scan),
median 8-13 ms; digest 2 SELECTs and no UPDATE once shown, and
the HTTP poll revalidates by ETag (304/0 B) unless a speak
sentence is pending. First-load unchanged 448,426 B gz (the
telling strip is lazy; budget 455,000 not raised).
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


# --- startup: one column scan, same upgrades -------------------------------

def test_add_missing_columns_one_scan_and_upgrades_legacy(tmp_path):
    from backend.database import _add_missing_columns, _register_models
    from sqlalchemy import event, text
    from sqlalchemy.ext.asyncio import create_async_engine

    _register_models()
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'legacy.db'}")
    statements: list[str] = []

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _count(conn, cursor, statement, params, context, executemany):  # noqa: PLR0917 — SQLAlchemy event signature
        statements.append(statement)

    async def scenario():
        async with engine.begin() as conn:
            # Legacy shapes: chats predates the explicit `locked`
            # column and the generic-backstop `summary` column;
            # projects predates explicit `memory`.
            await conn.execute(text(
                "CREATE TABLE chats (id VARCHAR(12) PRIMARY KEY)"))
            await conn.execute(text(
                "CREATE TABLE projects (id VARCHAR(12) PRIMARY KEY)"))
        statements.clear()
        async with engine.begin() as conn:
            await _add_missing_columns(conn)
        first = list(statements)
        async with engine.begin() as conn:
            chats = {row[1] for row in (await conn.execute(
                text("PRAGMA table_info(chats)"))).fetchall()}
            projects = {row[1] for row in (await conn.execute(
                text("PRAGMA table_info(projects)"))).fetchall()}
        assert "locked" in chats          # explicit entry, rich default
        assert "summary" in chats         # generic backstop
        assert "memory" in projects       # explicit entry
        # One joined scan + the ALTERs that were actually needed;
        # the old per-table PRAGMA walk was 201 statements here.
        alters = [s for s in first if s.startswith("ALTER")]
        scans = [s for s in first if "pragma_table_info" in s]
        assert len(scans) == 1, first
        assert len(first) == len(alters) + len(scans)
        # Idempotent: a current database costs the one scan only.
        statements.clear()
        async with engine.begin() as conn:
            await _add_missing_columns(conn)
        assert len(statements) == 1, statements  # the scan only
        await engine.dispose()

    _run(scenario())


# --- telling digest: shown marking writes only fresh rows ------------------

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p48.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p48_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="p48_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(User).where(
            User.username == username))).scalars().first()
        return row.id


def test_digest_marks_only_fresh_and_payload_stable(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _run(_user_id())

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.telling import save_prefs, tell

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid, {"quiet_start": None,
                                       "quiet_end": None})
            for i in range(5):
                await tell(db, user_id=uid, source="job",
                           importance="info", title=f"Done {i}",
                           dedupe_key=f"p48:{i}")
            await db.commit()

    _run(seed())
    first = client.get("/api/telling", headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["fresh_count"] == 5
    etag1 = first.headers.get("etag")
    assert etag1
    second = client.get("/api/telling", headers=headers)
    assert second.json()["fresh_count"] == 0
    # Everything except fresh_count is byte-stable across polls.
    a, b = first.json(), second.json()
    a.pop("fresh_count")
    b.pop("fresh_count")
    assert a == b
    etag2 = second.headers.get("etag")
    assert etag2 and etag2 != etag1
    # Unchanged poll: 304, no body.
    third = client.get("/api/telling", headers={
        **headers, "X-Sangam-If-None-Match": etag2})
    assert third.status_code == 304
    assert third.content == b""
    # A change (ack) answers in full even with the old etag.
    event_id = second.json()["info"][0]["id"]
    ack = client.post(f"/api/telling/{event_id}/ack",
                      headers=headers, json={})
    assert ack.status_code == 200, ack.text
    fourth = client.get("/api/telling", headers={
        **headers, "X-Sangam-If-None-Match": etag2})
    assert fourth.status_code == 200
    assert fourth.json()["counts"]["info"] == 4


def test_digest_poll_writes_nothing_once_shown(tmp_path, monkeypatch):
    from sqlalchemy import event

    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = _run(_user_id())

    async def scenario():
        from backend.database import AsyncSessionLocal, get_engine
        from backend.telling import digest, save_prefs, tell

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid, {"quiet_start": None,
                                       "quiet_end": None})
            for i in range(10):
                await tell(db, user_id=uid, source="job",
                           importance="info", title=f"Done {i}",
                           dedupe_key=f"p48w:{i}")
            await db.commit()
        statements: list[str] = []

        @event.listens_for(get_engine().sync_engine,
                           "before_cursor_execute")
        def _count(conn, cursor, statement, params, context, executemany):  # noqa: PLR0917 — SQLAlchemy event signature
            statements.append(statement.split()[0].upper())

        async with AsyncSessionLocal() as db:
            payload = await digest(db, user_id=uid)
            await db.commit()
        assert payload["fresh_count"] == 10
        statements.clear()
        async with AsyncSessionLocal() as db:
            payload = await digest(db, user_id=uid)
            await db.commit()
        assert payload["fresh_count"] == 0
        # The every-minute poll is read-only once shown: no UPDATE
        # rewriting all ten rows (the pre-P48 behaviour).
        assert "UPDATE" not in statements, statements
        assert statements.count("SELECT") == 2, statements

    _run(scenario())


def test_pending_speak_sentence_always_answers_in_full(
        tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    uid = _run(_user_id())

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.telling import save_prefs, tell

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid, {"speak_urgent": True})
            await tell(db, user_id=uid, source="budget",
                       importance="urgent", title="Budget hit",
                       dedupe_key="p48:urgent")
            await db.commit()

    _run(seed())
    # Even a wildcard conditional gets the full body while a speak
    # sentence is pending, so a failed voice attempt retries next
    # poll exactly as before P48.
    r = client.get("/api/telling", headers={
        **headers, "X-Sangam-If-None-Match": "*"})
    assert r.status_code == 200, r.text
    assert r.json()["speak"]["text"]


# --- stress: concurrent polls + acks, boundary deliver_after ---------------

def test_concurrent_digest_and_ack_stress(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    uid = _run(_user_id())
    now = datetime.now(UTC).replace(tzinfo=None)

    async def scenario():
        from backend.database import AsyncSessionLocal
        from backend.telling import acknowledge, digest, save_prefs, tell
        from backend.telling_models import TellingEvent

        async with AsyncSessionLocal() as db:
            await save_prefs(db, uid, {"quiet_start": None,
                                       "quiet_end": None})
            ids = []
            for i in range(40):
                event, _created, _why = await tell(
                    db, user_id=uid, source="job", importance="info",
                    title=f"Done {i}", dedupe_key=f"p48s:{i}", now=now)
                ids.append(event.id)
            # Boundary rows: deliverable exactly now; the future
            # deliver_after row is a stale quiet stamp — FIX4-JARVIS
            # holds by current quiet prefs (none here), so it shows.
            db.add(TellingEvent(
                id="p48edge0000001", user_id=uid, source="job",
                importance="info", title="Edge now",
                dedupe_key="p48:edge-now", deliver_after=now,
                created_at=now))
            db.add(TellingEvent(
                id="p48edge0000002", user_id=uid, source="job",
                importance="info", title="Edge held",
                dedupe_key="p48:edge-held",
                deliver_after=now + timedelta(seconds=60),
                created_at=now))
            await db.commit()

        async def poll():
            async with AsyncSessionLocal() as db:
                payload = await digest(db, user_id=uid, now=now)
                await db.commit()
                return payload

        async def ack(event_id):
            async with AsyncSessionLocal() as db:
                row = await acknowledge(db, user_id=uid,
                                        event_id=event_id, via="strip")
                await db.commit()
                return row is not None

        # Desktop + phone polling while acks land: no lock errors,
        # no lost acks, both boundary rows deliverable (no quiet
        # hours in force; held semantics pinned in test_fix4_jarvis).
        results = await asyncio.gather(
            *[poll() for _ in range(12)],
            *[ack(event_id) for event_id in ids[:8]])
        polls, acks = results[:12], results[12:]
        assert all(acks)
        for payload in polls:
            titles = {e["title"] for e in payload["info"]}
            assert "Edge now" in titles
            assert "Edge held" in titles
            assert payload["held_count"] == 0
        final = await poll()
        assert final["counts"]["info"] == 40 - 8 + 2
        assert final["fresh_count"] == 0

    _run(scenario())


# --- frontend + docs pins ---------------------------------------------------

def test_strip_poll_is_conditional_and_resets_on_ack():
    strip = (_ROOT / "mainfiles/frontend/js/features/telling"
             / "strip.js").read_text(encoding="utf-8")
    assert "X-Sangam-If-None-Match" in strip
    assert "res.status === 304" in strip
    # Both ack paths drop the etag so the next fetch is in full.
    assert strip.count('tellingEtag = null;') >= 3  # init + 2 ack paths (P48 seam)


def test_runbook_pointer_matches_phase49_shape():
    # P51 seam: follows the measured Phase 51 shape.
    runbook = (_ROOT / "docs/OPERATOR_RUNBOOK.md").read_text(
        encoding="utf-8")
    assert "Phase 51 complete: 30 feature tabs" in runbook
    assert "Phase 45–51 local only" in runbook
    assert "Phase 47 complete:" not in runbook
