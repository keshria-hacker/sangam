"""Single-owner-legacy decision (SG-0094 / SG-0147) — decision pins.

Decided 2026-12-04 by Abhishek's delegation ("do it which is correct
and good and best for sangam and the requirement, don't ask me next"),
recorded in docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md §5,
RESUME.md and CODEX_PROGRESS.md before implementing:

(a) Single-owner as the TARGET DIRECTION, not a deadline: every legacy
    row ends up owned by exactly one account via claim / auto-adoption /
    quarantine-removal, and unclaimed rows stay legacy-readable
    indefinitely. Reading a legacy row never claims it — that is the
    pin below: two accounts list, preview and load a legacy file and a
    legacy chat, and both rows are still ownerless afterwards, with no
    claim audit row written for either.
(b) RAG keeps owner-or-linked; owner-only is NOT adopted. No new test
    here: tests/test_legacy_rag_retrieval.py already pins both legs
    (a legacy file in the caller's own project, and one referenced in
    a chat they can see, return chunks; an unlinked legacy file
    returns nothing) — those tests would fail under owner-only, and
    the final decision is recorded in backend/rag_visibility.py.
(c) Legacy Artifact / NotebookNote / NotebookSource rows keep being
    DROPPED on project import; no migration, no nullable user_id.
    Two pins below: a project export produced by this code never
    marks a document/note/webpage legacy (only files can be legacy),
    so the drop branch only fires on hand-edited or foreign
    snapshots; and importing legacy-only documents/notes/webpages
    creates no Notebook row at all — the drop leaves no empty
    container behind, and no link rows either.

Chats, projects, files and audit rows are seeded directly in the DB.
No live data.

SAFETY: same pattern as test_legacy_exports_owner_fields.py —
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
import backend.api_routes.notebooks_routes  # noqa: E402,F401 — registers Notebook tables
import backend.api_routes.projects_routes  # noqa: E402,F401 — registers project routes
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


def _seed_legacy_file(file_id, filename="legacy.txt"):
    from backend.models import UploadedFile

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=None, filename=filename,
                                stored_path="", extension="txt", size_bytes=5,
                                extracted_text="LEGACY FILE TEXT"))
            await db.commit()

    asyncio.run(_run())


def _seed_legacy_chat(chat_id):
    from backend.models import Chat, Message

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title="Legacy chat", owner_id=None))
            db.add(Message(id="msgend000001", chat_id=chat_id,
                           role="user", content="legacy words"))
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


def _chat_owner(chat_id):
    from backend.models import Chat
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(Chat.owner_id).where(Chat.id == chat_id))

    return asyncio.run(_run())


def _claim_audit_rows():
    from backend.security_guardrails import SecurityAudit
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(SecurityAudit.action).where(
                SecurityAudit.action.in_(["file.claim", "chat.claim"])))).scalars().all()
            return list(rows)

    return asyncio.run(_run())


# ------------------------------------------------------------ decision (a)

def test_reading_legacy_rows_claims_nothing(client):
    """Decision (a): unclaimed rows stay legacy until an explicit claim.

    Both accounts list and preview the legacy file and load the legacy
    chat — the legacy-allowance reads — and afterwards both rows are
    still ownerless in the DB and no file.claim / chat.claim audit row
    exists. A read that silently re-owned the row would break the
    single-owner target (the reader would steal it from every other
    legitimate user) and leave no audit trail; the claim docstrings
    already state this, but no test pinned it until now.
    """
    h_alice = _auth_headers(client, "alice_endstate")
    bob_client, h_bob = _second_client(client, "bob_endstate")
    _seed_legacy_file("a1b2c3d4e5f6")
    _seed_legacy_chat("legchat00002")

    for used, headers in ((client, h_alice), (bob_client, h_bob)):
        r = used.get("/api/files", headers=headers)
        assert r.status_code == 200, r.text
        assert any(f["id"] == "a1b2c3d4e5f6" for f in r.json()["files"])
        r = used.get("/api/files/a1b2c3d4e5f6/preview", headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["preview"] == "LEGACY FILE TEXT"
        r = used.get("/api/chats/legchat00002", headers=headers)
        assert r.status_code == 200, r.text

    assert _file_owner("a1b2c3d4e5f6") is None
    assert _chat_owner("legchat00002") is None
    assert _claim_audit_rows() == []


# ------------------------------------------------------------ decision (c)

def _seed_owned_project_sources(project_id, alice_id):
    """An owned document, note and webpage, plus a legacy file, all
    linked to one project — the export-side setup for decision (c)."""
    from backend.api_routes.notebooks_routes import (
        Notebook,
        NotebookNote,
        NotebookSource,
        ProjectNote,
        ProjectWebpage,
    )
    from backend.models import (
        Artifact,
        ArtifactVersion,
        Project,
        ProjectDocument,
        ProjectFile,
        UploadedFile,
    )

    async def _run_rows():
        async with AsyncSessionLocal() as db:
            db.add(Project(id=project_id, user_id=alice_id, name="seed project"))
            db.add(UploadedFile(id="legacyfile02", owner_id=None, filename="legacy.txt",
                                stored_path="", extension="txt", size_bytes=5,
                                extracted_text="LEGACY-FILE-TEXT"))
            db.add(Artifact(id="art-endstate01", user_id=alice_id, type="doc",
                            title="Owned doc"))
            db.add(ArtifactVersion(id="ver-endstate01", artifact_id="art-endstate01",
                                   version=1, content="DOC-TEXT"))
            db.add(Notebook(id="nb-endstate01", user_id=alice_id, name="Nb"))
            db.add(NotebookNote(id="nbn-endstate01", notebook_id="nb-endstate01",
                                user_id=alice_id, title="Owned note",
                                content="NOTE-TEXT"))
            db.add(UploadedFile(id="webpagefile01", owner_id=alice_id,
                                filename="page.txt", stored_path="", extension="txt",
                                size_bytes=5, extracted_text="PAGE-TEXT"))
            db.add(NotebookSource(id="nbs-endstate01", notebook_id="nb-endstate01",
                                  user_id=alice_id, kind="url",
                                  ref="https://example.com/owned",
                                  file_id="webpagefile01",
                                  ingest_status="ingested"))
            await db.commit()

    async def _run_links():
        async with AsyncSessionLocal() as db:
            db.add(ProjectFile(project_id=project_id, file_id="legacyfile02"))
            db.add(ProjectDocument(project_id=project_id, artifact_id="art-endstate01"))
            db.add(ProjectNote(project_id=project_id, note_id="nbn-endstate01"))
            db.add(ProjectWebpage(project_id=project_id, source_id="nbs-endstate01"))
            await db.commit()

    asyncio.run(_run_rows())
    asyncio.run(_run_links())


def test_project_export_never_marks_documents_notes_webpages_legacy(client):
    """Decision (c), export side: only files can be legacy in a v2 export.

    The v2 export queries return only the exporter's own
    documents/notes/webpages, so their legacy flags are always False;
    the legacy file linked to the same project exports legacy True.
    That is the proof the import-side drop branch cannot fire on a
    snapshot this code produced — it only guards hand-edited or
    foreign snapshots. If this test ever fails, the keep-dropping
    decision must be revisited, because the drop would then be a live
    data-loss path instead of a defensive guard.
    """
    h_alice = _auth_headers(client, "alice_endstate")
    alice_id = _user_id("alice_endstate")
    _seed_owned_project_sources("projend00001", alice_id)

    r = client.get("/api/projects/projend00001/export",
                   params={"include_source_text": True}, headers=h_alice)
    assert r.status_code == 200, r.text
    snapshot = r.json()
    assert snapshot["version"] == 2
    assert snapshot["files"] == [{
        "id": "legacyfile02", "filename": "legacy.txt",
        "content": "LEGACY-FILE-TEXT", "source_priority": "normal",
        "source_trusted": False, "legacy": True}]
    assert [d["legacy"] for d in snapshot["documents"]] == [False]
    assert [n["legacy"] for n in snapshot["notes"]] == [False]
    assert [w["legacy"] for w in snapshot["webpages"]] == [False]


def _table_counts():
    from backend.api_routes.notebooks_routes import (
        Notebook,
        NotebookNote,
        NotebookSource,
        ProjectNote,
        ProjectWebpage,
    )
    from backend.models import Artifact, ProjectDocument
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            notebooks = list(await db.scalars(select(Notebook.id)))
            docs = list(await db.scalars(select(Artifact.id)))
            notes = list(await db.scalars(select(NotebookNote.id)))
            pages = list(await db.scalars(select(NotebookSource.id)))
            links = list(await db.scalars(select(ProjectDocument.artifact_id)))
            note_links = list(await db.scalars(select(ProjectNote.note_id)))
            page_links = list(await db.scalars(select(ProjectWebpage.source_id)))
            return notebooks, docs, notes, pages, links, note_links, page_links

    return asyncio.run(_run())


def test_legacy_only_sources_import_leaves_no_notebook_behind(client):
    """Decision (c), import side: the drop leaves no empty container.

    A v2 snapshot whose documents/notes/webpages are all legacy (only
    producible by hand or by a foreign exporter) imports with every
    one dropped and counted — and creates no Notebook row, no
    Artifact/NotebookNote/NotebookSource row, and no
    ProjectDocument/ProjectNote/ProjectWebpage link row. Restoring
    them ownerless would have built invisible orphans (no account
    can read a notebook row whose user_id is NULL — every gate is
    strict user_id == caller); the drop must not leave even the
    container they would have lived in.
    """
    h_alice = _auth_headers(client, "alice_endstate")
    snapshot = {
        "version": 2,
        "project": {"name": "Imported legacy sources"},
        "conversations": [],
        "documents": [{"title": "Legacy doc", "content": "DOC-TEXT", "legacy": True}],
        "notes": [{"title": "Legacy note", "content": "NOTE-TEXT",
                   "notebook": "Nb", "notebook_id": "nb-legacy", "legacy": True}],
        "files": [],
        "webpages": [{"filename": "legacy-page.txt", "content": "PAGE-TEXT",
                      "url": "https://example.com/legacy",
                      "notebook": "Web", "notebook_id": "nb-web", "legacy": True}],
        "plan": [],
    }
    r = client.post("/api/projects/import", json=snapshot, headers=h_alice)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["dropped_sources"] == {"documents": 1, "notes": 1, "files": 0, "webpages": 1}
    assert body["sources"] == 0
    notebooks, docs, notes, pages, links, note_links, page_links = _table_counts()
    assert notebooks == []
    assert docs == []
    assert notes == []
    assert pages == []
    assert links == []
    assert note_links == []
    assert page_links == []
