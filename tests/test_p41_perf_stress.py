"""Phase 41 P41-PERF-STRESS: cold start, conditional polls, races.

- Cold start: the extension registry no longer fsyncs its state
  file on every registration (168 fsyncs before first paint), and
  registration no longer prunes overrides for extensions that have
  not registered yet. The last heavy registration modules
  (workflows 266 KB, kb_sync, crew, calendar_events, durable_tasks,
  mcp_catalogue, typed_decisions) split their tables into light
  *_models modules; their scheduler/reconcile/loop work and the MCP
  connect moved to a deferred-startup background task. 184 tables,
  OpenAPI byte-identical to base.
- Mobile latency: runs/live (5 s), media-job watcher (2 s) and the
  team monitor (5 s) revalidate by ETag — unchanged answers are
  304 with no body (P40 pattern).
- Stress: media-job terminal/pause writes are conditional
  exactly-once with a settle-time cancel re-check; pipeline stage
  fan-out is bounded and corrupt stored pipelines fail named, not
  with an IndexError; crew save_workers merges concurrent writers
  (executor progress vs review notes) instead of last-writer-wins;
  corrupt workers_json / extensions state degrade safely.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

DEFERRED = (
    "backend.workflows",
    "backend.kb_sync",
    "backend.crew",
    "backend.calendar_events",
    "backend.durable_tasks",
    "backend.mcp_catalogue",
    "backend.typed_decisions",
    "backend.code_agent",
    "backend.run_history",
)

LIGHT = (
    "workflow_models", "kb_sync_models", "crew_models",
    "calendar_models", "durable_task_models",
    "mcp_catalogue_models", "typed_decision_models",
)


def _probe_env(**extra) -> dict:
    env = {**os.environ, "TEST_MODE": "1",
           "DATABASE_URL": "sqlite+aiosqlite:///:memory:"}
    env.update(extra)
    return env


# ---------------------------------------------------------------- startup

def test_fresh_import_defers_heavy_modules():
    """Fresh process: the seven split modules (and code_agent /
    run_history transitively) absent at import, 37 eager shared /
    0 public, 184 tables; core traffic loads none of them."""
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
for table in ("workflow_versions", "watched_folders", "watched_files",
              "crew_runs", "calendar_events", "calendar_subscriptions",
              "durable_tasks", "mcp_servers", "decision_records"):
    assert table in Base.metadata.tables, table
DEFERRED = __DEFERRED__
for mod in DEFERRED:
    assert mod not in sys.modules, mod
from fastapi.testclient import TestClient
client = TestClient(app, raise_server_exceptions=False)
for path in ("/api/user/settings", "/api/notifications",
             "/api/features", "/api/chats", "/api/projects"):
    client.get(path)
    for mod in DEFERRED:
        assert mod not in sys.modules, (path, mod)
print("deferral-ok")
""".replace("__DEFERRED__", repr(DEFERRED))
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300, env=_probe_env())
    assert result.returncode == 0, result.stderr[-3000:]
    assert "deferral-ok" in result.stdout


def test_split_tables_light_and_identical():
    from backend import (
        calendar_events,
        calendar_models,
        crew,
        crew_models,
        durable_task_models,
        durable_tasks,
        kb_sync,
        kb_sync_models,
        mcp_catalogue,
        mcp_catalogue_models,
        typed_decision_models,
        typed_decisions,
        workflow_models,
        workflows,
    )

    pairs = [
        (workflows, workflow_models, ("WorkflowVersion",)),
        (kb_sync, kb_sync_models, ("WatchedFolder", "WatchedFile")),
        (crew, crew_models, ("CrewRun",)),
        (calendar_events, calendar_models,
         ("CalendarEvent", "CalendarSubscription")),
        (durable_tasks, durable_task_models, ("DurableTask",)),
        (mcp_catalogue, mcp_catalogue_models, ("McpServerRow",)),
        (typed_decisions, typed_decision_models, ("DecisionRecord",)),
    ]
    for heavy, light, names in pairs:
        for name in names:
            assert getattr(heavy, name) is getattr(light, name), name
    backend = ROOT / "mainfiles" / "backend"
    for rel in ("api.py", "database.py"):
        source = (backend / rel).read_text(encoding="utf-8")
        for light in LIGHT:
            assert light in source, (rel, light)
    # Chat watched-folder scope is call-time (kb_sync not first-paint).
    chat_stream = (backend / "api_routes" / "chat_stream_routes.py") \
        .read_text(encoding="utf-8")
    assert "from ..kb_sync import watched_scope_file_ids\n" not in \
        chat_stream.split("async def chat_stream")[0]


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
        capture_output=True, text=True, timeout=300, env=_probe_env())
    assert result.returncode == 0, result.stderr[-3000:]
    assert "kill-switch-ok" in result.stdout


def test_deferred_startup_runs_after_yield(tmp_path):
    """Production order: lifespan yields with a deferred-startup
    task pending; awaiting it runs the reconciles/loops and loads
    the heavy modules. TEST_MODE keeps the inline order."""
    db_url = f"sqlite+aiosqlite:///{tmp_path}/deferred.db"
    script = """
import asyncio, os, sys
sys.path.insert(0, "mainfiles")
from backend.main import create_app
app = create_app()

async def run():
    async with app.router.lifespan_context(app):
        task = app.state.deferred_startup_task
        assert task is not None, "deferred startup not scheduled"
        await task
        assert app.state.deferred_loop_tasks, "loops not started"
        for mod in ("backend.workflows", "backend.crew",
                    "backend.calendar_events", "backend.kb_sync"):
            assert mod in sys.modules, mod
asyncio.run(run())
print("deferred-ok")
"""
    env = _probe_env(DATABASE_URL=db_url, SANGAM_LAZY_PRELOAD="0",
                     SANGAM_FIRST_CHAT_WARM="0")
    env.pop("TEST_MODE", None)
    result = subprocess.run(
        [sys.executable, "-c", script], check=False, cwd=ROOT,
        capture_output=True, text=True, timeout=300, env=env)
    assert result.returncode == 0, result.stderr[-3000:]
    assert "deferred-ok" in result.stdout


# ------------------------------------------------------- extension registry

def _manifest(name, enabled_by_default=True):
    from backend.extensions.manifest import ExtensionKind, ExtensionManifest

    return ExtensionManifest(
        name=name, version="1.0.0", kind=ExtensionKind.TOOL,
        description="", entrypoint="backend.tools:x",
        enabled_by_default=enabled_by_default)


def test_registry_registration_does_not_rewrite_state(tmp_path, monkeypatch):
    """84 registrations, zero state writes when deltas are unchanged;
    a real enable/disable still persists immediately."""
    from backend.extensions import registry as registry_mod
    from backend.extensions.registry import ExtensionRegistry

    writes = []
    monkeypatch.setattr(
        registry_mod, "atomic_write_text",
        lambda path, text: writes.append((path, text)))
    reg = ExtensionRegistry(state_path=tmp_path / "state.json")
    for i in range(84):
        reg.register(_manifest(f"tool:t{i}"))
    assert writes == []
    reg.register(_manifest("tool:t0"))  # identical: no-op
    assert writes == []
    assert reg.disable("tool:t0") is True
    assert len(writes) == 1
    assert json.loads(writes[0][1]) == {"tool:t0": False}
    assert reg.disable("tool:t0") is True  # unchanged delta: no rewrite
    assert len(writes) == 1
    assert reg.enable("tool:t0") is True  # back to default: delta drops
    assert len(writes) == 2
    assert json.loads(writes[1][1]) == {}


def test_registry_preserves_unregistered_overrides(tmp_path):
    """A disabled skill pack (registers after tools) keeps its
    override through the boot's first registrations — the old
    prune silently re-enabled it."""
    from backend.extensions.registry import ExtensionRegistry

    state = tmp_path / "state.json"
    state.write_text(json.dumps({"skill:pack": False}), encoding="utf-8")
    reg = ExtensionRegistry(state_path=state)
    reg.register(_manifest("tool:first"))
    reg.register(_manifest("tool:second"))
    assert json.loads(state.read_text(encoding="utf-8")) == \
        {"skill:pack": False}
    reg.register(_manifest("skill:pack"))
    assert reg.is_enabled("skill:pack") is False
    assert json.loads(state.read_text(encoding="utf-8")) == \
        {"skill:pack": False}


def test_registry_corrupt_state_degrades(tmp_path):
    from backend.extensions.registry import ExtensionRegistry

    state = tmp_path / "state.json"
    # bool("false") is True: a string value must not flip a tool on.
    state.write_text(json.dumps({"tool:a": "false", "tool:b": False}),
                     encoding="utf-8")
    reg = ExtensionRegistry(state_path=state)
    reg.register(_manifest("tool:a", enabled_by_default=False))
    reg.register(_manifest("tool:b"))
    assert reg.is_enabled("tool:a") is False
    assert reg.is_enabled("tool:b") is False
    # The next real save heals the file (non-bool entry gone).
    reg.disable("tool:a")
    healed = json.loads(state.read_text(encoding="utf-8"))
    # tool:a's override equals its default, so the delta drops it;
    # the corrupt string entry is gone either way.
    assert healed == {"tool:b": False}
    # Non-object and torn JSON: defaults, never a crash.
    for blob in ("[1, 2]", "{torn", '"text"', "42"):
        state.write_text(blob, encoding="utf-8")
        reg = ExtensionRegistry(state_path=state)
        reg.register(_manifest("tool:a"))
        assert reg.is_enabled("tool:a") is True


# ------------------------------------------------------------- mobile polls

def test_conditional_poll_frontend_wiring():
    for rel in ("js/features/runs/runs.js",
                "js/features/media/studio.js",
                "js/features/teams/teams.js"):
        source = (FRONTEND / rel).read_text(encoding="utf-8")
        assert "X-Sangam-If-None-Match" in source, rel
        assert "status === 304" in source, rel


async def _setup_db_async(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.models import User

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path}/p41-test.db")
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with _new_session() as db:
        db.add(User(id="u1", username="u1", password_salt="s",
                    password_hash="h"))
        await db.commit()


def _new_session():
    from backend.database import AsyncSessionLocal

    return AsyncSessionLocal()


def _request(etag=None):
    headers = {}
    if etag:
        headers["x-sangam-if-none-match"] = etag
    return SimpleNamespace(headers=headers)


def test_conditional_poll_endpoints_304(tmp_path, monkeypatch):
    asyncio.run(_conditional_poll_endpoints_304(tmp_path, monkeypatch))


async def _conditional_poll_endpoints_304(tmp_path, monkeypatch):
    from backend.api_routes.media_jobs_routes import get_media_job
    from backend.api_routes.runs_routes import list_live_runs
    from backend.models import MediaJob

    await _setup_db_async(tmp_path, monkeypatch)
    user = SimpleNamespace(id="u1")
    async with _new_session() as db:
        db.add(MediaJob(id="mj1", user_id="u1", kind="tts",
                        status="running", input_json="{}",
                        result_json='{"partial": true}'))
        await db.commit()

    async with _new_session() as db:
        first = await get_media_job("mj1", request=_request(), db=db,
                                    user=user)
        assert first.status_code == 200
        again = await get_media_job(
            "mj1", request=_request(first.headers["etag"]), db=db,
            user=user)
        assert again.status_code == 304 and again.body == b""
        plain = await get_media_job("mj1", db=db, user=user)
        assert plain["status"] == "running"
        job = await db.get(MediaJob, "mj1")
        job.status = "succeeded"
        await db.commit()
        changed = await get_media_job(
            "mj1", request=_request(first.headers["etag"]), db=db,
            user=user)
        assert changed.status_code == 200
        assert changed.headers["etag"] != first.headers["etag"]

    live = await list_live_runs(request=_request(), user=user,
                                active_only=True)
    assert live.status_code == 200
    live2 = await list_live_runs(
        request=_request(live.headers["etag"]), user=user,
        active_only=True)
    assert live2.status_code == 304 and live2.body == b""
    plain_live = await list_live_runs(user=user, active_only=True)
    assert isinstance(plain_live, dict) and "runs" in plain_live


# ------------------------------------------------------------------ stress

def test_media_job_settle_exactly_once_and_cancel_recheck(
        tmp_path, monkeypatch):
    asyncio.run(_media_settle(tmp_path, monkeypatch))


async def _media_settle(tmp_path, monkeypatch):
    from backend.api_routes.media_jobs_routes import (
        _clear_media_job_cancel,
        _settle_media_job,
        request_media_job_cancel,
    )
    from backend.models import MediaJob

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        db.add(MediaJob(id="mj1", user_id="u1", kind="tts",
                        status="running", input_json="{}",
                        result_json="{}"))
        db.add(MediaJob(id="mj2", user_id="u1", kind="tts",
                        status="running", input_json="{}",
                        result_json="{}"))
        await db.commit()

    # Two executors settle one job: exactly one wins, loser leaves
    # the winner's state untouched.
    async def settle(status):
        async with _new_session() as db:
            job = await db.get(MediaJob, "mj1")
            return await _settle_media_job(
                db, job, status, {"by": status}, None)

    wins = await asyncio.gather(settle("succeeded"), settle("failed"))
    assert sorted(wins) == [False, True]
    async with _new_session() as db:
        job = await db.get(MediaJob, "mj1")
        assert job.status in ("succeeded", "failed")
        assert json.loads(job.result_json) == {"by": job.status}

    # Cancel flag landing after the executor's last check: settle
    # re-checks and the job ends cancelled, result kept.
    request_media_job_cancel("mj2")
    try:
        async with _new_session() as db:
            job = await db.get(MediaJob, "mj2")
            assert await _settle_media_job(
                db, job, "succeeded", {"done": True}, None) is True
            assert job.status == "cancelled"
        async with _new_session() as db:
            job = await db.get(MediaJob, "mj2")
            assert job.status == "cancelled"
            assert json.loads(job.result_json) == {"done": True}
    finally:
        _clear_media_job_cancel("mj2")


def test_media_pipeline_bounds_and_corrupt_stored_pipeline(
        tmp_path, monkeypatch):
    from backend.api_routes.media_jobs_routes import (
        MediaJobIn,
        _validate_job_bounds,
    )
    from fastapi import HTTPException

    ok = MediaJobIn(kind="pipeline", pipeline={
        "stages": [{"name": "a", "action": "tts"}]})
    _validate_job_bounds(ok)
    for bad in (
            {"stages": [{"name": "a", "action": "tts"}] * 51},
            {"stages": "not-a-list"},
            {"stages": [{"name": "x" * 101, "action": "tts"}]},
            {"stages": [{"name": "a", "action": 7}]},
            {"stages": ["not-a-dict"]}):
        with pytest.raises(HTTPException) as caught:
            _validate_job_bounds(MediaJobIn(kind="pipeline", pipeline=bad))
        assert caught.value.status_code == 422
    asyncio.run(_corrupt_pipeline(tmp_path, monkeypatch))


async def _corrupt_pipeline(tmp_path, monkeypatch):
    from backend.api_routes.media_jobs_routes import _execute_media_job
    from backend.models import MediaJob

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        db.add(MediaJob(
            id="mjbad", user_id="u1", kind="pipeline", status="pending",
            input_json=json.dumps({"pipeline": {"stages": "torn"}}),
            result_json=json.dumps(
                {"pipeline_state": {"stages": [{"name": "x"}]}})))
        db.add(MediaJob(
            id="mjstate", user_id="u1", kind="pipeline", status="pending",
            input_json=json.dumps({"pipeline": {"stages": [
                {"name": "s1", "action": "no-such-action"}]}}),
            result_json=json.dumps(
                {"pipeline_state": {"next_stage": 0,
                                    "stages": "torn"}})))
        await db.commit()
    # Corrupt stored shapes fail the job with a named error, never
    # strand it running or crash the worker.
    await _execute_media_job("mjbad", "u1")
    await _execute_media_job("mjstate", "u1")
    async with _new_session() as db:
        bad = await db.get(MediaJob, "mjbad")
        assert bad.status == "failed"
        assert "damaged" in (bad.error or "")
        state = await db.get(MediaJob, "mjstate")
        assert state.status == "failed"


def test_crew_save_workers_merges_concurrent_writers(tmp_path, monkeypatch):
    asyncio.run(_crew_merge(tmp_path, monkeypatch))


async def _crew_merge(tmp_path, monkeypatch):
    from backend.crew import CrewRun, _merge_workers, save_workers

    # Pure merge rule: notes union, terminal never regresses,
    # tokens take the max.
    current = [{"id": "w1", "status": "done", "result": "R",
                "tokens": 50, "review_notes": [{"comment": "a"}]}]
    incoming = [{"id": "w1", "status": "running", "result": "",
                 "tokens": 10, "review_notes": [{"comment": "b"}]}]
    merged = _merge_workers(current, incoming)
    assert merged[0]["status"] == "done"
    assert merged[0]["result"] == "R"
    assert merged[0]["tokens"] == 50
    assert [n["comment"] for n in merged[0]["review_notes"]] == ["a", "b"]
    # A rerun (new run_id) resets tokens to the new run's spend.
    rerun = _merge_workers(
        [{"id": "w1", "status": "done", "run_id": "r1", "tokens": 60}],
        [{"id": "w1", "status": "done", "run_id": "r2", "tokens": 45}])
    assert rerun[0]["tokens"] == 45 and rerun[0]["run_id"] == "r2"
    # Corrupt workers_json degrades to dicts only.
    row = CrewRun(id="c0", workers_json='[{"id": "w1"}, "junk", 7, null]')
    assert row.workers() == [{"id": "w1"}]
    row.workers_json = "{torn"
    assert row.workers() == []

    await _setup_db_async(tmp_path, monkeypatch)
    async with _new_session() as db:
        db.add(CrewRun(
            id="crew1", user_id="u1", coordinator_run_id="r1",
            repo="/tmp", task="t", status="running",
            workers_json=json.dumps(
                [{"id": "w1", "status": "running", "tokens": 0}])))
        await db.commit()

    # Executor progress and a review note land concurrently from
    # the same stale read: both survive.
    progress = [{"id": "w1", "status": "done", "result": "R",
                 "tokens": 50}]
    notes = [{"id": "w1", "status": "running", "tokens": 0,
              "review_notes": [{"comment": "look here"}]}]
    await asyncio.gather(save_workers("crew1", progress),
                         save_workers("crew1", notes))
    async with _new_session() as db:
        row = await db.get(CrewRun, "crew1")
        worker = row.workers()[0]
        assert worker["status"] == "done", worker
        assert worker["result"] == "R"
        assert worker["tokens"] == 50
        assert worker["review_notes"] == [{"comment": "look here"}]
