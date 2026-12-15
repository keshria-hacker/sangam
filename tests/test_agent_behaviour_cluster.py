"""Agent-behaviour cluster (SG-0268/0269/0273/0277/0282/0284).

* SG-0268 — independent tools actually execute concurrently (not
  just grouped): overlap-timing + peak-concurrency proof at the
  executor and end-to-end through the chat provider tool loop.
* SG-0269 — sequential/dependency-respecting execution across every
  runtime: executor (reads), chat provider path (across turns),
  workflows (DAG order), skills (sequential chain), code agent
  (sequential by design — per-call approval gates; asserted here as
  the documented boundary, not as parallel execution).
* SG-0273 — bounded safe retries for general Chat tool calls.
* SG-0277 — per-executor cancellation: the shared executor
  interrupts in-flight tools; skills propagate task cancellation.
* SG-0284 — per-integration graceful fallbacks.
* SG-0282 lives in tests/test_tool_result_validation.py.

Temporary tools are registered under ``ab_*`` names and unregistered
in teardown, so no other test sees them.
"""
from __future__ import annotations

import asyncio
import time
import unittest
from unittest.mock import MagicMock, patch

import pytest
from backend.tools.executor import ToolExecutor
from backend.tools.registry import registry
from backend.tools.schemas import ToolCall, ToolDefinition

_SLEEP = 0.3


def _slow_tool(name: str, record: dict, delay: float = _SLEEP) -> ToolDefinition:
    """A tool that sleeps, recording start/end and peak concurrency."""

    async def handler(**kwargs):
        record["starts"].append((name, time.monotonic()))
        record["active"] += 1
        record["peak"] = max(record["peak"], record["active"])
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            record.setdefault("cancelled", set()).add(name)
            raise
        finally:
            record["active"] -= 1
        record["ends"].append((name, time.monotonic()))
        return {"ok": True, "name": name}

    return ToolDefinition(
        name=name,
        description=f"test tool {name}",
        parameters={"type": "object", "properties": {}},
        handler=handler,
    )


def _record() -> dict:
    return {"starts": [], "ends": [], "active": 0, "peak": 0, "cancelled": set()}


@pytest.fixture
def slow_tools():
    record = _record()
    tools = [_slow_tool("ab_slow_a", record), _slow_tool("ab_slow_b", record)]
    for tool in tools:
        registry.register(tool)
    yield record
    for tool in tools:
        registry.unregister(tool.name)


def _fresh_executor(**kwargs) -> ToolExecutor:
    # No hooks: the legacy unguarded behaviour, so these tests measure
    # the executor itself rather than the ECC guard layer.
    return ToolExecutor(retry_backoff_base=0, **kwargs)


# ---------------------------------------------------------------- SG-0268
def test_execute_planned_runs_independent_calls_concurrently(slow_tools):
    record = slow_tools
    executor = _fresh_executor()

    async def run():
        return await executor.execute_planned([
            ToolCall(id="a", name="ab_slow_a", arguments={}),
            ToolCall(id="b", name="ab_slow_b", arguments={}),
        ])

    results = asyncio.run(run())
    assert [r.tool_call_id for r in results] == ["a", "b"]
    assert all(r.success for r in results)
    # Overlap evidence: both ran at once (peak 2) and the second
    # started before the first finished. (No wall-clock assertion:
    # peak + start/end ordering prove overlap without timing flakes.)
    assert record["peak"] == 2
    starts = dict(record["starts"])
    ends = dict(record["ends"])
    assert starts["ab_slow_b"] < ends["ab_slow_a"]


def test_execute_planned_honours_reads_sequentially(slow_tools):
    record = slow_tools
    executor = _fresh_executor()

    async def run():
        # b reads a: b must not start until a has finished, even
        # though both are in the same turn.
        return await executor.execute_planned([
            {"id": "a", "name": "ab_slow_a", "args": {}},
            {"id": "b", "name": "ab_slow_b", "args": {}, "reads": ["a"]},
        ])

    results = asyncio.run(run())
    assert [r.tool_call_id for r in results] == ["a", "b"]
    assert all(r.success for r in results)
    starts = dict(record["starts"])
    ends = dict(record["ends"])
    assert starts["ab_slow_b"] >= ends["ab_slow_a"]
    assert record["peak"] == 1


def test_execute_planned_rejects_unknown_dependency():
    executor = _fresh_executor()
    with pytest.raises(ValueError, match="unknown"):
        asyncio.run(executor.execute_planned([
            {"id": "a", "name": "ab_slow_a", "args": {}, "reads": ["ghost"]},
        ]))


# ---------------------------------------------------------------- SG-0273
def _flaky_tool(name: str, failures: int, exc_factory, read_only: bool = True):
    calls = {"n": 0}

    async def handler(**kwargs):
        calls["n"] += 1
        if calls["n"] <= failures:
            raise exc_factory()
        return {"ok": True}

    tool = ToolDefinition(
        name=name,
        description=f"test tool {name}",
        parameters={"type": "object", "properties": {}},
        handler=handler,
        read_only=read_only,
    )
    return tool, calls


def _register_temp(tool):
    registry.register(tool)
    return tool


def test_retry_then_success_on_transient_failure():
    tool, calls = _flaky_tool("ab_flaky", 2, lambda: ConnectionError("reset"))
    _register_temp(tool)
    try:
        executor = _fresh_executor(max_retries=2)
        result = asyncio.run(executor.execute(
            ToolCall(id="1", name="ab_flaky", arguments={})))
        assert result.success
        assert calls["n"] == 3  # 1 attempt + 2 retries
    finally:
        registry.unregister(tool.name)


def test_retry_limit_then_error():
    tool, calls = _flaky_tool("ab_flaky", 99, lambda: ConnectionError("reset"))
    _register_temp(tool)
    try:
        executor = _fresh_executor(max_retries=2)
        result = asyncio.run(executor.execute(
            ToolCall(id="1", name="ab_flaky", arguments={})))
        assert result.is_error
        assert calls["n"] == 3  # never a fourth attempt
    finally:
        registry.unregister(tool.name)


def test_no_retry_on_fatal_error():
    tool, calls = _flaky_tool("ab_flaky", 99, lambda: ValueError("bad input"))
    _register_temp(tool)
    try:
        executor = _fresh_executor(max_retries=2)
        result = asyncio.run(executor.execute(
            ToolCall(id="1", name="ab_flaky", arguments={})))
        assert result.is_error
        assert calls["n"] == 1
    finally:
        registry.unregister(tool.name)


def test_no_retry_on_handler_error_dict():
    calls = {"n": 0}

    async def handler(**kwargs):
        calls["n"] += 1
        return {"error": "boom"}

    tool = ToolDefinition(
        name="ab_errdict", description="t",
        parameters={"type": "object", "properties": {}}, handler=handler)
    _register_temp(tool)
    try:
        executor = _fresh_executor(max_retries=2)
        result = asyncio.run(executor.execute(
            ToolCall(id="1", name="ab_errdict", arguments={})))
        assert result.is_error
        assert calls["n"] == 1
    finally:
        registry.unregister(tool.name)


def test_no_retry_for_mutating_tool():
    tool, calls = _flaky_tool(
        "ab_mutating", 99, lambda: ConnectionError("reset"), read_only=False)
    _register_temp(tool)
    try:
        executor = _fresh_executor(max_retries=2)
        result = asyncio.run(executor.execute(
            ToolCall(id="1", name="ab_mutating", arguments={})))
        assert result.is_error
        # A failed write may have partially applied: never retried.
        assert calls["n"] == 1
    finally:
        registry.unregister(tool.name)


def test_retry_on_timeout():
    async def handler(**kwargs):
        await asyncio.sleep(0.2)
        return {"ok": True}

    calls = {"n": 0}

    async def counting(**kwargs):
        calls["n"] += 1
        return await handler(**kwargs)

    tool = ToolDefinition(
        name="ab_slow_timeout", description="t",
        parameters={"type": "object", "properties": {}}, handler=counting)
    _register_temp(tool)
    try:
        executor = _fresh_executor(default_timeout=0.05, max_retries=2)
        result = asyncio.run(executor.execute(
            ToolCall(id="1", name="ab_slow_timeout", arguments={})))
        assert result.is_error
        assert calls["n"] == 3
    finally:
        registry.unregister(tool.name)


# ---------------------------------------------------------------- SG-0277
def test_cancel_all_interrupts_in_flight_tools(slow_tools):
    record = slow_tools
    executor = _fresh_executor()

    async def run():
        task = asyncio.create_task(executor.execute_multiple([
            ToolCall(id="a", name="ab_slow_a", arguments={}),
            ToolCall(id="b", name="ab_slow_b", arguments={}),
        ]))
        await asyncio.sleep(0.15)
        assert len(executor._active_tasks) == 2
        executor.cancel_all()
        # gather(return_exceptions=True) reports the cancellation as
        # error results rather than raising: the tools stop promptly
        # and the caller sees two error results, not two successes.
        # (Promptness is proven by the cancelled set below — both
        # handlers were interrupted mid-sleep — not by wall time.)
        return await task

    results = asyncio.run(run())
    assert all(r.is_error for r in results)
    assert record["cancelled"] == {"ab_slow_a", "ab_slow_b"}
    assert executor._active_tasks == {}


def test_execute_propagates_cancellation(slow_tools):
    """A single execute() cancelled mid-flight propagates
    CancelledError (the executor docstring's contract) instead of
    returning a result."""
    executor = _fresh_executor()

    async def run():
        task = asyncio.create_task(executor.execute(
            ToolCall(id="a", name="ab_slow_a", arguments={})))
        await asyncio.sleep(0.15)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())


def test_cancel_all_on_idle_executor_is_noop():
    executor = _fresh_executor()
    executor.cancel_all()  # must not raise


def test_skill_execution_propagates_cancellation(monkeypatch):
    """Skills: cancelling the task raises CancelledError — tenacity
    retries only RETRYABLE_EXCEPTIONS, so a cancel is never retried
    or converted into a result."""
    from backend.skills.executor import SkillExecutor
    from backend.skills.registry import (
        InvocationType,
        SkillCategory,
        SkillDefinition,
        get_registry,
    )

    skills_registry = get_registry()
    # P26-HARNESS: monkeypatch restores the process-global registry
    # after the test; clearing it bare leaked into later files.
    monkeypatch.setattr(skills_registry, "skills", {})
    monkeypatch.setattr(skills_registry, "_dependencies", {}, raising=False)
    skill = SkillDefinition(
        id="ab_skill", name="AB Skill", category=SkillCategory.MISC,
        invocation=InvocationType.BOTH, description="t", parameters=[],
        prompt_template="Do: {x}",
    )
    skills_registry.skills[skill.id] = skill
    executor = SkillExecutor()

    async def slow_retry(_self, prompt, skill_def):
        await asyncio.sleep(5)
        return "never", "model"

    async def run():
        with (patch.object(SkillExecutor, "_build_prompt_with_deps",
                           return_value="prompt"),
              patch.object(SkillExecutor, "_execute_with_retry", slow_retry)):
            task = asyncio.create_task(executor.execute("ab_skill", {}))
            await asyncio.sleep(0.1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(run())


# ---------------------------------------------------------------- SG-0269
def test_workflow_dependent_node_sees_previous_output():
    """Workflows: DAG order — node b runs after node a and reads its
    output through {{nodes.a}}; a failed node dead-letters the rest
    (already covered by test_phase3_workflows)."""
    from backend.workflows import execute_definition

    definition = {
        "nodes": [
            {"id": "a", "type": "text", "config": {"template": "hello {{input.name}}"}},
            {"id": "b", "type": "transform", "config": {"op": "upper", "source": "nodes.a"}},
        ],
        "edges": [{"from": "a", "to": "b"}],
    }
    outputs, results, error = asyncio.run(execute_definition(definition, {"name": "Ada"}))
    assert error is None
    assert outputs == {"a": "hello Ada", "b": "HELLO ADA"}
    assert results["a"]["status"] == "succeeded"
    assert results["b"]["status"] == "succeeded"


def test_workflow_tool_node_allowlist_is_read_only():
    """Workflows: tool nodes may only use the read-only allowlist —
    a write/execute tool is rejected at validation, never at run time."""
    from backend.workflows import WorkflowError, validate_definition

    definition = {
        "nodes": [
            {"id": "t", "type": "tool", "config": {"tool": "write_file", "args": {}}},
        ],
        "edges": [],
    }
    with pytest.raises(WorkflowError):
        validate_definition(definition)
    ok = {
        "nodes": [
            {"id": "t", "type": "tool", "config": {"tool": "web_search", "args": {"query": "x"}}},
        ],
        "edges": [],
    }
    assert validate_definition(ok) == ["t"]


def test_skills_chain_passes_results_forward_in_order(monkeypatch):
    """Skills: execute_chain runs steps sequentially, each step
    receiving the accumulated results of the earlier steps."""
    from backend.skills.executor import SkillExecutor
    from backend.skills.registry import (
        InvocationType,
        SkillCategory,
        SkillDefinition,
        get_registry,
    )

    skills_registry = get_registry()
    # P26-HARNESS: monkeypatch restores the process-global registry
    # after the test; clearing it bare leaked into later files.
    monkeypatch.setattr(skills_registry, "skills", {})
    monkeypatch.setattr(skills_registry, "_dependencies", {}, raising=False)
    skills_registry.skills["ab_step1"] = SkillDefinition(
        id="ab_step1", name="ab_step1", category=SkillCategory.MISC,
        invocation=InvocationType.BOTH, description="t", parameters=[],
        prompt_template="Do it",
    )
    # Step 2 must declare the context key it receives ("ab_step1_result"):
    # _validate_params rejects undeclared parameters, so an undeclared
    # key fails the step instead of flowing through.
    from backend.skills.registry import SkillParameter

    skills_registry.skills["ab_step2"] = SkillDefinition(
        id="ab_step2", name="ab_step2", category=SkillCategory.MISC,
        invocation=InvocationType.BOTH, description="t",
        parameters=[SkillParameter(
            name="ab_step1_result", type="string", required=False,
            default=None, description="result of step 1")],
        prompt_template="Do it",
    )
    seen: list[tuple[str, dict]] = []

    async def fake_build_prompt(_self, skill_id, params, *args):
        # *args: _build_prompt_with_deps gained (depth, available_tools)
        # in the skills cluster (SG-0108/SG-0102); the stub ignores them.
        seen.append((skill_id, dict(params)))
        return f"prompt for {skill_id}"

    async def fake_retry(_self, prompt, skill):
        return f"result-{skill.id}", "model"

    executor = SkillExecutor()
    with (patch.object(SkillExecutor, "_build_prompt_with_deps", fake_build_prompt),
          patch.object(SkillExecutor, "_execute_with_retry", fake_retry)):
        results = asyncio.run(executor.execute_chain([
            {"skill": "ab_step1", "params": {}},
            {"skill": "ab_step2", "params": {}},
        ]))
    assert [r.skill_id for r in results] == ["ab_step1", "ab_step2"]
    assert [r.result for r in results] == ["result-ab_step1", "result-ab_step2"]
    # Step 2 ran after step 1 and received step 1's result.
    assert seen[0][0] == "ab_step1"
    assert seen[1][0] == "ab_step2"
    assert seen[1][1].get("ab_step1_result") == "result-ab_step1"


# ---------------------------------------------------------------- SG-0284
def _shadow_tool(name: str, handler):
    """Temporarily replace a builtin tool's handler; returns the
    original definition for restoration."""
    original = registry.get(name)
    assert original is not None, f"no builtin tool {name}"
    shadow = ToolDefinition(
        name=name, description=original.description,
        parameters=original.parameters, handler=handler,
        capabilities=list(original.capabilities), category=original.category,
        safety_level=original.safety_level, read_only=original.read_only,
        requires_confirmation=original.requires_confirmation,
    )
    registry.register(shadow)
    return original


def _restore_tool(original):
    registry.register(original)


def test_fallback_web_search_deps_missing():
    async def handler(query: str, max_results: int = 5):
        return {"error": "httpx and beautifulsoup4 required for web search: no httpx"}

    original = _shadow_tool("web_search", handler)
    try:
        result = asyncio.run(_fresh_executor().execute(
            ToolCall(id="1", name="web_search", arguments={"query": "x"})))
        assert result.is_error
        assert "Web search is unavailable right now" in result.content
        assert "try the search again later" in result.content
    finally:
        _restore_tool(original)


def test_fallback_web_search_network_failure():
    class ConnectError(Exception):
        """Transport failure (the matcher keys on the class name)."""

    async def raising_handler(query: str, max_results: int = 5):
        raise ConnectError("connection refused")

    original = _shadow_tool("web_search", raising_handler)
    try:
        result = asyncio.run(_fresh_executor().execute(
            ToolCall(id="1", name="web_search", arguments={"query": "x"})))
        assert result.is_error
        assert "Web search is unavailable right now" in result.content
    finally:
        _restore_tool(original)


def test_fallback_generate_image_disabled():
    async def handler(prompt: str, style=None, size=None):
        return {"error": "Image generation is not enabled (FEATURE_IMAGE_GEN=false)."}

    original = _shadow_tool("generate_image", handler)
    try:
        result = asyncio.run(_fresh_executor().execute(
            ToolCall(id="1", name="generate_image", arguments={"prompt": "a cat"})))
        assert result.is_error
        assert "Image generation is unavailable right now" in result.content
    finally:
        _restore_tool(original)


def test_no_fallback_for_execute_code_wrong_language():
    """D-AB-6 amendment: execute_code has no fallback entry — the
    schema enum rejects non-Python in argument validation, before
    the handler runs, so the handler's "unsupported language" branch
    is unreachable through the executor. The call fails validation
    with the plain error and no fallback appended."""
    result = asyncio.run(_fresh_executor().execute(
        ToolCall(id="1", name="execute_code",
                 arguments={"code": "puts 1", "language": "ruby"})))
    assert result.is_error
    assert "not in enum" in result.content
    assert "unavailable" not in result.content


def test_fallback_code_map_graph_down():
    async def handler(query: str, target: str = ""):
        raise ValueError("code graph schema gate failed")

    original = _shadow_tool("code_map", handler)
    try:
        result = asyncio.run(_fresh_executor().execute(
            ToolCall(id="1", name="code_map",
                     arguments={"query": "explain", "target": "foo"})))
        assert result.is_error
        assert "The code map is unavailable right now" in result.content
    finally:
        _restore_tool(original)


def test_no_fallback_for_ordinary_failures():
    """A read_file miss is already specific — no fallback entry, no
    appended message. An unrelated web_search error matches no marker
    and keeps its plain error."""
    from backend.tools.fallbacks import fallback_message

    assert fallback_message("read_file", "File not found: x") is None
    assert fallback_message("web_search", "weird error") is None
    assert fallback_message("calculate_arithmetic", "bad expression") is None

    async def handler(path: str):
        return {"error": "File not found: nope.txt"}

    original = _shadow_tool("read_file", handler)
    try:
        result = asyncio.run(_fresh_executor().execute(
            ToolCall(id="1", name="read_file", arguments={"path": "nope.txt"})))
        assert result.is_error
        assert "unavailable" not in result.content
    finally:
        _restore_tool(original)


# ------------------------------------------------------- SG-0268 end-to-end
class ProviderPlannedExecutionTests(unittest.IsolatedAsyncioTestCase):
    """The chat provider tool loop (SG-0268): two independent calls in
    one model turn execute concurrently through execute_planned, and
    the loop calls execute_planned (not execute_multiple)."""

    def _make_fake_provider(self, fake_stream_completion):
        from backend.providers.base import ProviderStreamChunk

        class FakeProvider:
            def __init__(self, config=None, api_key=None):
                self.config = config
                self._api_key = api_key

            @property
            def api_key(self):
                return self._api_key

            async def stream_completion(self, *args, **kwargs):
                async for chunk in fake_stream_completion(*args, **kwargs):
                    if isinstance(chunk, str):
                        yield ProviderStreamChunk(text=chunk)
                    elif isinstance(chunk, ProviderStreamChunk):
                        yield chunk
                    else:
                        yield ProviderStreamChunk(text=str(chunk))

        return FakeProvider

    async def test_provider_tool_turn_runs_calls_concurrently(self):
        import backend.providers as providers_module
        from backend.capability_orchestration import CapabilityDecision
        from backend.providers.base import ModelInfo, ProviderStreamChunk
        from backend.response_events import FinishReason, ModelCapabilities, ResponseEventType

        record = _record()
        tools = [_slow_tool("ab_slow_a", record), _slow_tool("ab_slow_b", record)]
        for tool in tools:
            registry.register(tool)
        try:
            model = ModelInfo(
                "openrouter::openrouter/model", "Fixture", "openrouter", "OpenRouter",
                capabilities=ModelCapabilities(tools=True))
            calls = {"rounds": 0}

            async def fake_stream(*args, **kwargs):
                calls["rounds"] += 1
                if calls["rounds"] == 1:
                    # The offered set is the two slow tools.
                    self.assertEqual(
                        [t["function"]["name"] for t in kwargs["tools"]],
                        ["ab_slow_a", "ab_slow_b"])
                    yield ProviderStreamChunk(
                        tool_calls=[
                            {"id": "a", "function": {"name": "ab_slow_a", "arguments": "{}"}},
                            {"id": "b", "function": {"name": "ab_slow_b", "arguments": "{}"}},
                        ],
                        finish_reason=FinishReason.TOOL, terminal=True)
                else:
                    yield ProviderStreamChunk(text="done", finish_reason=FinishReason.STOP, terminal=True)

            fake_provider = self._make_fake_provider(fake_stream)
            from backend.providers.registry import registry as provider_registry

            original_get = provider_registry.get_provider_class
            original_planned = providers_module.executor.execute_planned
            planned_calls: list = []

            async def recording_planned(tool_calls):
                planned_calls.append([tc.id for tc in tool_calls])
                return await original_planned(tool_calls)

            try:
                provider_registry.get_provider_class = lambda _pid: fake_provider
                decision = CapabilityDecision(
                    capability_required="tool", tool_requirement="required",
                    action_mode="execute", confidence="high",
                    filtered_tools=list(tools), reasoning="fixture")
                with (patch.object(providers_module, "resolve_api_key", return_value="test-key"),
                      patch.object(providers_module, "list_models", return_value=[]),
                      patch.object(providers_module, "get_catalog_model", return_value=model),
                      patch("backend.response_intelligence.capability_decide",
                            return_value=decision),
                      patch.object(providers_module.executor, "execute_planned",
                                   recording_planned)):
                    events = []
                    async for event in providers_module.stream_response_events(
                        "openrouter::openrouter/model",
                        [{"role": "user", "content": "run both slow tools"}],
                        MagicMock(),
                    ):
                        events.append(event)
            finally:
                provider_registry.get_provider_class = original_get

            # The provider loop called execute_planned once with both calls.
            self.assertEqual(planned_calls, [["a", "b"]])
            # Both tool results arrived, and the turn ended normally.
            tool_results = [e for e in events if e.type == ResponseEventType.TOOL_RESULT]
            self.assertEqual(len(tool_results), 2)
            self.assertEqual(events[-1].type, ResponseEventType.MESSAGE_END)
            # Overlap evidence at the executor: peak 2, b started
            # before a finished.
            self.assertEqual(record["peak"], 2)
            starts = dict(record["starts"])
            ends = dict(record["ends"])
            self.assertLess(starts["ab_slow_b"], ends["ab_slow_a"])
        finally:
            for tool in tools:
                registry.unregister(tool.name)

