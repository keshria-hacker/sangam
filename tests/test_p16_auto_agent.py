"""P16-AUTO-AGENT: corrupt state / lost events / poison rows / weak models.

Failing-first findings pinned here:
- the background workflow executor died silently on corrupt stored
  JSON (or a deleted workflow), leaving the run ``running`` forever
  until a restart reconciliation — no failure was ever recorded;
- one event-triggered flow with corrupt settings crashed the whole
  poll, starving every later flow; and a fire that raised before a
  run row existed had already advanced the fingerprint, so the
  event was lost silently and never retried;
- an automation whose stored config held a non-string model (weak
  AI draft / hand edit) crashed before any recording, so it stayed
  due and re-crashed every scheduler tick with no run history;
- a weak provider returning no choices (or list-shaped content)
  crashed the agent loop instead of yielding an honest error.
Email still has NO send tool.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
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


async def _seed_user(db, user_id="user-p16"):
    from backend.models import User

    db.add(User(id=user_id, username=f"{user_id}_name",
                password_salt="00", password_hash="x"))
    await db.commit()
    return user_id


_DEF = {"nodes": [{"id": "t", "type": "text",
                   "config": {"template": "hi"}}], "edges": []}


# ---------------------------------------------------------------------------
# Background executor: corrupt state is an honest failure, not stuck running
# ---------------------------------------------------------------------------

def test_background_executor_corrupt_state_fails_run_honestly(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p16bg.db")
    import backend.workflows as wf
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow, WorkflowRun

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            db.add(Workflow(id="wf-corrupt", user_id=user_id, name="Bad",
                            definition_json="{not json", trigger="manual",
                            enabled=True))
            db.add(Workflow(id="wf-ok", user_id=user_id, name="Ok",
                            definition_json=json.dumps(_DEF),
                            trigger="manual", enabled=True))
            db.add(WorkflowRun(
                id="run-corrupt-def", workflow_id="wf-corrupt",
                user_id=user_id, status="running", input_json="{}"))
            db.add(WorkflowRun(
                id="run-corrupt-ckpt", workflow_id="wf-ok",
                user_id=user_id, status="running", input_json="{}",
                node_results_json="[1,2", output_json="{}"))
            db.add(Workflow(id="wf-deleted", user_id=user_id, name="Gone",
                            definition_json=json.dumps(_DEF),
                            trigger="manual", enabled=True))
            db.add(WorkflowRun(
                id="run-gone-wf", workflow_id="wf-deleted",
                user_id=user_id, status="running", input_json="{}"))
            await db.commit()
            # Legacy/hand-edited state: workflow row gone, run left
            # behind (FK cascade normally prevents this today).
            from sqlalchemy import text

            await db.execute(text("PRAGMA foreign_keys=OFF"))
            await db.execute(text(
                "DELETE FROM workflows WHERE id='wf-deleted'"))
            await db.commit()

        for run_id in ("run-corrupt-def", "run-corrupt-ckpt",
                       "run-gone-wf"):
            await wf.execute_workflow_run_background(run_id, user_id)

        async with AsyncSessionLocal() as db:
            out = {}
            for run_id in ("run-corrupt-def", "run-corrupt-ckpt",
                           "run-gone-wf"):
                run = await db.get(WorkflowRun, run_id)
                out[run_id] = (run.status, run.error or "")
            return out

    out = _run(_probe())
    for run_id, (status, error) in out.items():
        assert status == "failed", (run_id, status, error)
        assert error, run_id
    assert "could not be read" in out["run-corrupt-def"][1].lower()
    assert "could not be read" in out["run-corrupt-ckpt"][1].lower()


# ---------------------------------------------------------------------------
# Event triggers: one bad flow starves nobody; a lost fire retries
# ---------------------------------------------------------------------------

def test_event_poll_corrupt_flow_does_not_starve_others(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p16poll.db")
    import backend.workflows as wf
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow

    fired: list[str] = []

    async def fake_fp(kind, config, db, user_id):
        return "file:newdigest", {"files": ["a.txt"]}

    async def fake_run(wf_row, db, run_input, **kwargs):
        fired.append(wf_row.id)
        return SimpleNamespace(id="run-x", status="succeeded")

    monkeypatch.setattr(wf, "event_trigger_fingerprint", fake_fp)
    monkeypatch.setattr(wf, "run_workflow_row", fake_run)

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            bad = dict(_DEF, settings=["not", "a", "dict"])
            db.add(Workflow(id="wf-bad", user_id=user_id, name="Bad",
                            definition_json=json.dumps(bad),
                            trigger="event:file", enabled=True))
            good = dict(_DEF, settings={"_trigger_state": "file:old"})
            db.add(Workflow(id="wf-good", user_id=user_id, name="Good",
                            definition_json=json.dumps(good),
                            trigger="event:file", enabled=True))
            await db.commit()
        async with AsyncSessionLocal() as db:
            return await wf.poll_event_triggers(db)

    assert _run(_probe()) == 1
    assert fired == ["wf-good"]


def test_event_fire_failure_before_run_row_retries_next_poll(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p16retry.db")
    import backend.workflows as wf
    from backend.database import AsyncSessionLocal
    from backend.models import Workflow

    attempts: list[str] = []

    async def fake_fp(kind, config, db, user_id):
        return "file:newdigest", {"files": ["a.txt"]}

    async def flaky_run(wf_row, db, run_input, **kwargs):
        attempts.append(wf_row.id)
        if len(attempts) == 1:
            raise RuntimeError("database is locked")
        return SimpleNamespace(id="run-x", status="succeeded")

    monkeypatch.setattr(wf, "event_trigger_fingerprint", fake_fp)
    monkeypatch.setattr(wf, "run_workflow_row", flaky_run)

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            good = dict(_DEF, settings={"_trigger_state": "file:old"})
            db.add(Workflow(id="wf-ev", user_id=user_id, name="Ev",
                            definition_json=json.dumps(good),
                            trigger="event:file", enabled=True))
            await db.commit()
        async with AsyncSessionLocal() as db:
            first = await wf.poll_event_triggers(db)
        async with AsyncSessionLocal() as db:
            second = await wf.poll_event_triggers(db)
        async with AsyncSessionLocal() as db:
            third = await wf.poll_event_triggers(db)
        return first, second, third

    first, second, third = _run(_probe())
    # First fire raised before any run row: the event is not consumed,
    # so the next poll retries it; after success it does not refire.
    assert (first, second, third) == (0, 1, 0)
    assert attempts == ["wf-ev", "wf-ev"]


# ---------------------------------------------------------------------------
# Automation poison row: non-string model is recorded, schedule advances
# ---------------------------------------------------------------------------

def test_automation_nonstring_model_recorded_not_poison(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p16auto.db")
    from datetime import UTC, datetime, timedelta

    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun
    from sqlalchemy import select

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            past = datetime.now(UTC) - timedelta(hours=1)
            auto = Automation(
                id="auto-poison", user_id=user_id, name="Poison",
                trigger="daily", action="agent",
                config_json=json.dumps({"model": 123, "task": "hi"}),
                enabled=True, next_run=past)
            db.add(auto)
            await db.commit()
            error = None
            try:
                await execute_automation(auto, db, due_at=past,
                                         scheduled_now=datetime.now(UTC))
            except Exception as exc:  # noqa: BLE001 — asserted below
                error = exc
            runs = (await db.execute(select(AutomationRun).where(
                AutomationRun.automation_id == "auto-poison"))
            ).scalars().all()
            await db.refresh(auto)
            return error, runs, auto.next_run, past

    error, runs, next_run, past = _run(_probe())
    # Honest recorded failure (no model), never an AttributeError crash
    # that leaves the row due to re-crash every tick with no history.
    assert isinstance(error, RuntimeError), repr(error)
    assert not isinstance(error, AttributeError)
    assert len(runs) == 1 and runs[0].status == "failed"
    assert next_run is not None
    nxt = next_run if next_run.tzinfo else next_run.replace(tzinfo=UTC)
    assert nxt > past


# ---------------------------------------------------------------------------
# Agent-live: weak provider garbage is an honest error step, not a crash
# ---------------------------------------------------------------------------

def test_agent_empty_choices_and_list_content_do_not_crash(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p16agent.db")
    from backend import code_agent
    from backend.database import AsyncSessionLocal

    class _EmptyAdapter:
        async def complete_with_tools(self, _model_id, _messages, _tools):
            return SimpleNamespace(choices=[], usage=None)

    class _ListContentAdapter:
        async def complete_with_tools(self, _model_id, _messages, _tools):
            msg = SimpleNamespace(
                content=[{"type": "text", "text": "hello from parts"}],
                tool_calls=[])
            return SimpleNamespace(
                choices=[SimpleNamespace(message=msg,
                                         finish_reason="stop")],
                usage=None)

    async def _collect(adapter):
        steps = []
        async with AsyncSessionLocal() as db:
            await _seed_user(db, f"user-{id(adapter) % 100000}")
            async for step in code_agent.run_agent(
                    "hi", "mock::weak", db,
                    user_id=f"user-{id(adapter) % 100000}",
                    provider_adapter=adapter):
                steps.append(step)
        return steps

    empty_steps = _run(_collect(_EmptyAdapter()))
    assert any(s.kind == "error" for s in empty_steps), empty_steps
    assert not any(s.kind == "answer" for s in empty_steps)

    list_steps = _run(_collect(_ListContentAdapter()))
    assert any(s.kind == "answer" and "hello from parts" in s.content
               for s in list_steps), list_steps


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
