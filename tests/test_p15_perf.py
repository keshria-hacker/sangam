"""Phase 15 P15-PERF: files/email FTS decided on disk-cost merits.

Re-measured (seeded, CPU medians, shared machine; full table in
docs/planning/phase15/P15-PERF.md): realistic 500 files x 15 KB +
5,000 emails x 2 KB, large 3,000 + 20,000. Always-on content FTS
would cost +51 MB on a 29 MB realistic DB (+235 MB on 132 MB large)
and 7-11 s build per surface at large scale, to turn an occasional
7-156 ms LIKE search into <0.4 ms — not worth it by default on a
weak laptop. Metadata-only FTS is cheap (filename 0.3 MB, email
headers-without-snippet 4.4 MB at large scale) but cannot speed the
dominant combined searches (filename-or-content, bare email), and
snippet-inclusive headers cost 29.5 MB. Decision: content FTS is
OPT-IN per surface (SANGAM_FILES_FTS=1 / SANGAM_EMAIL_FTS=1, default
off, startup drops the derived index when off), exact LIKE semantics
via candidate filter + verification, same pattern as chat FTS.

Always-on wins landed instead: email folder counts use a covering
index + GROUP BY (77 -> ~5 ms at 20k), knowledge document search no
longer loads extracted_text for the fuzzy pool / result rows (only
frontmatter candidates), email list defers body/headers columns.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _seed(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE chats (id VARCHAR(12) PRIMARY KEY, title VARCHAR(255),
            model VARCHAR(64), updated_at DATETIME, archived_at DATETIME,
            owner_id VARCHAR(12), project_id VARCHAR(12));
        CREATE TABLE messages (id VARCHAR(12) PRIMARY KEY,
            chat_id VARCHAR(12), role VARCHAR(16), content TEXT,
            created_at DATETIME);
        CREATE TABLE uploaded_files (id VARCHAR(12) PRIMARY KEY,
            owner_id VARCHAR(12), deletion_pending BOOLEAN,
            filename VARCHAR(255), stored_path VARCHAR(500),
            extension VARCHAR(16), size_bytes INTEGER,
            extracted_text TEXT, created_at DATETIME);
        CREATE TABLE email_messages (id VARCHAR(12) PRIMARY KEY,
            user_id VARCHAR(12), account_id VARCHAR(12),
            folder VARCHAR(200), uid INTEGER, message_id VARCHAR(500),
            subject VARCHAR(500), sender VARCHAR(320),
            sender_name VARCHAR(200), recipients_json TEXT, cc_json TEXT,
            date_at DATETIME, seen BOOLEAN, flagged BOOLEAN,
            snippet VARCHAR(300), body_text TEXT, body_truncated BOOLEAN,
            headers_json TEXT, triage_category VARCHAR(32),
            triage_priority VARCHAR(16), triage_summary TEXT,
            triage_source VARCHAR(16), triaged_at DATETIME,
            created_at DATETIME, updated_at DATETIME);
        """
    )
    files = [
        ("ffffffffff01", "Report.PDF", "Hello needleXYZ 100% sure_now café"),
        ("ffffffffff02", "notes.txt", "CAFÉ upper, e-mail foo_bar, नमस्ते"),
        ("ffffffffff03", "needleXYZ-name.txt", None),
        ("ffffffffff04", "plain.txt", "nothing special"),
    ]
    for fid, name, body in files:
        con.execute(
            "INSERT INTO uploaded_files VALUES (?,?,?,?,?,?,?,?,?)",
            (fid, "u1", 0, name, "", "txt", 10, body,
             "2026-12-01 00:00:00"))
    emails = [
        ("eeeeeeeeee01", "INBOX", "Invoice needleXYZ", "alice@example.com",
         "Alice A", "snip wombat", "body platypus café", 0),
        ("eeeeeeeeee02", "INBOX", "Hello", "bob@example.com", "Bob B",
         "plain snip", "CAFÉ body 100% sure_now", 1),
        ("eeeeeeeeee03", "Archive", "Old", "alice@example.com", "Alice A",
         "old snip", "archived text", 0),
    ]
    for i, (eid, folder, subj, sender, sname, snip, body, seen) in \
            enumerate(emails):
        con.execute(
            "INSERT INTO email_messages (id,user_id,account_id,folder,uid,"
            "message_id,subject,sender,sender_name,recipients_json,cc_json,"
            "date_at,seen,flagged,snippet,body_text,body_truncated,"
            "headers_json,triage_category,triage_priority,triage_summary,"
            "triage_source,triaged_at,created_at,updated_at) VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (eid, "u1", "a1", folder, i + 1, "", subj, sender, sname,
             "[]", "[]", "2026-12-01 00:00:00", seen, 0, snip, body, 0,
             "{}", "", "", "", "", None, "2026-12-01 00:00:00",
             "2026-12-01 00:00:00"))
    con.commit()
    con.close()


def _ensure(path: Path) -> None:
    from backend import database
    from backend.database import ensure_perf_indexes
    from sqlalchemy.ext.asyncio import create_async_engine

    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            async with engine.begin() as conn:
                await ensure_perf_indexes(conn)
        finally:
            await engine.dispose()

    # ensure_perf_indexes also verifies chat FTS on this throwaway DB
    # and flips the process-global ready flag; restore it so later
    # tests on other databases do not search a missing messages_fts.
    chat_ready = database._fts_ready["chat"]
    try:
        asyncio.run(run())
    finally:
        database._set_chat_fts_ready(chat_ready)


def _names(path: Path) -> set[str]:
    con = sqlite3.connect(path)
    try:
        return {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE name LIKE '%_fts%' "
            "OR name LIKE 'trg_%_fts%' OR name LIKE 'ix_email%'")}
    finally:
        con.close()


def _ids(path: Path, clause) -> list[str]:
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            maker = async_sessionmaker(engine)
            async with maker() as session:
                entity, where = clause()
                rows = await session.scalars(
                    select(entity.id).where(where).order_by(entity.id))
                return list(rows)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _like_ids(path: Path, table: str, cols: list[str], term: str):
    # P22-RAG-EXTRACT: non-ASCII terms match any common case form
    # (SQLite LIKE folds ASCII only, so "CAFÉ" missed "café"); the
    # oracle is the union over those forms. ASCII terms unchanged.
    variants = [term] if term.isascii() else list(dict.fromkeys(
        [term, term.lower(), term.upper(), term.capitalize(),
         term.title(), term.casefold()]))
    found: set[str] = set()
    con = sqlite3.connect(path)
    try:
        for variant in variants:
            esc = (variant.replace("\\", "\\\\").replace("%", "\\%")
                   .replace("_", "\\_"))
            where = " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in cols)
            found.update(r[0] for r in con.execute(
                f"SELECT id FROM {table} WHERE {where}",
                (f"%{esc}%",) * len(cols)))
        return sorted(found)
    finally:
        con.close()


_TERMS = ["needleXYZ", "NEEDLEXYZ", "100%", "% sure_", "café", "CAFÉ",
          "e-mail", "foo_bar", "मस्ते", "wombat", "platypus",
          "alice@example", "Alice", "zzqqx", "hi", "%", "_"]


def _file_clause(term):
    from backend.api_routes.common import file_text_matches
    from backend.models import UploadedFile
    return lambda: (UploadedFile, file_text_matches(term))


def _email_clause(term, fields="bare"):
    from backend.api_routes.common import email_text_matches
    from backend.email_inbox import EmailMessageRow
    return lambda: (EmailMessageRow, email_text_matches(term, fields))


_EMAIL_COLS = {
    "bare": ["subject", "sender", "sender_name", "body_text", "snippet"],
    "text": ["subject", "body_text"],
    "subject": ["subject"],
    "from": ["sender", "sender_name"],
}


def test_content_fts_off_by_default_and_like_semantics(tmp_path, monkeypatch):
    from backend import database

    monkeypatch.delenv("SANGAM_FILES_FTS", raising=False)
    monkeypatch.delenv("SANGAM_EMAIL_FTS", raising=False)
    db = tmp_path / "off.db"
    _seed(db)
    _ensure(db)
    assert not database.files_fts_ready()
    assert not database.email_fts_ready()
    names = _names(db)
    assert not any("uploaded_files_fts" in n or "email_messages_fts" in n
                   for n in names), names
    # The always-on folder covering index is created at startup.
    assert "ix_email_messages_user_folder_seen" in names
    for term in _TERMS:
        assert _ids(db, _file_clause(term)) == _like_ids(
            db, "uploaded_files", ["filename", "extracted_text"], term), term
        for fields, cols in _EMAIL_COLS.items():
            assert _ids(db, _email_clause(term, fields)) == _like_ids(
                db, "email_messages", cols, term), (term, fields)


def test_opt_in_fts_exact_semantics_triggers_and_kill_switch(
        tmp_path, monkeypatch):
    from backend import database

    db = tmp_path / "on.db"
    _seed(db)
    monkeypatch.setenv("SANGAM_FILES_FTS", "1")
    monkeypatch.setenv("SANGAM_EMAIL_FTS", "1")
    try:
        _ensure(db)
        assert database.files_fts_ready() and database.email_fts_ready()
        names = _names(db)
        assert "uploaded_files_fts" in names
        assert "email_messages_fts" in names
        for term in _TERMS:
            assert _ids(db, _file_clause(term)) == _like_ids(
                db, "uploaded_files", ["filename", "extracted_text"],
                term), term
            for fields, cols in _EMAIL_COLS.items():
                assert _ids(db, _email_clause(term, fields)) == _like_ids(
                    db, "email_messages", cols, term), (term, fields)
        # Two clauses in one statement (from: + subject:) must not clash.
        from backend.api_routes.common import email_text_matches
        from backend.email_inbox import EmailMessageRow
        both = lambda: (EmailMessageRow,  # noqa: E731
                        email_text_matches("alice", "from")
                        & email_text_matches("invoice", "subject"))
        assert _ids(db, both) == ["eeeeeeeeee01"]
        # Triggers track insert/update/delete on both surfaces.
        con = sqlite3.connect(db)
        con.execute(
            "INSERT INTO uploaded_files VALUES ('ffffffffff09','u1',0,"
            "'new.txt','','txt',1,'fresh quokka','2026-12-02 00:00:00')")
        con.execute(
            "UPDATE email_messages SET body_text='now a quokka' "
            "WHERE id='eeeeeeeeee02'")
        con.commit()
        assert _ids(db, _file_clause("quokka")) == ["ffffffffff09"]
        assert _ids(db, _email_clause("quokka")) == ["eeeeeeeeee02"]
        con.execute("DELETE FROM uploaded_files WHERE id='ffffffffff09'")
        con.execute(
            "UPDATE email_messages SET body_text='plain' "
            "WHERE id='eeeeeeeeee02'")
        con.commit()
        con.close()
        assert _ids(db, _file_clause("quokka")) == []
        assert _ids(db, _email_clause("quokka")) == []
        # Kill switch: turning the opt-in off drops the derived indexes
        # at startup and search falls back to the exact LIKE scan.
        monkeypatch.setenv("SANGAM_FILES_FTS", "0")
        monkeypatch.setenv("SANGAM_EMAIL_FTS", "0")
        _ensure(db)
        assert not database.files_fts_ready()
        assert not database.email_fts_ready()
        names = _names(db)
        assert not any("uploaded_files_fts" in n
                       or "email_messages_fts" in n for n in names), names
        assert _ids(db, _file_clause("needleXYZ")) == _like_ids(
            db, "uploaded_files", ["filename", "extracted_text"],
            "needleXYZ")
    finally:
        database._set_files_fts_ready(False)
        database._set_email_fts_ready(False)


def test_opt_in_is_per_surface(tmp_path, monkeypatch):
    from backend import database

    db = tmp_path / "one.db"
    _seed(db)
    monkeypatch.setenv("SANGAM_FILES_FTS", "1")
    monkeypatch.delenv("SANGAM_EMAIL_FTS", raising=False)
    try:
        _ensure(db)
        assert database.files_fts_ready()
        assert not database.email_fts_ready()
        names = _names(db)
        assert "uploaded_files_fts" in names
        assert "email_messages_fts" not in names
    finally:
        database._set_files_fts_ready(False)
        database._set_email_fts_ready(False)


def test_email_folder_index_in_model():
    from backend import email_inbox

    indexes = {ix.name: [c.name for c in ix.columns]
               for ix in email_inbox.EmailMessageRow.__table__.indexes}
    assert indexes.get("ix_email_messages_user_folder_seen") == [
        "user_id", "folder", "seen"]


def test_endpoints_with_opt_in_fts_and_folder_counts(tmp_path, monkeypatch):
    """Wiring: files/email/knowledge search + folder counts through
    the real routes with both opt-ins on; results match LIKE truth."""
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    from backend import database
    from backend.config import settings
    from backend.database import (
        AsyncSessionLocal,
        Base,
        ensure_perf_indexes,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.email_inbox import EmailAccount, EmailMessageRow
    from backend.main import create_app
    from backend.models import UploadedFile, User
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p15.db")
    monkeypatch.setenv("SANGAM_FILES_FTS", "1")
    monkeypatch.setenv("SANGAM_EMAIL_FTS", "1")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(create_app())
    creds = {"username": "p15perf_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    async def _seed_rows():
        async with AsyncSessionLocal() as db:
            uid = await db.scalar(select(User.id).where(
                User.username == "p15perf_user"))
            db.add(UploadedFile(
                owner_id=uid, filename="knowledge-base.txt",
                stored_path="", extension="txt", size_bytes=10,
                extracted_text="---\ntype: note\ntags: [alpha]\n---\n"
                               "body needleXYZ here"))
            db.add(UploadedFile(
                owner_id=uid, filename="other.txt", stored_path="",
                extension="txt", size_bytes=10,
                extracted_text="plain text"))
            acct = EmailAccount(user_id=uid,
                                email_address="me@example.com",
                                password_encrypted=b"x",
                                imap_host="imap.example.com")
            db.add(acct)
            await db.flush()
            for i, (folder, subj, sender, body, seen) in enumerate([
                    ("INBOX", "Invoice", "alice@example.com",
                     "pay needleXYZ", False),
                    ("INBOX", "Hi", "bob@example.com", "hello", True),
                    ("Archive", "Old", "alice@example.com", "old", False)]):
                db.add(EmailMessageRow(
                    user_id=uid, account_id=acct.id, folder=folder,
                    uid=i + 1, subject=subj, sender=sender,
                    sender_name=sender.split("@")[0], snippet=body[:300],
                    body_text=body, seen=seen))
            await db.commit()

    async def _ensure_app_db():
        async with get_engine().begin() as conn:
            await ensure_perf_indexes(conn)

    try:
        asyncio.run(_seed_rows())
        asyncio.run(_ensure_app_db())
        assert database.files_fts_ready() and database.email_fts_ready()

        files = client.get("/api/files", params={"q": "needleXYZ"},
                           headers=headers).json()["files"]
        assert [f["filename"] for f in files] == ["knowledge-base.txt"]

        msgs = client.get("/api/email/messages",
                          params={"q": "from:alice subject:invoice"},
                          headers=headers).json()
        assert msgs["total"] == 1
        assert msgs["messages"][0]["subject"] == "Invoice"
        assert "body_text" not in msgs["messages"][0]
        bare = client.get("/api/email/messages",
                          params={"q": "needleXYZ"},
                          headers=headers).json()
        assert bare["total"] == 1

        folders = client.get("/api/email/folders",
                             headers=headers).json()["folders"]
        assert folders == [
            {"folder": "INBOX", "count": 2, "unread": 1},
            {"folder": "Archive", "count": 1, "unread": 1}]

        docs = client.get("/api/knowledge/search",
                          params={"q": "needleXYZ", "types": "document"},
                          headers=headers).json()["results"]
        assert len(docs) == 1
        assert docs[0]["label"] == "knowledge-base.txt"
        assert docs[0]["frontmatter"] == {
            "type": "note", "tags": ["alpha"]}
        fuzzy = client.get(
            "/api/knowledge/search",
            params={"q": "knwldg", "types": "document", "fuzzy": "true"},
            headers=headers).json()["results"]
        assert [d["label"] for d in fuzzy] == ["knowledge-base.txt"]
        assert fuzzy[0]["frontmatter"]["type"] == "note"
    finally:
        database._set_files_fts_ready(False)
        database._set_email_fts_ready(False)
        database._set_chat_fts_ready(False)
        reset_engine_for_testing()
