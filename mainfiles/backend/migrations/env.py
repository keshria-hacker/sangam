import sys
from logging.config import fileConfig
from pathlib import Path

# Add the project root directory to sys.path so we can import backend.*
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
# disable_existing_loggers=False (OPT-10): fileConfig defaults to disabling
# every already-created logger, which silently mutes the app's own loggers
# (e.g. backend.skills.executor) for the rest of the process whenever an
# in-process alembic run happens — the suite's test_alembic_chain upgrade
# disabled them, so a later test's assertLogs saw no records. The migration
# loggers themselves are configured by the ini file either way.
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Import our models and Base for autogenerate support.
#
# The full application is imported (not only ``backend.models``): 35 of
# the 80 tables live in route/feature modules (notebooks, deep research,
# crawl jobs, goals, security, memory, ...), not in ``models.py``.
# Importing only ``backend.models`` made autogenerate silently miss
# those tables. ``backend.api`` is the facade that imports every route
# module; it is what the test suite already imports. It does NOT build
# the FastAPI app (``main.py`` does that at module level) — this only
# registers models with ``Base.metadata``.
import backend.api  # noqa: F401 - import to register all models with Base.metadata
import backend.models  # noqa: F401 - import to register models with Base.metadata
import backend.agent_approval_models  # noqa: F401 - agent_approvals (FIX16-SPEED light)
import backend.security_models  # noqa: F401 - security_* tables (FIX16-SPEED light)
from backend.database import Base

target_metadata = Base.metadata


def include_object(object, name, type_, reflected, compare_to):
    # P13-PERF: messages_fts is a derived trigram FTS5 index (plus its
    # shadow tables), created by ensure_perf_indexes / revision
    # p13perf1a2b3 and deliberately not an ORM model. Without this,
    # autogenerate against an upgraded database would propose
    # dropping it. P15-PERF adds the opt-in uploaded_files_fts /
    # email_messages_fts derived indexes under the same rule (they
    # exist only when SANGAM_FILES_FTS / SANGAM_EMAIL_FTS is on, so
    # no Alembic revision creates them).
    if type_ == "table" and name.startswith(
            ("messages_fts", "uploaded_files_fts", "email_messages_fts")):
        return False
    return True


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to
    the script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata,
                      include_object=include_object)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    import asyncio
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()