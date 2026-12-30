"""FIX9-E2E pins: customer E2E + white/black-box + mini-model round.

Evidence: tests/e2e/probe_fix9_e2e.py (real server + Chromium + real
qwen2.5:0.5b, journeys E01-E39, full OpenAPI GET/mutating sweep) and
docs/planning/fix9/FIX9-E2E.md.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/e2e9.db")
    reset_engine_for_testing()

    async def _create_all():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    r = client.post("/api/auth/register",
                    json={"username": "customer9",
                          "password": "Demo-Password-123"})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}",
            "X-CSRF-Token": body["csrf_token"]}


def test_long_artifact_title_bounded_to_column_work_kept(tmp_path,
                                                         monkeypatch):
    """FIX9-E2E defect: Artifact.title is String(200) persisted whole
    (SQLite ignores width) but ArtifactIn/ArtifactUpdate left title
    unbounded, unlike type/language — a 5,000-char title stored whole.
    Now truncated to 200 on create and update; the work is kept."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/artifacts", headers=h,
                    json={"title": "L" * 5000, "type": "doc",
                          "content": "# kept"})
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    r = client.get(f"/api/artifacts/{aid}", headers=h)
    assert len(r.json()["title"]) == 200
    r = client.put(f"/api/artifacts/{aid}", headers=h,
                   json={"title": "U" * 5000, "content": "# kept v2"})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/artifacts/{aid}", headers=h)
    assert r.status_code == 200 and len(r.json()["title"]) == 200


def test_registration_closes_after_first_account(tmp_path, monkeypatch):
    """Single-owner by design (E04): a second registration, same or
    different username, is a plain 403 — never a second account."""
    client = _client(tmp_path, monkeypatch)
    _auth(client)
    for username in ("customer9", "someone_else"):
        r = client.post("/api/auth/register",
                        json={"username": username,
                              "password": "Demo-Password-123"})
        assert r.status_code == 403, r.text
        assert "already exists" in r.text


def test_stale_expected_version_save_refused_409(tmp_path, monkeypatch):
    """E10: saving over a newer version with a stale expected_version
    is refused and the current content is kept."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/artifacts", headers=h,
                    json={"title": "Versioned", "type": "doc",
                          "content": "# V1"})
    aid = r.json()["id"]
    r = client.put(f"/api/artifacts/{aid}", headers=h,
                   json={"title": "Versioned", "content": "# V2"})
    assert r.status_code == 200, r.text
    current = r.json()["version"]
    r = client.put(f"/api/artifacts/{aid}", headers=h,
                   json={"title": "stale", "content": "stale write",
                         "expected_version": current - 1})
    assert r.status_code == 409, r.text
    r = client.get(f"/api/artifacts/{aid}", headers=h)
    assert "V2" in r.text and "stale write" not in r.text


def test_junk_diagram_imports_nothing(tmp_path, monkeypatch):
    """E12: unparseable diagram text returns diagram=null with line
    errors — nothing imported, never a fake diagram or a 500."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/diagrams/import-ir", headers=h,
                    json={"format": "mermaid",
                          "content": "not a diagram {{{"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert not body.get("diagram") and body.get("errors")


def test_read_scope_pat_cannot_write_and_revoke_kills_it(tmp_path,
                                                         monkeypatch):
    """E19: a read-scope personal API token reads, cannot write, and
    stops working the moment it is revoked."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/security/api-tokens", headers=h,
                    json={"name": "probe", "scopes": ["read"]})
    assert r.status_code in (200, 201), r.text
    body = r.json()
    token = body.get("token") or body.get("api_token") or body.get("value")
    assert token, body
    pat = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/artifacts", headers=pat).status_code == 200
    r = client.post("/api/quick-notes", headers=pat,
                    json={"title": "pat write", "body": "x"})
    assert r.status_code in (401, 403), r.text
    r = client.delete(f"/api/security/api-tokens/{body['id']}", headers=h)
    assert r.status_code in (200, 204), r.text
    assert client.get("/api/artifacts",
                      headers=pat).status_code in (401, 403)


def test_refused_ws_close_on_dead_socket_never_raises():
    """FIX9-E2E defect: closing a refused run-events socket whose
    client had already disconnected raised inside uvicorn
    (AttributeError: transfer_data_task) — an ASGI Traceback in the
    server log for a routine refusal. The quiet close swallows it."""
    from backend.api_routes.runs_routes import _ws_close_quietly

    class DeadSocket:
        async def close(self, _code=None):
            raise AttributeError(
                "'WebSocketProtocol' object has no attribute "
                "'transfer_data_task'")

    asyncio.run(_ws_close_quietly(DeadSocket(), 4401))  # must not raise
