"""RAG legacy-chunks split (SG-0094 / SG-0147 residual, after Phase 5):
a legacy (ownerless) file's chunks are retrievable only by an account
the file is linked to — its owner, or a legacy file linked to the
requester via one of their projects or via a message attachment in a
chat they can see. The global sweep at GET /knowledge/retrieve used
to return any legacy file's chunks to any authenticated account.

Rule under test (backend/rag_visibility.py, RAG-only — list/preview
via UploadedFile.visible_to is untouched, so a legacy file stays
listable/previewable while returning no chunks):

* owner retrieves their own file's chunks;
* another account gets nothing from a file owned by the first;
* the global sweep returns NO chunks from an unlinked legacy file;
* a legacy file linked to the requester's own project DOES return
  chunks (and linked to another account's project does not);
* a legacy file referenced in a chat the requester can see DOES
  return chunks (and in a chat they cannot see does not);
* the Message.file_ids match is delimiter-based, never a bare
  substring match;
* deletion_pending rows return nothing even when linked.

Proven end to end through GET /knowledge/retrieve against a real
Chroma index (index_document with the real MiniLM embeddings, the
test_rag.py IntegrationTests pattern) and through the notebook
retrieve route, plus the shared helper rag_visible_file_ids — the
same selection the chat-stream and workflow retrieve legs use, so
their extracted-text fallbacks (which operate on the same
already-selected file objects) are fixed by the same change.

SAFETY: same pattern as test_legacy_phase2_files_claim.py —
per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports. No public internet.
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

import backend.api_routes.files_routes  # noqa: E402,F401 — registers files routes
import backend.security_guardrails  # noqa: E402,F401 — registers security_audit table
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
    the same app — the test_design_ownership.py / Phase 1 precedent:
    registration only creates the first account, so seed the user
    directly in the DB, then log in."""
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


# Distinctive texts: one repeated token phrase per file, so the
# hybrid (vector + BM25) retrieval can only match the intended file.
TEXTS = {
    "owned": "quokka marsupial pouch hopping ",
    "legacy": "axolotl salamander gills regenerating ",
    "project": "capybara rodent semiaquatic grazing ",
    "chat": "okapi giraffe forest stripes ",
}
QUERIES = {"owned": "quokka", "legacy": "axolotl",
           "project": "capybara", "chat": "okapi"}


def _seed_file(file_id, kind, owner_id=None, deletion_pending=False):
    """Insert an UploadedFile row directly (legacy unless an owner
    is given) and index its distinctive text in real Chroma."""
    from backend.models import UploadedFile

    text = (TEXTS[kind] * 80).strip()

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id,
                                filename=f"{kind}.txt", stored_path="",
                                extension="txt", size_bytes=0,
                                extracted_text=text,
                                deletion_pending=deletion_pending))
            await db.commit()

    asyncio.run(_run())
    import backend.rag as rag

    assert rag.index_document(file_id, text, f"{kind}.txt") > 0


def _seed_project(user_id, project_id):
    from backend.models import Project

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Project(id=project_id, user_id=user_id, name="proj"))
            await db.commit()

    asyncio.run(_run())
    return project_id


def _seed_project_link(user_id, file_id, project_id="a0a0a0a0a0a0"):
    from backend.models import ProjectFile

    _seed_project(user_id, project_id)
    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(ProjectFile(project_id=project_id, file_id=file_id))
            await db.commit()

    asyncio.run(_run())
    return project_id


def _seed_chat_with_attachment(chat_id, file_ids, owner_id=None, project_id=None):
    from backend.models import Chat, Message

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title="chat", model="",
                        project_id=project_id, owner_id=owner_id))
            db.add(Message(id="b0b0b0b0b0b0", chat_id=chat_id,
                           role="user", content="see attached",
                           file_ids=file_ids))
            await db.commit()

    asyncio.run(_run())


def _retrieve_ids(client, headers, query, file_ids=None):
    params = {"q": query}
    if file_ids:
        params["file_ids"] = ",".join(file_ids)
    r = client.get("/api/knowledge/retrieve", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return {res["citation"]["file_id"] for res in r.json()["results"]}


def _rag_visible_ids(user_id, candidate_ids=None):
    from backend.rag_visibility import rag_visible_file_ids

    async def _run():
        async with AsyncSessionLocal() as db:
            return await rag_visible_file_ids(db, user_id, candidate_ids)

    return asyncio.run(_run())


# ------------------------------------------------------------ owner retrieval

def test_owner_retrieves_own_file_chunks(client):
    file_id = "a1b2c3d4e5f6"
    with client:
        h_alice = _auth_headers(client, "alice_rag")
        _second_client(client, "bob_rag")
        alice_id = _user_id("alice_rag")
        _seed_file(file_id, "owned", owner_id=alice_id)
        # Explicit file_ids and the global sweep both return it.
        assert _retrieve_ids(client, h_alice, "quokka",
                             [file_id]) == {file_id}
        assert file_id in _retrieve_ids(client, h_alice, "quokka")
        # The shared helper — the same selection the chat-stream
        # and workflow retrieve legs use — selects it too.
        assert _rag_visible_ids(alice_id, [file_id]) == [file_id]


def test_other_account_gets_nothing_from_owned_file(client):
    file_id = "b2c3d4e5f6a7"
    with client:
        h_alice = _auth_headers(client, "alice_rag")
        bob_client, h_bob = _second_client(client, "bob_rag")
        alice_id = _user_id("alice_rag")
        _seed_file(file_id, "owned", owner_id=alice_id)
        assert _retrieve_ids(bob_client, h_bob, "quokka", [file_id]) == set()
        assert file_id not in _retrieve_ids(bob_client, h_bob, "quokka")
        assert _rag_visible_ids(_user_id("bob_rag"), [file_id]) == []


# ------------------------------------------------------------ unlinked legacy

def test_global_sweep_returns_no_chunks_from_unlinked_legacy_file(client):
    file_id = "c3d4e5f6a7b8"
    with client:
        h_alice = _auth_headers(client, "alice_rag")
        bob_client, h_bob = _second_client(client, "bob_rag")
        _seed_file(file_id, "legacy")
        # The worst leg: the global sweep needs no relationship to
        # the file at all — it must return nothing for either account.
        assert _retrieve_ids(client, h_alice, "axolotl") == set()
        assert _retrieve_ids(bob_client, h_bob, "axolotl") == set()
        # Explicit file_ids must not bypass the filter either.
        assert _retrieve_ids(client, h_alice, "axolotl", [file_id]) == set()
        assert _rag_visible_ids(_user_id("alice_rag"), [file_id]) == []
        # Legacy-allowance preserved: the file stays listable and
        # previewable for both accounts, only its chunks are closed.
        assert client.get(f"/api/files/{file_id}/preview",
                          headers=h_alice).status_code == 200
        assert bob_client.get(f"/api/files/{file_id}/preview",
                              headers=h_bob).status_code == 200


# ------------------------------------------------------------ project link

def test_legacy_file_in_own_project_returns_chunks(client):
    file_id = "d4e5f6a7b8c9"
    with client:
        h_alice = _auth_headers(client, "alice_rag")
        bob_client, h_bob = _second_client(client, "bob_rag")
        alice_id = _user_id("alice_rag")
        _seed_file(file_id, "project")
        _seed_project_link(alice_id, file_id)
        assert _retrieve_ids(client, h_alice, "capybara",
                             [file_id]) == {file_id}
        assert file_id in _retrieve_ids(client, h_alice, "capybara")
        # The link is to Alice's project only: Bob still gets nothing.
        assert _retrieve_ids(bob_client, h_bob, "capybara",
                             [file_id]) == set()
        assert file_id not in _retrieve_ids(bob_client, h_bob, "capybara")


# ------------------------------------------------------------ chat link

def test_legacy_file_referenced_in_visible_chat_returns_chunks(client):
    file_id = "e5f6a7b8c9d0"
    with client:
        h_alice = _auth_headers(client, "alice_rag")
        bob_client, h_bob = _second_client(client, "bob_rag")
        _seed_file(file_id, "chat")
        # Ownerless no-project chat: visible to every account, so
        # the attachment link counts for both.
        _seed_chat_with_attachment("c0c0c0c0c0c0", file_id)
        assert _retrieve_ids(client, h_alice, "okapi",
                             [file_id]) == {file_id}
        assert _retrieve_ids(bob_client, h_bob, "okapi",
                             [file_id]) == {file_id}


def test_legacy_file_referenced_only_in_unseen_chat_returns_nothing(client):
    file_id = "f6a7b8c9d0e1"
    with client:
        h_alice = _auth_headers(client, "alice_rag")
        bob_client, h_bob = _second_client(client, "bob_rag")
        bob_id = _user_id("bob_rag")
        _seed_file(file_id, "chat")
        # The referencing chat lives in Bob's project: Alice cannot
        # see it, so the link does not count for her.
        _seed_project(bob_id, "b0b0b0b0b0b0")
        _seed_chat_with_attachment("d0d0d0d0d0d0", file_id,
                                   project_id="b0b0b0b0b0b0")
        assert _retrieve_ids(client, h_alice, "okapi", [file_id]) == set()
        assert file_id not in _retrieve_ids(client, h_alice, "okapi")
        # Bob sees the chat, so the same file returns chunks for him.
        assert _retrieve_ids(bob_client, h_bob, "okapi",
                             [file_id]) == {file_id}


def test_chat_link_match_is_delimiter_based_not_substring(client):
    # A message whose file_ids merely *contains* the id as a
    # substring (13-char id with the 12-char id as a prefix) must
    # not link the file; the exact id must.
    from backend.models import Chat, Message

    file_id = "a1a2a3a4a5a6"
    other_id = "a1a2a3a4a5a6b"  # 13 chars, file_id as a prefix
    _seed_file(file_id, "legacy")

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id="e0e0e0e0e0e0", title="chat", model=""))
            db.add(Message(id="e1e1e1e1e1e1", chat_id="e0e0e0e0e0e0",
                           role="user", content="see attached",
                           file_ids=other_id))
            await db.commit()

    asyncio.run(_seed())
    assert _rag_visible_ids("any-user", [file_id]) == []
    # The same helper, with the exact id referenced, links it.
    async def _fix():
        async with AsyncSessionLocal() as db:
            msg = await db.get(Message, "e1e1e1e1e1e1")
            msg.file_ids = file_id
            await db.commit()

    asyncio.run(_fix())
    assert _rag_visible_ids("any-user", [file_id]) == [file_id]


# ------------------------------------------------------------ helper + deletion

def test_helper_selects_exactly_owned_and_linked_files(client):
    owned_id = "a7a7a7a7a7a7"
    legacy_id = "b7b7b7b7b7b7"
    linked_id = "c7c7c7c7c7c7"
    with client:
        h_alice = _auth_headers(client, "alice_rag")
        _second_client(client, "bob_rag")
        alice_id = _user_id("alice_rag")
        bob_id = _user_id("bob_rag")
        _seed_file(owned_id, "owned", owner_id=alice_id)
        _seed_file(legacy_id, "legacy")
        _seed_file(linked_id, "project")
        _seed_project_link(alice_id, linked_id)
        # Alice: her own file + her project-linked legacy file; the
        # unlinked legacy file never appears (order unspecified).
        assert set(_rag_visible_ids(
            alice_id, [legacy_id, owned_id, linked_id])) == {owned_id, linked_id}
        # Bob: nothing — not Alice's file, not the unlinked legacy
        # file, not the file linked to Alice's project.
        assert _rag_visible_ids(bob_id,
                                [owned_id, legacy_id, linked_id]) == []
        # No user id: nothing at all.
        assert _rag_visible_ids(None, [owned_id, linked_id]) == []


def test_deletion_pending_linked_legacy_file_returns_nothing(client):
    file_id = "d7d7d7d7d7d7"
    with client:
        h_alice = _auth_headers(client, "alice_rag")
        alice_id = _user_id("alice_rag")
        _seed_file(file_id, "project", deletion_pending=True)
        _seed_project_link(alice_id, file_id)
        assert _retrieve_ids(client, h_alice, "capybara",
                             [file_id]) == set()
        assert _rag_visible_ids(alice_id, [file_id]) == []


# ------------------------------------------------------------ notebook leg

def test_notebook_retrieve_closes_unlinked_legacy_but_keeps_linked(client):
    unlinked_id = "e7e7e7e7e7e7"
    linked_id = "f7f7f7f7f7f7"
    with client:
        h_alice = _auth_headers(client, "alice_rag")
        alice_id = _user_id("alice_rag")
        _seed_file(unlinked_id, "legacy")
        _seed_file(linked_id, "project")
        _seed_project_link(alice_id, linked_id)
        r = client.post("/api/notebooks", json={"name": "nb"},
                        headers=h_alice)
        assert r.status_code == 201, r.text
        nb_id = r.json()["id"]
        for fid in (unlinked_id, linked_id):
            r = client.post(f"/api/notebooks/{nb_id}/sources",
                            json={"kind": "file", "ref": fid},
                            headers=h_alice)
            assert r.status_code == 201, r.text
        r = client.get(f"/api/notebooks/{nb_id}/retrieve",
                       params={"q": "capybara"}, headers=h_alice)
        assert r.status_code == 200, r.text
        entries = {e["ref"]: e for e in r.json()["context"]}
        # The project-linked legacy file returns its chunks; the
        # unlinked one returns no text (and no extracted-text
        # fallback leak) — only the "no retrievable text" note.
        assert "capybara" in entries[linked_id].get("text", "")
        assert "text" not in entries[unlinked_id]
        assert "note" in entries[unlinked_id]
