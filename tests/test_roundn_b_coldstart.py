"""Round N lane B — cold start (fresh DB) + welcome/login/setup pins.

Measured before (loaded VM, this lane): fresh-DB ``db_ready_ms``
13,376 / 18,888 / 20,211 / 26,024 ms across four fresh boots;
warm restart 299-786 ms. Profile: ``create_all`` alone was
16,640 ms sync (544 CREATE TABLE/INDEX statements) while the same
DDL inside an explicit ``BEGIN`` was 414 ms. Root cause: the
pysqlite/aiosqlite legacy isolation level only auto-BEGINs before
DML, so every DDL statement in ``init_db`` autocommitted and paid
its own WAL fsync. ``init_db`` now opens the SQLite transaction
explicitly, so fresh creation (and every upgrade step) is one
transaction with one commit — which also makes a failed upgrade
atomic instead of half-applied. Laptop timing remains unproven;
no timing is asserted here (shared-VM numbers are not a gate),
the transaction shape is.
"""
from __future__ import annotations

import asyncio
import gzip
import os
import re
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles/frontend"
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _fresh_db(tmp_path, monkeypatch, name="rnb.db"):
    from backend.config import settings
    from backend.database import reset_engine_for_testing

    db_path = tmp_path / name
    monkeypatch.setattr(
        settings, "DATABASE_URL", f"sqlite+aiosqlite:///{db_path}")
    reset_engine_for_testing()
    return db_path


def _tables(db_path):
    con = sqlite3.connect(db_path)
    try:
        return {row[0] for row in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()


def test_fresh_init_db_is_one_explicit_transaction(tmp_path, monkeypatch):
    """BEGIN precedes the first CREATE; schema + FTS land complete."""
    from sqlalchemy import event

    from backend.database import get_engine, init_db

    db_path = _fresh_db(tmp_path, monkeypatch)
    statements: list[str] = []
    engine = get_engine()

    @event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _record(_conn, _cursor, statement, _params, _ctx, _many):
        statements.append(statement.strip())

    asyncio.run(init_db())

    assert statements and statements[0].upper() == "BEGIN", statements[:5]
    creates = [s for s in statements
               if s.upper().startswith(("CREATE TABLE", "CREATE INDEX",
                                         "CREATE UNIQUE INDEX",
                                         "CREATE VIRTUAL TABLE"))]
    assert len(creates) >= 500, len(creates)
    tables = _tables(db_path)
    assert {"users", "chats", "messages", "provider_keys",
            "messages_fts"} <= tables
    # Warm restart: idempotent, still one explicit transaction.
    statements.clear()
    asyncio.run(init_db())
    assert statements and statements[0].upper() == "BEGIN", statements[:5]
    assert {"users", "messages_fts"} <= _tables(db_path)


def test_init_db_failure_rolls_back_whole_schema(tmp_path, monkeypatch):
    """A failed fresh init leaves no half-created schema behind."""
    import pytest

    from backend import database

    db_path = _fresh_db(tmp_path, monkeypatch)

    async def _boom(_conn):
        raise RuntimeError("simulated late init failure")

    monkeypatch.setattr(database, "ensure_perf_indexes", _boom)
    with pytest.raises(RuntimeError, match="could not start its database"):
        asyncio.run(database.init_db())
    # Atomic: the 544 CREATEs rolled back with the failure.
    assert "users" not in _tables(db_path)

    monkeypatch.undo()
    _fresh_db(tmp_path, monkeypatch)  # same path, fresh engine
    asyncio.run(database.init_db())
    assert "users" in _tables(db_path)


def test_upgrade_init_db_restores_missing_pieces_and_keeps_data(
        tmp_path, monkeypatch):
    """Partial/upgrade DB: missing table/index/FTS rebuilt, rows kept.

    Dropping the workflow unique indexes exercises the savepoint
    path inside the explicit transaction.
    """
    from backend.database import init_db

    db_path = _fresh_db(tmp_path, monkeypatch)
    asyncio.run(init_db())
    con = sqlite3.connect(db_path)
    con.execute(
        "INSERT INTO users (id, username, password_hash, password_salt,"
        " created_at) VALUES ('rnbuser00001', 'rnbtester', 'x', 'y',"
        " '2026-12-27 00:00:00')")
    con.execute("DROP INDEX ix_workflow_runs_idempotency_unique")
    con.execute("DROP INDEX ix_workflow_runs_live_resume_unique")
    con.execute("DROP TABLE messages_fts")
    con.execute("DROP TABLE quick_notes")
    con.commit()
    con.close()

    asyncio.run(init_db())
    asyncio.run(init_db())  # idempotent

    con = sqlite3.connect(db_path)
    try:
        assert con.execute(
            "SELECT username FROM users WHERE id='rnbuser00001'"
        ).fetchone() == ("rnbtester",)
        names = {row[0] for row in con.execute(
            "SELECT name FROM sqlite_master")}
        assert {"ix_workflow_runs_idempotency_unique",
                "ix_workflow_runs_live_resume_unique",
                "messages_fts", "quick_notes"} <= names
    finally:
        con.close()


def test_welcome_login_setup_wording_pins():
    """Free/local first, key optional, plain errors — no fake ready."""
    setup = (_FE / "js/features/setup/setup.js").read_text(
        encoding="utf-8")
    # Free on this computer is the primary first path.
    assert setup.index('data-path="ollama"') < setup.index(
        'data-path="cloud"')
    assert "Use a free model on this computer" in setup
    assert "A key is optional" in setup
    assert "not ready until Sangam checks it" in setup
    # Free-starter providers sort first; Gemini is the default.
    assert "FREE_STARTER_PROVIDERS = ['gemini', 'groq']" in setup
    assert "free starter key" in setup
    assert "not saved" in setup  # rejected key verdict
    auth = (_FE / "js/features/auth/auth.js").read_text(encoding="utf-8")
    assert ("That username or password is not right. "
            "Check both and try again.") in auth
    welcome = (_FE / "js/features/auth/welcome.js").read_text(
        encoding="utf-8")
    assert "Namaste" in welcome


def test_first_load_budget_unchanged():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz  # budget never raised
