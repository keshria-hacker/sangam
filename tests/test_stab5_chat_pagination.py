"""Stabilisation batch 5 (D-STAB5-6): chat history pagination + cheap revision.

Covers GET /chats/{id} paging (default page, limit clamp, before-cursor
walk, invalid cursor), the aggregate revision (byte-identical digest,
changes exactly on add/delete, never on in-place edits, one statement),
backwards compatibility for small chats, the whole-history export, and
the stream turn's revision event.
"""
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

ROOT = Path(__file__).resolve().parents[1]
MAINFILES = ROOT / "mainfiles"
if str(MAINFILES) not in sys.path:
    sys.path.insert(0, str(MAINFILES))

os.environ.setdefault("TEST_MODE", "1")

from backend import llm  # noqa: E402
from backend.api_routes.chats_routes import chat_history_revision, read_chat_history_revision  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import AsyncSessionLocal, Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.models import Chat, Message, User  # noqa: E402
from backend.response_events import ResponseEventBuilder  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402
from sqlalchemy.event import listen  # noqa: E402

MODEL = "ollama::test-model"


@pytest.fixture
async def client(tmp_path, monkeypatch):
    test_db = tmp_path / "test.db"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{test_db}")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await engine.dispose()


@pytest.fixture
async def auth_client(client):
    resp = await client.post("/api/auth/register", json={"username": "tester", "password": "Password123"})
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


async def _owner_id():
    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == "tester"))


async def _seed_chat(owner_id, count, title="Paged history", saved_memory=False):
    """Seed a chat with `count` messages, 1s apart, oldest first."""
    async with AsyncSessionLocal() as db:
        chat = Chat(title=title, model=MODEL, owner_id=owner_id, use_saved_memory=saved_memory)
        db.add(chat)
        await db.flush()
        base = datetime(2026, 1, 1, tzinfo=UTC)
        rows = [
            {
                "chat_id": chat.id,
                "role": "user" if i % 2 == 0 else "assistant",
                "content": f"Fixture message {i}",
                "model": MODEL,
                "created_at": base + timedelta(seconds=i),
            }
            for i in range(count)
        ]
        for off in range(0, len(rows), 500):
            await db.execute(Message.__table__.insert(), rows[off:off + 500])
        await db.commit()
        ids = list(await db.scalars(
            select(Message.id).where(Message.chat_id == chat.id).order_by(Message.created_at)))
        return chat.id, ids


async def _all_ids(chat_id):
    async with AsyncSessionLocal() as db:
        return list(await db.scalars(
            select(Message.id).where(Message.chat_id == chat_id).order_by(Message.created_at)))


@pytest.mark.asyncio
async def test_default_page_returns_latest_200(auth_client):
    chat_id, ids = await _seed_chat(await _owner_id(), 250)
    resp = await auth_client.get(f"/api/chats/{chat_id}")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert [m["content"] for m in data["messages"]] == [f"Fixture message {i}" for i in range(50, 250)]
    assert data["message_count"] == 250
    assert data["has_more"] is True
    # Full-history revision, not the page's.
    assert data["history_revision"] == chat_history_revision(ids)


@pytest.mark.asyncio
async def test_explicit_limit_and_clamp(auth_client):
    chat_id, ids = await _seed_chat(await _owner_id(), 250)
    assert len((await auth_client.get(f"/api/chats/{chat_id}", params={"limit": 50})).json()["messages"]) == 50
    clamped = await auth_client.get(f"/api/chats/{chat_id}", params={"limit": 500})
    assert len(clamped.json()["messages"]) == 200  # PaginationParams max
    assert clamped.json()["has_more"] is True
    floored = await auth_client.get(f"/api/chats/{chat_id}", params={"limit": 0})
    assert len(floored.json()["messages"]) == 1  # PaginationParams min


@pytest.mark.asyncio
async def test_cursor_walk_covers_history_exactly_once(auth_client):
    chat_id, ids = await _seed_chat(await _owner_id(), 450)
    seen, before, pages = [], None, 0
    while True:
        params = {"limit": 200} | ({"before": before} if before else {})
        page = (await auth_client.get(f"/api/chats/{chat_id}", params=params)).json()
        # Pages arrive newest-first; each older page goes in front.
        seen = [m["id"] for m in page["messages"]] + seen
        pages += 1
        if not page["has_more"]:
            break
        before = page["messages"][0]["id"]
        assert pages < 10, "paging did not terminate"
    assert pages == 3
    assert seen == ids  # every message once, chronological, no gaps/dupes


@pytest.mark.asyncio
async def test_before_oldest_returns_empty_page(auth_client):
    chat_id, ids = await _seed_chat(await _owner_id(), 250)
    page = (await auth_client.get(f"/api/chats/{chat_id}", params={"before": ids[0]})).json()
    assert page["messages"] == []
    assert page["has_more"] is False
    assert page["message_count"] == 250


@pytest.mark.asyncio
async def test_invalid_before_is_422(auth_client):
    chat_id, ids = await _seed_chat(await _owner_id(), 5)
    other_id, _ = await _seed_chat(await _owner_id(), 3, title="Other chat")
    other_ids = await _all_ids(other_id)
    assert (await auth_client.get(f"/api/chats/{chat_id}", params={"before": "0123456789ab"})).status_code == 422
    # A real id from another chat is not a valid cursor for this chat.
    assert (await auth_client.get(f"/api/chats/{chat_id}", params={"before": other_ids[0]})).status_code == 422


@pytest.mark.asyncio
async def test_revision_changes_on_add_and_delete_only(auth_client):
    chat_id, ids = await _seed_chat(await _owner_id(), 10)
    first = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    revision = first["history_revision"]
    # Add via the real append endpoint (optimistic-concurrency guard on).
    appended = await auth_client.post(f"/api/chats/{chat_id}/messages", json={
        "messages": [{"role": "user", "content": "One more turn"}],
        "expected_history_revision": revision,
    })
    assert appended.status_code == 200, appended.text
    assert appended.json()["history_revision"] != revision
    revision = appended.json()["history_revision"]
    # Stale revision is now rejected.
    stale = await auth_client.post(f"/api/chats/{chat_id}/messages", json={
        "messages": [{"role": "user", "content": "Stale turn"}],
        "expected_history_revision": first["history_revision"],
    })
    assert stale.status_code == 409
    # Delete: no single-message delete endpoint exists in production, so
    # the row is removed directly — the revision is a DB-level function of
    # the id set, and this pins that a smaller id set changes it.
    async with AsyncSessionLocal() as db:
        await db.execute(delete(Message).where(Message.id == ids[0]))
        await db.commit()
    after_delete = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    assert after_delete["message_count"] == 10
    assert after_delete["history_revision"] != revision
    assert after_delete["history_revision"] == chat_history_revision(await _all_ids(chat_id))


@pytest.mark.asyncio
async def test_revision_unchanged_on_inplace_edit(auth_client):
    chat_id, ids = await _seed_chat(await _owner_id(), 10)
    before = (await auth_client.get(f"/api/chats/{chat_id}")).json()["history_revision"]
    # Feedback rewrites the message row in place (same id, new columns).
    assistant_id = ids[1]
    resp = await auth_client.post(f"/api/messages/{assistant_id}/feedback", json={"value": "up"})
    assert resp.status_code == 200, resp.text
    # A regenerate-style in-place content rewrite (same id).
    async with AsyncSessionLocal() as db:
        row = await db.get(Message, assistant_id)
        row.content = "Regenerated reply text"
        await db.commit()
    after = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    assert after["history_revision"] == before
    assert after["messages"][1]["content"] == "Regenerated reply text"


@pytest.mark.asyncio
async def test_revision_is_one_aggregate_query(auth_client):
    chat_id, _ = await _seed_chat(await _owner_id(), 250)
    statements = []
    engine = get_engine()

    def _record(conn, cursor, statement, parameters, context, executemany):  # noqa: PLR0917 — SQLAlchemy before_cursor_execute listener signature is fixed by the framework; all six positional args required
        statements.append(statement)

    listen(engine.sync_engine, "before_cursor_execute", _record)
    try:
        async with AsyncSessionLocal() as db:
            revision = await read_chat_history_revision(db, chat_id)
    finally:
        from sqlalchemy.event import remove
        remove(engine.sync_engine, "before_cursor_execute", _record)
    assert revision is not None
    history_statements = [s for s in statements if "FROM messages" in s]
    assert len(history_statements) == 1, history_statements
    assert "group_concat" in history_statements[0]
    assert "ORDER BY id" in history_statements[0]


@pytest.mark.asyncio
async def test_small_chat_backwards_compatible(auth_client):
    chat_id, ids = await _seed_chat(await _owner_id(), 3)
    data = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    assert [m["content"] for m in data["messages"]] == [f"Fixture message {i}" for i in range(3)]
    assert data["message_count"] == 3
    assert data["has_more"] is False
    assert data["history_revision"] == chat_history_revision(ids)


@pytest.mark.asyncio
async def test_export_still_streams_whole_history(auth_client):
    chat_id, _ = await _seed_chat(await _owner_id(), 250)
    resp = await auth_client.get(f"/api/chats/{chat_id}/export", params={"format": "json"})
    assert resp.status_code == 200, resp.text
    import json as _json
    assert len(_json.loads(resp.text)["messages"]) == 250


@pytest.mark.asyncio
async def test_empty_chat_revision_is_none(auth_client):
    owner_id = await _owner_id()
    assert owner_id is not None
    chat_id, _ = await _seed_chat(owner_id, 0)
    resp = await auth_client.get(f"/api/chats/{chat_id}")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["messages"] == []
    assert data["message_count"] == 0
    assert data["has_more"] is False
    assert data["history_revision"] is None


@pytest.mark.asyncio
async def test_stream_turn_revision_event_matches_history(auth_client, monkeypatch):
    async def stream_fixture(**request):
        builder = ResponseEventBuilder("ollama", request["model_id"], request["message_id"])
        yield builder.message_start()
        for event in builder.text_delta("Saved fixture reply"):
            yield event
        yield builder.text_end()
        yield builder.message_end()

    monkeypatch.setattr(llm, "stream_response_events", stream_fixture)
    chat_id, _ = await _seed_chat(await _owner_id(), 250)
    streamed = await auth_client.post("/api/chat/stream", json={
        "model": MODEL, "chat_id": chat_id,
        "messages": [{"role": "user", "content": "A turn on the long chat."}],
    })
    assert streamed.status_code == 200, streamed.text
    frames = {}
    for raw_block in streamed.text.split("\n\n"):
        block = raw_block.strip()
        if not block:
            continue
        event = data = None
        for line in block.split("\n"):
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data = line.split(":", 1)[1].strip()
        if event:
            frames[event] = data
    assert "chat_history_revision" in frames
    import json as _json
    revision = _json.loads(frames["chat_history_revision"])
    after = (await auth_client.get(f"/api/chats/{chat_id}")).json()
    assert after["history_revision"] == revision
    assert after["message_count"] == 252
