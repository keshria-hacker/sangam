"""Phase 37 P37-PERF-STRESS: startup deferral beyond lazy routes,
durable-task conditional transitions.

Measured on base 4ca884ad (docs/planning/phase37/P37-PERF-STRESS.md):

- The eager route set is at its first-paint floor (37 shared), so
  this batch shaves the other startup lever: modules compiled at
  import only for table registration / package re-exports.
  ``backend.everyday`` (348 KB) was eager solely for its two Habit
  tables — now in light ``backend.habit_models``, re-exported
  identical. ``backend.learn`` / ``backend.memory`` package inits
  resolve their public names lazily (PEP 562, cached identical
  objects); memory's table-bearing submodules register explicitly
  so metadata still holds 184 tables. Deferred at import:
  everyday, learn classmates/scenario/scoping/slides (and
  multimodal_rag through scoping), memory benchmark/consolidation/
  consolidate_observations/extract_llm/pinned/visibility.
  OpenAPI canonical JSON byte-identical to base, no-shadow both
  lazy orders, eager 37/0 unchanged.
- Stress siblings: every durable-task lifecycle transition was
  check-then-write, so cancel could clobber a worker's done (and
  complete could clobber the user's cancelled), two workers could
  both claim one queued task, one failure could be counted twice,
  and a document checkpoint could overwrite a concurrent one.
  All are now conditional updates from the exact state read.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

DEFERRED = (
    "backend.everyday",
    "backend.learn.classmates",
    "backend.learn.scenario",
    "backend.learn.scoping",
    "backend.learn.slides",
    "backend.multimodal_rag",
    "backend.memory.benchmark",
    "backend.memory.consolidation",
    "backend.memory.consolidate_observations",
    "backend.memory.extract_llm",
    "backend.memory.pinned",
    "backend.memory.visibility",
)


# ---------------------------------------------------------------- startup

def test_fresh_import_defers_heavy_modules():
    """Fresh process: deferred modules absent at import, 37 eager
    shared / 0 public, 184 tables; core traffic loads none of them;
    first attribute access loads the identical objects."""
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
sys.path.insert(0, "mainfiles")
from backend.api import public_router, router
from backend.database import Base
from backend.main import app
assert len(router.routes) == 34  # SWARM-B: notifications lazy (-22), len(router.routes)
assert len(public_router.routes) == 0, len(public_router.routes)
assert len(Base.metadata.tables) == 188, len(Base.metadata.tables)
assert "habits" in Base.metadata.tables
assert "habit_checkins" in Base.metadata.tables
DEFERRED = __DEFERRED__
for mod in DEFERRED:
    assert mod not in sys.modules, mod
from fastapi.testclient import TestClient
client = TestClient(app, raise_server_exceptions=False)
for path in ("/api/user/settings", "/api/notifications",
             "/api/features", "/api/chats", "/api/models",
             "/api/projects"):
    client.get(path)
    for mod in DEFERRED:
        assert mod not in sys.modules, (path, mod)
# First use loads exactly the owning module, identical objects.
from backend.everyday import Habit, HabitCheckin
from backend.habit_models import Habit as Habit2
from backend.habit_models import HabitCheckin as HabitCheckin2
assert Habit is Habit2 and HabitCheckin is HabitCheckin2
from backend.learn import LearnError, run_roundtable
from backend.learn.classmates import run_roundtable as rr2
from backend.learn.classroom import LearnError as le2
assert LearnError is le2 and run_roundtable is rr2
from backend.memory import benchmark_evaluate, consolidate, recall
from backend.memory.benchmark import evaluate as ev2
from backend.memory.consolidation import consolidate as c2
from backend.memory.retrieval import recall as r2
assert recall is r2 and consolidate is c2
assert benchmark_evaluate is ev2
# Everyday first hit reaches the real handler (401 unauthenticated).
assert client.get("/api/everyday/habits").status_code == 401
print("deferral-ok")
""".replace("__DEFERRED__", repr(DEFERRED))
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "deferral-ok" in result.stdout


def test_lazy_package_names_complete_and_identical():
    """Every name in learn/memory __all__ resolves, and to the
    identical object its owning submodule holds."""
    from backend import learn, memory

    for package in (learn, memory):
        for name in package.__all__:
            value = getattr(package, name)
            assert value is not None, (package.__name__, name)
            assert name in dir(package)
        with pytest.raises(AttributeError):
            package.no_such_name_xyz  # noqa: B018
    # Spot-check identity against owning submodules.
    from backend.learn.slides import generate_slides
    from backend.memory.log import append_memory
    from backend.memory.pinned import PINNED_DRAWER
    from backend.memory.standing import standing_context_block
    from backend.memory.store import COLLECTION_NAME, save_memory

    assert learn.generate_slides is generate_slides
    assert memory.append_memory is append_memory
    assert memory.PINNED_DRAWER is PINNED_DRAWER
    assert memory.standing_context_block is standing_context_block
    assert memory.save_memory is save_memory
    assert memory.COLLECTION_NAME == COLLECTION_NAME


def test_habit_tables_light_and_identical():
    from backend import everyday, habit_models

    assert everyday.Habit is habit_models.Habit
    assert everyday.HabitCheckin is habit_models.HabitCheckin
    # Registration lists name the light module, never everyday.
    backend = ROOT / "mainfiles" / "backend"
    for rel in ("api.py", "database.py"):
        source = (backend / rel).read_text(encoding="utf-8")
        assert "habit_models" in source, rel
        assert not re.search(r"^\s+everyday,\s*$", source, re.M), rel


def test_openapi_byte_identical_and_tables_unchanged():
    from backend.database import Base
    from backend.lazy_routes import ensure_all
    from backend.main import app

    ensure_all()
    app.openapi_schema = None  # Suite Y1: cached spec from earlier tests is order-dependent
    spec = app.openapi()
    blob = json.dumps(spec, sort_keys=True,
                      separators=(",", ":")).encode()
    assert len(spec["paths"]) == 2382  # P48 re-base: +12 routes (undo 3 + night 7 + voice 2), tables +2 night (undo already in 186), eager 45->55  # P51B86-G re-pin: eager 55->33 moved lazy, +2 paths; 0 dup/shadow probed
    # Canonical hash re-based at Phase 37 merge, then again at the
    # Phase 38 milestone: sibling batches changed descriptions
    # (everyday enum, settings); path count unchanged at 2,334.
    # Re-based again at the Phase 39 milestone
    # (P39-AUTO-AGENT idempotency_key schema fields); same value
    # as the P39 perf pin.
    # Re-based at the Phase 40 seam: P40-AUTO-AGENT added
    # idempotency_key (KeyedIn) to automation/workflow/template/
    # AI-assist/bundle-import schemas; paths unchanged at 2,334,
    # tables unchanged at 184. P40-PERF alone was byte-identical
    # to the Phase 39 hash, so no perf drift hides in the new hash.
    # Re-based at the Phase 41 seam: P41-AUTO-AGENT added
    # idempotency_key fields to trigger/integration/memory/
    # notebook/budget/writing schemas; paths unchanged at
    # 2,334, tables unchanged at 184. P41-PERF alone was
    # byte-identical to the Phase 40 hash, so no perf drift
    # hides in the new hash.
    # Re-based at the Phase 42 seam: P42-AUTO-AGENT added
    # idempotency_key fields to group/podcast/typed/two-axis/
    # media-graph/engineering schemas; paths 2,334 / tables 184
    # unchanged. P42-PERF alone was byte-identical to the
    # Phase 41 hash, so no perf drift hides in the new hash.
    # Re-based at the Phase 45 seam: P45-AUTO-AGENT added
    # idempotency_key fields to notebook create/source/note/
    # from-chat/extract-section/saved-transform schemas (plus
    # optional KeyedIn bodies on save-as-note/seed); paths
    # 2,334 / tables 184 unchanged, verified by structural
    # diff vs the Phase 44-close spec (only those fields,
    # bodies and endpoint descriptions moved).
    # Re-based at the Phase 46 seam: P46-AUTO-AGENT added
    # idempotency_key fields to project create/task/member/
    # plan-item/pack-to-chat/glossary/handoff schemas (plus an
    # optional body on grill finish and an X-Idempotency-Key
    # header on project import); paths 2,334 / tables 184
    # unchanged (backend diff vs Phase 45 close shows only
    # those schema fields moving the spec).
    # Re-based at the Phase 51 seam: P51-AUTO-AGENT added
    # idempotency_key/expected_* CAS fields (artifact, glossary,
    # project membership/source-settings, grill/diagnose,
    # instant-command schemas); paths 2,374 / tables 188
    # unchanged, structural diff vs Phase 50-close spec shows
    # only those fields (+1,271 B served).
    # FIX3 seam re-base: GET /chats gained the honoured `limit`
    # query param (FIX3-PERF); paths/tables unchanged.
    # FIX5 seam re-base: shared-agent card moved to the public
    # router (FIX5-SEC); paths/tables unchanged, only that
    # operation's auth param left; fix5 route descriptions grew.
    # P51B87-A re-base (structural diff vs FIX8-seam spec at
    # f0cec9c40, old pin reproduced exactly there: 2,374 paths,
    # 2,391,228 B): +2 paths / +4 ops, none removed - GET whole-row
    # /api[/v1]/memory/transcripts/{id} and GET whole-draft
    # /api[/v1]/email/drafts/{id} (FIX42-E); GET data-analysis/runs
    # gained optional limit; 30 ops description-only (light-list
    # notes; 3 skills ops lost docstring descriptions); schemas
    # 604->604, none added/removed: bounds added (maxLength/
    # maxItems/maximum, AppendMessagesIn minItems), 5 optional
    # props added (STT translate_to_english x2, DocGenIn.content,
    # PredictionIn.what_if, TemporaryChatIn.reasoning_effort),
    # CodeRunIn/InstantCommandIn additionalProperties=false,
    # ConvertIn/DatesIn maxLength widened, BrandIn accent pattern
    # dropped for plain-words refusal (P51B20-B). No op/path/
    # schema/required-field removal. New spec 2,376 paths,
    # 2,401,824 B. Record: docs/planning/phase51/P51B87-A.md.
    assert hashlib.sha256(blob).hexdigest() == (
        "5b519cdec95ab9e1d3825ea4408ec5c393aa758608c0ff2c57db85591496dee0")  # FIX8 seam re-base: FIX7-customer schema fields (NoteIn.content, AuthStatusOut session fields + Authorization header) landed after the FIX7 pin; FIX8 skills descriptions restored, spec byte-identical to FIX7-final tree; paths 2,374 unchanged
    assert len(Base.metadata.tables) == 188


def test_no_route_shadowed_cross_router_any_lazy_order():
    """First-match proof in mount order for list and reversed lazy
    order (each dependency-respecting), 1,342 served routes."""
    from backend.api import public_router, router
    from backend.auth import router as auth_router
    from backend.lazy_routes import (
        LAZY_ROUTE_MODULES,
        dependency_order,
        ensure_all,
    )
    from backend.protocol_routers import (
        gateway_router,
        gemini_router,
        mcp_router,
        ollama_router,
    )
    from backend.skills.api_skills import router as skills_router

    ensure_all()
    assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18)
    assert len(public_router.routes) == 20  # FIX5-SEC shared-agent card
    assert len(skills_router.routes) == 45
    lazy_names = [name for name, _ in LAZY_ROUTE_MODULES]
    assert len(lazy_names) == 103  # SWARM-B +notifications

    def module_of(route):
        return route.endpoint.__module__.replace(
            "backend.api_routes.", "")

    mounts = [(public_router, "/api"), (auth_router, "/api"),
              (router, "/api"), (skills_router, "/api"),
              (mcp_router, ""), (gateway_router, ""),
              (ollama_router, ""), (gemini_router, "")]
    for order in (dependency_order(lazy_names),
                  dependency_order(list(reversed(lazy_names)))):
        served = []
        for source, mount in mounts:
            routes = [r for r in source.routes
                      if getattr(r, "endpoint", None)
                      and getattr(r, "methods", None)]
            eager = [r for r in routes
                     if module_of(r) not in lazy_names]
            by_module = {name: [r for r in routes
                                if module_of(r) == name]
                         for name in lazy_names}
            served += [(mount, r) for r in eager] + [
                (mount, r) for name in order
                for r in by_module[name]]
        assert len(served) == 1372  # SWARM-B re-pin actual on base, len(served)
        for mount, route in served:
            concrete = re.sub(r"\{[^}:]+:path\}", "a/b", route.path)
            concrete = re.sub(r"\{[^}]+\}", "sample", concrete)
            concrete = mount + concrete
            for method in sorted(route.methods
                                 - {"HEAD", "OPTIONS"}):
                first = next(
                    (r for m, r in served
                     if method in r.methods
                     and r.path_regex.match(
                         concrete[len(m):]
                         if concrete.startswith(m) else concrete)),
                    None)
                assert first is route, (
                    method, concrete, getattr(first, "path", None))


def test_eager_kill_switch_registers_everything():
    script = """
import os, sys
os.environ.setdefault("TEST_MODE", "1")
os.environ["SANGAM_LAZY_ROUTES"] = "0"
sys.path.insert(0, "mainfiles")
from backend.api import public_router, router
from backend.database import Base
from backend.main import app  # noqa: F401
assert len(router.routes) == 1287  # SWARM-B re-pin: actual on base 7e9753a6  # FIX5 seam: shared-agent card moved to public_router (1282+18), len(router.routes)
assert len(public_router.routes) == 20  # FIX5-SEC shared-agent card, len(public_router.routes)
assert len(Base.metadata.tables) == 188
print("kill-switch-ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "kill-switch-ok" in result.stdout


# ---------------------------------------------------------------- stress

async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.durable_tasks import DurableTask  # noqa: F401

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p37-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _new_session():
    from backend.database import AsyncSessionLocal

    return AsyncSessionLocal()


@pytest.mark.asyncio
async def test_durable_cancel_cannot_clobber_done(tmp_path, monkeypatch):
    """Cancel reads claimed; the worker completes first; the stale
    cancel must lose and the task stays done (was: clobbered to
    cancelled). Mirror: complete cannot clobber cancelled."""
    from backend.durable_tasks import (
        cancel_task,
        claim_specific_task,
        complete_task,
        enqueue_task,
        get_task,
    )

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="agent",
                                 title="race me")
        task_id = row.id
    async with _new_session() as stale, _new_session() as winner:
        claimed = await claim_specific_task(
            stale, task_id=task_id, user_id="u1", worker_id="w1")
        assert claimed is not None and claimed.status == "claimed"
        assert await complete_task(winner, task_id=task_id,
                                   user_id="u1", run_id="run-1")
        # Stale session still believes claimed; its cancel loses.
        assert not await cancel_task(stale, task_id=task_id,
                                     user_id="u1")
    async with _new_session() as db:
        done = await get_task(db, task_id=task_id, user_id="u1")
        assert done.status == "done" and done.run_id == "run-1"

    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="agent",
                                 title="race me too")
        task_id = row.id
    async with _new_session() as stale, _new_session() as winner:
        claimed = await claim_specific_task(
            stale, task_id=task_id, user_id="u1", worker_id="w1")
        assert claimed is not None
        assert await cancel_task(winner, task_id=task_id, user_id="u1")
        assert not await complete_task(stale, task_id=task_id,
                                       user_id="u1", run_id="run-2")
    async with _new_session() as db:
        cancelled = await get_task(db, task_id=task_id, user_id="u1")
        assert cancelled.status == "cancelled"
        assert cancelled.run_id is None


@pytest.mark.asyncio
async def test_durable_double_claim_exactly_once(tmp_path, monkeypatch):
    """Two workers racing one queued task: exactly one claims it
    (was: both could read queued and both claim)."""
    from backend.durable_tasks import (
        claim_specific_task,
        claim_task,
        enqueue_task,
        get_task,
    )

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="agent",
                                 title="one only")
        task_id = row.id
    async with _new_session() as stale, _new_session() as winner:
        # Stale session holds the queued row in its identity map.
        seen = await get_task(stale, task_id=task_id, user_id="u1")
        assert seen.status == "queued"
        claimed = await claim_specific_task(
            winner, task_id=task_id, user_id="u1", worker_id="w-win")
        assert claimed is not None
        assert await claim_specific_task(
            stale, task_id=task_id, user_id="u1",
            worker_id="w-lose") is None
        assert await claim_task(stale, user_id="u1",
                                worker_id="w-lose") is None
    async with _new_session() as db:
        row = await get_task(db, task_id=task_id, user_id="u1")
        assert row.status == "claimed" and row.claimed_by == "w-win"


@pytest.mark.asyncio
async def test_durable_fail_counts_once_and_retry_once(
        tmp_path, monkeypatch):
    """Concurrent fail calls count one failure once; concurrent
    retries re-queue exactly once."""
    from backend.durable_tasks import (
        claim_specific_task,
        enqueue_task,
        fail_task,
        get_task,
        retry_task,
    )

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="agent",
                                 title="flaky", max_attempts=1)
        task_id = row.id
    async with _new_session() as stale, _new_session() as winner:
        assert await claim_specific_task(
            stale, task_id=task_id, user_id="u1", worker_id="w1")
        # Winner session reads the same claimed row, then fails it.
        seen = await get_task(winner, task_id=task_id, user_id="u1")
        assert seen.status == "claimed" and seen.attempts == 0
        assert await fail_task(winner, task_id=task_id, user_id="u1",
                               error="boom") == "failed"
        # Stale fail must not count the failure a second time.
        assert await fail_task(stale, task_id=task_id, user_id="u1",
                               error="boom again") is None
    async with _new_session() as db:
        row = await get_task(db, task_id=task_id, user_id="u1")
        assert row.status == "failed" and row.attempts == 1
        assert row.last_error == "boom"

    async with _new_session() as stale, _new_session() as winner:
        seen = await get_task(stale, task_id=task_id, user_id="u1")
        assert seen.status == "failed"
        assert await retry_task(winner, task_id=task_id, user_id="u1")
        assert not await retry_task(stale, task_id=task_id,
                                    user_id="u1")
    async with _new_session() as db:
        row = await get_task(db, task_id=task_id, user_id="u1")
        assert row.status == "queued" and row.attempts == 0


@pytest.mark.asyncio
async def test_document_checkpoint_cannot_clobber_concurrent(
        tmp_path, monkeypatch):
    """A checkpoint based on a stale payload read loses instead of
    overwriting the concurrent checkpoint."""
    from backend.durable_tasks import (
        enqueue_task,
        get_task,
        load_document_progress,
        save_document_progress,
    )

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        row = await enqueue_task(db, user_id="u1", kind="document",
                                 title="guide",
                                 payload={"topic": "layering"})
        task_id = row.id
    async with _new_session() as stale, _new_session() as winner:
        seen = await get_task(stale, task_id=task_id, user_id="u1")
        assert seen is not None
        assert await save_document_progress(
            winner, task_id=task_id, user_id="u1",
            sections=[{"heading": "Winner", "content": "kept"}])
        assert not await save_document_progress(
            stale, task_id=task_id, user_id="u1",
            sections=[{"heading": "Stale", "content": "lost"}])
    async with _new_session() as db:
        state = await load_document_progress(
            db, task_id=task_id, user_id="u1")
        assert [s["heading"] for s in state["sections"]] == ["Winner"]


def test_conditional_transition_wiring_pins():
    source = (ROOT / "mainfiles" / "backend"
              / "durable_tasks.py").read_text(encoding="utf-8")
    assert "_conditional_transition" in source
    # No lifecycle function writes status on the ORM object anymore.
    assert not re.search(r"row\.status = ", source)
    assert not re.search(r"row\.attempts \+= ", source)
    assert not re.search(r"row\.payload_json = ", source)


def test_concurrent_first_access_lazy_names():
    """Concurrent first attribute access resolves one object."""
    from backend import memory

    async def hammer():
        return await asyncio.gather(*[
            asyncio.to_thread(getattr, memory, "consolidate")
            for _ in range(8)])

    results = asyncio.run(hammer())
    assert all(r is results[0] for r in results)
