"""Rehearse the provider_keys PK-migration rollback (SG-0137, D8).

The forward migration is the real production code,
``mainfiles/backend/database.py::_rebuild_provider_keys_pk`` (create-new
table with the composite ``(provider_id, user_id)`` PK, copy rows verbatim,
drop the old table, rename). The rollback is the same table-rebuild shape
in reverse, as documented in ``docs/planning/ROLLBACK_PLAN.md`` §2: rebuild
the legacy single-column-``provider_id`` PK table, copy rows verbatim, swap,
drop. Encrypted bytes are never decrypted at any step.

The rehearsal runs both directions on a scratch SQLite database (default
``/tmp/sangam-rollback-rehearsal.db``, deleted afterwards unless ``--keep``)
and verifies after each step that every seeded row survives byte-identical
and the PK shape is as expected. It touches no real database: the scratch
engine is created directly; the app engine is never initialised.

Run: ``python scripts/rehearse_provider_keys_rollback.py [--keep]``
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))

LEGACY_DDL = (
    "CREATE TABLE provider_keys ("
    "provider_id VARCHAR(32) NOT NULL, "
    "user_id VARCHAR(12) REFERENCES users(id) ON DELETE CASCADE, "
    "api_key_encrypted BLOB NOT NULL, "
    "updated_at DATETIME, "
    "PRIMARY KEY (provider_id))"
)

ROLLBACK_DDL = (
    "CREATE TABLE provider_keys_legacy ("
    "provider_id VARCHAR(32) NOT NULL, "
    "user_id VARCHAR(12) REFERENCES users(id) ON DELETE CASCADE, "
    "api_key_encrypted BLOB NOT NULL, "
    "updated_at DATETIME, "
    "PRIMARY KEY (provider_id))"
)

SEED_ROWS = [
    ("openai", "user00000001", b"enc-bytes-openai-user1", "2026-12-01 10:00:00"),
    ("anthropic", "user00000001", b"enc-bytes-anthropic-user1", "2026-12-02 09:30:00"),
    ("groq", "user00000002", b"enc-bytes-groq-user2", "2026-12-02 10:00:00"),
]

# A second account's key for a provider the first account already uses.
# This row CANNOT exist under the legacy single-column PK — admitting it is
# the point of the forward migration — and it BLOCKS the rollback (see below).
EXTRA_ROW = ("openai", "user00000002", b"enc-bytes-openai-user2", "2026-12-01 11:00:00")


async def _pk_shape(conn) -> set[str]:
    from sqlalchemy import text

    info = (await conn.execute(text("PRAGMA table_info(provider_keys)"))).fetchall()
    return {row[1] for row in info if row[5]}


async def _rows(conn) -> list[tuple]:
    from sqlalchemy import text

    result = await conn.execute(
        text("SELECT provider_id, user_id, api_key_encrypted, updated_at "
             "FROM provider_keys ORDER BY provider_id, user_id")
    )
    # SQLAlchemy DATETIME returns datetime objects; normalise to str so the
    # comparison against the seeded strings is exact.
    return [(p, u, k, str(t)) for (p, u, k, t) in (tuple(r) for r in result.fetchall())]


async def _rollback_to_legacy_pk(conn) -> None:
    """Reverse of _rebuild_provider_keys_pk (ROLLBACK_PLAN.md §2)."""
    from sqlalchemy import text

    await conn.execute(text(ROLLBACK_DDL))
    await conn.execute(text(
        "INSERT INTO provider_keys_legacy (provider_id, user_id, api_key_encrypted, updated_at) "
        "SELECT provider_id, user_id, api_key_encrypted, updated_at FROM provider_keys"
    ))
    await conn.execute(text("DROP TABLE provider_keys"))
    await conn.execute(text("ALTER TABLE provider_keys_legacy RENAME TO provider_keys"))


async def rehearse(db_path: Path) -> list[str]:
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy import text
    from backend.database import _rebuild_provider_keys_pk

    log: list[str] = []
    if db_path.exists():
        db_path.unlink()
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    try:
        async with engine.begin() as conn:
            await conn.execute(text(LEGACY_DDL))
            for row in SEED_ROWS:
                await conn.execute(
                    text("INSERT INTO provider_keys (provider_id, user_id, api_key_encrypted, updated_at) "
                         "VALUES (:p, :u, :k, :t)"),
                    {"p": row[0], "u": row[1], "k": row[2], "t": row[3]},
                )
        async with engine.begin() as conn:
            before = await _rows(conn)
            log.append(f"seeded legacy table: {len(before)} rows, PK={sorted(await _pk_shape(conn))}")
            assert sorted(before) == sorted(SEED_ROWS), "seed mismatch"
        # Forward: the real production migration.
        async with engine.begin() as conn:
            await _rebuild_provider_keys_pk(conn)
        async with engine.begin() as conn:
            pk = await _pk_shape(conn)
            after = await _rows(conn)
            log.append(f"after forward migration: {len(after)} rows, PK={sorted(pk)}")
            assert pk == {"provider_id", "user_id"}, f"forward PK wrong: {pk}"
            assert sorted(after) == sorted(SEED_ROWS), "rows changed by forward migration"
        # The composite PK now admits what the legacy PK could not: a second
        # account's key for the same provider.
        async with engine.begin() as conn:
            await conn.execute(
                text("INSERT INTO provider_keys (provider_id, user_id, api_key_encrypted, updated_at) "
                     "VALUES (:p, :u, :k, :t)"),
                {"p": EXTRA_ROW[0], "u": EXTRA_ROW[1], "k": EXTRA_ROW[2], "t": EXTRA_ROW[3]},
            )
        async with engine.begin() as conn:
            after = await _rows(conn)
            log.append(f"after second-account insert: {len(after)} rows (composite PK admits it)")
            assert len(after) == 4
        # Rollback precondition: the legacy PK cannot hold two accounts' keys
        # for one provider, so the rollback MUST refuse while EXTRA_ROW exists.
        # The failed attempt leaves a partial provider_keys_legacy table behind;
        # drop it before the retry (the rollback procedure documents this).
        from sqlalchemy import text as _text
        refused = False
        try:
            async with engine.begin() as conn:
                await _rollback_to_legacy_pk(conn)
        except Exception as exc:  # noqa: BLE001 - the refusal is the expected outcome
            refused = True
            log.append(f"rollback refused as designed with a second account on one provider: {type(exc).__name__}")
            async with engine.begin() as conn:
                await conn.execute(_text("DROP TABLE IF EXISTS provider_keys_legacy"))
        assert refused, "rollback should have refused while two accounts share a provider"
        async with engine.begin() as conn:
            after = await _rows(conn)
            assert len(after) == 4, "failed rollback must leave the live table untouched"
            # Operator action (recorded in ROLLBACK_PLAN.md §2): remove the
            # second account's key before rolling back.
            await conn.execute(
                _text("DELETE FROM provider_keys WHERE provider_id = :p AND user_id = :u"),
                {"p": EXTRA_ROW[0], "u": EXTRA_ROW[1]},
            )
            log.append("operator action: removed the second account's key for openai")
        # Rollback: the documented reverse rebuild.
        async with engine.begin() as conn:
            await _rollback_to_legacy_pk(conn)
        async with engine.begin() as conn:
            pk = await _pk_shape(conn)
            after = await _rows(conn)
            log.append(f"after rollback: {len(after)} rows, PK={sorted(pk)}")
            assert pk == {"provider_id"}, f"rollback PK wrong: {pk}"
            assert sorted(after) == sorted(SEED_ROWS), "rows changed by rollback"
        # Forward again (re-apply after rollback) proves the cycle is repeatable.
        async with engine.begin() as conn:
            await _rebuild_provider_keys_pk(conn)
        async with engine.begin() as conn:
            pk = await _pk_shape(conn)
            after = await _rows(conn)
            log.append(f"after re-apply: {len(after)} rows, PK={sorted(pk)}")
            assert pk == {"provider_id", "user_id"}, f"re-apply PK wrong: {pk}"
            assert sorted(after) == sorted(SEED_ROWS), "rows changed by re-apply"
        log.append("REHEARSAL PASS: forward -> second-account insert -> rollback refused (precondition) "
                   "-> operator removal -> rollback -> re-apply, all surviving rows byte-identical")
        return log
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="/tmp/sangam-rollback-rehearsal.db")
    parser.add_argument("--keep", action="store_true", help="keep the scratch DB")
    args = parser.parse_args()
    try:
        for line in asyncio.run(rehearse(Path(args.db))):
            print(line)
    except AssertionError as exc:
        print(f"REHEARSAL FAIL: {exc}")
        return 1
    finally:
        if not args.keep and Path(args.db).exists():
            Path(args.db).unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())
