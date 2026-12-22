"""Legacy-chat delete split (SG-0094 / SG-0147).

``DELETE /api/chats/{chat_id}`` no longer keys off mere visibility
(``Chat.visible_to``): any account that could see a legacy chat
could delete it. The gate is now the chat's effective owner —
``Chat.owner_id`` when set, else the owning user of its project
(``Project.user_id``), else None — the same rule the claim route
uses (``backend/chat_ownership.py: effective_chat_owner``):

* effectively owned by the caller (directly, or via the caller's
  project with ``owner_id`` NULL) -> 204, the chat and its
  messages are deleted, a blob referenced only by it is pruned,
  a blob referenced by another chat survives, and a
  ``security_audit`` row (action ``chat.delete``) is written in
  the same transaction;
* effectively owned by another account — including a chat
  directly owned by another account inside the caller's own
  project, where the direct owner wins over the project — ->
  404 with the same "Chat not found" message as a missing chat
  (D-STAB7-4), the row survives, no audit row;
* ownerless with no effective owner (no project) -> 403 for any
  account; the intended path is claim-then-delete, which also
  leaves a durable audit trail;
* missing chat -> 404; unauthenticated -> 401 or 403 (CSRF runs
  before auth) with the row surviving;
* a refused delete changes nothing else: the chat stays readable
  and renameable afterwards.

404 for wrong-owner refusals (D-STAB7-4): the claim route returns
404 for exactly these rows, so a wrong-owner id is
indistinguishable from a nonexistent id. The one refusal that
stays 403 is the ownerless chat with no effective owner: no other
owner exists to protect, the chat is legacy-readable by the
caller, and 403 carries the claim-first guidance (the sidebar
delete handler surfaces the body's ``detail`` in its toast).

Chats, projects, blobs, messages and references are seeded
directly in the DB (no creation path in this batch touches them).

SAFETY: same pattern as
test_legacy_phase2_chats_claim.py — per-test tmp_path SQLite
file + fresh ChromaDB dir, TEST_MODE=1 before backend imports.
No public internet.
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


def _seed_project(project_id, user_id):
    from backend.models import Project

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Project(id=project_id, user_id=user_id, name="seed project"))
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
    """Insert an assistant message in ``chat_id`` referencing ``media_id``.

    Two commits, not one: adding a new ``Message`` and its
    ``ChatMediaReference`` in the same flush emits the reference
    INSERT first and trips the FK (the chat-generated-media claim
    precedent — production adds references only after the message
    row exists).
    """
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


def _message_count(chat_id):
    from backend.models import Message
    from sqlalchemy import func, select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(func.count()).select_from(Message)
                .where(Message.chat_id == chat_id))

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


def _delete_audit_rows(chat_id):
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit).where(
                SecurityAudit.run_id == chat_id,
                SecurityAudit.action == "chat.delete"))).scalars().all()
            return [(row.user_id, row.summary) for row in rows]

    return asyncio.run(_run())


# ------------------------------------------------------------ direct owner deletes

def test_direct_owner_delete_204_prunes_only_unreferenced_blob(client):
    chat_id = "a1b2c3d4e5f6"
    other_id = "b2c3d4e5f6a7"
    only_blob = "c3d4e5f6a7b8"
    shared_blob = "d4e5f6a7b8c9"
    with client:
        h_alice = _auth_headers(client, "alice_delete")
        _second_client(client, "bob_delete")
        alice_id = _user_id("alice_delete")
        _seed_chat(chat_id, owner_id=alice_id)
        _seed_chat(other_id, owner_id=alice_id)
        _seed_message("111111111111", chat_id)
        _seed_blob(only_blob)
        _seed_blob(shared_blob)
        _seed_reference("222222222222", chat_id, only_blob)
        _seed_reference("333333333333", other_id, shared_blob)
        # A second reference to the shared blob from the chat being
        # deleted must not prune it either: it is still referenced
        # by the other chat.
        _seed_reference("444444444444", chat_id, shared_blob)
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False
        assert _message_count(chat_id) == 0
        # The blob referenced only by the deleted chat is pruned;
        # the blob still referenced by the surviving chat is not.
        assert _blob_exists(only_blob) is False
        assert _blob_exists(shared_blob) is True
        assert _chat_exists(other_id) is True
        # The delete is audited once, naming the chat and deleter.
        audit = _delete_audit_rows(chat_id)
        assert len(audit) == 1
        assert audit[0][0] == alice_id
        assert chat_id in audit[0][1]
        assert "seed chat" in audit[0][1]


def test_owner_via_project_delete_204(client):
    chat_id = "e5f6a7b8c9d0"
    project_id = "f6a7b8c9d0e1"
    with client:
        h_alice = _auth_headers(client, "alice_delete")
        _second_client(client, "bob_delete")
        alice_id = _user_id("alice_delete")
        _seed_project(project_id, alice_id)
        _seed_chat(chat_id, project_id=project_id)
        _seed_message("555555555555", chat_id)
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False
        assert _message_count(chat_id) == 0
        assert len(_delete_audit_rows(chat_id)) == 1


# ------------------------------------------------------------ ownerless chats refuse

def test_ownerless_no_project_delete_403_then_claim_then_delete(client):
    chat_id = "0123456789ab"
    _seed_chat(chat_id)
    _seed_message("666666666666", chat_id)
    with client:
        h_alice = _auth_headers(client, "alice_delete")
        bob_client, h_bob = _second_client(client, "bob_delete")
        alice_id = _user_id("alice_delete")
        # Any account's delete is refused 403 — before this batch
        # any account that could see the legacy chat could delete
        # it (204). The row survives and stays readable.
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 403, r.text
        assert "claim" in r.json()["detail"].lower()
        r = bob_client.delete(f"/api/chats/{chat_id}", headers=h_bob)
        assert r.status_code == 403, r.text
        assert _chat_exists(chat_id) is True
        assert _message_count(chat_id) == 1
        assert client.get(f"/api/chats/{chat_id}", headers=h_alice).status_code == 200
        assert _delete_audit_rows(chat_id) == []
        # The intended path: claim, then delete as the claimer.
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False
        audit = _delete_audit_rows(chat_id)
        assert len(audit) == 1
        assert audit[0][0] == alice_id


def test_chat_directly_owned_by_another_account_in_own_project_404(client):
    chat_id = "1234567890ab"
    project_id = "234567890abc"
    with client:
        h_alice = _auth_headers(client, "alice_delete")
        bob_client, h_bob = _second_client(client, "bob_delete")
        alice_id = _user_id("alice_delete")
        bob_id = _user_id("bob_delete")
        _seed_project(project_id, alice_id)
        # Direct owner_id wins over project ownership: Bob owns
        # this chat even though it sits in Alice's project.
        _seed_chat(chat_id, owner_id=bob_id, project_id=project_id)
        _seed_message("777777777777", chat_id)
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "That chat could not be found. It may have been deleted."
        assert _chat_exists(chat_id) is True
        assert _message_count(chat_id) == 1
        assert _delete_audit_rows(chat_id) == []
        # The direct owner can still delete it.
        r = bob_client.delete(f"/api/chats/{chat_id}", headers=h_bob)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False
        assert len(_delete_audit_rows(chat_id)) == 1


def test_claimed_chat_delete_404_for_non_claimer_204_for_claimer(client):
    chat_id = "34567890abcd"
    _seed_chat(chat_id)
    with client:
        h_alice = _auth_headers(client, "alice_delete")
        bob_client, h_bob = _second_client(client, "bob_delete")
        alice_id = _user_id("alice_delete")
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        r = bob_client.delete(f"/api/chats/{chat_id}", headers=h_bob)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "That chat could not be found. It may have been deleted."
        assert _chat_exists(chat_id) is True
        assert _delete_audit_rows(chat_id) == []
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False
        audit = _delete_audit_rows(chat_id)
        assert len(audit) == 1
        assert audit[0][0] == alice_id


def test_ownerless_chat_in_another_accounts_project_delete_404(client):
    chat_id = "4567890abcde"
    project_id = "567890abcdef"
    with client:
        h_alice = _auth_headers(client, "alice_delete")
        bob_client, h_bob = _second_client(client, "bob_delete")
        bob_id = _user_id("bob_delete")
        _seed_project(project_id, bob_id)
        _seed_chat(chat_id, project_id=project_id)
        # Alice is not the effective owner (Bob owns via his
        # project); her delete is refused and the row survives.
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "That chat could not be found. It may have been deleted."
        assert _chat_exists(chat_id) is True
        assert _delete_audit_rows(chat_id) == []
        # Bob, the effective owner via his project, can delete it.
        r = bob_client.delete(f"/api/chats/{chat_id}", headers=h_bob)
        assert r.status_code == 204, r.text
        assert _chat_exists(chat_id) is False


# ------------------------------------------------------------ missing / unauthenticated

def test_delete_missing_chat_returns_404(client):
    with client:
        h_alice = _auth_headers(client, "alice_delete")
        r = client.delete("/api/chats/1234567890ab", headers=h_alice)
        assert r.status_code == 404, r.text


def test_unauthenticated_delete_rejected_and_chat_survives(client):
    chat_id = "67890abcdef1"
    _seed_chat(chat_id)
    with client:
        _auth_headers(client, "alice_delete")
        # No credentials at all: rejected before any row changes.
        r = client.delete(f"/api/chats/{chat_id}")
        assert r.status_code in (401, 403), r.text  # CSRF runs before auth
        assert _chat_exists(chat_id) is True
        assert _delete_audit_rows(chat_id) == []


# ------------------------------------------------------------ refused delete changes nothing else

def test_refused_delete_leaves_chat_readable_and_renameable(client):
    chat_id = "7890abcdef12"
    _seed_chat(chat_id, title="keep me")
    _seed_message("888888888888", chat_id)
    with client:
        h_alice = _auth_headers(client, "alice_delete")
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 403, r.text
        # Read still works, with the message.
        r = client.get(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        assert [m["content"] for m in r.json()["messages"]] == ["hello"]
        # Rename still works.
        r = client.patch(f"/api/chats/{chat_id}", json={"title": "renamed"},
                         headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["title"] == "renamed"
        assert _chat_exists(chat_id) is True
        assert _delete_audit_rows(chat_id) == []
