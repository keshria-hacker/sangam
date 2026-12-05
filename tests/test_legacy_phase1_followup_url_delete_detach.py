"""Legacy migration Phase 1 follow-up (SG-0094 / SG-0147): owner delete
of a URL-ingested UploadedFile detaches its notebook NotebookSource.

Audit (see docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md Phase 1
and the Phase 5 handoff): a notebook URL source joins its ingested
document via ``NotebookSource.file_id`` (``ref`` holds the URL
string), while ``delete_owned_upload`` only detached ``kind="file"``
sources (``ref == file_id``). Deleting a URL-ingested file therefore
left the source row behind with a dead ``file_id`` — retrieve listed
it with a graceful "document is unavailable" note, not a crash, but
the reference dangled. The only HTTP path that can delete a
URL-ingested row is ``DELETE /files/{id}`` (owner-only): project
delete removes no UploadedFile rows, notebook delete removes sources
not files, and there is no DELETE notebook-source route. Crawl rows
are never referenced by ``NotebookSource.file_id`` (only
``_ingest_url_for_source`` and project-import ``store_excerpt`` set
it on ``kind="url"`` sources); a crawl row referenced by a
``kind="file"`` source was already detached by the existing delete.

Detach-vs-leave decision: DELETE the NotebookSource row. The URL
source's whole retrievable content was the ingested document, so
clearing ``file_id`` would leave an ``ingest_status="ingested"`` row
with no text and a misleading retrieve note; deleting the row is
also symmetric with the existing ``kind="file"`` detach. The detach
is scoped to the deleter's own sources (``user_id == user.id``,
``kind == "url"``, ``file_id == file_id``) and runs in the same
commit as the file delete, after chunk/unlink cleanup succeeds — a
503 retry leaves the sources in place. ProjectWebpage links on a
deleted source cascade away (FK ondelete CASCADE,
PRAGMA foreign_keys=ON).

SAFETY: same pattern as test_legacy_phase1_url_ingest_ownership.py —
per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports. No public internet: notebook URL ingest
uses a stubbed fetch.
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

import backend.api_routes.notebooks_routes as nb_routes  # noqa: E402,F401
import backend.api_routes.projects_routes  # noqa: E402,F401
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
    """Second account on its own TestClient (own cookie jar) over the
    same app. Registration only creates the first account, so seed
    the user directly in the DB — the test_design_ownership.py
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


def _source_rows(file_id=None):
    from backend.api_routes.notebooks_routes import NotebookSource
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            q = select(NotebookSource.id, NotebookSource.kind,
                       NotebookSource.ref, NotebookSource.file_id)
            if file_id is not None:
                q = q.where(NotebookSource.file_id == file_id)
            return [(r[0], r[1], r[2], r[3]) for r in (await db.execute(q)).all()]

    return asyncio.run(_run())


def _project_webpage_links(project_id):
    from backend.api_routes.notebooks_routes import ProjectWebpage
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(
                select(ProjectWebpage.source_id).where(
                    ProjectWebpage.project_id == project_id))).all()
            return [r[0] for r in rows]

    return asyncio.run(_run())


def _add_url_source(client, headers, nb_id, url):
    r = client.post(f"/api/notebooks/{nb_id}/sources",
                    json={"kind": "url", "ref": url, "context_mode": "full"},
                    headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["ingest_status"] == "ingested"
    return r.json()


def _make_notebook(client, headers, name="Research"):
    r = client.post("/api/notebooks", json={"name": name, "description": "d"},
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _fake_fetch(monkeypatch, text="NOTEBOOK-PAGE-TEXT-67890 about photosynthesis"):
    async def fake_fetch(url):
        return (text, "text/html")

    monkeypatch.setattr(nb_routes, "fetch_page_text", fake_fetch)


# ------------------------------------------------------------ owner delete detaches

def test_owner_delete_detaches_notebook_url_source(client, monkeypatch):
    _fake_fetch(monkeypatch)
    with client:
        h_alice = _auth_headers(client, "alice_detach")
        alice_id = _user_id("alice_detach")
        nb_id = _make_notebook(client, h_alice)
        src = _add_url_source(client, h_alice, nb_id, "https://example.com/guide")
        file_id = src["file_id"]
        assert _file_owner(file_id) == alice_id
        assert _source_rows(file_id) != []
        # The source is retrievable before the delete.
        r = client.get(f"/api/notebooks/{nb_id}/retrieve?q=photosynthesis",
                       headers=h_alice)
        assert r.status_code == 200, r.text
        assert any(e.get("source_id") == src["id"] for e in r.json()["context"])
        # Owner delete removes the file AND its notebook source.
        r = client.delete(f"/api/files/{file_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _file_owner(file_id) is None
        assert _source_rows(file_id) == []
        # The notebook still loads, its source list is empty, and
        # retrieve works with no dangling entry and no crash.
        r = client.get(f"/api/notebooks/{nb_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        r = client.get(f"/api/notebooks/{nb_id}/sources", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["sources"] == []
        r = client.get(f"/api/notebooks/{nb_id}/retrieve?q=photosynthesis",
                       headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["context"] == []


def test_owner_delete_detaches_shared_url_source_in_every_notebook(client, monkeypatch):
    _fake_fetch(monkeypatch)
    with client:
        h_alice = _auth_headers(client, "alice_detach")
        nb_a = _make_notebook(client, h_alice, "A")
        nb_b = _make_notebook(client, h_alice, "B")
        src_a = _add_url_source(client, h_alice, nb_a, "https://example.com/shared")
        # Same URL in a second notebook reuses the ingested document.
        src_b = _add_url_source(client, h_alice, nb_b, "https://example.com/shared")
        assert src_b["file_id"] == src_a["file_id"]
        assert src_b["id"] != src_a["id"]
        assert len(_source_rows(src_a["file_id"])) == 2
        r = client.delete(f"/api/files/{src_a['file_id']}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _source_rows(src_a["file_id"]) == []
        for nb_id in (nb_a, nb_b):
            r = client.get(f"/api/notebooks/{nb_id}/sources", headers=h_alice)
            assert r.status_code == 200, r.text
            assert r.json()["sources"] == []
            r = client.get(f"/api/notebooks/{nb_id}", headers=h_alice)
            assert r.status_code == 200, r.text


def test_second_account_cannot_delete_or_detach(client, monkeypatch):
    _fake_fetch(monkeypatch)
    with client:
        h_alice = _auth_headers(client, "alice_detach")
        bob_client, h_bob = _second_client(client, "bob_detach")
        nb_id = _make_notebook(client, h_alice)
        src = _add_url_source(client, h_alice, nb_id, "https://example.com/guide")
        file_id = src["file_id"]
        r = bob_client.delete(f"/api/files/{file_id}", headers=h_bob)
        assert r.status_code == 404, r.text
        # File and source both survive, still Alice's.
        assert _file_owner(file_id) == _user_id("alice_detach")
        assert _source_rows(file_id) != []
        r = client.get(f"/api/notebooks/{nb_id}/sources", headers=h_alice)
        assert r.status_code == 200, r.text
        assert [s["id"] for s in r.json()["sources"]] == [src["id"]]
        r = client.get(f"/api/files/{file_id}/preview", headers=h_alice)
        assert r.status_code == 200, r.text


def test_delete_leaves_other_url_sources_untouched(client, monkeypatch):
    _fake_fetch(monkeypatch)
    with client:
        h_alice = _auth_headers(client, "alice_detach")
        nb_id = _make_notebook(client, h_alice)
        src_a = _add_url_source(client, h_alice, nb_id, "https://example.com/first")
        src_b = _add_url_source(client, h_alice, nb_id, "https://example.com/second")
        assert src_a["file_id"] != src_b["file_id"]
        r = client.delete(f"/api/files/{src_a['file_id']}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _source_rows(src_a["file_id"]) == []
        # The other URL source and its file are untouched.
        assert _source_rows(src_b["file_id"]) != []
        assert _file_owner(src_b["file_id"]) == _user_id("alice_detach")
        r = client.get(f"/api/notebooks/{nb_id}/sources", headers=h_alice)
        assert r.status_code == 200, r.text
        assert [s["id"] for s in r.json()["sources"]] == [src_b["id"]]
        r = client.get(f"/api/notebooks/{nb_id}/retrieve?q=photosynthesis",
                       headers=h_alice)
        assert r.status_code == 200, r.text
        assert [e.get("source_id") for e in r.json()["context"]] == [src_b["id"]]


# ------------------------------------------------------------ project import webpage

def test_owner_delete_detaches_imported_webpage_source(client):
    with client:
        h_alice = _auth_headers(client, "alice_detach")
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
        project_id = r.json()["project"]["id"]
        # The webpage's file is the one referenced by a kind="url" source.
        rows = _source_rows()
        assert len(rows) == 1
        source_id, kind, ref, file_id = rows[0]
        assert kind == "url" and ref == "https://example.com/page"
        assert _project_webpage_links(project_id) == [source_id]
        # Deleting the webpage's file detaches the source and its
        # ProjectWebpage link; the plain imported file is untouched.
        r = client.delete(f"/api/files/{file_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _source_rows(file_id) == []
        assert _project_webpage_links(project_id) == []
        r = client.get(f"/api/projects/{project_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        # The non-webpage imported file still exists (one upload left).
        from backend.models import UploadedFile
        from sqlalchemy import func, select

        async def _count_uploads():
            async with AsyncSessionLocal() as db:
                return await db.scalar(select(func.count()).select_from(UploadedFile))

        assert asyncio.run(_count_uploads()) == 1
