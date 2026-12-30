"""
database.py — async SQLAlchemy engine, session factory, and the Base
declarative class that models.py builds ORM tables from.
"""
import asyncio
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool, StaticPool
from sqlalchemy.schema import CreateIndex

from .config import settings

_engine = None

# FIX5-REL: how long a write waits on SQLite's lock before the
# plain 503 ("busy, not saved, try again"). Was 30 s — a locked
# write hung the request (and the phone) for half a minute before
# saying anything. 8 s still rides out legitimate short write
# transactions (chat persistence, cap reserves, imports commit in
# well under it) and fails sooner/safer when another process truly
# holds the database. Nothing is half-saved either way: the failed
# transaction rolls back whole.
SQLITE_BUSY_TIMEOUT_SECONDS = 8


def _sqlite_pool_kwargs(url: str) -> dict[str, Any]:
    """Pool settings for a SQLite URL (P11-PERF).

    File-backed databases get a real pool: NullPool opened a brand-new
    aiosqlite connection (thread + file open + pragmas) for every
    session — measured 1.8 ms median connect+SELECT 1 vs 0.35 ms
    pooled, a tax on every request and chat turn. In-memory databases
    get StaticPool (P26-HARNESS): NullPool there meant every checkout
    was a brand-new empty database, so ``init_db``/``create_all``
    tables vanished before the next session — the documented
    in-memory mode (``sqlite+aiosqlite://``) could not work at all,
    and test files only passed when a predecessor had leaked a
    file-backed ``DATABASE_URL``/engine into the process. One shared
    connection is the only coherent in-memory pool, so it applies
    even under the kill switch. Kill switch: ``SANGAM_DB_POOL=0``
    (or ``off``/``null``) restores NullPool for file databases.
    """
    lowered = url.lower()
    if ":memory:" in lowered or "mode=memory" in lowered \
            or lowered.rstrip("/").endswith(("sqlite:", "sqlite+aiosqlite:")):
        return {"poolclass": StaticPool}
    if os.environ.get("SANGAM_DB_POOL", "").strip().lower() in (
            "0", "off", "null", "false", "no"):
        return {"poolclass": NullPool}
    return {"pool_size": 5, "max_overflow": 10, "pool_timeout": 30}


def _create_engine():
    """Create the async engine with current settings.

    This is a function (not a module-level constant) so tests can control
    when the engine is created by setting DATABASE_URL in settings before
    the first call.
    """
    _connect_args = {}
    _engine_kwargs: dict[str, Any] = {
        "echo": settings.DEBUG,
        "future": True,
    }
    database_url: Any = settings.DATABASE_URL
    if str(settings.DATABASE_URL).startswith("sqlite"):
        _connect_args = {"timeout": SQLITE_BUSY_TIMEOUT_SECONDS,
                         "check_same_thread": False}
        _engine_kwargs.update(_sqlite_pool_kwargs(str(settings.DATABASE_URL)))
        # WB-STARTUP: config percent-quotes the default DB path (a
        # folder containing ? or # would otherwise truncate the URL),
        # but SQLAlchemy does not unquote it back — without this the
        # database would silently move to a literal %20/%3F folder.
        from urllib.parse import unquote

        from sqlalchemy.engine import URL, make_url

        parsed = make_url(str(settings.DATABASE_URL))
        if parsed.database and "%" in parsed.database:
            database_url = URL.create(
                parsed.drivername,
                database=unquote(parsed.database),
                query=parsed.query)
    _engine_kwargs["connect_args"] = _connect_args

    return create_async_engine(database_url, **_engine_kwargs)


def _sqlite_synchronous() -> str | None:
    """Opt-in WAL durability/performance trade (P16-PERF).

    Measured on this disk: a single-row commit costs ~23 ms at the
    SQLite default (FULL fsync per commit) vs ~0.04 ms at NORMAL,
    and Sangam commits on every chat turn / audit / usage row — a
    real weak-laptop tax. But NORMAL in WAL can roll back the last
    transaction(s) on power loss (never corruption, never app-crash
    loss), so it is NOT the default: durability wins unless the
    operator explicitly sets ``SANGAM_DB_SYNCHRONOUS=normal``.
    ``full`` pins the default explicitly. Anything else is ignored
    (never interpolated into SQL)."""
    value = os.environ.get("SANGAM_DB_SYNCHRONOUS", "").strip().lower()
    if value == "normal":
        return "NORMAL"
    if value == "full":
        return "FULL"
    return None


def _force_close_aiosqlite(dbapi_connection: Any) -> None:
    """Force-close an aiosqlite connection without ``stop()``.

    P51B29-A (J13): aiosqlite < 0.22.1 has no ``Connection.stop()``,
    so SQLAlchemy's terminate force-close raises NotImplementedError
    and the pool logs a Traceback. Mirror 0.22.1's stop() (queue a
    close-and-stop on the connection thread) and interrupt first so
    a long query does not hold the close queue. Best effort only:
    this runs while a connection is already being discarded.
    """
    driver = (getattr(dbapi_connection, "_connection", None)
              or getattr(dbapi_connection, "driver_connection", None))
    if driver is None:
        return
    # Interrupt first on every version: stop()/close queue behind
    # a running query on the connection thread, so without this a
    # long query holds the discarded connection (and shutdown)
    # until it finishes on its own.
    sqlite_conn = getattr(driver, "_connection", None)
    try:
        if sqlite_conn is not None:
            sqlite_conn.interrupt()
    except Exception:  # noqa: BLE001
        pass
    stop = getattr(driver, "stop", None)
    if callable(stop):
        try:
            stop()
        except Exception:  # noqa: BLE001 — discarding anyway
            pass
        return
    try:
        driver._running = False
    except Exception:  # noqa: BLE001
        pass

    def _close_and_stop() -> Any:
        conn = getattr(driver, "_connection", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
            driver._connection = None
        # aiosqlite's run() breaks on its sentinel object; returning
        # it is not enough, so queue it via _stop_running below.
        return None

    tx = getattr(driver, "_tx", None)
    if tx is None:
        _close_and_stop()
        return
    try:
        future = asyncio.get_running_loop().create_future()
    except RuntimeError:
        future = None
    if future is None:
        # No loop to complete a queued future on (GC/shutdown):
        # stop the thread and close directly, best effort.
        stop_running = getattr(driver, "_stop_running", None)
        if callable(stop_running):
            try:
                stop_running()
            except Exception:  # noqa: BLE001
                pass
        _close_and_stop()
        return
    tx.put_nowait((future, _close_and_stop))
    stop_running = getattr(driver, "_stop_running", None)
    if callable(stop_running):
        try:
            stop_running()
        except Exception:  # noqa: BLE001
            pass


def _install_terminate_guard(engine: Any) -> None:
    """Keep pool terminate from logging a Traceback (J13).

    Reproduced P51B29-A: cancelling a request twice (disconnect +
    stop/reload) cancels SQLAlchemy's shielded graceful terminate
    close; it then force-closes and either raises
    NotImplementedError (aiosqlite < 0.22.1, no stop()) or
    re-raises CancelledError (aiosqlite >= 0.22.1) — the pool logs
    either as an ERROR Traceback in the owner's backend log, which
    is journey J13 failing 13/14. The connection is discarded
    either way and the original cancellation still propagates from
    the operation that was cancelled, so terminate itself must not
    raise: force-close via the shim above and return quietly.
    """
    dialect = engine.sync_engine.dialect
    if getattr(dialect, "driver", None) != "aiosqlite":
        return
    if getattr(dialect, "_sangam_terminate_guard", False):
        return
    original = dialect.do_terminate

    def do_terminate(dbapi_connection: Any) -> None:
        try:
            original(dbapi_connection)
        except NotImplementedError:
            _force_close_aiosqlite(dbapi_connection)
        except asyncio.CancelledError:
            # Force-close already ran inside terminate; swallowing
            # here only stops the pool logging a Traceback. The
            # cancelled operation still raises CancelledError.
            _force_close_aiosqlite(dbapi_connection)

    dialect.do_terminate = do_terminate
    dialect._sangam_terminate_guard = True


def get_engine():
    """Get or create the async engine (lazy initialization)."""
    global _engine
    if _engine is None:
        _engine = _create_engine()
        _install_terminate_guard(_engine)  # P51B29-A J13

        @event.listens_for(_engine.sync_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, connection_record):
            # FIX4-REL: blob bytes in a TEXT column made sqlite3 raise
            # "Could not decode to UTF-8" on CAST(... AS VARCHAR)
            # reads (chat detail/export) before any type processor
            # could help. Decode with replacement instead: the damaged
            # row stays readable/deletable, the surface never 500s.
            # Blob-typed values (LargeBinary) are unaffected —
            # text_factory only runs for TEXT-typed results.
            _tolerant_text = lambda b: b.decode(  # noqa: E731
                "utf-8", "replace")
            for _target in (dbapi_connection,
                            getattr(dbapi_connection,
                                    "driver_connection", None)):
                if _target is not None:
                    try:
                        _target.text_factory = _tolerant_text
                    except Exception:  # noqa: BLE001 — best effort
                        pass
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("PRAGMA journal_mode = WAL")
            # FIX5-REL: same bounded busy wait on every pooled
            # connection, not only the connect-arg path.
            cursor.execute(
                f"PRAGMA busy_timeout = "
                f"{SQLITE_BUSY_TIMEOUT_SECONDS * 1000}")
            synchronous = _sqlite_synchronous()
            if synchronous is not None:
                cursor.execute(f"PRAGMA synchronous = {synchronous}")
            cursor.close()
    return _engine


class _EngineProxy:
    """Proxy that lazily initializes the engine on first attribute access."""

    def __getattr__(self, name):
        return getattr(get_engine(), name)


engine = _EngineProxy()


class _ShieldedAsyncSession(AsyncSession):
    """AsyncSession whose close survives task cancellation.

    P51B22-H (J13 hunt): the intermittent pool-terminate Traceback
    in the backend log (P51B21-H, 2 of 4 E2E runs) comes from a
    session close cancelled mid-flight (client disconnect / reload
    / stop): SQLAlchemy invalidates the pooled aiosqlite
    connection, terminate's graceful close is cancelled, and the
    force-close path had no aiosqlite ``stop()`` to call on the
    then-pinned aiosqlite 0.20, so the pool logged the traceback
    (P51B29-A: pin bumped to 0.22.1 + terminate guard for the
    re-cancel path shielded close alone cannot cover).
    shielded_session() already protected get_db and the chat
    stream's own sessions (FIX19/FIX21), but ~160 direct
    ``AsyncSessionLocal()`` sites remained unshielded. Shielding
    close here protects every session the factory makes;
    cancellation still propagates immediately, the close finishes
    in the background and the connection returns to the pool
    cleanly instead of being terminated.
    """

    async def close(self) -> None:
        import asyncio

        close_task = asyncio.ensure_future(super().close())
        try:
            await asyncio.shield(close_task)
        except asyncio.CancelledError:
            close_task.add_done_callback(
                lambda t: None if t.cancelled() else t.exception())
            raise


class _SessionFactoryProxy:
    """Proxy that lazily binds to the engine on first use."""

    def __call__(self, **kwargs):
        return async_sessionmaker(bind=get_engine(), class_=_ShieldedAsyncSession, expire_on_commit=False)(**kwargs)

    def __getattr__(self, name):
        return getattr(async_sessionmaker(bind=get_engine(), class_=_ShieldedAsyncSession, expire_on_commit=False), name)


AsyncSessionLocal = _SessionFactoryProxy()


class Base(DeclarativeBase):
    # FIX3-REL: annotation-inferred datetime/date columns get the
    # tolerant read side too (explicit ``mapped_column(DateTime)``
    # sites import the same type as ``DateTime``). One corrupt or
    # legacy stored timestamp must never 500 a whole surface; see
    # backend/tolerant_types.py. Schema/bind format unchanged.
    from datetime import date as _date
    from datetime import datetime as _datetime

    from .tolerant_types import TolerantBoolean as _TolerantBoolean
    from .tolerant_types import TolerantDate as _TolerantDate
    from .tolerant_types import TolerantDateTime as _TolerantDateTime
    from .tolerant_types import TolerantFloat as _TolerantFloat
    from .tolerant_types import TolerantInteger as _TolerantInteger
    from .tolerant_types import TolerantString as _TolerantString

    type_annotation_map = {
        _datetime: _TolerantDateTime,
        _date: _TolerantDate,
        int: _TolerantInteger,
        float: _TolerantFloat,
        bool: _TolerantBoolean,
        # FIX4-REL: blob bytes in a text column read as replacement
        # text, never bytes into JSON serialisation.
        str: _TolerantString,
    }


async def _add_missing_columns(conn: Any) -> None:
    """Idempotently add columns introduced after a table already exists.

    create_all won't alter existing tables, so lightweight ALTERs keep
    existing local SQLite databases in sync without a full Alembic run.
    """
    from sqlalchemy import text

    needed: dict[str, dict[str, str]] = {
        "uploaded_files": {
            "owner_id": "ALTER TABLE uploaded_files ADD COLUMN owner_id VARCHAR(12) REFERENCES users(id) ON DELETE CASCADE",
            "deletion_pending": "ALTER TABLE uploaded_files ADD COLUMN deletion_pending BOOLEAN NOT NULL DEFAULT 0",
        },
        "projects": {
            "archived_at": "ALTER TABLE projects ADD COLUMN archived_at DATETIME",
            "archive_retention_days": "ALTER TABLE projects ADD COLUMN archive_retention_days INTEGER",
            "default_model": "ALTER TABLE projects ADD COLUMN default_model VARCHAR(200)",
            "allow_model_tools": "ALTER TABLE projects ADD COLUMN allow_model_tools BOOLEAN NOT NULL DEFAULT 1",
            "memory": "ALTER TABLE projects ADD COLUMN memory TEXT",
            "use_conversation_memory": "ALTER TABLE projects ADD COLUMN use_conversation_memory BOOLEAN NOT NULL DEFAULT 0",
            "instructions_trusted": "ALTER TABLE projects ADD COLUMN instructions_trusted BOOLEAN NOT NULL DEFAULT 1",
        },
        "chats": {
            "instructions": "ALTER TABLE chats ADD COLUMN instructions TEXT",
            "use_saved_memory": "ALTER TABLE chats ADD COLUMN use_saved_memory BOOLEAN NOT NULL DEFAULT 1",
            "archive_retention_days": "ALTER TABLE chats ADD COLUMN archive_retention_days INTEGER",
            "archived_at": "ALTER TABLE chats ADD COLUMN archived_at DATETIME",
            "group_name": "ALTER TABLE chats ADD COLUMN group_name VARCHAR(80)",
            "project_id": "ALTER TABLE chats ADD COLUMN project_id VARCHAR(12) REFERENCES projects(id) ON DELETE SET NULL",
            "owner_id": "ALTER TABLE chats ADD COLUMN owner_id VARCHAR(12) REFERENCES users(id) ON DELETE CASCADE",
            # P7-1: foreign chat import provenance + dedup fingerprint.
            "import_source": "ALTER TABLE chats ADD COLUMN import_source VARCHAR(32)",
            "import_fingerprint": "ALTER TABLE chats ADD COLUMN import_fingerprint VARCHAR(64)",
            # P8-CHAT-2 locked chat.
            "locked": "ALTER TABLE chats ADD COLUMN locked BOOLEAN NOT NULL DEFAULT 0",
        },
        "custom_agents": {
            "approval_policy":
                "ALTER TABLE custom_agents ADD COLUMN approval_policy VARCHAR(20) DEFAULT 'default'",
            "cost_budget":
                "ALTER TABLE custom_agents ADD COLUMN cost_budget FLOAT DEFAULT 0.0",
            # P3-33 column was missing here (existing DBs lacked it).
            "mcp_enabled":
                "ALTER TABLE custom_agents ADD COLUMN mcp_enabled BOOLEAN NOT NULL DEFAULT 0",
            # P8-AGENT-1.
            "skill_names":
                "ALTER TABLE custom_agents ADD COLUMN skill_names TEXT",
            "tags":
                "ALTER TABLE custom_agents ADD COLUMN tags TEXT",
            "suggested_prompts":
                "ALTER TABLE custom_agents ADD COLUMN suggested_prompts TEXT",
            "config_version":
                "ALTER TABLE custom_agents ADD COLUMN config_version INTEGER NOT NULL DEFAULT 1",
            # P8-AGENT-2 workspace-agent shape.
            "avatar_initials":
                "ALTER TABLE custom_agents ADD COLUMN avatar_initials VARCHAR(4)",
            "avatar_color":
                "ALTER TABLE custom_agents ADD COLUMN avatar_color VARCHAR(16)",
            "background":
                "ALTER TABLE custom_agents ADD COLUMN background VARCHAR(32)",
            "voice_id":
                "ALTER TABLE custom_agents ADD COLUMN voice_id VARCHAR(64)",
            "share_visibility":
                "ALTER TABLE custom_agents ADD COLUMN share_visibility VARCHAR(16) NOT NULL DEFAULT 'private'",
            "share_token":
                "ALTER TABLE custom_agents ADD COLUMN share_token VARCHAR(80)",
            # SB-08: share expiry; NULL legacy links are dead.
            "share_expires_at":
                "ALTER TABLE custom_agents ADD COLUMN share_expires_at DATETIME",
        },
        "undo_journal": {
            "updated_at": "ALTER TABLE undo_journal ADD COLUMN updated_at DATETIME",
        },
        "agent_runs": {
            "agent_id":
                "ALTER TABLE agent_runs ADD COLUMN agent_id VARCHAR(12)",
        },
        # Provider keys scoping (SG-0094 / SG-0147) + P7-5 pool:
        # the primary-key shape is rebuilt by
        # _rebuild_provider_keys_pk below; these only add columns so
        # a failed rebuild still leaves a readable table.
        "provider_keys": {
            "user_id": "ALTER TABLE provider_keys ADD COLUMN user_id VARCHAR(12) REFERENCES users(id) ON DELETE CASCADE",
            "label": "ALTER TABLE provider_keys ADD COLUMN label VARCHAR(80) NOT NULL DEFAULT ''",
            "priority": "ALTER TABLE provider_keys ADD COLUMN priority INTEGER NOT NULL DEFAULT 0",
            "enabled": "ALTER TABLE provider_keys ADD COLUMN enabled BOOLEAN NOT NULL DEFAULT 1",
            "terminal_reason": "ALTER TABLE provider_keys ADD COLUMN terminal_reason VARCHAR(40)",
            "cooldown_until": "ALTER TABLE provider_keys ADD COLUMN cooldown_until DATETIME",
            "consecutive_failures": "ALTER TABLE provider_keys ADD COLUMN consecutive_failures INTEGER NOT NULL DEFAULT 0",
            "last_error_category": "ALTER TABLE provider_keys ADD COLUMN last_error_category VARCHAR(40)",
            "last_used_at": "ALTER TABLE provider_keys ADD COLUMN last_used_at DATETIME",
            "created_at": "ALTER TABLE provider_keys ADD COLUMN created_at DATETIME",
        },
        # P4-B2 (D-P4-B2-2): diagram brands gained an owner column.
        # Nullable on purpose: pre-scoping rows have no owner and
        # stay legacy-readable (see DiagramBrand).
        "diagram_brands": {
            "user_id": "ALTER TABLE diagram_brands ADD COLUMN user_id VARCHAR(64)",
        },
        # P5-C: engineering pipelines gained an owner column.
        # Nullable on purpose: pre-scoping rows have no owner and
        # stay legacy-readable (see EngineeringPipeline).
        "engineering_pipelines": {
            "user_id": "ALTER TABLE engineering_pipelines ADD COLUMN user_id VARCHAR(64)",
        },
        # Deep-read Wave-2: message-evidence persistence + graph hardening.
        # (New tables — goals, pending_pairings, note_link_index — are
        # covered by create_all; only new columns on existing tables
        # need rows here.)
        "security_runs": {
            "browser_cancelled":
                "ALTER TABLE security_runs ADD COLUMN browser_cancelled BOOLEAN NOT NULL DEFAULT 0",
        },
        "messages": {
            # response_time was missing here (found by the Alembic
            # equivalence diff, stabilisation batch 1): the model has the
            # column but neither the chain nor this table listed it, so
            # existing databases upgraded by startup lacked it.
            "response_time":
                "ALTER TABLE messages ADD COLUMN response_time FLOAT",
            "tool_calls_json":
                "ALTER TABLE messages ADD COLUMN tool_calls_json TEXT",
            "citations_json":
                "ALTER TABLE messages ADD COLUMN citations_json TEXT",
            "artifacts_json":
                "ALTER TABLE messages ADD COLUMN artifacts_json TEXT",
            "generation_json": "ALTER TABLE messages ADD COLUMN generation_json TEXT",
            "labels_json": "ALTER TABLE messages ADD COLUMN labels_json TEXT",
        },
        # SG-0301 (D-RV-3): per-round evidence-sufficiency log.
        "research_jobs": {
            "evidence_json":
                "ALTER TABLE research_jobs ADD COLUMN evidence_json TEXT NOT NULL DEFAULT '[]'",
        },
        # P3-74 (#55): Gotify event matrix + failure hygiene columns.
        # P9-BACKEND: P8-CHAT-2 priority_overrides_json lives in THIS
        # block — a second "gotify_channels" key earlier in the dict
        # silently overwrote it, so upgraded DBs never gained the
        # priority column.
        "gotify_channels": {
            "priority_overrides_json": "ALTER TABLE gotify_channels ADD COLUMN priority_overrides_json TEXT NOT NULL DEFAULT '{}'",
            "notify_backup_succeeded": "ALTER TABLE gotify_channels ADD COLUMN notify_backup_succeeded BOOLEAN NOT NULL DEFAULT 0",
            "notify_backup_failed": "ALTER TABLE gotify_channels ADD COLUMN notify_backup_failed BOOLEAN NOT NULL DEFAULT 0",
            "notify_system_alert": "ALTER TABLE gotify_channels ADD COLUMN notify_system_alert BOOLEAN NOT NULL DEFAULT 0",
            "consecutive_failures": "ALTER TABLE gotify_channels ADD COLUMN consecutive_failures INTEGER NOT NULL DEFAULT 0",
            "auto_disabled": "ALTER TABLE gotify_channels ADD COLUMN auto_disabled BOOLEAN NOT NULL DEFAULT 0",
            "disabled_reason": "ALTER TABLE gotify_channels ADD COLUMN disabled_reason TEXT",
        },
        # P3-76 (D-P3-76-1): watched-source kinds + auto-poll + stale.
        "watched_folders": {
            "kind": "ALTER TABLE watched_folders ADD COLUMN kind VARCHAR(16) NOT NULL DEFAULT 'folder'",
            "poll_interval_minutes": "ALTER TABLE watched_folders ADD COLUMN poll_interval_minutes INTEGER NOT NULL DEFAULT 0",
            "stale_count": "ALTER TABLE watched_folders ADD COLUMN stale_count INTEGER NOT NULL DEFAULT 0",
            "last_checked_at": "ALTER TABLE watched_folders ADD COLUMN last_checked_at DATETIME",
            "source_ref": "ALTER TABLE watched_folders ADD COLUMN source_ref VARCHAR(200) NOT NULL DEFAULT ''",
            # P8-CONN-1: GitHub repo-scope sync.
            "remote_branch": "ALTER TABLE watched_folders ADD COLUMN remote_branch VARCHAR(200) NOT NULL DEFAULT ''",
            "remote_path": "ALTER TABLE watched_folders ADD COLUMN remote_path VARCHAR(512) NOT NULL DEFAULT ''",
            "token_encrypted": "ALTER TABLE watched_folders ADD COLUMN token_encrypted BLOB NOT NULL DEFAULT ''",
        },
        # P7-10: programmable automations (expiry, persisted check
        # state, run counters). automation_runs is a new table and is
        # covered by create_all.
        "automations": {
            "expires_at": "ALTER TABLE automations ADD COLUMN expires_at DATETIME",
            "check_state_json": "ALTER TABLE automations ADD COLUMN check_state_json TEXT NOT NULL DEFAULT '{}'",
            "total_runs": "ALTER TABLE automations ADD COLUMN total_runs INTEGER NOT NULL DEFAULT 0",
            "model_runs": "ALTER TABLE automations ADD COLUMN model_runs INTEGER NOT NULL DEFAULT 0",
            # P22-AUTO-AGENT: durable run lease (multi-process
            # overlap guard); both nullable — no lease, no holder.
            "running_token": "ALTER TABLE automations ADD COLUMN running_token VARCHAR(64)",
            "running_since": "ALTER TABLE automations ADD COLUMN running_since DATETIME",
        },
        # P7-2b: QR secret hash + requesting-device binding.
        "pending_pairings": {
            "secret_hash": "ALTER TABLE pending_pairings ADD COLUMN secret_hash VARCHAR(64)",
            "requested_ip": "ALTER TABLE pending_pairings ADD COLUMN requested_ip VARCHAR(64)",
            "requested_ua": "ALTER TABLE pending_pairings ADD COLUMN requested_ua VARCHAR(512)",
            "failed_attempts": "ALTER TABLE pending_pairings ADD COLUMN failed_attempts INTEGER NOT NULL DEFAULT 0",
        },
        # P8-LIFE-1: published page description.
        "published_pages": {
            "description": "ALTER TABLE published_pages ADD COLUMN description VARCHAR(300) NOT NULL DEFAULT ''",
        },
        # SB-02: persisted arming acknowledgement for workflow
        # send effects; NULL on legacy rows fails closed at
        # execution time until the owner re-arms with the ack.
        "workflows": {
            "effect_ack_hash":
                "ALTER TABLE workflows ADD COLUMN effect_ack_hash VARCHAR(64)",
        },
        # SB-08: shared-note snapshot columns.
        "quick_notes": {
            "share_snapshot_title":
                "ALTER TABLE quick_notes ADD COLUMN share_snapshot_title VARCHAR(200)",
            "share_snapshot_body":
                "ALTER TABLE quick_notes ADD COLUMN share_snapshot_body TEXT",
        },
        "memory_relations": {
            "confidence":
                "ALTER TABLE memory_relations ADD COLUMN confidence FLOAT DEFAULT 1.0",
            "source_ref":
                "ALTER TABLE memory_relations ADD COLUMN source_ref VARCHAR(512) DEFAULT ''",
            # P3-2: Graphify-style edge provenance tag (extracted/inferred).
            "provenance":
                "ALTER TABLE memory_relations ADD COLUMN provenance VARCHAR(16) NOT NULL DEFAULT 'extracted'",
        },
    }
    for link_table in ("project_files", "project_documents", "project_notes", "project_webpages"):
        needed[link_table] = {
            "source_priority": f"ALTER TABLE {link_table} ADD COLUMN source_priority VARCHAR(9) NOT NULL DEFAULT 'normal'",
            "source_trusted": f"ALTER TABLE {link_table} ADD COLUMN source_trusted BOOLEAN NOT NULL DEFAULT 0",
        }
    # P48-PERF: one joined pragma_table_info scan for every table's
    # columns, instead of a PRAGMA round-trip per table (201
    # statements on every startup of an existing database — the
    # explicit list plus all 185 metadata tables — measured
    # 66-85 ms median on the shared VM, the largest slice of
    # init_db). The map is updated as ALTERs land, so the generic
    # pass below sees explicit additions exactly as the old
    # re-read did. If the joined scan itself fails (mocked
    # connection, ancient SQLite), fall back to the per-table
    # PRAGMA reads so upgrade behaviour is unchanged.
    columns_by_table: dict[str, set[str]] | None = None
    try:
        result = await conn.execute(text(
            "SELECT m.name, p.name FROM sqlite_master m "
            "JOIN pragma_table_info(m.name) p WHERE m.type = 'table'"))
        columns_by_table = {}
        for table_name, column_name in result.fetchall():
            columns_by_table.setdefault(table_name, set()).add(column_name)
    except Exception:
        columns_by_table = None

    async def _existing_columns(table: str) -> set[str] | None:
        if columns_by_table is not None:
            return columns_by_table.get(table, set())
        try:
            result = await conn.execute(text(f"PRAGMA table_info({table})"))
            return {row[1] for row in result.fetchall()}
        except Exception:
            return None

    for table, cols in needed.items():
        if columns_by_table is not None and table not in columns_by_table:
            continue  # create_all owns new tables; ALTER would only fail
        existing = await _existing_columns(table)
        if existing is None:
            continue
        for col, ddl in cols.items():
            if col not in existing:
                try:
                    await conn.execute(text(ddl))
                    existing.add(col)
                except Exception:
                    pass
    # P39-CHATFIX: generic backstop. The explicit table above missed
    # real columns (chats.summary / key_topics / summarized_at /
    # parent_chat_id / forked_from_message_id /
    # compacted_through_message_id, messages.feedback / media_json…),
    # so an upgraded database whose table predates them failed every
    # ORM select on that table — chat history 500'd while models
    # loaded fine. Any model column missing from an existing table is
    # added nullable (SQLite cannot add NOT NULL without a default;
    # readers already tolerate legacy NULLs). Explicit entries above
    # keep their richer defaults and run first.
    from sqlalchemy.dialects import sqlite as _sqlite_dialect

    for table in Base.metadata.sorted_tables:
        existing = await _existing_columns(table.name)
        if not existing:
            continue  # create_all owns new tables
        for column in table.columns:
            if column.name in existing or column.primary_key:
                continue
            try:
                col_type = column.type.compile(
                    dialect=_sqlite_dialect.dialect())
            except Exception:
                col_type = "TEXT"
            try:
                await conn.execute(text(
                    f"ALTER TABLE {table.name} "
                    f"ADD COLUMN {column.name} {col_type}"))
                existing.add(column.name)
            except Exception:
                pass


async def _protect_legacy_secrets(conn: Any) -> None:
    """FIX5-SEC: encrypt/hash legacy plaintext secrets at startup.

    ``workflows.webhook_secret`` (HMAC key) and
    ``custom_agents.share_token`` (bearer link) were plaintext at
    rest. New writes store ``enc:v1:`` Fernet / ``sha256:`` hash
    (backend/security.py); this sweep upgrades rows that predate
    that — including a restored old backup — so plaintext does not
    linger until first use. Existing signed webhooks and share
    links keep working: the raw values are unchanged, only their
    stored form is. Idempotent (prefixed rows are skipped) and
    best-effort: a missing/invalid MASTER_KEY leaves webhook
    secrets untouched (the webhook handler still verifies the
    legacy form and upgrades on first use once a key exists) and
    never blocks startup. SQLite does not enforce VARCHAR length,
    so widened values fit existing tables; the Alembic revision
    widens the declared types for strict databases.
    """
    import logging as _logging
    import re as _re

    from sqlalchemy import text

    from .security import (
        EncryptionError,
        encrypt_webhook_secret,
        hash_share_token,
    )

    log = _logging.getLogger(__name__)
    try:
        rows = (await conn.execute(text(
            "SELECT id, share_token FROM custom_agents "
            "WHERE share_token IS NOT NULL "
            "AND share_token NOT LIKE 'sha256:%'"))).fetchall()
        if not isinstance(rows, (list, tuple)):
            rows = []
        for row_id, stored in rows:
            if not isinstance(stored, str) or not stored:
                continue
            # A bare 64-hex value cannot be a minted raw token
            # (those are 40 chars); it is already a hash missing
            # its prefix — prefix it, do not hash the hash.
            upgraded = ("sha256:" + stored
                        if _re.fullmatch(r"[0-9a-f]{64}", stored)
                        else hash_share_token(stored))
            await conn.execute(
                text("UPDATE custom_agents SET share_token = :v "
                     "WHERE id = :id"),
                {"v": upgraded, "id": row_id})
    except Exception as exc:  # noqa: BLE001 — never block startup
        log.warning("Legacy share-token protection skipped: %s", exc)
    try:
        rows = (await conn.execute(text(
            "SELECT id, webhook_secret FROM workflows "
            "WHERE webhook_secret IS NOT NULL "
            "AND webhook_secret NOT LIKE 'enc:v1:%'"))).fetchall()
        if not isinstance(rows, (list, tuple)):
            rows = []
        for row_id, stored in rows:
            if not isinstance(stored, str) or not stored:
                continue
            try:
                upgraded = encrypt_webhook_secret(stored)
            except EncryptionError:
                log.warning(
                    "Legacy webhook secrets left unencrypted: "
                    "MASTER_KEY is missing or invalid")
                break
            await conn.execute(
                text("UPDATE workflows SET webhook_secret = :v "
                     "WHERE id = :id"),
                {"v": upgraded, "id": row_id})
    except Exception as exc:  # noqa: BLE001 — never block startup
        log.warning("Legacy webhook-secret protection skipped: %s", exc)


async def _rebuild_provider_keys_pk(conn: Any) -> None:
    """Rebuild ``provider_keys`` to the current pool shape (P7-5).

    History: single-column PK (global keys) -> composite
    ``(provider_id, user_id)`` PK (per-account, SG-0094) -> surrogate
    ``id`` PK + label/priority/enabled/health columns (multi-key
    pool, P7-5). ``create_all`` only creates the new shape for fresh
    databases and ``_add_missing_columns`` cannot change a primary
    key, so an existing table in any older shape is rebuilt here:
    new table, copy rows verbatim (encrypted bytes are never
    decrypted; existing keys keep working as the pool's primary),
    swap, drop, recreate indexes. Idempotent: a table already in
    pool shape, or a missing table, is left alone. Runs inside the
    ``init_db`` transaction; the table is tiny.
    """
    from sqlalchemy import text

    try:
        info = (await conn.execute(text("PRAGMA table_info(provider_keys)"))).fetchall()
    except Exception:
        return
    # A mocked connection (health-check tests) returns coroutines from
    # fetchall(); treat any non-iterable result as "cannot inspect".
    try:
        info = list(info)
    except Exception:
        return
    if not info:
        return
    # PRAGMA table_info rows: (cid, name, type, notnull, dflt_value, pk).
    columns = {row[1] for row in info}
    pk = {row[1] for row in info if row[5]}
    pool_columns = {
        "id", "provider_id", "user_id", "api_key_encrypted", "label",
        "priority", "enabled", "terminal_reason", "cooldown_until",
        "consecutive_failures", "last_error_category", "last_used_at",
        "created_at", "updated_at",
    }
    if pk == {"id"} and pool_columns <= columns:
        return

    def _col(name: str, fallback: str) -> str:
        return name if name in columns else fallback

    # Surrogate ids for pre-pool rows: 12 hex chars, same shape as
    # models.new_id. Existing ids (partial upgrades) are preserved.
    id_expr = ("COALESCE(id, lower(hex(randomblob(6))))"
               if "id" in columns else "lower(hex(randomblob(6)))")
    select_exprs = ", ".join([
        id_expr,
        "provider_id",
        _col("user_id", "NULL"),
        "api_key_encrypted",
        _col("label", "''"),
        _col("priority", "0"),
        _col("enabled", "1"),
        _col("terminal_reason", "NULL"),
        _col("cooldown_until", "NULL"),
        _col("consecutive_failures", "0"),
        _col("last_error_category", "NULL"),
        _col("last_used_at", "NULL"),
        # created_at falls back to updated_at so pool order keeps the
        # pre-pool primary first (oldest = the existing key).
        ("COALESCE(created_at, updated_at)"
         if {"created_at", "updated_at"} <= columns
         else _col("created_at", _col("updated_at", "NULL"))),
        _col("updated_at", "NULL"),
    ])
    try:
        await conn.execute(text("DROP TABLE IF EXISTS provider_keys_new"))
        await conn.execute(text(
            # Table-level FOREIGN KEY (not inline REFERENCES) so
            # SQLAlchemy reflection matches the model/Alembic shape
            # (stabilisation batch 1, D-STAB1-3). updated_at stays
            # nullable here: arbitrary old databases may carry NULL
            # updated_at rows and the copy must not fail on them; the
            # Alembic chain's end state declares NOT NULL.
            "CREATE TABLE provider_keys_new ("
            "id VARCHAR(12) NOT NULL, "
            "provider_id VARCHAR(32) NOT NULL, "
            "user_id VARCHAR(12), "
            "api_key_encrypted BLOB NOT NULL, "
            "label VARCHAR(80) NOT NULL, "
            "priority INTEGER NOT NULL, "
            "enabled BOOLEAN NOT NULL, "
            "terminal_reason VARCHAR(40), "
            "cooldown_until DATETIME, "
            "consecutive_failures INTEGER NOT NULL, "
            "last_error_category VARCHAR(40), "
            "last_used_at DATETIME, "
            "created_at DATETIME, "
            "updated_at DATETIME, "
            "PRIMARY KEY (id), "
            "FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE)"
        ))
        await conn.execute(text(
            "INSERT INTO provider_keys_new (id, provider_id, user_id, "
            "api_key_encrypted, label, priority, enabled, terminal_reason, "
            "cooldown_until, consecutive_failures, last_error_category, "
            "last_used_at, created_at, updated_at) "
            f"SELECT {select_exprs} FROM provider_keys"
        ))
        await conn.execute(text("DROP TABLE provider_keys"))
        await conn.execute(text("ALTER TABLE provider_keys_new RENAME TO provider_keys"))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_provider_keys_provider_id "
            "ON provider_keys (provider_id)"))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_provider_keys_user_id "
            "ON provider_keys (user_id)"))
    except Exception:
        # Best effort: a failed rebuild must not break startup; the
        # Alembic migration covers alembic-managed databases.
        try:
            await conn.execute(text("DROP TABLE IF EXISTS provider_keys_new"))
        except Exception:
            pass


async def _dedupe_tool_permissions(conn: Any) -> None:
    """Collapse duplicate ToolPermission rows safest-first (FIX6-REL).

    The table gains a unique index on (user_id, tool)
    (models.ToolPermission). An upgraded database may already hold
    duplicates from the pre-constraint concurrent-upsert race;
    building the index over them would fail startup, and keeping an
    arbitrary row could keep an ``allow_always`` over a
    ``deny_always``. So before ``create_all`` runs, duplicates are
    deleted keeping, per (user, tool): the safest choice
    (deny > ask > allow > junk — the FIX5 resolution order), then
    the newest ``updated_at`` (a NULL stamp loses), then the
    largest id for determinism. A missing table (fresh database) or
    a shape too old to judge is left alone; ``create_all`` /
    ``_add_missing_columns`` own those. Idempotent and tiny (one
    row per tool per account). The f6rel Alembic revision carries
    the same SQL for Alembic-managed databases.
    """
    from sqlalchemy import text

    try:
        # A current database enforces uniqueness already. Avoid a window
        # scan and a write on every launch. Inspect both index columns to
        # keep legacy, partial and incorrectly shaped indexes on the repair path.
        result = await conn.execute(text("""
            SELECT name FROM pragma_table_info('tool_permissions')
            WHERE NOT EXISTS (
                SELECT 1 FROM pragma_index_list('tool_permissions') AS idx
                WHERE idx."unique" = 1 AND idx.partial = 0
                  AND (SELECT count(*) = 2 AND min(name) = 'tool' AND max(name) = 'user_id'
                       FROM pragma_index_info(idx.name))
            )
        """))
        columns = {row[0] for row in result.fetchall()}
    except Exception:
        # Older SQLite may lack table-valued PRAGMAs.
        columns = {row[1] for row in (await conn.execute(
            text("PRAGMA table_info(tool_permissions)"))).fetchall()}
    if not {"id", "user_id", "tool"} <= columns:
        return
    strength = (
        "CASE choice WHEN 'deny_always' THEN 3 WHEN 'ask' THEN 2 "
        "WHEN 'allow_always' THEN 1 ELSE 0 END DESC, "
        if "choice" in columns else "")
    stamp = ("COALESCE(updated_at, '') DESC, "
             if "updated_at" in columns else "")
    await conn.execute(text(
        "DELETE FROM tool_permissions WHERE id IN ("
        "SELECT id FROM ("
        "SELECT id, ROW_NUMBER() OVER ("
        "PARTITION BY user_id, tool ORDER BY "
        f"{strength}{stamp}id DESC) AS rn "
        "FROM tool_permissions) WHERE rn > 1)"))


# ---------------------------------------------------------------------------
# P13-PERF: history indexes + chat-search FTS (measured-not-landed in
# P12-PERF; numbers in tests/test_p13_perf.py). The FTS table is a
# derived trigram index over messages.content — dropping it loses
# nothing, search falls back to the exact LIKE scan. Kill switch:
# SANGAM_CHAT_FTS=0 (or off/null/false/no) drops the derived index and
# its sync triggers at startup and search uses LIKE, as before.
#
# P15-PERF: files/email content FTS decided on disk-cost merits
# (docs/planning/phase15/P15-PERF.md). Always-on would cost +51 MB on
# a realistic seeded DB (500 files/5,000 emails, 29 MB) and +235 MB
# at large scale (3,000/20,000, 132 MB) to speed an occasional search
# — too much disk for a weak laptop by default. It is therefore
# OPT-IN per surface: SANGAM_FILES_FTS=1 and/or SANGAM_EMAIL_FTS=1
# (true/yes/on also work) build the derived index at startup;
# anything else (the default) drops it and its triggers, reclaiming
# the pages for reuse (the file itself shrinks only after a VACUUM,
# which startup deliberately does not run). Search semantics are the
# exact LIKE predicate either way: FTS only narrows candidates.
#
# P16-LEFTOVERS: the opt-in is also a Settings toggle per surface
# ("Faster file search" / "Faster email search", keys
# filesFastSearch / emailFastSearch). The index is installation-wide
# (one database), so the saved toggle of any account opting in turns
# it on, and it drops only when no account wants it — the LAN-toggle
# precedent (per-account blob, installation-wide effect, applied on
# save). An explicitly set env var (on OR off) is the operator
# override and wins over Settings; unset/unrecognised defers to the
# toggle. Saving the toggle builds/drops the index immediately, so
# the switch never lies about what search is doing.
# ---------------------------------------------------------------------------

_FTS_OFF = ("0", "off", "null", "false", "no")
_FTS_ON = ("1", "true", "yes", "on")

# key -> (env var, on-by-default, fts table, source table, columns)
_FTS_SPECS = {
    "chat": ("SANGAM_CHAT_FTS", True, "messages_fts", "messages",
             ("content",)),
    "files": ("SANGAM_FILES_FTS", False, "uploaded_files_fts",
              "uploaded_files", ("filename", "extracted_text")),
    "email": ("SANGAM_EMAIL_FTS", False, "email_messages_fts",
              "email_messages",
              ("subject", "sender", "sender_name", "snippet",
               "body_text")),
}
_fts_ready = {"chat": False, "files": False, "email": False}
_chat_fts_ready = False  # kept in sync; older tests poke this name
# P16-LEFTOVERS: Settings-toggle opt-in per surface, refreshed from
# the saved settings blobs by ensure_perf_indexes / apply_fts_settings
# (search clauses read this cache, never the DB per query).
_FTS_SETTINGS_KEYS = {"files": "filesFastSearch",
                      "email": "emailFastSearch"}
_fts_settings_optin = {"files": False, "email": False}


def _fts_triggers(fts_table: str) -> tuple[str, str, str]:
    return (f"trg_{fts_table}_ai", f"trg_{fts_table}_ad",
            f"trg_{fts_table}_au")


_FTS_TRIGGERS = _fts_triggers("messages_fts")


def _fts_env_override(key: str) -> bool | None:
    """Explicit env decision for a surface, or None when unset /
    unrecognised (Settings decides). Chat has no toggle: its env
    kill switch keeps the P13 shape (off-values disable)."""
    env, _default_on, *_ = _FTS_SPECS[key]
    value = os.environ.get(env, "").strip().lower()
    if value in _FTS_ON:
        return True
    if value in _FTS_OFF:
        return False
    return None


def _fts_enabled(key: str) -> bool:
    _env, default_on, *_ = _FTS_SPECS[key]
    override = _fts_env_override(key)
    if override is not None:
        return override
    if default_on:
        return True
    return _fts_settings_optin.get(key, False)


def fts_status(key: str) -> dict:
    """Honest per-surface state for the Settings save response:
    whether fast search is on, whether the index is actually built
    in this process, and who decided (env override vs Settings)."""
    return {
        "enabled": _fts_enabled(key),
        "ready": _fts_is_ready(key),
        "source": "env" if _fts_env_override(key) is not None
        else "settings",
    }


def _fts_is_ready(key: str) -> bool:
    """True only after ensure_perf_indexes verified the FTS table in
    this process; a search clause never references a table whose
    existence startup has not confirmed."""
    return _fts_ready[key] and _fts_enabled(key)


def _set_fts_ready(key: str, value: bool) -> None:
    global _chat_fts_ready
    _fts_ready[key] = value
    if key == "chat":
        _chat_fts_ready = value


def chat_fts_enabled() -> bool:
    return _fts_enabled("chat")


def chat_fts_ready() -> bool:
    return _fts_is_ready("chat")


def _set_chat_fts_ready(value: bool) -> None:
    _set_fts_ready("chat", value)


def files_fts_enabled() -> bool:
    return _fts_enabled("files")


def files_fts_ready() -> bool:
    return _fts_is_ready("files")


def _set_files_fts_ready(value: bool) -> None:
    _set_fts_ready("files", value)


def email_fts_enabled() -> bool:
    return _fts_enabled("email")


def email_fts_ready() -> bool:
    return _fts_is_ready("email")


def _set_email_fts_ready(value: bool) -> None:
    _set_fts_ready("email", value)


async def _ensure_one_fts(conn: Any, key: str) -> None:
    """Create/backfill one derived FTS index, or drop it when off.

    Best effort: any failure (SQLite without FTS5, source table not
    created yet in a partial test database) leaves that surface on
    the LIKE path and never breaks startup or the other surfaces.
    """
    from sqlalchemy import text

    _env, _default, fts, source, columns = _FTS_SPECS[key]
    triggers = _fts_triggers(fts)
    if not _fts_enabled(key):
        # P49-PERF: one scan, drop only what exists. The old shape
        # issued 4 DROP IF EXISTS per opted-out surface on every
        # startup (8 DDL statements for files+email, forever).
        try:
            existing = {row[0] for row in (await conn.execute(text(
                "SELECT name FROM sqlite_master WHERE name IN "
                f"('{fts}', '{triggers[0]}', '{triggers[1]}', "
                f"'{triggers[2]}')"))).fetchall()}
            for trigger in triggers:
                if trigger in existing:
                    await conn.execute(text(f"DROP TRIGGER {trigger}"))
            if fts in existing:
                await conn.execute(text(f"DROP TABLE {fts}"))
        except Exception:
            pass
        _set_fts_ready(key, False)
        return
    cols = ", ".join(columns)
    new_vals = ", ".join(f"new.{c}" for c in columns)
    old_vals = ", ".join(f"old.{c}" for c in columns)
    savepoint = f"sangam_{key}_fts"
    try:
        await conn.execute(text(f"SAVEPOINT {savepoint}"))
        existing = {row[0] for row in (await conn.execute(text(
            f"SELECT name FROM sqlite_master WHERE name = '{fts}' "
            f"OR name IN ('{triggers[0]}', '{triggers[1]}', "
            f"'{triggers[2]}')"))).fetchall()}
        if fts not in existing:
            await conn.execute(text(
                f"CREATE VIRTUAL TABLE {fts} USING fts5("
                f"{cols}, content='{source}', content_rowid='rowid', "
                "tokenize='trigram')"))
        if triggers[0] not in existing:
            await conn.execute(text(
            f"CREATE TRIGGER IF NOT EXISTS {triggers[0]} "
            f"AFTER INSERT ON {source} BEGIN "
            f"INSERT INTO {fts}(rowid, {cols}) "
            f"VALUES (new.rowid, {new_vals}); END"))
        if triggers[1] not in existing:
            await conn.execute(text(
            f"CREATE TRIGGER IF NOT EXISTS {triggers[1]} "
            f"AFTER DELETE ON {source} BEGIN "
            f"INSERT INTO {fts}({fts}, rowid, {cols}) "
            f"VALUES ('delete', old.rowid, {old_vals}); END"))
        if triggers[2] not in existing:
            await conn.execute(text(
            f"CREATE TRIGGER IF NOT EXISTS {triggers[2]} "
            f"AFTER UPDATE OF {cols} ON {source} BEGIN "
            f"INSERT INTO {fts}({fts}, rowid, {cols}) "
            f"VALUES ('delete', old.rowid, {old_vals}); "
            f"INSERT INTO {fts}(rowid, {cols}) "
            f"VALUES (new.rowid, {new_vals}); END"))
        if existing != {fts, *triggers}:
            # New table, or triggers were missing (opt-in/kill switch
            # was toggled, reset_db recreated the source): contents
            # cannot be trusted to be in sync, so rebuild.
            await conn.execute(text(
                f"INSERT INTO {fts}({fts}) VALUES ('rebuild')"))
        await conn.execute(text(f"RELEASE {savepoint}"))
        _set_fts_ready(key, True)
    except Exception:
        try:
            await conn.execute(text(f"ROLLBACK TO {savepoint}"))
            await conn.execute(text(f"RELEASE {savepoint}"))
        except Exception:
            pass
        _set_fts_ready(key, False)


async def _refresh_fts_settings_optin(conn: Any) -> None:
    """Re-read the Settings toggles from every saved settings blob.

    Any account opting in turns the (installation-wide) index on;
    it turns off only when no account wants it. A missing
    user_preferences table (partial test DB) or corrupt blob simply
    means no opt-in from that row — never a startup failure.
    """
    import json

    from sqlalchemy import text

    optin = dict.fromkeys(_FTS_SETTINGS_KEYS, False)
    try:
        rows = (await conn.execute(text(
            "SELECT settings_json FROM user_preferences"))).fetchall()
    except Exception:
        rows = []
    for (raw,) in rows:
        try:
            blob = json.loads(raw) if raw else {}
        except (ValueError, TypeError):
            continue
        if not isinstance(blob, dict):
            continue
        for key, setting in _FTS_SETTINGS_KEYS.items():
            if blob.get(setting) is True:
                optin[key] = True
    _fts_settings_optin.update(optin)


async def _begin_schema_transaction(conn: Any) -> None:
    """RN-B cold start: open the SQLite transaction explicitly.

    The pysqlite/aiosqlite legacy isolation level only auto-BEGINs
    before DML, so schema DDL inside ``engine.begin()`` ran in
    SQLite autocommit: every CREATE/ALTER/DROP committed alone and
    paid its own WAL fsync. Fresh ``create_all`` is 544 statements
    — measured 16,640 ms sync on the loaded VM (fresh-boot
    ``db_ready_ms`` 13-26 s) vs 414 ms for the identical DDL after
    an explicit BEGIN, and a fresh init transaction of ~0.86 s.
    One explicit BEGIN makes fresh creation and every upgrade step
    a single transaction with one commit at the outer
    ``engine.begin()`` exit — faster, and a failed upgrade now
    rolls back whole instead of leaving a half-applied schema.
    Savepoints inside (perf indexes, FTS) nest under it unchanged;
    a failed statement does not poison a SQLite transaction, so
    the best-effort steps keep their exact behaviour. SQLite only:
    other dialects keep SQLAlchemy's own transaction handling. A
    connection already inside a transaction is left as it is.
    """
    if not str(settings.DATABASE_URL).lower().startswith("sqlite"):
        return
    from sqlalchemy import text

    try:
        await conn.execute(text("BEGIN"))
    except Exception as exc:  # noqa: BLE001 — re-raised unless nested
        if "within a transaction" not in str(exc).lower():
            raise


async def apply_fts_settings() -> dict:
    """Apply the saved fast-search toggles now (Settings save path).

    Builds/drops each files/email index to match the effective
    decision (env override wins) and returns the honest status per
    surface. Synchronous on purpose: the toggle takes effect before
    the save answers, so it never claims a speed-up that is not
    there (a large library takes a few seconds to index once).
    """
    async with engine.begin() as conn:
        await _begin_schema_transaction(conn)  # RN-B: one commit, not per-DDL
        await _refresh_fts_settings_optin(conn)
        for key in _FTS_SETTINGS_KEYS:
            await _ensure_one_fts(conn, key)
    return {key: fts_status(key) for key in _FTS_SETTINGS_KEYS}


async def ensure_perf_indexes(conn: Any) -> None:  # noqa: PLR0912 — one branch per index surface
    """Idempotently bring the perf indexes to their current shape.

    Runs inside the init_db transaction on every startup: upgrades a
    pre-P13 two-column history index in place, creates the chat-list
    index and the P15 email folder-count covering index, and
    creates/backfills each enabled trigram FTS index (chat by
    default; files/email only when opted in — see above). Best
    effort: an FTS failure leaves that search on the LIKE path,
    never breaks startup. A mocked connection (health-check tests)
    is tolerated the same way.
    """
    from sqlalchemy import text

    from .models import chat_list_index, message_history_index

    try:
        cols = [row[2] for row in (await conn.execute(
            text("PRAGMA index_info(ix_messages_chat_history)"))).fetchall()]
    except Exception:
        return
    try:
        cols = list(cols)
    except Exception:
        return
    if cols and cols != ["chat_id", "created_at", "id"]:
        await conn.execute(text("DROP INDEX ix_messages_chat_history"))
        cols = []
    # P49-PERF: one sqlite_master scan decides every CREATE below.
    # The old shape issued 5 CREATE ... IF NOT EXISTS (2 perf + email
    # + 2 workflow-unique, each in its own savepoint) on every
    # startup even when all already existed. A name absent from the
    # scan still runs its exact old DDL (incl. the savepoint guard
    # for legacy duplicate workflow rows), so upgrade behaviour is
    # unchanged; a mocked connection falls back to the old shape.
    try:
        _existing = {row[0] for row in (await conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type IN "
            "('table', 'index')"))).fetchall()}
        if not all(isinstance(name, str) for name in _existing):
            _existing = set()
    except Exception:
        _existing = set()
    if not cols:
        await conn.execute(
            CreateIndex(message_history_index, if_not_exists=True))
    if chat_list_index.name not in _existing:
        await conn.execute(CreateIndex(chat_list_index, if_not_exists=True))
    # P15-PERF: folder counts (count + unread per folder) as a
    # covering-index GROUP BY instead of scanning every mail row in
    # Python: seeded 20,000 emails 77 -> ~5 ms CPU for 0.35 MB disk.
    # Guarded: partial test databases may not have email_messages.
    try:
        has_email = "email_messages" in _existing or (
            not _existing and (await conn.execute(text(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='email_messages'"))).fetchone())
        if has_email and \
                "ix_email_messages_user_folder_seen" not in _existing:
            await conn.execute(text(
                "CREATE INDEX IF NOT EXISTS "
                "ix_email_messages_user_folder_seen "
                "ON email_messages (user_id, folder, seen)"))
    except Exception:
        pass
    # P19-AUTO-AGENT: workflow idempotency / live-resume partial
    # unique indexes (models.WorkflowRun.__table_args__) for
    # databases created before they existed. Each is guarded in a
    # savepoint: a legacy database that already holds duplicate
    # eligible rows keeps starting (check-then-insert remains the
    # fallback there) instead of failing startup on history it
    # cannot rewrite.
    for _name, _ddl in (
        ("ix_workflow_runs_idempotency_unique",
         "CREATE UNIQUE INDEX IF NOT EXISTS "
         "ix_workflow_runs_idempotency_unique "
        "ON workflow_runs (workflow_id, idempotency_key) "
        "WHERE idempotency_key IS NOT NULL "
        "AND idempotency_key <> '' "
        "AND idempotency_key NOT LIKE 'sangam-resume-scope:%' "
        "AND status IN ('pending', 'running', 'paused', "
        "'awaiting_input', 'succeeded', 'succeeded_with_errors', "
        "'failed')"),
        ("ix_workflow_runs_live_resume_unique",
         "CREATE UNIQUE INDEX IF NOT EXISTS "
         "ix_workflow_runs_live_resume_unique "
        "ON workflow_runs (replay_of) "
        "WHERE replay_of IS NOT NULL "
        "AND idempotency_key LIKE 'sangam-resume-scope:%' "
        "AND status IN ('pending', 'running', 'paused', "
        "'awaiting_input')"),
    ):
        if _name in _existing:
            continue
        try:
            async with conn.begin_nested():
                await conn.execute(text(_ddl))
        except Exception:
            pass
    # FIX6-REL: ToolPermission unique index for databases whose
    # create_all was skipped/partial (init_db normally builds it
    # after _dedupe_tool_permissions). Dedupe again inside the
    # savepoint so a duplicate that arrived since cannot fail
    # startup; safest-first resolution remains the fallback.
    if "ix_tool_permissions_user_tool_unique" not in _existing \
            and "tool_permissions" in _existing:
        try:
            async with conn.begin_nested():
                await _dedupe_tool_permissions(conn)
                await conn.execute(text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS "
                    "ix_tool_permissions_user_tool_unique "
                    "ON tool_permissions (user_id, tool)"))
        except Exception:
            pass
    await _refresh_fts_settings_optin(conn)
    for key in _FTS_SPECS:
        await _ensure_one_fts(conn, key)


def _register_models() -> None:
    """Import every table-defining module so Base.metadata is complete.

    WB-CODE: this list used to exist twice (init_db + reset_db) and
    had drifted from reality — 12 tables (crawl_jobs/pages/resume,
    goals, tasks, group_conversations/messages, model_benchmarks,
    note_link_index, paired_devices, pending_pairings,
    podcast_episodes) were registered only because main.py imports
    backend.api before the lifespan runs init_db. Any other entry
    point calling init_db first (scripts, tests, a future lazy
    startup) created a database missing those tables and the first
    device/crawl/podcast request 500'd with "no such table".
    One list, both callers; test_wb_code_whitebox pins the count
    against the full app metadata.
    """
    from . import (  # noqa: F401 — registration imports, see docstring
        account_security_models,  # P40-PERF: tables (was via account_security)
        automation_integration_models,  # P40-PERF: tables (was via automation_integrations)
        backup_models,  # P40-PERF: tables (was via backup_jobs)
        budget_models,  # P39-PERF: budget tables (was via budgets)
        caldav_models,  # P40-PERF: tables (was via caldav_sync)
        calendar_models,  # P41-PERF: tables (was via calendar_events)
        crawl_models,  # P39-PERF: crawl tables (was via crawl_job)
        crew_models,  # P41-PERF: table (was via crew)
        diagram_models,  # P40-PERF: tables (was via diagrams)
        distribution_models,  # P39-PERF: distribution tables (was via distribution)
        durable_conversation_models,  # P40-PERF: tables (was via durable_conversations)
        durable_task_models,  # P41-PERF: table (was via durable_tasks)
        email_models,  # P38-PERF: email tables (was via email_inbox, 55 KB)
        folder_grant_models,  # RZ-A: shared-folder grants table, light
        computer_control_models,  # RAA-F: computer controller tables, light
        embedding_guard_models,  # P40-PERF: tables (was via embedding_guard)
        engineering_models,  # P40-PERF: tables (was via engineering_pipeline)
        eval_depth_models,  # P39-PERF: trained-model table (was via eval_depth)
        eval_suite_models,  # P39-PERF: eval-suite tables (was via eval_suites)
        goal_models,
        gotify_models,  # P40-PERF: tables (was via gotify)
        habit_models,
        hook_models,  # P40-PERF: tables (was via hook_monitor)
        agent_approval_models,  # FIX16-SPEED: agent_approvals table, light
        kb_sync_models,  # P41-PERF: tables (was via kb_sync; api-only before)
        hunt_models,  # P38-PERF: hunt tables (was via hunt_campaign)
        lan_pairing,
        ledger_models,  # P38-PERF: ledger tables (was via ledgers)
        life_models,  # P39-PERF: life table (was via life_data)
        mcp_catalogue_models,  # P41-PERF: table (was via mcp_catalogue)
        model_fit_models,  # P39-PERF: benchmark table (was via model_fit)
        models,
        note_graph_models,  # P40-PERF: tables (was via note_graph)
        night_models,  # P48-NIGHT: overnight queue + morning report tables
        notify_models,  # P40-PERF: tables (was via notify_channels)
        phone_approval_models,  # P40-PERF: tables (was via phone_approval)
        polish_models,  # P39-PERF: polish tables (was via polish_cluster)
        quality_loop_models,  # P39-PERF: quality tables (was via quality_loop)
        quick_note_models,  # P40-PERF: tables (was via quick_notes)
        run_snapshot_models,  # P40-PERF: tables (was via run_file_snapshots)
        security_models,  # FIX16-SPEED: security_* tables, light
        run_guardrail_models,  # P38-PERF: guardrail tables (was via run_guardrails, 85 KB)
        run_memory_models,  # P39-PERF: run-memory tables (was via run_memory)
        spec_chain_models,  # P39-PERF: spec-chain tables (was via spec_chain)
        team_mailbox_models,  # P39-PERF: mailbox tables (was via team_mailbox)
        team_pipeline_models,  # P38-PERF: team tables (was via team_pipeline)
        telling_models,  # P47-TELLING: proactive telling queue table
        telemetry_models,  # P40-PERF: tables (was via telemetry_export)
        typed_decision_models,  # P41-PERF: table (was via typed_decisions)
        undo_journal_models,  # P48-UNDO: undo journal table
        workflow_models,  # P41-PERF: table (was via workflows, 266 KB)
    )
    from .learn import pbl_models as _learn_pbl  # noqa: F401, PLC0415
    from .learn import progress_models as _learn_progress  # noqa: F401

    # P37-PERF: memory/__init__ is lazy; register its table-bearing
    # submodules explicitly (7 tables, as via the old eager import).
    from .memory import entity_models as _memory_entities  # noqa: F401, PLC0415
    from .memory import graph_models as _memory_graph  # noqa: F401, PLC0415
    from .memory import log_models as _memory_log  # noqa: F401, PLC0415
    from .memory import observation_models as _memory_observations  # noqa: F401, PLC0415
    from .memory import standing_models as _memory_standing  # noqa: F401, PLC0415
    from .memory import transcript_models as _memory_transcripts  # noqa: F401, PLC0415
    from .research import deep_research_models as _deep_research  # noqa: F401, PLC0415


async def _create_all_if_needed(conn: Any) -> bool:
    """P49-PERF: ``create_all`` checkfirst cost one PRAGMA per table
    (184 statements on every startup of an existing database, the
    largest startup slice left after P48). One sqlite_master scan
    now decides: when every metadata table and every named index
    already exists, create_all would create nothing, so it is
    skipped. Anything missing (fresh database, new table/index in
    an upgrade) runs the exact old create_all, which creates the
    missing pieces and nothing else. A scan failure (mocked
    connection) also falls back to create_all. Returns True when
    create_all ran."""
    from sqlalchemy import text  # noqa: PLC0415 — database.py precedent

    try:
        rows = (await conn.execute(text(
            "SELECT type, name FROM sqlite_master WHERE type IN "
            "('table', 'index')"))).fetchall()
        tables = {row[1] for row in rows if row[0] == "table"}
        indexes = {row[1] for row in rows if row[0] == "index"}
        if not all(isinstance(name, str) for name in tables | indexes):
            raise TypeError(  # noqa: TRY301 — scan-shape guard, caught below
                "unexpected sqlite_master shape")
    except Exception:
        await conn.run_sync(Base.metadata.create_all)
        return True
    want_tables = set(Base.metadata.tables)
    want_indexes = {
        index.name
        for table in Base.metadata.tables.values()
        for index in table.indexes if index.name}
    if want_tables <= tables and want_indexes <= indexes:
        return False
    if not (want_tables & tables) and not (want_indexes & indexes):
        # RM-B cold start: the scan just proved this database holds
        # none of Sangam's tables or indexes (fresh install), so
        # create_all's checkfirst would only ask 376 PRAGMA
        # table_info questions (2 per table) whose answers are
        # already known. Skip them; a partial/upgrade database
        # keeps the exact checkfirst path above.
        await conn.run_sync(
            lambda sync_conn: Base.metadata.create_all(
                sync_conn, checkfirst=False))
        return True
    await conn.run_sync(Base.metadata.create_all)
    return True


def _ensure_sqlite_parent_dir(url: str | None = None) -> None:
    """Create the folder holding a file-backed SQLite database.

    P51-E frozen first-open: when SangamData/history did not exist
    (fresh copy, folder deleted/moved, DATABASE_URL pointing at a
    new folder) startup died with "unable to open database file"
    instead of simply creating the folder — the shell normally
    pre-creates it, but the backend must not depend on that.
    Creating a missing folder touches no existing data; a genuine
    permission/disk failure still surfaces via plain_db_error.
    In-memory and non-SQLite URLs are left alone.
    """
    raw = str(settings.DATABASE_URL if url is None else url)
    if not raw.lower().startswith("sqlite"):
        return
    try:
        from urllib.parse import unquote

        from sqlalchemy.engine import make_url

        database = make_url(raw).database
    except Exception:  # noqa: BLE001 — engine creation reports it
        return
    if not database or database == ":memory:":
        return
    from pathlib import Path

    parent = Path(unquote(database)).expanduser().parent
    if str(parent) and str(parent) != ".":
        parent.mkdir(parents=True, exist_ok=True)


def plain_db_error(exc: BaseException) -> tuple[int, str] | None:
    """Plain recovery wording for storage failures (FIX4-REL).

    Disk-full, read-only, locked and damaged-database failures used
    to reach the user as a generic 500 "Internal server error"
    (measured: max_page_count disk-full note save, read-only DB
    login, 30 s locked-write hang then 500) with no hint whether
    their work was saved or what to do. Returns ``(status, message)``
    for the recognised storage classes, else None. The raw exception
    (paths, SQL) never reaches the message; it stays in server logs.
    """
    text = str(exc).lower()
    if "database or disk is full" in text or "disk is full" in text \
            or "no space left" in text:
        return 507, (
            "Your disk is full, so Sangam could not save this. "
            "Nothing from this request was saved. Free some space, "
            "then try again — your typed text is still in the box.")
    if "readonly database" in text or "read-only database" in text \
            or "attempt to write a readonly" in text:
        return 503, (
            "Sangam's database is read-only right now, so this could "
            "not be saved. Check the database file and folder are "
            "writable (not on a read-only drive), then try again.")
    if "database is locked" in text or "database table is locked" in text \
            or "database is busy" in text:
        return 503, (
            "Sangam's database was busy with another write, so this "
            "was not saved. Wait a few seconds and try again.")
    if "not a database" in text or "file is encrypted" in text \
            or "database disk image is malformed" in text:
        return 503, (
            "Sangam's database file is damaged, so this could not be "
            "saved. Restore it from a backup in Settings, or restart "
            "Sangam and follow the recovery it describes.")
    if "unable to open database file" in text:
        return 503, (
            "Sangam could not open its database file, so this was "
            "not saved. Check the folder still exists and is "
            "writable and the disk is not full, then restart Sangam.")
    if "no such table" in text or "no such column" in text:
        return 503, (
            "Sangam's database is missing part of its structure "
            "(an upgrade may not have finished), so this was not "
            "saved. Restart Sangam to finish the upgrade, then "
            "try again.")
    return None


async def init_db() -> None:
    """Create / upgrade tables on startup — the live schema path.

    Fresh databases get ``Base.metadata.create_all``; existing databases
    are brought up to the current schema by ``_add_missing_columns``
    and ``_rebuild_provider_keys_pk``. The Alembic chain is a verified
    mirror of this schema (see ARCHITECTURE.md §3.2), not a replacement:
    startup never runs Alembic. Any model change affecting an existing
    database needs its column here AND a new Alembic revision.
    """
    _register_models()
    # SAFE-0 Batch 1: one data home + restore quarantine, before the
    # engine opens the file. A mode switch (source/LAN vs frozen
    # desktop) must not open a silent empty Sangam, and a swapped/
    # restored database must not revive authority. Failure here is
    # plain and stops startup rather than going live unquarantined.
    try:
        from .data_home import reconcile_data_home, sqlite_path_from_url
        _db_path = sqlite_path_from_url(str(settings.DATABASE_URL))
        if _db_path is not None:
            reconcile_data_home(_db_path)
    except Exception as exc:
        raise RuntimeError(
            "Sangam found data from the other way of opening it, or "
            "a restored database, and could not safely reconcile "
            "it, so it did not start. Nothing was merged or "
            "deleted. Check the DATA_HOME_NOTICE.txt file next to "
            "the database, or restore from a backup.") from None
    try:
        _ensure_sqlite_parent_dir()
        async with engine.begin() as conn:
            # RN-B: explicit BEGIN — DDL otherwise autocommits per
            # statement (544 fsyncs on a fresh database).
            await _begin_schema_transaction(conn)
            # FIX6-REL: dedupe before create_all builds the new
            # unique index over an upgraded database's duplicates.
            await _dedupe_tool_permissions(conn)
            await _create_all_if_needed(conn)
            await _add_missing_columns(conn)
            await _rebuild_provider_keys_pk(conn)
            await _protect_legacy_secrets(conn)
            await ensure_perf_indexes(conn)
        # Gate R4 §10: a fresh database now exists, so record the
        # data-home identity in this first session too — otherwise a
        # backup taken before the first restart carries no identity
        # and a clean-install restore revives authority unquarantined.
        try:
            from .data_home import ensure_identity_recorded, sqlite_path_from_url  # noqa: PLC0415, E501
            _db_path = sqlite_path_from_url(str(settings.DATABASE_URL))
            if _db_path is not None:
                ensure_identity_recorded(_db_path)
        except Exception:  # noqa: BLE001 — next start re-records
            import logging  # noqa: PLC0415
            logging.getLogger(__name__).warning(
                "Could not record data-home identity", exc_info=True)
    except Exception as exc:
        # FIX3-REL: a corrupt/non-database file at the DB path used
        # to surface as a raw sqlite traceback at startup. Plain
        # words and the safe recovery; never move or overwrite
        # the user's data automatically.
        # P51B125-A (probed): the message named the full database
        # address — path, and any query-string secret survived the
        # old label scrub — and ``from exc`` chained the raw
        # traceback (paths/SQL) under the plain sentence. No
        # address, no chain, and an unrecognised startup failure
        # is plain too instead of re-raised raw.
        if "not a database" in str(exc) or "file is encrypted" in str(exc) \
                or "database disk image is malformed" in str(exc):
            raise RuntimeError(
                "Sangam's database file is damaged or is not a "
                "database. Nothing was changed. Restore it from "
                "a backup, or move the file aside and start "
                "Sangam again to create a fresh one (the moved "
                "file keeps your old data for recovery).") from None
        # FIX4-REL: the other storage classes at startup (disk full,
        # read-only, locked, missing folder) also get plain named
        # recovery instead of a raw sqlite traceback. The file is
        # never moved or overwritten automatically.
        plain = plain_db_error(exc)
        if plain is not None:
            raise RuntimeError(
                "Sangam could not start its database. "
                f"{plain[1]} Nothing was changed "
                "automatically.") from None
        raise RuntimeError(
            "Sangam could not start its database. Nothing was "
            "changed automatically. Check the disk is not full "
            "and the folder Sangam saves to is writable, then "
            "start Sangam again; if it keeps happening, restore "
            "from a backup.") from None


async def reset_db() -> None:
    """Drop and recreate all tables (for testing)."""
    _register_models()
    async with engine.begin() as conn:
        await _begin_schema_transaction(conn)  # RN-B: see init_db
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
        # drop_all removes the FTS sync triggers with messages but not
        # the derived FTS table; ensure rebuilds it against the fresh
        # (empty) messages table instead of leaving stale candidates.
        await ensure_perf_indexes(conn)


@asynccontextmanager
async def shielded_session() -> AsyncGenerator[AsyncSession]:
    """Own-session context manager with a disconnect-safe close.

    FIX19-E2E: a client disconnect mid-request cancels the task;
    the session close was cancelled with it, so SQLAlchemy
    terminated the pooled aiosqlite connection and printed a
    traceback in the owner's console. Shield the close so the
    connection returns to the pool cleanly in the background;
    cancellation itself still propagates. FIX21-E2E: the chat
    stream's own sessions (stream_db/clarify_db) hit the same
    traceback on reload mid-stream, so they use this too.
    """
    import asyncio

    session = AsyncSessionLocal()
    try:
        yield session
    finally:
        close_task = asyncio.ensure_future(session.close())
        try:
            await asyncio.shield(close_task)
        except asyncio.CancelledError:
            close_task.add_done_callback(
                lambda t: None if t.cancelled() else t.exception())
            raise


async def get_db() -> AsyncGenerator[AsyncSession]:
    """FastAPI dependency — yields a request-scoped async session."""
    async with shielded_session() as session:
        yield session


def reset_engine_for_testing():
    """Reset the engine for testing (creates new engine with current settings)."""
    global _engine
    # The next engine may point at a different database; FTS existence
    # was verified against the old one, so searches must fall back to
    # LIKE until ensure_perf_indexes runs against the new database.
    for key in _fts_ready:
        _set_fts_ready(key, False)
    for key in _fts_settings_optin:
        _fts_settings_optin[key] = False
    if _engine is not None:
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_engine.dispose())
        except RuntimeError:
            asyncio.run(_engine.dispose())
    _engine = None
