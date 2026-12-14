"""P21-AUTO-AGENT: automation + agent reliability hunt (unseen states).

Failing-first findings pinned here:
- a planned call that declares it reads a failed call's result still
  executed (a mutation ran blind on a result that never arrived), and
  ``independent_calls`` let unknown/cyclic/self dependencies proceed
  while a risky call waited for approval;
- the chat provider loop reassembled tool results by call id, so a
  weaker model reusing one id for two different calls got the second
  result twice and lost the first (the executor already handled
  duplicate ids by position, P19);
- the deferred-approval tray preview redacted only underscore
  spellings (``api_key``) — ``x-api-key``/``auth``/``cookie`` values
  and secrets inside command/URL strings rode in plain text — and a
  non-text decision reason crashed AFTER the decision was applied;
- a durable approval row could be re-transitioned: the waking run
  overwrote the decide endpoint's approved+edit record, and two
  concurrent decisions could flip each other instead of applying
  exactly once; the live gate also approved on a truthy ``"false"``;
- the same automation could execute twice at once (run-now racing
  the scheduler / a trigger), duplicating its side effect and
  racing its check state and run counters;
- weaker-model repair invented NaN/infinity numbers from
  ``"nan"``/``"1e999"`` text, and an undo descriptor offered a
  delete path built from a non-id result value (dict/bool).
Email still has NO send tool; AI-drafted automations still never
auto-activate (neighbour suites pin both).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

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


async def _seed_user(db, user_id="user-p21"):
    from backend.models import User

    db.add(User(id=user_id, username=f"{user_id}_name",
                password_salt="00", password_hash="x"))
    await db.commit()
    return user_id


# ------------------------------------------------------- planned calls

def _executor_with(handlers):
    from backend.tools.executor import ToolExecutor
    from backend.tools.registry import ToolDefinition, ToolRegistry

    reg = ToolRegistry()
    for name, handler in handlers.items():
        reg.register(ToolDefinition(
            name=name, description="x",
            parameters={"type": "object", "properties": {}},
            handler=handler, read_only=True))
    return ToolExecutor(tool_registry=reg, hooks=None,
                        retry_backoff_base=0)


def test_planned_dependent_does_not_run_after_dependency_fails():
    ran = []
    executor = _executor_with({
        "fail_read": lambda: {"error": "boom"},
        "write_thing": lambda: ran.append("write") or {"ok": True},
        "other_read": lambda: ran.append("other") or {"ok": True},
    })
    results = _run(executor.execute_planned([
        {"id": "a", "name": "fail_read", "arguments": {}},
        {"id": "b", "name": "write_thing", "arguments": {},
         "reads": ["a"]},
        {"id": "c", "name": "write_thing", "arguments": {},
         "reads": ["b"]},
        {"id": "d", "name": "other_read", "arguments": {}},
    ]))
    # The dependent mutation and its own dependent never ran; the
    # independent sibling still did.
    assert ran == ["other"], ran
    assert [r.is_error for r in results] == [True, True, True, False]
    assert "not run" in results[1].content
    assert "a" in results[1].content
    assert "not run" in results[2].content
    # A dependent of a SUCCEEDED call still runs (no over-blocking).
    ok_executor = _executor_with({
        "good_read": lambda: {"ok": True, "value": 1},
        "write_thing": lambda: ran.append("write") or {"ok": True},
    })
    results = _run(ok_executor.execute_planned([
        {"id": "a", "name": "good_read", "arguments": {}},
        {"id": "b", "name": "write_thing", "arguments": {},
         "reads": ["a"]},
    ]))
    assert ran == ["other", "write"]
    assert [r.is_error for r in results] == [False, False]


def test_independent_calls_block_unknown_cyclic_and_self_deps():
    from backend.agent_runtime.loop import independent_calls

    calls = [
        {"id": "free", "name": "x"},
        {"id": "unknown", "name": "x", "reads": ["ghost"]},
        {"id": "cyc_a", "name": "x", "reads": ["cyc_b"]},
        {"id": "cyc_b", "name": "x", "reads": ["cyc_a"]},
        {"id": "selfish", "name": "x", "reads": ["selfish"]},
        {"id": "after_unknown", "name": "x", "reads": ["unknown"]},
    ]
    free = [c.id for c in independent_calls(calls, set())]
    assert free == ["free"], free
    # The documented shape still works: blocked + its dependents wait,
    # unrelated calls proceed.
    calls = [{"id": "a", "name": "x"},
             {"id": "b", "name": "x", "reads": ["a"]},
             {"id": "c", "name": "x"}]
    assert [c.id for c in independent_calls(calls, {"a"})] == ["c"]


def test_provider_duplicate_call_ids_keep_both_results():
    import backend.providers as providers_module
    from backend.capability_orchestration import CapabilityDecision
    from backend.providers.base import ModelInfo, ProviderStreamChunk
    from backend.providers.registry import registry as provider_registry
    from backend.response_events import (
        FinishReason,
        ModelCapabilities,
        ResponseEventType,
    )
    from backend.tools.registry import registry
    from backend.tools.schemas import ToolDefinition

    def _tool(name, marker):
        return ToolDefinition(
            name=name, description="x",
            parameters={"type": "object", "properties": {}},
            handler=lambda marker=marker: {"ok": True, "marker": marker},
            read_only=True)

    tools = [_tool("p21_first", "FIRST-RESULT"),
             _tool("p21_second", "SECOND-RESULT")]
    for tool in tools:
        registry.register(tool)

    class FakeProvider:
        def __init__(self, config=None, api_key=None):
            self.config = config
            self._api_key = api_key

        @property
        def api_key(self):
            return self._api_key

        async def stream_completion(self, *args, **kwargs):
            async for chunk in fake_stream(*args, **kwargs):
                yield chunk

    rounds = {"n": 0}

    async def fake_stream(*args, **kwargs):
        rounds["n"] += 1
        if rounds["n"] == 1:
            # A weaker model reuses one call id for two different calls.
            yield ProviderStreamChunk(
                tool_calls=[
                    {"id": "dup", "function": {
                        "name": "p21_first", "arguments": "{}"}},
                    {"id": "dup", "function": {
                        "name": "p21_second", "arguments": "{}"}},
                ],
                finish_reason=FinishReason.TOOL, terminal=True)
        else:
            yield ProviderStreamChunk(
                text="done", finish_reason=FinishReason.STOP,
                terminal=True)

    model = ModelInfo(
        "openrouter::openrouter/model", "Fixture", "openrouter",
        "OpenRouter", capabilities=ModelCapabilities(tools=True))
    original_get = provider_registry.get_provider_class
    try:
        provider_registry.get_provider_class = lambda _pid: FakeProvider
        decision = CapabilityDecision(
            capability_required="tool", tool_requirement="required",
            action_mode="execute", confidence="high",
            filtered_tools=list(tools), reasoning="fixture")
        with (patch.object(providers_module, "resolve_api_key",
                           return_value="test-key"),
              patch.object(providers_module, "list_models",
                           return_value=[]),
              patch.object(providers_module, "get_catalog_model",
                           return_value=model),
              patch("backend.response_intelligence.capability_decide",
                    return_value=decision)):
            async def _collect():
                events = []
                async for event in providers_module.stream_response_events(
                        "openrouter::openrouter/model",
                        [{"role": "user", "content": "run both"}],
                        MagicMock()):
                    events.append(event)
                return events

            events = _run(_collect())
    finally:
        provider_registry.get_provider_class = original_get
        for tool in tools:
            registry.unregister(tool.name)
    results = [e for e in events
               if e.type == ResponseEventType.TOOL_RESULT]
    assert len(results) == 2, [e.content for e in results]
    assert "FIRST-RESULT" in results[0].content, results[0].content
    assert "SECOND-RESULT" in results[1].content, results[1].content


# ------------------------------------------------------------- approval

def test_tray_preview_redacts_secret_spellings_and_in_string():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    channel = AsyncApprovalChannel()
    item = channel.defer("run-1", "run_bash", {
        "x-api-key": "VAL-hyphen",
        "auth": "VAL-auth",
        "cookie": "VAL-cookie",
        "session_id": "VAL-session",
        "headers": {"X-Api-Key": "VAL-nested"},
        "command": "curl --token=VAL-cmd --password VAL-pw",
        "url": "https://x.test/hook?api_key=VAL-url&ok=1",
        "path": "notes/today.md",
    })
    for secret in ("VAL-hyphen", "VAL-auth", "VAL-cookie",
                   "VAL-session", "VAL-nested", "VAL-cmd", "VAL-pw",
                   "VAL-url"):
        assert secret not in item.args_preview, item.args_preview
    # Ordinary values stay readable so the user can judge the call.
    assert "notes/today.md" in item.args_preview
    # A non-text reason is refused BEFORE any decision is applied:
    # the call stays pending and a valid decision still lands.
    refused = channel.decide(item.id, True, reason=123)
    assert refused["ok"] is False
    assert channel.get(item.id).status == "pending"
    decided = channel.decide(item.id, False, reason="too risky")
    assert decided["ok"] is True
    assert channel.get(item.id).status == "denied"


def test_durable_approval_transition_applies_exactly_once(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p21approval.db")
    from backend import hooks
    from backend.code_agent import (
        create_approval_gate,
        resolve_approval,
    )
    from backend.database import AsyncSessionLocal

    async def _probe():
        async with AsyncSessionLocal() as db:
            assert await hooks.record_approval_row(
                db, "appr-p21", "write_file", {"path": "a.txt"})
            # The decide endpoint records approved + the edit marker…
            assert await hooks.transition_approval_row(
                db, "appr-p21", "approved",
                "edited-instruction: use the other file")
            # …and the waking run's repeat transition must not
            # overwrite that record (or flip it to denied/timeout).
            assert not await hooks.transition_approval_row(
                db, "appr-p21", "approved")
            assert not await hooks.transition_approval_row(
                db, "appr-p21", "denied", "late flip")
            row = await db.get(hooks.AgentApproval, "appr-p21")
            await db.refresh(row)
            return row.status, row.reason

    status, reason = _run(_probe())
    assert status == "approved"
    assert reason == "edited-instruction: use the other file"
    # The live gate refuses a non-boolean decision and stays pending.
    gate = create_approval_gate("appr-p21-live", owner_id="user-p21")
    assert resolve_approval("appr-p21-live", "false",
                            owner_id="user-p21") is False
    assert gate["decision"] is None
    assert resolve_approval("appr-p21-live", False,
                            owner_id="user-p21") is True
    assert gate["decision"] is False


# ----------------------------------------------------------- automation

def test_same_automation_cannot_execute_twice_at_once(
        tmp_path, monkeypatch):
    _db_client(tmp_path, monkeypatch, "p21overlap.db")
    from backend import code_agent
    from backend.automations import execute_automation
    from backend.database import AsyncSessionLocal
    from backend.models import Automation, AutomationRun
    from sqlalchemy import select

    started = asyncio.Event()
    release = asyncio.Event()
    calls = {"n": 0}

    async def fake_run_agent(task, model_id, db, user_id=None,
                             max_iterations=5):
        calls["n"] += 1
        started.set()
        await release.wait()
        yield code_agent.AgentStep(kind="answer", content="done")

    monkeypatch.setattr(code_agent, "run_agent", fake_run_agent)

    async def _probe():
        async with AsyncSessionLocal() as db:
            user_id = await _seed_user(db)
            auto = Automation(
                id="auto-overlap", user_id=user_id, name="Overlap",
                trigger="daily", action="agent",
                config_json=json.dumps(
                    {"task": "do it", "model": "mock::weak"}),
                enabled=True)
            db.add(auto)
            await db.commit()
        async with AsyncSessionLocal() as db1, \
                AsyncSessionLocal() as db2:
            auto1 = await db1.get(Automation, "auto-overlap")
            first = asyncio.create_task(execute_automation(auto1, db1))
            await asyncio.wait_for(started.wait(), timeout=10)
            # A second run (run-now racing the scheduler) is refused
            # honestly instead of duplicating the side effect.
            auto2 = await db2.get(Automation, "auto-overlap")
            second_task = asyncio.create_task(
                execute_automation(auto2, db2))
            try:
                second = await asyncio.wait_for(
                    asyncio.shield(second_task), timeout=5)
            except TimeoutError:
                # Pre-fix shape: the duplicate run is executing too
                # (blocked in the fake agent). Release both and let
                # the assertions below name the duplication.
                second = None
            release.set()
            first_result = await asyncio.wait_for(first, timeout=10)
            if second is None:
                second = await asyncio.wait_for(second_task, timeout=10)
            runs = (await db1.execute(
                select(AutomationRun))).scalars().all()
            return first_result, second, runs

    first_result, second, runs = _run(_probe())
    assert first_result["ok"] is True, first_result
    assert second["ok"] is False, second
    assert second["status"] == "already_running", second
    assert calls["n"] == 1
    assert len(runs) == 1, [(r.status, r.detail) for r in runs]
    # After the first run finishes, the automation runs again.
    async def _again():
        async with AsyncSessionLocal() as db:
            auto = await db.get(Automation, "auto-overlap")
            return await execute_automation(auto, db)

    assert _run(_again())["ok"] is True
    assert calls["n"] == 2


# ------------------------------------------------- repair + undo honesty

def test_repair_never_invents_non_finite_numbers():
    from backend.tools.schemas import repair_tool_arguments

    params = {"type": "object", "properties": {
        "ratio": {"type": "number"}, "count": {"type": "integer"}},
        "required": []}
    for bad in ("nan", "inf", "-inf", "1e999"):
        repaired, _notes = repair_tool_arguments(params, {"ratio": bad})
        # Left as the original text for validation to reject honestly,
        # never coerced into a NaN/infinity float.
        assert repaired["ratio"] == bad, (bad, repaired)
    repaired, notes = repair_tool_arguments(params, {"ratio": "2.5"})
    assert repaired["ratio"] == 2.5 and notes


def test_undo_descriptor_needs_a_real_id():
    from backend.tools.undo import undo_descriptor

    good = undo_descriptor("create_note", {"note": {"id": "n-1"}})
    assert good["kind"] == "delete" and good["path"] == "/quick-notes/n-1"
    for bad_id in ({"id": 1}, ["n-1"], True, "", None):
        descriptor = undo_descriptor(
            "create_note", {"note": {"id": bad_id}})
        assert descriptor["kind"] == "none", (bad_id, descriptor)


def test_no_email_send_tool_still():
    from backend.tools.registry import registry

    names = registry.list_all()
    assert not any("send" in name and "mail" in name for name in names)
