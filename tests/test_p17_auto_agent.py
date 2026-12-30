"""P17-AUTO-AGENT: automation + agent reliability hunt.

Failing-first findings pinned here:
- an agent automation whose run ended in an error step (or ran out
  of steps with no answer) was recorded "completed" with a success
  notification — fake success in run history;
- a weak model returning an empty/whitespace reply with no tool
  calls became the answer "Done." — a fake success answer;
- weak-provider tool-call shapes crashed or burned the whole run:
  an unhashable call id raised TypeError out of the loop, dict /
  fenced / double-encoded arguments and top-level name+arguments
  wrappers were refused, garbage planner inputs raised instead of
  falling back to original order, and repeated identical refused /
  malformed / intercepted (diary) calls never tripped loop
  detection;
- diary_write is ask-tier in the permission matrix (and in
  DEFAULT_APPROVAL_TOOLS since P11) but the loop intercepted it
  before the policy gate, so it never actually asked;
- create_automation(enabled=true) turned an AI-drafted automation
  on immediately — AI drafts must never auto-activate;
- plan_partial_rerun crashed on corrupt checkpoint entries (its
  sibling plan_rerun_from_step already degraded honestly), and a
  corrupt boolean max_runs cap counted as a cap of 1.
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


async def _seed_user(db, user_id="user-p17"):
    from backend.models import User

    db.add(User(id=user_id, username=f"{user_id}_name",
                password_salt="00", password_hash="x"))
    await db.commit()
    return user_id


def _resp(content, calls):
    return SimpleNamespace(
        choices=[SimpleNamespace(
            message=SimpleNamespace(content=content, tool_calls=calls),
            finish_reason="tool_calls" if calls else "stop")],
        usage=None)


def _call(cid, name, arguments):
    return SimpleNamespace(
        id=cid, function=SimpleNamespace(name=name, arguments=arguments))


class _Scripted:
    """Adapter replaying one response forever (a stuck weak model)."""

    def __init__(self, response):
        self.response = response
        self.calls = 0

    async def complete_with_tools(self, _model_id, _messages, _tools):
        self.calls += 1
        return self.response


async def _collect(adapter, **kwargs):
    from backend.code_agent import run_agent

    kwargs.setdefault("max_tools_per_turn", 0)
    steps = []
    async for step in run_agent("hi", "mock::weak", None, user_id="u-p17",
                                provider_adapter=adapter, **kwargs):
        steps.append(step)
    return steps


# ---------------------------------------------------------------------------
# Automation agent action: an errored run is a failed run, never "completed"
# ---------------------------------------------------------------------------

def test_agent_automation_error_step_records_failed_not_completed(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p17auto.db")
    from backend import code_agent
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun
    from sqlalchemy import select

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        yield SimpleNamespace(kind="thought", content="Agent starting…")
        yield SimpleNamespace(
            kind="error",
            content="LLM call failed: provider unreachable")

    monkeypatch.setattr(code_agent, "run_agent", fake_run_agent)

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            auto = Automation(
                id="auto-err", user_id=user_id, name="Err",
                trigger="daily", action="agent",
                config_json=json.dumps(
                    {"model": "mock::weak", "task": "summarise"}),
                enabled=True)
            db.add(auto)
            await db.commit()
            error = None
            try:
                await execute_automation(auto, db)
            except Exception as exc:  # noqa: BLE001 — asserted below
                error = exc
            runs = (await db.execute(select(AutomationRun).where(
                AutomationRun.automation_id == "auto-err"))
            ).scalars().all()
            await db.refresh(auto)
            return error, runs, auto

    error, runs, auto = _run(_probe())
    assert isinstance(error, RuntimeError), repr(error)
    assert "provider unreachable" in str(error)
    assert len(runs) == 1 and runs[0].status == "failed"
    assert "provider unreachable" in runs[0].detail
    assert runs[0].model_invoked is True
    # The model was spent: it counts toward the model-run cap.
    assert auto.model_runs == 1
    assert auto.next_run is not None


def test_agent_automation_no_answer_records_failed(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p17auto2.db")
    from backend import code_agent
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun
    from sqlalchemy import select

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        yield SimpleNamespace(kind="thought", content="working")
        yield SimpleNamespace(kind="done",
                              content="Reached max steps. Stopping.")

    monkeypatch.setattr(code_agent, "run_agent", fake_run_agent)

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            auto = Automation(
                id="auto-max", user_id=user_id, name="Max",
                trigger="daily", action="agent",
                config_json=json.dumps(
                    {"model": "mock::weak", "task": "summarise"}),
                enabled=True)
            db.add(auto)
            await db.commit()
            error = None
            try:
                await execute_automation(auto, db)
            except Exception as exc:  # noqa: BLE001 — asserted below
                error = exc
            runs = (await db.execute(select(AutomationRun).where(
                AutomationRun.automation_id == "auto-max"))
            ).scalars().all()
            return error, runs

    error, runs = _run(_probe())
    assert isinstance(error, RuntimeError), repr(error)
    assert len(runs) == 1 and runs[0].status == "failed"


def test_agent_automation_answer_after_recovered_error_still_completes(
        tmp_path, monkeypatch):
    """A malformed call the model recovered from is not a failure."""
    _db_client(tmp_path, monkeypatch, "p17auto3.db")
    from backend import code_agent
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun
    from sqlalchemy import select

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        yield SimpleNamespace(kind="error",
                              content="Tool call NOT executed: bad args")
        yield SimpleNamespace(kind="answer", content="All done.")

    monkeypatch.setattr(code_agent, "run_agent", fake_run_agent)

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            auto = Automation(
                id="auto-ok", user_id=user_id, name="Ok",
                trigger="daily", action="agent",
                config_json=json.dumps(
                    {"model": "mock::weak", "task": "summarise"}),
                enabled=True)
            db.add(auto)
            await db.commit()
            result = await execute_automation(auto, db)
            runs = (await db.execute(select(AutomationRun).where(
                AutomationRun.automation_id == "auto-ok"))
            ).scalars().all()
            return result, runs

    result, runs = _run(_probe())
    assert result["ok"] is True and result["status"] == "completed"
    assert len(runs) == 1 and runs[0].status == "completed"


def test_automation_bool_max_runs_is_not_a_cap_of_one(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p17bool.db")
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            auto = Automation(
                id="auto-bool", user_id=user_id, name="Bool",
                trigger="daily", action="chat",
                config_json=json.dumps(
                    {"message": "hi", "max_runs": True}),
                enabled=True, total_runs=3)
            db.add(auto)
            await db.commit()
            result = await execute_automation(auto, db)
            await db.refresh(auto)
            return result, auto.enabled

    result, enabled = _run(_probe())
    assert result["status"] == "completed"
    assert enabled is True


# ---------------------------------------------------------------------------
# Agent loop: empty reply is an honest error, never a fake "Done."
# ---------------------------------------------------------------------------

def test_empty_model_reply_is_error_not_done():
    for content in ("", "   \n\t "):
        steps = _run(_collect(_Scripted(_resp(content, []))))
        assert any(s.kind == "error" for s in steps), (content, steps)
        assert not any(s.kind == "answer" for s in steps), (content, steps)


# ---------------------------------------------------------------------------
# Agent loop: weak-provider tool-call shapes
# ---------------------------------------------------------------------------

def test_parse_tool_arguments_weak_shapes():
    from backend.code_agent import ToolArgumentsError, parse_tool_arguments

    assert parse_tool_arguments({"a": 1}) == {"a": 1}
    assert parse_tool_arguments('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_tool_arguments('```\n{"a": 1}\n```') == {"a": 1}
    assert parse_tool_arguments(json.dumps('{"a": 1}')) == {"a": 1}
    # Still strict where it matters: truncated / non-object / null.
    for bad in ('{"a": ', "[1, 2]", "null", "42", None, [1]):
        try:
            parse_tool_arguments(bad)
        except ToolArgumentsError:
            pass
        else:  # noqa: PERF203 — clarity over speed in a test
            raise AssertionError(f"accepted garbage arguments: {bad!r}")


def test_tool_call_wrapper_shapes_execute():
    """Top-level name/arguments and dict arguments run the tool."""
    responses = [
        {"id": "c1", "name": "calculate_arithmetic",
         "arguments": '{"expression": "1+1"}'},
        _call("c2", "calculate_arithmetic", {"expression": "2+2"}),
        {"id": "c3", "function_call": {
            "name": "calculate_arithmetic",
            "arguments": '{"expression": "3+3"}'}},
    ]
    for shape in responses:
        adapter = _Scripted(_resp("", [shape]))
        steps = _run(_collect(
            adapter, tool_names=["calculate_arithmetic"],
            max_iterations=1))
        results = [s for s in steps if s.kind == "tool_result"]
        assert results and "unavailable" not in results[0].content, (
            shape, steps)
        assert "error" not in results[0].content.lower(), (shape, steps)


def test_unhashable_tool_call_id_does_not_crash_loop():
    bad = _call(["not", "hashable"], "calculate_arithmetic",
                '{"expression": "1+1"}')
    steps = _run(_collect(
        _Scripted(_resp("", [bad])),
        tool_names=["calculate_arithmetic"], max_iterations=1))
    assert any(s.kind == "tool_result" for s in steps), steps


def test_plan_calls_garbage_never_raises():
    from backend.agent_runtime.loop_core import LoopCore

    core = LoopCore()
    for calls in (
            [{"id": "1", "name": "x", "args": "oops"}],
            [{"id": "1", "name": "x", "reads": 5}],
            [{"id": ["x"], "name": ["y"], "args": [1], "reads": "z"}],
            ["not-a-call", None, 42],
    ):
        groups = core.plan_calls(calls)
        assert sum(len(g) for g in groups) == len(calls), calls


def test_repeated_refused_and_malformed_calls_trip_loop_detection():
    refused = _Scripted(_resp("", [_call("c1", "no_such_tool_xyz", "{}")]))
    steps = _run(_collect(refused, tool_names=["calculate_arithmetic"],
                          max_iterations=8))
    assert any("kept repeating the same step" in s.content for s in steps), steps
    assert refused.calls <= 5, refused.calls

    malformed = _Scripted(_resp(
        "", [_call("c1", "calculate_arithmetic", '{"expression": ')]))
    steps = _run(_collect(malformed, tool_names=["calculate_arithmetic"],
                          max_iterations=8))
    assert any("kept repeating the same step" in s.content for s in steps), steps
    assert malformed.calls <= 5, malformed.calls


# ---------------------------------------------------------------------------
# Approval completeness: diary_write actually asks; drafts never auto-on
# ---------------------------------------------------------------------------

def test_diary_write_asks_for_approval_and_denial_blocks_it():
    from backend.code_agent import resolve_approval

    diary = []

    async def diary_writer(title, body):
        diary.append((title, body))
        return {"ok": True, "diary_entry_id": "d1"}

    class Adapter:
        def __init__(self):
            self.turn = 0

        async def complete_with_tools(self, _m, _msgs, _tools):
            self.turn += 1
            if self.turn == 1:
                return _resp("", [_call(
                    "c1", "diary_write",
                    '{"title": "Secret", "body": "x"}')])
            return _resp("Understood.", [])

    async def drive(approve):
        from backend.code_agent import run_agent

        steps = []
        async for step in run_agent(
                "note it", "mock::weak", None, user_id="u-p17",
                tool_names=["diary_write"], provider_adapter=Adapter(),
                diary_writer=diary_writer, max_tools_per_turn=0,
                approval_timeout=5):
            steps.append(step)
            if step.kind == "approval_needed":
                assert step.tool_name == "diary_write"
                assert resolve_approval(step.approval_id, approve,
                                        owner_id="u-p17")
        return steps

    steps = _run(drive(approve=False))
    assert any(s.kind == "approval_needed" for s in steps), steps
    assert diary == [], "denied diary_write must not write"

    steps = _run(drive(approve=True))
    assert any(s.kind == "approval_needed" for s in steps), steps
    assert diary == [("Secret", "x")]


def test_create_automation_never_auto_activates(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p17draft.db")
    from backend.auth import tool_owner_id
    from backend.database import AsyncSessionLocal
    from backend.tools import feature_tools as ft

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
        token = tool_owner_id.set(user_id)
        try:
            return await ft.create_automation_handler(
                name="Morning", trigger="daily@08:00", action="chat",
                task="Summarise", enabled=True)
        finally:
            tool_owner_id.reset(token)

    result = _run(_probe())
    assert result["ok"] is True, result
    assert result["automation"]["enabled"] is False, result
    assert "draft" in result["note"].lower(), result


# ---------------------------------------------------------------------------
# Corrupt checkpoint history: partial-rerun plan degrades, never crashes
# ---------------------------------------------------------------------------

def test_plan_partial_rerun_corrupt_history_reruns():
    from backend.workflows import plan_partial_rerun

    definition = {"nodes": [
        {"id": "t", "type": "text", "config": {"template": "hi"}},
        {"id": "u", "type": "text", "config": {"template": "yo"}},
    ], "edges": [{"from": "t", "to": "u"}]}
    for corrupt in (["oops"], "oops", {"t": "oops", "u": 42},
                    {"t": None}):
        plan = plan_partial_rerun(definition, corrupt)
        assert plan["reuse"] == [], (corrupt, plan)
        assert set(plan["rerun"]) == {"t", "u"}, (corrupt, plan)


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
