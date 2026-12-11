"""
database.py — async SQLAlchemy engine, session factory, and the Base
declarative class that models.py builds ORM tables from.
"""
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateIndex

from .config import settings

_engine = None


def _create_engine():
    """Create the async engine with current settings.

    This is a function (not a module-level constant) so tests can control
    when the engine is created by setting DATABASE_URL in settings before
    the first call.
    """
    _connect_args = {}
    _pool_class = None
    if str(settings.DATABASE_URL).startswith("sqlite"):
        _connect_args = {"timeout": 30, "check_same_thread": False}
        _pool_class = NullPool

    _engine_kwargs = {
        "echo": settings.DEBUG,
        "future": True,
        "connect_args": _connect_args,
    }
    if _pool_class is not None:
        _engine_kwargs["poolclass"] = _pool_class

    return create_async_engine(settings.DATABASE_URL, **_engine_kwargs)


def get_engine():
    """Get or create the async engine (lazy initialization)."""
    global _engine
    if _engine is None:
        _engine = _create_engine()

        @event.listens_for(_engine.sync_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.execute("PRAGMA journal_mode = WAL")
            cursor.close()
    return _engine


class _EngineProxy:
    """Proxy that lazily initializes the engine on first attribute access."""

    def __getattr__(self, name):
        return getattr(get_engine(), name)


engine = _EngineProxy()


class _SessionFactoryProxy:
    """Proxy that lazily binds to the engine on first use."""

    def __call__(self, **kwargs):
        return async_sessionmaker(bind=get_engine(), class_=AsyncSession, expire_on_commit=False)(**kwargs)

    def __getattr__(self, name):
        return getattr(async_sessionmaker(bind=get_engine(), class_=AsyncSession, expire_on_commit=False), name)


AsyncSessionLocal = _SessionFactoryProxy()


class Base(DeclarativeBase):
    pass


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
        },
        "custom_agents": {
            "approval_policy":
                "ALTER TABLE custom_agents ADD COLUMN approval_policy VARCHAR(20) DEFAULT 'default'",
            "cost_budget":
                "ALTER TABLE custom_agents ADD COLUMN cost_budget FLOAT DEFAULT 0.0",
        },
        # Provider keys scoping (SG-0094 / SG-0147): per-account keys.
        # The composite primary key is rebuilt by
        # _rebuild_provider_keys_pk below; this only adds the column.
        "provider_keys": {
            "user_id": "ALTER TABLE provider_keys ADD COLUMN user_id VARCHAR(12) REFERENCES users(id) ON DELETE CASCADE",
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
        "gotify_channels": {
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
    for table, cols in needed.items():
        try:
            result = await conn.execute(text(f"PRAGMA table_info({table})"))
            existing = {row[1] for row in result.fetchall()}
        except Exception:
            continue
        for col, ddl in cols.items():
            if col not in existing:
                try:
                    await conn.execute(text(ddl))
                except Exception:
                    pass


async def _rebuild_provider_keys_pk(conn: Any) -> None:
    """Rebuild ``provider_keys`` with the composite ``(provider_id, user_id)`` PK.

    ``create_all`` only creates the new shape for fresh databases, and
    ``_add_missing_columns`` can only ADD the ``user_id`` column — it
    cannot change the old single-column primary key on
    ``provider_id``. An existing database left with the old PK would
    reject a second account storing a key for the same provider, so
    on startup the table is rebuilt (new table, copy rows verbatim —
    encrypted bytes are never decrypted — swap, drop) when its PK is
    still the old shape. Idempotent: a table already on the composite
    PK, or a missing table, is left alone. The table is tiny (one row
    per account per provider) and the rebuild runs inside the
    ``init_db`` transaction.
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
    pk = {row[1] for row in info if row[5]}
    if pk == {"provider_id", "user_id"}:
        return
    columns = {row[1] for row in info}
    if "user_id" not in columns:
        # Normally _add_missing_columns (run just before this in
        # init_db) adds it; add it here too so the rebuild is
        # self-sufficient.
        try:
            await conn.execute(text(
                "ALTER TABLE provider_keys ADD COLUMN user_id VARCHAR(12) "
                "REFERENCES users(id) ON DELETE CASCADE"
            ))
        except Exception:
            return
    try:
        await conn.execute(text(
            # Table-level FOREIGN KEY (not inline REFERENCES) — identical
            # in form to the a7b8c9d0e1f2 Alembic migration. The inline
            # form reflects back with ondelete=None under SQLAlchemy's
            # SQLite reflection, which made autogenerate flag a phantom
            # FK diff forever; the table-level form reflects correctly.
            # Semantically the same CASCADE behaviour. (Stabilisation
            # batch 1, D-STAB1-3 amendment.)
            #
            # Deliberate difference from the migration: updated_at stays
            # nullable here. The migration can declare it NOT NULL
            # because its input is a chain-built database (NOT NULL by
            # construction since the initial migration), but this rebuild
            # runs on arbitrary old databases whose rows may carry NULL
            # updated_at — the scoping test inserts one, and the copy
            # would fail on a NOT NULL column. The chain's end state
            # still matches the model: the migration declares NOT NULL
            # and the catch-up revision needs no provider_keys op.
            "CREATE TABLE provider_keys_new ("
            "provider_id VARCHAR(32) NOT NULL, "
            "user_id VARCHAR(12), "
            "api_key_encrypted BLOB NOT NULL, "
            "updated_at DATETIME, "
            "PRIMARY KEY (provider_id, user_id), "
            "FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE)"
        ))
        await conn.execute(text(
            "INSERT INTO provider_keys_new (provider_id, user_id, api_key_encrypted, updated_at) "
            "SELECT provider_id, user_id, api_key_encrypted, updated_at FROM provider_keys"
        ))
        await conn.execute(text("DROP TABLE provider_keys"))
        await conn.execute(text("ALTER TABLE provider_keys_new RENAME TO provider_keys"))
    except Exception:
        # Best effort: a failed rebuild must not break startup; the
        # Alembic migration covers alembic-managed databases.
        try:
            await conn.execute(text("DROP TABLE IF EXISTS provider_keys_new"))
        except Exception:
            pass


async def init_db() -> None:
    """Create / upgrade tables on startup — the live schema path.

    Fresh databases get ``Base.metadata.create_all``; existing databases
    are brought up to the current schema by ``_add_missing_columns``
    and ``_rebuild_provider_keys_pk``. The Alembic chain is a verified
    mirror of this schema (see ARCHITECTURE.md §3.2), not a replacement:
    startup never runs Alembic. Any model change affecting an existing
    database needs its column here AND a new Alembic revision.
    """
    # Import models to register them with Base.metadata
    # These two modules define tables (hook_approvals,
    # phone_approval_tokens) but nothing imported them at startup, so
    # create_all never created them; deep_routes imported them lazily
    # inside handlers. Importing here registers them before create_all.
    # Phase 3 P3-59: same trap for durable_conversations — the loop
    # and the worker import it lazily inside functions, so it is
    # registered here or the checkpoint table never exists.
    from . import (  # noqa: F401 — D-STAB6-5
        crew,
        durable_conversations,  # noqa: F401
        embedding_guard,  # noqa: F401 — P3-64: same lazy-import trap
        backup_jobs,  # noqa: F401 — P3-74: backup_runs table registration
        gotify,  # noqa: F401 — P3-66: same lazy-import trap (hook import)
        notify_channels,  # noqa: F401 — P3-74: channel tables registration
        hook_monitor,
        phone_approval,
        quality_loop,  # noqa: F401 — P3-63: same lazy-import trap as durable_conversations
        run_file_snapshots,  # noqa: F401 — P4-E1: same lazy-import trap
        run_memory,  # noqa: F401 — P3-64: same lazy-import trap
        team_pipeline,  # noqa: F401 — P3-65: same lazy-import trap
        typed_decisions,  # noqa: F401 — P3-68: same lazy-import trap
    )
    from .models import message_history_index
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _add_missing_columns(conn)
        await _rebuild_provider_keys_pk(conn)
        await conn.execute(CreateIndex(message_history_index, if_not_exists=True))


async def reset_db() -> None:
    """Drop and recreate all tables (for testing)."""
    # Import models to register them with Base.metadata
    from . import (  # noqa: F401 — D-STAB6-5 + P3-59 (durable_conversations: same lazy-import trap as init_db)
        crew,
        durable_conversations,
        embedding_guard,
        backup_jobs,  # P3-74: same trap as init_db
        gotify,  # P3-66: same lazy-import trap as init_db
        notify_channels,  # P3-74: same trap as init_db
        hook_monitor,
        models,
        phone_approval,
        quality_loop,  # P3-63: same trap as durable_conversations
        run_file_snapshots,  # P4-E1: same trap as durable_conversations
        run_memory,
        team_pipeline,  # P3-65: same trap as durable_conversations
        typed_decisions,  # P3-68: same trap as durable_conversations
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncGenerator[AsyncSession]:
    """FastAPI dependency — yields a request-scoped async session."""
    async with AsyncSessionLocal() as session:
        yield session


def reset_engine_for_testing():
    """Reset the engine for testing (creates new engine with current settings)."""
    global _engine
    if _engine is not None:
        import asyncio
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_engine.dispose())
        except RuntimeError:
            asyncio.run(_engine.dispose())
    _engine = None
