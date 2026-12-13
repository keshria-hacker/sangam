"""Legacy migration Phase 1 (SG-0094 / SG-0147): stop creating new
ownerless URL/crawl-ingested UploadedFile rows.

Audit (see docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md Phase 1):
every ``UploadedFile`` creation site with ``stored_path=""`` and no
owner was:

* ``knowledge_routes.ingest_url`` — authenticated account available
  (``user.id``); now sets ``owner_id=user.id``.
* ``knowledge_routes.start_crawl`` — same; now sets
  ``owner_id=user.id`` on every crawled page row.
* ``notebooks_routes._ingest_url_for_source`` — takes ``user_id``
  from the authenticated add-source caller; now sets
  ``owner_id=user_id``.
* ``projects_routes._restore_project_sources/store_excerpt`` — runs
  inside ``POST /projects/import`` where the new project belongs to
  the importing account; now sets ``owner_id=project.user_id``.

Reject-vs-assign decision: ASSIGN at all four sites. Each sits
behind ``get_current_user``, so an unauthenticated request is
rejected 401 by the auth dependency before any row is created —
there is no unauthenticated creation path that needs its own
rejection logic. No historic/legacy row is touched here.

Consequence fixed in the same slice: with an owner now recorded,
the Files list reports ``can_delete=true`` for these rows, so the
owner's delete must actually work — ``delete_owned_upload`` skipped
the unlink step for ``stored_path=""`` rows (no original bytes
exist) instead of 503ing on ``file_cleanup_pending``. The
non-empty-path safety check (outside the upload store -> 503) is
unchanged.

SAFETY: same pattern as test_deep_knowledge.py — per-test tmp_path
SQLite file + fresh ChromaDB dir, TEST_MODE=1 before backend
imports. No public internet: ingest/crawl use a local fixture HTTP
server (crawl) or a stubbed httpx client / fetch (ingest, notebook).
"""
from __future__ import annotations

import asyncio
import importlib
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.knowledge_routes  # noqa: E402,F401 — registers routes + tables
import backend.api_routes.notebooks_routes as nb_routes  # noqa: E402,F401
import backend.api_routes.projects_routes  # noqa: E402,F401
import backend.crawl_job  # noqa: E402,F401 — registers crawl tables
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
    """Second account on its own TestClient (own cookie jar: the
    CSRF cookie is per-client) over the same app. Registration only
    creates the first account (\"An account already exists\"), so
    seed the user directly in the DB — the test_design_ownership.py
    precedent — then log in. Returns (client, headers)."""
    import secrets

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


def _file_owner(file_id):
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(UploadedFile.owner_id).where(UploadedFile.id == file_id))

    return asyncio.run(_run())


def _all_uploads():
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(UploadedFile.id, UploadedFile.owner_id))).all()
            return [(row[0], row[1]) for row in rows]

    return asyncio.run(_run())


def _fake_http(monkeypatch, body=b"<html><body>DEDUP-PAGE-TEXT</body></html>"):
    import httpx

    class FakeResp:
        status_code = 200
        headers = {"content-type": "text/html"}

        def __init__(self):
            self.content = body

        async def aiter_bytes(self):
            yield self.content

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):  # noqa: ARG002 — FakeClient.get: fake httpx client; backend calls client.get(url, headers=...) with headers as keyword
            return FakeResp()

        # P9-BACKEND: capped fetches stream (client.stream + aiter_bytes).
        def stream(self, *_args, **_kwargs):
            resp = FakeResp()

            class _Stream:
                async def __aenter__(self):
                    return resp

                async def __aexit__(self, *args):
                    return False

            return _Stream()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    # P15-STRESS: resolve-once + pinned connection; fake public DNS
    # (pinning itself is covered by test_p15_stress.py).
    monkeypatch.setattr(
        "backend.ingest_url.socket.getaddrinfo",
        lambda *_a, **_k: [(2, None, None, None, ("93.184.216.34", 0))])


def _fixture_server():
    """Local docs site: index + two topic pages (never the public internet)."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                return self._send(
                    '<html><head><title>Index</title></head><body>'
                    '<a href="/page1.html">page 1</a> '
                    '<a href="/page2.html">page 2</a></body></html>',
                    "text/html")
            if self.path in ("/page1.html", "/page2.html"):
                name = self.path.strip("/").replace(".html", "")
                return self._send(
                    f"<html><head><title>{name}</title></head><body>"
                    f"<p>TOPIC-BODY-{name} alpha beta gamma</p>"
                    f'<a href="/index.html">home</a></body></html>',
                    "text/html")
            self.send_response(404)
            self.end_headers()

        def _send(self, body, ctype):
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


@pytest.fixture
def fixture_site():
    server = _fixture_server()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


# ------------------------------------------------------------ ingest-url

def test_ingest_url_row_owned_by_creator(client, monkeypatch):
    _fake_http(monkeypatch)
    with client:
        h_alice = _auth_headers(client, "alice_phase1")
        bob_client, h_bob = _second_client(client, "bob_phase1")
        alice_id = _user_id("alice_phase1")
        # Unauthenticated creation is rejected before any row exists.
        r = client.post("/api/knowledge/ingest-url",
                        json={"url": "https://example.com/owned"})
        assert r.status_code in (401, 403), r.text  # CSRF runs before auth
        assert _all_uploads() == []
        r = client.post("/api/knowledge/ingest-url",
                        json={"url": "https://example.com/owned"}, headers=h_alice)
        assert r.status_code == 200, r.text
        file_id = r.json()["file_id"]
        assert r.json()["deduped"] is False
        assert _file_owner(file_id) == alice_id
        # The creator can read the preview; another account cannot
        # read, download, or delete the row — and the row survives.
        r = client.get(f"/api/files/{file_id}/preview", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["original_download_available"] is False
        r = bob_client.get(f"/api/files/{file_id}/preview", headers=h_bob)
        assert r.status_code == 404, r.text
        r = bob_client.get(f"/api/files/{file_id}/download", headers=h_bob)
        assert r.status_code == 404, r.text
        r = bob_client.delete(f"/api/files/{file_id}", headers=h_bob)
        assert r.status_code == 404, r.text
        assert _file_owner(file_id) == alice_id


def test_owner_can_delete_url_ingested_row(client, monkeypatch):
    _fake_http(monkeypatch)
    with client:
        h_alice = _auth_headers(client, "alice_phase1")
        r = client.post("/api/knowledge/ingest-url",
                        json={"url": "https://example.com/deletable"}, headers=h_alice)
        assert r.status_code == 200, r.text
        file_id = r.json()["file_id"]
        # No original bytes exist (stored_path=""), so delete must
        # succeed without an unlink instead of 503ing.
        r = client.delete(f"/api/files/{file_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _file_owner(file_id) is None
        assert _all_uploads() == []


# ------------------------------------------------------------ crawl

def test_crawl_pages_owned_by_creator(client, fixture_site):
    with client:
        h_alice = _auth_headers(client, "alice_phase1")
        bob_client, h_bob = _second_client(client, "bob_phase1")
        alice_id = _user_id("alice_phase1")
        r = client.post("/api/knowledge/crawl",
                        json={"seed_url": f"{fixture_site}/index.html",
                              "approved": True, "allow_local": True,
                              "max_depth": 1, "max_pages": 10},
                        headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["job"]["status"] == "done"
        assert len(r.json()["pages"]) >= 3
        rows = _all_uploads()
        assert len(rows) == len(r.json()["pages"])
        assert rows and all(owner == alice_id for _, owner in rows)
        # Another account cannot read any crawled page row.
        for file_id, _owner in rows:
            r = bob_client.get(f"/api/files/{file_id}/preview", headers=h_bob)
            assert r.status_code == 404, r.text


# ------------------------------------------------------------ notebook URL ingest

def test_notebook_url_ingest_owned_by_creator(client, monkeypatch):
    async def fake_fetch(url):
        return ("NOTEBOOK-PAGE-TEXT-67890 about photosynthesis", "text/html")

    monkeypatch.setattr(nb_routes, "fetch_page_text", fake_fetch)
    with client:
        h_alice = _auth_headers(client, "alice_phase1")
        bob_client, h_bob = _second_client(client, "bob_phase1")
        alice_id = _user_id("alice_phase1")
        r = client.post("/api/notebooks", json={"name": "Research", "description": "d"},
                        headers=h_alice)
        assert r.status_code == 201, r.text
        nb_id = r.json()["id"]
        r = client.post(f"/api/notebooks/{nb_id}/sources",
                        json={"kind": "url", "ref": "https://example.com/guide",
                              "context_mode": "full"}, headers=h_alice)
        assert r.status_code == 201, r.text
        assert r.json()["ingest_status"] == "ingested"
        file_id = r.json()["file_id"]
        assert _file_owner(file_id) == alice_id
        r = bob_client.get(f"/api/files/{file_id}/preview", headers=h_bob)
        assert r.status_code == 404, r.text
        r = bob_client.delete(f"/api/files/{file_id}", headers=h_bob)
        assert r.status_code == 404, r.text
        assert _file_owner(file_id) == alice_id


# ------------------------------------------------------------ project import excerpts

def test_project_import_excerpts_owned_by_importer(client):
    with client:
        h_alice = _auth_headers(client, "alice_phase1")
        bob_client, h_bob = _second_client(client, "bob_phase1")
        alice_id = _user_id("alice_phase1")
        snapshot = {
            "version": 2,
            "project": {"name": "Imported"},
            "conversations": [],
            "documents": [],
            "notes": [],
            "files": [{"filename": "imported-file.txt",
                       "content": "IMPORTED-FILE-TEXT"}],
            "webpages": [{"filename": "imported-page.txt",
                          "content": "IMPORTED-PAGE-TEXT",
                          "url": "https://example.com/page",
                          "notebook": "Web", "notebook_id": "nb-imported"}],
            "plan": [],
        }
        r = client.post("/api/projects/import", json=snapshot, headers=h_alice)
        assert r.status_code == 201, r.text
        rows = _all_uploads()
        assert len(rows) == 2
        assert all(owner == alice_id for _, owner in rows)
        for file_id, _owner in rows:
            r = bob_client.get(f"/api/files/{file_id}/preview", headers=h_bob)
            assert r.status_code == 404, r.text
            r = bob_client.delete(f"/api/files/{file_id}", headers=h_bob)
            assert r.status_code == 404, r.text
        assert len(_all_uploads()) == 2
