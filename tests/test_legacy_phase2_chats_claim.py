"""Legacy migration Phase 2, last category (SG-0094 / SG-0147):
claim endpoint for chats.

``POST /api/chats/{chat_id}/claim`` mirrors the UploadedFile,
media-sidecar and chat-generated-media claims (see
``backend/chat_ownership.py`` for the audit findings and the
exact claim rule):

* an ownerless (legacy) chat can be claimed by an authenticated
  account and then becomes visible/readable/deletable by that
  account only — via the existing ``visible_to`` / ``_chat_scope``
  checks, which this batch does not touch; its messages and
  attachments inherit the chat owner for access, as they already
  do;
* a chat effectively owned by another account — directly
  (``Chat.owner_id``) or via its project (``Project.user_id``)
  — is refused (404) and unchanged; an ownerless chat in the
  claimer's own project is claimable and records the claimer
  as its direct owner;
* an already-claimed chat cannot be re-claimed by someone else
  (404), and a re-claim by the current owner is a 200 no-op
  that writes no second audit row;
* an unauthenticated claim is rejected and the chat stays
  ownerless; a missing chat returns 404;
* claiming is recorded in the audit log (a ``security_audit``
  row, action ``chat.claim``) as well as on the row itself,
  never silent;
* the loop closes: a chat-generated-media blob referenced only
  by an ownerless chat returns 409 on its own claim first, and
  becomes claimable (and serves its exact bytes only to the
  claimer) once that chat is claimed.

Chats, projects, blobs, messages and references are seeded
directly in the DB (no creation path in this batch touches
them).

SAFETY: same pattern as
test_legacy_phase2_chat_generated_media_claim.py — per-test
tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1 before
backend imports. No public internet.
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

import backend.api_routes.chats_routes  # noqa: E402,F401 — registers chat routes incl. claim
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
    the same app — the test_design_ownership.py / Phase 2
    precedent: registration only creates the first account, so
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


def _chat_owner(chat_id):
    from backend.models import Chat
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(Chat.owner_id).where(Chat.id == chat_id))

    return asyncio.run(_run())


def _chat_exists(chat_id):
    from backend.models import Chat
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(Chat.id).where(Chat.id == chat_id)) is not None

    return asyncio.run(_run())


def _claim_audit_rows(chat_id):
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit).where(
                SecurityAudit.run_id == chat_id,
                SecurityAudit.action == "chat.claim"))).scalars().all()
            return [(row.user_id, row.summary) for row in rows]

    return asyncio.run(_run())


def _listed_ids(client, headers):
    r = client.get("/api/chats", headers=headers)
    assert r.status_code == 200, r.text
    return {row["id"] for row in r.json()}


# ------------------------------------------------------------ claim an ownerless chat

def test_ownerless_chat_claimed_by_first_account(client):
    chat_id = "a1b2c3d4e5f6"
    _seed_chat(chat_id)
    _seed_message("111111111111", chat_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        bob_client, h_bob = _second_client(client, "bob_phase2")
        alice_id = _user_id("alice_phase2")
        # Before the claim the legacy chat is readable by everyone
        # (detail + list) — and, per the plan §1, deletable by any
        # authenticated account.
        r = client.get(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        assert [m["content"] for m in r.json()["messages"]] == ["hello"]
        assert bob_client.get(f"/api/chats/{chat_id}", headers=h_bob).status_code == 200
        assert chat_id in _listed_ids(client, h_alice)
        assert chat_id in _listed_ids(bob_client, h_bob)
        # Alice claims it: 200, legacy True, owner recorded.
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"chat_id": chat_id, "owner_id": alice_id, "legacy": True}
        assert _chat_owner(chat_id) == alice_id
        # The claim is recorded in the audit log, never silent.
        audit = _claim_audit_rows(chat_id)
        assert len(audit) == 1
        assert audit[0][0] == alice_id
        assert "legacy" in audit[0][1]
        # After the claim only Alice can read it (detail, with its
        # message) and list it; Bob gets 404 everywhere and the
        # chat leaves his list.
        r = client.get(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        assert [m["content"] for m in r.json()["messages"]] == ["hello"]
        assert bob_client.get(f"/api/chats/{chat_id}", headers=h_bob).status_code == 404
        assert chat_id in _listed_ids(client, h_alice)
        assert chat_id not in _listed_ids(bob_client, h_bob)
        # Bob cannot re-claim it; the owner and the audit log are
        # unchanged by the refusal — and he can no longer delete it.
        # (D-STAB7-4: a chat effectively owned by another account
        # is refused 404 with the same "Chat not found" message as
        # a missing chat, on claim and on delete alike, so a
        # wrong-owner id is indistinguishable from a nonexistent
        # id. This replaces the delete-split rationale, whose
        # "404 buys no secrecy" argument collapsed once the claim
        # routes also 404.)
        r = bob_client.post(f"/api/chats/{chat_id}/claim", headers=h_bob)
        assert r.status_code == 404, r.text
        assert _chat_owner(chat_id) == alice_id
        assert len(_claim_audit_rows(chat_id)) == 1
        assert bob_client.delete(f"/api/chats/{chat_id}", headers=h_bob).status_code == 404
        assert _chat_exists(chat_id) is True
        # Alice re-claiming her own chat is a 200 no-op that writes
        # no second audit row.
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"chat_id": chat_id, "owner_id": alice_id, "legacy": False}
        assert len(_claim_audit_rows(chat_id)) == 1
        # And the claimer can delete the chat she claimed.
        assert client.delete(f"/api/chats/{chat_id}", headers=h_alice).status_code == 204
        assert _chat_exists(chat_id) is False


# ------------------------------------------------------------ project chats

def test_ownerless_chat_in_own_project_claimed(client):
    chat_id = "b2c3d4e5f6a7"
    project_id = "c3d4e5f6a7b8"
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        _second_client(client, "bob_phase2")
        alice_id = _user_id("alice_phase2")
        _seed_project(project_id, alice_id)
        _seed_chat(chat_id, project_id=project_id)
        # The chat is already visible to Alice via her project,
        # but its direct owner is NULL — claiming records her.
        assert client.get(f"/api/chats/{chat_id}", headers=h_alice).status_code == 200
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"chat_id": chat_id, "owner_id": alice_id, "legacy": True}
        assert _chat_owner(chat_id) == alice_id
        assert len(_claim_audit_rows(chat_id)) == 1


def test_chat_in_another_accounts_project_refused(client):
    chat_id = "d4e5f6a7b8c9"
    project_id = "e5f6a7b8c9d0"
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        bob_client, h_bob = _second_client(client, "bob_phase2")
        bob_id = _user_id("bob_phase2")
        _seed_project(project_id, bob_id)
        _seed_chat(chat_id, project_id=project_id)
        # Alice cannot even see the chat (project scope), and her
        # claim is refused — the project owner is the effective
        # owner, and the row is unchanged with no audit row.
        assert client.get(f"/api/chats/{chat_id}", headers=h_alice).status_code == 404
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        assert _chat_owner(chat_id) is None
        assert _claim_audit_rows(chat_id) == []
        # Bob still owns it via his project and can claim it
        # himself (recording his direct ownership).
        r = bob_client.post(f"/api/chats/{chat_id}/claim", headers=h_bob)
        assert r.status_code == 200, r.text
        assert r.json() == {"chat_id": chat_id, "owner_id": bob_id, "legacy": True}


def test_chat_directly_owned_by_another_account_refused(client):
    chat_id = "f6a7b8c9d0e1"
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        bob_client, h_bob = _second_client(client, "bob_phase2")
        bob_id = _user_id("bob_phase2")
        _seed_chat(chat_id, owner_id=bob_id)
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        # Refused and unchanged: Bob still owns and reads it, and
        # no audit row was written.
        assert _chat_owner(chat_id) == bob_id
        assert _claim_audit_rows(chat_id) == []
        assert bob_client.get(f"/api/chats/{chat_id}", headers=h_bob).status_code == 200
        assert client.get(f"/api/chats/{chat_id}", headers=h_alice).status_code == 404


# ------------------------------------------------------------ unauthenticated / missing

def test_unauthenticated_claim_rejected_and_chat_stays_legacy(client):
    chat_id = "0123456789ab"
    _seed_chat(chat_id)
    with client:
        _auth_headers(client, "alice_phase2")
        # No credentials at all: rejected before any row changes.
        r = client.post(f"/api/chats/{chat_id}/claim")
        assert r.status_code in (401, 403), r.text  # CSRF runs before auth
        assert _chat_owner(chat_id) is None
        assert _claim_audit_rows(chat_id) == []


def test_claim_missing_chat_returns_404(client):
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        r = client.post("/api/chats/1234567890ab/claim", headers=h_alice)
        assert r.status_code == 404, r.text


# ------------------------------------------------------------ the loop closes: generated media

def test_claiming_chat_unlocks_its_generated_media(client):
    chat_id = "234567890abc"
    media_id = "34567890abcd"
    message_id = "4567890abcde"
    _seed_chat(chat_id)
    _seed_blob(media_id)
    _seed_reference(message_id, chat_id, media_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        bob_client, h_bob = _second_client(client, "bob_phase2")
        alice_id = _user_id("alice_phase2")
        # The blob is referenced only by the ownerless chat, so its
        # own claim is refused 409 — the previous batch's proof —
        # and the legacy allowance still serves it to both accounts.
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 409, r.text
        attach = f"/api/chats/{chat_id}/messages/{message_id}/attachments/{media_id}"
        r = client.get(attach, headers=h_alice)
        assert r.status_code == 200 and r.content == PNG_BYTES
        r = bob_client.get(attach, headers=h_bob)
        assert r.status_code == 200 and r.content == PNG_BYTES
        # Alice claims the chat; the blob becomes claimable.
        r = client.post(f"/api/chats/{chat_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"chat_id": chat_id, "owner_id": alice_id, "legacy": True}
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"media_id": media_id, "owner_id": alice_id, "legacy": True}
        # And the blob's bytes now serve only to the claimer, via
        # her (now owned) chat; Bob's chat scope is gone too.
        r = client.get(attach, headers=h_alice)
        assert r.status_code == 200 and r.content == PNG_BYTES
        assert bob_client.get(attach, headers=h_bob).status_code == 404
        # Both claims are audited, once each.
        assert len(_claim_audit_rows(chat_id)) == 1
        from backend.security_guardrails import SecurityAudit
        from sqlalchemy import select

        async def _media_audit():
            async with AsyncSessionLocal() as db:
                rows = (await db.execute(select(SecurityAudit).where(
                    SecurityAudit.run_id == media_id,
                    SecurityAudit.action == "generated_media.claim"))).scalars().all()
                return rows

        assert len(asyncio.run(_media_audit())) == 1


# ------------------------------------------------------------ claim touches one chat only

def test_claim_leaves_other_legacy_chats_untouched(client):
    first_id = "567890abcdef"
    second_id = "67890abcdef1"
    _seed_chat(first_id)
    _seed_chat(second_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        bob_client, h_bob = _second_client(client, "bob_phase2")
        r = client.post(f"/api/chats/{first_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert _chat_owner(first_id) == _user_id("alice_phase2")
        # The second chat is still legacy: still ownerless, still
        # readable by Bob, and has no audit row.
        assert _chat_owner(second_id) is None
        assert _claim_audit_rows(second_id) == []
        assert bob_client.get(f"/api/chats/{second_id}", headers=h_bob).status_code == 200
        assert bob_client.get(f"/api/chats/{first_id}", headers=h_bob).status_code == 404
