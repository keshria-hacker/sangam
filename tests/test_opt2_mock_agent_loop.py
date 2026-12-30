"""OPT-2 (F-OPT2) regression tests: the mock provider answers the agent loop.

Covers D-OPT2-1 (``_llm_with_tools`` routes the mock when the test flags
are on, live-provider path untouched), D-OPT2-2 (tool-aware mock completion
shape + unknown usage), and D-OPT2-3 (the deterministic mock policy:
JSON directive, design brief, verb heuristics, after-observation answer,
tool-not-offered fall-through).

The mock flags are set per test (never at module import) so no other
test file in the same pytest process sees the mock enabled.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

ALL_TOOLS = ["list_files", "read_file", "write_file", "edit_file",
             "run_bash", "execute_code", "web_search", "code_map"]
CHAT_TOOLS = ["web_search", "read_file", "list_files", "execute_code", "code_map"]


def _schema(names):
    return [{"type": "function",
             "function": {"name": n, "description": "", "parameters": {}}}
            for n in names]


def _enable_mock(monkeypatch):
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")


def _messages(task, extra=None):
    msgs = [{"role": "system", "content": "You are a test agent."},
            {"role": "user", "content": task}]
    msgs.extend(extra or [])
    return msgs


# --- mock policy (D-OPT2-3) -------------------------------------------------

@pytest.mark.asyncio
async def test_mock_policy_plain_task_is_final_text(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test", _messages("Say hello in one word."), _schema(ALL_TOOLS))
    choice = resp.choices[0]
    assert choice.finish_reason == "stop"
    assert choice.message.tool_calls == []
    assert "Say hello in one word." in choice.message.content
    assert resp.usage is None  # unknown, never estimated (D-OPT2-2)


@pytest.mark.asyncio
async def test_mock_policy_list_files(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test", _messages("List the files in the current directory."),
        _schema(ALL_TOOLS))
    choice = resp.choices[0]
    assert choice.finish_reason == "tool_calls"
    assert len(choice.message.tool_calls) == 1
    call = choice.message.tool_calls[0]
    assert call.function.name == "list_files"
    assert json.loads(call.function.arguments) == {"path": "."}


@pytest.mark.asyncio
async def test_mock_policy_list_files_with_path(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test", _messages("List the files in designs/demo."),
        _schema(ALL_TOOLS))
    call = resp.choices[0].message.tool_calls[0]
    assert call.function.name == "list_files"
    assert json.loads(call.function.arguments) == {"path": "designs/demo"}


@pytest.mark.asyncio
async def test_mock_policy_write_file(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test",
        _messages("Create a file hello.txt with the content: Hello mock."),
        _schema(ALL_TOOLS))
    call = resp.choices[0].message.tool_calls[0]
    assert call.function.name == "write_file"
    assert json.loads(call.function.arguments) == {
        "path": "hello.txt", "content": "Hello mock."}


@pytest.mark.asyncio
async def test_mock_policy_read_file(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test", _messages("Read the file notes.txt please."),
        _schema(ALL_TOOLS))
    call = resp.choices[0].message.tool_calls[0]
    assert call.function.name == "read_file"
    assert json.loads(call.function.arguments) == {"path": "notes.txt"}


@pytest.mark.asyncio
async def test_mock_policy_design_brief(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    task = ("Build a responsive HTML prototype for this brief. Save the entry page at "
            "designs/demo/index.html and keep prototype assets inside designs/demo/.\n\n"
            "A landing page for a neighbourhood bakery.")
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test", _messages(task), _schema(ALL_TOOLS))
    call = resp.choices[0].message.tool_calls[0]
    assert call.function.name == "write_file"
    args = json.loads(call.function.arguments)
    assert args["path"] == "designs/demo/index.html"
    assert "<html" in args["content"].lower()
    assert "bakery" in args["content"].lower()


@pytest.mark.asyncio
async def test_mock_policy_json_directive_verbatim(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    task = ("Do this:\n```json\n{\"tool\": \"edit_file\", \"arguments\": "
            "{\"path\": \"x.txt\", \"old\": \"a\", \"new\": \"b\"}}\n```")
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test", _messages(task), _schema(ALL_TOOLS))
    call = resp.choices[0].message.tool_calls[0]
    assert call.function.name == "edit_file"
    assert json.loads(call.function.arguments) == {
        "path": "x.txt", "old": "a", "new": "b"}


@pytest.mark.asyncio
async def test_mock_policy_after_tool_observation_is_final(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    msgs = _messages("List the files.", extra=[
        {"role": "assistant", "content": "I'll use list_files."},
        {"role": "tool", "tool_call_id": "call-mock-1", "name": "list_files",
         "content": "{\"files\": [\"a.txt\"]}"}])
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test", msgs, _schema(ALL_TOOLS))
    choice = resp.choices[0]
    assert choice.finish_reason == "stop"
    assert choice.message.tool_calls == []
    assert "list_files" in choice.message.content


@pytest.mark.asyncio
async def test_mock_policy_tool_not_offered_falls_through(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    # Chat-agent runs offer no write_file: the write task must NOT emit a
    # call for a tool the run cannot execute.
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test",
        _messages("Create a file x.txt with the content: hi."),
        _schema(CHAT_TOOLS))
    choice = resp.choices[0]
    assert choice.finish_reason == "stop"
    assert choice.message.tool_calls == []


@pytest.mark.asyncio
async def test_mock_policy_code_map(monkeypatch):
    _enable_mock(monkeypatch)
    from backend.providers.mock_provider import get_mock_provider
    resp = await get_mock_provider().complete_with_tools(
        "mock::smoke-test", _messages("Use code_map to explain run_agent."),
        _schema(ALL_TOOLS))
    call = resp.choices[0].message.tool_calls[0]
    assert call.function.name == "code_map"
    assert "run_agent" in json.loads(call.function.arguments)["query"]


# --- _llm_with_tools routing (D-OPT2-1) --------------------------------------

@pytest.mark.asyncio
async def test_llm_with_tools_mock_needs_no_key(monkeypatch):
    _enable_mock(monkeypatch)
    import backend.code_agent as ca
    resp = await ca._llm_with_tools(
        "mock::smoke-test", _messages("List the files in the current directory."),
        _schema(ALL_TOOLS), db=None)
    call = resp.choices[0].message.tool_calls[0]
    assert call.function.name == "list_files"


@pytest.mark.asyncio
async def test_llm_with_tools_mock_flags_off_raises(monkeypatch):
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.delenv("SANGAM_MOCK_PROVIDER", raising=False)
    import backend.code_agent as ca
    with pytest.raises(ValueError, match="explicit test mode"):
        await ca._llm_with_tools(
            "mock::smoke-test", _messages("Say hello."),
            _schema(ALL_TOOLS), db=None)


@pytest.mark.asyncio
async def test_llm_with_tools_live_provider_still_needs_key(monkeypatch):
    _enable_mock(monkeypatch)
    import backend.code_agent as ca

    async def _no_key(provider_id, db=None, user_id=None):
        return None
    monkeypatch.setattr(
        "backend.providers.key_resolver.resolve_api_key", _no_key)
    with pytest.raises(RuntimeError,
                       match="No API key configured for provider 'openai'"):
        await ca._llm_with_tools(
            "openai::gpt-4o-mini", _messages("Say hello."),
            _schema(ALL_TOOLS), db=None)


@pytest.mark.asyncio
async def test_llm_with_tools_live_provider_still_calls_litellm(monkeypatch):
    _enable_mock(monkeypatch)
    import backend.code_agent as ca

    async def _key(provider_id, db=None, user_id=None):
        return "sk-test-key"
    monkeypatch.setattr(
        "backend.providers.key_resolver.resolve_api_key", _key)

    seen = {}

    async def _fake_acompletion(**kwargs):
        seen.update(kwargs)
        from types import SimpleNamespace
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="live reply", tool_calls=[]),
            finish_reason="stop")], usage=None)
    monkeypatch.setattr("litellm.acompletion", _fake_acompletion)

    resp = await ca._llm_with_tools(
        "openai::gpt-4o-mini", _messages("Say hello."),
        _schema(ALL_TOOLS), db=None)
    assert seen["model"] == "gpt-4o-mini"
    assert seen["api_key"] == "sk-test-key"
    assert resp.choices[0].message.content == "live reply"


# --- end-to-end loop with the real tool executor ------------------------------

def _quiet_loop(monkeypatch):
    def _no_instincts(*_args, **_kwargs):
        return []
    monkeypatch.setattr(
        "backend.instincts.get_relevant_instincts", _no_instincts)


@pytest.mark.asyncio
async def test_run_agent_mock_list_files_end_to_end(monkeypatch, tmp_path):
    _enable_mock(monkeypatch)
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root",
                        lambda: tmp_path)
    (tmp_path / "seed.txt").write_text("seed", encoding="utf-8")
    import backend.code_agent as ca
    steps = [s async for s in ca.run_agent(
        "List the files in the current directory.", "mock::smoke-test",
        db=None, tool_names=["list_files", "read_file"], max_iterations=5)]
    kinds = [s.kind for s in steps]
    assert "tool_call" in kinds
    assert "tool_result" in kinds
    assert "answer" in kinds
    assert not any(s.kind == "error" for s in steps)
    result = next(s.content for s in steps if s.kind == "tool_result")
    assert "seed.txt" in result


@pytest.mark.asyncio
async def test_run_agent_mock_write_file_end_to_end(monkeypatch, tmp_path):
    _enable_mock(monkeypatch)
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root",
                        lambda: tmp_path)
    import backend.code_agent as ca
    steps = [s async for s in ca.run_agent(
        "Create a file hello.txt with the content: Hello mock.",
        "mock::smoke-test", db=None, tool_names=ca.CODE_AGENT_TOOLS,
        system_prompt=ca.CODE_AGENT_SYSTEM, max_iterations=6,
        approval_policy="automatic")]
    kinds = [s.kind for s in steps]
    assert "tool_call" in kinds
    assert "tool_result" in kinds
    assert "answer" in kinds
    assert not any(s.kind == "error" for s in steps)
    assert (tmp_path / "hello.txt").read_text(encoding="utf-8") == "Hello mock."
    diff = next(s.content for s in steps if s.kind == "tool_result")
    assert "hello.txt" in diff


@pytest.mark.asyncio
async def test_run_code_agent_mock_write_parks_then_approves(monkeypatch, tmp_path):
    _enable_mock(monkeypatch)
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root",
                        lambda: tmp_path)
    import backend.code_agent as ca

    steps = []

    async def collect():
        async for step in ca.run_code_agent(
                "Create a file hello.txt with the content: Hello mock.",
                "mock::smoke-test", db=None, max_iterations=6):
            steps.append(step)
            if step.kind == "approval_needed":
                # The in-process approval gate: same owner (None) as the run.
                assert ca.resolve_approval(step.approval_id, True, owner_id=None)

    await collect()
    kinds = [s.kind for s in steps]
    assert "approval_needed" in kinds
    assert "done" in kinds
    assert not any(s.kind == "error" for s in steps)
    assert (tmp_path / "hello.txt").read_text(encoding="utf-8") == "Hello mock."


@pytest.mark.asyncio
async def test_run_agent_mock_design_generates_index_html(monkeypatch, tmp_path):
    _enable_mock(monkeypatch)
    _quiet_loop(monkeypatch)
    monkeypatch.setattr("backend.tools.builtin._get_workspace_root",
                        lambda: tmp_path)
    import backend.code_agent as ca
    task = ("Build a responsive HTML prototype for this brief. Save the entry page at "
            "designs/demo/index.html and keep prototype assets inside designs/demo/.\n\n"
            "A landing page for a neighbourhood bakery.")
    steps = [s async for s in ca.run_agent(
        task, "mock::smoke-test", db=None, tool_names=ca.CODE_AGENT_TOOLS,
        system_prompt=ca.CODE_AGENT_SYSTEM, max_iterations=6,
        approval_policy="automatic")]
    kinds = [s.kind for s in steps]
    assert "tool_call" in kinds
    assert "answer" in kinds
    assert not any(s.kind == "error" for s in steps)
    target = tmp_path / "designs" / "demo" / "index.html"
    assert target.exists()
    html = target.read_text(encoding="utf-8")
    assert "<html" in html.lower()
    assert "bakery" in html.lower()
