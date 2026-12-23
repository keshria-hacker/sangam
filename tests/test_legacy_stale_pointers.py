"""Stale file pointers split (SG-0094 / SG-0147).

The dangling-links batch (``f11329e``) left four pointer kinds as
recorded residuals: ``CrawlPage.file_id``, workflow-definition JSON
``file_ids``, and ``NotebookNote`` / ``NotebookInsight`` /
``NotebookTransform`` stale pointers. This batch decides each one
explicitly (see RESUME.md and CODEX_PROGRESS.md, recorded BEFORE any
implementation):

* ``CrawlPage.file_id`` — CLEAR on both file-delete paths (owner
  delete and quarantine remove), in the same transaction/commit as
  the file delete. The page row is crawl history (url/title/depth/
  job) and is kept; only the dead pointer is cleared to ``""``,
  the table's existing sentinel for "no indexed document". Match on
  ``file_id`` only, no user predicate: a ``file_id`` is written only
  at crawl creation to a freshly-created file owned by the crawler,
  so rows matching a deleted file's id can only belong to the
  creating job. Both paths guard with a table-existence check
  (``crawl_pages`` is only created when ``crawl_job`` is imported —
  the registration fix moves that import to the top of
  ``knowledge_routes.py`` — so a database built before that may not
  have the table). Quarantine reports the count as
  ``crawl_pages_cleared``.
* Workflow-JSON ``file_ids`` — LEAVE. The retrieve node consumes
  them only through ``rag_visible_file_ids`` (an SQL-existence
  filter), so a dangling id silently yields fewer/no chunks: no
  crash, no stale content. Rewriting every workflow's
  ``definition_json`` on file delete would mutate user-authored JSON
  for zero user-visible gain.
* ``NotebookNote.source_chat_id`` / ``source_message_id`` — LEAVE.
  Provenance, never dereferenced; the note's content is a copy that
  survives the chat delete, and the ids record where the note came
  from — still true history after the chat is gone.
* ``NotebookInsight.source_id`` — LEAVE. Provenance, never
  dereferenced (``save_insight_as_note`` copies ``content`` only);
  the insight's content is a copy that survives its source.
* ``NotebookTransform.source_ids`` — LEAVE. A historical record of
  the inputs a transform ran over, never re-read for execution
  (``_context_entries`` uses the REQUEST's ``source_ids``).

Pre-existing dangling pointers are NOT migrated for any of these
kinds — reads degrade gracefully, locked in by the last test here.

SAFETY: HTTP leg follows test_legacy_chat_delete_notebook_chat_sources.py
(per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports); quarantine leg follows
test_legacy_phase4_quarantine.py (per-test tmp_path SQLite file and
fixture uploads dir, hard guard against the production DB, removal
only against the fixture DB). The workflow test indexes real text
with MiniLM, so it needs --cached-embeddings. No public internet.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import secrets
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.chats_routes  # noqa: E402,F401 — registers chat routes incl. delete
import backend.api_routes.files_routes  # noqa: E402,F401 — registers file routes incl. delete
import backend.api_routes.notebooks_routes as nb_routes  # noqa: E402,F401
import backend.api_routes.workflows_routes  # noqa: E402,F401 — registers workflow routes
import backend.crawl_job  # noqa: E402,F401 — registers crawl tables
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    AsyncSessionLocal,
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.legacy_quarantine import (  # noqa: E402
    compute_review,
    remove_row,
)
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PROD_DB_MARKER = "history/sangam.db"
RETENTION_DAYS = 30
OLD = datetime(2026, 1, 1)  # created long ago: due under a 30-day retention.

FILE_A = "a1b2c3d4e5f6"  # the file that gets deleted
FILE_B = "b2c3d4e5f6a7"  # a surviving file
GHOST_ID = "c3d4e5f6a7b8"  # a never-existing id (pre-existing dangling entry)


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
    the same app — registration only creates the first account, so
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


def _seed_chat(chat_id, owner_id=None, project_id=None, title="seed chat"):
    from backend.models import Chat

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title=title,
                        owner_id=owner_id, project_id=project_id))
            await db.commit()

    asyncio.run(_run())


def _seed_message(message_id, chat_id, role="user", content="hello"):
    from backend.models import Message

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Message(id=message_id, chat_id=chat_id,
                           role=role, content=content))
            await db.commit()

    asyncio.run(_run())


def _seed_upload(file_id, owner_id, extracted_text=None):
    from backend.models import UploadedFile

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id,
                                filename="notes.txt", stored_path="",
                                extension="txt", size_bytes=0,
                                extracted_text=extracted_text))
            await db.commit()

    asyncio.run(_run())


def _seed_crawl_job(job_id, user_id, seed_url="https://example.com/docs"):
    from backend.crawl_job import CrawlJob

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(CrawlJob(id=job_id, user_id=user_id, seed_url=seed_url,
                            status="done", pages_indexed=1))
            await db.commit()

    asyncio.run(_run())


def _seed_crawl_page(page_id, job_id, file_id, url="https://example.com/docs/a"):
    """A crawl page row — seeded in its own commit AFTER the job (and
    the file it points at) exist, so one flush never emits the page
    INSERT first and trips the FK (the exports-batch precedent)."""
    from backend.crawl_job import CrawlPage

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(CrawlPage(id=page_id, job_id=job_id, url=url,
                             parent_url="", depth=0, file_id=file_id,
                             title="Doc A"))
            await db.commit()

    asyncio.run(_run())


def _crawl_page_file_id(page_id):
    from backend.crawl_job import CrawlPage
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(CrawlPage.file_id).where(CrawlPage.id == page_id))

    return asyncio.run(_run())


def _crawl_page_exists(page_id):
    from backend.crawl_job import CrawlPage
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(CrawlPage.id).where(CrawlPage.id == page_id)) is not None

    return asyncio.run(_run())


def _file_exists(file_id):
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(UploadedFile.id).where(UploadedFile.id == file_id)) is not None

    return asyncio.run(_run())


def _make_notebook(client, headers, name="Research"):
    r = client.post("/api/notebooks", json={"name": name, "description": "d"},
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _add_source(client, headers, nb_id, kind, ref, **extra):
    payload = {"kind": kind, "ref": ref, "context_mode": "full"}
    payload.update(extra)
    r = client.post(f"/api/notebooks/{nb_id}/sources", json=payload,
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _mock_complete(monkeypatch, output):
    async def fake(db, messages, max_tokens=2000, user_id=None):
        return output

    monkeypatch.setattr(
        "backend.memory.extract_llm.complete_text", fake)


# ------------------------------------------------------------ HTTP owner delete clears CrawlPage.file_id

def test_owner_delete_clears_crawl_page_file_id(client):
    with client:
        h_alice = _auth_headers(client, "alice_ptr")
        bob_client, h_bob = _second_client(client, "bob_ptr")
        alice_id = _user_id("alice_ptr")
        bob_id = _user_id("bob_ptr")
        _seed_upload(FILE_A, alice_id)
        _seed_upload(FILE_B, bob_id)
        _seed_crawl_job("crawl-aaaaaaaa", alice_id)
        _seed_crawl_job("crawl-bbbbbbbb", bob_id)
        # Two of Alice's pages point at the deleted file; one points
        # at a surviving file is impossible for Alice (her only other
        # file is Bob's) — so her third page is unindexed ("").
        # Bob's page points at his own surviving file.
        _seed_crawl_page("cpg-111111111111", "crawl-aaaaaaaa", FILE_A,
                         url="https://example.com/docs/a")
        _seed_crawl_page("cpg-222222222222", "crawl-aaaaaaaa", FILE_A,
                         url="https://example.com/docs/b")
        _seed_crawl_page("cpg-333333333333", "crawl-aaaaaaaa", "",
                         url="https://example.com/docs/c")
        _seed_crawl_page("cpg-444444444444", "crawl-bbbbbbbb", FILE_B,
                         url="https://example.com/docs/d")
        assert _crawl_page_file_id("cpg-111111111111") == FILE_A
        assert _crawl_page_file_id("cpg-333333333333") == ""
        # The crawl GET echoes the file ids before the delete.
        r = client.get("/api/knowledge/crawls/crawl-aaaaaaaa", headers=h_alice)
        assert r.status_code == 200, r.text
        by_id = {p["id"]: p for p in r.json()["pages"]}
        assert by_id["cpg-111111111111"]["file_id"] == FILE_A
        assert by_id["cpg-333333333333"]["file_id"] == ""
        # Owner delete removes the file.
        r = client.delete(f"/api/files/{FILE_A}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _file_exists(FILE_A) is False
        assert _file_exists(FILE_B) is True
        # Both pages that pointed at the deleted file are cleared to
        # "" — the page rows themselves survive (crawl history) — and
        # the unindexed page and Bob's page are untouched.
        assert _crawl_page_exists("cpg-111111111111") is True
        assert _crawl_page_exists("cpg-222222222222") is True
        assert _crawl_page_file_id("cpg-111111111111") == ""
        assert _crawl_page_file_id("cpg-222222222222") == ""
        assert _crawl_page_file_id("cpg-333333333333") == ""
        assert _crawl_page_file_id("cpg-444444444444") == FILE_B
        # The crawl GET now shows the cleared pointers.
        r = client.get("/api/knowledge/crawls/crawl-aaaaaaaa", headers=h_alice)
        assert r.status_code == 200, r.text
        by_id = {p["id"]: p for p in r.json()["pages"]}
        assert by_id["cpg-111111111111"]["file_id"] == ""
        assert by_id["cpg-222222222222"]["file_id"] == ""
        assert by_id["cpg-333333333333"]["file_id"] == ""
        r = bob_client.get("/api/knowledge/crawls/crawl-bbbbbbbb", headers=h_bob)
        assert r.status_code == 200, r.text
        assert r.json()["pages"][0]["file_id"] == FILE_B


# ------------------------------------------------------------ NotebookNote provenance survives chat delete

def test_chat_delete_leaves_note_provenance_intact(client):
    chat_id = "a1b2c3d4e5f6"
    with client:
        h_alice = _auth_headers(client, "alice_ptr")
        alice_id = _user_id("alice_ptr")
        _seed_chat(chat_id, owner_id=alice_id)
        _seed_message("111111111111", chat_id, content="NOTE-SOURCE-CONTENT-123")
        nb_id = _make_notebook(client, h_alice)
        r = client.post(f"/api/notebooks/{nb_id}/notes/from-chat",
                        json={"chat_id": chat_id, "message_id": "111111111111"},
                        headers=h_alice)
        assert r.status_code == 201, r.text
        note = r.json()
        assert note["content"] == "NOTE-SOURCE-CONTENT-123"
        assert note["source_chat_id"] == chat_id
        assert note["source_message_id"] == "111111111111"
        note_id = note["id"]
        # Owner delete removes the chat (and its messages).
        r = client.delete(f"/api/chats/{chat_id}", headers=h_alice)
        assert r.status_code == 204, r.text
        # The note survives with its content AND its provenance
        # pointers intact — the ids record where the note came from,
        # and nothing dereferences them, so there is no dead pointer
        # to clear. The notebook still loads.
        r = client.get(f"/api/notebooks/{nb_id}/notes/{note_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["content"] == "NOTE-SOURCE-CONTENT-123"
        assert r.json()["source_chat_id"] == chat_id
        assert r.json()["source_message_id"] == "111111111111"
        r = client.get(f"/api/notebooks/{nb_id}/notes", headers=h_alice)
        assert r.status_code == 200, r.text
        assert [n["id"] for n in r.json()["notes"]] == [note_id]
        r = client.get(f"/api/notebooks/{nb_id}", headers=h_alice)
        assert r.status_code == 200, r.text


# ------------------------------------------------------------ NotebookInsight / NotebookTransform provenance survives source delete

def test_source_delete_leaves_insight_and_transform_provenance_intact(client, monkeypatch):
    _mock_complete(monkeypatch, "TRANSFORM-OUTPUT-XYZ")
    with client:
        h_alice = _auth_headers(client, "alice_ptr")
        alice_id = _user_id("alice_ptr")
        _seed_upload(FILE_A, alice_id)
        nb_id = _make_notebook(client, h_alice)
        src = _add_source(client, h_alice, nb_id, "file", FILE_A)
        source_id = src["id"]
        r = client.post(f"/api/notebooks/{nb_id}/transforms",
                        json={"name": "Summarize", "prompt": "Summarize this",
                              "source_ids": [source_id]}, headers=h_alice)
        assert r.status_code == 201, r.text
        assert r.json()["transform"]["output"] == "TRANSFORM-OUTPUT-XYZ"
        assert r.json()["transform"]["source_ids"] == [source_id]
        r = client.get(f"/api/notebooks/{nb_id}/insights", headers=h_alice)
        assert r.status_code == 200, r.text
        insights = r.json()["insights"]
        assert len(insights) == 1
        assert insights[0]["source_id"] == source_id
        assert insights[0]["content"] == "TRANSFORM-OUTPUT-XYZ"
        insight_id = insights[0]["id"]
        # Owner delete of the file deletes the kind="file" source row
        # (the Phase 1 follow-up precedent).
        r = client.delete(f"/api/files/{FILE_A}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _file_exists(FILE_A) is False
        r = client.get(f"/api/notebooks/{nb_id}/sources", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["sources"] == []
        # The transform and the insight survive with their source
        # pointers intact — the stored ids are the transform's input
        # record and the insight's origin record, never re-read for
        # execution, and both outputs are copies that survive the
        # source. Save-as-note still works off the copied content.
        r = client.get(f"/api/notebooks/{nb_id}/transforms", headers=h_alice)
        assert r.status_code == 200, r.text
        transforms = r.json()["transforms"]
        assert len(transforms) == 1
        # FIX34-D light list omits prompt/source_ids; the stored
        # provenance row itself must still carry the pointer intact.
        assert "source_ids" not in transforms[0]
        assert transforms[0]["output"] == "TRANSFORM-OUTPUT-XYZ"

        async def _stored_source_ids():
            import json

            from sqlalchemy import select

            from backend.models import NotebookTransform
            async with AsyncSessionLocal() as db:
                row = (await db.execute(
                    select(NotebookTransform)
                    .where(NotebookTransform.id == transforms[0]["id"])
                )).scalar_one()
                return json.loads(row.source_ids or "[]")

        assert asyncio.run(_stored_source_ids()) == [source_id]
        r = client.get(f"/api/notebooks/{nb_id}/insights", headers=h_alice)
        assert r.status_code == 200, r.text
        insights = r.json()["insights"]
        assert len(insights) == 1
        assert insights[0]["source_id"] == source_id
        assert insights[0]["content"] == "TRANSFORM-OUTPUT-XYZ"
        r = client.post(
            f"/api/notebooks/{nb_id}/insights/{insight_id}/save-as-note",
            headers=h_alice)
        assert r.status_code == 201, r.text
        assert r.json()["content"] == "TRANSFORM-OUTPUT-XYZ"


# ------------------------------------------------------------ workflow file_ids degrade via the visibility filter

def _seed_indexed_file(file_id, kind, owner_id, text):
    """Insert an UploadedFile row and index its distinctive text in
    real Chroma (the test_legacy_rag_retrieval.py pattern)."""
    from backend.models import UploadedFile

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id,
                                filename=f"{kind}.txt", stored_path="",
                                extension="txt", size_bytes=0,
                                extracted_text=text))
            await db.commit()

    asyncio.run(_run())
    from backend import rag

    assert rag.index_document(file_id, text, f"{kind}.txt") > 0


def _make_workflow(client, headers, file_ids):
    definition = {
        "nodes": [{"id": "ret", "type": "retrieve",
                   "config": {"query": "{{input.q}}", "top_k": 5,
                              "file_ids": file_ids}}],
        "edges": [],
    }
    # Born off by default; this journey runs it, so the
    # owner switches it on explicitly at create.
    r = client.post("/api/workflows",
                    json={"name": "Ptr workflow", "definition": definition,
                          "trigger": "manual", "enabled": True},
                    headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _citation_file_ids(run):
    """Every citation file id in a run's outputs and node results."""
    found = set()
    for section in (run.get("output") or {}, run.get("node_results") or {}):
        for value in section.values():
            if isinstance(value, list):
                for item in value:
                    if isinstance(item, dict) and item.get("file_id"):
                        found.add(item["file_id"])
            elif isinstance(value, dict):
                inner = value.get("output")
                if isinstance(inner, list):
                    for item in inner:
                        if isinstance(item, dict) and item.get("file_id"):
                            found.add(item["file_id"])
    return found


def test_workflow_retrieve_with_deleted_file_returns_surviving_chunks_only(client):
    with client:
        h_alice = _auth_headers(client, "alice_ptr")
        alice_id = _user_id("alice_ptr")
        _seed_indexed_file(FILE_A, "axolotl", alice_id,
                           ("axolotl river stone " * 80).strip())
        _seed_indexed_file(FILE_B, "quokka", alice_id,
                           ("quokka forest leaf " * 80).strip())
        wf = _make_workflow(client, h_alice, [FILE_A, FILE_B])
        wf_id = wf["id"]
        # Owner delete removes the axolotl file (and its chunks).
        r = client.delete(f"/api/files/{FILE_A}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _file_exists(FILE_A) is False
        assert _file_exists(FILE_B) is True
        # The workflow run succeeds: the dangling id is filtered by
        # rag_visible_file_ids, so only the surviving file's chunks
        # come back — no crash, no stale content. The definition is
        # left untouched: the deleted id stays listed until the owner
        # edits the workflow.
        r = client.post(f"/api/workflows/{wf_id}/run",
                        json={"input": {"q": "quokka"}}, headers=h_alice)
        assert r.status_code == 202, r.text
        run = r.json()
        import time as _time

        for _ in range(50):
            run = client.get(f"/api/workflows/{wf_id}/runs/{run['id']}", headers=h_alice).json()
            if run["status"] in ("succeeded", "failed"):
                break
            _time.sleep(0.2)
        assert run["status"] == "succeeded", run
        assert run["error"] is None
        assert _citation_file_ids(run) == {FILE_B}
        r = client.get(f"/api/workflows/{wf_id}", headers=h_alice)
        assert r.status_code == 200, r.text
        nodes = r.json()["definition"]["nodes"]
        assert nodes[0]["config"]["file_ids"] == [FILE_A, FILE_B]


# ------------------------------------------------------------ graceful degradation (no delete)

def test_pre_existing_dangling_crawl_page_still_degrades_gracefully(client):
    """A crawl page referencing a never-existing file id (a file
    deleted by an earlier batch, before the clear existed) still
    renders in the crawl GET with the id echoed — no crash, and no
    migration cleans it up in this batch."""
    with client:
        h_alice = _auth_headers(client, "alice_ptr")
        alice_id = _user_id("alice_ptr")
        assert _file_exists(GHOST_ID) is False
        _seed_crawl_job("crawl-aaaaaaaa", alice_id)
        _seed_crawl_page("cpg-111111111111", "crawl-aaaaaaaa", GHOST_ID,
                         url="https://example.com/docs/ghost")
        r = client.get("/api/knowledge/crawls/crawl-aaaaaaaa", headers=h_alice)
        assert r.status_code == 200, r.text
        pages = r.json()["pages"]
        assert len(pages) == 1
        assert pages[0]["file_id"] == GHOST_ID
        assert pages[0]["url"] == "https://example.com/docs/ghost"


# ------------------------------------------------------------ quarantine remove

def _bind_test_db(tmp_path):
    from backend.config import settings
    from backend.database import reset_engine_for_testing

    db = tmp_path / "legacy.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"
    return db


def _seed_quarantine(tmp_path, db):
    """Minimal fixture for the quarantine leg: an ownerless crawl
    file (due for removal) with two crawl pages pointing at it, a
    surviving owned file with one page, and the plain placeholder
    file the no-references test removes. The crawl job is owned —
    the legacy shape is an ownerless file from a pre-Phase-1 crawl,
    not an ownerless job."""
    import backend.security_guardrails  # noqa: F401 — registers security_audit table
    from backend.models import UploadedFile, User

    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True)

    async def _run():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSessionLocal() as s:
            s.add_all([
                User(id="aliceuser01", username="alice",
                     password_salt="s", password_hash="h"),
                User(id="bobuser0001", username="bob",
                     password_salt="s", password_hash="h"),
            ])
            await s.commit()
            s.add_all([
                UploadedFile(id="ufcrawl00001", owner_id=None,
                             filename="crawled.txt", stored_path="",
                             extension=".txt", size_bytes=0, created_at=OLD),
                UploadedFile(id="ufowned00001", owner_id="aliceuser01",
                             filename="owned.txt", stored_path="",
                             extension=".txt", size_bytes=0, created_at=OLD),
                UploadedFile(id="ufoldplain01", owner_id=None,
                             filename="plain.txt", stored_path="",
                             extension=".txt", size_bytes=0, created_at=OLD),
            ])
            await s.commit()
            from backend.crawl_job import CrawlJob, CrawlPage

            s.add_all([
                CrawlJob(id="crawl-aaaaaaaa", user_id="aliceuser01",
                         seed_url="https://example.com/docs",
                         status="done", pages_indexed=3),
            ])
            await s.commit()
            s.add_all([
                CrawlPage(id="cpg-111111111111", job_id="crawl-aaaaaaaa",
                          url="https://example.com/docs/a", parent_url="",
                          depth=0, file_id="ufcrawl00001", title="Doc A"),
                CrawlPage(id="cpg-222222222222", job_id="crawl-aaaaaaaa",
                          url="https://example.com/docs/b", parent_url="",
                          depth=0, file_id="ufcrawl00001", title="Doc B"),
                CrawlPage(id="cpg-333333333333", job_id="crawl-aaaaaaaa",
                          url="https://example.com/docs/c", parent_url="",
                          depth=0, file_id="ufowned00001", title="Doc C"),
            ])
            await s.commit()
        await engine.dispose()

    asyncio.run(_run())
    return uploads


@pytest.fixture
def qseeded(tmp_path):
    db = _bind_test_db(tmp_path)
    uploads = _seed_quarantine(tmp_path, db)
    return db, uploads


def _qreview(qseeded):
    db, uploads = qseeded
    return compute_review(db, retention_days=RETENTION_DAYS,
                          uploads_dir=uploads)


def _db_rows(db, sql, params=()):
    conn = sqlite3.connect(str(db))
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def test_quarantine_remove_clears_crawl_page_file_id(qseeded):
    db, uploads = qseeded
    report = _qreview(qseeded)
    items = {(r["category"], r["row_id"]): r for r in report["items"]}
    assert ("uploaded_files", "ufcrawl00001") in items
    assert items[("uploaded_files", "ufcrawl00001")]["eligible"] is True
    assert items[("uploaded_files", "ufcrawl00001")]["removable"] is True
    assert ("uploaded_files", "ufowned00001") not in items
    assert _db_rows(
        db, "SELECT file_id FROM crawl_pages WHERE id = 'cpg-111111111111'") == [
        ("ufcrawl00001",)]
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufcrawl00001", retention_days=RETENTION_DAYS,
                        confirm=True, uploads_dir=uploads)
    assert result["crawl_pages_cleared"] == 2
    assert _db_rows(
        db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufcrawl00001'") == [(0,)]
    # Both pages that pointed at the removed file are cleared to ""
    # — the page rows themselves survive — and the page pointing at
    # the surviving file is untouched.
    assert _db_rows(
        db, "SELECT file_id FROM crawl_pages WHERE id = 'cpg-111111111111'") == [("",)]
    assert _db_rows(
        db, "SELECT file_id FROM crawl_pages WHERE id = 'cpg-222222222222'") == [("",)]
    assert _db_rows(
        db, "SELECT file_id FROM crawl_pages WHERE id = 'cpg-333333333333'") == [
        ("ufowned00001",)]
    # Exactly one audit row still written; the surviving file is untouched.
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    assert _db_rows(
        db, "SELECT action FROM security_audit") == [
        ("legacy.quarantine.remove",)]
    assert _db_rows(
        db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufowned00001'") == [(1,)]


def test_quarantine_remove_file_without_crawl_pages_reports_zero(qseeded):
    db, uploads = qseeded
    report = _qreview(qseeded)
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldplain01", retention_days=RETENTION_DAYS,
                        confirm=True, uploads_dir=uploads)
    assert result["crawl_pages_cleared"] == 0
    assert _db_rows(
        db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldplain01'") == [(0,)]
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    # Every crawl page is untouched.
    assert _db_rows(
        db, "SELECT file_id FROM crawl_pages WHERE id = 'cpg-111111111111'") == [
        ("ufcrawl00001",)]
    assert _db_rows(
        db, "SELECT file_id FROM crawl_pages WHERE id = 'cpg-333333333333'") == [
        ("ufowned00001",)]
