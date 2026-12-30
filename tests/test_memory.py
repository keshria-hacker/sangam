"""
Integration tests for cross-session memory + summarizer — Plan Phase 5.

SAFETY: per-test tmp_path SQLite file AND tmp ChromaDB dir, hard guard
against the production DB, TEST_MODE=1 before backend imports.

Covers:
- memory store/retrieve round-trip via ChromaDB (tmp path)
- should_summarize threshold logic
- GET /chats/{id}/summary endpoint (with and without summary)
- ChatOut exposes summary for the sidebar
"""

import os

os.environ["TEST_MODE"] = "1"

import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

_MAINFILES = Path(__file__).resolve().parents[1]
if str(_MAINFILES) not in sys.path:
    sys.path.insert(0, str(_MAINFILES))

from backend import ratelimit as _ratelimit  # noqa: E402
from backend.config import settings  # noqa: E402

_ratelimit.TEST_MODE = True

PROD_DB_MARKER = "history/sangam.db"


def _bind_test_engine(tmp_path) -> Path:
    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db.as_posix()}"
    # Isolate ChromaDB per test via the env var rag.py reads at import-time
    # fallback... rag.py reads CHROMA_DB_PATH when the module is first
    # imported, so also reset cached handles after import.
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    settings.UPLOAD_DIR = tmp_path / "uploads"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"
    return test_db


def reset_engine_for_testing():
    from backend.database import reset_engine_for_testing as _reset
    _reset()
    # Reset cached chroma handles so each test gets a fresh store.
    from backend import memory as memory_mod
    memory_mod.reset_memory_for_testing()
    import backend.rag as rag_mod
    rag_mod._client = None
    rag_mod._collection = None


@pytest.fixture
async def client(tmp_path):
    _bind_test_engine(tmp_path)
    engine = get_engine()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    await engine.dispose()


@pytest.fixture
async def auth_client(client):
    resp = await client.post(
        "/api/auth/register",
        json={"username": "tester", "password": "Password123"},
    )
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("sangam_csrf")
    if csrf:
        client.headers["X-CSRF-Token"] = csrf
    return client


# ---------------------------------------------------------------------------
# Memory store/retrieve
# ---------------------------------------------------------------------------


async def test_memory_roundtrip(tmp_path):
    # Isolate from ambient chroma state: other test modules (e.g.
    # test_document.py) rebind rag's client to a path they delete in
    # teardown, which leaves any later same-path client with a dead
    # SQLite handle.  Bind this test to its own ChromaDB dir instead.
    import importlib

    import backend.rag as rag_mod
    from backend import memory as memory_mod

    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    importlib.reload(rag_mod)
    memory_mod.reset_memory_for_testing()

    from backend.memory import retrieve_memories, store_memory

    ok = await store_memory("chatAAA", "Discussed FastAPI streaming and SSE formats.", ["fastapi", "streaming"], user_id="u1")
    assert ok is True
    await store_memory("chatBBB", "Planned the database migration strategy.", ["database", "migration"], user_id="u1")

    hits = await retrieve_memories("How do I stream SSE responses with FastAPI?", user_id="u1", top_k=2)
    assert isinstance(hits, list)
    assert any("FastAPI" in h for h in hits), f"expected streaming summary in {hits}"


async def test_memory_isolated_per_chroma_path(tmp_path):
    """A fresh ChromaDB path starts with no memories (isolation between stores)."""
    import importlib

    import backend.rag as rag_mod
    from backend import memory as memory_mod

    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "fresh-chroma")
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    importlib.reload(rag_mod)
    memory_mod.reset_memory_for_testing()

    from backend.memory import retrieve_memories
    hits = await retrieve_memories("anything at all", top_k=3)
    assert hits == []


async def test_store_memory_rejects_empty():
    from backend.memory import store_memory
    assert await store_memory("chatX", "   ", []) is False


async def test_knowledge_search_and_preview_read_visible_stored_memories(auth_client, tmp_path, monkeypatch):
    import json

    import chromadb
    from backend.database import AsyncSessionLocal
    from backend.memory import MemoryRecord, extract_llm, store
    from backend.models import Chat, Project, UploadedFile, User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        owner_id = await db.scalar(select(User.id).where(User.username == "tester"))
        other = User(username="outside-knowledge", password_salt="00", password_hash="fixture")
        db.add(other)
        await db.flush()
        project = Project(name="Restricted project", user_id=other.id)
        db.add(project)
        await db.flush()
        restricted = Chat(title="Restricted conversation", project_id=project.id)
        db.add_all([
            restricted,
            Chat(title="Release [Beta] 100% review"),
            UploadedFile(filename="Release [Beta] 100%.txt", stored_path="fixture.txt", extension="txt"),
        ])
        await db.flush()
        scopes = (owner_id, other.id, restricted.id)
        await db.commit()

    local_user, outside_user, outside_chat = scopes
    records = [
        MemoryRecord(id="memory-installation", content="Release [Beta] 100% local memory"),
        MemoryRecord(id="memory-owner", content="Release [Beta] 100% account memory", user_id=local_user,
                     access_count=7),
        MemoryRecord(id="memory-outside", content="Release [Beta] 100% restricted account", user_id=outside_user),
        MemoryRecord(id="memory-project", content="Release [Beta] 100% restricted project", chat_id=outside_chat),
        MemoryRecord(id="memory-project-account", content="Release [Beta] 100% account in a restricted project",
                     user_id=local_user, chat_id=outside_chat),
        MemoryRecord(id="memory-unrelated", content="Release Beta 100% without brackets"),
    ]
    collection = chromadb.PersistentClient(path=str(tmp_path / "knowledge-memory")).create_collection("knowledge_memories")
    monkeypatch.setattr(store, "_collection", collection)
    collection.add(ids=[record.id for record in records],
                   documents=[record.content for record in records],
                   metadatas=[record.to_metadata() for record in records],
                   embeddings=[[1.0, 0.0] for _ in records])

    query = {"q": "release [beta] 100%"}
    response = await auth_client.get("/api/knowledge/search", params={**query, "limit": 3})
    assert response.status_code == 200, response.text
    assert [item["type"] for item in response.json()["results"]] == ["memory", "document", "chat"]
    response = await auth_client.get("/api/knowledge/search", params=query)
    assert {item["id"] for item in response.json()["results"] if item["type"] == "memory"} == {
        "memory-owner", "memory-installation",
    }
    filtered = await auth_client.get("/api/knowledge/search",
                                     params=[("q", query["q"]), ("types", "memory"), ("types", "document")])
    assert [item["type"] for item in filtered.json()["results"]] == ["memory", "document", "memory"]
    # FIN-5 (M-P19): one ranking — scores are label match quality, not the
    # old hardcoded type scores (memory 1.0 / document 0.8 / chat 0.6).
    # Every fixture label starts with this query, so all score 2 and the
    # round-robin order inside the band is preserved.
    scored = await auth_client.get("/api/knowledge/search", params={**query, "limit": 3})
    assert [item["score"] for item in scored.json()["results"]] == [2, 2, 2]
    contains = await auth_client.get("/api/knowledge/search", params={"q": "100%", "limit": 3})
    assert [item["score"] for item in contains.json()["results"]] == [1, 1, 1]
    # An exact filename match scores 3 — the document is the only hit and
    # it carries the top score, where the old type scores would have put
    # any merely-containing memory (1.0) above it (0.8).
    exact = await auth_client.get("/api/knowledge/search", params={"q": "Release [Beta] 100%.txt"})
    assert [(item["type"], item["score"]) for item in exact.json()["results"]] == [("document", 3)]
    graph = await auth_client.get("/api/knowledge/graph")
    assert graph.status_code == 200
    assert {node["id"] for node in graph.json()["nodes"] if node["type"] == "memory"} == {
        "mem:memory-owner", "mem:memory-installation", "mem:memory-unrelated",
    }
    for record in records[:2]:
        preview = await auth_client.get(f"/api/knowledge/memory/{record.id}")
        assert preview.json() == {"content": record.content}
        assert preview.headers["cache-control"] == "no-store"
    for record in records[2:5]:
        assert (await auth_client.get(f"/api/knowledge/memory/{record.id}")).status_code == 404
        assert (await auth_client.put(f"/api/memory/{record.id}", json={"room": "Other"})).status_code == 404
        assert (await auth_client.put(f"/api/memory/{record.id}/move",
                                      json={"room": "Other", "drawer": "Hidden"})).status_code == 404
        assert (await auth_client.delete(f"/api/memory/{record.id}")).status_code == 404

    visible = {"memory-owner", "memory-installation", "memory-unrelated"}
    for route in ("/api/memory", "/api/memory/rooms/default/general"):
        response = await auth_client.get(route)
        assert response.status_code == 200, response.text
        assert {item["id"] for item in response.json()} == visible
    # Exports-owner-fields batch (SG-0094/SG-0147): the export carries
    # only the caller's own memories — the legacy installation rows
    # (memory-installation, memory-unrelated) are no longer exported,
    # though they stay readable in-app (above).
    response = await auth_client.get("/api/memory/export")
    assert response.status_code == 200, response.text
    assert {item["id"] for item in response.json()} == {"memory-owner"}
    rooms = (await auth_client.get("/api/memory/rooms")).json()["rooms"]
    assert rooms[0]["total"] == len(visible)

    async def reflect(_db, messages, *, max_tokens, user_id=None):
        context = messages[-1]["content"]
        assert records[1].content in context
        assert all(record.content not in context for record in records if record.id != "memory-owner")
        return json.dumps({
            "observations": [{"text": "Account memory", "evidence": ["memory-owner"]}],
            "mental_model": "Release planning",
            "open_questions": [],
        })

    with monkeypatch.context() as fixture:
        fixture.setattr(collection, "_embed", lambda **_kwargs: [[1.0, 0.0]])
        fixture.setattr(extract_llm, "complete_text", reflect)
        ranked = await auth_client.get("/api/memory", params=query)
        assert ranked.status_code == 200, ranked.text
        assert {item["id"] for item in ranked.json()} == visible
        reflected = await auth_client.post("/api/memory/reflect", json={"query": query["q"]})
        assert reflected.status_code == 200, reflected.text
        assert reflected.json()["evidence_ids"] == ["memory-owner"]

    moved = await auth_client.put("/api/memory/memory-owner/move",
                                 json={"room": "Project notes", "drawer": "Archive"})
    assert moved.status_code == 200, moved.text
    assert moved.json()["id"] == "memory-owner"
    assert moved.json()["access_count"] == 7
    stored = collection.get(ids=["memory-owner"], include=["metadatas"])["metadatas"][0]
    assert stored["user_id"] == local_user
    assert stored["room"] == "Project notes"
    assert stored["drawer"] == "Archive"
    assert stored["created_at"] == records[1].to_metadata()["created_at"]
    assert (await auth_client.get("/api/knowledge/memory/memory-owner")).json()["content"] == records[1].content

    forgotten = await auth_client.post("/api/memory/forget", json={"room": "default", "confirm": True})
    assert set(forgotten.json()["ids"]) == {"memory-installation", "memory-unrelated"}
    assert set(collection.get()["ids"]) == {"memory-owner", "memory-outside", "memory-project", "memory-project-account"}


# ---------------------------------------------------------------------------
# Summarizer threshold
# ---------------------------------------------------------------------------


async def _seed_chat_with_messages(n: int) -> str:
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message
    async with AsyncSessionLocal() as db:
        chat = Chat(title="t", model="ollama::test-model")
        db.add(chat)
        await db.flush()
        for i in range(n):
            db.add(Message(chat_id=chat.id, role="user", content=f"msg {i}"))
        await db.commit()
        return chat.id


async def test_should_summarize_threshold(client, tmp_path):
    """20 messages -> True; 19 or 21 -> False (modulo check)."""
    from backend.database import AsyncSessionLocal
    from backend.summarizer import should_summarize

    chat_id = await _seed_chat_with_messages(20)
    async with AsyncSessionLocal() as db:
        assert await should_summarize(chat_id, db) is True

    chat_id = await _seed_chat_with_messages(19)
    async with AsyncSessionLocal() as db:
        assert await should_summarize(chat_id, db) is False


async def test_summarize_chat_persists_summary_and_memory(client, tmp_path, monkeypatch):
    """Mock the LLM stream; verify DB + vector-store persistence."""
    from backend import summarizer as sum_mod
    from backend.database import AsyncSessionLocal
    from backend.models import Chat

    async def fake_stream_completion(*args, **kwargs):
        yield "User asked about FastAPI streaming; assistant explained SSE patterns."

    monkeypatch.setattr(sum_mod, "stream_completion", fake_stream_completion)

    chat_id = await _seed_chat_with_messages(3)
    from sqlalchemy import select
    async with AsyncSessionLocal() as db:
        summary = await sum_mod.summarize_chat(chat_id, "ollama::test-model", db)
        assert summary and "FastAPI" in summary

        chat = (await db.execute(select(Chat).where(Chat.id == chat_id))).scalar_one()
        assert chat.summary == summary
        assert chat.summarized_at is not None
        # Topics are extracted from user turns; the fake summary mentions
        # FastAPI but the seeded user messages ("msg 0"...) yield none —
        # key_topics may be None when no meaningful words exist.
        if chat.key_topics is not None:
            assert isinstance(chat.key_topics, str)

    # Memory store got it too
    from backend.memory import retrieve_memories
    hits = await retrieve_memories("FastAPI streaming", top_k=2)
    assert any("FastAPI" in h for h in hits)


# ---------------------------------------------------------------------------
# Summary endpoint + ChatOut
# ---------------------------------------------------------------------------


async def test_project_summary_stays_in_project(client, monkeypatch):
    from backend import summarizer as sum_mod
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Project, User

    async def fake_stream_completion(**kwargs):
        yield "Project-only summary"

    global_writes = []

    async def track_global_write(**kwargs):
        global_writes.append(kwargs)

    monkeypatch.setattr(sum_mod, "stream_completion", fake_stream_completion)
    monkeypatch.setattr(sum_mod, "store_memory", track_global_write)
    chat_id = await _seed_chat_with_messages(3)
    async with AsyncSessionLocal() as db:
        user = User(username="project_summary_user", password_hash="unused", password_salt="unused")
        db.add(user)
        await db.flush()
        project = Project(name="Summary test", user_id=user.id)
        db.add(project)
        await db.flush()
        chat = await db.get(Chat, chat_id)
        chat.project_id = project.id
        await db.commit()
        assert await sum_mod.summarize_chat(chat_id, "ollama::test-model", db) == "Project-only summary"
        assert chat.summary == "Project-only summary"
        assert not global_writes
        user_id = user.id
        chat.project_id = None
        chat.owner_id = user_id
        await db.commit()
        assert await sum_mod.summarize_chat(chat_id, "ollama::test-model", db, user_id="outside-account") is None
        assert await sum_mod.summarize_chat(chat_id, "ollama::test-model", db) == "Project-only summary"
        assert not global_writes
        assert await sum_mod.summarize_chat(chat_id, "ollama::test-model", db, user_id=user_id) == "Project-only summary"
    assert [write["user_id"] for write in global_writes] == [user_id]


async def test_background_summary_uses_a_bounded_window_and_respects_saved_memory(client, monkeypatch):
    from backend import summarizer as sum_mod
    from backend.database import AsyncSessionLocal
    from backend.models import Chat

    chat_id = await _seed_chat_with_messages(45)
    prompts, memories = [], []

    async def fake_stream_completion(**kwargs):
        prompts.append(kwargs["messages"][-1]["content"])
        yield "A summarized work session."

    async def track_memory(**kwargs):
        memories.append(kwargs)

    monkeypatch.setattr(sum_mod, "stream_completion", fake_stream_completion)
    monkeypatch.setattr(sum_mod, "store_memory", track_memory)
    async with AsyncSessionLocal() as db:
        chat = await db.get(Chat, chat_id)
        chat.use_saved_memory = False
        await db.commit()

    await sum_mod.summarize_chat_for_account(chat_id, "ollama::test-model", "fixture-owner")
    assert len(prompts[0].splitlines()) == sum_mod.MESSAGE_THRESHOLD
    assert not memories
    async with AsyncSessionLocal() as db:
        chat = await db.get(Chat, chat_id)
        assert chat.summary == "A summarized work session."
        chat.use_saved_memory = True
        await db.commit()

    await sum_mod.summarize_chat_for_account(chat_id, "ollama::test-model", "fixture-owner")
    assert "Previous summary" in prompts[1]
    assert len(memories) == 1 and memories[0]["user_id"] == "fixture-owner"
    assert memories[0]["chat_id"] == chat_id


async def test_summarizer_keeps_a_newer_chat_revision_when_the_provider_finishes(client, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from backend import summarizer as sum_mod
    from backend.database import AsyncSessionLocal
    from backend.models import Chat

    chat_id = await _seed_chat_with_messages(22)

    async def slow_completion(**_request):
        async with AsyncSessionLocal() as newer_session:
            chat = await newer_session.get(Chat, chat_id)
            chat.summary = "A newer saved summary."
            chat.updated_at = datetime.now(UTC) + timedelta(seconds=1)
            await newer_session.commit()
        yield "Old provider result."

    monkeypatch.setattr(sum_mod, "stream_completion", slow_completion)
    async with AsyncSessionLocal() as db:
        assert await sum_mod.summarize_chat(chat_id, "ollama::test-model", db) is None
    async with AsyncSessionLocal() as db:
        assert (await db.get(Chat, chat_id)).summary == "A newer saved summary."


async def test_summary_endpoint(auth_client):
    from backend.database import AsyncSessionLocal
    from backend.models import Chat
    chat_id = await _seed_chat_with_messages(1)
    async with AsyncSessionLocal() as db:
        chat = await db.get(Chat, chat_id)
        chat.summary = "A test summary."
        chat.key_topics = "alpha,beta"
        await db.commit()

    resp = await auth_client.get(f"/api/chats/{chat_id}/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert body["summary"] == "A test summary."
    assert body["key_topics"] == ["alpha", "beta"]


async def test_summary_endpoint_404(auth_client):
    resp = await auth_client.get("/api/chats/doesnotexist/summary")
    assert resp.status_code == 404


async def test_chat_list_exposes_summary(auth_client):
    """Sidebar subtitle depends on ChatOut.summary being serialized."""
    from backend.database import AsyncSessionLocal
    from backend.models import Chat
    chat_id = await _seed_chat_with_messages(1)
    async with AsyncSessionLocal() as db:
        chat = await db.get(Chat, chat_id)
        chat.summary = "Sidebar subtitle text."
        await db.commit()

    resp = await auth_client.get("/api/chats")
    assert resp.status_code == 200
    entry = next(c for c in resp.json() if c["id"] == chat_id)
    assert entry["summary"] == "Sidebar subtitle text."


from backend.database import Base, get_engine  # noqa: E402  (kept late to bind after env set)
from backend.main import create_app  # noqa: E402
