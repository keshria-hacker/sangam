"""FIX5-REL (fix-and-perfect round 5, reliability): regression pins.

1. Provider hang: route-level idle cap (heartbeat + Stop existed, a
   silent provider streamed heartbeats forever). Idle cap ends the
   stream with plain words; partial text is kept (truncated path).
2. Night cap race across sessions: count-then-insert queueing and
   cap-check-then-claim running relied on a per-process lock, so two
   sessions/processes could both pass the caps. Atomic DB reserve.
3. Telling retention: acknowledged rows were kept forever (unbounded
   growth, dedupe-forever). Bounded, honest pruning; pending
   needs-you/urgent are never pruned.
4. Locked write: 30 s busy timeout before the plain 503. Sooner
   (bounded busy wait) + Retry-After, still plain, nothing saved.
5. allow_always per-tool semantics: chat ignored stored deny/ask for
   non-gated tools, a blanket allow_always on set_setting also
   covered sensitive keys, and duplicate ToolPermission rows (no
   unique constraint, concurrent upserts) let an allow shadow a deny.
6. Night cap-lock dict grew one entry per (user, night) forever;
   same unbounded lock-dict pattern in artifact KV (per artifact)
   and the tool executor (per mutated file path).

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


async def _make_db(tmp_path, name="fix5.db"):
    """Fresh file DB with all tables + one user; returns (engine, maker)."""
    from backend import (  # noqa: F401
        models,  # noqa: F401 — register tables
        night_models,
        telling_models,
    )
    from backend.database import Base
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / name}",
        connect_args={"timeout": 10, "check_same_thread": False})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as db:
        db.add(models.User(id="userfix50001", username="fix5user",
                           password_salt="s", password_hash="h"))
        await db.commit()
    return engine, maker


# --- 1. provider idle cap ----------------------------------------------------

def test_idle_cap_ends_silent_provider_and_closes_it():
    from backend.api_routes.chat_stream_routes import (
        _IDLE_TIMEOUT,
        _with_idle_heartbeat,
    )

    closed = []

    async def provider():
        try:
            yield "first"
            await asyncio.sleep(30)
            yield "never"
        finally:
            closed.append(True)

    async def run():
        seen = []
        async for is_hb, item in _with_idle_heartbeat(
                provider(), 0.02, idle_timeout=0.09):
            seen.append(("hb", None) if is_hb else ("ev", item))
            if item is _IDLE_TIMEOUT:
                break
        return seen

    started = time.monotonic()
    seen = asyncio.run(run())
    assert time.monotonic() - started < 5
    events = [item for kind, item in seen if kind == "ev"]
    assert events[0] == "first"
    assert events[-1] is _IDLE_TIMEOUT
    assert closed, "idle cap must close the provider, not leave it running"


def test_idle_cap_resets_on_each_event():
    """A slow-but-alive provider (events inside the cap) is not cut."""
    from backend.api_routes.chat_stream_routes import (
        _IDLE_TIMEOUT,
        _with_idle_heartbeat,
    )

    async def provider():
        for i in range(4):
            await asyncio.sleep(0.03)
            yield i

    async def run():
        return [item async for is_hb, item in _with_idle_heartbeat(
            provider(), 0.01, idle_timeout=0.3) if not is_hb]

    assert asyncio.run(run()) == [0, 1, 2, 3]
    assert _IDLE_TIMEOUT is not None


def test_chat_routes_pass_idle_cap_and_keep_partial():
    src = (_ROOT / "mainfiles/backend/api_routes/"
           "chat_stream_routes.py").read_text(encoding="utf-8")
    # Both streaming routes (main + temporary) carry the cap.
    assert src.count("idle_timeout=PROVIDER_IDLE_TIMEOUT_SECONDS") == 2
    # Partial text is kept with plain words, not dropped as a failure.
    assert "stopped sending" in src
    assert "idle_timed_out" in src


# --- 2. night cap race across sessions ---------------------------------------

def test_night_queue_cap_is_atomic_across_sessions(tmp_path):
    """Two sessions queueing at once with cap 1: exactly one wins.

    Before the fix both read count 0 and both inserted (the only lock
    was per-process and queueing did not even take it)."""
    from backend import night
    from backend.models import UserPreference

    async def run():
        engine, maker = await _make_db(tmp_path)
        async with maker() as db:
            db.add(UserPreference(
                user_id="userfix50001",
                settings_json='{"night": {"max_items_per_night": 1}}'))
            await db.commit()

        # Deterministic interleave: session A queues (flushed, not yet
        # committed) while session B queues. Without an atomic reserve
        # B's count cannot see A's uncommitted row, so both pass cap 1.
        async def queue_b():
            async with maker() as db:
                try:
                    item, created = await night.queue_item(
                        db, user_id="userfix50001", kind="briefing",
                        title="two")
                    await db.commit()
                except ValueError as exc:
                    await db.rollback()
                    return ("refused", str(exc), False)
                return ("ok", item.id, created)

        async with maker() as db_a:
            item_a, _ = await night.queue_item(
                db_a, user_id="userfix50001", kind="briefing",
                title="one")
            task_b = asyncio.ensure_future(queue_b())
            await asyncio.sleep(0.3)
            await db_a.commit()
            result_b = await asyncio.wait_for(task_b, timeout=20)
        results = [("ok", item_a.id, True), result_b]
        await engine.dispose()
        return results

    results = asyncio.run(run())
    oks = [r for r in results if r[0] == "ok"]
    refused = [r for r in results if r[0] == "refused"]
    assert len(oks) == 1, results
    assert len(refused) == 1 and "cap" in refused[0][1], results


def test_night_run_reserve_is_atomic_and_locks_pruned():
    src = (_ROOT / "mainfiles/backend/night.py").read_text(encoding="utf-8")
    # Run path takes the same DB reserve before cap check + claim.
    assert src.count("_reserve_user_write_lock") >= 3  # def + queue + run
    # Cap-lock dict does not grow forever.
    assert "_release_cap_lock" in src


# --- 3. telling retention ------------------------------------------------------

def test_telling_retention_bounded_and_honest(tmp_path):
    from backend.telling import prune_tellings
    from backend.telling_models import TellingEvent

    async def run():
        engine, maker = await _make_db(tmp_path)
        now = datetime.now(UTC).replace(tzinfo=None)
        old = now - timedelta(days=120)
        rows = [
            # old acknowledged -> pruned
            TellingEvent(id="t-old-ack", user_id="userfix50001",
                         source="job", importance="info", title="old ack",
                         dedupe_key="k1", status="acknowledged",
                         acknowledged_at=old, created_at=old,
                         updated_at=old, deliver_after=old),
            # recent acknowledged -> kept (dedupe still protects)
            TellingEvent(id="t-new-ack", user_id="userfix50001",
                         source="job", importance="info", title="new ack",
                         dedupe_key="k2", status="acknowledged",
                         acknowledged_at=now, created_at=now,
                         updated_at=now, deliver_after=now),
            # corrupt acknowledged row (no ack stamp) old -> pruned
            TellingEvent(id="t-corrupt", user_id="userfix50001",
                         source="job", importance="info", title="corrupt",
                         dedupe_key="k3", status="acknowledged",
                         acknowledged_at=None, created_at=old,
                         updated_at=old, deliver_after=old),
            # old pending info -> pruned (stale digest noise)
            TellingEvent(id="t-old-info", user_id="userfix50001",
                         source="job", importance="info", title="old info",
                         dedupe_key="k4", status="pending",
                         created_at=old, updated_at=old, deliver_after=old),
            # old pending urgent -> NEVER pruned unseen
            TellingEvent(id="t-old-urgent", user_id="userfix50001",
                         source="job", importance="urgent",
                         title="old urgent", dedupe_key="k5",
                         status="pending", created_at=old,
                         updated_at=old, deliver_after=old),
            # another user's old ack -> untouched (owner-scoped)
            TellingEvent(id="t-other", user_id="someoneelse1",
                         source="job", importance="info", title="other",
                         dedupe_key="k6", status="acknowledged",
                         acknowledged_at=old, created_at=old,
                         updated_at=old, deliver_after=old),
        ]
        async with maker() as db:
            db.add_all(rows)
            await db.commit()
            pruned = await prune_tellings(
                db, user_id="userfix50001", now=now)
            await db.commit()
            from sqlalchemy import select
            left = {r.id for r in (await db.execute(
                select(TellingEvent))).scalars().all()}
        await engine.dispose()
        return pruned, left

    pruned, left = asyncio.run(run())
    assert pruned == 3, (pruned, left)
    assert left == {"t-new-ack", "t-old-urgent", "t-other"}, left


# --- 4. locked write: sooner plain 503 ----------------------------------------

def test_busy_timeout_is_bounded_and_plain():
    from backend.database import SQLITE_BUSY_TIMEOUT_SECONDS, plain_db_error

    assert 1 <= SQLITE_BUSY_TIMEOUT_SECONDS <= 10
    src = (_ROOT / "mainfiles/backend/database.py").read_text(
        encoding="utf-8")
    assert '"timeout": SQLITE_BUSY_TIMEOUT_SECONDS' in src
    assert "PRAGMA busy_timeout" in src
    status, message = plain_db_error(Exception("database is locked"))
    assert status == 503 and "not saved" in message
    main_src = (_ROOT / "mainfiles/backend/main.py").read_text(
        encoding="utf-8")
    assert "Retry-After" in main_src.split(
        "operational_error_handler")[1][:1200]


def test_locked_write_fails_sooner_than_30s(tmp_path):
    """Hold the write lock externally; Sangam's engine must give up
    with 'database is locked' well before the old 30 s hang."""
    from backend.database import SQLITE_BUSY_TIMEOUT_SECONDS
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.ext.asyncio import create_async_engine

    db_path = tmp_path / "locked.db"
    con = sqlite3.connect(db_path)
    con.execute("CREATE TABLE t (id INTEGER)")
    con.execute("BEGIN IMMEDIATE")
    con.execute("INSERT INTO t VALUES (1)")
    try:
        async def run():
            engine = create_async_engine(
                f"sqlite+aiosqlite:///{db_path}",
                connect_args={
                    "timeout": SQLITE_BUSY_TIMEOUT_SECONDS,
                    "check_same_thread": False})
            started = time.monotonic()
            try:
                async with engine.begin() as conn:
                    await conn.execute(text("INSERT INTO t VALUES (2)"))
            finally:
                await engine.dispose()
            return time.monotonic() - started

        with pytest.raises(OperationalError) as caught:
            asyncio.run(run())
        assert "locked" in str(caught.value).lower()
    finally:
        con.rollback()
        con.close()


# --- 5. allow_always per-tool semantics ---------------------------------------

async def _approval_setup(tmp_path, choices):
    from backend.models import ToolPermission
    from sqlalchemy import text

    engine, maker = await _make_db(tmp_path)
    if len({tool for tool, _choice in choices}) != len(choices):
        # FIX6-REL: duplicate rows now need the legacy shape — the
        # unique index (ix_tool_permissions_user_tool_unique)
        # forbids them on a current database. Drop it to pin the
        # safest-first resolution that still guards a pre-upgrade
        # or partially-upgraded database.
        async with engine.begin() as conn:
            await conn.execute(text(
                "DROP INDEX ix_tool_permissions_user_tool_unique"))
    async with maker() as db:
        for i, (tool, choice) in enumerate(choices):
            db.add(ToolPermission(id=f"tperm-fix5-{i}",
                                  user_id="userfix50001",
                                  tool=tool, choice=choice))
        await db.commit()
    return engine, maker


def test_chat_honours_stored_deny_for_non_gated_tool(tmp_path, monkeypatch):
    """deny_always means never — also in chat, also for tools that are
    not on the chat approval list (code-agent path already honoured
    it; chat returned True before even reading the choice)."""
    from backend.providers import _chat_approval

    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "0.01")

    async def run():
        engine, maker = await _approval_setup(
            tmp_path, [("search_memory", "deny_always")])
        async with maker() as db:
            call = SimpleNamespace(name="search_memory", arguments={},
                                   id="c1")
            result = await _chat_approval(
                call, db=db, user_id="userfix50001")
        await engine.dispose()
        return result

    assert asyncio.run(run()) is False


def test_chat_honours_stored_ask_for_non_gated_tool(tmp_path, monkeypatch):
    """An explicit stored 'ask' gates the tool in chat too; with no
    answer it times out denied instead of running silently."""
    from backend.providers import _chat_approval

    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "0.01")

    async def run():
        engine, maker = await _approval_setup(
            tmp_path, [("search_memory", "ask")])
        async with maker() as db:
            call = SimpleNamespace(name="search_memory", arguments={},
                                   id="c2")
            result = await _chat_approval(
                call, db=db, user_id="userfix50001")
        await engine.dispose()
        return result

    assert asyncio.run(run()) is False


def test_allow_always_set_setting_does_not_cover_sensitive_keys(
        tmp_path, monkeypatch):
    """allow_always on set_setting covers ordinary settings; a
    sensitive key (LAN reach / spend / approval rules) still asks —
    the per-tool grant was never a blanket for those."""
    from backend.capability_manifest import SENSITIVE_SETTINGS
    from backend.providers import _chat_approval

    assert SENSITIVE_SETTINGS, "need a sensitive key to pin against"
    sensitive = sorted(SENSITIVE_SETTINGS)[0]
    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "0.01")

    async def run():
        engine, maker = await _approval_setup(
            tmp_path, [("set_setting", "allow_always")])
        async with maker() as db:
            ordinary = SimpleNamespace(
                name="set_setting",
                arguments={"key": "theme", "value": "dark"}, id="c3")
            secret = SimpleNamespace(
                name="set_setting",
                arguments={"key": sensitive, "value": True}, id="c4")
            ordinary_ok = await _chat_approval(
                ordinary, db=db, user_id="userfix50001")
            secret_ok = await _chat_approval(
                secret, db=db, user_id="userfix50001")
        await engine.dispose()
        return ordinary_ok, secret_ok

    ordinary_ok, secret_ok = asyncio.run(run())
    assert ordinary_ok is True
    assert secret_ok is False  # asked, timed out, not silently allowed


def test_duplicate_permission_rows_deny_wins(tmp_path):
    """Corrupt/duplicate rows (concurrent upserts, no unique
    constraint): a deny must never be shadowed by a duplicate allow,
    whichever row the database returns first."""
    from backend.permission_policy import load_tool_choice

    async def run():
        engine, maker = await _approval_setup(tmp_path, [
            ("run_bash", "allow_always"),
            ("run_bash", "deny_always"),
            ("write_file", "allow_always"),
            ("write_file", "ask"),
        ])
        async with maker() as db:
            bash = await load_tool_choice(db, "userfix50001", "run_bash")
            write = await load_tool_choice(db, "userfix50001", "write_file")
        await engine.dispose()
        return bash, write

    bash, write = asyncio.run(run())
    assert bash == "deny_always"
    assert write == "ask"  # ask beats allow: fail towards asking


# --- 6. unbounded lock dicts ---------------------------------------------------

def test_artifact_kv_locks_do_not_grow_forever():
    from backend import artifact_kv

    async def run():
        for i in range(5):
            async with artifact_kv.artifact_kv_write_lock(f"art-{i}"):
                pass
        return len(artifact_kv._write_locks)

    assert asyncio.run(run()) == 0


def test_executor_mutation_locks_do_not_grow_forever(tmp_path):
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import registry

    async def run():
        executor = ToolExecutor(registry)
        for i in range(5):
            found = executor._mutation_lock(
                "write_file", {"path": str(tmp_path / f"f{i}.txt")})
            assert found is not None
            key, lock = found
            try:
                async with lock:
                    pass
            finally:
                executor._release_mutation_lock(key, lock)
        return len(executor._mutation_locks)

    assert asyncio.run(run()) == 0


def test_idle_cap_sits_above_declared_tool_bound():
    """FIX5 seam (jarvis x reliability): the executor honours a
    declared tool bound up to 330 s (wait_timer/run_bash 300 s +
    grace); the stream idle cap must sit above it or a legitimate
    max-length tool call is cut as "model stopped sending"."""
    from backend.api_routes.chat_stream_routes import (
        PROVIDER_IDLE_TIMEOUT_SECONDS,
    )

    executor_src = (_ROOT / "mainfiles/backend/tools/"
                    "executor.py").read_text(encoding="utf-8")
    assert "330.0" in executor_src
    assert PROVIDER_IDLE_TIMEOUT_SECONDS > 330
