"""P22-AUTO-AGENT: automation + agent reliability hunt (unseen states).

Failing-first findings pinned here:
- the P21 automation overlap guard was single-process: a second
  Sangam process sharing the database could run the same automation
  at the same time. A durable DB lease (claim + heartbeat + stale
  takeover + release-only-your-own) now refuses the duplicate across
  processes, and a crashed holder's lease expires instead of
  blocking the automation forever;
- an approval decision claimed durably just as the live gate timed
  out was reported as a timeout and the approved call was skipped
  (P21 leftover): the waiter now honours the recorded decision;
- a read-only SYNC tool handler that timed out was retried while
  its thread was still running, so the same handler executed
  concurrently with itself (async handlers cancel cleanly and keep
  their retry);
- identical create calls split across planned dependency groups
  each ran (dedupe only saw one group at a time), duplicating the
  created thing;
- weaker-model enum repair guessed between two options that
  normalise identically ("in-progress" vs "in_progress").
Email still has NO send tool; AI drafts never auto-activate
(neighbour suites pin both).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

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


async def _seed_automation(db, auto_id="auto-lease", **config):
    from backend.models import Automation, User

    db.add(User(id="user-p22", username="user_p22",
                password_salt="00", password_hash="x"))
    await db.commit()
    auto = Automation(
        id=auto_id, user_id="user-p22", name="Lease",
        trigger="daily", action="agent",
        config_json=json.dumps(
            {"task": "do it", "model": "mock::weak", **config}),
        enabled=True)
    db.add(auto)
    await db.commit()
    return auto


def _fake_agent(calls, delay=0.0):
    from backend import code_agent

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        calls["n"] += 1
        if delay:
            await asyncio.sleep(delay)
        yield code_agent.AgentStep(kind="answer", content="done")

    return fake_run_agent


# ------------------------------------------------- multi-process lease

def test_fresh_lease_from_another_process_refuses_run(
        tmp_path, monkeypatch):
    """A lease held by another process (fresh heartbeat) refuses."""
    _db_client(tmp_path, monkeypatch, "p22lease.db")
    from backend import code_agent
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun
    from sqlalchemy import select, update

    calls = {"n": 0}
    monkeypatch.setattr(code_agent, "run_agent", _fake_agent(calls))

    async def _probe():
        async with AsyncSessionLocal() as db:
            await _seed_automation(db)
            # Simulate the other process holding a fresh lease.
            await db.execute(
                update(Automation)
                .where(Automation.id == "auto-lease")
                .values(running_token="other-process",
                        running_since=datetime.now(UTC).replace(
                            tzinfo=None)))
            await db.commit()
        async with AsyncSessionLocal() as db:
            auto = await db.get(Automation, "auto-lease")
            refused = await execute_automation(auto, db)
            runs = (await db.execute(
                select(AutomationRun))).scalars().all()
            row = await db.get(Automation, "auto-lease")
            await db.refresh(row)
            return refused, runs, row.running_token

    refused, runs, token = _run(_probe())
    assert refused["ok"] is False, refused
    assert refused["status"] == "already_running", refused
    assert calls["n"] == 0
    assert runs == []
    # The other process's lease is untouched by our refusal.
    assert token == "other-process"


def test_stale_lease_is_taken_over_and_released(
        tmp_path, monkeypatch):
    """A crashed holder's expired lease must not block forever."""
    _db_client(tmp_path, monkeypatch, "p22stale.db")
    from backend import code_agent
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation
    from sqlalchemy import update

    calls = {"n": 0}
    monkeypatch.setattr(code_agent, "run_agent", _fake_agent(calls))

    async def _probe():
        async with AsyncSessionLocal() as db:
            await _seed_automation(db)
            await db.execute(
                update(Automation)
                .where(Automation.id == "auto-lease")
                .values(running_token="crashed-process",
                        running_since=(datetime.now(UTC)
                                       - timedelta(hours=2)).replace(
                                           tzinfo=None)))
            await db.commit()
        async with AsyncSessionLocal() as db:
            auto = await db.get(Automation, "auto-lease")
            result = await execute_automation(auto, db)
            row = await db.get(Automation, "auto-lease")
            await db.refresh(row)
            return result, row.running_token

    result, token = _run(_probe())
    assert result["ok"] is True, result
    assert calls["n"] == 1
    # Our lease was released when the run finished.
    assert token is None


def test_heartbeat_keeps_long_run_lease_alive(
        tmp_path, monkeypatch):
    """A run longer than the lease TTL still refuses duplicates."""
    _db_client(tmp_path, monkeypatch, "p22heartbeat.db")
    from backend import automations, code_agent
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation

    monkeypatch.setattr(automations, "_LEASE_TTL_SECONDS", 0.3,
                        raising=False)
    monkeypatch.setattr(automations, "_LEASE_HEARTBEAT_SECONDS", 0.05,
                        raising=False)
    calls = {"n": 0}
    monkeypatch.setattr(code_agent, "run_agent",
                        _fake_agent(calls, delay=0.9))

    async def _probe():
        async with AsyncSessionLocal() as db:
            await _seed_automation(db)
        async with AsyncSessionLocal() as db1, \
                AsyncSessionLocal() as db2:
            auto1 = await db1.get(Automation, "auto-lease")
            first = asyncio.create_task(execute_automation(auto1, db1))
            # Past one TTL: without a heartbeat the lease would look
            # stale and the second run would take over mid-run.
            await asyncio.sleep(0.55)
            auto2 = await db2.get(Automation, "auto-lease")
            second = await asyncio.wait_for(
                execute_automation(auto2, db2), timeout=5)
            first_result = await asyncio.wait_for(first, timeout=10)
            return first_result, second

    first_result, second = _run(_probe())
    assert first_result["ok"] is True, first_result
    assert second["status"] == "already_running", second
    assert calls["n"] == 1


# ------------------------------------------- approval timeout vs claim

def test_approval_waiter_honours_claimed_decision_on_timeout(
        tmp_path, monkeypatch):
    """Decision claimed in the row as the gate times out still wins."""
    _db_client(tmp_path, monkeypatch, "p22approval.db")
    from backend.code_agent import await_approval_gate, create_approval_gate
    from backend.database import AsyncSessionLocal
    from backend.hooks import AgentApproval, record_approval_row
    from backend.run_board import EDITED_PREFIX

    async def _probe():
        async with AsyncSessionLocal() as db:
            await record_approval_row(db, "appr-p22", "write_file",
                                      {"path": "x"}, run_id="run-1")
            # The decide endpoint claimed the row (approved + edit)
            # but had not woken the gate when the timeout fired.
            row = await db.get(AgentApproval, "appr-p22")
            row.status = "approved"
            row.reason = f"{EDITED_PREFIX}use the smaller change"
            await db.commit()
            gate = create_approval_gate("appr-p22", owner_id="user-p22")
            outcome = await await_approval_gate(
                gate, "appr-p22", db=db, timeout=0.05,
                timeout_reason="Approval timed out (not a refusal)")
            row = await db.get(AgentApproval, "appr-p22")
            await db.refresh(row)
            return outcome, row.status

    outcome, status = _run(_probe())
    assert outcome["decision"] is True, outcome
    assert outcome["timed_out"] is False, outcome
    assert outcome["edited_instruction"] == "use the smaller change"
    assert status == "approved"


def test_approval_waiter_plain_timeout_still_times_out(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p22approval2.db")
    from backend.code_agent import await_approval_gate, create_approval_gate
    from backend.database import AsyncSessionLocal
    from backend.hooks import AgentApproval, record_approval_row

    async def _probe():
        async with AsyncSessionLocal() as db:
            await record_approval_row(db, "appr-p22b", "write_file",
                                      {"path": "x"}, run_id="run-1")
            gate = create_approval_gate("appr-p22b", owner_id="user-p22")
            outcome = await await_approval_gate(
                gate, "appr-p22b", db=db, timeout=0.05,
                timeout_reason="Approval timed out (not a refusal)")
            row = await db.get(AgentApproval, "appr-p22b")
            await db.refresh(row)
            return outcome, row.status

    outcome, status = _run(_probe())
    assert outcome["decision"] is None, outcome
    assert outcome["timed_out"] is True, outcome
    assert status == "timeout"


# ------------------------------------------------------- retry honesty

def _executor_with(handlers, **kwargs):
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolDefinition, ToolRegistry

    reg = ToolRegistry()
    for name, (handler, read_only) in handlers.items():
        reg.register(ToolDefinition(
            name=name, description="x",
            parameters={"type": "object", "properties": {
                "title": {"type": "string"}}},
            handler=handler, read_only=read_only))
    return ToolExecutor(tool_registry=reg, hooks=None,
                        retry_backoff_base=0, **kwargs)


def test_sync_handler_timeout_is_not_retried_while_thread_runs():
    entries = {"n": 0, "concurrent": 0, "max_concurrent": 0}

    def slow_sync(title=""):
        entries["n"] += 1
        entries["concurrent"] += 1
        entries["max_concurrent"] = max(entries["max_concurrent"],
                                        entries["concurrent"])
        time.sleep(0.4)
        entries["concurrent"] -= 1
        return {"ok": True}

    executor = _executor_with({"slow_read": (slow_sync, True)},
                              default_timeout=0.05, max_retries=2)
    from backend.tools.schemas import ToolCall

    result = _run(executor.execute(
        ToolCall(id="1", name="slow_read", arguments={})))
    assert result.is_error, result
    assert "timed out" in result.content
    # The timed-out thread cannot be cancelled; retrying would run
    # the same handler concurrently with itself.
    assert entries["n"] == 1, entries


def test_planned_duplicate_create_across_groups_runs_once():
    created = []

    def create_note(title=""):
        created.append(title)
        return {"ok": True, "note": {"id": f"n-{len(created)}",
                                     "title": title}}

    executor = _executor_with({
        "create_note": (create_note, False),
        "read_thing": (lambda **_kw: {"ok": True}, True),
    })
    results = _run(executor.execute_planned([
        {"id": "a", "name": "create_note",
         "arguments": {"title": "Same"}},
        {"id": "b", "name": "read_thing", "arguments": {},
         "reads": ["a"]},
        # Identical create in a LATER dependency group: still the
        # weaker model repeating itself in one batch.
        {"id": "c", "name": "create_note",
         "arguments": {"title": "Same"}, "reads": ["b"]},
    ]))
    assert created == ["Same"], created
    assert [r.is_error for r in results] == [False, False, False]
    assert "Duplicate" in results[2].content


def test_enum_repair_never_guesses_between_ambiguous_options():
    from backend.tools.schemas import repair_tool_arguments

    params = {"type": "object", "properties": {
        "state": {"type": "string",
                  "enum": ["in-progress", "in_progress"]}}}
    repaired, notes = repair_tool_arguments(params,
                                            {"state": "In Progress"})
    # Both options normalise identically: leave it for validation
    # to reject honestly instead of silently picking the first.
    assert repaired["state"] == "In Progress"
    assert notes == []
    # An unambiguous spelling still repairs.
    params = {"type": "object", "properties": {
        "state": {"type": "string", "enum": ["in_progress", "done"]}}}
    repaired, notes = repair_tool_arguments(params,
                                            {"state": "In Progress"})
    assert repaired["state"] == "in_progress" and notes


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
