"""Legacy migration Phase 5 — Enforcement (SG-0094 / SG-0147), the last phase.

Audit-first findings (see docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md
§Phase 5 for the full audit):

* Gate 1 — legacy original download/delete: ALREADY strict.
  ``GET /files/{id}/download`` and ``DELETE /files/{id}`` both require
  ``owner_id == user.id``, so a legacy (ownerless) row returns 404 for
  every account, and no other route serves UploadedFile original bytes
  (the only other FileResponse sites are media, code-agent artifacts
  and security-run downloads). "Tighten" here means: keep the
  legacy-allowance (list/preview via ``visible_to``) from ever
  extending to original bytes — locked in by the two-account tests
  below, no code change.
* Gate 2 — ``GET /system/backup``: exported the whole DB + ``uploads/``
  to ANY authenticated user, bypassing per-file checks. Decision
  (recorded explicitly): admin-only is unimplementable — no admin
  role exists in Sangam — and an owner-scoped export is not feasible
  in a narrow slice (a whole-DB zip with correct per-row filtering
  across every table plus uploads/media/blobs is a large, leak-prone
  change). Following the Phase 3/4 precedent (operations touching
  other accounts' data have no HTTP endpoint), the endpoint is
  REMOVED; backup stays available as the operator CLI
  (``python -m cli backup``, same zip format, already covered by
  tests/test_phase5_ecosystem.py). Restore was already CLI-only.
* Gate 3 — media serving: ``load_media_attachment`` and
  ``media_file_response`` defaulted to ``require_owner=False``, so
  the unscoped ``GET /media/{id}`` served legacy sidecars to any
  authenticated account that knew a 12-hex id. The defaults are now
  ``require_owner=True`` (an ownerless sidecar serves to no one
  under the default; an owned one only to its owner). The
  legacy-allowance lives ONLY in explicit ``require_owner=False``
  opt-ins at already-scoped call sites: the chat attachment route
  (caller must see the referencing message), ``resolve_media_json``
  / ``media_content_parts`` (media on a message in a chat the caller
  can read), and a media job's own audio transcription (the job
  belongs to the caller). The frontend renders message media
  through the chat attachment route, so legacy images/audio in old
  messages keep rendering.

Tests below prove, with two accounts: legacy originals stay
un-downloadable/un-deletable by everyone while staying
listable/previewable; the backup endpoint is gone (404, not an
auth-gated 403); legacy media is closed on the bare URL but open
through a referencing message; owned/claimed media is unchanged
(owner-only on the bare URL); and the resolve/media-parts
allowance still admits legacy rows while refusing another
account's owned rows. Nothing is deleted, quarantined or
re-owned here; the Phase 1 follow-up (owner delete leaving a
dangling notebook NotebookSource) is untouched.

SAFETY: same pattern as the Phase 2 claim tests — per-test
tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1 before
backend imports. No public internet.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import secrets
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.media_routes  # noqa: E402,F401 — registers media routes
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

PNG_BYTES = b"\x89PNG\r\n\x1a\nLEGACY-MEDIA-BYTES"
FILE_BYTES = b"LEGACY-ORIGINAL-BYTES"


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
    (tmp_path / "uploads" / "media").mkdir(parents=True, exist_ok=True)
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
    the same app — the Phase 2 precedent: registration only creates
    the first account, so seed the user directly in the DB, then
    log in."""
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


def _seed_file(file_id, filename, owner_id=None, tmp_path=None):
    """Legacy (ownerless unless told otherwise) UploadedFile row
    with real original bytes under ``<id>_<filename>``."""
    from backend.models import UploadedFile

    stored = tmp_path / "uploads" / f"{file_id}_{filename}"
    stored.write_bytes(FILE_BYTES)

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id, filename=filename,
                                stored_path=str(stored), extension="txt",
                                size_bytes=len(FILE_BYTES), extracted_text="LEGACY TEXT"))
            await db.commit()

    asyncio.run(_run())


def _file_exists(file_id):
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(UploadedFile.id).where(UploadedFile.id == file_id)) is not None

    return asyncio.run(_run())


def _seed_sidecar(media_id, filename, owner_id=None, tmp_path=None):
    """Legacy (ownerless unless told otherwise) media sidecar with
    real PNG bytes, mirroring the Phase 2 media test."""
    media_dir = tmp_path / "uploads" / "media"
    data = {
        "id": media_id,
        "kind": "image",
        "filename": filename,
        "mime_type": "image/png",
        "size_bytes": len(PNG_BYTES),
        "url": f"/api/media/{media_id}",
        "created_at": "2026-01-02T03:04:05Z",
    }
    if owner_id is not None:
        data["owner_id"] = owner_id
    (media_dir / f"{media_id}.json").write_text(json.dumps(data), encoding="utf-8")
    (media_dir / f"{media_id}.png").write_bytes(PNG_BYTES)


def _seed_chat_with_media(chat_id, message_id, media_id, tmp_path=None):
    """Ownerless (legacy) chat + one user message whose media_json
    references the given sidecar media id."""
    from backend.models import Chat, Message

    media_item = {
        "id": media_id, "kind": "image", "filename": "legacy.png",
        "mime_type": "image/png", "size_bytes": len(PNG_BYTES),
        "url": f"/api/media/{media_id}",
        "created_at": "2026-01-02T03:04:05Z",
    }

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title="legacy chat"))
            db.add(Message(id=message_id, chat_id=chat_id, role="user",
                           content="see this", media_json=json.dumps([media_item])))
            await db.commit()

    asyncio.run(_run())


# ------------------------------------------------------------ gate 1: legacy originals

def test_legacy_original_download_delete_refused_but_previewable(client, tmp_path):
    file_id = "a1b2c3d4e5f6"
    _seed_file(file_id, "legacy.txt", tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase5")
        bob_client, h_bob = _second_client(client, "bob_phase5")
        # Download: 404 for both accounts (legacy has no owner).
        assert client.get(f"/api/files/{file_id}/download", headers=h_alice).status_code == 404
        assert bob_client.get(f"/api/files/{file_id}/download", headers=h_bob).status_code == 404
        # Delete: 404 for both accounts; the row survives.
        assert client.delete(f"/api/files/{file_id}", headers=h_alice).status_code == 404
        assert bob_client.delete(f"/api/files/{file_id}", headers=h_bob).status_code == 404
        assert _file_exists(file_id)
        # Legacy-allowance: the row stays listable and previewable
        # by both accounts — only original bytes are refused.
        for headers in (h_alice, h_bob):
            used = bob_client if headers is h_bob else client
            r = used.get(f"/api/files/{file_id}/preview", headers=headers)
            assert r.status_code == 200, r.text
            assert r.json()["preview"] == "LEGACY TEXT"
            r = used.get("/api/files", headers=headers)
            assert r.status_code == 200, r.text
            assert any(f["id"] == file_id for f in r.json()["files"])


def test_owned_original_download_delete_owner_only(client, tmp_path):
    file_id = "b2c3d4e5f6a7"
    with client:
        h_alice = _auth_headers(client, "alice_phase5_owned")
        bob_client, h_bob = _second_client(client, "bob_phase5_owned")
        alice_id = _user_id("alice_phase5_owned")
        _seed_file(file_id, "owned.txt", owner_id=alice_id, tmp_path=tmp_path)
        # Download: exact bytes for the owner, 404 for the other account.
        r = client.get(f"/api/files/{file_id}/download", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.content == FILE_BYTES
        assert bob_client.get(f"/api/files/{file_id}/download", headers=h_bob).status_code == 404
        # Delete: refused for the other account (row survives),
        # then succeeds for the owner.
        assert bob_client.delete(f"/api/files/{file_id}", headers=h_bob).status_code == 404
        assert _file_exists(file_id)
        assert client.delete(f"/api/files/{file_id}", headers=h_alice).status_code == 204
        assert not _file_exists(file_id)


# ------------------------------------------------------------ gate 2: backup endpoint removed

def test_system_backup_endpoint_removed(client):
    with client:
        h_alice = _auth_headers(client, "alice_phase5_backup")
        # Authenticated: 404 — the route no longer exists (not an
        # auth-gated 403, and not a 200 zip for any account).
        assert client.get("/api/system/backup", headers=h_alice).status_code == 404
        # Unauthenticated: also 404, not 401 — there is no route
        # left to authenticate against.
        assert client.get("/api/system/backup").status_code == 404
        # The live app has no backup route at all; backup is the
        # operator CLI (python -m cli backup).
        paths = {getattr(route, "path", "") for route in client.app.routes}
        assert not any("system/backup" in path for path in paths)


# ------------------------------------------------------------ gate 3: media defaults

def test_legacy_media_bare_url_closed_but_chat_scoped_open(client, tmp_path):
    media_id = "c3d4e5f6a7b8"
    chat_id = "d4e5f6a7b8c9"
    message_id = "e5f6a7b8c9d0"
    _seed_sidecar(media_id, "legacy.png", tmp_path=tmp_path)
    _seed_chat_with_media(chat_id, message_id, media_id, tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase5_media")
        bob_client, h_bob = _second_client(client, "bob_phase5_media")
        # Bare URL: closed for both accounts — legacy media is no
        # longer served to anyone who merely knows the id.
        assert client.get(f"/api/media/{media_id}", headers=h_alice).status_code == 404
        assert bob_client.get(f"/api/media/{media_id}", headers=h_bob).status_code == 404
        # Chat attachment route: open through the referencing
        # message (exact bytes). The chat is legacy, hence visible
        # to both accounts — that is the preserved allowance.
        scoped = f"/api/chats/{chat_id}/messages/{message_id}/attachments/{media_id}"
        for used, headers in ((client, h_alice), (bob_client, h_bob)):
            r = used.get(scoped, headers=headers)
            assert r.status_code == 200, r.text
            assert r.content == PNG_BYTES
        # The same media is NOT served through a message that does
        # not reference it (chat scope is the gate, not the id).
        _seed_chat_with_media("f6a7b8c9d0e1", "a7b8c9d0e1f2", "a1b2c3d4e5f6", tmp_path=tmp_path)
        other = "/api/chats/f6a7b8c9d0e1/messages/a7b8c9d0e1f2/attachments/" + media_id
        assert client.get(other, headers=h_alice).status_code == 404


def test_owned_media_bare_url_owner_only(client, tmp_path):
    media_id = "d4e5f6a7b8c9"
    with client:
        h_alice = _auth_headers(client, "alice_phase5_owned_media")
        bob_client, h_bob = _second_client(client, "bob_phase5_owned_media")
        alice_id = _user_id("alice_phase5_owned_media")
        _seed_sidecar(media_id, "owned.png", owner_id=alice_id, tmp_path=tmp_path)
        r = client.get(f"/api/media/{media_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.content == PNG_BYTES
        assert bob_client.get(f"/api/media/{media_id}", headers=h_bob).status_code == 404


def test_claimed_media_bare_url_claimant_only(client, tmp_path):
    media_id = "e5f6a7b8c9d0"
    _seed_sidecar(media_id, "legacy.png", tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase5_claimed")
        bob_client, h_bob = _second_client(client, "bob_phase5_claimed")
        # Before the claim the bare URL is closed for everyone.
        assert client.get(f"/api/media/{media_id}", headers=h_alice).status_code == 404
        r = client.post(f"/api/media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["owner_id"] == _user_id("alice_phase5_claimed")
        # After the claim the Phase 2 semantics hold unchanged
        # under the new default: claimant only.
        r = client.get(f"/api/media/{media_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.content == PNG_BYTES
        assert bob_client.get(f"/api/media/{media_id}", headers=h_bob).status_code == 404


def test_resolve_media_json_legacy_allowance(client, tmp_path):
    from backend.api_routes.media_routes import resolve_media_json

    legacy_id = "f6a7b8c9d0e1"
    _seed_sidecar(legacy_id, "legacy.png", tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase5_resolve")
        bob_client, h_bob = _second_client(client, "bob_phase5_resolve")
        bob_id = _user_id("bob_phase5_resolve")
        alice_id = _user_id("alice_phase5_resolve")
        owned_id = "a7b8c9d0e1f2"
        _seed_sidecar(owned_id, "bobs.png", owner_id=bob_id, tmp_path=tmp_path)
        # Legacy media still resolves for an attach (allowance);
        # another account's owned media resolves to nothing.
        resolved = resolve_media_json([legacy_id], user_id=alice_id)
        assert resolved is not None
        assert [item["id"] for item in json.loads(resolved)] == [legacy_id]
        assert resolve_media_json([owned_id], user_id=alice_id) is None
        assert resolve_media_json([owned_id], user_id=bob_id) is not None


def test_media_content_parts_legacy_allowance(client, tmp_path):
    from backend.api_routes.media_routes import media_content_parts

    legacy_id = "b8c9d0e1f2a3"
    _seed_sidecar(legacy_id, "legacy.png", tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase5_parts")
        bob_client, h_bob = _second_client(client, "bob_phase5_parts")
        bob_id = _user_id("bob_phase5_parts")
        alice_id = _user_id("alice_phase5_parts")
        owned_id = "c9d0e1f2a3b4"
        _seed_sidecar(owned_id, "bobs.png", owner_id=bob_id, tmp_path=tmp_path)

        def _media_json(media_id):
            return json.dumps([{
                "id": media_id, "kind": "image", "filename": "x.png",
                "mime_type": "image/png", "size_bytes": len(PNG_BYTES),
                "url": f"/api/media/{media_id}",
                "created_at": "2026-01-02T03:04:05Z",
            }])

        # A legacy image from a readable message still builds
        # vision parts for the caller (allowance); another
        # account's owned image builds nothing.
        parts = media_content_parts(_media_json(legacy_id), "look", user_id=alice_id)
        assert parts is not None
        assert parts[1]["type"] == "image_url"
        assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
        assert media_content_parts(_media_json(owned_id), "look", user_id=alice_id) is None
        assert media_content_parts(_media_json(owned_id), "look", user_id=bob_id) is not None
