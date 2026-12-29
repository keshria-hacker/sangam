"""F6: GET /api/files lists uploaded documents (references only).

Covers: auth-gated, empty-list shape, upload-then-list round trip, and
that the response never leaks server-local stored_path or full extracted
text. Follows the established TestClient + create_app pattern (the
conftest async auth fixture does not create tables, so no existing test
uses it).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    import backend.api_routes.files_routes  # noqa: F401 — registers handlers
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/t.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "kn_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_files_list_requires_auth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        r = client.get("/api/files")
        assert r.status_code == 401, r.text


def test_files_list_empty_shape(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        r = client.get("/api/files", headers=h)
        assert r.status_code == 200, r.text
        assert r.json() == {"files": [], "has_more": False, "total": 0}


def test_files_upload_then_list(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    with client:
        h = _auth_headers(client)
        up = client.post(
            "/api/files",
            headers=h,
            files={"file": ("notes.txt", b"hello sangam", "text/plain")},
        )
        assert up.status_code in (200, 201), up.text
        body = up.json()
        assert body["filename"] == "notes.txt"

        r = client.get("/api/files", headers=h)
        assert r.status_code == 200, r.text
        files = r.json()["files"]
        assert len(files) == 1
        entry = files[0]
        assert entry["id"] == body["file_id"]
        assert entry["filename"] == "notes.txt"
        assert entry["extension"] == "txt"
        assert entry["size_bytes"] == len(b"hello sangam")
        assert entry["created_at"]
        assert "stored_path" not in entry
        assert "extracted_text" not in entry

        newer = client.post(
            "/api/files", headers=h,
            files={"file": ("later.txt", b"a later upload", "text/plain")},
        )
        assert newer.status_code == 200, newer.text
        ordered = client.get("/api/files", headers=h).json()["files"]
        assert [row["filename"] for row in ordered] == ["later.txt", "notes.txt"]
        assert ordered[0]["created_at"] > ordered[1]["created_at"]


@pytest.mark.parametrize("legacy_stamp", [None, "2026-01-01", "2026-01-01 00:00:00", "2026-01-01T00:00:00.000"])
def test_files_cursor_survives_upload_and_deletion_between_pages(tmp_path, monkeypatch, legacy_stamp):
    from datetime import datetime, timedelta

    from backend.database import AsyncSessionLocal
    from backend.models import UploadedFile, User
    from sqlalchemy import delete, select, text

    when = datetime(2026, 1, 1)

    def upload(file_id, account, date=when):
        return UploadedFile(id=file_id, owner_id=account, created_at=date,
                            filename=f"notes-{file_id}.txt", stored_path="fixture.txt",
                            extension="txt")

    async def seed():
        async with AsyncSessionLocal() as db:
            owner = await db.scalar(select(User.id).where(User.username == "kn_user"))
            other = User(username="other_file_owner", password_salt="00", password_hash="fixture")
            db.add(other)
            await db.flush()
            db.add_all([upload(f"{i:012}", owner) for i in range(55)])
            db.add(upload("unlisted", other.id))
            if legacy_stamp:
                await db.flush()
                await db.execute(text("UPDATE uploaded_files SET created_at = :stamp "
                                      "WHERE owner_id = :owner AND CAST(id AS INTEGER) % 2 = 1"),
                                 {"stamp": legacy_stamp, "owner": owner})
            await db.commit()
            return owner

    async def change_uploads(owner):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(UploadedFile).where(UploadedFile.id.in_(["000000000002", "000000000049"])))
            db.add(upload("later", owner, when + timedelta(days=1)))
            await db.commit()

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth_headers(client)
    owner = asyncio.run(seed())
    first = client.get("/api/files", params={"q": "notes"}, headers=headers).json()
    assert first["has_more"] is True
    assert [row["id"] for row in first["files"]] == [f"{i:012}" for i in range(50)]
    cursor = first["files"][-1]
    asyncio.run(change_uploads(owner))

    params = {"cursor_created_at": cursor["created_at"], "cursor_id": cursor["id"], "q": "notes"}
    remaining = client.get("/api/files", params=params, headers=headers)
    assert remaining.status_code == 200, remaining.text
    assert remaining.json()["has_more"] is False
    assert [row["id"] for row in remaining.json()["files"]] == [f"{i:012}" for i in range(50, 55)]
    assert client.get("/api/files", params={**params, "offset": 1}, headers=headers).status_code == 422
    assert client.get("/api/files", params={"cursor_id": cursor["id"]}, headers=headers).status_code == 422
