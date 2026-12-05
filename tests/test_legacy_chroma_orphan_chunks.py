"""Chroma orphan chunks after file/chat removal (SG-0094 / SG-0147).

Decided 2026-12-04 (option A, split by path — see RESUME.md "December 4
Chroma orphan chunks decision"):

* HTTP owner delete already deletes chunks inline and fails closed
  with 503 ``file_cleanup_pending`` when the store is down (the file
  stays ``deletion_pending`` and the delete is retryable) — best-effort
  was rejected because it would silently create orphans on the path
  that today creates none. Locked in here.
* The quarantine operator CLI cannot reach Chroma (stdlib-only), so
  ``remove_row`` leaves chunks behind and says so
  (``chunks_removed: False`` + a ``chunks_note`` naming the sweep).
  Locked in here.
* ``scripts/prune_orphan_chunks.py`` is the operator step: it deletes
  chunks whose ``file_id`` matches no ``uploaded_files`` row (dry run
  without ``--confirm``), never touching live or ``deletion_pending``
  files' chunks. Locked in here.
* Orphan chunks are unreachable from every retrieval site (the audit
  proves it: all four call sites select ``file_ids`` by SQL first
  through ``rag_visibility.py``), so the sweep's deletion is safe.
  Locked in here with seeded orphans.
* Chat delete deletes no file rows, so it creates no orphans: an
  attached file's chunks stay retrievable after its chat is gone.
  Locked in here.

SAFETY: same pattern as test_legacy_rag_retrieval.py — per-test
tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1 before backend
imports. No public internet.
"""
from __future__ import annotations

import asyncio
import importlib
import importlib.util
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

import backend.api_routes.files_routes as files_routes  # noqa: E402,F401
import backend.api_routes.chats_routes  # noqa: E402,F401 — registers chat routes incl. delete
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
RETENTION_DAYS = 30
OLD = datetime(2026, 1, 1)  # created long ago: due under a 30-day retention.

FILE_A = "a1b2c3d4e5f6"  # the file that gets deleted
FILE_B = "b2c3d4e5f6a7"  # a surviving file
ORPHAN_ID = "c3d4e5f6a7b8"  # chunks with no uploaded_files row
PENDING_ID = "d4e5f6a7b8c9"  # deletion_pending row: never swept

# Distinctive texts: one repeated token phrase per file, so retrieval
# can only match the intended file.
TEXTS = {
    "a": "quokka marsupial pouch hopping ",
    "b": "axolotl salamander gills regenerating ",
    "orphan": "zorblax quasar nebula drifting ",
    "pending": "capybara rodent semiaquatic grazing ",
}
QUERIES = {"a": "quokka", "b": "axolotl", "orphan": "zorblax", "pending": "capybara"}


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
    """Second account on its own TestClient (own cookie jar) over the
    same app — registration only creates the first account, so seed
    the user directly in the DB, then log in."""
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


def _seed_file(file_id, key, owner_id=None, deletion_pending=False):
    """Insert an UploadedFile row directly and index its distinctive
    text in real Chroma."""
    from backend.models import UploadedFile

    text = (TEXTS[key] * 80).strip()

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id,
                                filename=f"{key}.txt", stored_path="",
                                extension="txt", size_bytes=0,
                                extracted_text=text,
                                deletion_pending=deletion_pending))
            await db.commit()

    asyncio.run(_run())
    import backend.rag as rag

    assert rag.index_document(file_id, text, f"{key}.txt") > 0


def _seed_orphan_chunks(file_id, key):
    """Index chunks for a file_id with NO uploaded_files row."""
    import backend.rag as rag

    text = (TEXTS[key] * 80).strip()
    assert rag.index_document(file_id, text, f"{key}.txt") > 0


def _chunk_file_ids():
    import backend.rag as rag

    counts = rag.list_chunk_file_ids()
    assert counts is not None, "Chroma store unreachable in test"
    return counts


def _file_row(file_id):
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(UploadedFile).where(UploadedFile.id == file_id))

    return asyncio.run(_run())


def _retrieve_ids(client, headers, query, file_ids=None):
    params = {"q": query}
    if file_ids:
        params["file_ids"] = ",".join(file_ids)
    r = client.get("/api/knowledge/retrieve", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return {res["citation"]["file_id"] for res in r.json()["results"]}


def _rag_visible_ids(user_id, candidate_ids=None):
    from backend.rag_visibility import rag_visible_file_ids

    async def _run():
        async with AsyncSessionLocal() as db:
            return await rag_visible_file_ids(db, user_id, candidate_ids)

    return asyncio.run(_run())


def _seed_chat(chat_id, owner_id=None, title="seed chat"):
    from backend.models import Chat

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title=title,
                        owner_id=owner_id))
            await db.commit()

    asyncio.run(_run())


def _seed_message(message_id, chat_id, file_ids=None, content="hello"):
    from backend.models import Message

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Message(id=message_id, chat_id=chat_id,
                           role="user", content=content, file_ids=file_ids))
            await db.commit()

    asyncio.run(_run())


# ------------------------------------------------------------ HTTP owner delete

def test_owner_delete_removes_chunks_only_for_deleted_file(client):
    with client:
        h_alice = _auth_headers(client, "alice_chunks")
        alice_id = _user_id("alice_chunks")
        _seed_file(FILE_A, "a", owner_id=alice_id)
        _seed_file(FILE_B, "b", owner_id=alice_id)
        assert set(_chunk_file_ids()) == {FILE_A, FILE_B}
        r = client.delete(f"/api/files/{FILE_A}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _file_row(FILE_A) is None
        # The deleted file's chunks are gone from the collection;
        # the surviving file's chunks are untouched.
        assert set(_chunk_file_ids()) == {FILE_B}
        assert _retrieve_ids(client, h_alice, "quokka", [FILE_A]) == set()
        assert _retrieve_ids(client, h_alice, "axolotl", [FILE_B]) == {FILE_B}


def test_owner_delete_chroma_outage_503_then_retry_succeeds(client, monkeypatch):
    import backend.rag as rag

    with client:
        h_alice = _auth_headers(client, "alice_outage")
        alice_id = _user_id("alice_outage")
        _seed_file(FILE_A, "a", owner_id=alice_id)
        _seed_file(FILE_B, "b", owner_id=alice_id)
        # The store is down at delete time: chunk deletion fails.
        monkeypatch.setattr(files_routes, "delete_document_chunks",
                            lambda file_id: False)
        r = client.delete(f"/api/files/{FILE_A}", headers=h_alice)
        assert r.status_code == 503, r.text
        assert "file_cleanup_pending" in r.text
        # Fail-closed: the row survives in deletion_pending (invisible
        # to every retrieval path) and its chunks are intact.
        row = _file_row(FILE_A)
        assert row is not None and row.deletion_pending is True
        assert set(_chunk_file_ids()) == {FILE_A, FILE_B}
        assert _retrieve_ids(client, h_alice, "quokka", [FILE_A]) == set()
        # The store recovers: the retry succeeds and the chunks go.
        monkeypatch.setattr(files_routes, "delete_document_chunks",
                            rag.delete_document_chunks)
        r = client.delete(f"/api/files/{FILE_A}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _file_row(FILE_A) is None
        assert set(_chunk_file_ids()) == {FILE_B}


def test_delete_document_chunks_returns_false_when_store_unavailable(monkeypatch):
    import backend.rag as rag

    def _boom():
        raise RuntimeError("chroma down")

    monkeypatch.setattr(rag, "_get_collection", _boom)
    assert rag.delete_document_chunks("whatever") is False
    # And the list helper fails loudly (None), never "0 orphans".
    assert rag.list_chunk_file_ids() is None


# ------------------------------------------------------------ orphan unreachability

def test_orphan_chunks_unreachable_from_every_retrieval_site(client):
    with client:
        h_alice = _auth_headers(client, "alice_orphan")
        alice_id = _user_id("alice_orphan")
        _seed_file(FILE_B, "b", owner_id=alice_id)
        _seed_orphan_chunks(ORPHAN_ID, "orphan")
        assert ORPHAN_ID in _chunk_file_ids()
        # The shared selection — the same one the chat-stream and
        # workflow retrieve legs use — never selects the orphan id,
        # explicitly or in the global sweep.
        assert _rag_visible_ids(alice_id, [ORPHAN_ID]) == []
        assert ORPHAN_ID not in _rag_visible_ids(alice_id)
        # The endpoint agrees, both legs.
        assert _retrieve_ids(client, h_alice, "zorblax",
                             [ORPHAN_ID]) == set()
        assert ORPHAN_ID not in _retrieve_ids(client, h_alice, "zorblax")
        # The live file is unaffected by the orphan's presence.
        assert _retrieve_ids(client, h_alice, "axolotl",
                             [FILE_B]) == {FILE_B}


# ------------------------------------------------------------ chat delete creates no orphans

def test_chat_delete_leaves_attached_file_chunks_retrievable(client):
    with client:
        h_alice = _auth_headers(client, "alice_chatdel")
        alice_id = _user_id("alice_chatdel")
        _seed_file(FILE_A, "a", owner_id=alice_id)
        _seed_chat("chat00000001", owner_id=alice_id)
        _seed_message("111111111111", "chat00000001", file_ids=FILE_A)
        r = client.delete("/api/chats/chat00000001", headers=h_alice)
        assert r.status_code == 204, r.text
        # Chat delete deletes no file rows, so no chunks are orphaned:
        # the attached file survives, chunks and all.
        assert _file_row(FILE_A) is not None
        assert FILE_A in _chunk_file_ids()
        assert _retrieve_ids(client, h_alice, "quokka",
                             [FILE_A]) == {FILE_A}


# ------------------------------------------------------------ quarantine remove + sweep

def _bind_quarantine_db(tmp_path):
    """Sync SQLite fixture for remove_row, the
    test_legacy_file_delete_link_cleanup.py pattern: bind the settings
    URL at the tmp db, create all tables, seed one ownerless file."""
    db = tmp_path / "legacy.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{db}"
    reset_engine_for_testing()
    assert PROD_DB_MARKER not in str(settings.DATABASE_URL), "SAFETY ABORT"

    async def _run():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with AsyncSessionLocal() as s:
            from backend.models import UploadedFile
            s.add(UploadedFile(id=FILE_A, owner_id=None,
                               filename="old.txt", stored_path="",
                               extension="txt", size_bytes=0,
                               extracted_text=(TEXTS["a"] * 80).strip(),
                               created_at=OLD))
            await s.commit()
        await engine.dispose()

    asyncio.run(_run())
    return db


def _reload_rag(tmp_path):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    return rag_mod


def test_quarantine_remove_leaves_chunks_and_reports_sweep(tmp_path):
    from backend.legacy_quarantine import compute_review, remove_row

    db = _bind_quarantine_db(tmp_path)
    rag = _reload_rag(tmp_path)
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    assert rag.index_document(FILE_A, (TEXTS["a"] * 80).strip(), "old.txt") > 0
    assert FILE_A in _chunk_file_ids()
    report = compute_review(db, retention_days=RETENTION_DAYS,
                            uploads_dir=tmp_path / "uploads")
    item = next(i for i in report["items"]
                if i["category"] == "uploaded_files" and i["row_id"] == FILE_A)
    assert item["eligible"] and item["removable"]
    result = remove_row(db, report, category="uploaded_files", row_id=FILE_A,
                        retention_days=RETENTION_DAYS, confirm=True)
    # The row is gone — but the CLI cannot reach Chroma, so the chunks
    # stay, and the result says so instead of pretending otherwise.
    assert result["removed"]["row_id"] == FILE_A
    assert result["chunks_removed"] is False
    assert "prune_orphan_chunks.py" in (result["chunks_note"] or "")
    assert FILE_A in _chunk_file_ids()
    # The audit row is still the record of the removal.
    conn = sqlite3.connect(str(db))
    try:
        assert conn.execute(
            "SELECT COUNT(*) FROM security_audit "
            "WHERE action = 'legacy.quarantine.remove'"
        ).fetchone()[0] == 1
        assert conn.execute(
            "SELECT COUNT(*) FROM uploaded_files WHERE id = ?", (FILE_A,)
        ).fetchone()[0] == 0
    finally:
        conn.close()


def _load_sweep_script():
    spec = importlib.util.spec_from_file_location(
        "prune_orphan_chunks", _ROOT / "scripts" / "prune_orphan_chunks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _seed_sweep_db(tmp_path):
    db = tmp_path / "sweep.db"
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "CREATE TABLE uploaded_files "
            "(id TEXT PRIMARY KEY, deletion_pending INTEGER NOT NULL DEFAULT 0)")
        conn.execute("INSERT INTO uploaded_files (id) VALUES (?)", (FILE_B,))
        conn.execute(
            "INSERT INTO uploaded_files (id, deletion_pending) VALUES (?, 1)",
            (PENDING_ID,))
        conn.commit()
    finally:
        conn.close()
    return db


def test_sweep_dry_run_then_confirm_deletes_only_orphans(tmp_path):
    sweep = _load_sweep_script()
    rag = _reload_rag(tmp_path)
    db = _seed_sweep_db(tmp_path)
    # Live file B, orphan chunks (no row), deletion_pending chunks.
    assert rag.index_document(FILE_B, (TEXTS["b"] * 80).strip(), "b.txt") > 0
    assert rag.index_document(ORPHAN_ID, (TEXTS["orphan"] * 80).strip(), "orphan.txt") > 0
    assert rag.index_document(PENDING_ID, (TEXTS["pending"] * 80).strip(), "pending.txt") > 0
    assert set(_chunk_file_ids()) == {FILE_B, ORPHAN_ID, PENDING_ID}
    # Dry run: reports the orphan, deletes nothing.
    summary = sweep.prune_orphan_chunks(db, chroma_dir=tmp_path / "chroma",
                                        confirm=False)
    assert summary["orphan_file_ids"] == [ORPHAN_ID]
    assert summary["deleted_chunks"] == 0
    assert set(_chunk_file_ids()) == {FILE_B, ORPHAN_ID, PENDING_ID}
    # Confirm: deletes exactly the orphan's chunks.
    summary = sweep.prune_orphan_chunks(db, chroma_dir=tmp_path / "chroma",
                                        confirm=True)
    assert summary["deleted_file_ids"] == [ORPHAN_ID]
    assert summary["deleted_chunks"] > 0
    assert summary["skipped_live"] == [] and summary["failed"] == []
    assert set(_chunk_file_ids()) == {FILE_B, PENDING_ID}
    # Second run: nothing left to prune.
    summary = sweep.prune_orphan_chunks(db, chroma_dir=tmp_path / "chroma",
                                        confirm=True)
    assert summary["orphan_file_ids"] == [] and summary["deleted_chunks"] == 0


def test_sweep_refuses_database_without_uploaded_files_table(tmp_path):
    sweep = _load_sweep_script()
    _reload_rag(tmp_path)
    db = tmp_path / "empty.db"
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("CREATE TABLE other (id TEXT)")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(sweep.PruneError):
        sweep.prune_orphan_chunks(db, chroma_dir=tmp_path / "chroma",
                                  confirm=True)


def test_sweep_refuses_missing_database_file(tmp_path):
    sweep = _load_sweep_script()
    _reload_rag(tmp_path)
    with pytest.raises(sweep.PruneError):
        sweep.prune_orphan_chunks(tmp_path / "nope.db",
                                  chroma_dir=tmp_path / "chroma",
                                  confirm=True)
