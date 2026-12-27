"""P9-AGENT-LIVE: any capable model drives every Sangam feature live.

Coverage: the feature-tool surface (registry / routing / schemas /
permission tiers / audit verdicts stay in sync, P8-FIX-1 pattern),
owner-scoped handlers, approval tiers for writes, any-model tool
paths (OpenAI-compatible, Ollama/local, Anthropic native, Gemini
shape, structured fallback for models without native tool calling),
and the mock provider's scripted chat tool calls (probe surface).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

NEW_READ_TOOLS = {
    "memory_recall", "knowledge_search", "search_chats", "list_notes",
    "list_artifacts", "list_automations", "list_life_entries",
    "budget_status", "list_models_status", "list_connectors_status",
    "list_agents_skills", "list_eval_tasks",
}
NEW_WRITE_TOOLS = {
    "memory_save", "create_note", "create_artifact",
    "create_automation", "add_life_entry", "speak_text",
    "publish_artifact", "create_eval_task",
}
NEW_TOOLS = NEW_READ_TOOLS | NEW_WRITE_TOOLS


def _api_client(tmp_path, monkeypatch, db_name="p9agent.db"):
    import backend.calendar_events  # noqa: F401 — registers tables
    import backend.distribution  # noqa: F401
    import backend.life_data  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{db_name}")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        # Register is single-account; seed later accounts directly
        # (the P7-9 email test precedent), then log in for real.
        async def _seed():
            from backend.auth import _hash_password
            from backend.database import AsyncSessionLocal
            from backend.models import User

            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt="00",
                            password_hash=_hash_password(
                                "StrongPass123!", "00")))
                await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    # Bearer identity only: a lingering cookie session from the last
    # login would override the other account's headers.
    client.cookies.clear()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _owner_id(client, headers):
    resp = client.get("/api/auth/me", headers=headers)
    assert resp.status_code == 200, resp.text
    username = resp.json()["username"]

    async def _lookup():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            return user.id

    return asyncio.run(_lookup())


def _run_as(owner_id, coro):
    from backend.auth import tool_owner_id

    async def _wrap():
        token = tool_owner_id.set(owner_id)
        try:
            return await coro
        finally:
            tool_owner_id.reset(token)

    return asyncio.run(_wrap())


# ---------------------------------------------------------------------------
# Tool surface registration (P8-FIX-1 pattern: every registry in sync)
# ---------------------------------------------------------------------------

def test_feature_tools_registered_everywhere():
    from backend.agent_runtime.tool_audit import audit_tool_surface
    from backend.capability_orchestration import BUILTIN_TOOL_NAMES
    from backend.code_agent import CHAT_AGENT_TOOLS
    from backend.permission_policy import (
        DEFAULT_APPROVAL_TOOLS,
        PERMISSION_MATRIX,
    )
    from backend.tools import builtin  # noqa: F401 — registers
    from backend.tools.registry import registry
    from backend.tools.result_schemas import TOOL_RESULT_SCHEMAS

    names = set(registry.list_all())
    assert names >= NEW_TOOLS
    assert len(names) == 105  # 28 + P9 20 + P10 14 + P16 edit_photo + P17 extract_web_page + everyday_tool + P47 workflow x7 + surface/settings x5 + what_needs_me + P48 undo x2 + delegate x4 + night x2 + P50-JARVIS x4 + P51-JARVIS x4 + RAA-F computer x11
    # Every surface knows every tool — no passthrough leak, no missing tier.
    assert frozenset(names) == BUILTIN_TOOL_NAMES
    assert set(PERMISSION_MATRIX) == names
    assert set(TOOL_RESULT_SCHEMAS) == names
    assert set(CHAT_AGENT_TOOLS) >= NEW_TOOLS
    for tool in NEW_READ_TOOLS:
        assert PERMISSION_MATRIX[tool] == "allow", tool
        assert registry.get(tool).read_only is True, tool
    for tool in NEW_WRITE_TOOLS:
        assert PERMISSION_MATRIX[tool] == "ask", tool
        assert tool in DEFAULT_APPROVAL_TOOLS, tool
        assert registry.get(tool).read_only is False, tool
        assert registry.get(tool).requires_confirmation is True, tool
    audit = audit_tool_surface()
    assert audit["counts"] == {"registered": 105, "keep": 102, "flag": 3,  # RAF-F: +RAA-F computer x11 keep
                                "unreviewed": 0}


def test_explicit_feature_requests_route_to_exactly_one_tool():
    from backend.capability_orchestration import capability_decide
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry

    enabled = registry.get_enabled()
    cases = {
        "Remember that my sister lives in Pune": "memory_save",
        "What do you remember about my sister": "memory_recall",
        "Search my knowledge for the tax notes": "knowledge_search",
        "Search my chats for the budget discussion": "search_chats",
        "Save a note about the dentist appointment": "create_note",
        "Show my notes": "list_notes",
        "Create a diagram of the login flow": "create_artifact",
        "Show my saved documents": "list_artifacts",
        "Create an automation that runs every morning": "create_automation",
        "List my automations": "list_automations",
        "Add a reminder to buy milk tomorrow": "add_life_entry",
        "Show my life entries": "list_life_entries",
        "What is my budget status": "budget_status",
        "Which models can use tools": "list_models_status",
        "List my connectors": "list_connectors_status",
        "List my agents and skills": "list_agents_skills",
        "Read this aloud please": "speak_text",
        "Publish this artifact as a page": "publish_artifact",
        "Create an eval task for summarising": "create_eval_task",
        "List my eval tasks": "list_eval_tasks",
    }
    for prompt, tool in cases.items():
        guidance = SimpleNamespace(mode="conversational", intent=None)
        decision = capability_decide(prompt, enabled, guidance)
        offered = [t.name for t in decision.filtered_tools]
        # P10-AGENT: publish_artifact is offered with its list
        # companion (the model must find the artifact id first).
        expected = ([tool, "list_artifacts"]
                    if tool == "publish_artifact" else [tool])
        assert offered == expected, (prompt, offered)
    # Signalless prompt offers none of the new tools.
    guidance = SimpleNamespace(mode="conversational", intent=None)
    decision = capability_decide("Tell me a short story about a river",
                                 enabled, guidance)
    assert not (NEW_TOOLS & {t.name for t in decision.filtered_tools})


# ---------------------------------------------------------------------------
# Owner-scoped handlers
# ---------------------------------------------------------------------------

def test_note_artifact_automation_life_handlers_owner_scoped(tmp_path, monkeypatch):
    from backend.tools import feature_tools as ft

    client = _api_client(tmp_path, monkeypatch)
    headers_a, _ = _auth(client, "p9a_user")
    headers_b, _ = _auth(client, "p9b_user")
    owner_a = _owner_id(client, headers_a)
    owner_b = _owner_id(client, headers_b)

    note = _run_as(owner_a, ft.create_note_handler(
        title="Dentist", body="Tuesday 10am"))
    assert note["ok"] is True and note["note"]["title"] == "Dentist"
    assert _run_as(owner_a, ft.list_notes_handler())["count"] == 1
    assert _run_as(owner_b, ft.list_notes_handler())["count"] == 0

    diagram = _run_as(owner_a, ft.create_artifact_handler(
        title="Login flow", type="diagram",
        content="flowchart TD\n  A[Start] --> B[Login]"))
    assert diagram["ok"] is True
    assert diagram["artifact"]["type"] == "diagram"
    listed = _run_as(owner_a, ft.list_artifacts_handler(type="diagram"))
    assert [a["id"] for a in listed["artifacts"]] == [diagram["artifact"]["id"]]
    assert _run_as(owner_b, ft.list_artifacts_handler())["count"] == 0
    bad = _run_as(owner_a, ft.create_artifact_handler(
        title="X", type="nope", content="x"))
    assert "error" in bad

    auto = _run_as(owner_a, ft.create_automation_handler(
        name="Morning brief", trigger="daily@08:00", action="chat",
        task="Summarise my calendar"))
    assert auto["ok"] is True
    # Draft by default: created disabled, the user turns it on.
    assert auto["automation"]["enabled"] is False
    assert _run_as(owner_a, ft.list_automations_handler())["count"] == 1
    assert _run_as(owner_b, ft.list_automations_handler())["count"] == 0
    bad_auto = _run_as(owner_a, ft.create_automation_handler(
        name="Bad", trigger="whenever", action="chat", task="x"))
    assert "error" in bad_auto

    life = _run_as(owner_a, ft.add_life_entry_handler(
        kind="reminder", title="Buy milk", due_at="2026-12-20T09:00:00"))
    assert life["ok"] is True and life["entry"]["kind"] == "reminder"
    assert _run_as(owner_a, ft.list_life_entries_handler(
        kind="reminder"))["count"] == 1
    assert _run_as(owner_b, ft.list_life_entries_handler())["count"] == 0

    # No signed-in account: honest refusal, never a silent write.
    assert "error" in _run_as(None, ft.create_note_handler(title="x", body="y"))


def test_search_chats_knowledge_budget_eval_publish(tmp_path, monkeypatch):
    from backend.tools import feature_tools as ft

    client = _api_client(tmp_path, monkeypatch, "p9b.db")
    headers_a, _ = _auth(client, "p9c_user")
    headers_b, _ = _auth(client, "p9d_user")
    owner_a = _owner_id(client, headers_a)
    owner_b = _owner_id(client, headers_b)

    # Seed a chat owned by A directly (chat creation needs a model).
    async def _seed_chat():
        from backend.database import AsyncSessionLocal
        from backend.models import Chat

        async with AsyncSessionLocal() as db:
            db.add(Chat(title="Budget planning", owner_id=owner_a))
            await db.commit()

    asyncio.run(_seed_chat())
    found = _run_as(owner_a, ft.search_chats_handler(query="Budget"))
    assert found["count"] >= 1
    assert found["chats"][0]["title"] == "Budget planning"
    assert _run_as(owner_b, ft.search_chats_handler(query="Budget"))["count"] == 0

    knowledge = _run_as(owner_a, ft.knowledge_search_handler(query="Budget"))
    assert knowledge["query"] == "Budget"
    assert isinstance(knowledge["results"], list)

    budget = _run_as(owner_a, ft.budget_status_handler())
    assert budget["ok"] is True and "spend" in budget and "policy" in budget

    task = _run_as(owner_a, ft.create_eval_task_handler(
        name="Summary check", prompt="Summarise this",
        expected_contains="summary"))
    assert task["ok"] is True
    # Creating is never approval to spend: approved stays False.
    assert task["eval_task"]["approved"] is False
    assert _run_as(owner_a, ft.list_eval_tasks_handler())["count"] == 1
    assert _run_as(owner_b, ft.list_eval_tasks_handler())["count"] == 0

    art = _run_as(owner_a, ft.create_artifact_handler(
        title="Hello page", type="doc", content="# Hello\n\nWorld."))
    page = _run_as(owner_a, ft.publish_artifact_handler(
        artifact_id=art["artifact"]["id"]))
    assert page["ok"] is True and "/api/public/page#" in page["url"]
    # Another account cannot publish (or even see) it.
    stolen = _run_as(owner_b, ft.publish_artifact_handler(
        artifact_id=art["artifact"]["id"]))
    assert "error" in stolen


def test_memory_models_connectors_agents_skills_speak(monkeypatch):
    from backend.tools import feature_tools as ft

    record = SimpleNamespace(id="mem1", content="Sister lives in Pune",
                             kind="episodic")
    with patch("backend.memory.store.save_memory",
               new=AsyncMock(return_value=record)) as save, \
         patch("backend.memory.retrieval.recall",
               new=AsyncMock(return_value=[record])) as recall:
        saved = _run_as("owner-1", ft.memory_save_handler(
            content="Sister lives in Pune"))
        assert saved == {"ok": True, "memory_id": "mem1",
                         "content": "Sister lives in Pune"}
        assert save.await_args.kwargs["user_id"] == "owner-1"
        assert save.await_args.kwargs["defense_scan"] is True
        got = _run_as("owner-1", ft.memory_recall_handler(query="sister"))
        assert got["count"] == 1
        assert got["memories"][0]["content"] == "Sister lives in Pune"
        assert recall.await_args.kwargs["user_id"] == "owner-1"

    models = [
        SimpleNamespace(id="ollama::llama", name="Llama", provider_id="ollama",
                        capabilities=SimpleNamespace(tools=True)),
        SimpleNamespace(id="x::chatty", name="Chatty", provider_id="x",
                        capabilities=SimpleNamespace(tools=False)),
    ]
    with patch("backend.llm.list_models", new=AsyncMock(return_value=models)):
        status = _run_as("owner-1", ft.list_models_status_handler())
    by_id = {m["id"]: m for m in status["models"]}
    assert by_id["ollama::llama"]["can_drive_tools"] is True
    assert by_id["x::chatty"]["can_drive_tools"] is False
    assert "chat only" in by_id["x::chatty"]["note"].lower()

    with patch("backend.voice.service.synthesize",
               side_effect=Exception("no engine")):
        spoken = _run_as("owner-1", ft.speak_text_handler(text="Hello"))
    assert "error" in spoken  # honest, no fabricated audio


# ---------------------------------------------------------------------------
# Structured fallback (models without native tool calling)
# ---------------------------------------------------------------------------

def test_structured_fallback_parser():
    from backend.tools.structured_fallback import (
        fallback_instruction,
        parse_tool_directives,
    )

    text = ('I will do that.\n```sangam-tool\n'
            '{"tool": "create_note", "arguments": {"title": "Hi", "body": "Yo"}}\n'
            '```\nDone soon.')
    calls, cleaned = parse_tool_directives(text, {"create_note"})
    assert len(calls) == 1
    assert calls[0]["name"] == "create_note"
    assert calls[0]["arguments"] == {"title": "Hi", "body": "Yo"}
    assert "sangam-tool" not in cleaned
    # Unoffered tool / malformed JSON never executes.
    assert parse_tool_directives(text, {"web_search"})[0] == []
    assert parse_tool_directives("```sangam-tool\nnot json\n```",
                                 {"create_note"})[0] == []
    instruction = fallback_instruction([{"function": {
        "name": "create_note", "description": "Save a note",
        "parameters": {"type": "object"}}}])
    assert "create_note" in instruction and "sangam-tool" in instruction


# ---------------------------------------------------------------------------
# Any-model chat tool paths (fake providers per wire shape)
# ---------------------------------------------------------------------------

def _collect(provider_id, fake_stream, prompt, model_tools=True, **options):
    from backend import providers as providers_module
    from backend.providers.base import ModelInfo, ProviderStreamChunk
    from backend.providers.registry import registry
    from backend.response_events import ModelCapabilities

    class FakeProvider:
        def __init__(self, config=None, api_key=None):
            self.config = config
            self._api_key = api_key

        @property
        def api_key(self):
            return self._api_key

        async def list_models(self, _api_key=None):
            return [ModelInfo(f"{provider_id}::{provider_id}/model", "Fake",
                              provider_id, provider_id,
                              capabilities=ModelCapabilities(tools=model_tools))]

        async def stream_completion(self, *args, **kwargs):
            async for chunk in fake_stream(*args, **kwargs):
                yield chunk if isinstance(chunk, ProviderStreamChunk) \
                    else ProviderStreamChunk(text=str(chunk))

    original = registry.get_provider_class
    registry.get_provider_class = lambda _pid: FakeProvider
    try:
        async def _run():
            with patch.object(providers_module, "resolve_api_key",
                              return_value="test-key"), \
                 patch.object(providers_module, "list_models",
                              new=AsyncMock(return_value=[])):
                events = []
                async for event in providers_module.stream_response_events(
                        f"{provider_id}::{provider_id}/model",
                        [{"role": "user", "content": prompt}],
                        MagicMock(), user_id="owner-1", **options):
                    events.append(event)
                return events

        return asyncio.run(_run())
    finally:
        registry.get_provider_class = original


class _stub_tool:
    """Swap a registered tool's handler for a stub (registry holds the
    function reference, so patching the module attr would not bite)."""

    def __init__(self, name, result):
        self.name = name
        self.result = result
        self.calls = []

    def __enter__(self):
        from backend.tools import builtin  # noqa: F401
        from backend.tools.registry import registry

        self.definition = registry.get(self.name)
        self.original = self.definition.handler

        async def _handler(**kwargs):
            self.calls.append(kwargs)
            return self.result

        self.definition.handler = _handler
        return self

    def __exit__(self, *exc):
        self.definition.handler = self.original

    def assert_awaited_once(self):
        assert len(self.calls) == 1, self.calls


def _tool_events(events):
    from backend.response_events import ResponseEventType

    starts = [e for e in events if e.type == ResponseEventType.TOOL_START]
    results = [e for e in events if e.type == ResponseEventType.TOOL_RESULT]
    return starts, results


def test_any_model_openai_compatible_and_ollama_and_gemini_shapes():
    from backend.providers.base import ProviderStreamChunk
    from backend.response_events import FinishReason

    for provider_id in ("openrouter", "ollama", "gemini", "mistral"):
        calls = {"n": 0}

        async def fake_stream(*args, _pid=provider_id, _calls=calls, **kwargs):
            _calls["n"] += 1
            offered = [t["function"]["name"] for t in kwargs.get("tools") or []]
            assert offered == ["create_note"], (_pid, offered)
            if _calls["n"] == 1:
                # Ollama sends arguments as a dict; others as JSON text.
                arguments = ({"title": "Hi", "body": "Yo"}
                             if _pid == "ollama" else
                             json.dumps({"title": "Hi", "body": "Yo"}))
                yield ProviderStreamChunk(
                    tool_calls=[{"id": "call-1", "type": "function",
                                 "function": {"name": "create_note",
                                              "arguments": arguments}}],
                    finish_reason=FinishReason.TOOL, terminal=True)
            else:
                yield ProviderStreamChunk(text="Saved your note.",
                                          finish_reason=FinishReason.STOP,
                                          terminal=True)

        with _stub_tool("create_note",
                        {"ok": True, "note": {"id": "n1"}}):
            extra = ({"ollama_details": {"capabilities": ["tools"]}}
                     if provider_id == "ollama" else {})
            events = _collect(provider_id, fake_stream,
                              "Save a note about the dentist appointment",
                              **extra)
        starts, results = _tool_events(events)
        assert [s.metadata["name"] for s in starts] == ["create_note"], provider_id
        assert len(results) == 1 and not results[0].metadata["is_error"]


def test_non_tool_model_gets_structured_fallback():
    from backend.providers.base import ProviderStreamChunk
    from backend.response_events import FinishReason, ResponseEventType

    calls = {"n": 0}

    async def fake_stream(*args, **kwargs):
        calls["n"] += 1
        assert not kwargs.get("tools")  # no native tools for this model
        if calls["n"] == 1:
            system = " ".join(str(m.get("content") or "")
                              for m in kwargs["messages"])
            assert "sangam-tool" in system and "create_note" in system
            yield ProviderStreamChunk(
                text=('Saving it.\n```sangam-tool\n'
                      '{"tool": "create_note", "arguments": '
                      '{"title": "Hi", "body": "Yo"}}\n```'),
                finish_reason=FinishReason.STOP, terminal=True)
        else:
            yield ProviderStreamChunk(text="Saved your note.",
                                      finish_reason=FinishReason.STOP,
                                      terminal=True)

    with _stub_tool("create_note",
                    {"ok": True, "note": {"id": "n1"}}) as handler:
        events = _collect("openai", fake_stream,
                          "Save a note about the dentist appointment",
                          model_tools=False)
    handler.assert_awaited_once()
    starts, results = _tool_events(events)
    assert [s.metadata["name"] for s in starts] == ["create_note"]
    assert len(results) == 1
    visible = "".join(e.content or "" for e in events
                      if e.type == ResponseEventType.TEXT_DELTA)
    assert "sangam-tool" not in visible  # directive never shown raw
    assert "Saved your note." in visible


def test_anthropic_native_tool_use_beyond_charts():
    from backend.providers.anthropic import _ChartContinuation

    continuation = _ChartContinuation({"create_note"})
    frames = [
        {"type": "content_block_start", "index": 0,
         "content_block": {"type": "tool_use", "id": "toolu_1",
                           "name": "create_note", "input": {}}},
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "input_json_delta",
                   "partial_json": '{"title": "Hi", "body": "Yo"}'}},
        {"type": "content_block_stop", "index": 0},
    ]
    for frame in frames:
        continuation.accept(frame)
    blocks, calls = continuation.finish()
    assert calls[0]["function"]["name"] == "create_note"
    assert calls[0]["function"]["arguments"] == {"title": "Hi", "body": "Yo"}

    from backend.providers.anthropic import anthropic_chat_capabilities

    caps = anthropic_chat_capabilities("claude-sonnet-4-5")
    if caps.reasoning_efforts:
        assert caps.tools is True  # can drive Sangam tools, not charts only


def test_mock_provider_chat_tool_directive(monkeypatch):
    monkeypatch.setenv("TEST_MODE", "1")
    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    from backend.providers.mock_provider import MockProvider, mock_model_info
    from backend.response_events import FinishReason

    assert mock_model_info().capabilities.tools is True
    provider = MockProvider(MagicMock(), None)
    directive = ('Please do it {"tools": ['
                 '{"tool": "calendar_create_event", "arguments": '
                 '{"title": "Dentist", "starts_at": "2026-12-20T10:00:00"}},'
                 '{"tool": "create_artifact", "arguments": '
                 '{"title": "Flow", "type": "diagram", "content": "flowchart TD\\n A-->B"}}'
                 ']}')
    tools = [{"function": {"name": "calendar_create_event"}},
             {"function": {"name": "create_artifact"}}]

    async def _run(messages):
        return [chunk async for chunk in provider.stream_completion(
            "mock::smoke-test", messages, tools=tools)]

    chunks = asyncio.run(_run([{"role": "user", "content": directive}]))
    tool_calls = [tc for c in chunks for tc in (c.tool_calls or [])]
    assert [tc["function"]["name"] for tc in tool_calls] == [
        "calendar_create_event", "create_artifact"]
    assert chunks[-1].finish_reason == FinishReason.TOOL
    # After tool results, the mock answers in plain text (terminates).
    chunks = asyncio.run(_run([
        {"role": "user", "content": directive},
        {"role": "tool", "tool_call_id": "x", "content": "{}"},
    ]))
    assert not any(c.tool_calls for c in chunks)
    assert chunks[-1].finish_reason == FinishReason.STOP


def test_chat_delete_publish_spend_wait_for_approval(monkeypatch):
    """Delete/publish/spend in chat park in the approval tray; deny
    means the handler never runs, allow means it does."""
    import threading
    import time

    from backend.agent_runtime.approval import CHANNEL
    from backend.providers.base import ProviderStreamChunk
    from backend.response_events import FinishReason

    monkeypatch.setenv("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "10")

    def run_case(approve):
        calls = {"n": 0}

        async def fake_stream(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                yield ProviderStreamChunk(
                    tool_calls=[{"id": "pub-1", "type": "function",
                                 "function": {
                                     "name": "publish_artifact",
                                     "arguments": json.dumps(
                                         {"artifact_id": "art-1"})}}],
                    finish_reason=FinishReason.TOOL, terminal=True)
            else:
                yield ProviderStreamChunk(text="Okay.",
                                          finish_reason=FinishReason.STOP,
                                          terminal=True)

        def decide_later():
            for _ in range(100):
                pending = CHANNEL.pending(owner_id="owner-1",
                                          filter_owner=True)
                mine = [i for i in pending if i.tool == "publish_artifact"]
                if mine:
                    CHANNEL.decide(mine[0].id, approve, source="chat",
                                   owner_id="owner-1", filter_owner=True)
                    return
                time.sleep(0.05)

        thread = threading.Thread(target=decide_later, daemon=True)
        thread.start()
        with _stub_tool("publish_artifact",
                        {"ok": True, "page": {"id": "p1"}, "url": "/x",
                         "note": "n"}) as handler:
            events = _collect("openai", fake_stream,
                              "Publish this artifact as a page")
        thread.join(timeout=5)
        return events, handler

    events, handler = run_case(approve=False)
    assert handler.calls == []  # denied: never executed
    _, results = _tool_events(events)
    assert results and results[0].metadata["is_error"]

    events, handler = run_case(approve=True)
    assert len(handler.calls) == 1
    _, results = _tool_events(events)
    assert results and not results[0].metadata["is_error"]


def test_explicit_feature_request_not_hijacked_by_date_arithmetic():
    from types import SimpleNamespace

    from backend.capability_orchestration import capability_decide
    from backend.tools import registry as tool_registry

    guidance = SimpleNamespace(mode="conversational", intent=None)
    decision = capability_decide(
        "Please add to my calendar a dentist visit on 2026-12-20",
        tool_registry.get_enabled(), guidance)
    assert "calendar_create_event" in [t.name for t in decision.filtered_tools]
    assert "calculate_arithmetic" not in [t.name for t in decision.filtered_tools]
