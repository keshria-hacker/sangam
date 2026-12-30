"""P19-AUTO-AGENT: automation + agent-live reliability hunt.

Failing-first findings pinned here:
- workflow idempotency was check-then-insert with no unique
  constraint (recorded leftover since P16): two concurrent requests
  with one key could both insert and execute. A partial unique index
  now covers exactly the dedupe-eligible rows (finished/in-flight,
  non-resume-scope), so resume-scope key reuse and retry-after-cancel
  keep working, and a losing insert returns the winner's run;
- a user-supplied idempotency key could impersonate the internal
  resume-scope / scheduler-slot namespaces;
- the workflow scheduler's failure path finalised ANY running run of
  the workflow (e.g. a concurrent manual run) as failed when the
  scheduled run raised before creating its row;
- resuming the same paused run twice concurrently created two live
  resumed runs executing the remaining steps twice;
- the chat approval gate honoured a stored allow_always but ignored
  a stored deny_always, asking anyway (and an Allow then overrode
  the saved denial); a malformed timeout env crashed the gate;
- the planned tool executor collapsed calls that reuse one call id
  (a weaker model habit): the first call never ran and the last ran
  twice; an ok=False handler result counted as success, so an
  identical duplicate create was suppressed as "deduplicated";
- provider usage with negative/boolean token counts was accepted,
  producing negative cost accounting.
Email still has NO send tool. AI-drafted automations still never
auto-activate (neighbour suites pin both).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _run(coro):
    return asyncio.run(coro)


def _db_client(tmp_path, monkeypatch, db_name):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.goal_models  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    (tmp_path / "ws").mkdir(exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


async def _seed_user(db, user_id="user-p19"):
    from backend.models import User

    db.add(User(id=user_id, username=f"{user_id}_name",
                password_salt="00", password_hash="x"))
    await db.commit()
    return user_id


_DEF = {"nodes": [{"id": "t", "type": "text",
                   "config": {"template": "hi"}}], "edges": []}


# ---------------------------------------------------------------------------
# Idempotency: partial unique index, resume/cancel semantics preserved
# ---------------------------------------------------------------------------

def test_idempotency_index_blocks_duplicate_but_not_resume_or_cancel(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p19idem.db")
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow, WorkflowRun
    from sqlalchemy.exc import IntegrityError

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            db.add(Workflow(id="wf-p19", user_id=user_id, name="Flow",
                            definition_json=json.dumps(_DEF)))
            await db.commit()

            def _row(rid, key, status="running", replay_of=None):
                return WorkflowRun(
                    id=rid, workflow_id="wf-p19", user_id=user_id,
                    status=status, input_json="{}",
                    idempotency_key=key, replay_of=replay_of,
                    started_at=datetime.now(UTC))

            db.add(_row("wfr-a", "key-1"))
            await db.commit()
            # Same workflow + key, eligible status: the index refuses.
            db.add(_row("wfr-b", "key-1"))
            try:
                await db.commit()
                duplicate_blocked = False
            except IntegrityError:
                duplicate_blocked = True
                await db.rollback()
            # Resume-scope keys are deliberately reused by every
            # resume of one logical run: never blocked. (Different
            # replay_of parents: one live resume per parent is the
            # separate guard below.)
            db.add(_row("wfr-r1", "sangam-resume-scope:wfr-a",
                        replay_of="wfr-a"))
            db.add(_row("wfr-r2", "sangam-resume-scope:wfr-a",
                        replay_of="wfr-other"))
            await db.commit()
            # Retry after cancel: the cancelled row frees the key.
            db.add(_row("wfr-c1", "key-2", status="cancelled"))
            db.add(_row("wfr-c2", "key-2", status="running"))
            await db.commit()
            # No key / empty key rows never collide.
            db.add(_row("wfr-n1", None))
            db.add(_row("wfr-n2", None))
            await db.commit()
            return duplicate_blocked

    assert _run(_probe()) is True


def test_concurrent_same_key_runs_execute_once(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p19race.db")
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow, WorkflowRun
    from backend.workflows import run_workflow_row
    from sqlalchemy import select

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            wf = Workflow(id="wf-race", user_id=user_id, name="Flow",
                          definition_json=json.dumps(_DEF))
            db.add(wf)
            await db.commit()

        async def _once():
            async with AsyncSessionLocal() as db:
                wf = await db.get(Workflow, "wf-race")
                run = await run_workflow_row(
                    wf, db, {}, idempotency_key="race-key")
                return run.id

        ids = await asyncio.gather(_once(), _once(), _once())
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(WorkflowRun).where(
                WorkflowRun.idempotency_key == "race-key"))).scalars().all()
            return ids, [(r.id, r.status) for r in rows]

    ids, rows = _run(_probe())
    assert len(rows) == 1, rows
    assert len(set(ids)) == 1, ids


def test_reserved_idempotency_keys_refused(tmp_path, monkeypatch):
    client = _db_client(tmp_path, monkeypatch, "p19reserved.db")
    # Register + login through the real API, then create a workflow.
    reg = client.post("/api/auth/register", json={
        "username": "p19user", "password": "StrongPass123!"})
    assert reg.status_code in (200, 201), reg.text
    data = reg.json()
    client.cookies.clear()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    created = client.post("/api/workflows", headers=headers, json={
        "name": "Flow", "definition": _DEF, "trigger": "manual"})
    assert created.status_code in (200, 201), created.text
    wf_id = created.json()["id"]
    for key in ("sangam-resume-scope:wfr-x", "sched:wf-x:2026-01-01"):
        resp = client.post(f"/api/workflows/{wf_id}/run",
                           headers=headers,
                           json={"input": {}, "idempotency_key": key})
        assert resp.status_code == 422, (key, resp.status_code, resp.text)


# ---------------------------------------------------------------------------
# Scheduler failure must not finalise an unrelated running run
# ---------------------------------------------------------------------------

def test_scheduler_failure_leaves_concurrent_manual_run_alone(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p19sched.db")
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow, WorkflowRun
    from backend.workflows import run_due_workflows_once
    from sqlalchemy import select

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            # Corrupt definition: run_workflow_row raises before any
            # run row exists for the scheduled slot.
            wf = Workflow(
                id="wf-corrupt", user_id=user_id, name="Broken",
                definition_json="{not json", trigger="daily@09:00",
                enabled=True,
                next_run=datetime.now(UTC) - timedelta(hours=1))
            db.add(wf)
            manual = WorkflowRun(
                id="wfr-manual", workflow_id="wf-corrupt",
                user_id=user_id, status="running", input_json="{}",
                started_at=datetime.now(UTC))
            db.add(manual)
            await db.commit()
            results = await run_due_workflows_once(db)
            await db.refresh(manual)
            rows = (await db.execute(
                select(WorkflowRun))).scalars().all()
            return results, manual.status, manual.error, len(rows)

    results, status, error, row_count = _run(_probe())
    assert results and results[0]["ok"] is False
    # The manual run is still running, untouched; no phantom row.
    assert status == "running", (status, error)
    assert row_count == 1


# ---------------------------------------------------------------------------
# One live resume per paused run
# ---------------------------------------------------------------------------

def test_second_live_resume_refused(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p19resume.db")
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow, WorkflowRun
    from backend.workflows import WorkflowError, create_resumed_run_row

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            wf = Workflow(id="wf-resume", user_id=user_id, name="Flow",
                          definition_json=json.dumps(_DEF))
            db.add(wf)
            old = WorkflowRun(
                id="wfr-paused", workflow_id=wf.id, user_id=user_id,
                status="paused", input_json="{}", output_json="{}",
                node_results_json="{}")
            db.add(old)
            await db.commit()
            first = await create_resumed_run_row(wf, db, old)
            first_id = first.id
            # Double-click / second tab: a live resume already exists.
            try:
                await create_resumed_run_row(wf, db, old)
                second_refused = False
            except WorkflowError:
                second_refused = True
                await db.rollback()
            # Once that resume settles failed, resuming again is a
            # genuine new attempt and stays allowed.
            await db.refresh(first)
            first.status = "failed"
            await db.commit()
            await db.refresh(old)
            await db.refresh(wf)
            third = await create_resumed_run_row(wf, db, old)
            return second_refused, first_id, third.id

    refused, first_id, third_id = _run(_probe())
    assert refused is True
    assert third_id != first_id


# ---------------------------------------------------------------------------
# Chat approval gate: stored deny_always wins, bad timeout env is safe
# ---------------------------------------------------------------------------

def test_chat_gate_honours_stored_deny(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p19gate.db")
    from backend.agent_runtime.approval import CHANNEL
    from backend.database import AsyncSessionLocal
    from backend.models import ToolPermission
    from backend.providers import _chat_approval

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            db.add(ToolPermission(
                id="tp-del", user_id=user_id,
                tool="delete_note", choice="deny_always"))
            await db.commit()
            before = len(CHANNEL.tray(owner_id=user_id,
                                      filter_owner=True))
            call = SimpleNamespace(name="delete_note",
                                   arguments={"note_id": "n1"}, id="c1")
            allowed = await _chat_approval(call, db=db, user_id=user_id)
            after = len(CHANNEL.tray(owner_id=user_id,
                                     filter_owner=True))
            return allowed, before, after

    allowed, before, after = _run(_probe())
    assert allowed is False
    # Denied by the saved choice: nothing was parked in the tray.
    assert after == before


def test_chat_gate_bad_timeout_env_does_not_crash(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p19gate2.db")
    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "not-a-number")
    from backend.database import AsyncSessionLocal
    from backend.providers import _chat_approval

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            call = SimpleNamespace(name="delete_note",
                                   arguments={"note_id": "n1"}, id="c2")
            # No decision arrives; a sane bounded timeout denies.
            # Patch the wait short via a tiny valid value would not
            # exercise the parse path, so decide from a task instead.
            async def _decide():
                from backend.agent_runtime.approval import CHANNEL
                for _ in range(200):
                    pending = CHANNEL.pending(owner_id=user_id,
                                              filter_owner=True)
                    if pending:
                        CHANNEL.decide(pending[0].id, False,
                                       owner_id=user_id,
                                       filter_owner=True)
                        return
                    await asyncio.sleep(0.01)

            task = asyncio.create_task(_decide())
            allowed = await _chat_approval(call, db=db, user_id=user_id)
            await task
            return allowed

    assert _run(_probe()) is False


# ---------------------------------------------------------------------------
# Executor: duplicate call ids, ok=False honesty
# ---------------------------------------------------------------------------

def _executor_with(tools):
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolDefinition

    registry = ToolRegistry()
    for name, handler, read_only in tools:
        registry.register(ToolDefinition(
            name=name, description=name,
            parameters={"type": "object", "properties": {},
                        "additionalProperties": True},
            handler=handler, read_only=read_only))
    return ToolExecutor(tool_registry=registry, retry_backoff_base=0)


def test_planned_duplicate_call_ids_each_execute():
    from backend.tools.schemas import ToolCall

    ran = []

    async def _a():
        ran.append("a")
        return {"ok": True, "which": "a"}

    async def _b():
        ran.append("b")
        return {"ok": True, "which": "b"}

    executor = _executor_with([("tool_a", _a, True),
                               ("tool_b", _b, True)])
    results = _run(executor.execute_planned([
        ToolCall(id="same", name="tool_a", arguments={}),
        ToolCall(id="same", name="tool_b", arguments={}),
    ]))
    assert sorted(ran) == ["a", "b"], ran
    assert [r.data.get("which") for r in results] == ["a", "b"]


def test_ok_false_result_is_error_and_not_deduped():
    from backend.tools.schemas import ToolCall

    calls = []

    async def _create_note():
        calls.append(1)
        return {"ok": False, "note": "could not create"}

    executor = _executor_with([("create_note", _create_note, False)])
    results = _run(executor.execute_multiple([
        ToolCall(id="1", name="create_note", arguments={}),
        ToolCall(id="2", name="create_note", arguments={}),
    ]))
    # ok=False is a failure: reported as error, and the identical
    # second call is a genuine retry, not a suppressed duplicate.
    assert all(r.is_error for r in results), results
    assert len(calls) == 2, calls


# ---------------------------------------------------------------------------
# Provider usage bounds
# ---------------------------------------------------------------------------

def test_usage_negative_and_bool_counts_rejected():
    from backend.code_agent import extract_usage

    negative = SimpleNamespace(usage=SimpleNamespace(
        prompt_tokens=-5, completion_tokens=10, total_tokens=5))
    assert extract_usage(negative) is None
    boolean = SimpleNamespace(usage=SimpleNamespace(
        prompt_tokens=True, completion_tokens=10, total_tokens=11))
    assert extract_usage(boolean) is None
    good = SimpleNamespace(usage=SimpleNamespace(
        prompt_tokens=5, completion_tokens=10, total_tokens=15))
    assert extract_usage(good) == {"prompt_tokens": 5,
                                    "completion_tokens": 10,
                                    "total_tokens": 15}
