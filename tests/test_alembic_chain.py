"""Alembic chain integrity + create_all equivalence (stabilisation batch 1).

Survey P0-1/P1-8: revision ``d4e5f6a7b8c9`` existed twice (arena +
message-media-json) and ``e5f6a7b8c9d0`` had two children, so
``alembic heads`` reported 3 heads and ``alembic history`` failed; the
chain was also ~67 tables behind ``Base.metadata.create_all``. The
chain is now linear with a single head and a catch-up revision
(``ee0d4b2b6eb5``) brings it to exactly the ``create_all`` schema.

The live schema path is still startup ``create_all`` + idempotent
ALTERs (``database.py::init_db``); the Alembic chain is the verified
mirror. These tests pin the mirror: if a future model change lands
without a matching Alembic revision, the equivalence test fails.

Run via the isolated runner like the rest of the suite; the tests
scrub proxy env vars before importing the app (the same vars that
break httpx URL parsing on a bare import).
"""

from __future__ import annotations

import ast
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "mainfiles" / "backend"
VERSIONS = BACKEND / "migrations" / "versions"
ALEMBIC_INI = BACKEND / "alembic.ini"

_PROXY_VARS = ("http_proxy", "https_proxy", "no_proxy")

# Fresh-DB equivalent of init_db (create_all + the history index), run in
# a NEW interpreter (see test_upgrade_head_matches_create_all). Kept as a
# string because -c is the cheapest hermetic runner available in-process.
_BUILD_SCRIPT = """\
import asyncio, sys
sys.path.insert(0, sys.argv[1])
import backend.api  # noqa: F401 - registers all route-module models
# D-STAB6-5: backend.api now registers hook_approvals /
# phone_approval_tokens too (deep_routes imports them at top level),
# so the startup metadata is 82 tables; import them explicitly as
# well so the builder matches init_db even if the route import moves.
# P3-59 (2026-12-10, P3-59/60 merge): same trap for
# durable_conversations — the loop and the durable-task worker import
# it lazily inside functions, so init_db registers it explicitly and
# the builder must too, or the create_all side of the comparison
# silently drops the table while the Alembic side has it.
# P3-63/64 (2026-12-10): same trap for quality_loop, run_memory and
# embedding_guard — init_db registers them explicitly; the route
# modules import them at top level today, but the builder must not
# depend on that.
# P3-65/66 (2026-12-10): same trap for team_pipeline and gotify.
from backend import durable_conversations, hook_monitor, phone_approval  # noqa: F401
from backend import embedding_guard, quality_loop, run_memory  # noqa: F401
from backend import gotify, team_pipeline  # noqa: F401
from backend import hooks, security_guardrails  # noqa: F401 - FIX6 lazy tools dropped these tables
from backend import hunt_campaign, typed_decisions  # noqa: F401
# P4-E1 (2026-12-11): same trap for run_file_snapshots — the loop and
# the runs routes import it lazily inside functions, so init_db
# registers it explicitly and the builder must too.
from backend import run_file_snapshots  # noqa: F401
from backend import calendar_events, email_inbox  # noqa: F401 — P7-8/P7-9 tables
from backend.database import Base, ensure_perf_indexes
from sqlalchemy.ext.asyncio import create_async_engine


async def _build():
    engine = create_async_engine(f"sqlite+aiosqlite:///{sys.argv[2]}")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # P13-PERF: history/chat-list indexes + messages_fts are
            # part of the startup schema; the Alembic head must match.
            await ensure_perf_indexes(conn)
    finally:
        await engine.dispose()


asyncio.run(_build())
"""


def _scrubbed_env() -> dict[str, str]:
    """os.environ without proxy vars (same scrub as _scrub_proxy_env)."""
    return {
        key: value
        for key, value in os.environ.items()
        if key.lower() not in _PROXY_VARS and not key.lower().endswith("_proxy")
    }


def _scrub_proxy_env() -> None:
    """Remove proxy vars: httpx chokes on this shell's no_proxy list."""
    for var in list(os.environ):
        if var.lower() in _PROXY_VARS or var.lower().endswith("_proxy"):
            os.environ.pop(var, None)


def _parse_chain() -> tuple[dict[str, str | None], dict[str, str]]:
    """Map revision -> down_revision and revision -> file for versions/.

    Parses the ``revision`` / ``down_revision`` assignments with ``ast``
    (no import, no Alembic) so a broken chain is still inspectable.
    """
    revisions: dict[str, str | None] = {}
    files: dict[str, str] = {}
    for path in sorted(VERSIONS.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        found: dict[str, str | None] = {}
        for node in ast.walk(tree):
            target = None
            value = None
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                target, value = node.target.id, node.value
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                target, value = node.targets[0].id, node.value
            if target in ("revision", "down_revision") and value is not None:
                # P7-8: a merge revision declares down_revision as a
                # tuple of revision ids (the P7-1/P7-5 heads merged).
                if isinstance(value, ast.Constant) and (
                        value.value is None or isinstance(value.value, str)):
                    found[target] = value.value
                elif isinstance(value, ast.Tuple) and all(
                        isinstance(e, ast.Constant) and isinstance(e.value, str)
                        for e in value.elts):
                    found[target] = tuple(e.value for e in value.elts)
        assert "revision" in found, f"{path.name} declares no revision"
        assert "down_revision" in found, f"{path.name} declares no down_revision"
        revisions[found["revision"]] = found["down_revision"]  # type: ignore[assignment]
        files[found["revision"]] = path.name  # type: ignore[assignment]
    return revisions, files


def _downs(down) -> tuple:
    """Normalise a down_revision (None | str | merge tuple) to a tuple."""
    if down is None:
        return ()
    return down if isinstance(down, tuple) else (down,)


def _single_head(revisions: dict) -> str:
    """Return the one head; every revision must reach it.

    P7-8: the chain may contain a merge revision (tuple
    down_revision) joining parallel branches — the P7-1/P7-5 fork —
    but it must still have exactly one root, exactly one head, no
    cycles, and no orphaned revision."""
    roots = [rev for rev, down in revisions.items() if not _downs(down)]
    assert len(roots) == 1, f"expected exactly one root revision, got {roots}"
    referenced = {d for down in revisions.values() for d in _downs(down)}
    heads = [rev for rev in revisions if rev not in referenced]
    assert len(heads) == 1, f"expected exactly one head, got {heads}"
    seen: set[str] = set()
    stack = [heads[0]]
    while stack:
        rev = stack.pop()
        if rev in seen:
            continue
        seen.add(rev)
        stack.extend(_downs(revisions[rev]))
    assert seen == set(revisions), (
        f"walk from head {heads[0]} visited {len(seen)} of "
        f"{len(revisions)} revisions — orphans: {sorted(set(revisions) - seen)}"
    )
    return heads[0]


def test_chain_has_no_duplicates_and_exactly_one_head() -> None:
    revisions, files = _parse_chain()
    # 14 revisions: the 13 from batch 1 (12 pre-existing + the
    # ee0d4b2b6eb5 catch-up) + the 668a2ccbe121 hook-approval tables
    # revision (stabilisation batch 6). A smaller count means a
    # revision went missing.
    assert len(revisions) == len(files) >= 14, (
        f"expected >= 14 revision files, got {len(revisions)}"
    )
    assert len(revisions) == len(set(revisions)), "duplicate revision id in versions/"
    for rev, down in revisions.items():
        for parent in _downs(down):
            assert parent in revisions, (
                f"revision {rev} ({files[rev]}) has unresolvable "
                f"down_revision {parent!r}"
            )
    _single_head(revisions)


def test_alembic_history_runs_clean_and_reports_one_head() -> None:
    _scrub_proxy_env()
    for args in (["history"], ["heads"]):
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_INI), *args],
            cwd=str(BACKEND),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,  # returncode is asserted below
        )
        output = proc.stdout + proc.stderr
        assert proc.returncode == 0, f"alembic {' '.join(args)} failed:\n{output}"
        assert "FAILED" not in output, f"alembic {' '.join(args)} reported failure:\n{output}"
        assert "present more than once" not in output, (
            f"alembic {' '.join(args)} reports a duplicate revision:\n{output}"
        )
    heads = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_INI), "heads"],
        cwd=str(BACKEND),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,  # the head count is asserted below
    )
    head_lines = [line for line in heads.stdout.splitlines() if line.strip()]
    assert len(head_lines) == 1, f"expected exactly one head, got: {heads.stdout!r}"


def _snapshot(path: Path) -> dict[str, dict]:
    """Table -> columns / indexes / FKs, read back from a SQLite file."""
    con = sqlite3.connect(path)
    try:
        tables = [
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
                " AND name NOT LIKE 'sqlite_%' AND name != 'alembic_version'"
                " ORDER BY name"
            )
        ]
        out: dict[str, dict] = {}
        for table in tables:
            cols = [(r[1], r[3], r[5]) for r in con.execute(f"PRAGMA table_info({table})")]
            indexes = {}
            for _seq, name, unique, origin, _partial in con.execute(f"PRAGMA index_list({table})"):
                icols = tuple(r[2] for r in con.execute(f"PRAGMA index_info({name})"))
                indexes[name] = (icols, bool(unique), origin)
            # FK signature by (local col, referred table, referred col,
            # on_update, on_delete) — constraint NAMES excluded: the
            # catch-up names its three added FKs (batch mode requires a
            # name) while create_all leaves them unnamed.
            fks = sorted(
                {(r[3], r[2], r[4], r[5], r[6]) for r in con.execute(f"PRAGMA foreign_key_list({table})")}
            )
            out[table] = {"cols": cols, "indexes": indexes, "fks": fks}
        return out
    finally:
        con.close()


def test_upgrade_head_matches_create_all(tmp_path: Path) -> None:
    """``alembic upgrade head`` on an empty DB == ``create_all`` schema.

    Compares table sets, per-table column sets (+ NOT NULL / PK flags),
    index sets and FK signatures. Two known cosmetic non-diffs are NOT
    asserted: column ORDER (ADD COLUMN appends, so chain-built tables
    list later columns last while create_all uses model order) and the
    declared VARCHAR length on four hand-written user_id columns
    (``VARCHAR`` vs ``VARCHAR(12)`` — identical SQLite type affinity,
    length unenforced, and autogenerate with compare_type off does not
    flag it). The second autogenerate after a full upgrade is empty,
    which is the stability proof for those two.
    """
    _scrub_proxy_env()
    sys.path.insert(0, str(BACKEND.parent))
    alembic_db = tmp_path / "alembic.db"
    create_db = tmp_path / "create_all.db"

    from alembic import command  # noqa: PLC0415 - slow import, test-only
    from alembic.config import Config  # noqa: PLC0415 - slow import, test-only

    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{alembic_db}")
    command.upgrade(cfg, "head")

    # Fresh-DB equivalent of init_db: create_all + the history index.
    # _add_missing_columns and _rebuild_provider_keys_pk are no-ops on a
    # fresh database by construction (every column already exists; the
    # provider_keys PK is already composite).
    #
    # Built in a FRESH interpreter on purpose: Base.metadata is
    # process-global, and other test files can register extra models,
    # so an in-process create_all is order-dependent. The subprocess
    # imports exactly backend.api plus hook_monitor / phone_approval
    # (D-STAB6-5: the true app-startup metadata, 82 tables), so the
    # comparison is order-independent.
    proc = subprocess.run(
        [sys.executable, "-c", _BUILD_SCRIPT, str(BACKEND.parent), str(create_db)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=300,
        check=False,  # returncode is asserted below
        env=_scrubbed_env(),
    )
    assert proc.returncode == 0, (
        f"create_all builder failed:\n{proc.stdout}\n{proc.stderr}"
    )

    alembic = _snapshot(alembic_db)
    created = _snapshot(create_db)
    assert set(alembic) == set(created), (
        f"table sets differ: only in alembic={sorted(set(alembic) - set(created))}, "
        f"only in create_all={sorted(set(created) - set(alembic))}"
    )
    assert len(alembic) >= 82, f"expected >= 82 tables, got {len(alembic)}"
    for table in sorted(alembic):
        a_cols = {name for name, _notnull, _pk in alembic[table]["cols"]}
        c_cols = {name for name, _notnull, _pk in created[table]["cols"]}
        assert a_cols == c_cols, (
            f"{table}: column sets differ: only in alembic={sorted(a_cols - c_cols)}, "
            f"only in create_all={sorted(c_cols - a_cols)}"
        )
        a_sig = sorted((name, notnull, pk) for name, notnull, pk in alembic[table]["cols"])
        c_sig = sorted((name, notnull, pk) for name, notnull, pk in created[table]["cols"])
        assert a_sig == c_sig, f"{table}: column NOT NULL/PK flags differ:\n alembic={a_sig}\n create_all={c_sig}"
        assert alembic[table]["indexes"] == created[table]["indexes"], (
            f"{table}: indexes differ:\n alembic={alembic[table]['indexes']}\n"
            f" create_all={created[table]['indexes']}"
        )
        assert alembic[table]["fks"] == created[table]["fks"], (
            f"{table}: foreign keys differ:\n alembic={alembic[table]['fks']}\n"
            f" create_all={created[table]['fks']}"
        )

    # The upgrade stamps exactly one head revision; create_all has no
    # alembic_version table at all (startup never runs Alembic).
    con = sqlite3.connect(alembic_db)
    try:
        rows = con.execute("SELECT version_num FROM alembic_version").fetchall()
    finally:
        con.close()
    revisions, _files = _parse_chain()
    assert rows == [(_single_head(revisions),)], f"alembic_version rows: {rows}"
    con = sqlite3.connect(create_db)
    try:
        assert "alembic_version" not in {
            row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    finally:
        con.close()
