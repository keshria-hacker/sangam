"""P18-AUTO-AGENT: automation + agent reliability hunt.

Failing-first findings pinned here:
- stored deny_always (and stored ask) for the allow-tier intercepted
  wait_timer / ask_user bypassed the policy gate entirely (P17
  leftover);
- huge / deeply-nested tool arguments had no size or depth cap —
  deep JSON crashed the loop with RecursionError, huge arguments
  flowed into handlers, journals and approval rows (P17 leftover);
- a truncated (finish_reason="length") or filtered final answer was
  accepted as a complete answer — fake success in automation
  history and chat;
- a weak model reusing one tool-call id for a different call hit
  the exactly-once journal and got the first call's result (or an
  "interrupted" refusal) instead of executing;
- an AI-drafted chat automation stored its text under "task" while
  execution reads "message", so it delivered an empty chat and
  recorded "completed";
- unchecking "Notify on change" still sent a completion
  notification for a changed check;
- the normal approval gate was owned by the request contextvar, not
  the run's user, so background/automation approvals could never be
  resolved by their owner and always timed out;
- undo descriptors were offered for ok=False results;
- weak shapes: wait_timer seconds=true waited 1s, ask_user options
  given as a string became one option per character.
Email still has NO send tool.
"""
from __future__ import annotations

import asyncio
import hashlib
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


async def _seed_user(db, user_id="user-p18"):
    from backend.models import User

    db.add(User(id=user_id, username=f"{user_id}_name",
                password_salt="00", password_hash="x"))
    await db.commit()
    return user_id


def _resp(content, calls, finish=None):
    return SimpleNamespace(
        choices=[SimpleNamespace(
            message=SimpleNamespace(content=content, tool_calls=calls),
            finish_reason=finish or ("tool_calls" if calls else "stop"))],
        usage=None)


def _call(cid, name, arguments):
    return SimpleNamespace(
        id=cid, function=SimpleNamespace(name=name, arguments=arguments))


class _Sequence:
    """Adapter replaying scripted responses in order."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    async def complete_with_tools(self, _model_id, _messages, _tools):
        self.calls += 1
        if len(self.responses) > 1:
            return self.responses.pop(0)
        return self.responses[0]


async def _collect(adapter, db=None, **kwargs):
    from backend.code_agent import run_agent

    kwargs.setdefault("max_tools_per_turn", 0)
    steps = []
    async for step in run_agent("hi", "mock::weak", db, user_id="user-p18",
                                provider_adapter=adapter, **kwargs):
        steps.append(step)
    return steps


# ---------------------------------------------------------------------------
# P17 leftover: stored choices reach intercepted wait_timer / ask_user
# ---------------------------------------------------------------------------

def test_stored_deny_blocks_wait_and_ask(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p18deny.db")
    from backend.database import AsyncSessionLocal
    from backend.models import ToolPermission

    async def _probe():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(ToolPermission(id="tp-wait", user_id="user-p18",
                                  tool="wait_timer", choice="deny_always"))
            db.add(ToolPermission(id="tp-ask", user_id="user-p18",
                                  tool="ask_user", choice="deny_always"))
            await db.commit()
            wait_steps = await _collect(_Sequence([
                _resp("", [_call("c1", "wait_timer", '{"seconds": 1}')]),
                _resp("ok", []),
            ]), db=db, tool_names=["wait_timer"])
            ask_steps = await _collect(_Sequence([
                _resp("", [_call("c1", "ask_user",
                                 '{"question": "Which?"}')]),
                _resp("ok", []),
            ]), db=db, tool_names=["ask_user"], approval_timeout=5)
            return wait_steps, ask_steps

    wait_steps, ask_steps = _run(_probe())
    assert not any("waited_seconds" in s.content for s in wait_steps), \
        wait_steps
    assert any("denied by your saved permission" in s.content
               for s in wait_steps), wait_steps
    assert not any(s.kind == "approval_needed" for s in ask_steps), \
        ask_steps
    assert any("denied by your saved permission" in s.content
               for s in ask_steps), ask_steps


def test_stored_ask_gates_wait_timer(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p18ask.db")
    from backend.code_agent import resolve_approval, run_agent
    from backend.database import AsyncSessionLocal
    from backend.models import ToolPermission

    async def _probe():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            db.add(ToolPermission(id="tp-wait-ask", user_id="user-p18",
                                  tool="wait_timer", choice="ask"))
            await db.commit()
            steps = []
            adapter = _Sequence([
                _resp("", [_call("c1", "wait_timer", '{"seconds": 1}')]),
                _resp("ok", []),
            ])
            async for step in run_agent(
                    "hi", "mock::weak", db, user_id="user-p18",
                    tool_names=["wait_timer"], provider_adapter=adapter,
                    max_tools_per_turn=0, approval_timeout=5):
                steps.append(step)
                if step.kind == "approval_needed":
                    assert resolve_approval(step.approval_id, False,
                                            owner_id="user-p18")
            return steps

    steps = _run(_probe())
    assert any(s.kind == "approval_needed" for s in steps), steps
    assert not any("waited_seconds" in s.content for s in steps), steps


# ---------------------------------------------------------------------------
# P17 leftover: huge / deep tool arguments are capped, never crash
# ---------------------------------------------------------------------------

def test_huge_and_deep_tool_arguments_refused():
    from backend.code_agent import ToolArgumentsError, parse_tool_arguments

    huge = json.dumps({"content": "x" * (2 * 1024 * 1024)})
    deep = '{"a":' * 5000 + "1" + "}" * 5000
    nested: dict = {}
    cursor = nested
    for _ in range(500):
        cursor["a"] = {}
        cursor = cursor["a"]
    for bad in (huge, deep, {"content": "x" * (2 * 1024 * 1024)}, nested):
        try:
            parse_tool_arguments(bad)
        except ToolArgumentsError:
            pass
        else:
            raise AssertionError("accepted oversized/deep arguments")
    # Ordinary large-but-legitimate arguments still parse.
    assert parse_tool_arguments(
        {"content": "x" * 100_000})["content"] == "x" * 100_000


def test_executor_refuses_huge_arguments_without_running_handler():
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolRegistry
    from backend.tools.schemas import ToolCall, ToolDefinition

    ran = []

    async def handler(content=""):
        ran.append(content)
        return {"ok": True}

    registry = ToolRegistry()
    registry.register(ToolDefinition(
        name="big_tool", description="t",
        parameters={"type": "object",
                    "properties": {"content": {"type": "string"}}},
        handler=handler, read_only=False))
    executor = ToolExecutor(registry, retry_backoff_base=0)
    result = _run(executor.execute(ToolCall(
        id="c1", name="big_tool",
        arguments={"content": "x" * (2 * 1024 * 1024)})))
    assert result.is_error, result
    assert ran == [], "huge arguments must never reach the handler"


# ---------------------------------------------------------------------------
# Truncated / filtered final answers are not complete answers
# ---------------------------------------------------------------------------

def test_truncated_or_filtered_answer_is_error_not_answer():
    for finish in ("length", "content_filter"):
        steps = _run(_collect(_Sequence([
            _resp("Here is the first half of the ans", [],
                  finish=finish)])))
        assert any(s.kind == "error" for s in steps), (finish, steps)
        assert not any(s.kind == "answer" for s in steps), (finish, steps)


# ---------------------------------------------------------------------------
# Journal: a reused tool-call id for a different call still executes
# ---------------------------------------------------------------------------

def test_journal_reused_id_different_call_claims_separately(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p18journal.db")
    from backend.database import AsyncSessionLocal
    from backend.run_guardrails import journal_claim, journal_complete

    async def _probe():
        async with AsyncSessionLocal() as db:
            first = await journal_claim(
                db, key="run-1:c1", run_id="run-1", user_id="user-p18",
                tool="calculate_arithmetic", args={"expression": "1+1"})
            assert first["first"] is True
            await journal_complete(
                db, key=first.get("key", "run-1:c1"), status="completed",
                result={"result": 2})
            # Same id, different call: a new intent, not a replay.
            second = await journal_claim(
                db, key="run-1:c1", run_id="run-1", user_id="user-p18",
                tool="calculate_arithmetic", args={"expression": "2+2"})
            # Same id + same call again: a genuine replay.
            replay = await journal_claim(
                db, key="run-1:c1", run_id="run-1", user_id="user-p18",
                tool="calculate_arithmetic", args={"expression": "1+1"})
            return second, replay

    second, replay = _run(_probe())
    assert second["first"] is True, second
    assert second.get("key") not in (None, "run-1:c1"), second
    assert replay["first"] is False, replay
    assert json.loads(replay["result_json"]) == {"result": 2}


def test_loop_reused_call_id_executes_second_call(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p18loop.db")
    from backend.database import AsyncSessionLocal

    async def _probe():
        async with AsyncSessionLocal() as db:
            await _seed_user(db)
            return await _collect(_Sequence([
                _resp("", [_call("c1", "calculate_arithmetic",
                                 '{"expression": "1+1"}')]),
                _resp("", [_call("c1", "calculate_arithmetic",
                                 '{"expression": "2+2"}')]),
                _resp("done", []),
            ]), db=db, tool_names=["calculate_arithmetic"],
                run_id="run-p18")

    steps = _run(_probe())
    results = [s.content for s in steps if s.kind == "tool_result"]
    assert len(results) == 2, steps
    assert "4" in results[1], results
    assert "interrupted" not in results[1], results


# ---------------------------------------------------------------------------
# AI-drafted chat automation delivers its text, not an empty chat
# ---------------------------------------------------------------------------

def test_agent_chat_automation_delivers_its_message(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p18chat.db")
    from backend.auth import tool_owner_id
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, Chat, Message
    from backend.tools import feature_tools as ft
    from sqlalchemy import select

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
        token = tool_owner_id.set(user_id)
        try:
            created = await ft.create_automation_handler(
                name="Morning", trigger="daily@08:00", action="chat",
                task="Drink water and stretch.")
        finally:
            tool_owner_id.reset(token)
        assert created["ok"] is True, created
        async with AsyncSessionLocal() as db:
            auto = await db.get(
                Automation, created["automation"]["id"])
            result = await execute_automation(auto, db)
            messages = (await db.execute(select(Message))).scalars().all()
            chats = (await db.execute(select(Chat))).scalars().all()
            return result, chats, messages

    result, chats, messages = _run(_probe())
    assert result["status"] == "completed", result
    assert len(chats) == 1 and len(messages) == 1
    assert messages[0].content == "Drink water and stretch."


def test_legacy_task_only_chat_automation_still_delivers(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p18legacy.db")
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, Message
    from sqlalchemy import select

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            auto = Automation(
                id="auto-legacy", user_id=user_id, name="Legacy",
                trigger="daily", action="chat",
                config_json=json.dumps({"task": "Old draft text"}),
                enabled=True)
            db.add(auto)
            await db.commit()
            result = await execute_automation(auto, db)
            messages = (await db.execute(select(Message))).scalars().all()
            return result, messages

    result, messages = _run(_probe())
    assert result["status"] == "completed", result
    assert [m.content for m in messages] == ["Old draft text"]


# ---------------------------------------------------------------------------
# "Notify on change" unchecked means no success notification on change
# ---------------------------------------------------------------------------

def test_notify_on_change_off_sends_no_notification(tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p18notify.db")
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun, Notification
    from sqlalchemy import select

    (tmp_path / "ws" / "watched.txt").write_text("new value", encoding="utf-8")

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            auto = Automation(
                id="auto-quiet", user_id=user_id, name="Quiet",
                trigger="daily", action="chat",
                config_json=json.dumps({
                    "message": "changed!",
                    "check": {"kind": "file", "path": "watched.txt",
                              "notify_on_change": False}}),
                check_state_json=json.dumps({
                    "hash": hashlib.sha256(b"old value").hexdigest(),
                    "excerpt": "old value", "condition": None}),
                enabled=True)
            db.add(auto)
            await db.commit()
            result = await execute_automation(auto, db)
            notes = (await db.execute(select(Notification))).scalars().all()
            runs = (await db.execute(select(AutomationRun))).scalars().all()
            return result, notes, runs

    result, notes, runs = _run(_probe())
    assert result["status"] == "changed", result
    assert len(runs) == 1 and runs[0].status == "changed"
    assert notes == [], [(n.kind, n.title) for n in notes]


# ---------------------------------------------------------------------------
# Approval gate belongs to the run's user, not the request context
# ---------------------------------------------------------------------------

def test_approval_gate_owned_by_run_user():
    from backend.code_agent import resolve_approval, run_agent

    async def _probe():
        steps = []
        adapter = _Sequence([
            _resp("", [_call("c1", "write_file",
                             '{"path": "x.txt", "content": "hi"}')]),
            _resp("Understood.", []),
        ])
        async for step in run_agent(
                "write it", "mock::weak", None, user_id="user-p18",
                tool_names=["write_file"], provider_adapter=adapter,
                max_tools_per_turn=0, approval_timeout=5):
            steps.append(step)
            if step.kind == "approval_needed":
                # No tool_owner_id contextvar is set here (background
                # run): the run's own user must still resolve it.
                assert resolve_approval(step.approval_id, False,
                                        owner_id="user-p18")
        return steps

    steps = _run(_probe())
    assert any(s.kind == "approval_needed" for s in steps), steps
    assert any("Denied by user" in s.content for s in steps), steps


# ---------------------------------------------------------------------------
# Undo truthfulness + weak intercepted shapes
# ---------------------------------------------------------------------------

def test_undo_not_offered_for_failed_result():
    from backend.tools.undo import undo_descriptor

    assert undo_descriptor(
        "create_note", {"ok": False, "note": {"id": "n1"}}) is None
    assert undo_descriptor("update_note", {"ok": False}) is None
    assert undo_descriptor(
        "create_note", {"ok": True, "note": {"id": "n1"}}) is not None


def test_wait_bool_seconds_and_ask_string_options():
    steps = _run(_collect(_Sequence([
        _resp("", [_call("c1", "wait_timer", '{"seconds": true}')]),
        _resp("ok", []),
    ]), tool_names=["wait_timer"]))
    assert not any("waited_seconds" in s.content for s in steps), steps
    assert any("seconds must be" in s.content for s in steps), steps

    from backend.code_agent import resolve_approval, run_agent

    async def _probe():
        steps = []
        adapter = _Sequence([
            _resp("", [_call("c1", "ask_user",
                             '{"question": "Pick?", "options": "Yes"}')]),
            _resp("ok", []),
        ])
        async for step in run_agent(
                "hi", "mock::weak", None, user_id="user-p18",
                tool_names=["ask_user"], provider_adapter=adapter,
                max_tools_per_turn=0, approval_timeout=5):
            steps.append(step)
            if step.kind == "approval_needed":
                # RAA seam: repair-then-validate wraps a single
                # value into the list (executor P10 semantics) —
                # ["Yes"], never one option per character.
                assert step.tool_args["options"] == ["Yes"], step.tool_args
                assert resolve_approval(step.approval_id, True,
                                        owner_id="user-p18",
                                        edited_instruction="Yes")
        return steps

    steps = _run(_probe())
    assert any(s.kind == "approval_needed" for s in steps), steps


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
