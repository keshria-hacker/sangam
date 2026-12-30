"""P49-PERF-MOBILE: startup one-scan, conditional chat list,
chat/artifact exactly-once creates, stress.

Measured before (existing-DB fixture, interleaved A/B vs base):
init_db 210 statements (184 PRAGMA create_all checkfirst + 8 CREATE
IF NOT EXISTS + 8 DROP IF EXISTS FTS opt-out churn), medians
~115-195 ms on the throttled VM. After: 11 statements, medians
~15-60 ms. Chat-list reload shipped the whole 100-row body every
sidebar open/rename/archive; unchanged now answers 304/0 B.
First-load 450,075 -> 450,292 B gz (sidebar etag + chat intent
key; budget 455,000 not raised).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p49.db'}")
    reset_engine_for_testing()

    async def _create_all():
        from backend.database import _register_models

        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p49_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code in (200, 201), r.text
    data = r.json()
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# --- startup: one scan, missing pieces still created ---------------------

def test_init_db_existing_database_is_bounded(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import get_engine, init_db, reset_engine_for_testing
    from sqlalchemy import event

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'init.db'}")
    reset_engine_for_testing()

    async def scenario():
        await init_db()  # fresh: creates everything
        statements: list[str] = []

        @event.listens_for(get_engine().sync_engine,
                           "before_cursor_execute")
        def _count(conn, cursor, statement, params, context, executemany):  # noqa: PLR0917
            statements.append(statement)

        await init_db()  # existing: the every-startup path
        # Was 210 (184 PRAGMA + CREATE/DROP IF NOT EXISTS churn).
        assert len(statements) <= 15, statements
        assert not [s for s in statements
                    if s.lstrip().upper().startswith(("CREATE", "DROP"))], \
            statements
        await get_engine().dispose()

    _run(scenario())


def test_init_db_recreates_missing_table_and_index(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import get_engine, init_db, reset_engine_for_testing
    from sqlalchemy import text

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'upgrade.db'}")
    reset_engine_for_testing()

    async def scenario():
        await init_db()
        engine = get_engine()
        async with engine.begin() as conn:
            # Simulate an upgrade gap: a metadata table and a named
            # index are absent; the fast path must not skip them.
            await conn.execute(text("DROP TABLE night_items"))
            await conn.execute(text("DROP INDEX ix_chats_updated_id"))
        await init_db()
        async with engine.begin() as conn:
            names = {row[0] for row in (await conn.execute(text(
                "SELECT name FROM sqlite_master WHERE name IN "
                "('night_items', 'ix_chats_updated_id')"))).fetchall()}
        assert names == {"night_items", "ix_chats_updated_id"}
        await engine.dispose()

    _run(scenario())


# --- chat list: conditional reload ---------------------------------------

def test_chat_list_conditional_and_cursor(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    for i in range(3):
        r = client.post("/api/chats", headers=headers, json={
            "title": f"Chat {i}", "model": "ollama:test-model"})
        assert r.status_code == 200, r.text
    first = client.get("/api/chats", headers=headers)
    assert first.status_code == 200
    assert len(first.json()) == 3
    etag = first.headers.get("etag")
    assert etag
    again = client.get("/api/chats", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert again.status_code == 304
    assert again.content == b""
    # A change answers in full with a new etag.
    client.post("/api/chats", headers=headers, json={
        "title": "New", "model": "ollama:test-model"})
    changed = client.get("/api/chats", headers={
        **headers, "X-Sangam-If-None-Match": etag})
    assert changed.status_code == 200
    assert len(changed.json()) == 4
    assert changed.headers.get("etag") != etag


def test_chat_list_large_history_bounded_and_304(tmp_path, monkeypatch):
    """Stress/large-data: 150 chats page at 100, cursor rides the
    304, unchanged reload ships 0 B instead of the full body."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    async def seed():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat, User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            uid = (await db.execute(select(User.id))).scalars().first()
            for i in range(150):
                db.add(Chat(id=f"{i:012x}", title=f"Chat {i}",
                            model="ollama:test-model", owner_id=uid,
                            summary="s" * 400))
            await db.commit()

    _run(seed())
    first = client.get("/api/chats", headers=headers)
    assert first.status_code == 200
    assert len(first.json()) == 100
    assert len(first.content) > 40_000  # summaries ride the body
    cursor = first.headers.get("x-sangam-history-cursor")
    assert cursor
    again = client.get("/api/chats", headers={
        **headers, "X-Sangam-If-None-Match": first.headers["etag"]})
    assert again.status_code == 304
    assert again.content == b""
    assert again.headers.get("x-sangam-history-cursor") == cursor


# --- exactly-once creates -------------------------------------------------

def test_chat_create_exactly_once(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    body = {"title": "Once", "model": "ollama:test-model",
            "idempotency_key": "p49-chat-1"}
    first = client.post("/api/chats", headers=headers, json=body)
    assert first.status_code == 200, first.text
    replay = client.post("/api/chats", headers=headers, json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json().get("deduplicated") is True
    assert len(client.get("/api/chats", headers=headers).json()) == 1
    # Refusal burns no intent: bad model, then fixed retry runs.
    bad = client.post("/api/chats", headers=headers, json={
        "title": "Fixme", "model": "no-such-model-xyz",
        "idempotency_key": "p49-chat-2"})
    assert bad.status_code == 400, bad.text
    fixed = client.post("/api/chats", headers=headers, json={
        "title": "Fixme", "model": "ollama:test-model",
        "idempotency_key": "p49-chat-2"})
    assert fixed.status_code == 200, fixed.text
    assert len(client.get("/api/chats", headers=headers).json()) == 2
    # Unkeyed keeps legacy behaviour: two creates, two chats.
    for _ in range(2):
        r = client.post("/api/chats", headers=headers, json={
            "title": "Legacy", "model": "ollama:test-model"})
        assert r.status_code == 200
    assert len(client.get("/api/chats", headers=headers).json()) == 4


def test_artifact_create_exactly_once(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    body = {"title": "Diagram", "type": "diagram",
            "content": "graph TD; A-->B",
            "idempotency_key": "p49-art-1"}
    first = client.post("/api/artifacts", headers=headers, json=body)
    assert first.status_code == 201, first.text
    replay = client.post("/api/artifacts", headers=headers, json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json().get("deduplicated") is True
    listed = client.get("/api/artifacts", headers=headers).json()
    assert len(listed["artifacts"]) == 1
    # Validation refusal before the claim burns no intent.
    bad = client.post("/api/artifacts", headers=headers, json={
        "title": "Bad", "type": "no-such-type", "content": "x",
        "idempotency_key": "p49-art-2"})
    assert bad.status_code == 422, bad.text
    fixed = client.post("/api/artifacts", headers=headers, json={
        "title": "Good", "type": "doc", "content": "x",
        "idempotency_key": "p49-art-2"})
    assert fixed.status_code == 201, fixed.text


def test_concurrent_same_key_creates_one_row(tmp_path, monkeypatch):
    """Stress: 10 simultaneous same-key artifact creates (phone
    double-tap + retry storm) mint exactly one artifact; every
    answer names that same id or an honest in-progress refusal."""
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    body = {"title": "Storm", "type": "doc", "content": "x",
            "idempotency_key": "p49-storm-1"}

    async def scenario():
        import httpx
        from backend.main import create_app

        transport = httpx.ASGITransport(app=create_app())
        async with httpx.AsyncClient(
                transport=transport,
                base_url="http://test") as http:
            return await asyncio.gather(*(
                http.post("/api/artifacts", headers=headers, json=body)
                for _ in range(10)))

    responses = _run(scenario())
    ids = {r.json()["id"] for r in responses
           if r.status_code in (200, 201)}
    assert len(ids) == 1, [(r.status_code, r.text) for r in responses]
    assert all(r.status_code in (200, 201, 409) for r in responses)
    listed = client.get("/api/artifacts", headers=headers).json()
    assert len(listed["artifacts"]) == 1


def test_frontend_intent_keys_and_sidebar_etag():
    sidebar = (_ROOT / "mainfiles/frontend/js/features/sidebar"
               / "sidebar.js").read_text(encoding="utf-8")
    assert "historyListEtag" in sidebar
    assert "X-Sangam-If-None-Match" in sidebar
    assert "res.status === 304" in sidebar
    chat = (_ROOT / "mainfiles/frontend/js/features/chat"
            / "chat.js").read_text(encoding="utf-8")
    assert "idempotency_key:" in chat
    # LAN phone is not a secure context: randomUUID needs fallback.
    assert "globalThis.crypto?.randomUUID?.()" in chat
    diagrams = (_ROOT / "mainfiles/frontend/js/features/create"
                / "diagrams.js").read_text(encoding="utf-8")
    assert "pendingSaveKey" in diagrams
    assert "globalThis.crypto?.randomUUID?.()" in diagrams
