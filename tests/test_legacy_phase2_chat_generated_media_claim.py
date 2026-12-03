"""Legacy migration Phase 2, third category (SG-0094 / SG-0147):
claim endpoint for chat-generated media.

``POST /api/chat-generated-media/{media_id}/claim`` mirrors the
UploadedFile and media-sidecar claims, adapted to what a
generated blob actually is — a ``chat_generated_media`` row
(binary bytes, no owner column, no timestamp) attributable
only via ``chat_media_references`` -> ``Message`` -> ``Chat``
(see ``backend/generated_media_ownership.py`` for the audit
findings and the exact claim rule):

* a blob referenced only by chats effectively owned by the
  claimer (``Chat.owner_id``, else the owning user of the
  chat's project) can be claimed and then serves its exact
  bytes only to the claimer — via chat scope plus the
  ownership check in the attachment route;
* a blob referenced by another account's chat is refused
  (403) and unchanged; a multi-owner blob (referenced by
  chats of different owners) stays legacy (403 for either
  claimer);
* a blob with no referencing chats is unclaimable (409) — no
  provenance; prunable only, never claimable;
* a blob referenced only by an ownerless (legacy) chat is
  unclaimable (409) — the caller does not own that chat; the
  blob becomes claimable only after the chat itself is
  claimed (Phase 2, next category);
* an already-claimed blob cannot be re-claimed by someone
  else (403), and a re-claim by the current owner is a 200
  no-op that writes no second audit row;
* an unauthenticated claim is rejected and the blob stays
  unclaimed; a missing blob returns 404;
* claiming is recorded in the audit log (a ``security_audit``
  row, action ``generated_media.claim``) as well as in the
  ``chat_generated_media_ownership`` table, never silent —
  the blob row itself has no owner column and its bytes are
  never altered;
* the serve check is proven directly: a reference added from
  another account's chat *after* the claim does not let that
  account serve the claimed bytes.

Blobs, chats, messages and references are seeded directly in
the DB (no generation path in this batch touches them).

SAFETY: same pattern as test_legacy_phase2_media_sidecars_claim.py —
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
    the same app — the test_design_ownership.py / Phase 2 files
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


def _seed_blob(media_id, content=PNG_BYTES):
    """Insert a chat-generated media blob row directly."""
    from backend.models import ChatGeneratedMedia

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(ChatGeneratedMedia(
                id=media_id, kind="image", filename="generated.png",
                mime_type="image/png", content=content))
            await db.commit()

    asyncio.run(_run())


def _seed_chat(chat_id, owner_id=None, project_id=None):
    from backend.models import Chat

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title="seed chat",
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


def _seed_reference(message_id, chat_id, media_id):
    """Insert an assistant message in ``chat_id`` referencing ``media_id``.

    Two commits, not one: adding a new ``Message`` and its
    ``ChatMediaReference`` in the same flush emits the reference
    INSERT first and trips the FK (the UoW orders the composite-PK
    reference ahead of the message with these models — reproduced
    on a sync engine too). Production adds references only after
    the message row exists (``chat_stream_routes``), so the split
    mirrors the real creation order.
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


def _ownership_row(media_id):
    from backend.models import ChatGeneratedMediaOwnership

    async def _run():
        async with AsyncSessionLocal() as db:
            row = await db.get(ChatGeneratedMediaOwnership, media_id)
            return row.owner_id if row is not None else None

    return asyncio.run(_run())


def _claim_audit_rows(media_id):
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit).where(
                SecurityAudit.run_id == media_id,
                SecurityAudit.action == "generated_media.claim"))).scalars().all()
            return [(row.user_id, row.summary) for row in rows]

    return asyncio.run(_run())


def _attachment_url(chat_id, message_id, media_id):
    return f"/api/chats/{chat_id}/messages/{message_id}/attachments/{media_id}"


# ------------------------------------------------------------ claim a blob referenced only by the claimer's chat

def test_blob_referenced_only_by_claimers_chat_claimed(client):
    media_id = "a1b2c3d4e5f6"
    chat_id = "a1b2c3d4e5a1"
    message_id = "a1b2c3d4e5b1"
    _seed_blob(media_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        bob_client, h_bob = _second_client(client, "bob_phase2_gen")
        alice_id = _user_id("alice_phase2_gen")
        _seed_chat(chat_id, owner_id=alice_id)
        _seed_reference(message_id, chat_id, media_id)
        # Before the claim the legacy blob serves through the
        # referencing chat to whoever can see that chat (Alice
        # only — the chat is hers); Bob gets 404 everywhere.
        r = client.get(_attachment_url(chat_id, message_id, media_id), headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.content == PNG_BYTES
        assert bob_client.get(
            _attachment_url(chat_id, message_id, media_id), headers=h_bob).status_code == 404
        # Alice claims it: 200, legacy True, owner recorded in
        # the ownership table; the blob row itself is untouched.
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"media_id": media_id, "owner_id": alice_id, "legacy": True}
        assert _ownership_row(media_id) == alice_id
        # The claim is recorded in the audit log, never silent.
        audit = _claim_audit_rows(media_id)
        assert len(audit) == 1
        assert audit[0][0] == alice_id
        assert "legacy" in audit[0][1]
        # After the claim Alice still serves the exact bytes and
        # Bob still gets 404 — now on the attachment route and
        # on re-claim.
        r = client.get(_attachment_url(chat_id, message_id, media_id), headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.content == PNG_BYTES
        assert bob_client.get(
            _attachment_url(chat_id, message_id, media_id), headers=h_bob).status_code == 404
        r = bob_client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_bob)
        assert r.status_code == 403, r.text
        assert _ownership_row(media_id) == alice_id
        assert len(_claim_audit_rows(media_id)) == 1
        # Alice re-claiming her own blob is a 200 no-op that
        # writes no second audit row.
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"media_id": media_id, "owner_id": alice_id, "legacy": False}
        assert len(_claim_audit_rows(media_id)) == 1


# ------------------------------------------------------------ referenced by another account's chat

def test_blob_referenced_by_other_account_chat_refused(client):
    media_id = "b2c3d4e5f6a7"
    chat_id = "b2c3d4e5f6b1"
    message_id = "b2c3d4e5f6c1"
    _seed_blob(media_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        bob_client, h_bob = _second_client(client, "bob_phase2_gen")
        bob_id = _user_id("bob_phase2_gen")
        _seed_chat(chat_id, owner_id=bob_id)
        _seed_reference(message_id, chat_id, media_id)
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 403, r.text
        # Refused and unchanged: no ownership row, no audit row,
        # and Bob can still serve the blob through his chat.
        assert _ownership_row(media_id) is None
        assert _claim_audit_rows(media_id) == []
        r = bob_client.get(_attachment_url(chat_id, message_id, media_id), headers=h_bob)
        assert r.status_code == 200 and r.content == PNG_BYTES
        # The rightful owner can still claim it.
        r = bob_client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_bob)
        assert r.status_code == 200, r.text
        assert r.json()["owner_id"] == bob_id


# ------------------------------------------------------------ multi-owner blob stays legacy

def test_multi_owner_blob_stays_legacy(client):
    media_id = "c3d4e5f6a7b8"
    alice_chat = "c3d4e5f6a7c1"
    alice_msg = "c3d4e5f6a7d1"
    bob_chat = "c3d4e5f6a7e1"
    bob_msg = "c3d4e5f6a7f1"
    _seed_blob(media_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        bob_client, h_bob = _second_client(client, "bob_phase2_gen")
        alice_id = _user_id("alice_phase2_gen")
        bob_id = _user_id("bob_phase2_gen")
        _seed_chat(alice_chat, owner_id=alice_id)
        _seed_reference(alice_msg, alice_chat, media_id)
        _seed_chat(bob_chat, owner_id=bob_id)
        _seed_reference(bob_msg, bob_chat, media_id)
        # Neither account owns every referencing chat, so
        # neither can claim it; it stays legacy for both.
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 403, r.text
        r = bob_client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_bob)
        assert r.status_code == 403, r.text
        assert _ownership_row(media_id) is None
        assert _claim_audit_rows(media_id) == []
        # Both can still serve it through their own chats.
        assert client.get(
            _attachment_url(alice_chat, alice_msg, media_id), headers=h_alice).status_code == 200
        assert bob_client.get(
            _attachment_url(bob_chat, bob_msg, media_id), headers=h_bob).status_code == 200


# ------------------------------------------------------------ unreferenced blob is unclaimable

def test_unreferenced_blob_returns_409(client):
    media_id = "d4e5f6a7b8c9"
    _seed_blob(media_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 409, r.text
        # Nothing recorded, and the blob row itself survives
        # untouched (pruning is a separate, explicit path).
        assert _ownership_row(media_id) is None
        assert _claim_audit_rows(media_id) == []


# ------------------------------------------------------------ referenced only by an ownerless chat

def test_blob_referenced_only_by_ownerless_chat_returns_409(client):
    media_id = "e5f6a7b8c9d0"
    chat_id = "e5f6a7b8c9e1"
    message_id = "e5f6a7b8c9f1"
    _seed_blob(media_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        bob_client, h_bob = _second_client(client, "bob_phase2_gen")
        _seed_chat(chat_id)  # ownerless legacy chat, no project
        _seed_reference(message_id, chat_id, media_id)
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 409, r.text
        assert _ownership_row(media_id) is None
        assert _claim_audit_rows(media_id) == []
        # The legacy allowance is preserved: the blob still
        # serves through the ownerless chat to any account.
        assert client.get(
            _attachment_url(chat_id, message_id, media_id), headers=h_alice).status_code == 200
        assert bob_client.get(
            _attachment_url(chat_id, message_id, media_id), headers=h_bob).status_code == 200


# ------------------------------------------------------------ project chats: effective owner is the project owner

def test_blob_referenced_by_project_chats(client):
    alice_media = "f6a7b8c9d0e1"
    bob_media = "a7b8c9d0e1f2"
    alice_chat = "a7b8c9d0e1a1"
    alice_msg = "a7b8c9d0e1b1"
    bob_chat = "a7b8c9d0e1c1"
    bob_msg = "a7b8c9d0e1d1"
    alice_project = "a7b8c9d0e1e1"
    bob_project = "a7b8c9d0e1f1"
    _seed_blob(alice_media)
    _seed_blob(bob_media)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        bob_client, h_bob = _second_client(client, "bob_phase2_gen")
        alice_id = _user_id("alice_phase2_gen")
        bob_id = _user_id("bob_phase2_gen")
        # Chats with no direct owner, inside a project: the
        # project owner is the effective owner.
        _seed_project(alice_project, alice_id)
        _seed_chat(alice_chat, project_id=alice_project)
        _seed_reference(alice_msg, alice_chat, alice_media)
        _seed_project(bob_project, bob_id)
        _seed_chat(bob_chat, project_id=bob_project)
        _seed_reference(bob_msg, bob_chat, bob_media)
        r = client.post(f"/api/chat-generated-media/{alice_media}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"media_id": alice_media, "owner_id": alice_id, "legacy": True}
        # Alice does not own Bob's project chat, so his blob is
        # refused to her — and claimable by him.
        r = client.post(f"/api/chat-generated-media/{bob_media}/claim", headers=h_alice)
        assert r.status_code == 403, r.text
        assert _ownership_row(bob_media) is None
        r = bob_client.post(f"/api/chat-generated-media/{bob_media}/claim", headers=h_bob)
        assert r.status_code == 200, r.text


# ------------------------------------------------------------ unauthenticated / missing

def test_unauthenticated_claim_rejected_and_blob_stays_unclaimed(client):
    media_id = "b8c9d0e1f2a3"
    chat_id = "b8c9d0e1f2b1"
    message_id = "b8c9d0e1f2c1"
    _seed_blob(media_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        alice_id = _user_id("alice_phase2_gen")
        _seed_chat(chat_id, owner_id=alice_id)
        _seed_reference(message_id, chat_id, media_id)
        # No credentials at all: rejected before anything changes.
        r = client.post(f"/api/chat-generated-media/{media_id}/claim")
        assert r.status_code in (401, 403), r.text  # CSRF runs before auth
        assert _ownership_row(media_id) is None
        assert _claim_audit_rows(media_id) == []


def test_claim_missing_blob_returns_404(client):
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        r = client.post("/api/chat-generated-media/0123456789ab/claim", headers=h_alice)
        assert r.status_code == 404, r.text


# ------------------------------------------------------------ serve check: a later reference does not widen access

def test_claimed_blob_not_served_via_later_reference(client):
    media_id = "c9d0e1f2a3b4"
    alice_chat = "c9d0e1f2a3c1"
    alice_msg = "c9d0e1f2a3d1"
    bob_chat = "c9d0e1f2a3e1"
    bob_msg = "c9d0e1f2a3f1"
    _seed_blob(media_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        bob_client, h_bob = _second_client(client, "bob_phase2_gen")
        alice_id = _user_id("alice_phase2_gen")
        _seed_chat(alice_chat, owner_id=alice_id)
        _seed_reference(alice_msg, alice_chat, media_id)
        r = client.post(f"/api/chat-generated-media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        # A fork/copy later adds a reference from Bob's own
        # (ownerless) chat to the already-claimed blob. Bob can
        # see that chat, but the claimed bytes still do not
        # serve to him — while Alice keeps serving them.
        _seed_chat(bob_chat)  # ownerless, so Bob can see it
        _seed_reference(bob_msg, bob_chat, media_id)
        assert bob_client.get(
            _attachment_url(bob_chat, bob_msg, media_id), headers=h_bob).status_code == 404
        r = client.get(_attachment_url(alice_chat, alice_msg, media_id), headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.content == PNG_BYTES


# ------------------------------------------------------------ claim touches one blob only

def test_claim_leaves_other_legacy_blobs_untouched(client):
    first_id = "d0e1f2a3b4c5"
    second_id = "e1f2a3b4c5d6"
    first_chat = "d0e1f2a3b4d1"
    first_msg = "d0e1f2a3b4e1"
    second_chat = "e1f2a3b4c5e1"
    second_msg = "e1f2a3b4c5f1"
    _seed_blob(first_id)
    _seed_blob(second_id)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_gen")
        bob_client, h_bob = _second_client(client, "bob_phase2_gen")
        alice_id = _user_id("alice_phase2_gen")
        bob_id = _user_id("bob_phase2_gen")
        _seed_chat(first_chat, owner_id=alice_id)
        _seed_reference(first_msg, first_chat, first_id)
        _seed_chat(second_chat, owner_id=bob_id)
        _seed_reference(second_msg, second_chat, second_id)
        r = client.post(f"/api/chat-generated-media/{first_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert _ownership_row(first_id) == alice_id
        # The second blob is still legacy: still unclaimed,
        # still servable by Bob, and has no audit row.
        assert _ownership_row(second_id) is None
        assert _claim_audit_rows(second_id) == []
        r = bob_client.get(_attachment_url(second_chat, second_msg, second_id), headers=h_bob)
        assert r.status_code == 200 and r.content == PNG_BYTES
        assert bob_client.get(
            _attachment_url(first_chat, first_msg, first_id), headers=h_bob).status_code == 404
