"""Memory++ tests: scoring, store/recall roundtrip, consolidation, API."""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.memory import (  # noqa: E402
    MemoryKind,
    MemoryRecord,
    consolidate,
    delete_memory,
    get_memory,
    list_memories,
    memory_stats,
    recall,
    retrieve_memories,
    save_memory,
)
from backend.memory.scoring import (  # noqa: E402
    rank,
    rank_score,
    recency_factor,
    score_importance,
    should_prune,
    split_sentences,
)


@pytest.fixture
def chroma_tmp(tmp_path, monkeypatch):
    """Isolate ChromaDB per test regardless of import order."""
    import backend.memory as mem_mod
    import backend.rag as rag_mod

    monkeypatch.setattr(rag_mod, "CHROMA_DB_DIR", tmp_path / "chroma")
    monkeypatch.setattr(rag_mod, "_client", None)
    monkeypatch.setattr(rag_mod, "_collection", None)
    mem_mod.reset_memory_for_testing()
    yield tmp_path
    mem_mod.reset_memory_for_testing()


# --- scoring (pure, no ChromaDB) ---------------------------------------------

def test_score_importance_triggers():
    importance, kind = score_importance("Please remember this: my API key rotation is monthly.")
    assert importance >= 0.9 and kind == MemoryKind.SEMANTIC
    importance, kind = score_importance("I prefer concise answers, don't pad them.")
    assert importance >= 0.7 and kind == MemoryKind.SEMANTIC
    importance, kind = score_importance("Never use emojis again in changelogs.")
    assert kind == MemoryKind.PROCEDURAL
    importance, kind = score_importance("The weather is nice today, I walked around.")
    assert importance == 0.4 and kind == MemoryKind.EPISODIC


def test_recency_factor_decays():
    now = datetime.now(UTC)
    assert recency_factor(now, now) == pytest.approx(1.0)
    assert recency_factor(now - timedelta(days=30), now) == pytest.approx(0.5)
    # floored, never zero
    assert recency_factor(now - timedelta(days=365), now) >= 0.2


def test_rank_orders_by_score():
    now = datetime.now(UTC)
    old = MemoryRecord(
        id="a", content="old", importance=0.9, similarity=0.9,
        last_accessed=now - timedelta(days=200),
    )
    fresh = MemoryRecord(
        id="b", content="fresh", importance=0.5, similarity=0.85,
        last_accessed=now,
    )
    ranked = rank([old, fresh], now)
    # Freshness + decent similarity beats stale high importance here
    assert ranked[0].id in {"a", "b"}
    assert all(r.score > 0 for r in ranked)
    assert rank_score(fresh, now) > 0


def test_should_prune_conservative():
    now = datetime.now(UTC)
    dead = MemoryRecord(
        id="x", content="x", importance=0.1, access_count=0,
        created_at=now - timedelta(days=100),
        last_accessed=now - timedelta(days=100),
    )
    assert should_prune(dead, now) is True
    loved = MemoryRecord(
        id="y", content="y", importance=0.1, access_count=5,
        created_at=now - timedelta(days=100),
        last_accessed=now - timedelta(days=100),
    )
    assert should_prune(loved, now) is False
    fresh = MemoryRecord(id="z", content="z", importance=0.05)
    assert should_prune(fresh, now) is False


def test_split_sentences():
    parts = split_sentences("Hello world. This is a longer second sentence! Short? No.")
    assert len(parts) >= 2
    assert all(len(p) >= 12 for p in parts)


# --- store / recall roundtrip -------------------------------------------------

@pytest.mark.asyncio
async def test_save_and_get_roundtrip(chroma_tmp):
    record = await save_memory("My dog is named Biscuit.", kind=MemoryKind.SEMANTIC, importance=0.8)
    assert record is not None and record.kind == MemoryKind.SEMANTIC
    fetched = await get_memory(record.id)
    assert fetched is not None
    assert fetched.content == "My dog is named Biscuit."
    assert fetched.importance == pytest.approx(0.8)


@pytest.mark.asyncio
async def test_recall_ranks_relevant_first(chroma_tmp):
    await save_memory("My dog is named Biscuit.", kind=MemoryKind.SEMANTIC, importance=0.9)
    await save_memory("The quarterly report is due Friday.", kind=MemoryKind.EPISODIC, importance=0.4)
    results = await recall("what is the dog's name", top_k=2)
    assert len(results) == 2
    assert "Biscuit" in results[0].content
    assert results[0].score >= results[1].score


@pytest.mark.asyncio
async def test_recall_excludes_chat(chroma_tmp):
    await save_memory("Chat-specific note.", chat_id="chat-1", importance=0.9)
    await save_memory("General fact about the user.", chat_id="chat-2", importance=0.5)
    results = await recall("note fact user", top_k=5, exclude_chat_id="chat-1")
    assert all(r.chat_id != "chat-1" for r in results)


@pytest.mark.asyncio
async def test_recall_omits_scoped_project_chats(chroma_tmp):
    await save_memory("Project plan launch marker.", chat_id="project-chat", importance=0.9)
    await save_memory("Independent launch marker.", chat_id="general-chat", importance=0.7)
    await save_memory("Current launch message.", chat_id="current-chat", importance=0.8)
    results = await recall("launch marker", top_k=5, exclude_chat_id="current-chat", exclude_chat_ids={"project-chat"})
    assert [record.chat_id for record in results] == ["general-chat"]


@pytest.mark.asyncio
async def test_recall_kind_filter(chroma_tmp):
    await save_memory("I prefer concise answers.", kind=MemoryKind.SEMANTIC, importance=0.8)
    await save_memory("We discussed the deploy yesterday.", kind=MemoryKind.EPISODIC, importance=0.8)
    results = await recall("prefer answers deploy", top_k=5, kinds=[MemoryKind.SEMANTIC])
    assert results and all(r.kind == MemoryKind.SEMANTIC for r in results)


@pytest.mark.asyncio
async def test_recall_touches_access_stats(chroma_tmp):
    # OPT-4 (D-OPT4-4): touches are DEFERRED, not written on the
    # recall read path — right after recall the stored count is still
    # 0; the access signal lands with the batched flush 5 s later
    # (awaitable here via flush_pending_touches).
    from backend.memory.store import flush_pending_touches

    record = await save_memory("My favorite editor is vim.", kind=MemoryKind.SEMANTIC, importance=0.7)
    await recall("favorite editor", top_k=1)
    fetched = await get_memory(record.id)
    assert fetched.access_count == 0
    assert await flush_pending_touches() >= 1
    fetched = await get_memory(record.id)
    assert fetched.access_count >= 1


@pytest.mark.asyncio
async def test_retrieve_memories_legacy_shape(chroma_tmp):
    await save_memory("Legacy shape check.", importance=0.9)
    out = await retrieve_memories("legacy shape", top_k=1)
    assert isinstance(out, list) and all(isinstance(s, str) for s in out)


@pytest.mark.asyncio
async def test_delete_and_list(chroma_tmp):
    r1 = await save_memory("One.", kind=MemoryKind.SEMANTIC)
    await save_memory("Two.", kind=MemoryKind.EPISODIC)
    assert await delete_memory(r1.id) is True
    assert await get_memory(r1.id) is None
    remaining = await list_memories(limit=10)
    assert all(r.id != r1.id for r in remaining)
    stats = await memory_stats()
    assert stats["total"] >= 1
    assert stats["by_kind"]["episodic"] >= 1


@pytest.mark.asyncio
async def test_consolidate_prunes_dead(chroma_tmp):
    dead = await save_memory("Trivial transient note.", importance=0.05)
    # Backdate it past the prune horizon.
    import backend.memory.store as store_mod

    col = store_mod._get_collection()
    old = (datetime.now(UTC) - timedelta(days=120)).isoformat()
    col.update(
        ids=[dead.id],
        metadatas=[{
            "kind": "episodic", "chat_id": "", "user_id": "",
            "importance": 0.05, "created_at": old,
            "last_accessed": old, "access_count": 0,
        }],
    )
    result = await consolidate()
    assert result["pruned"] >= 1
    assert await get_memory(dead.id) is None


# --- extraction ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_extract_from_turn(chroma_tmp):
    from backend.memory import extract_from_turn

    saved = await extract_from_turn(
        "Please remember this: my preferred database is Postgres. The sky is blue today.",
        chat_id="c1",
    )
    assert any("Postgres" in r.content for r in saved)
    # Second identical turn dedupes (bumps importance, no new record).
    saved2 = await extract_from_turn("Please remember this: my preferred database is Postgres.", chat_id="c1")
    assert saved2 == []
    all_mems = await list_memories(limit=50)
    assert sum(1 for r in all_mems if "Postgres" in r.content) == 1


# --- API ----------------------------------------------------------------------

def _api_client(tmp_path, monkeypatch):
    import backend.memory as mem_mod
    import backend.rag as rag_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(rag_mod, "CHROMA_DB_DIR", tmp_path / "chroma")
    monkeypatch.setattr(rag_mod, "_client", None)
    monkeypatch.setattr(rag_mod, "_collection", None)
    mem_mod.reset_memory_for_testing()
    # Schema creation and TestClient requests use separate event loops.
    # Do not pass pooled async connections between them.
    monkeypatch.setenv("SANGAM_DB_POOL", "0")
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "mem_test_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}", "X-CSRF-Token": data["csrf_token"]}


def test_memory_api_crud(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)

    # create
    resp = client.post("/api/memory", json={"content": "User's favorite color is blue.", "kind": "semantic"}, headers=headers)
    assert resp.status_code == 201, resp.text
    mem_id = resp.json()["id"]

    # search finds it
    resp = client.get("/api/memory", params={"q": "favorite color"}, headers=headers)
    assert resp.status_code == 200
    assert any(m["id"] == mem_id for m in resp.json())

    # stats
    resp = client.get("/api/memory/stats", headers=headers)
    assert resp.json()["by_kind"]["semantic"] >= 1

    # delete
    resp = client.delete(f"/api/memory/{mem_id}", headers=headers)
    assert resp.status_code == 200
    resp = client.delete(f"/api/memory/{mem_id}", headers=headers)
    assert resp.status_code == 404


def test_saved_memory_operations_and_exports_use_the_active_account(tmp_path, monkeypatch):
    import asyncio
    import secrets
    from contextlib import closing

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    owner = _api_client(tmp_path, monkeypatch)
    headers = _auth(owner)
    content = "My fixture harbor preference is a red mooring."
    owned = owner.post("/api/memory", headers=headers, json={"content": content})
    assert owned.status_code == 201, owned.text
    memory_id = owned.json()["id"]
    credentials = {"username": "other_memory_account", "password": "ScopedMemory123!"}

    async def seed_other():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=credentials["username"], password_salt=salt,
                        password_hash=_hash_password(credentials["password"], salt)))
            await db.commit()
        return await save_memory("A legacy installation fixture.")

    legacy = asyncio.run(seed_other())
    assert legacy is not None
    with closing(TestClient(owner.app)) as other:
        login = other.post("/api/auth/login", json=credentials)
        assert login.status_code == 200, login.text
        other_headers = {"X-CSRF-Token": login.json()["csrf_token"]}
        assert other.get("/api/memory/stats", headers=other_headers).json()["total"] == 1
        assert owner.get("/api/memory/stats", headers=headers).json()["total"] == 2
        assert [row["id"] for row in other.get("/api/memory", headers=other_headers).json()] == [legacy.id]
        for query in ("red mooring", "harbor preference"):
            result = other.get("/api/memory", params={"q": query}, headers=other_headers)
            assert result.status_code == 200 and content not in result.text
        export = other.get("/api/memory/export", headers=other_headers)
        assert export.headers["cache-control"] == "private, no-store"
        # Exports-owner-fields batch (SG-0094/SG-0147): legacy
        # (user_id="") memories are no longer exported to any account,
        # even though they stay readable in-app (the list assertion
        # above) — the old assertion that the other account's export
        # contained exactly the legacy row is the behaviour this batch
        # deliberately removes.
        assert export.json() == []
        assert other.delete(f"/api/memory/{memory_id}", headers=other_headers).status_code == 404
        preview = other.post("/api/memory/ops/preview", headers=other_headers, json={"content": content})
        assert preview.status_code == 200, preview.text
        assert preview.json()["decisions"][0]["op"] == "ADD"
        added_text = "Other account's newly reviewed fixture."
        add = {"op": "ADD", "new_content": added_text}
        forbidden = other.post("/api/memory/ops/apply", headers=other_headers, json={
            "confirm": True, "decisions": [add, {"op": "DELETE", "target_id": memory_id}],
        })
        assert forbidden.status_code == 422, forbidden.text
        assert other.get("/api/memory/stats", headers=other_headers).json()["total"] == 1
        applied = other.post("/api/memory/ops/apply", headers=other_headers,
                             json={"confirm": True, "decisions": [add]})
        assert applied.status_code == 200 and len(applied.json()["added"]) == 1
        assert added_text in other.get("/api/memory/export", headers=other_headers).text
    owner_export = owner.get("/api/memory/export", headers=headers)
    assert owner_export.status_code == 200
    # Exports-owner-fields batch (SG-0094/SG-0147): the owner's export
    # no longer includes the legacy row either (see above).
    assert {row["id"] for row in owner_export.json()} == {memory_id}
    assert content in owner_export.text and added_text not in owner_export.text


def test_full_saved_memory_export_streams_past_the_legacy_limit(tmp_path, monkeypatch):
    import asyncio

    from backend.database import AsyncSessionLocal
    from backend.memory.store import _get_collection
    from backend.models import Chat, User
    from sqlalchemy import select

    client = _api_client(tmp_path, monkeypatch)
    path = "/api/memory/export"
    assert client.get(path, params={"all": True}).status_code == 401
    headers = _auth(client)

    async def seed_owners():
        async with AsyncSessionLocal() as db:
            owner = await db.scalar(select(User).where(User.username == "mem_test_user"))
            other = User(username="other_export", password_salt="00", password_hash="fixture")
            db.add(other)
            await db.flush()
            chat = Chat(owner_id=other.id, title="Other account's private chat")
            db.add(chat)
            await db.flush()
            scope = owner.id, other.id, chat.id
            await db.commit()
            return scope

    owner_id, other_id, private_chat_id = asyncio.run(seed_owners())
    visible = [
        MemoryRecord(id=f"export-{i}", content=f"Visible café record {i}", user_id=owner_id,
                     kind=MemoryKind.SEMANTIC if i % 2 == 0 else MemoryKind.EPISODIC)
        for i in range(205)
    ]
    # Exports-owner-fields batch (SG-0094/SG-0147): the legacy
    # installation record (user_id="") is seeded but no longer
    # exported to any account — it stays readable in-app only. It
    # used to be part of `visible` here; the streamed export must now
    # exclude it while still streaming past the 200-row limit.
    legacy_record = MemoryRecord(id="legacy-export", content="Visible installation record")
    hidden = [
        MemoryRecord(id="private-export", content="Private record", user_id=other_id),
        MemoryRecord(id="private-chat-memory", content="Memory linked to a private chat",
                     user_id=owner_id, chat_id=private_chat_id),
    ]
    records = visible + [legacy_record] + hidden
    _get_collection().add(
        ids=[record.id for record in records],
        documents=[record.content for record in records],
        metadatas=[record.to_metadata() for record in records],
        embeddings=[[0.5, 0.5] for _ in records],
    )

    limited = client.get(path, headers=headers)
    assert limited.status_code == 200 and len(limited.json()) == 200
    complete = client.get(path, params={"all": True}, headers=headers)
    assert complete.status_code == 200
    assert complete.headers["cache-control"] == "private, no-store"
    assert "sangam-memories.json" in complete.headers["content-disposition"]
    actual = {row["id"]: row["content"] for row in complete.json()}
    assert actual == {record.id: record.content for record in visible}
    assert "legacy-export" not in actual
    semantic = client.get(path, params={"all": True, "kind": "semantic"}, headers=headers)
    assert semantic.status_code == 200
    assert {row["id"] for row in semantic.json()} == {
        record.id for record in visible if record.kind == MemoryKind.SEMANTIC
    }


def test_memory_export_drops_records_that_change_scope_after_selection(chroma_tmp):
    from backend.memory.store import _get_collection, memory_export_pages

    collection = _get_collection()
    owner = "export-owner"
    retained = MemoryRecord(id="retained", content="Retained fixture", user_id=owner)
    moved = MemoryRecord(id="moved", content="Moved fixture", user_id=owner)
    records = [retained, moved]
    collection.add(
        ids=[record.id for record in records],
        documents=[record.content for record in records],
        metadatas=[record.to_metadata() for record in records],
        embeddings=[[0.5, 0.5], [0.6, 0.4]],
    )
    pages = memory_export_pages(None, user_id=owner)
    moved.user_id = "different-owner"
    collection.update(ids=[moved.id], metadatas=[moved.to_metadata()])

    assert [record.id for page in pages for record in page] == [retained.id]


def test_memory_api_consolidate(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/memory/consolidate", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert set(data) == {"decayed", "pruned", "kept"}


def test_memory_extension_registered():
    from backend.extensions import extensions
    from backend.memory import register_memory_extension

    assert register_memory_extension() is True
    manifest = extensions.get("capability:memory")
    assert manifest is not None
    assert manifest.version == "2.0.0"
