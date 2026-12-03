"""Legacy migration Phase 2, first category (SG-0094 / SG-0147):
claim endpoint for Uploaded files.

``POST /files/{id}/claim`` mirrors the Design claim
(``POST /designs/{project_id}/claim``):

* an ownerless (legacy) row can be claimed by an authenticated
  account and then becomes visible/previewable/downloadable/
  deletable by that account only — via the existing ``visible_to``
  and owner checks, which this batch does not touch;
* a row owned by another account is refused (403) and unchanged;
* an already-claimed row cannot be re-claimed by someone else
  (403), and a re-claim by the current owner is a 200 no-op that
  writes no second audit row;
* an unauthenticated claim is rejected and the row stays ownerless;
* claiming is recorded in the audit log (a ``security_audit`` row,
  action ``file.claim``) as well as on the row itself, never silent.

Legacy rows are seeded directly in the DB (no creation path in
this batch touches them). The bytes-backed row uses a real file in
a tmp upload dir so the download gate can be proven end to end;
the ``stored_path=""`` row proves the Phase 1 placeholder shape
can be claimed and deleted by the claimer even though it has no
original bytes to download.

SAFETY: same pattern as test_legacy_phase1_url_ingest_ownership.py
— per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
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


def _seed_legacy_file(file_id, filename, owner_id=None, with_bytes=False, tmp_path=None):
    """Insert a legacy (ownerless unless told otherwise) UploadedFile
    row directly. With bytes, writes the real file into the tmp
    upload dir under the ``<id>_<filename>`` name the download gate
    requires; without, the row is a ``stored_path=""`` placeholder."""
    from backend.models import UploadedFile

    if with_bytes:
        assert tmp_path is not None
        stored = tmp_path / "uploads" / f"{file_id}_{filename}"
        stored.write_bytes(b"LEGACY-ORIGINAL-BYTES")
        stored_path = str(stored)
        size = len(b"LEGACY-ORIGINAL-BYTES")
    else:
        stored_path = ""
        size = 0

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id, filename=filename,
                                stored_path=stored_path, extension="txt",
                                size_bytes=size, extracted_text="LEGACY TEXT"))
            await db.commit()

    asyncio.run(_run())


def _file_owner(file_id):
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(UploadedFile.owner_id).where(UploadedFile.id == file_id))

    return asyncio.run(_run())


def _file_exists(file_id):
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(UploadedFile.id).where(UploadedFile.id == file_id)) is not None

    return asyncio.run(_run())


def _claim_audit_rows(file_id):
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit).where(
                SecurityAudit.run_id == file_id,
                SecurityAudit.action == "file.claim"))).scalars().all()
            return [(row.user_id, row.summary) for row in rows]

    return asyncio.run(_run())


def _listed_ids(client, headers):
    r = client.get("/api/files", headers=headers)
    assert r.status_code == 200, r.text
    return {row["id"]: row for row in r.json()["files"]}


# ------------------------------------------------------------ claim a legacy row with bytes

def test_legacy_row_with_bytes_claimed_by_first_account(client, tmp_path):
    file_id = "a1b2c3d4e5f6"
    _seed_legacy_file(file_id, "legacy.txt", with_bytes=True, tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        bob_client, h_bob = _second_client(client, "bob_phase2")
        alice_id = _user_id("alice_phase2")
        # Before the claim the legacy row is readable by everyone
        # (preview + list) but downloadable by no one.
        assert client.get(f"/api/files/{file_id}/preview", headers=h_alice).status_code == 200
        assert bob_client.get(f"/api/files/{file_id}/preview", headers=h_bob).status_code == 200
        assert client.get(f"/api/files/{file_id}/download", headers=h_alice).status_code == 404
        assert bob_client.get(f"/api/files/{file_id}/download", headers=h_bob).status_code == 404
        assert file_id in _listed_ids(client, h_alice)
        assert file_id in _listed_ids(bob_client, h_bob)
        # Alice claims it: 200, legacy True, owner recorded.
        r = client.post(f"/api/files/{file_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"file_id": file_id, "owner_id": alice_id, "legacy": True}
        assert _file_owner(file_id) == alice_id
        # The claim is recorded in the audit log, never silent.
        audit = _claim_audit_rows(file_id)
        assert len(audit) == 1
        assert audit[0][0] == alice_id
        assert "legacy" in audit[0][1]
        # After the claim only Alice can preview, download (exact
        # bytes) and delete; Bob gets 404 everywhere and the row
        # leaves his list, while Alice's list marks it deletable.
        r = client.get(f"/api/files/{file_id}/preview", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["original_download_available"] is True
        assert bob_client.get(f"/api/files/{file_id}/preview", headers=h_bob).status_code == 404
        r = client.get(f"/api/files/{file_id}/download", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.content == b"LEGACY-ORIGINAL-BYTES"
        assert bob_client.get(f"/api/files/{file_id}/download", headers=h_bob).status_code == 404
        assert _listed_ids(client, h_alice)[file_id]["can_delete"] is True
        assert file_id not in _listed_ids(bob_client, h_bob)
        # Bob cannot re-claim it; the owner and the audit log are
        # unchanged by the refusal.
        r = bob_client.post(f"/api/files/{file_id}/claim", headers=h_bob)
        assert r.status_code == 403, r.text
        assert _file_owner(file_id) == alice_id
        assert len(_claim_audit_rows(file_id)) == 1
        # Alice re-claiming her own row is a 200 no-op that writes
        # no second audit row.
        r = client.post(f"/api/files/{file_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"file_id": file_id, "owner_id": alice_id, "legacy": False}
        assert len(_claim_audit_rows(file_id)) == 1
        # And the claimer can delete the row she claimed.
        assert client.delete(f"/api/files/{file_id}", headers=h_alice).status_code == 204
        assert _file_exists(file_id) is False


# ------------------------------------------------------------ claim a stored_path="" placeholder

def test_legacy_placeholder_row_claimed_and_deleted_by_claimer(client, tmp_path):
    file_id = "b2c3d4e5f6a7"
    _seed_legacy_file(file_id, "legacy-page.txt")
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        bob_client, h_bob = _second_client(client, "bob_phase2")
        alice_id = _user_id("alice_phase2")
        r = client.post(f"/api/files/{file_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"file_id": file_id, "owner_id": alice_id, "legacy": True}
        assert _file_owner(file_id) == alice_id
        assert len(_claim_audit_rows(file_id)) == 1
        # Preview is the claimer's only; there are no original bytes
        # to download even for the owner.
        assert client.get(f"/api/files/{file_id}/preview", headers=h_alice).status_code == 200
        assert bob_client.get(f"/api/files/{file_id}/preview", headers=h_bob).status_code == 404
        assert client.get(f"/api/files/{file_id}/download", headers=h_alice).status_code == 404
        assert bob_client.delete(f"/api/files/{file_id}", headers=h_bob).status_code == 404
        assert _file_exists(file_id) is True
        # Owner delete of a stored_path="" row succeeds (no unlink).
        assert client.delete(f"/api/files/{file_id}", headers=h_alice).status_code == 204
        assert _file_exists(file_id) is False


# ------------------------------------------------------------ owned by someone else

def test_row_owned_by_another_account_cannot_be_claimed(client, tmp_path):
    file_id = "c3d4e5f6a7b8"
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        bob_client, h_bob = _second_client(client, "bob_phase2")
        bob_id = _user_id("bob_phase2")
        _seed_legacy_file(file_id, "bobs.txt", owner_id=bob_id,
                          with_bytes=True, tmp_path=tmp_path)
        r = client.post(f"/api/files/{file_id}/claim", headers=h_alice)
        assert r.status_code == 403, r.text
        # Refused and unchanged: Bob still owns it, still reads and
        # downloads it, and no audit row was written.
        assert _file_owner(file_id) == bob_id
        assert _claim_audit_rows(file_id) == []
        assert bob_client.get(f"/api/files/{file_id}/preview", headers=h_bob).status_code == 200
        r = bob_client.get(f"/api/files/{file_id}/download", headers=h_bob)
        assert r.status_code == 200 and r.content == b"LEGACY-ORIGINAL-BYTES"
        assert client.get(f"/api/files/{file_id}/preview", headers=h_alice).status_code == 404


# ------------------------------------------------------------ unauthenticated / missing

def test_unauthenticated_claim_rejected_and_row_stays_legacy(client, tmp_path):
    file_id = "d4e5f6a7b8c9"
    _seed_legacy_file(file_id, "legacy.txt", with_bytes=True, tmp_path=tmp_path)
    with client:
        _auth_headers(client, "alice_phase2")
        # No credentials at all: rejected before any row changes.
        r = client.post(f"/api/files/{file_id}/claim")
        assert r.status_code in (401, 403), r.text  # CSRF runs before auth
        assert _file_owner(file_id) is None
        assert _claim_audit_rows(file_id) == []


def test_claim_missing_file_returns_404(client):
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        r = client.post("/api/files/0123456789ab/claim", headers=h_alice)
        assert r.status_code == 404, r.text


# ------------------------------------------------------------ claim touches one row only

def test_claim_leaves_other_legacy_rows_untouched(client, tmp_path):
    first_id = "e5f6a7b8c9d0"
    second_id = "f6a7b8c9d0e1"
    _seed_legacy_file(first_id, "first.txt", with_bytes=True, tmp_path=tmp_path)
    _seed_legacy_file(second_id, "second.txt", with_bytes=True, tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase2")
        bob_client, h_bob = _second_client(client, "bob_phase2")
        r = client.post(f"/api/files/{first_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert _file_owner(first_id) == _user_id("alice_phase2")
        # The second row is still legacy: still ownerless, still
        # readable by Bob, and has no audit row.
        assert _file_owner(second_id) is None
        assert _claim_audit_rows(second_id) == []
        assert bob_client.get(f"/api/files/{second_id}/preview", headers=h_bob).status_code == 200
        assert bob_client.get(f"/api/files/{first_id}/preview", headers=h_bob).status_code == 404
