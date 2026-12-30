"""Backward-compatibility pins (SG-0602, D-DOC2-7–D-DOC2-8).

These tests fail if a public contract changes incompatibly: the error
envelope, the pagination block, settings v0→v1 migration, project
snapshot v1→v2 migration, GET /version, GET /user/settings, and the
deliberate exceptions — HTTP /api/system/backup stays removed (404) and
legacy originals stay un-downloadable (404). Additive evolution (new
optional fields) is allowed; changing a pinned field's type, meaning
or presence is not.

SAFETY: per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports. No public internet. No live provider.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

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


def _make_instance(base: Path, monkeypatch):
    """A fresh app instance on its own DB + uploads dir."""
    os.environ["CHROMA_DB_PATH"] = str(base / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    db_path = base / "test.db"
    uploads_dir = base / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    monkeypatch.setattr(settings, "UPLOAD_DIR", uploads_dir)
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app()), db_path, uploads_dir


def _auth_headers(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


# ------------------------------------------------------- error + pagination


def test_error_envelope_shape_is_stable():
    """SG-0602: the error envelope keeps its exact keys; secrets are redacted."""
    from backend.contracts import error_envelope

    body = error_envelope("not_found", "no such thing", correlation_id="abc123")
    assert set(body) == {"error", "correlation_id"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == "not_found"
    assert body["error"]["message"] == "no such thing"
    assert body["error"]["details"] == {}
    assert body["correlation_id"] == "abc123"
    assert error_envelope("x", "m")["correlation_id"] is None
    leaked = error_envelope("bad", "call failed: api_key=secret123")
    assert "secret123" not in leaked["error"]["message"]
    assert "[REDACTED]" in leaked["error"]["message"]


def test_pagination_shape_and_limit_clamp_are_stable():
    """SG-0602: paginate() keeps its exact keys; limits clamp to 1–200."""
    from backend.contracts import PaginationParams, paginate

    page = paginate([1, 2], total=5, params=PaginationParams(limit=2, offset=0))
    assert set(page) == {"items", "pagination"}
    assert set(page["pagination"]) == {"total", "limit", "offset", "has_more"}
    assert page["items"] == [1, 2]
    assert page["pagination"] == {"total": 5, "limit": 2, "offset": 0, "has_more": True}
    last = paginate([5], total=5, params=PaginationParams(limit=2, offset=4))
    assert last["pagination"]["has_more"] is False
    assert PaginationParams(limit=500).limit == 200
    assert PaginationParams(limit=0).limit == 1
    assert PaginationParams(limit="abc").limit == 50
    assert PaginationParams().limit == 50 and PaginationParams().offset == 0


# ------------------------------------------------------------- schema versions


def test_settings_v0_to_v1_migration_is_stable():
    """SG-0602: a versionless settings blob migrates to v1, stably."""
    from backend.schema_migration import CURRENT_SETTINGS_VERSION, migrate_settings

    migrated, report = migrate_settings(
        {"theme": "light", "retired_key": 1, "fontSize": 99})
    assert migrated["settingsVersion"] == CURRENT_SETTINGS_VERSION == 1
    assert migrated["theme"] == "light"
    assert "retired_key" not in migrated
    assert migrated["fontSize"] == 14  # invalid value resets to the default
    assert report == {"from_version": 0, "to_version": 1,
                      "dropped_keys": ["retired_key"], "reset_keys": ["fontSize"],
                      "changed": True}
    with pytest.raises(ValueError):
        migrate_settings({"settingsVersion": 99, "theme": "dark"})
    with pytest.raises(ValueError):
        migrate_settings("not an object")


def test_project_snapshot_v1_to_v2_migration_is_stable():
    """SG-0602: a v1 project snapshot migrates to v2, stably."""
    from backend.schema_migration import migrate_project_snapshot

    migrated, report = migrate_project_snapshot(
        {"version": 1, "project": {"name": "Old"}, "conversations": []})
    assert migrated["version"] == 2
    assert migrated["project"] == {"name": "Old"}
    assert migrated["conversations"] == []
    for section in ("documents", "notes", "files", "webpages", "plan"):
        assert migrated[section] == []
    assert report["from_version"] == 1 and report["to_version"] == 2
    assert report["changed"] is True
    with pytest.raises(ValueError):
        migrate_project_snapshot({"version": 3, "project": {}, "conversations": []})
    with pytest.raises(ValueError):
        migrate_project_snapshot({"project": {}, "conversations": []})


# ------------------------------------------------------------------- HTTP pins


def test_version_shape_is_stable(tmp_path, monkeypatch):
    """SG-0602: GET /version keeps its exact keys."""
    client, _db, _uploads = _make_instance(tmp_path, monkeypatch)
    headers = _auth_headers(client, "compat_version_user")
    r = client.get("/api/version", headers=headers)
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"version", "latest_version", "update_available"}
    assert r.json()["version"] == "1.0.0"
    assert r.json()["update_available"] is False


def test_settings_get_shape_is_stable(tmp_path, monkeypatch):
    """SG-0602: GET /user/settings serves a v1 blob; telemetry defaults off."""
    client, _db, _uploads = _make_instance(tmp_path, monkeypatch)
    headers = _auth_headers(client, "compat_settings_user")
    # A fresh account has no blob ({}); store a versionless blob first so
    # the GET migrates it to v1 — the pinned shape is the migrated blob.
    put = client.put("/api/user/settings", json={"settings": {"theme": "dark"}},
                     headers=headers)
    assert put.status_code == 200, put.text
    r = client.get("/api/user/settings", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    # SB-03: GET also serves the CAS ``revision`` the client
    # bases its next save on.
    assert set(data) == {"settings", "migrated", "migration", "revision"}
    assert isinstance(data["revision"], str) and data["revision"]
    assert data["settings"]["settingsVersion"] == 1
    assert data["settings"]["theme"] == "dark"
    assert data["settings"].get("analyticsOptIn", False) is False


def test_about_shape_is_stable(tmp_path, monkeypatch):
    """SG-0602: GET /api/about keeps its exact top-level keys (additive only)."""
    client, _db, _uploads = _make_instance(tmp_path, monkeypatch)
    headers = _auth_headers(client, "compat_about_user")
    r = client.get("/api/about", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    for key in ("version", "latest_version", "update_available",
                "changelog", "documents", "support"):
        assert key in data, key
    assert isinstance(data["changelog"], list)
    assert isinstance(data["documents"], list)
    assert set(data["support"]) == {"note", "repository_url"}


def test_system_backup_stays_removed(tmp_path, monkeypatch):
    """SG-0602 (deliberate exception, Phase 5): HTTP backup stays 404."""
    client, _db, _uploads = _make_instance(tmp_path, monkeypatch)
    assert client.get("/api/system/backup").status_code == 404
    headers = _auth_headers(client, "compat_backup_user")
    assert client.get("/api/system/backup", headers=headers).status_code == 404


def test_legacy_original_download_stays_refused(tmp_path, monkeypatch):
    """SG-0602 (deliberate exception, Phase 5): legacy originals stay 404."""
    from backend.models import UploadedFile

    client, db_path, uploads_dir = _make_instance(tmp_path, monkeypatch)
    file_id = "c3d4e5f6a7b8"
    stored = uploads_dir / f"{file_id}_legacy.txt"
    stored.write_bytes(b"LEGACY-ORIGINAL-BYTES")

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=None, filename="legacy.txt",
                                stored_path=str(stored), extension="txt",
                                size_bytes=21, extracted_text="LEGACY TEXT"))
            await db.commit()

    asyncio.run(_seed())
    headers = _auth_headers(client, "compat_legacy_user")
    assert client.get(f"/api/files/{file_id}/download", headers=headers).status_code == 404
    assert client.delete(f"/api/files/{file_id}", headers=headers).status_code == 404
    # The legacy-allowance survives: the row is still listable/previewable.
    assert client.get(f"/api/files/{file_id}/preview", headers=headers).status_code == 200
