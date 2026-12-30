"""P20-AUTO-AGENT: automation + agent reliability hunt (unseen states).

Failing-first findings pinned here:
- cron ``*/1``/``*/2`` day fields counted as restricted, so the
  dom/dow OR rule fired on days the schedule never named; huge or
  non-ASCII cron digits and unhashable trigger/action shapes crashed
  validation instead of being refused;
- a check threshold of NaN/infinity validated fine and then never
  (or always) fired; an observed ``nan``/``1e999`` value compared
  silently instead of failing the check honestly; a ``contains``
  threshold of 0 was refused as empty text;
- a handler result ``{"ok": True, "error": None}`` counted as a
  failure, and a non-string ``error`` value crashed result building;
- same-file mutation locks keyed by the raw path spelling, so
  ``a.txt`` / ``./a.txt`` / ``sub/../a.txt`` wrote in parallel;
- planned tool calls in weak-model shapes (reads as one string,
  arguments as a JSON string, a bare string entry) crashed with
  AttributeError/TypeError instead of running or refusing plainly;
- the workflow code expression evaluated both sides of ``and``/``or``
  (no short-circuit, wrong value), ``%`` string formatting could
  allocate unbounded padding, and ordinary failures (division by
  zero, missing key) escaped as raw exceptions, not WorkflowError;
- the deferred-approval tray approved on any truthy value (the
  string ``"false"`` approved a risky call) and its args preview
  carried secret-looking values in plain text;
- a chat automation whose message was not text delivered the Python
  repr of a dict as a chat recorded "completed";
- ``create_automation`` handler crashed on non-string name/task
  shapes instead of returning an error the model can correct.
Email still has NO send tool; AI-drafted automations still never
auto-activate (neighbour suites pin both).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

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


async def _seed_user(db, user_id="user-p20"):
    from backend.models import User

    db.add(User(id=user_id, username=f"{user_id}_name",
                password_salt="00", password_hash="x"))
    await db.commit()
    return user_id


# ---------------------------------------------------------------- cron

def test_cron_star_step_day_fields_are_not_restricted():
    from backend.automations import parse_schedule

    monday_noon = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    assert monday_noon.strftime("%A") == "Monday"
    # */1 dom + Monday dow = Mondays only (was: every day, via OR).
    assert parse_schedule("0 0 */1 * 1", monday_noon) == datetime(
        2026, 12, 21, tzinfo=UTC)
    # */2 dom (odd days) + Monday dow = Mondays that are odd days:
    # after Mon Dec 21, the Mondays are Dec 28 / Jan 4 (even days),
    # then Mon Jan 11 (odd).
    after = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    assert parse_schedule("0 0 */2 * 1", after) == datetime(
        2027, 1, 11, tzinfo=UTC)
    # Genuinely restricted dom + dow keeps standard OR semantics.
    assert parse_schedule("0 0 15 * 1", monday_noon) == datetime(
        2026, 12, 15, tzinfo=UTC)


def test_cron_validation_refuses_garbage_without_crashing():
    from backend.automations import parse_schedule, validate_automation

    assert validate_automation("0 0 " + "9" * 5000 + " * *", "chat")
    assert validate_automation("² * * * *", "chat")
    assert validate_automation("*/" + "9" * 5000 + " * * * *", "chat")
    assert validate_automation("daily", ["chat"])
    assert validate_automation(["daily"], "chat")
    assert validate_automation(None, None)
    assert parse_schedule("0 0 " + "9" * 5000 + " * *") is None
    # Surrounding whitespace from a weak model still schedules.
    assert validate_automation(" hourly ", "chat") is None
    now = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
    assert parse_schedule(" hourly ", now) == datetime(
        2026, 12, 14, 13, 0, tzinfo=UTC)


# ------------------------------------------------------------- checks

def test_check_threshold_must_be_finite_and_zero_text_works():
    from backend.automations import _condition, validate_check_config

    for bad in (float("nan"), float("inf"), float("-inf")):
        cfg = {"check": {"kind": "internal", "source": "tasks",
                         "compare": "gt", "threshold": bad}}
        assert validate_check_config(cfg), bad
    cfg = {"check": {"kind": "internal", "source": "tasks",
                     "compare": "contains", "threshold": 0}}
    assert validate_check_config(cfg) is None
    assert _condition({"compare": "contains", "threshold": 0},
                      "count: 0 left") is True
    assert _condition({"compare": "contains", "threshold": 0},
                      "count: 5 left") is False


def test_check_non_finite_observed_value_fails_honestly():
    from backend.automations import _condition

    for observed in ("nan", "inf", "1e999", "-inf"):
        with pytest.raises(RuntimeError):
            _condition({"compare": "gt", "threshold": 5}, observed)
    with pytest.raises(RuntimeError):
        _condition({"compare": "gt", "threshold": float("nan")}, "7")
    with pytest.raises(RuntimeError):
        _condition({"compare": "gt"}, "7")
    assert _condition({"compare": "gt", "threshold": 5}, "7") is True


# ------------------------------------------------------------ executor

def _executor_with(handlers):
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolDefinition, ToolRegistry

    reg = ToolRegistry()
    for name, handler in handlers.items():
        reg.register(ToolDefinition(
            name=name, description="x",
            parameters={"type": "object", "properties": {}},
            handler=handler, read_only=True))
    return ToolExecutor(tool_registry=reg, hooks=None)


def test_handler_error_none_is_success_and_error_value_stringified():
    from backend.tools.schemas import ToolCall

    executor = _executor_with({
        "make_thing": lambda: {"ok": True, "error": None, "id": 1},
        "make_blank": lambda: {"ok": True, "error": "", "id": 2},
        "make_err": lambda: {"error": {"code": 7, "why": "nope"}},
        "make_false": lambda: {"ok": False},
    })
    ok = _run(executor.execute(ToolCall(id="1", name="make_thing",
                                        arguments={})))
    assert ok.is_error is False and ok.error is None
    blank = _run(executor.execute(ToolCall(id="2", name="make_blank",
                                           arguments={})))
    assert blank.is_error is False
    err = _run(executor.execute(ToolCall(id="3", name="make_err",
                                         arguments={})))
    assert err.is_error is True
    assert isinstance(err.error, str) and "That tool hit a problem" in err.error
    false = _run(executor.execute(ToolCall(id="4", name="make_false",
                                           arguments={})))
    assert false.is_error is True


def test_mutation_lock_is_per_resolved_file(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.tools.executor import ToolExecutor

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    executor = ToolExecutor.__new__(ToolExecutor)
    executor._mutation_locks = {}
    locks = [executor._mutation_lock("write_file", {"path": spelling})[1]
             for spelling in ("a.txt", "./a.txt", "sub/../a.txt",
                              str(tmp_path / "a.txt"))]
    assert len({id(lock) for lock in locks}) == 1
    other = executor._mutation_lock("write_file", {"path": "b.txt"})[1]
    assert other is not locks[0]
    assert executor._mutation_lock("read_file", {"path": "a.txt"}) is None


def test_planned_calls_weak_shapes_run_or_refuse_plainly():
    executor = _executor_with({"echo": lambda **kw: {"ok": True, **kw}})
    # reads as a single string, arguments as a JSON string.
    results = _run(executor.execute_planned([
        {"id": "a", "name": "echo", "arguments": '{"n": 1}'},
        {"id": "b", "name": "echo", "args": {"n": 2}, "reads": "a"},
    ]))
    assert [r.is_error for r in results] == [False, False]
    assert results[0].data["n"] == 1
    # Malformed entries refuse with ValueError, never AttributeError.
    for bad in (["echo"],
                [{"id": "a", "name": "echo", "arguments": "not json"}],
                [{"id": "a", "name": "echo", "arguments": [1, 2]}],
                [{"id": "a", "name": "echo", "reads": 5}]):
        with pytest.raises(ValueError):
            _run(executor.execute_planned(bad))


# ------------------------------------------------------- code expression

def test_code_expression_short_circuits_and_wraps_failures():
    from backend.workflows import WorkflowError, eval_code_expression

    assert eval_code_expression("False and missing", {}) is False
    assert eval_code_expression("True or missing", {}) is True
    assert eval_code_expression("x and y", {"x": 2, "y": 3}) == 3
    assert eval_code_expression("x or y", {"x": 0, "y": "fallback"}) \
        == "fallback"
    for bad in ("1/0", "1%0", "x['a']", "{[1]: 2}", "int(x)",
                "'%10000000d' % 1", "'%-10000000s' % 'a'",
                "'%.10000000f' % 1.5", "'%*d' % (10000000, 1)"):
        with pytest.raises(WorkflowError):
            eval_code_expression(bad, {"x": {}} if "x" in bad else
                                 {"x": "9" * 5000})
    assert eval_code_expression("'%5d' % 3", {}) == "    3"
    assert eval_code_expression("10 % 3", {}) == 1


def test_coerce_scalar_never_invents_non_finite_numbers():
    from backend.workflows import _coerce_scalar

    assert _coerce_scalar("nan") == "nan"
    assert _coerce_scalar("inf") == "inf"
    assert _coerce_scalar("1e999") == "1e999"
    assert _coerce_scalar("9" * 5000) == "9" * 5000
    assert _coerce_scalar("7") == 7
    assert _coerce_scalar("2.5") == 2.5


# ------------------------------------------------------------- approval

def test_deferred_approval_needs_a_real_bool_and_redacts_preview():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    channel = AsyncApprovalChannel()
    item = channel.defer("run-1", "delete_note", {
        "note_id": "n1", "password": "hunter2",
        "nested": {"api_key": "sk-live-123"}, "auth_token": "tok-9"})
    assert "hunter2" not in item.args_preview
    assert "sk-live-123" not in item.args_preview
    assert "tok-9" not in item.args_preview
    assert "n1" in item.args_preview
    for not_bool in ("false", "true", 1, 0, None):
        result = channel.decide(item.id, not_bool)
        assert result["ok"] is False, not_bool
        assert channel.get(item.id).status == "pending"
    assert channel.decide(item.id, False)["ok"] is True
    assert channel.get(item.id).status == "denied"


# ----------------------------------------------------------- automations

def test_chat_automation_non_text_message_fails_not_delivers_repr(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p20chat.db")
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, Message
    from sqlalchemy import select

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            auto = Automation(
                id="auto-p20", user_id=user_id, name="Broken draft",
                trigger="daily", action="chat",
                config_json=json.dumps(
                    {"message": {"text": "hello"}, "task": 42}),
                enabled=True)
            db.add(auto)
            await db.commit()
            with pytest.raises(RuntimeError):
                await execute_automation(auto, db)
            messages = (await db.execute(select(Message))).scalars().all()
            return messages

    assert _run(_probe()) == []


def test_create_automation_handler_refuses_non_text_shapes():
    from backend.auth import tool_owner_id
    from backend.tools import feature_tools as ft

    token = tool_owner_id.set("user-p20")
    try:
        for kwargs in ({"name": 42, "trigger": "daily", "task": "hi"},
                       {"name": "x", "trigger": ["daily"], "task": "hi"},
                       {"name": "x", "trigger": "daily", "task": {"t": 1}},
                       {"name": "x", "trigger": "daily", "task": "hi",
                        "action": ["chat"]}):
            result = _run(ft.create_automation_handler(**kwargs))
            assert result.get("error"), kwargs
    finally:
        tool_owner_id.reset(token)


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
