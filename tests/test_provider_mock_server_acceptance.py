"""Provider mock-server acceptance (SG-0223, SG-0236, SG-0397, SG-0441; D-PROV2-1–D-PROV2-5).

Every capability is proven by an executed test against a LOCAL mock
provider server (stdlib http.server on 127.0.0.1) exercised through the
REAL adapter paths — no httpx patching, no SDK mocking, no litellm
mocking anywhere in this file. The server implements four wire shapes:

- OpenAI-compatible SSE (``POST /v1/chat/completions``, ``GET
  /v1/models``) — DeepSeek native (AsyncOpenAI), Together LiteLLM
  fallthrough, Groq GPT-OSS native, Gemini compat endpoint, NVIDIA
  native;
- Anthropic-style SSE (``POST /v1/messages``) — the native Messages
  path with thinking / input_json_delta frames;
- Ollama-style NDJSON (``POST /api/chat``, ``GET /api/tags``);
- Google-style error bodies on the compat endpoint.

Adapters reach the server by endpoint configuration only: registry
config copies with a mock ``api_base``/``model_endpoint``
(``dataclasses.replace``), monkeypatched ``settings.OLLAMA_BASE_URL`` /
``settings.NVIDIA_NIM_BASE_URL`` / ``gemini._GOOGLE_OPENAI_BASE_URL``,
and litellm's ``api_base`` kwarg. The server records every request so
tests assert wire payloads (reasoning effort, thinking display, auth
header shape).

No external network, no real credentials, no live provider is ever
called: live hosted-provider acceptance stays BLOCKED (see the rows'
decision text).
"""
from __future__ import annotations

import dataclasses
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.providers.base import ProviderConfig  # noqa: E402
from backend.response_events import Errteamstegory, normalize_error  # noqa: E402

CALC_TOOL = {
    "type": "function",
    "function": {
        "name": "calculate_arithmetic",
        "description": "Verify important arithmetic before reporting a result.",
        "parameters": {
            "type": "object",
            "properties": {"expression": {"type": "string"}},
            "required": ["expression"],
        },
    },
}


def _sse_bytes(*frames: dict) -> bytes:
    return ("".join(f"data: {json.dumps(frame)}\n\n" for frame in frames) + "data: [DONE]\n\n").encode()


def _chat_frame(choices=None, *, usage=None, model="fixture-model"):
    frame = {"id": "chatcmpl-fixture", "object": "chat.completion.chunk",
             "created": 0, "model": model}
    if choices is not None:
        frame["choices"] = choices
    if usage is not None:
        frame["usage"] = usage
    return frame


def _tool_call_frames(*, usage_on_finish: bool = False):
    """Two calculator calls, arguments split across SSE delta frames with
    interleaved indices — the SG-0223 wire shape.

    By default the usage rides a separate usage-only frame after the
    finish (the shape the DeepSeek/facade tests need to prove
    usage-after-finish handling). With ``usage_on_finish`` it rides
    the final choices-bearing frame instead: litellm's streaming
    handler swallows usage-only frames before its chunk builder, so
    a LiteLLM-path test with a separate usage frame falls through to
    a HuggingFace tokenizer download for usage calculation — blocked
    in the network-isolated runner. The merged shape keeps the same
    usage visible to the builder.
    """
    frames = [
        _chat_frame([{"index": 0, "delta": {"tool_calls": [
            {"index": 0, "id": "call_a", "type": "function",
             "function": {"name": "calculate_arithmetic", "arguments": '{"expr'}}]}}]),
        _chat_frame([{"index": 0, "delta": {"tool_calls": [
            {"index": 0, "function": {"arguments": 'ession": "2+3"}'}},
            {"index": 1, "id": "call_b", "type": "function",
             "function": {"name": "calculate_arithmetic", "arguments": '{"expression": '}}]}}]),
        _chat_frame([{"index": 0, "delta": {"tool_calls": [
            {"index": 1, "function": {"arguments": '"4*5"}'}}]},
            "finish_reason": "tool_calls"}],
            usage={"prompt_tokens": 11, "completion_tokens": 5, "total_tokens": 16}
            if usage_on_finish else None),
    ]
    if not usage_on_finish:
        frames.append(
            _chat_frame(usage={"prompt_tokens": 11, "completion_tokens": 5, "total_tokens": 16}))
    return frames


def _text_frames(text="The answer.", reasoning=None, *, model="fixture-model"):
    delta: dict = {}
    if reasoning is not None:
        delta["reasoning_content"] = reasoning
    if text is not None:
        delta["content"] = text
    return [
        _chat_frame([{"index": 0, "delta": delta, "finish_reason": None}], model=model),
        _chat_frame(
            [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            usage={"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13},
            model=model,
        ),
    ]


# ---------------------------------------------------------------------------
# Local mock provider server (D-PROV2-1)
# ---------------------------------------------------------------------------

class _MockProviderHandler(BaseHTTPRequestHandler):
    """Serves per-test scripts; every request is recorded for wire assertions."""

    requests: list[dict] = []
    # Chat Completions scripts: one script per POST, in request order.
    chat_scripts: list[list[dict]] = []
    chat_status: int = 200
    chat_error_body: dict | None = None
    # Anthropic Messages scripts.
    messages_scripts: list[list[dict]] = []
    messages_status: int = 200
    messages_error_body: dict | None = None
    # Ollama NDJSON scripts.
    ollama_scripts: list[list[dict]] = []
    ollama_status: int = 200
    # Catalog GETs.
    catalog_status: int = 200
    catalog_body: dict = {"data": [{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}]}

    def log_message(self, *args):  # silence stderr noise
        pass

    def _send(self, status, body, ctype="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self, body):
        _MockProviderHandler.requests.append({
            "method": self.command, "path": self.path,
            "headers": dict(self.headers), "body": body,
        })

    def do_GET(self):  # noqa: N802 - http.server naming
        self._record(None)
        if self.path in ("/v1/models", "/v1beta/models"):
            status = _MockProviderHandler.catalog_status
            payload = _MockProviderHandler.catalog_body
            if status != 200:
                self._send(status, json.dumps(payload).encode())
            else:
                self._send(200, json.dumps(payload).encode())
            return
        if self.path == "/api/tags":
            self._send(200, json.dumps({"models": [{"name": "llama3"}]}).encode())
            return
        self._send(404, b"{}")

    def do_POST(self):  # noqa: N802 - http.server naming
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw)
        except ValueError:
            body = {}
        self._record(body)
        if self.path in ("/v1/chat/completions", "/v1beta/openai/chat/completions"):
            if _MockProviderHandler.chat_status != 200:
                payload = _MockProviderHandler.chat_error_body or {}
                self._send(_MockProviderHandler.chat_status, json.dumps(payload).encode())
                return
            index = sum(1 for r in _MockProviderHandler.requests
                        if r["method"] == "POST" and r["path"] in (
                            "/v1/chat/completions", "/v1beta/openai/chat/completions"))
            scripts = _MockProviderHandler.chat_scripts
            frames = scripts[min(index - 1, len(scripts) - 1)] if scripts else _text_frames()
            self._send(200, _sse_bytes(*frames), "text/event-stream")
            return
        if self.path == "/v1/messages":
            if _MockProviderHandler.messages_status != 200:
                payload = _MockProviderHandler.messages_error_body or {}
                self._send(_MockProviderHandler.messages_status, json.dumps(payload).encode())
                return
            index = sum(1 for r in _MockProviderHandler.requests
                        if r["method"] == "POST" and r["path"] == "/v1/messages")
            scripts = _MockProviderHandler.messages_scripts
            frames = scripts[min(index - 1, len(scripts) - 1)] if scripts else []
            self._send(200, _sse_bytes(*frames), "text/event-stream")
            return
        if self.path == "/api/chat":
            if _MockProviderHandler.ollama_status != 200:
                self._send(_MockProviderHandler.ollama_status, b"{}")
                return
            index = sum(1 for r in _MockProviderHandler.requests
                        if r["method"] == "POST" and r["path"] == "/api/chat")
            scripts = _MockProviderHandler.ollama_scripts
            lines = scripts[min(index - 1, len(scripts) - 1)] if scripts else []
            body_bytes = "".join(json.dumps(line) + "\n" for line in lines).encode()
            self._send(200, body_bytes, "application/x-ndjson")
            return
        self._send(404, b"{}")


@pytest.fixture
def registered_together_model():
    """Pin the Together model metadata litellm needs for tool calls.

    litellm fetches its model-cost map from the network at import and
    falls back to a 728-entry backup JSON when offline — that backup
    predates meta-llama/Llama-3.3-70B-Instruct-Turbo, so in the
    network-blocked isolated runner ``get_model_info`` raises and
    TogetherAIConfig strips ``tools`` from the supported params
    (UnsupportedParamsError). Registering the entry here pins exactly
    the metadata the live map carries (function calling supported);
    the adapter and wire assertions do the rest of the proving.
    Restores the previous entry afterwards.
    """
    import litellm

    key = "together_ai/meta-llama/Llama-3.3-70B-Instruct-Turbo"
    previous = litellm.model_cost.get(key)
    litellm.register_model({key: {
        "max_tokens": 8192,
        "max_input_tokens": 128000,
        "max_output_tokens": 8192,
        "input_cost_per_token": 0.0,
        "output_cost_per_token": 0.0,
        "litellm_provider": "together_ai",
        "mode": "chat",
        "supports_function_calling": True,
        "supports_response_schema": True,
        "supports_tool_choice": True,
    }})
    try:
        yield
    finally:
        if previous is None:
            litellm.model_cost.pop(key, None)
        else:
            litellm.model_cost[key] = previous


@pytest.fixture
def mock_provider_server():
    _MockProviderHandler.requests = []
    _MockProviderHandler.chat_scripts = []
    _MockProviderHandler.chat_status = 200
    _MockProviderHandler.chat_error_body = None
    _MockProviderHandler.messages_scripts = []
    _MockProviderHandler.messages_status = 200
    _MockProviderHandler.messages_error_body = None
    _MockProviderHandler.ollama_scripts = []
    _MockProviderHandler.ollama_status = 200
    _MockProviderHandler.catalog_status = 200
    _MockProviderHandler.catalog_body = {"data": [{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}]}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockProviderHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def _config(provider_id, label, base, *, env_key, auth_type="bearer",
            auth_header_name="Authorization", extra_headers=None,
            json_path="data", id_field="id", local=False):
    return ProviderConfig(
        provider_id=provider_id, label=label, local=local, env_key_name=env_key,
        api_base=base + "/v1", model_endpoint=base + "/v1/models",
        auth_type=auth_type, auth_header_name=auth_header_name,
        extra_headers=extra_headers, json_path=json_path, id_field=id_field,
        litellm_prefix=f"{provider_id}/",
    )


def _chat_requests():
    return [r for r in _MockProviderHandler.requests
            if r["method"] == "POST" and r["path"] in ("/v1/chat/completions", "/v1beta/openai/chat/completions")]


def _messages_requests():
    return [r for r in _MockProviderHandler.requests
            if r["method"] == "POST" and r["path"] == "/v1/messages"]


# ---------------------------------------------------------------------------
# SG-0223 — streaming tool-input updates per provider shape
# ---------------------------------------------------------------------------

async def test_deepseek_native_tool_argument_deltas_accumulate(mock_provider_server):
    """SG-0223: DeepSeek native path — two tool calls whose arguments
    arrive split across SSE delta frames with interleaved indices
    accumulate to the exact arguments per index, in order, with usage
    arriving in the separate final chunk."""
    from backend.providers.openai_compatible import DeepSeekProvider

    _MockProviderHandler.chat_scripts = [_tool_call_frames()]
    provider = DeepSeekProvider(
        _config("deepseek", "DeepSeek", mock_provider_server, env_key="DEEPSEEK_API_KEY"),
        "fixture-key",
    )
    chunks = [chunk async for chunk in provider.stream_completion(
        "deepseek::deepseek/deepseek-flash", [{"role": "user", "content": "calc"}],
        temperature=0.7, reasoning_effort="none", api_key="fixture-key", tools=[CALC_TOOL])]
    tool_chunks = [chunk for chunk in chunks if chunk.tool_calls]
    assert len(tool_chunks) == 3
    # Reassemble per index exactly as the facade does.
    accumulated: dict[int, dict] = {}
    for chunk in tool_chunks:
        for tc in chunk.tool_calls:
            index = tc.get("index", 0)
            entry = accumulated.setdefault(index, {"id": None, "name": None, "arguments": ""})
            entry["id"] = tc.get("id") or entry["id"]
            entry["name"] = tc.get("function", {}).get("name") or entry["name"]
            entry["arguments"] += tc.get("function", {}).get("arguments") or ""
    assert [accumulated[i]["arguments"] for i in (0, 1)] == [
        '{"expression": "2+3"}', '{"expression": "4*5"}',
    ]
    assert accumulated[0]["id"] == "call_a" and accumulated[1]["id"] == "call_b"
    terminal = [chunk for chunk in chunks if chunk.terminal]
    assert len(terminal) == 1 and str(terminal[0].finish_reason) == "tool"
    usage = [chunk for chunk in chunks if chunk.usage]
    assert len(usage) == 1 and usage[0].usage.input_tokens == 11
    wire = _chat_requests()[0]["body"]
    assert wire["model"] == "deepseek-flash"
    assert wire["reasoning_effort"] == "none"
    assert wire["stream_options"] == {"include_usage": True}
    assert wire["tools"] == [CALC_TOOL]
    assert _chat_requests()[0]["headers"]["Authorization"] == "Bearer fixture-key"


async def test_together_litellm_fallthrough_tool_deltas(
        mock_provider_server, registered_together_model):
    """SG-0223: Together AI LiteLLM fallthrough — the same split-delta
    wire shape reaches the adapter through litellm.acompletion with
    api_base pointed at the mock server (real HTTP, no litellm mock)."""
    from backend.providers.openai_compatible import TogetherProvider

    _MockProviderHandler.chat_scripts = [_tool_call_frames(usage_on_finish=True)]
    provider = TogetherProvider(
        _config("together", "Together AI", mock_provider_server, env_key="TOGETHER_API_KEY"),
        "fixture-key",
    )
    chunks = [chunk async for chunk in provider.stream_completion(
        "together::together_ai/meta-llama/Llama-3.3-70B-Instruct-Turbo",
        [{"role": "user", "content": "calc"}],
        temperature=0.7, api_key="fixture-key", tools=[CALC_TOOL])]
    accumulated: dict[int, str] = {}
    for chunk in chunks:
        for tc in chunk.tool_calls or []:
            index = tc.get("index", 0)
            accumulated[index] = accumulated.get(index, "") + (tc.get("function", {}).get("arguments") or "")
    assert accumulated == {0: '{"expression": "2+3"}', 1: '{"expression": "4*5"}'}
    assert any(str(chunk.finish_reason) == "tool" for chunk in chunks if chunk.terminal)
    wire = _chat_requests()[0]["body"]
    # LiteLLM strips the provider prefix before sending: Together's
    # OpenAI-compatible API receives the bare model name.
    assert wire["model"] == "meta-llama/Llama-3.3-70B-Instruct-Turbo"
    assert wire["tools"] == [CALC_TOOL]


def _anthropic_chart_frames():
    return [
        {"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
        {"type": "content_block_start", "index": 0,
         "content_block": {"type": "thinking", "thinking": ""}},
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "thinking_delta", "thinking": "plan "}},
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "thinking_delta", "thinking": "the chart"}},
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "signature_delta", "signature": "sig-fixture"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1,
         "content_block": {"type": "tool_use", "id": "toolu_1", "name": "create_bar_chart", "input": {}}},
        {"type": "content_block_delta", "index": 1,
         "delta": {"type": "input_json_delta", "partial_json": '{"title": '}},
        {"type": "content_block_delta", "index": 1,
         "delta": {"type": "input_json_delta", "partial_json": '"Sales"}'}},
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"},
         "usage": {"output_tokens": 9}},
        {"type": "message_stop"},
    ]


async def test_anthropic_native_input_json_deltas_accumulate(mock_provider_server):
    """SG-0223 + SG-0236: Anthropic native path — input_json_delta
    fragments reassemble into the complete chart input, and the
    thinking deltas stream as separate reasoning."""
    from backend.providers.anthropic import AnthropicProvider
    from backend.tools.charts import CHART_TOOL_NAME

    _MockProviderHandler.messages_scripts = [_anthropic_chart_frames()]
    config = _config(
        "anthropic", "Anthropic", mock_provider_server, env_key="ANTHROPIC_API_KEY",
        auth_type="header", auth_header_name="x-api-key",
        extra_headers={"anthropic-version": "2023-06-01"},
    )
    provider = AnthropicProvider(config, "fixture-key")
    chart_fn = {"type": "function", "function": {
        "name": CHART_TOOL_NAME, "description": "bar chart",
        "parameters": {"type": "object", "properties": {"title": {"type": "string"}}}}}
    chunks = [chunk async for chunk in provider.stream_completion(
        "anthropic::anthropic/claude-sonnet-5-5", [{"role": "user", "content": "chart"}],
        temperature=0.7, reasoning_effort="medium", api_key="fixture-key",
        tools=[chart_fn], include_metadata=True)]
    assert "".join(chunk.reasoning or "" for chunk in chunks) == "plan the chart"
    tool_calls = [tc for chunk in chunks if chunk.tool_calls for tc in chunk.tool_calls]
    assert tool_calls == [{"index": 0, "id": "toolu_1", "function": {
        "name": "create_bar_chart", "arguments": {"title": "Sales"}}}]
    assert any(str(chunk.finish_reason) == "tool" for chunk in chunks if chunk.terminal)
    wire = _messages_requests()[0]["body"]
    assert wire["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert wire["output_config"] == {"effort": "medium"}
    assert wire["messages"] == [{"role": "user", "content": "chart"}]
    assert _messages_requests()[0]["headers"]["x-api-key"] == "fixture-key"


async def test_ollama_ndjson_tool_calls_normalize(mock_provider_server, monkeypatch):
    """SG-0223 + SG-0236: Ollama native NDJSON — dict arguments
    normalize to JSON strings, the thinking field streams as separate
    reasoning, and the done chunk reports a tool finish."""
    from backend.providers.ollama import OllamaProvider

    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", mock_provider_server)
    monkeypatch.setattr(settings, "OLLAMA_AUTO_START", False)
    _MockProviderHandler.ollama_scripts = [[
        {"model": "llama3", "message": {"role": "assistant", "content": "Hi", "thinking": "think "},
         "done": False},
        {"model": "llama3", "message": {"role": "assistant", "content": "",
         "tool_calls": [{"function": {"index": 0, "name": "calculate_arithmetic",
                                      "arguments": {"expression": "2+3"}}}]}, "done": False},
        {"model": "llama3", "message": {"role": "assistant", "content": ""},
         "done": True, "done_reason": "stop", "prompt_eval_count": 4, "eval_count": 2},
    ]]
    config = _config("ollama", "Ollama", mock_provider_server, env_key=None, local=True)
    provider = OllamaProvider(config, None)
    chunks = [chunk async for chunk in provider.stream_completion(
        "ollama::ollama/llama3", [{"role": "user", "content": "calc"}],
        temperature=0.7, reasoning_effort="medium", api_key=None, tools=[CALC_TOOL])]
    assert "".join(chunk.text or "" for chunk in chunks) == "Hi"
    assert "".join(chunk.reasoning or "" for chunk in chunks) == "think "
    tool_calls = [tc for chunk in chunks if chunk.tool_calls for tc in chunk.tool_calls]
    assert len(tool_calls) == 1
    assert tool_calls[0]["function"]["name"] == "calculate_arithmetic"
    assert tool_calls[0]["function"]["arguments"] == '{"expression": "2+3"}'
    terminal = [chunk for chunk in chunks if chunk.terminal]
    assert len(terminal) == 1 and str(terminal[0].finish_reason) == "tool"
    assert terminal[0].usage.input_tokens == 4 and terminal[0].usage.output_tokens == 2


async def test_facade_deepseek_tool_round_emits_input_events_and_executes(mock_provider_server, monkeypatch):
    """SG-0223 + SG-0441: the facade end-to-end over the mock server —
    two calculator calls publish TOOL_START / TOOL_INPUT_DELTA /
    TOOL_END in sequence with the accumulated arguments, both execute
    for real, and the usage-only chunk that follows the round-2 finish
    is emitted as a USAGE event (D-PROV2-5)."""
    import backend.providers as providers_module
    from backend.capability_orchestration import CapabilityDecision
    from backend.response_events import ResponseEventType
    from backend.tools.calculator import arithmetic_tool

    _MockProviderHandler.chat_scripts = [
        _tool_call_frames(),
        [
            _chat_frame([{"index": 0, "delta": {"content": "Done: 5 and 20."}, "finish_reason": None}]),
            _chat_frame([{"index": 0, "delta": {}, "finish_reason": "stop"}]),
            _chat_frame(usage={"prompt_tokens": 11, "completion_tokens": 5, "total_tokens": 16}),
        ],
    ]
    deepseek_config = _config(
        "deepseek", "DeepSeek", mock_provider_server, env_key="DEEPSEEK_API_KEY")
    real_get_config = providers_module.registry.get_config

    def _mock_get_config(provider_id):
        if provider_id == "deepseek":
            return deepseek_config
        return real_get_config(provider_id)

    decision = CapabilityDecision(
        capability_required="tool", tool_requirement="required",
        action_mode="execute", confidence="high",
        filtered_tools=[arithmetic_tool], reasoning="fixture")
    events = []
    with (patch.object(providers_module.registry, "get_config", _mock_get_config),
          patch.object(providers_module, "resolve_api_key", AsyncMock(return_value="fixture-key")),
          patch("backend.response_intelligence.capability_decide", return_value=decision)):
        async for event in providers_module.stream_response_events(
            "deepseek::deepseek/deepseek-flash",
            [{"role": "user", "content": "calculate 2+3 and 4*5"}],
            MagicMock(), reasoning_effort="none",
        ):
            events.append(event)
    starts = [e for e in events if e.type == ResponseEventType.TOOL_START]
    assert [e.metadata["name"] for e in starts] == ["calculate_arithmetic", "calculate_arithmetic"]
    deltas = [e for e in events if e.type == ResponseEventType.TOOL_INPUT_DELTA]
    assert [e.metadata["arguments"] for e in deltas] == [
        {"expression": "2+3"}, {"expression": "4*5"},
    ]
    assert len([e for e in events if e.type == ResponseEventType.TOOL_END]) == 2
    results = [e for e in events if e.type == ResponseEventType.TOOL_RESULT]
    assert len(results) == 2
    assert "5" in results[0].content and "20" in results[1].content
    # One USAGE event per round: the tool-call round's usage-only chunk
    # and the final round's — both must survive the facade.
    usage = [e for e in events if e.type == ResponseEventType.USAGE]
    assert len(usage) == 2 and all(u.usage.input_tokens == 11 for u in usage)
    assert events[-1].type == ResponseEventType.MESSAGE_END
    assert "".join(e.content or "" for e in events if e.type == ResponseEventType.TEXT_DELTA) == "Done: 5 and 20."


# ---------------------------------------------------------------------------
# SG-0236 — reasoning summaries per provider shape
# ---------------------------------------------------------------------------

async def test_deepseek_reasoning_content_stays_separate_from_text(mock_provider_server):
    """SG-0236: DeepSeek reasoning_content deltas stream as separate
    reasoning, never mixed into text; the wire effort is recorded."""
    from backend.providers.openai_compatible import DeepSeekProvider

    # Reasoning and text arrive in separate delta frames on the wire —
    # reasoning first, then content — so the adapter must keep them apart.
    _MockProviderHandler.chat_scripts = [[
        _chat_frame([{"index": 0, "delta": {"reasoning_content": "Considering "},
                      "finish_reason": None}], model="deepseek-flash"),
        _chat_frame([{"index": 0, "delta": {"reasoning_content": "carefully."},
                      "finish_reason": None}], model="deepseek-flash"),
        _chat_frame([{"index": 0, "delta": {"content": "The answer."},
                      "finish_reason": None}], model="deepseek-flash"),
        _chat_frame([{"index": 0, "delta": {}, "finish_reason": "stop"}],
                    usage={"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13},
                    model="deepseek-flash"),
    ]]
    provider = DeepSeekProvider(
        _config("deepseek", "DeepSeek", mock_provider_server, env_key="DEEPSEEK_API_KEY"),
        "fixture-key",
    )
    chunks = [chunk async for chunk in provider.stream_completion(
        "deepseek::deepseek/deepseek-flash", [{"role": "user", "content": "think"}],
        temperature=0.7, reasoning_effort="max", api_key="fixture-key", include_metadata=True)]
    assert "".join(chunk.reasoning or "" for chunk in chunks) == "Considering carefully."
    assert "".join(chunk.text or "" for chunk in chunks) == "The answer."
    assert all(not (chunk.text and chunk.reasoning) for chunk in chunks)
    wire = _chat_requests()[0]["body"]
    assert wire["reasoning_effort"] == "max"


async def test_deepseek_reasoning_never_leaks_into_plain_text(mock_provider_server):
    """SG-0236 + SG-0239/SG-0498: with include_metadata off, the adapter
    yields typed chunks; reasoning stays in the .reasoning field and
    never folds into the .text channel that string callers read."""
    from backend.providers.openai_compatible import DeepSeekProvider

    _MockProviderHandler.chat_scripts = [[
        _chat_frame([{"index": 0, "delta": {"reasoning_content": "Considering "},
                      "finish_reason": None}], model="deepseek-flash"),
        _chat_frame([{"index": 0, "delta": {"content": "The answer."},
                      "finish_reason": None}], model="deepseek-flash"),
        _chat_frame([{"index": 0, "delta": {}, "finish_reason": "stop"}],
                    usage={"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13},
                    model="deepseek-flash"),
    ]]
    provider = DeepSeekProvider(
        _config("deepseek", "DeepSeek", mock_provider_server, env_key="DEEPSEEK_API_KEY"),
        "fixture-key",
    )
    chunks = [chunk async for chunk in provider.stream_completion(
        "deepseek::deepseek/deepseek-flash", [{"role": "user", "content": "think"}],
        temperature=0.7, reasoning_effort="max", api_key="fixture-key")]
    assert "".join(chunk.text or "" for chunk in chunks) == "The answer."
    assert all("Considering" not in (chunk.text or "") for chunk in chunks)
    # The reasoning was received — just kept separate from the text.
    assert any(chunk.reasoning == "Considering " for chunk in chunks)


async def test_anthropic_redacted_thinking_yields_no_reasoning(mock_provider_server):
    """SG-0236: a redacted thinking block (summary-only display with no
    summary text) yields no reasoning chunk; the reply text still flows."""
    from backend.providers.anthropic import AnthropicProvider

    _MockProviderHandler.messages_scripts = [[
        {"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
        {"type": "content_block_start", "index": 0,
         "content_block": {"type": "redacted_thinking", "data": "redacted"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1,
         "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 1,
         "delta": {"type": "text_delta", "text": "Reply"}},
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
         "usage": {"output_tokens": 4}},
        {"type": "message_stop"},
    ]]
    config = _config(
        "anthropic", "Anthropic", mock_provider_server, env_key="ANTHROPIC_API_KEY",
        auth_type="header", auth_header_name="x-api-key",
        extra_headers={"anthropic-version": "2023-06-01"},
    )
    provider = AnthropicProvider(config, "fixture-key")
    chunks = [chunk async for chunk in provider.stream_completion(
        "anthropic::anthropic/claude-sonnet-5-5", [{"role": "user", "content": "hi"}],
        temperature=0.7, reasoning_effort="medium", api_key="fixture-key", include_metadata=True)]
    assert all(chunk.reasoning is None for chunk in chunks)
    assert "".join(chunk.text or "" for chunk in chunks) == "Reply"


async def test_groq_reasoning_suppressed(mock_provider_server):
    """SG-0236: Groq GPT-OSS — a frame carrying reasoning_content yields
    no reasoning chunk (reasoning is suppressed), text still flows,
    and the x_groq usage is kept."""
    from backend.providers.openai_compatible import GroqProvider

    _MockProviderHandler.chat_scripts = [[
        _chat_frame([{"index": 0, "delta": {"reasoning_content": "Hidden", "content": "Reply"},
                      "finish_reason": None}], model="openai/gpt-oss-20b"),
        {"id": "c1", "object": "chat.completion.chunk", "created": 0, "model": "openai/gpt-oss-20b",
         "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
         "x_groq": {"usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}}},
    ]]
    provider = GroqProvider(
        _config("groq", "Groq", mock_provider_server, env_key="GROQ_API_KEY"),
        "fixture-key",
    )
    chunks = [chunk async for chunk in provider.stream_completion(
        "groq/openai/gpt-oss-20b", [{"role": "user", "content": "Hello"}],
        temperature=0.5, max_tokens=1024, reasoning_effort="medium", api_key="fixture-key")]
    assert [chunk.text for chunk in chunks if chunk.text] == ["Reply"]
    assert all(chunk.reasoning is None for chunk in chunks)
    terminal = [chunk for chunk in chunks if chunk.terminal]
    assert len(terminal) == 1 and terminal[0].usage.input_tokens == 7
    wire = _chat_requests()[0]["body"]
    assert wire["include_reasoning"] is False
    assert wire["reasoning_effort"] == "medium"


async def test_mistral_thinking_blocks_become_reasoning(mock_provider_server):
    """SG-0236: Mistral native path — thinking blocks inside the content
    array stream as separate reasoning chunks."""
    from backend.providers.openai_compatible import MistralProvider

    _MockProviderHandler.chat_scripts = [[
        _chat_frame([{"index": 0, "delta": {"content": [
            {"type": "thinking", "thinking": [{"type": "text", "text": "consider "}]},
            {"type": "text", "text": "Answer"}]}, "finish_reason": None}], model="mistral-large-latest"),
        _chat_frame([{"index": 0, "delta": {}, "finish_reason": "stop"}],
                    usage={"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
                    model="mistral-large-latest"),
    ]]
    provider = MistralProvider(
        _config("mistral", "Mistral", mock_provider_server, env_key="MISTRAL_API_KEY"),
        "fixture-key",
    )
    chunks = [chunk async for chunk in provider.stream_completion(
        "mistral::mistral/mistral-large-latest", [{"role": "user", "content": "Hello"}],
        temperature=0.7, reasoning_effort="medium", api_key="fixture-key")]
    assert "".join(chunk.reasoning or "" for chunk in chunks) == "consider "
    assert "".join(chunk.text or "" for chunk in chunks) == "Answer"
    assert all(not (chunk.text and chunk.reasoning) for chunk in chunks)


async def test_gemini_compat_reasoning_content_separate(mock_provider_server, monkeypatch):
    """SG-0236: Gemini compat endpoint — reasoning_content deltas stream
    as separate reasoning, never mixed into text."""
    from backend.providers import gemini as gemini_module
    from backend.providers.gemini import GeminiProvider

    monkeypatch.setattr(gemini_module, "_GOOGLE_OPENAI_BASE_URL", mock_provider_server + "/v1beta/openai/")
    _MockProviderHandler.chat_scripts = [
        _text_frames(text="Reply", reasoning="Hidden", model="gemini-4-carbon"),
    ]
    provider = GeminiProvider(
        _config("gemini", "Gemini", mock_provider_server, env_key="GEMINI_API_KEY"),
        "fixture-key",
    )
    chunks = [chunk async for chunk in provider.stream_completion(
        "gemini::gemini/gemini-4-carbon", [{"role": "user", "content": "Hello"}],
        temperature=0.7, reasoning_effort="medium", api_key="fixture-key", include_metadata=True)]
    assert "".join(chunk.reasoning or "" for chunk in chunks) == "Hidden"
    assert "".join(chunk.text or "" for chunk in chunks) == "Reply"
    wire = _chat_requests()[0]["body"]
    assert wire["reasoning_effort"] == "medium"


# ---------------------------------------------------------------------------
# SG-0397 — invalid API key detection per provider's auth-error shape
# ---------------------------------------------------------------------------

_AUTH_SHAPES = [
    pytest.param(
        "deepseek", "DEEPSEEK_API_KEY",
        {"error": {"code": "invalid_api_key", "message": "Incorrect API key provided",
                   "type": "invalid_request_error"}},
        "invalid_api_key", id="openai-compatible",
    ),
    pytest.param(
        "anthropic", "ANTHROPIC_API_KEY",
        {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}},
        "authentication_error", id="anthropic",
    ),
    pytest.param(
        "gemini", "GEMINI_API_KEY",
        {"error": {"code": 401, "message": "API key not valid. Please pass a valid API key.",
                   "status": "UNAUTHENTICATED"}},
        "UNAUTHENTICATED", id="google",
    ),
    pytest.param(
        "nvidia", "NVIDIA_NIM_API_KEY",
        {"error": {"code": "invalid_api_key", "message": "Invalid API key"}},
        "invalid_api_key", id="nvidia-403",
    ),
]


@pytest.mark.parametrize(("provider_id", "env_key", "error_body", "provider_code"), _AUTH_SHAPES)
async def test_probe_detects_rejected_key_per_provider_shape(
        mock_provider_server, provider_id, env_key, error_body, provider_code):
    """SG-0397: the probe classifies each provider's real 401/403 body
    as invalid_key with the vendor's own error code, and a 200 as valid."""
    from backend.providers.model_discovery import probe_provider_key

    status = 403 if provider_id == "nvidia" else 401
    _MockProviderHandler.catalog_status = status
    _MockProviderHandler.catalog_body = error_body
    auth_type = "header" if provider_id in {"anthropic", "gemini"} else "bearer"
    auth_header = {"anthropic": "x-api-key", "gemini": "x-goog-api-key"}.get(provider_id, "Authorization")
    config = _config(provider_id, provider_id, mock_provider_server, env_key=env_key,
                     auth_type=auth_type, auth_header_name=auth_header)
    result = await probe_provider_key("bad-key", config)
    assert result.outcome == "invalid_key"
    assert result.http_status == status
    assert result.provider_code == provider_code
    if provider_id == "anthropic":
        assert _MockProviderHandler.requests[0]["headers"]["x-api-key"] == "bad-key"
    elif provider_id == "gemini":
        assert _MockProviderHandler.requests[0]["headers"]["x-goog-api-key"] == "bad-key"
    else:
        assert _MockProviderHandler.requests[0]["headers"]["Authorization"] == "Bearer bad-key"

    _MockProviderHandler.catalog_status = 200
    _MockProviderHandler.catalog_body = {"data": [{"id": "model-a"}]}
    result = await probe_provider_key("good-key", config)
    assert result.outcome == "valid" and result.http_status == 200


async def test_catalog_fetch_returns_empty_and_not_incomplete_on_rejected_key(mock_provider_server):
    """SG-0397: a 401 catalog fetch returns [] and — unlike a
    non-auth failure — does NOT mark the provider incomplete."""
    from backend.providers.model_discovery import fetch_models_from_provider

    _MockProviderHandler.catalog_status = 401
    _MockProviderHandler.catalog_body = {"error": {"code": "invalid_api_key", "message": "bad key"}}
    config = _config("deepseek", "DeepSeek", mock_provider_server, env_key="DEEPSEEK_API_KEY")
    incomplete: set[str] = set()
    models = await fetch_models_from_provider("bad-key", config, incomplete=incomplete)
    assert models == [] and "deepseek" not in incomplete

    _MockProviderHandler.catalog_status = 404
    _MockProviderHandler.catalog_body = {"error": {"code": "not_found", "message": "nope"}}
    models = await fetch_models_from_provider("bad-key", config, incomplete=incomplete)
    assert models == [] and "deepseek" in incomplete


async def test_stream_401_classifies_as_authentication_error(mock_provider_server, monkeypatch):
    """SG-0397: a rejected key on the stream path classifies as
    AUTHENTICATION_ERROR (non-retryable) for the OpenAI-compatible and
    Anthropic shapes, and NVIDIA raises its explicit invalid-key error."""
    from backend.providers.anthropic import AnthropicProvider
    from backend.providers.nvidia import NVIDIAProvider
    from backend.providers.openai_compatible import DeepSeekProvider

    # OpenAI-compatible shape.
    _MockProviderHandler.chat_status = 401
    _MockProviderHandler.chat_error_body = {"error": {
        "code": "invalid_api_key", "message": "Incorrect API key provided",
        "type": "invalid_request_error"}}
    provider = DeepSeekProvider(
        _config("deepseek", "DeepSeek", mock_provider_server, env_key="DEEPSEEK_API_KEY"),
        "bad-key",
    )
    with pytest.raises(Exception) as excinfo:
        async for _ in provider.stream_completion(
            "deepseek::deepseek/deepseek-flash", [{"role": "user", "content": "hi"}],
            temperature=0.7, reasoning_effort="none", api_key="bad-key", tools=[CALC_TOOL]):
            pass
    error = normalize_error(excinfo.value, provider="deepseek")
    assert error.category == Errteamstegory.AUTHENTICATION_ERROR
    assert error.retryable is False
    assert "API key" in error.message

    # Anthropic shape.
    _MockProviderHandler.messages_status = 401
    _MockProviderHandler.messages_error_body = {"type": "error", "error": {
        "type": "authentication_error", "message": "invalid x-api-key"}}
    config = _config(
        "anthropic", "Anthropic", mock_provider_server, env_key="ANTHROPIC_API_KEY",
        auth_type="header", auth_header_name="x-api-key",
        extra_headers={"anthropic-version": "2023-06-01"},
    )
    provider = AnthropicProvider(config, "bad-key")
    with pytest.raises(Exception) as excinfo:
        async for _ in provider.stream_completion(
            "anthropic::anthropic/claude-sonnet-5-5", [{"role": "user", "content": "hi"}],
            temperature=0.7, reasoning_effort="medium", api_key="bad-key", include_metadata=True):
            pass
    error = normalize_error(excinfo.value, provider="anthropic")
    assert error.category == Errteamstegory.AUTHENTICATION_ERROR
    assert error.retryable is False

    # NVIDIA shape: an explicit invalid-key message, not a bare status.
    monkeypatch.setattr(settings, "NVIDIA_NIM_BASE_URL", mock_provider_server + "/v1")
    _MockProviderHandler.chat_status = 403
    _MockProviderHandler.chat_error_body = {"error": {"code": "invalid_api_key", "message": "bad key"}}
    provider = NVIDIAProvider(
        _config("nvidia", "NVIDIA NIM", mock_provider_server, env_key="NVIDIA_NIM_API_KEY"),
        "bad-key",
    )
    with pytest.raises(RuntimeError, match="API key is invalid or expired"):
        async for _ in provider.stream_completion(
            "nvidia::nvidia_nim/nim-llama-3-1-8b", [{"role": "user", "content": "hi"}],
            temperature=0.7, api_key="bad-key", include_metadata=True):
            pass


# ---------------------------------------------------------------------------
# SG-0397 — refresh endpoint surfaces the rejected key (D-PROV2-4)
# ---------------------------------------------------------------------------

def _bind_test_engine(tmp_path) -> None:
    from backend.database import reset_engine_for_testing

    test_db = tmp_path / "test.db"
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{test_db.as_posix()}"
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL), "SAFETY ABORT"


@pytest.fixture
async def app_client(tmp_path):
    from httpx import ASGITransport, AsyncClient

    from backend.database import Base, get_engine
    from backend.main import create_app

    _bind_test_engine(tmp_path)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await engine.dispose()


@pytest.fixture
async def auth_app_client(app_client):
    resp = await app_client.post(
        "/api/auth/register",
        json={"username": "tester", "password": "Password123"},
    )
    assert resp.status_code == 201, resp.text
    csrf = app_client.cookies.get("sangam_csrf")
    if csrf:
        app_client.headers["X-CSRF-Token"] = csrf
    return app_client


async def test_refresh_endpoint_reports_rejected_key(mock_provider_server, auth_app_client):
    """SG-0397: refresh with a rejected DeepSeek key returns
    success=False + key_invalid=True instead of the old silent
    success=True count=0; a valid key refreshes normally."""
    import backend.providers as providers_module

    deepseek_config = _config(
        "deepseek", "DeepSeek", mock_provider_server, env_key="DEEPSEEK_API_KEY")
    real_get_config = providers_module.registry.get_config

    def _mock_get_config(provider_id):
        if provider_id == "deepseek":
            return deepseek_config
        return real_get_config(provider_id)

    with (patch.object(providers_module.registry, "get_config", _mock_get_config),
          patch("backend.llm.resolve_api_key", AsyncMock(return_value="bad-key"))):
        _MockProviderHandler.catalog_status = 401
        _MockProviderHandler.catalog_body = {"error": {
            "code": "invalid_api_key", "message": "Incorrect API key provided"}}
        rejected = await auth_app_client.get("/api/settings/providers/deepseek/models/refresh")
        assert rejected.status_code == 200, rejected.text
        payload = rejected.json()
        assert payload["success"] is False and payload["key_invalid"] is True
        assert payload["count"] == 0 and payload["models"] == []

        _MockProviderHandler.catalog_status = 200
        _MockProviderHandler.catalog_body = {"data": [
            {"id": "deepseek-chat"}, {"id": "deepseek-reasoner"},
        ]}
        ok = await auth_app_client.get("/api/settings/providers/deepseek/models/refresh")
        assert ok.status_code == 200, ok.text
        payload = ok.json()
        assert payload["success"] is True and payload["key_invalid"] is False
        assert payload["count"] == 2
