"""FIX6-REL (fix-and-perfect round 6, reliability): regression pins.

1. ToolPermission had no DB unique constraint (FIX5 leftover):
   duplicates resolved safest-first in code, but the database itself
   still allowed them. Unique index + safest-first dedupe on the
   live startup upgrade path AND in an Alembic revision, so an old
   database with duplicates upgrades without losing the safest row
   and without startup dying on the new index.
2. Very large foreign chat import held ONE write transaction for
   the whole file: every other writer hit the 8 s busy timeout and
   plain-503'd, and a locked failure part-way lost everything and
   burned the idempotency intent (same-key retry replayed the
   failure). Import now commits per conversation, a storage failure
   answers plain progress ("N of M saved, import the same file
   again") and releases the intent; fingerprint dedupe makes the
   retry resume instead of duplicating.
3. Backup crash leftovers: a half-written backup folder had no
   manifest, so retention pruning ignored it forever (disk grew);
   a manifest write could tear; one un-deletable stale folder sank
   the whole prune (and the successful backup with it); a BackupRun
   left ``running`` by a crash lied forever.
4. Automation lease with a corrupt/future heartbeat timestamp was
   never stale, so the automation was refused as "already running"
   forever.

SAFETY: per-test tmp_path SQLite files, TEST_MODE=1 before imports.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


async def _make_db(tmp_path, name="fix6.db", timeout=10):
    from backend import models, security_guardrails  # noqa: F401
    from backend.database import Base
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / name}",
        connect_args={"timeout": timeout, "check_same_thread": False})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as db:
        db.add(models.User(id="userfix60001", username="fix6user",
                           password_salt="s", password_hash="h"))
        await db.commit()
    return engine, maker


# --- 1. ToolPermission unique constraint -----------------------------------

def test_tool_permission_unique_index_fresh_db(tmp_path):
    async def run():
        from backend.models import ToolPermission
        from sqlalchemy.exc import IntegrityError

        engine, maker = await _make_db(tmp_path)
        try:
            async with maker() as db:
                db.add(ToolPermission(
                    id="tperm-aaaaaaaaaaaa", user_id="userfix60001",
                    tool="run_bash", choice="deny_always"))
                await db.commit()
            async with maker() as db:
                db.add(ToolPermission(
                    id="tperm-bbbbbbbbbbbb", user_id="userfix60001",
                    tool="run_bash", choice="allow_always"))
                with pytest.raises(IntegrityError):
                    await db.commit()
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_upgraded_db_dedupes_safest_first_and_gains_unique_index(tmp_path):
    """Old-shape DB (no unique index) with duplicate rows: startup
    upgrade keeps the safest choice per (user, tool), never dies on
    the new index, and is idempotent."""
    from backend.config import settings
    from backend.database import init_db, reset_engine_for_testing

    db_path = tmp_path / "upgraded.db"
    con = sqlite3.connect(db_path)
    con.execute(
        "CREATE TABLE tool_permissions ("
        "id VARCHAR(32) NOT NULL PRIMARY KEY, "
        "user_id VARCHAR(12) NOT NULL, tool VARCHAR(64) NOT NULL, "
        "choice VARCHAR(16) NOT NULL, updated_at DATETIME)")
    con.executemany(
        "INSERT INTO tool_permissions VALUES (?, ?, ?, ?, ?)", [
            # deny must win over a newer allow
            ("tperm-1", "userfix60001", "run_bash", "allow_always",
             "2026-12-18 10:00:00"),
            ("tperm-2", "userfix60001", "run_bash", "deny_always",
             "2026-12-17 10:00:00"),
            # ask wins over allow and junk
            ("tperm-3", "userfix60001", "write_file", "junk", None),
            ("tperm-4", "userfix60001", "write_file", "allow_always",
             "2026-12-18 10:00:00"),
            ("tperm-5", "userfix60001", "write_file", "ask",
             "2026-12-16 10:00:00"),
            # tie on choice: newest updated_at wins, NULL stamp loses
            ("tperm-6", "userfix60001", "read_file", "ask", None),
            ("tperm-7", "userfix60001", "read_file", "ask",
             "2026-12-18 09:00:00"),
            # another user's row is untouched
            ("tperm-8", "otheruser001", "run_bash", "allow_always",
             "2026-12-18 10:00:00"),
        ])
    con.commit()
    con.close()

    old_url = settings.DATABASE_URL
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{db_path}"
    reset_engine_for_testing()
    try:
        asyncio.run(init_db())
        asyncio.run(init_db())  # idempotent second startup
    finally:
        settings.DATABASE_URL = old_url
        reset_engine_for_testing()

    con = sqlite3.connect(db_path)
    try:
        rows = con.execute(
            "SELECT user_id, tool, choice, id FROM tool_permissions "
            "ORDER BY user_id, tool").fetchall()
        assert rows == [
            ("otheruser001", "run_bash", "allow_always", "tperm-8"),
            ("userfix60001", "read_file", "ask", "tperm-7"),
            ("userfix60001", "run_bash", "deny_always", "tperm-2"),
            ("userfix60001", "write_file", "ask", "tperm-5"),
        ]
        indexes = {r[1]: r[2] for r in con.execute(
            "PRAGMA index_list(tool_permissions)")}
        assert indexes.get("ix_tool_permissions_user_tool_unique") == 1
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO tool_permissions VALUES "
                "('tperm-9', 'userfix60001', 'run_bash', "
                "'allow_always', NULL)")
    finally:
        con.close()


def test_alembic_revision_dedupes_and_adds_unique_index(tmp_path):
    """Alembic-managed old DB at the previous head, with duplicates,
    upgrades to head: safest row kept, unique index present."""
    for var in list(os.environ):
        if var.lower().endswith("_proxy"):
            os.environ.pop(var, None)
    from alembic import command
    from alembic.config import Config

    backend = _ROOT / "mainfiles" / "backend"
    db_path = tmp_path / "alembic-old.db"
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url",
                        f"sqlite+aiosqlite:///{db_path}")
    command.upgrade(cfg, "f5sec1a2b3c4")
    con = sqlite3.connect(db_path)
    con.executemany(
        "INSERT INTO tool_permissions "
        "(id, user_id, tool, choice, updated_at) VALUES (?, ?, ?, ?, ?)", [
            ("tperm-1", "userfix60001", "run_bash", "allow_always",
             "2026-12-18 10:00:00"),
            ("tperm-2", "userfix60001", "run_bash", "deny_always",
             "2026-12-17 10:00:00"),
        ])
    con.commit()
    con.close()
    command.upgrade(cfg, "head")
    con = sqlite3.connect(db_path)
    try:
        assert con.execute(
            "SELECT choice FROM tool_permissions").fetchall() == [
            ("deny_always",)]
        indexes = {r[1]: r[2] for r in con.execute(
            "PRAGMA index_list(tool_permissions)")}
        assert indexes.get("ix_tool_permissions_user_tool_unique") == 1
    finally:
        con.close()


# --- 2. large import: chunked commits, plain progress, safe retry ----------

def _foreign_file():
    from backend.foreign_chat_import import (
        ForeignImport,
        ImportedConversation,
        ImportedMessage,
    )

    return ForeignImport(format="chatgpt", conversations=[
        ImportedConversation(title="First", messages=[
            ImportedMessage(role="user", content="hello one"),
            ImportedMessage(role="assistant", content="hi one")]),
        ImportedConversation(title="Second", messages=[
            ImportedMessage(role="user", content="hello two")]),
    ])


def test_foreign_import_locked_midway_keeps_progress_and_retry_resumes(
        tmp_path):
    """Another writer grabs the DB after the first conversation
    commits: the import answers plain progress (not a generic
    failure), the saved conversation stays, and importing the same
    file again resumes (first skipped as duplicate, second saved)."""
    from backend.api_routes.chats_routes import _import_foreign
    from backend.models import Chat
    from backend.single_call_once import PreEffectRefusal
    from sqlalchemy import select

    async def run():
        engine, maker = await _make_db(tmp_path, timeout=1)
        user = SimpleNamespace(id="userfix60001")
        parsed = _foreign_file()
        lock = {"con": None}
        try:
            async with maker() as db:
                real_commit = db.commit
                commits = {"n": 0}

                async def commit_then_grab_lock():
                    await real_commit()
                    commits["n"] += 1
                    if commits["n"] == 1:
                        # First conversation saved; another process
                        # now starts a write transaction and holds it.
                        con = sqlite3.connect(
                            tmp_path / "fix6.db", timeout=5)
                        con.execute("BEGIN IMMEDIATE")
                        con.execute(
                            "UPDATE users SET username = username "
                            "WHERE id = 'userfix60001'")
                        lock["con"] = con

                db.commit = commit_then_grab_lock
                with pytest.raises(PreEffectRefusal) as caught:
                    await _import_foreign(db, None, user, parsed)
                db.commit = real_commit
                await db.rollback()
            assert caught.value.status_code == 503
            assert "1 of 2" in caught.value.detail
            assert "same file again" in caught.value.detail
        finally:
            if lock["con"] is not None:
                lock["con"].rollback()
                lock["con"].close()
        # First conversation survived the failure.
        async with maker() as db:
            titles = (await db.execute(
                select(Chat.title).order_by(Chat.title))).scalars().all()
            assert titles == ["First"]
            # Retry of the same file resumes, never duplicates.
            out = await _import_foreign(db, None, user, parsed)
            assert out["imported_count"] == 1
            assert out["duplicate_count"] == 1
            titles = (await db.execute(
                select(Chat.title).order_by(Chat.title))).scalars().all()
            assert titles == ["First", "Second"]
        await engine.dispose()

    asyncio.run(run())


# --- 3. backup crash leftovers ----------------------------------------------

def _tiny_db(path: Path) -> Path:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    con.execute("INSERT INTO t VALUES (1, 'x')")
    con.commit()
    con.close()
    return path


def test_backup_leaves_no_partial_and_prunes_stale_partials(tmp_path):
    from backend.backup_jobs import _prune_retention, create_backup

    source = _tiny_db(tmp_path / "live.db")
    dest = tmp_path / "backups"
    dest.mkdir()
    # Crash leftover from yesterday + a fresh partial (a backup
    # running right now in another process must not be deleted).
    stale = dest / "sangam-backup-20261217-010101-deadbeef.partial"
    stale.mkdir()
    (stale / "sangam.db").write_bytes(b"half")
    old = time.time() - 2 * 24 * 3600
    os.utime(stale, (old, old))
    fresh = dest / "sangam-backup-20261218-010101-cafef00d.partial"
    fresh.mkdir()
    (fresh / "sangam.db").write_bytes(b"half")

    result = create_backup(destination=dest, retention=7,
                           db_path=source, chroma_dir=tmp_path / "nope")
    assert result["ok"] and result["verified"]
    assert not list(dest.glob("*.partial")) or fresh.exists()
    assert not stale.exists(), "stale crash leftover must be pruned"
    assert fresh.exists(), "fresh partial may be a live backup"
    # The finished backup itself is a final folder with a manifest.
    folder = Path(result["path"])
    assert not folder.name.endswith(".partial")
    assert (folder / "manifest.json").is_file()
    _prune_retention(dest, 7, folder)


def test_backup_prune_failure_does_not_sink_successful_backup(
        tmp_path, monkeypatch):
    from backend import backup_jobs

    source = _tiny_db(tmp_path / "live.db")
    dest = tmp_path / "backups"
    first = backup_jobs.create_backup(
        destination=dest, retention=1, db_path=source,
        chroma_dir=tmp_path / "nope")
    assert first["ok"]

    real_rmtree = backup_jobs.shutil.rmtree

    def flaky_rmtree(path, *args, **kwargs):
        if Path(path).name == Path(first["path"]).name:
            raise OSError("file in use")
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(backup_jobs.shutil, "rmtree", flaky_rmtree)
    second = backup_jobs.create_backup(
        destination=dest, retention=1, db_path=source,
        chroma_dir=tmp_path / "nope")
    # The new backup succeeded and verified; the un-deletable old
    # folder is next prune's problem, not this backup's failure.
    assert second["ok"] and second["verified"]
    assert Path(second["path"]).is_dir()


def test_stale_running_backup_run_reconciled_fresh_untouched(tmp_path):
    from backend.backup_jobs import BackupRun, reconcile_stale_backup_runs
    from sqlalchemy import select

    async def run():
        engine, maker = await _make_db(tmp_path)
        now = datetime.now(UTC).replace(tzinfo=None)
        async with maker() as db:
            db.add_all([
                BackupRun(id="bkp-stale00001", user_id="userfix60001",
                          status="running", destination="/tmp/x",
                          created_at=now - timedelta(days=2)),
                BackupRun(id="bkp-fresh00001", user_id="userfix60001",
                          status="running", destination="/tmp/x",
                          created_at=now - timedelta(minutes=5)),
                BackupRun(id="bkp-done000001", user_id="userfix60001",
                          status="succeeded", destination="/tmp/x",
                          created_at=now - timedelta(days=2),
                          finished_at=now - timedelta(days=2)),
            ])
            await db.commit()
        async with maker() as db:
            count = await reconcile_stale_backup_runs(db)
            assert count == 1
            rows = {r.id: r for r in (await db.execute(
                select(BackupRun))).scalars().all()}
            assert rows["bkp-stale00001"].status == "failed"
            assert "interrupted" in (rows["bkp-stale00001"].error or "")
            assert rows["bkp-stale00001"].finished_at is not None
            assert rows["bkp-fresh00001"].status == "running"
            assert rows["bkp-done000001"].status == "succeeded"
        await engine.dispose()

    asyncio.run(run())


# --- 4. automation lease corrupt/future heartbeat ---------------------------

def test_automation_lease_future_heartbeat_is_claimable(tmp_path):
    from backend.automations import _claim_run_lease
    from backend.models import Automation

    async def run():
        engine, maker = await _make_db(tmp_path)
        async with maker() as db:
            db.add(Automation(
                id="auto-fix60001", user_id="userfix60001", name="A",
                trigger="daily", action="chat",
                running_token="lease-dead",
                running_since=datetime(2999, 1, 1)))
            await db.commit()
        async with maker() as db:
            claimed = await _claim_run_lease(db, "auto-fix60001")
            assert claimed, "future heartbeat must not block forever"
            # A fresh lease still refuses a second holder.
            claimed2 = await _claim_run_lease(db, "auto-fix60001")
            assert claimed2 is False
        await engine.dispose()

    asyncio.run(run())
