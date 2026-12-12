"""
Anthropic provider implementation.
"""
import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx
from backend.http_client import async_client

from backend.response_events import FinishReason, ModelCapabilities, normalize_finish_reason, normalize_usage

from .base import BaseProvider, ModelInfo, ProviderStreamChunk, iter_json_sse, parse_litellm_stream_chunk
from .resilience import (
    CATALOG_FETCH_TIMEOUT_SECONDS,
    provider_stream_connect_timeout,
    provider_stream_timeout,
)


def __getattr__(name: str) -> Any:
    """OPT-3 (D-OPT3-1): lazy ``litellm`` attribute (PEP 562).

    ``litellm`` (~1.7 s to import) is no longer imported at module top
    level, so startup does not pay for it; it is imported on first use
    inside ``stream_completion``. This hook keeps the
    ``backend.providers.anthropic.litellm`` attribute resolvable for
    callers/tests that patch ``litellm.acompletion`` through this module.
    """
    if name == "litellm":
        import litellm

        globals()["litellm"] = litellm
        return litellm
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_FIXED_SAMPLING_MODELS = frozenset({
    "claude-opus-4-7", "claude-opus-4-8", "claude-opus-5", "claude-opus-5-5",
    "claude-sonnet-5", "claude-sonnet-5-5", "claude-haiku-5-5",
    "claude-fable-5", "claude-fable-5-1", "claude-fable-5-2",
    "claude-mythos-preview", "claude-mythos-5", "claude-mythos-5-1", "claude-mythos-5-2",
})


_ADAPTIVE_CHAT_MODELS = frozenset({"claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"})
_ADAPTIVE_CHAT_CONTEXT_WINDOW = 1_000_000
_ADAPTIVE_CHAT_OUTPUT_LIMIT = 128_000
_ADAPTIVE_CHAT_DEFAULT_OUTPUT = 4_096
_ADAPTIVE_EFFORTS = {"low": "low", "medium": "medium", "high": "high", "extra_high": "xhigh", "max": "max"}


def _claude_status_error(response: httpx.Response, status: int) -> httpx.HTTPStatusError:
    # Keep error parsing independent of Anthropic's unread response body.
    return httpx.HTTPStatusError(
        f"Claude returned an error ({status})",
        request=response.request, response=httpx.Response(status, request=response.request),
    )


def _claude_model_name(model_id: str) -> str:
    return model_id.removeprefix("anthropic::").removeprefix("anthropic/")


def _claude_family(model_id: str) -> str:
    return re.sub(r"-[0-9]{8}$", "", _claude_model_name(model_id))


def anthropic_prefers_default_sampling(model_id: str) -> bool:
    """Identify Claude models that reject custom sampling at the API version in use."""
    return _claude_family(model_id) in _FIXED_SAMPLING_MODELS


def anthropic_chat_efforts(model_id: str) -> dict[str, str]:
    return _ADAPTIVE_EFFORTS if _claude_family(model_id) in _ADAPTIVE_CHAT_MODELS else {}


def anthropic_chat_context_window(model_id: str, catalog_limit: int | None = None) -> int | None:
    if _claude_family(model_id) in _ADAPTIVE_CHAT_MODELS:
        return min(catalog_limit or _ADAPTIVE_CHAT_CONTEXT_WINDOW, _ADAPTIVE_CHAT_CONTEXT_WINDOW)
    return catalog_limit


def anthropic_chat_output_limit(model_id: str, catalog_limit: int | None = None) -> int | None:
    if _claude_family(model_id) in _ADAPTIVE_CHAT_MODELS:
        return min(catalog_limit or _ADAPTIVE_CHAT_OUTPUT_LIMIT, _ADAPTIVE_CHAT_OUTPUT_LIMIT)
    return catalog_limit


def anthropic_chat_auto_reply_tokens(model_id: str) -> int | None:
    return _ADAPTIVE_CHAT_DEFAULT_OUTPUT if _claude_family(model_id) in _ADAPTIVE_CHAT_MODELS else None


def anthropic_chat_capabilities(
    model_id: str, current: ModelCapabilities | None = None,
) -> ModelCapabilities:
    capabilities = current or ModelCapabilities()
    if anthropic_prefers_default_sampling(model_id):
        capabilities.temperature_adjustable = False
    if efforts := anthropic_chat_efforts(model_id):
        capabilities.reasoning = True
        capabilities.reasoning_efforts = list(efforts)
        # P9-AGENT-LIVE: native Claude tool use covers every offered
        # Sangam tool, not charts only.
        capabilities.tools = True
        capabilities.chart_tools = True
    capabilities.max_output_tokens = anthropic_chat_output_limit(model_id, capabilities.max_output_tokens)
    capabilities.auto_reply_tokens = anthropic_chat_auto_reply_tokens(model_id)
    return capabilities


def _native_messages(messages: list[dict]) -> list[dict] | None:
    packed: list[dict] = []
    previous_role = None
    for message in messages:
        role = message.get("role")
        if role == "tool" and previous_role in {"assistant", "tool"}:
            block = {
                "type": "tool_result", "tool_use_id": message["tool_call_id"],
                "content": message["content"], "is_error": bool(message.get("is_error")),
            }
            if previous_role == "tool":
                packed[-1]["content"].append(block)
            else:
                packed.append({"role": "user", "content": [block]})
        elif role == "assistant" and message.get("native_assistant_blocks"):
            packed.append({"role": "assistant", "content": message["native_assistant_blocks"]})
        elif role in {"user", "assistant", "system"} and isinstance(message.get("content"), str) and not (
            message.get("content_parts") or message.get("tool_calls")
        ):
            if role != "system":
                packed.append({"role": role, "content": message["content"]})
        else:
            return None
        previous_role = role
    return packed


class _ChartContinuation:
    """Reassemble content blocks for one server-owned Claude tool round.

    P9-AGENT-LIVE: ``tool_name`` is the set of offered tool names
    (a single string still works for the chart-only callers/tests).
    """

    def __init__(self, tool_name):
        self.tool_name = tool_name
        self.pending: dict[int, dict] = {}
        self.completed: dict[int, dict] = {}
        self.partial_inputs: dict[int, list[str]] = {}

    def accept(self, frame: dict) -> None:
        event = frame["type"]
        index = frame.get("index")
        if type(index) is not int or index < 0:
            raise ValueError("Claude returned an invalid content block index")
        if event == "content_block_start":
            if index in self.pending or index in self.completed:
                raise ValueError("Claude repeated a content block")
            self.pending[index] = dict(frame["content_block"])
            return
        if index not in self.pending:
            raise ValueError("Claude returned a delta for a closed content block")
        block = self.pending[index]
        if event == "content_block_delta":
            delta = frame["delta"]
            delta_type = delta.get("type")
            if delta_type == "input_json_delta" and block.get("type") == "tool_use":
                self.partial_inputs.setdefault(index, []).append(delta["partial_json"])
            elif delta_type == "signature_delta" and block.get("type") == "thinking":
                block["signature"] = delta["signature"]
            elif delta_type in {"thinking_delta", "text_delta"}:
                field = delta_type.removesuffix("_delta")
                if block.get("type") != field:
                    raise ValueError("Claude returned a delta for the wrong content block type")
                block[field] = block.get(field, "") + delta[field]
            elif delta_type == "citations_delta" and block.get("type") == "text":
                if block.get("citations") is None:
                    block["citations"] = []
                block["citations"].append(delta["citation"])
            else:
                raise ValueError("Claude returned an unsupported tool-round delta")
            return
        if parts := self.partial_inputs.pop(index, None):
            block["input"] = json.loads("".join(parts))
        self.completed[index] = self.pending.pop(index)

    def finish(self) -> tuple[list[dict], list[dict]]:
        if self.pending:
            raise ValueError("Claude closed the tool round before all blocks ended")
        blocks = [block for _, block in sorted(self.completed.items())]
        tool_calls = []
        ids = set()
        for block in blocks:
            match block.get("type"):
                case "thinking":
                    if not block.get("signature"):
                        raise ValueError("Claude did not sign a thinking block")
                case "redacted_thinking":
                    if not block.get("data"):
                        raise ValueError("Claude returned an incomplete redacted thinking block")
                case "tool_use":
                    name, call_id, arguments = block.get("name"), block.get("id"), block.get("input")
                    offered = {self.tool_name} if isinstance(self.tool_name, str) else set(self.tool_name)
                    if name not in offered or not isinstance(call_id, str) or not call_id or call_id in ids:
                        raise ValueError("Claude requested an unavailable tool")
                    if not isinstance(arguments, dict):
                        raise ValueError("Claude returned invalid tool input")
                    ids.add(call_id)
                    tool_calls.append({"index": len(tool_calls), "id": call_id,
                                       "function": {"name": name, "arguments": arguments}})
                case "text":
                    pass
                case _:
                    raise ValueError("Claude returned an unsupported tool-round block")
        if not tool_calls:
            raise ValueError("Claude returned a tool stop without a tool request")
        return blocks, tool_calls


async def _claude_stream_chunks(
    response: httpx.Response, *, chart_tool_name=None,
) -> AsyncIterator[ProviderStreamChunk]:
    usage: dict = {}
    stop_reason = None
    continuation = _ChartContinuation(chart_tool_name) if chart_tool_name else None
    async for frame in iter_json_sse(response):
        event = frame.get("type")
        # P6-C: a malformed frame shape is an honest protocol error,
        # never a KeyError/AttributeError leaking out of the adapter.
        def _sub(key: str, _frame=frame, _event=event) -> dict:
            value = _frame.get(key)
            if not isinstance(value, dict):
                raise RuntimeError(  # noqa: TRY004 — honest provider error, not a type bug
                    f"Claude returned a malformed {_event} stream frame")
            return value

        if event == "message_start":
            start_usage = _sub("message").get("usage") or {}
            if isinstance(start_usage, dict):
                usage.update(start_usage)
        elif event == "message_delta":
            delta_usage = frame.get("usage") or {}
            if isinstance(delta_usage, dict):
                usage.update(delta_usage)
            stop_reason = _sub("delta").get("stop_reason") or stop_reason
        elif event in {"content_block_start", "content_block_delta"}:
            if continuation is not None:
                continuation.accept(frame)
            block = frame.get("content_block") or frame.get("delta") or {}
            if not isinstance(block, dict):
                raise RuntimeError(  # noqa: TRY004 — honest provider error
                    f"Claude returned a malformed {event} stream frame")
            if block.get("type") in {"text", "text_delta"} and isinstance(block.get("text"), str) and block["text"]:
                yield ProviderStreamChunk(text=block["text"])
            elif block.get("type") in {"thinking", "thinking_delta"} and isinstance(block.get("thinking"), str) and block["thinking"]:
                yield ProviderStreamChunk(reasoning=block["thinking"])
        elif event == "content_block_stop" and continuation is not None:
            continuation.accept(frame)
        elif event == "error":
            code = _sub("error").get("type")
            status = {"overloaded_error": 529, "api_error": 500, "rate_limit_error": 429}.get(code, 400)
            raise _claude_status_error(response, status)
        elif event == "message_stop":
            if not stop_reason:
                break
            if isinstance(usage.get("input_tokens"), int):
                usage["input_tokens"] += sum(
                    v for v in (usage.get("cache_creation_input_tokens"),
                                usage.get("cache_read_input_tokens"))
                    if isinstance(v, int))
            if isinstance(usage.get("cache_read_input_tokens"), int):
                usage["input_tokens_details"] = {"cached_tokens": usage["cache_read_input_tokens"]}
            details = usage.get("output_tokens_details")
            if not isinstance(details, dict):
                details = {}
            if isinstance(details.get("thinking_tokens"), int):
                usage["output_tokens_details"] = {"reasoning_tokens": details["thinking_tokens"]}
            reason = (
                FinishReason.CONTENT_FILTER if stop_reason == "refusal"
                else FinishReason.STOP if stop_reason == "stop_sequence"
                else normalize_finish_reason(stop_reason)
            )
            if reason == FinishReason.TOOL:
                if continuation is None:
                    raise ValueError("Claude requested a tool that was not offered")
                blocks, tool_calls = continuation.finish()
            else:
                blocks, tool_calls = None, None
            yield ProviderStreamChunk(finish_reason=reason, usage=normalize_usage(usage), terminal=True,
                                      tool_calls=tool_calls, native_assistant_blocks=blocks)
            return
    raise httpx.RemoteProtocolError("Claude connection closed before the reply ended")


class AnthropicProvider(BaseProvider):
    """Stream Claude Messages for verified text models and use LiteLLM for other calls."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        # Use validated API key from base class
        effective_key = api_key or self.api_key
        if not effective_key:
            return []

        headers = self.prepare_headers(effective_key)
        models = []

        async with async_client(timeout=CATALOG_FETCH_TIMEOUT_SECONDS) as client:
            try:
                # Anthropic uses a different endpoint format
                url = "https://api.anthropic.com/v1/models"
                response = await client.get(url, headers=headers)
                response.raise_for_status()
                payload = response.json()

                for entry in payload.get("data", []) or []:
                    if not isinstance(entry, dict):
                        continue

                    raw_id = entry.get("id")
                    if not raw_id or not isinstance(raw_id, str):
                        continue

                    model_id = raw_id
                    if model_id.startswith("models/"):
                        model_id = model_id[len("models/"):]

                    if model_id.startswith("claude"):
                        name = model_id
                        litellm_id = f"anthropic/{model_id}"
                        models.append(ModelInfo(
                            id=f"anthropic::{litellm_id}",
                            name=name,
                            provider_id="anthropic",
                            provider_label="Anthropic",
                            litellm_id=litellm_id,
                            capabilities=anthropic_chat_capabilities(model_id),
                        ))
            except (httpx.HTTPError, ValueError, KeyError):
                pass

        return models

    async def stream_completion(  # noqa: PLR0917
        self,
        model_id: str,
        messages: list[dict],
        temperature: float | None = 0.7,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> Any:
        # Strip provider prefix from app-side model ID to get litellm_id
        litellm_id = model_id
        if "::" in model_id:
            litellm_id = model_id.split("::", 1)[1]

        # Use validated API key from base class
        effective_key = api_key or self.api_key
        include_metadata = bool(kwargs.get("include_metadata"))
        efforts = anthropic_chat_efforts(litellm_id)
        tools = kwargs.get("tools") or ()
        # P9-AGENT-LIVE: every offered tool rides the native Messages
        # path (signed thinking continuation included), not charts only.
        offered_functions = [tool.get("function", {}) for tool in tools
                             if isinstance(tool, dict)
                             and tool.get("function", {}).get("name")]
        offered_names = {fn["name"] for fn in offered_functions}
        native_messages = _native_messages(messages) if efforts and (
            not tools or offered_names) else None
        if native_messages is not None:
            if not effective_key:
                raise ValueError("Claude API key required for this request")
            payload = {
                "model": _claude_model_name(litellm_id),
                "messages": native_messages,
                "stream": True,
                "max_tokens": max_tokens or _ADAPTIVE_CHAT_DEFAULT_OUTPUT,
                "thinking": {"type": "adaptive", "display": "summarized" if include_metadata else "omitted"},
            }
            system = "\n\n".join(message["content"] for message in messages if message["role"] == "system")
            if system:
                # P7-7: explicit prompt-cache breakpoint on the stable
                # system prefix when affinity is enabled.
                payload["system"] = (
                    [{"type": "text", "text": system,
                      "cache_control": {"type": "ephemeral"}}]
                    if kwargs.get("prompt_cache_system") else system)
            if wire_effort := efforts.get(reasoning_effort):
                payload["output_config"] = {"effort": wire_effort}
            if offered_functions:
                payload["tools"] = [{
                    "name": fn["name"],
                    "description": fn.get("description") or "",
                    "input_schema": fn.get("parameters") or {"type": "object"},
                } for fn in offered_functions]
            headers = {
                **self.prepare_headers(effective_key), "x-api-key": effective_key,
                "anthropic-version": "2026-10-21", "Accept": "text/event-stream",
            }
            base_url = (self.config.api_base or "https://api.anthropic.com/v1").rstrip("/")
            async with async_client(
                timeout=httpx.Timeout(
                    provider_stream_timeout("anthropic"),
                    connect=provider_stream_connect_timeout("anthropic"),
                ),
                follow_redirects=False,
            ) as client, client.stream(
                "POST", f"{base_url}/messages", json=payload, headers=headers,
            ) as response:
                # P7-6: capture provider-reported quota headers.
                from .quota_telemetry import record_headers_for_attempt

                record_headers_for_attempt("anthropic", response.headers)
                if not response.is_success:
                    raise _claude_status_error(response, response.status_code)
                async for chunk in _claude_stream_chunks(response, chart_tool_name=offered_names or None):
                    if include_metadata:
                        yield chunk
                    elif chunk.text:
                        yield chunk.text
            return

        wire_messages = messages
        if kwargs.get("prompt_cache_system"):
            # P7-7: same breakpoint via LiteLLM's Anthropic mapping —
            # system content becomes a cache_control text block.
            wire_messages = [
                {**m, "content": [{"type": "text", "text": m["content"],
                                   "cache_control": {"type": "ephemeral"}}]}
                if m.get("role") == "system"
                and isinstance(m.get("content"), str) and m["content"]
                else m
                for m in messages]
        completion_kwargs = {
            "model": litellm_id,
            "messages": wire_messages,
            "stream": True,
            "timeout": provider_stream_timeout("anthropic"),
        }
        if temperature is not None and not anthropic_prefers_default_sampling(litellm_id):
            completion_kwargs["temperature"] = temperature
        if max_tokens:
            completion_kwargs["max_tokens"] = max_tokens
        if effective_key:
            completion_kwargs["api_key"] = effective_key
        if not efforts and reasoning_effort and reasoning_effort != "none":
            completion_kwargs["reasoning_effort"] = reasoning_effort
        if kwargs.get("tools"):
            completion_kwargs["tools"] = kwargs["tools"]

        # OPT-3 (D-OPT3-1): litellm is imported lazily — it costs ~1.7 s
        # at startup and is only needed when a live completion runs.
        import litellm

        response = await litellm.acompletion(**completion_kwargs)
        async for chunk in response:
            normalized = parse_litellm_stream_chunk(chunk)
            if normalized is None:
                continue
            if include_metadata:
                yield normalized
                continue
            # SG-0239/SG-0498: raw reasoning is NEVER yielded as plain text —
            # see litellm_fallback.py for the same rule and its rationale.
            if normalized.text:
                yield normalized.text
