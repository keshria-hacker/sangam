"""Phase 26 P26-HARNESS: harness fragility regressions.

Three families recorded at the Phase 25 close:

1. auth/api table-init order-dependence — 30 tests (27 in
   test_auth.py, 3 in test_api.py) failed standalone / first in their
   round-robin section with ``no such table: users`` /
   ``provider_keys``, and passed only when a predecessor test had
   leaked a file-backed DATABASE_URL/engine into the process. Root
   cause: the conftest in-memory DATABASE_URL
   (``sqlite+aiosqlite://``) got NullPool, so every connection
   checkout was a different empty database and create_all landed on a
   throwaway connection. Fix: StaticPool for in-memory SQLite in
   backend.database._sqlite_pool_kwargs, plus run-time self-binding
   in test_auth/test_api so neither file depends on predecessor state.

2. s15 section-order hang — bounded by the per-test timeout in
   tests/conftest.py (SIGALRM + faulthandler stack dump naming the
   hung test) instead of the section silently eating the runner
   timeout with no identification.

3. mock-provider registry leak — module-level
   ``SANGAM_MOCK_PROVIDER=1`` in ~20 files leaked process-wide at
   collection; tests/conftest.py now records which modules declared
   it and re-applies it only for their tests.

This file deliberately does NOT set SANGAM_MOCK_PROVIDER at module
level: the mock-isolation test below fails pre-fix whenever a
mock-declaring file is collected in the same run, and passes
standalone either way. It pins the isolated-runner contract (the
runner strips the var; an operator-supplied baseline is honoured by
the conftest hook and is out of scope here).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


async def test_in_memory_database_survives_across_sessions(monkeypatch):
    """create_all on one checkout must be visible to later sessions.

    Pre-fix (NullPool) the INSERT below raised
    ``no such table: users`` — the exact standalone test_auth failure.
    """
    import backend.models  # noqa: F401 — registers tables on Base.metadata
    from backend import database
    from backend.config import settings
    from backend.models import User
    from sqlalchemy import select

    monkeypatch.setattr(settings, "DATABASE_URL", "sqlite+aiosqlite://")
    database.reset_engine_for_testing()
    try:
        engine = database.get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(database.Base.metadata.create_all)

        async with database.AsyncSessionLocal() as db:
            db.add(User(id="p26harness01", username="p26_harness_user",
                        password_salt="s" * 32, password_hash="h" * 128))
            await db.commit()

        # A fresh session = a fresh pool checkout: the row (and the
        # table) must still be there.
        async with database.AsyncSessionLocal() as db:
            row = (await db.execute(
                select(User).where(User.username == "p26_harness_user")
            )).scalar_one_or_none()
            assert row is not None and row.id == "p26harness01"

        async with engine.begin() as conn:
            await conn.run_sync(database.Base.metadata.drop_all)
    finally:
        database.reset_engine_for_testing()


def test_mock_provider_env_does_not_leak_into_this_file():
    """A mock-declaring file collected alongside this one must not
    turn the mock on here (pre-fix: collection-time leak)."""
    from backend.providers.mock_provider import mock_enabled

    assert os.environ.get("SANGAM_MOCK_PROVIDER") != "1"
    assert not mock_enabled()


def test_per_test_timeout_hook_is_armed_and_bounded():
    """The s15 hang bound exists in tests/conftest.py: a finite
    default, an explicit env override, and a stack dump naming the
    hung test. Source pin (importing the conftest as a module would
    re-execute its bootstrap)."""
    source = (_ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert "SANGAM_TEST_TIMEOUT_SECONDS" in source
    assert "faulthandler.dump_traceback" in source
    assert "signal.SIGALRM" in source
