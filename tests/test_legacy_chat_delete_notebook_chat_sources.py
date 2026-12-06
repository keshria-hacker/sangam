"""NotebookSource kind="chat" dangling-rows batch (SG-0094 / SG-0147).

Deleting a chat (``DELETE /api/chats/{chat_id}``) left its notebook
``NotebookSource`` rows behind: a ``kind="chat"`` source references
its chat ONLY via ``ref`` holding the bare chat id (there is no
``chat_id`` column on ``notebook_sources``), and ``delete_chat``
never touched the table. Reads degraded gracefully (retrieve lists
the ref with "Chat not found; its messages are unavailable."), so
this is cleanup correctness, not a crash fix.

Delete-vs-mark decision: DELETE the row. The source's whole
retrievable content is the deleted chat's messages, so clearing
``ref`` or marking it would leave a misleading row — symmetric
with the ``kind="file"`` / ``kind="url"`` detach in
``delete_owned_upload`` (``files_routes.py``). The delete is scoped
to the deleter's own sources (``user_id == current_user.id``,
``kind == "chat"``, ``ref == chat_id``, every notebook of theirs)
and runs in the same commit as the chat delete, after the
effective-owner gate — a refused delete (404/403) leaves every
source in place.

Scoping is deliberate, NOT an oversight: a ``kind="chat"`` source's
``user_id`` is its adder, and another account's source row is that
account's notebook data (their ``summary_text`` / ``context_mode`` /
notebook organisation); silently deleting another account's rows
when someone else deletes a chat would be cross-account deletion
without a gate. Those rows stay dangling and degrade gracefully
with the existing "Chat not found" note — a recorded residual, not
a bug this batch closes.

Chats, blobs, messages and the uploaded file backing the
``kind="file"`` source are seeded directly in the DB (the
``test_legacy_chat_delete_split.py`` precedent); ``kind="chat"``
sources are created through the real
``POST /notebooks/{nb_id}/sources`` endpoint wherever the creation
gate allows it, including the second account's source (created
through that account's own client while the chat is still
ownerless and therefore visible to every account — never by
forging rows).

SAFETY: same pattern as test_legacy_phase1_followup_url_delete_detach.py —
per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports. No public internet: notebook URL ingest
uses a stubbed fetch.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import secrets
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.chats_routes  # noqa: E402,F401 — registers chat routes incl. delete
import backend.api_routes.notebooks_routes as nb_routes  # noqa: E402,F401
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

PNG_BYTES = b"\x89PNG\r\n\x1a\nLEGACY-GENERATED-BYTES"


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_client(client, username):
    """Second account on its own TestClient (own cookie jar) over
    the same app — registration only creates the first account, so
    seed the user directly in the DB, then log in."""
    from backend.auth import _hash_password
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            salt = secrets.token_hex(16)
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


def _user_id(username):
    from backend.models import User
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username))
            return user.id

    return asyncio.run(_run())


def _seed_chat(chat_id, owner_id=None, project_id=None, title="seed chat"):
    from backend.models import Chat

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title=title,
                        owner_id=owner_id, project_id=project_id))
            await db.commit()

    asyncio.run(_run())


def _seed_message(message_id, chat_id, role="user", content="hello"):
    from backend.models import Message

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Message(id=message_id, chat_id=chat_id,
                           role=role, content=content))
            await db.commit()

    asyncio.run(_run())


def _seed_upload(file_id, owner_id):
    from backend.models import UploadedFile

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id,
                                filename="notes.txt", stored_path="",
                                extension="txt", size_bytes=0))
            await db.commit()

    asyncio.run(_run())


def _seed_blob(media_id, content=PNG_BYTES):
    from backend.models import ChatGeneratedMedia

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(ChatGeneratedMedia(
                id=media_id, kind="image", filename="generated.png",
                mime_type="image/png", content=content))
            await db.commit()

    asyncio.run(_run())


def _seed_reference(message_id, chat_id, media_id):
    from backend.models import ChatMediaReference, Message

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Message(id=message_id, chat_id=chat_id,
                           role="assistant", content="generated image"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            db.add(ChatMediaReference(message_id=message_id, media_id=media_id))
            await db.commit()

    asyncio.run(_run())


def _chat_exists(chat_id):
    from backend.models import Chat
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(Chat.id).where(Chat.id == chat_id)) is not None

    return asyncio.run(_run())


def _blob_exists(media_id):
    from backend.models import ChatGeneratedMedia
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(ChatGeneratedMedia.id)
                .where(ChatGeneratedMedia.id == media_id)) is not None

    return asyncio.run(_run())


def _chat_source_rows(ref=None, user_id=None):
    """(id, kind, ref, user_id) for kind="chat" NotebookSource rows,
    optionally filtered by chat ref and/or adder."""
    from backend.api_routes.notebooks_routes import NotebookSource
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            q = select(NotebookSource.id, NotebookSource.kind,
                       NotebookSource.ref, NotebookSource.user_id).where(
                NotebookSource.kind == "chat")
            if ref is not None:
                q = q.where(NotebookSource.ref == ref)
            if user_id is not None:
                q = q.where(NotebookSource.user_id == user_id)
            return [(r[0], r[1], r[2], r[3]) for r in (await db.execute(q)).all()]

    return asyncio.run(_run())


def _source_rows(notebook_id=None):
    from backend.api_routes.notebooks_routes import NotebookSource
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            q = select(NotebookSource.id, NotebookSource.kind,
                       NotebookSource.ref, NotebookSource.user_id)
            if notebook_id is not None:
                q = q.where(NotebookSource.notebook_id == notebook_id)
            return [(r[0], r[1], r[2], r[3]) for r in (await db.execute(q)).all()]

    return asyncio.run(_run())


def _make_notebook(client, headers, name="Research"):
    r = client.post("/api/notebooks", json={"name": name, "description": "d"},
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _add_source(client, headers, nb_id, kind, ref, **extra):
    payload = {"kind": kind, "ref": ref, "context_mode": "full"}
    payload.update(extra)
    r = client.post(f"/api/notebooks/{nb_id}/sources", json=payload,
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _list_sources(client, headers, nb_id):
    r = client.get(f"/api/notebooks/{nb_id}/sources", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["sources"]


def _fake_fetch(monkeypatch, text="NOTEBOOK-PAGE-TEXT-67890 about photosynthesis"):
    async def fake_fetch(url):
        return (text, "text/html")

    monkeypatch.setattr(nb_routes, "fetch_page_text", fake_fetch)


# ------------------------------------------------------------ owner delete detaches own chat sources

def test_owner_delete_removes_own_chat_sources_in_every_notebook(client):
    chat_id = "a1b2c3d4e5f6"
    with client:
        h_alice = _auth_headers(client, "alice_chat_src")
        alice_id = _user_id("alice_chat_src")
        _seed_chat(chat_id, owner_id=alice_id)
        _seed_message("111111111111", chat_id, content="chat-content-12345")
        nb_a = _make_notebook(client, h_alice, "A")
        nb_b = _make_notebook(client, h_alice, "B")
        src_a = _add_source(client, h_alice, nb_a, "chat", chat_id)
        src_b = _add_source(client, h_alice, nb_b, "chat", chat_id)
        assert src_a["id"] != src_b["id"]
        assert len(_chat_source_rows(ref=chat_id)) == 2
        # The chat source is retrievable before the delete.
        r = client.get(f"/api/notebooks/{nb_a}/retrieve?q=chat-content",
                       headers=h_alice)
        assert r.status_code == 200, r.text
        assert any(e.get("source_id") == src_a["id"]
                   and "chat-content-12345" in e.get("text", "")
                   for e in r.json()["context"])
        # Owner delete removes the chat AND both of her chat sources.
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False
        assert _chat_source_rows(ref=chat_id) == []
        for nb_id in (nb_a, nb_b):
            assert _list_sources(client, h_alice, nb_id) == []
            r = client.get(f"/api/notebooks/{nb_id}/retrieve?q=chat-content",
                           headers=h_alice)
            assert r.status_code == 200, r.text
            assert r.json()["context"] == []
            r = client.get(f"/api/notebooks/{nb_id}", headers=h_alice)
            assert r.status_code == 200, r.text


# ------------------------------------------------------------ other accounts' sources survive

def test_other_accounts_chat_sources_survive_and_degrade_gracefully(client):
    chat_id = "b2c3d4e5f6a7"
    # Ownerless, no project: visible to every account, so both
    # accounts can add a kind="chat" source through the real
    # endpoint before Alice claims (then deletes) the chat.
    _seed_chat(chat_id)
    _seed_message("222222222222", chat_id, content="shared-chat-content")
    with client:
        h_alice = _auth_headers(client, "alice_chat_src")
        bob_client, h_bob = _second_client(client, "bob_chat_src")
        alice_id = _user_id("alice_chat_src")
        bob_id = _user_id("bob_chat_src")
        nb_alice = _make_notebook(client, h_alice, "Alice")
        nb_bob = _make_notebook(bob_client, h_bob, "Bob")
        src_alice = _add_source(client, h_alice, nb_alice, "chat", chat_id)
        src_bob = _add_source(bob_client, h_bob, nb_bob, "chat", chat_id)
        assert len(_chat_source_rows(ref=chat_id)) == 2
        # Claim-then-delete: Alice becomes the effective owner.
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False
        # Alice's own source is gone; Bob's survives, still his.
        remaining = _chat_source_rows(ref=chat_id)
        assert len(remaining) == 1
        assert remaining[0][0] == src_bob["id"]
        assert remaining[0][3] == bob_id
        assert _chat_source_rows(ref=chat_id, user_id=alice_id) == []
        assert [s["id"] for s in _list_sources(client, h_alice, nb_alice)] == []
        assert [s["id"] for s in _list_sources(bob_client, h_bob, nb_bob)] == [src_bob["id"]]
        # Bob's retrieve still works: the dangling source is listed
        # with the graceful "Chat not found" note, no text, no crash.
        r = bob_client.get(f"/api/notebooks/{nb_bob}/retrieve?q=shared-chat",
                           headers=h_bob)
        assert r.status_code == 200, r.text
        context = r.json()["context"]
        assert len(context) == 1
        assert context[0]["source_id"] == src_bob["id"]
        assert context[0]["kind"] == "chat"
        assert "text" not in context[0]
        assert context[0]["note"] == "Chat not found; its messages are unavailable."


# ------------------------------------------------------------ other kinds untouched

def test_delete_leaves_other_source_kinds_untouched(client, monkeypatch):
    _fake_fetch(monkeypatch)
    chat_id = "c3d4e5f6a7b8"
    file_id = "d4e5f6a7b8c9"
    with client:
        h_alice = _auth_headers(client, "alice_chat_src")
        alice_id = _user_id("alice_chat_src")
        _seed_chat(chat_id, owner_id=alice_id)
        _seed_message("333333333333", chat_id, content="chat-content-12345")
        _seed_upload(file_id, alice_id)
        nb_id = _make_notebook(client, h_alice)
        src_chat = _add_source(client, h_alice, nb_id, "chat", chat_id)
        src_file = _add_source(client, h_alice, nb_id, "file", file_id)
        src_url = _add_source(client, h_alice, nb_id, "url",
                              "https://example.com/guide")
        r = client.post(f"/api/notebooks/{nb_id}/notes",
                        json={"title": "My note", "content": "NOTE-CONTENT-999"},
                        headers=h_alice)
        assert r.status_code == 201, r.text
        note_id = r.json()["id"]
        src_note = _add_source(client, h_alice, nb_id, "note", note_id)
        assert len(_source_rows(nb_id)) == 4
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        # Only the chat source is gone; file/url/note survive.
        assert _chat_source_rows(ref=chat_id) == []
        remaining = _source_rows(nb_id)
        assert {row[0] for row in remaining} == {src_file["id"], src_url["id"], src_note["id"]}
        assert {row[1] for row in remaining} == {"file", "url", "note"}
        assert [s["id"] for s in _list_sources(client, h_alice, nb_id)] == [
            src_file["id"], src_url["id"], src_note["id"]]
        r = client.get(f"/api/notebooks/{nb_id}/retrieve?q=photosynthesis",
                       headers=h_alice)
        assert r.status_code == 200, r.text
        assert src_chat["id"] not in [e.get("source_id") for e in r.json()["context"]]
        assert {src_file["id"], src_url["id"], src_note["id"]} <= {
            e.get("source_id") for e in r.json()["context"]}


# ------------------------------------------------------------ refused delete changes nothing

def test_refused_delete_leaves_chat_source_in_place(client):
    chat_id = "e5f6a7b8c9d0"
    with client:
        h_alice = _auth_headers(client, "alice_chat_src")
        bob_client, h_bob = _second_client(client, "bob_chat_src")
        bob_id = _user_id("bob_chat_src")
        _seed_chat(chat_id, owner_id=bob_id)
        _seed_message("444444444444", chat_id, content="bobs-chat-content")
        nb_bob = _make_notebook(bob_client, h_bob)
        src_bob = _add_source(bob_client, h_bob, nb_bob, "chat", chat_id)
        # Alice is not the effective owner: 404 (D-STAB7-4),
        # nothing changes.
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "Chat not found"
        assert _chat_exists(chat_id) is True
        assert _chat_source_rows(ref=chat_id) == [
            (src_bob["id"], "chat", chat_id, bob_id)]
        assert [s["id"] for s in _list_sources(bob_client, h_bob, nb_bob)] == [src_bob["id"]]
        # The owner can still delete it (and his source goes with it).
        r = bob_client.delete(f"/api/chats/{chat_id}", headers=h_bob)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False
        assert _chat_source_rows(ref=chat_id) == []


# ------------------------------------------------------------ no sources: still 204, media pruned

def test_delete_chat_without_sources_still_204_and_prunes_media(client):
    chat_id = "f6a7b8c9d0e1"
    only_blob = "07a8b9c0d1e2"
    with client:
        h_alice = _auth_headers(client, "alice_chat_src")
        alice_id = _user_id("alice_chat_src")
        _seed_chat(chat_id, owner_id=alice_id)
        _seed_message("555555555555", chat_id)
        _seed_blob(only_blob)
        _seed_reference("666666666666", chat_id, only_blob)
        assert _chat_source_rows(ref=chat_id) == []
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False
        assert _blob_exists(only_blob) is False
        assert _chat_source_rows(ref=chat_id) == []
