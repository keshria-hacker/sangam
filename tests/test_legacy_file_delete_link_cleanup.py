"""Dangling-links batch (SG-0094 / SG-0147).

Deleting an ``UploadedFile`` row left two kinds of dangling links
behind:

* ``ProjectFile`` rows — but those need no code change: the
  (``project_id``, ``file_id``) FKs are both ``ON DELETE CASCADE``
  (``models.py``), so the file-row delete already removes every
  account's link rows on both delete paths (the app engine sets
  ``PRAGMA foreign_keys=ON`` per connection, ``database.py``; the
  quarantine CLI sets it explicitly). These tests lock that in.
* ``Message.file_ids`` — a comma-separated string with no FK, so
  BOTH delete paths left the id dangling in surviving messages.
  Both paths now strip it: ``DELETE /files/{id}``
  (``delete_owned_upload``, ``files_routes.py``) and the quarantine
  operator CLI (``remove_row()``, ``legacy_quarantine.py``).

Strip decision (recorded in both code comments): strip the id from
EVERY message, all accounts, in the same transaction/commit as the
file delete. The id is a pointer to the deleter's file, not the
other account's content — the message text is untouched, only a
dead pointer is removed; leaving it gives the other account a
broken attachment button that 404s (the recorded degradation, not
a feature); and it is consistent with ``ProjectFile``, whose FK
cascade already deletes other accounts' links on file delete. The
HTTP deleter-only precedent for ``NotebookSource`` cleanup does NOT
apply here because that precedent protects the other account's own
content (``NotebookSource`` summary_text/context_mode), while a
``file_ids`` entry contains no content of its own. Format: split on
",", drop exact matches of the 12-hex id (and drop empty fragments
so a legacy "" or "a,,b" cannot leave "" ids behind), write back
",".join(kept) or None — preserving the NULL-empty invariant.
Rows are matched with the delimiter-based
``instr(',' || file_ids || ',', ',' || :fid || ',') > 0`` predicate
(the ``rag_visibility.py`` precedent), never bare LIKE. The
quarantine result reports the count as ``messages_updated``,
following the ``messages_removed`` / ``notebook_sources_removed``
precedent.

Pre-existing dangling ids (files deleted by earlier batches) are
NOT cleaned by any migration in this batch — reads still degrade
gracefully (404 preview), locked in by the last test here.

SAFETY: HTTP leg follows test_legacy_chat_delete_notebook_chat_sources.py
(per-test tmp_path SQLite file + fresh ChromaDB dir, TEST_MODE=1
before backend imports); quarantine leg follows
test_legacy_phase4_quarantine.py (per-test tmp_path SQLite file and
fixture uploads dir, hard guard against the production DB, removal
only against the fixture DB). No public internet.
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

import backend.api_routes.chats_routes  # noqa: E402,F401 — registers chat routes
import backend.api_routes.files_routes  # noqa: E402,F401 — registers file routes incl. delete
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
FILE_B = "b2c3d4e5f6a7"  # a surviving file referenced by the same messages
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


def _seed_project(project_id, user_id, name="project"):
    from backend.models import Project

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Project(id=project_id, user_id=user_id, name=name))
            await db.commit()

    asyncio.run(_run())


def _seed_upload(file_id, owner_id):
    from backend.models import UploadedFile

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(UploadedFile(id=file_id, owner_id=owner_id,
                                filename="notes.txt", stored_path="",
                                extension="txt", size_bytes=0))
            await db.commit()

    asyncio.run(_run())


def _seed_project_file(project_id, file_id):
    """Link a file into a project — seeded in its own commit AFTER
    the file (and project) exist, so one flush never emits the link
    INSERT first and trips the FK (the exports-batch precedent)."""
    from backend.models import ProjectFile

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(ProjectFile(project_id=project_id, file_id=file_id))
            await db.commit()

    asyncio.run(_run())


def _seed_chat(chat_id, owner_id=None, project_id=None, title="seed chat"):
    from backend.models import Chat

    async def _run():
        async with AsyncSessionLocal() as db:
            db.add(Chat(id=chat_id, title=title,
                        owner_id=owner_id, project_id=project_id))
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


def _message_file_ids(message_id):
    from backend.models import Message
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(Message.file_ids).where(Message.id == message_id))

    return asyncio.run(_run())


def _file_exists(file_id):
    from backend.models import UploadedFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            return await db.scalar(
                select(UploadedFile.id).where(UploadedFile.id == file_id)) is not None

    return asyncio.run(_run())


def _project_file_rows(file_id=None):
    from backend.models import ProjectFile
    from sqlalchemy import select

    async def _run():
        async with AsyncSessionLocal() as db:
            q = select(ProjectFile.project_id, ProjectFile.file_id)
            if file_id is not None:
                q = q.where(ProjectFile.file_id == file_id)
            return [(r[0], r[1]) for r in (await db.execute(q)).all()]

    return asyncio.run(_run())


def _reload_file_ids(client, headers, chat_id, message_id):
    r = client.get(f"/api/chats/{chat_id}", headers=headers)
    assert r.status_code == 200, r.text
    for message in r.json()["messages"]:
        if message["id"] == message_id:
            return message["file_ids"]
    raise AssertionError(f"message {message_id} missing from chat reload")


# ------------------------------------------------------------ HTTP owner delete

def test_owner_delete_strips_file_ids_on_both_accounts_and_cascades_project_files(client):
    with client:
        h_alice = _auth_headers(client, "alice_links")
        bob_client, h_bob = _second_client(client, "bob_links")
        alice_id = _user_id("alice_links")
        bob_id = _user_id("bob_links")
        _seed_project("proj00000001", alice_id, "Alice project")
        _seed_project("proj00000002", bob_id, "Bob project")
        _seed_upload(FILE_A, alice_id)
        _seed_upload(FILE_B, alice_id)
        # ProjectFile links: the deleted file is linked into BOTH
        # accounts' projects; the surviving file is linked into
        # Alice's project too.
        _seed_project_file("proj00000001", FILE_A)
        _seed_project_file("proj00000002", FILE_A)
        _seed_project_file("proj00000001", FILE_B)
        _seed_chat("chat00000001", owner_id=alice_id)
        _seed_chat("chat00000002", owner_id=bob_id)
        # Alice's own messages: one keeps the surviving id in order,
        # one becomes empty (NULL), one carries a legacy empty
        # fragment that must not survive the strip.
        _seed_message("111111111111", "chat00000001",
                      file_ids=f"{FILE_A},{FILE_B}", content="both ids")
        _seed_message("222222222222", "chat00000001",
                      file_ids=FILE_A, content="only deleted id")
        _seed_message("333333333333", "chat00000001",
                      file_ids=f"{FILE_A},,{FILE_B}", content="empty fragment")
        # Bob's message references Alice's file too (cross-account —
        # no gate at file_ids write time). The strip must reach it.
        _seed_message("444444444444", "chat00000002",
                      file_ids=f"{FILE_B},{FILE_A}", content="bob both ids")
        assert _message_file_ids("111111111111") == f"{FILE_A},{FILE_B}"
        assert _project_file_rows(FILE_A) == [
            ("proj00000001", FILE_A), ("proj00000002", FILE_A)]
        # The attachment is reachable before the delete.
        r = client.get(f"/api/chats/chat00000001/messages/111111111111"
                       f"/attachments/{FILE_A}", headers=h_alice)
        assert r.status_code == 200, r.text
        # Owner delete removes the file.
        r = client.delete(f"/api/files/{FILE_A}", headers=h_alice)
        assert r.status_code == 204, r.text
        assert _file_exists(FILE_A) is False
        assert _file_exists(FILE_B) is True
        # file_ids stripped on BOTH accounts' messages, in order,
        # with the NULL-empty invariant preserved.
        assert _message_file_ids("111111111111") == FILE_B
        assert _message_file_ids("222222222222") is None
        assert _message_file_ids("333333333333") == FILE_B
        assert _message_file_ids("444444444444") == FILE_B
        # ProjectFile rows for the deleted file are gone on both
        # accounts' projects (FK cascade); the surviving file's link
        # is untouched.
        assert _project_file_rows(FILE_A) == []
        assert _project_file_rows(FILE_B) == [("proj00000001", FILE_B)]
        # Message reload shows no dangling id on either account.
        assert _reload_file_ids(client, h_alice, "chat00000001",
                                "111111111111") == [FILE_B]
        assert _reload_file_ids(client, h_alice, "chat00000001",
                                "222222222222") == []
        assert _reload_file_ids(bob_client, h_bob, "chat00000002",
                                "444444444444") == [FILE_B]
        # The attachment route no longer lists the stripped id, and
        # the surviving id still serves its preview.
        r = client.get(f"/api/chats/chat00000001/messages/111111111111"
                       f"/attachments/{FILE_A}", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "Attachment not found in this message"
        r = client.get(f"/api/chats/chat00000001/messages/111111111111"
                       f"/attachments/{FILE_B}", headers=h_alice)
        assert r.status_code == 200, r.text
        assert r.json()["file_id"] == FILE_B


def test_non_owner_delete_leaves_file_ids_in_place(client):
    with client:
        _auth_headers(client, "alice_links")
        bob_client, h_bob = _second_client(client, "bob_links")
        alice_id = _user_id("alice_links")
        bob_id = _user_id("bob_links")
        _seed_upload(FILE_A, alice_id)
        _seed_chat("chat00000001", owner_id=alice_id)
        _seed_chat("chat00000002", owner_id=bob_id)
        _seed_message("111111111111", "chat00000001",
                      file_ids=f"{FILE_A},{FILE_B}")
        _seed_message("444444444444", "chat00000002",
                      file_ids=FILE_A)
        # Bob is not the owner: 404, nothing changes (the strip runs
        # only after the ownership gate and after cleanup succeeds).
        r = bob_client.delete(f"/api/files/{FILE_A}", headers=h_bob)
        assert r.status_code == 404, r.text
        assert _file_exists(FILE_A) is True
        assert _message_file_ids("111111111111") == f"{FILE_A},{FILE_B}"
        assert _message_file_ids("444444444444") == FILE_A


# ------------------------------------------------------------ graceful degradation (no delete)

def test_pre_existing_dangling_file_id_still_degrades_gracefully(client):
    """A message referencing a never-existing id (a file deleted by
    an earlier batch, before the strip existed) still renders, and
    the attachment click still 404s cleanly — no crash, no cleanup
    by any migration in this batch."""
    with client:
        h_alice = _auth_headers(client, "alice_links")
        alice_id = _user_id("alice_links")
        _seed_chat("chat00000001", owner_id=alice_id)
        _seed_message("111111111111", "chat00000001",
                      file_ids=GHOST_ID, content="ghost attachment")
        assert _file_exists(GHOST_ID) is False
        r = client.get("/api/chats/chat00000001", headers=h_alice)
        assert r.status_code == 200, r.text
        messages = r.json()["messages"]
        assert len(messages) == 1
        assert messages[0]["file_ids"] == [GHOST_ID]
        r = client.get(f"/api/chats/chat00000001/messages/111111111111"
                       f"/attachments/{GHOST_ID}", headers=h_alice)
        assert r.status_code == 404, r.text
        assert r.json()["detail"] == "That uploaded file could not be found. It may have been deleted."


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
    """Minimal fixture for the quarantine leg: an ownerless file with
    stored bytes (due for removal), a placeholder file with no
    referencing messages, and an owned surviving file. Returns the
    uploads dir."""
    import backend.security_guardrails  # noqa: F401 — registers security_audit table
    from backend.models import (
        Chat,
        Message,
        Project,
        ProjectFile,
        UploadedFile,
        User,
    )

    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True)
    (uploads / "old.bin").write_bytes(b"old-bytes")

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
                Project(id="proj00000001", user_id="aliceuser01",
                        name="Alice project"),
                Project(id="proj00000002", user_id="bobuser0001",
                        name="Bob project"),
            ])
            await s.commit()
            s.add_all([
                Chat(id="chat00000001", owner_id="aliceuser01",
                     title="Alice chat", created_at=OLD),
                Chat(id="chat00000002", owner_id="bobuser0001",
                     title="Bob chat", created_at=OLD),
            ])
            await s.commit()
            s.add_all([
                UploadedFile(id="ufoldstrip01", owner_id=None,
                             filename="old.bin",
                             stored_path=str(uploads / "old.bin"),
                             extension=".bin", size_bytes=9, created_at=OLD),
                UploadedFile(id="ufoldplain01", owner_id=None,
                             filename="plain.txt", stored_path="",
                             extension=".txt", size_bytes=0, created_at=OLD),
                UploadedFile(id="ufowned00001", owner_id="aliceuser01",
                             filename="owned.bin", stored_path="owned.bin",
                             extension=".bin", size_bytes=1, created_at=OLD),
            ])
            await s.commit()
            # The surviving file is linked into Alice's project; the
            # removed file is NOT (a link to an owned project would
            # make it inferable and unlistable).
            s.add_all([
                ProjectFile(project_id="proj00000001",
                            file_id="ufowned00001"),
            ])
            await s.commit()
            s.add_all([
                Message(id="msg000000001", chat_id="chat00000001",
                        role="user", content="alice both ids",
                        file_ids="ufoldstrip01,ufowned00001",
                        created_at=OLD),
                Message(id="msg000000002", chat_id="chat00000002",
                        role="user", content="bob only deleted id",
                        file_ids="ufoldstrip01", created_at=OLD),
                Message(id="msg000000003", chat_id="chat00000001",
                        role="user", content="alice only surviving id",
                        file_ids="ufowned00001", created_at=OLD),
            ])
            await s.commit()
        await engine.dispose()

    asyncio.run(_run())
    # A ProjectFile row for the removed file, with a dangling
    # project_id: a listed (unknown) file cannot carry a link to a
    # real owned project — that link would make it inferable and
    # unlistable, so remove_row would refuse it. The FK cascade
    # itself keys off file_id, so this still proves the quarantine
    # connection runs with foreign_keys=ON and the cascade fires;
    # the realistic cascade (links to real owned projects) is
    # pinned by the HTTP test above.
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            "INSERT INTO project_files "
            "(project_id, file_id, source_priority, source_trusted) "
            "VALUES (?, ?, 'normal', 0)",
            ("projmissing01", "ufoldstrip01"),
        )
        conn.commit()
    finally:
        conn.close()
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


def test_quarantine_remove_strips_file_ids_all_accounts(qseeded):
    db, uploads = qseeded
    report = _qreview(qseeded)
    items = {(r["category"], r["row_id"]): r for r in report["items"]}
    assert ("uploaded_files", "ufoldstrip01") in items
    assert items[("uploaded_files", "ufoldstrip01")]["eligible"] is True
    assert items[("uploaded_files", "ufoldstrip01")]["removable"] is True
    assert ("uploaded_files", "ufowned00001") not in items
    assert _db_rows(
        db, "SELECT file_ids FROM messages WHERE id = 'msg000000001'") == [
        ("ufoldstrip01,ufowned00001",)]
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldstrip01", retention_days=RETENTION_DAYS,
                        confirm=True, uploads_dir=uploads)
    assert result["messages_updated"] == 2
    assert _db_rows(
        db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldstrip01'") == [(0,)]
    # file_ids stripped on both accounts' messages; the message
    # referencing only the surviving file is untouched.
    assert _db_rows(
        db, "SELECT file_ids FROM messages WHERE id = 'msg000000001'") == [
        ("ufowned00001",)]
    assert _db_rows(
        db, "SELECT file_ids FROM messages WHERE id = 'msg000000002'") == [
        (None,)]
    assert _db_rows(
        db, "SELECT file_ids FROM messages WHERE id = 'msg000000003'") == [
        ("ufowned00001",)]
    # The ProjectFile row for the removed file cascaded away; the
    # surviving file's link is untouched.
    assert _db_rows(
        db, "SELECT COUNT(*) FROM project_files WHERE file_id='ufoldstrip01'") == [(0,)]
    assert _db_rows(
        db, "SELECT COUNT(*) FROM project_files WHERE file_id='ufowned00001'") == [(1,)]
    # Disk bytes still removed, exactly one audit row still written.
    assert result["disk_removed"] is True
    assert not (uploads / "old.bin").exists()
    assert _db_rows(db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    assert _db_rows(
        db, "SELECT action FROM security_audit") == [
        ("legacy.quarantine.remove",)]
    # The surviving file and its references are untouched.
    assert _db_rows(
        db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufowned00001'") == [(1,)]


def test_quarantine_remove_file_without_references_reports_zero(qseeded):
    db, uploads = qseeded
    report = _qreview(qseeded)
    result = remove_row(db, report, category="uploaded_files",
                        row_id="ufoldplain01", retention_days=RETENTION_DAYS,
                        confirm=True, uploads_dir=uploads)
    assert result["messages_updated"] == 0
    assert _db_rows(
        db, "SELECT COUNT(*) FROM uploaded_files WHERE id='ufoldplain01'") == [(0,)]
    assert _db_rows(
        db, "SELECT COUNT(*) FROM security_audit") == [(1,)]
    # Every other message is untouched.
    assert _db_rows(
        db, "SELECT file_ids FROM messages WHERE id = 'msg000000001'") == [
        ("ufoldstrip01,ufowned00001",)]
