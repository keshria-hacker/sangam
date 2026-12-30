"""anthropic_messages.py — P8-EXT-1 Anthropic Messages inbound translation.

OmniRoute inventory row #2 (ADAPT, MIT, idea-level): tools that speak
the Anthropic Messages API (``POST /v1/messages``) can use the ONE
SANGAM KEY gateway too, not only OpenAI-shaped clients. This module is
the pure wire-format translation; the route in
``api_routes/gateway_v1_routes.py`` reuses the same gateway pipeline
(model resolution, budgets, rate limit, ``llm.stream_completion``) as
``/v1/chat/completions``. Nothing here calls a provider.

Honesty rules:

* Unsupported shapes (document blocks, server tools, citations) are
  named 400s, never silently dropped.
* ``count_tokens`` is a local estimate (chars/4), labelled as such in
  Settings copy; it is never billed and never presented as a
  provider count.
* Thinking blocks round-trip: reasoning the provider returns leaves
  as a ``thinking`` block, and ``thinking`` blocks in the caller's
  history are replayed to the provider as ``reasoning_content``
  (OmniRoute row #37 reasoning replay, inbound side). No signature
  is fabricated — Sangam cannot mint Anthropic thinking signatures,
  so the block carries an empty ``signature`` and replay accepts
  blocks with or without one.
"""

from __future__ import annotations

import json
from typing import Any

from .gateway import MAX_MESSAGES, MAX_TOOLS

#: Anthropic error types by HTTP status (their documented set).
_ERROR_TYPES = {
    400: "invalid_request_error",
    401: "authentication_error",
    403: "permission_error",
    404: "not_found_error",
    413: "request_too_large",
    429: "rate_limit_error",
    500: "api_error",
    502: "api_error",
    503: "overloaded_error",
    504: "api_error",
}


class AnthropicError(Exception):
    """An error that must reach the caller in Anthropic shape."""

    def __init__(self, status: int, message: str, *,
                 type_: str | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.type = type_ or _ERROR_TYPES.get(status, "api_error")

    def body(self) -> dict[str, Any]:
        from .response_events import redact_secrets  # noqa: PLC0415

        return {"type": "error",
                "error": {"type": self.type,
                          "message": redact_secrets(self.message)}}


def _bad(message: str) -> AnthropicError:
    return AnthropicError(400, message)


# ---------------------------------------------------------------------------
# Request translation: Anthropic Messages -> gateway pipeline inputs
# ---------------------------------------------------------------------------

def _system_text(system: Any) -> str:
    if system is None:
        return ""
    if isinstance(system, str):
        return system
    if isinstance(system, list):
        parts = []
        for block in system:
            if isinstance(block, dict) and block.get("type") == "text" \
                    and isinstance(block.get("text"), str):
                parts.append(block["text"])
            else:
                raise _bad("system blocks must be {type: 'text', text: ...}")
        return "\n\n".join(parts)
    raise _bad("system must be a string or an array of text blocks")


def _image_part(block: dict[str, Any]) -> dict[str, Any]:
    source = block.get("source")
    if not isinstance(source, dict):
        raise _bad("image blocks need a source object")
    if source.get("type") == "base64" and source.get("data"):
        media = source.get("media_type") or "image/png"
        url = f"data:{media};base64,{source['data']}"
    elif source.get("type") == "url" and source.get("url"):
        url = str(source["url"])
    else:
        raise _bad("image source must be base64 data or a url")
    return {"type": "image_url", "image_url": {"url": url}}


def _tool_result_text(block: dict[str, Any]) -> str:
    content = block.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text" \
                    and isinstance(item.get("text"), str):
                parts.append(item["text"])
            elif isinstance(item, dict) and item.get("type") == "image":
                parts.append("[image returned by tool — not forwarded]")
            else:
                raise _bad("tool_result content blocks must be text or image")
        text = "\n".join(parts)
    elif content is None:
        text = ""
    else:
        raise _bad("tool_result content must be a string or text blocks")
    if block.get("is_error"):
        text = f"Error: {text}" if text else "Error"
    return text


def _translate_messages(raw: Any) -> list[dict[str, Any]]:  # noqa: PLR0912, PLR0915 — one branch per content-block kind
    if not isinstance(raw, list) or not raw:
        raise _bad("messages must be a non-empty array")
    if len(raw) > MAX_MESSAGES:
        raise _bad(f"At most {MAX_MESSAGES} messages per request")
    out: list[dict[str, Any]] = []
    for index, message in enumerate(raw):
        if not isinstance(message, dict):
            raise _bad(f"messages[{index}] must be an object")
        role = message.get("role")
        if role not in ("user", "assistant"):
            raise _bad(f"messages[{index}].role must be 'user' or 'assistant' "
                       "(the system prompt goes in the top-level 'system' field)")
        content = message.get("content")
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        if not isinstance(content, list) or not content:
            raise _bad(f"messages[{index}].content must be a string or "
                       "a non-empty array of content blocks")
        texts: list[str] = []
        parts: list[dict[str, Any]] = []
        tool_calls: list[dict[str, Any]] = []
        reasoning: list[str] = []
        tool_results: list[dict[str, Any]] = []
        for block in content:
            if not isinstance(block, dict):
                raise _bad(f"messages[{index}] content blocks must be objects")
            kind = block.get("type")
            if kind == "text" and isinstance(block.get("text"), str):
                texts.append(block["text"])
                parts.append({"type": "text", "text": block["text"]})
            elif kind == "image" and role == "user":
                parts.append(_image_part(block))
            elif kind == "tool_use" and role == "assistant":
                if not block.get("id") or not block.get("name"):
                    raise _bad("tool_use blocks need id and name")
                tool_calls.append({
                    "id": str(block["id"]), "type": "function",
                    "function": {
                        "name": str(block["name"]),
                        "arguments": json.dumps(block.get("input") or {}),
                    }})
            elif kind == "tool_result" and role == "user":
                if not block.get("tool_use_id"):
                    raise _bad("tool_result blocks need tool_use_id")
                tool_results.append({
                    "role": "tool",
                    "tool_call_id": str(block["tool_use_id"]),
                    "content": _tool_result_text(block),
                })
            elif kind in ("thinking", "redacted_thinking") and role == "assistant":
                # Reasoning replay: hand the trace back to the provider
                # that requires it on follow-up turns.
                trace = block.get("thinking") or block.get("data") or ""
                if isinstance(trace, str) and trace:
                    reasoning.append(trace)
            elif kind == "document":
                raise _bad("document blocks are not supported by the Sangam "
                           "gateway; send the text, or add the file to "
                           "Knowledge inside Sangam")
            else:
                raise _bad(f"messages[{index}] has an unsupported content "
                           f"block type {kind!r} for role {role!r}")
        if texts or parts or tool_calls or reasoning:
            entry: dict[str, Any] = {"role": role, "content": "\n".join(texts)}
            if any(p["type"] == "image_url" for p in parts):
                entry["content_parts"] = parts
            if tool_calls:
                entry["tool_calls"] = tool_calls
            if reasoning:
                entry["reasoning_content"] = "\n".join(reasoning)
            out.append(entry)
        out.extend(tool_results)
    if not out:
        raise _bad("messages produced no translatable content")
    return out


def _translate_tools(payload: dict[str, Any]) -> tuple[list[dict] | None, Any]:  # noqa: PLR0912 — tool_choice kinds
    tools = payload.get("tools")
    choice = payload.get("tool_choice")
    if tools is None:
        if choice is not None:
            raise _bad("tool_choice needs tools to choose from")
        return None, None
    if not isinstance(tools, list) or not tools or len(tools) > MAX_TOOLS:
        raise _bad(f"tools must be an array of 1–{MAX_TOOLS} tool definitions")
    out = []
    for index, tool in enumerate(tools):
        if not isinstance(tool, dict) or not tool.get("name"):
            raise _bad(f"tools[{index}] needs a name")
        if tool.get("type") not in (None, "custom"):
            raise _bad(f"tools[{index}] is a server tool ({tool.get('type')!r}); "
                       "the Sangam gateway passes through caller tools only")
        schema = tool.get("input_schema")
        entry: dict[str, Any] = {"name": str(tool["name"]).strip()}
        if isinstance(tool.get("description"), str):
            entry["description"] = tool["description"]
        entry["parameters"] = schema if isinstance(schema, dict) else {
            "type": "object", "properties": {}}
        out.append({"type": "function", "function": entry})
    if choice is None:
        return out, None
    if not isinstance(choice, dict):
        raise _bad("tool_choice must be an object like {type: 'auto'}")
    kind = choice.get("type")
    if kind == "auto":
        return out, "auto"
    if kind == "any":
        return out, "required"
    if kind == "none":
        return out, "none"
    if kind == "tool" and choice.get("name"):
        return out, {"type": "function",
                     "function": {"name": str(choice["name"])}}
    raise _bad("tool_choice.type must be auto, any, none or tool (with name)")


def _thinking_effort(payload: dict[str, Any]) -> str | None:
    thinking = payload.get("thinking")
    if thinking is None:
        return None
    if not isinstance(thinking, dict):
        raise _bad("thinking must be an object like "
                   "{type: 'enabled', budget_tokens: 4096}")
    if thinking.get("type") == "disabled":
        return "none"
    if thinking.get("type") != "enabled":
        raise _bad("thinking.type must be 'enabled' or 'disabled'")
    budget = thinking.get("budget_tokens")
    if not isinstance(budget, int) or isinstance(budget, bool) or budget < 1:
        raise _bad("thinking.budget_tokens must be a positive integer")
    # Budget -> the gateway's effort ladder (providers take effort,
    # not an exact thinking-token budget, through this seam).
    if budget <= 1024:
        return "low"
    if budget <= 8192:
        return "medium"
    return "high"


def translate_request(payload: Any) -> dict[str, Any]:  # noqa: PLR0912 — one check per field
    """Anthropic Messages request -> gateway pipeline inputs."""
    if not isinstance(payload, dict):
        raise _bad("Request body must be a JSON object")
    model = payload.get("model")
    if not isinstance(model, str) or not model.strip():
        raise _bad("model is required")
    max_tokens = payload.get("max_tokens")
    if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) \
            or not 1 <= max_tokens <= 1_000_000:
        raise _bad("max_tokens is required and must be a positive integer")
    temperature = payload.get("temperature")
    if temperature is not None and (
            not isinstance(temperature, (int, float))
            or isinstance(temperature, bool) or not 0 <= temperature <= 1):
        raise _bad("temperature must be a number between 0 and 1")
    sampling: dict[str, Any] = {}
    for key in ("top_p", "top_k"):
        value = payload.get(key)
        if value is not None:
            if key == "top_p" and (not isinstance(value, (int, float))
                                   or isinstance(value, bool)
                                   or not 0 <= value <= 1):
                raise _bad("top_p must be between 0 and 1")
            if key == "top_k" and (not isinstance(value, int)
                                   or isinstance(value, bool) or value < 0):
                raise _bad("top_k must be a non-negative integer")
            sampling[key] = value
    stop = payload.get("stop_sequences")
    if stop is not None and (not isinstance(stop, list)
                             or not all(isinstance(s, str) and s for s in stop)
                             or len(stop) > 4):
        raise _bad("stop_sequences must be an array of up to 4 strings")
    tools, tool_choice = _translate_tools(payload)
    return {
        "model": model.strip(),
        "system": _system_text(payload.get("system")),
        "messages": _translate_messages(payload.get("messages")),
        "tools": tools,
        "tool_choice": tool_choice,
        "temperature": float(temperature) if temperature is not None else 1.0,
        "max_tokens": max_tokens,
        "sampling": sampling or None,
        "stop": stop or None,
        "reasoning_effort": _thinking_effort(payload),
        "stream": bool(payload.get("stream")),
    }


def estimate_input_tokens(payload: Any) -> int:
    """Honest local estimate for count_tokens (chars/4, min 1).

    Validates the request shape first so a malformed body is a 400,
    not a made-up count. ``max_tokens`` is not required here (the
    Anthropic count_tokens endpoint does not take it)."""
    if not isinstance(payload, dict):
        raise _bad("Request body must be a JSON object")
    probe = dict(payload)
    probe.setdefault("max_tokens", 1)
    probe.setdefault("model", "estimate")
    translated = translate_request(probe)
    chars = len(translated["system"])
    for message in translated["messages"]:
        chars += len(str(message.get("content") or ""))
        chars += len(str(message.get("reasoning_content") or ""))
        for call in message.get("tool_calls") or []:
            chars += len(json.dumps(call))
        for part in message.get("content_parts") or []:
            if part.get("type") == "image_url":
                chars += 1000  # one image ≈ 250 tokens, rough by design
    if translated["tools"]:
        chars += len(json.dumps(translated["tools"]))
    return max(1, chars // 4)


# ---------------------------------------------------------------------------
# Response translation: collected gateway result -> Anthropic Message
# ---------------------------------------------------------------------------

def stop_reason(finish: Any, *, tool_calls: bool, stopped: bool) -> str:
    if stopped:
        return "stop_sequence"
    if tool_calls:
        return "tool_use"
    value = str(getattr(finish, "value", finish) or "")
    if value == "length":
        return "max_tokens"
    if value == "tool":
        return "tool_use"
    return "end_turn"


def usage_out(usage: Any) -> dict[str, Any]:
    def field(name: str) -> int | None:
        value = getattr(usage, name, None)
        if value is None and isinstance(usage, dict):
            value = usage.get(name)
        return int(value) if isinstance(value, int) and value >= 0 else None

    out: dict[str, Any] = {
        "input_tokens": field("input_tokens") or 0,
        "output_tokens": field("output_tokens") or 0,
    }
    cached = field("cached_input_tokens")
    if cached:
        out["cache_read_input_tokens"] = cached
    return out


def message_body(*, message_id: str, model: str, text: str,  # noqa: PLR0913 — message fields
                 reasoning: str, tool_calls: list[dict[str, Any]],
                 finish: Any, stopped: bool, usage: Any,
                 stop_sequence: str | None = None) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    if reasoning:
        content.append({"type": "thinking", "thinking": reasoning,
                        "signature": ""})
    if text:
        content.append({"type": "text", "text": text})
    for call in tool_calls:
        function = call.get("function") or {}
        try:
            tool_input = json.loads(function.get("arguments") or "{}")
        except ValueError:
            tool_input = {"_raw": function.get("arguments") or ""}
        content.append({
            "type": "tool_use",
            "id": call.get("id") or "toolu_sangam",
            "name": function.get("name") or "",
            "input": tool_input if isinstance(tool_input, dict)
                     else {"_value": tool_input},
        })
    if not content:
        content.append({"type": "text", "text": ""})
    return {
        "id": message_id,
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content,
        "stop_reason": stop_reason(finish, tool_calls=bool(tool_calls),
                                   stopped=stopped),
        "stop_sequence": stop_sequence if stopped else None,
        "usage": usage_out(usage),
    }
