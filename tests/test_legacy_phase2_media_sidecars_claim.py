"""Legacy migration Phase 2, second category (SG-0094 / SG-0147):
claim endpoint for media sidecars.

``POST /media/{id}/claim`` mirrors the UploadedFile claim
(``POST /files/{id}/claim``), adapted to what a sidecar actually
is — a JSON file ``<UPLOAD_DIR>/media/<id>.json`` holding one
media file's ``MediaAttachment`` metadata plus an optional
``owner_id`` key (see ``backend/media_ownership.py`` for the
audit findings):

* an ownerless (legacy) sidecar can be claimed by an
  authenticated account and then becomes servable
  (``GET /media/{id}``, exact bytes) by that account only — via
  the existing ``load_media_attachment`` owner check, which this
  batch does not touch; there is no media list or delete route,
  so a claim proves servability only;
* a sidecar owned by another account is refused (404) and
  unchanged;
* an already-claimed sidecar cannot be re-claimed by someone
  else (404), and a re-claim by the current owner is a 200
  no-op that writes no second audit row and does not rewrite
  the sidecar;
* an unauthenticated claim is rejected and the sidecar stays
  ownerless;
* claiming is recorded in the audit log (a ``security_audit``
  row, action ``media.claim``) as well as in the sidecar itself,
  never silent;
* a sidecar with no bytes is still claimable (the JSON write
  succeeds; serving then 404s for everyone, bytes missing) —
  the analogue of the ``stored_path=""`` UploadedFile
  placeholder — while bytes with no sidecar, and a malformed
  sidecar, have no claimable ownership record and return 404.

Legacy sidecars are seeded directly on disk (no creation path
in this batch touches them). The bytes-backed sidecar uses a
real PNG file in the tmp media dir so the serve gate can be
proven end to end.

SAFETY: same pattern as test_legacy_phase2_files_claim.py —
per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports. No public internet.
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


def _media_dir(tmp_path):
    return tmp_path / "uploads" / "media"


def _seed_sidecar(media_id, filename, *, owner_id=None, with_bytes=False,
                  tmp_path=None, raw_json=None):
    """Write a legacy (ownerless unless told otherwise) sidecar
    directly on disk. With bytes, writes the real media file
    under the ``<id>.<ext>`` name the serve gate requires;
    without, the sidecar describes bytes that do not exist.
    ``raw_json`` writes the sidecar bytes verbatim (malformed
    fixtures)."""
    media_dir = _media_dir(tmp_path)
    if raw_json is not None:
        (media_dir / f"{media_id}.json").write_bytes(raw_json)
        return
    data = {
        "id": media_id,
        "kind": "image",
        "filename": filename,
        "mime_type": "image/png",
        "size_bytes": len(PNG_BYTES) if with_bytes else 0,
        "url": f"/api/media/{media_id}",
        "created_at": "2026-01-02T03:04:05Z",
    }
    if owner_id is not None:
        data["owner_id"] = owner_id
    (media_dir / f"{media_id}.json").write_text(json.dumps(data), encoding="utf-8")
    if with_bytes:
        (media_dir / f"{media_id}.png").write_bytes(PNG_BYTES)


def _sidecar_json(media_id, tmp_path):
    path = _media_dir(tmp_path) / f"{media_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _claim_audit_rows(media_id):
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit).where(
                SecurityAudit.run_id == media_id,
                SecurityAudit.action == "media.claim"))).scalars().all()
            return [(row.user_id, row.summary) for row in rows]

    return asyncio.run(_run())


# ------------------------------------------------------------ claim a legacy sidecar with bytes

def test_legacy_sidecar_with_bytes_claimed_by_first_account(client, tmp_path):
    media_id = "a1b2c3d4e5f6"
    _seed_sidecar(media_id, "legacy.png", with_bytes=True, tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_media")
        bob_client, h_bob = _second_client(client, "bob_phase2_media")
        alice_id = _user_id("alice_phase2_media")
        bob_id = _user_id("bob_phase2_media")
        # Before the claim the legacy media is NOT servable on the
        # unscoped bare URL (Phase 5 enforcement: serving defaults
        # to owner-required, and a legacy sidecar has no owner) —
        # it stays reachable only through a referencing message
        # (chat attachment route) or by claiming it below.
        from backend.api_routes.media_routes import load_media_attachment

        assert client.get(f"/api/media/{media_id}", headers=h_alice).status_code == 404
        assert bob_client.get(f"/api/media/{media_id}", headers=h_bob).status_code == 404
        assert load_media_attachment(media_id, user_id=alice_id,
                                     require_owner=True) is None
        # Alice claims it: 200, legacy True, owner recorded in
        # the sidecar; every other field is untouched.
        r = client.post(f"/api/media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"media_id": media_id, "owner_id": alice_id, "legacy": True}
        sidecar = _sidecar_json(media_id, tmp_path)
        assert sidecar["owner_id"] == alice_id
        assert sidecar["filename"] == "legacy.png"
        assert sidecar["mime_type"] == "image/png"
        assert sidecar["size_bytes"] == len(PNG_BYTES)
        # The claim is recorded in the audit log, never silent.
        audit = _claim_audit_rows(media_id)
        assert len(audit) == 1
        assert audit[0][0] == alice_id
        assert "legacy" in audit[0][1]
        # After the claim only Alice can serve it (exact bytes);
        # Bob gets 404, and the sidecar is now loadable for
        # Alice under require_owner (chat attachment) but not Bob.
        r = client.get(f"/api/media/{media_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.content == PNG_BYTES
        assert bob_client.get(f"/api/media/{media_id}", headers=h_bob).status_code == 404
        assert load_media_attachment(media_id, user_id=alice_id,
                                     require_owner=True) is not None
        assert load_media_attachment(media_id, user_id=bob_id,
                                     require_owner=True) is None
        # Bob cannot re-claim it; the sidecar and the audit log
        # are unchanged by the refusal.
        r = bob_client.post(f"/api/media/{media_id}/claim", headers=h_bob)
        assert r.status_code == 404, r.text
        assert _sidecar_json(media_id, tmp_path)["owner_id"] == alice_id
        assert len(_claim_audit_rows(media_id)) == 1
        # Alice re-claiming her own sidecar is a 200 no-op that
        # writes no second audit row and does not rewrite the
        # sidecar.
        before = (_media_dir(tmp_path) / f"{media_id}.json").read_bytes()
        r = client.post(f"/api/media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"media_id": media_id, "owner_id": alice_id, "legacy": False}
        assert len(_claim_audit_rows(media_id)) == 1
        assert (_media_dir(tmp_path) / f"{media_id}.json").read_bytes() == before


# ------------------------------------------------------------ claim a sidecar with no bytes

def test_legacy_sidecar_without_bytes_claimed(client, tmp_path):
    media_id = "b2c3d4e5f6a7"
    _seed_sidecar(media_id, "gone.png", tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_media")
        bob_client, h_bob = _second_client(client, "bob_phase2_media")
        alice_id = _user_id("alice_phase2_media")
        r = client.post(f"/api/media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json() == {"media_id": media_id, "owner_id": alice_id, "legacy": True}
        assert _sidecar_json(media_id, tmp_path)["owner_id"] == alice_id
        assert len(_claim_audit_rows(media_id)) == 1
        # No bytes exist, so serving 404s for everyone — the
        # claim changes ownership, not servability of missing
        # bytes — and Bob still cannot claim it.
        assert client.get(f"/api/media/{media_id}", headers=h_alice).status_code == 404
        assert bob_client.get(f"/api/media/{media_id}", headers=h_bob).status_code == 404
        assert bob_client.post(f"/api/media/{media_id}/claim",
                               headers=h_bob).status_code == 404


# ------------------------------------------------------------ owned by someone else

def test_sidecar_owned_by_another_account_cannot_be_claimed(client, tmp_path):
    media_id = "c3d4e5f6a7b8"
    with client:
        h_alice = _auth_headers(client, "alice_phase2_media")
        bob_client, h_bob = _second_client(client, "bob_phase2_media")
        bob_id = _user_id("bob_phase2_media")
        _seed_sidecar(media_id, "bobs.png", owner_id=bob_id,
                      with_bytes=True, tmp_path=tmp_path)
        r = client.post(f"/api/media/{media_id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        # Refused and unchanged: Bob still owns it, still serves
        # it, and no audit row was written.
        assert _sidecar_json(media_id, tmp_path)["owner_id"] == bob_id
        assert _claim_audit_rows(media_id) == []
        r = bob_client.get(f"/api/media/{media_id}", headers=h_bob)
        assert r.status_code == 200 and r.content == PNG_BYTES
        assert client.get(f"/api/media/{media_id}", headers=h_alice).status_code == 404


# ------------------------------------------------------------ unauthenticated / missing / unclaimable

def test_unauthenticated_claim_rejected_and_sidecar_stays_legacy(client, tmp_path):
    media_id = "d4e5f6a7b8c9"
    _seed_sidecar(media_id, "legacy.png", with_bytes=True, tmp_path=tmp_path)
    with client:
        _auth_headers(client, "alice_phase2_media")
        # No credentials at all: rejected before any sidecar changes.
        r = client.post(f"/api/media/{media_id}/claim")
        assert r.status_code in (401, 403), r.text  # CSRF runs before auth
        assert "owner_id" not in _sidecar_json(media_id, tmp_path)
        assert _claim_audit_rows(media_id) == []


def test_claim_missing_media_returns_404(client):
    with client:
        h_alice = _auth_headers(client, "alice_phase2_media")
        r = client.post("/api/media/0123456789ab/claim", headers=h_alice)
        assert r.status_code == 404, r.text


def test_claim_bytes_without_sidecar_and_malformed_sidecar_return_404(client, tmp_path):
    no_sidecar_id = "e5f6a7b8c9d0"
    malformed_id = "f6a7b8c9d0e1"
    (_media_dir(tmp_path) / f"{no_sidecar_id}.png").write_bytes(PNG_BYTES)
    _seed_sidecar(malformed_id, "broken.png", tmp_path=tmp_path,
                  raw_json=b"{not json")
    with client:
        h_alice = _auth_headers(client, "alice_phase2_media")
        # Bytes with no sidecar have no ownership record to claim.
        r = client.post(f"/api/media/{no_sidecar_id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        assert not (_media_dir(tmp_path) / f"{no_sidecar_id}.json").exists()
        # A malformed sidecar cannot be rewritten safely.
        r = client.post(f"/api/media/{malformed_id}/claim", headers=h_alice)
        assert r.status_code == 404, r.text
        assert (_media_dir(tmp_path) / f"{malformed_id}.json").read_bytes() == b"{not json"
        assert _claim_audit_rows(no_sidecar_id) == []
        assert _claim_audit_rows(malformed_id) == []


# ------------------------------------------------------------ claim touches one sidecar only

def test_claim_leaves_other_legacy_sidecars_untouched(client, tmp_path):
    first_id = "a7b8c9d0e1f2"
    second_id = "b8c9d0e1f2a3"
    _seed_sidecar(first_id, "first.png", with_bytes=True, tmp_path=tmp_path)
    _seed_sidecar(second_id, "second.png", with_bytes=True, tmp_path=tmp_path)
    with client:
        h_alice = _auth_headers(client, "alice_phase2_media")
        bob_client, h_bob = _second_client(client, "bob_phase2_media")
        r = client.post(f"/api/media/{first_id}/claim", headers=h_alice)
        assert r.status_code == 200, r.text
        assert _sidecar_json(first_id, tmp_path)["owner_id"] == _user_id("alice_phase2_media")
        # The second sidecar is still legacy: still ownerless,
        # still claimable by Bob (Phase 5: the unscoped bare URL
        # no longer serves it — the allowance is the chat
        # attachment route or a claim), and has no audit row.
        assert "owner_id" not in _sidecar_json(second_id, tmp_path)
        assert _claim_audit_rows(second_id) == []
        assert bob_client.get(f"/api/media/{second_id}", headers=h_bob).status_code == 404
        r = bob_client.post(f"/api/media/{second_id}/claim", headers=h_bob)
        assert r.status_code == 200, r.text
        assert r.json()["legacy"] is True
        assert bob_client.get(f"/api/media/{first_id}", headers=h_bob).status_code == 404
