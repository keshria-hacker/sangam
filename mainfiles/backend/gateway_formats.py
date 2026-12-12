"""gateway_formats.py — P8-CONN-1 inbound wire-format translation.

The ONE SANGAM KEY gateway already speaks OpenAI Chat Completions and
Anthropic Messages. This module adds pure translation for three more
inbound shapes external tools expect — OpenAI Responses, Ollama, and
Gemini — into the same internal chat pipeline (resolve_model /
normalize_* / budget pre-check / llm.stream_completion). Translation
only: no routing, auth or spend logic lives here, and caller tools are
passed through for the caller to execute (D-P74-3 holds for every
format). Unsupported knobs are named in errors, never silently dropped
where they would change meaning.
"""
from __future__ import annotations

import json
from typing import Any

from .gateway import GatewayError, normalize_messages, normalize_params, normalize_tools


def _bad(message: str, param: str) -> GatewayError:
    return GatewayError(400, message, code="invalid_request", param=param)


def _chat_params(payload: dict[str, Any], *, stream: bool) -> dict[str, Any]:
    """Reuse normalize_params via a chat-shaped view of the payload."""
    view = {
        "temperature": payload.get("temperature"),
        "top_p": payload.get("top_p"),
        "max_tokens": payload.get("max_tokens"),
        "stop": payload.get("stop"),
        "stream": stream,
    }
    if payload.get("reasoning_effort"):
        view["reasoning_effort"] = payload["reasoning_effort"]
    return normalize_params(view)


# ---------------------------------------------------------------------------
# OpenAI Responses API
# ---------------------------------------------------------------------------

def translate_responses(payload: Any) -> dict[str, Any]:  # noqa: PLR0912, PLR0915 — one branch per input-item kind
    if not isinstance(payload, dict):
        raise _bad("Request body must be a JSON object", "body")
    if payload.get("previous_response_id"):
        raise GatewayError(
            400, "previous_response_id is not supported: Sangam does not "
            "store gateway responses; send the full input each time",
            code="unsupported_parameter", param="previous_response_id")
    if payload.get("store"):
        raise GatewayError(
            400, "store=true is not supported: gateway responses are not stored",
            code="unsupported_parameter", param="store")
    raw_input = payload.get("input")
    messages: list[dict[str, Any]] = []
    if isinstance(raw_input, str) and raw_input:
        messages.append({"role": "user", "content": raw_input})
    elif isinstance(raw_input, list) and raw_input:
        for index, item in enumerate(raw_input):
            if not isinstance(item, dict):
                raise _bad(f"input[{index}] must be an object", "input")
            kind = item.get("type") or "message"
            if kind == "message":
                role = item.get("role") or "user"
                content = item.get("content")
                if isinstance(content, str):
                    messages.append({"role": role, "content": content})
                elif isinstance(content, list):
                    parts = []
                    for part in content:
                        if not isinstance(part, dict):
                            continue
                        ptype = part.get("type")
                        if ptype in ("input_text", "output_text", "text"):
                            parts.append({"type": "text",
                                          "text": str(part.get("text") or "")})
                        elif ptype == "input_image" and part.get("image_url"):
                            parts.append({"type": "image_url", "image_url": {
                                "url": str(part["image_url"])}})
                        else:
                            raise _bad(
                                f"input[{index}] has unsupported content part "
                                f"{ptype!r}", "input")
                    messages.append({"role": role, "content": parts})
                else:
                    raise _bad(f"input[{index}].content is required", "input")
            elif kind == "function_call":
                messages.append({
                    "role": "assistant", "content": "",
                    "tool_calls": [{
                        "id": str(item.get("call_id") or item.get("id") or ""),
                        "type": "function",
                        "function": {"name": str(item.get("name") or ""),
                                     "arguments": str(item.get("arguments") or "")},
                    }]})
            elif kind == "function_call_output":
                output = item.get("output")
                messages.append({
                    "role": "tool",
                    "tool_call_id": str(item.get("call_id") or ""),
                    "content": output if isinstance(output, str)
                    else json.dumps(output)})
            else:
                raise _bad(f"input[{index}] type {kind!r} is not supported", "input")
    else:
        raise _bad("input must be a string or a non-empty array", "input")
    instructions = payload.get("instructions")
    if isinstance(instructions, str) and instructions.strip():
        messages.insert(0, {"role": "system", "content": instructions})
    # Tools: Responses uses the flat {type:function,name,...} shape.
    tools_payload: dict[str, Any] = {}
    raw_tools = payload.get("tools")
    if raw_tools is not None:
        converted = []
        for tool in raw_tools if isinstance(raw_tools, list) else []:
            if isinstance(tool, dict) and tool.get("type") == "function":
                if isinstance(tool.get("function"), dict):
                    converted.append(tool)
                else:
                    converted.append({"type": "function", "function": {
                        "name": tool.get("name"),
                        "description": tool.get("description"),
                        "parameters": tool.get("parameters")}})
            else:
                raise _bad(
                    "Only function tools are supported through the Sangam "
                    "gateway; hosted tools (web_search, file_search, ...) "
                    "run inside Sangam itself", "tools")
        tools_payload["tools"] = converted
        choice = payload.get("tool_choice")
        if isinstance(choice, dict) and choice.get("type") == "function" \
                and choice.get("name"):
            choice = {"type": "function", "function": {"name": choice["name"]}}
        tools_payload["tool_choice"] = choice
    tools, tool_choice = normalize_tools(tools_payload)
    reasoning = payload.get("reasoning") or {}
    params = _chat_params({
        "temperature": payload.get("temperature"),
        "top_p": payload.get("top_p"),
        "max_tokens": payload.get("max_output_tokens"),
        "reasoning_effort": reasoning.get("effort")
        if isinstance(reasoning, dict) else None,
    }, stream=bool(payload.get("stream")))
    return {
        "model": str(payload.get("model") or ""),
        "messages": normalize_messages(messages),
        "tools": tools, "tool_choice": tool_choice, "params": params,
    }


def responses_body(*, response_id: str, created: int, model: str,  # noqa: PLR0913 — response shape fields
                   resolved_model: str, text: str, tool_calls: list,
                   usage: dict | None, finish: str) -> dict[str, Any]:
    output: list[dict[str, Any]] = []
    if text or not tool_calls:
        output.append({
            "type": "message", "id": f"msg_{response_id[5:]}",
            "status": "completed", "role": "assistant",
            "content": [{"type": "output_text", "text": text,
                         "annotations": []}]})
    for call in tool_calls:
        function = call.get("function") or {}
        output.append({
            "type": "function_call", "id": f"fc_{call.get('id') or ''}",
            "call_id": call.get("id") or "", "name": function.get("name") or "",
            "arguments": function.get("arguments") or "",
            "status": "completed"})
    incomplete = finish == "length"
    return {
        "id": response_id, "object": "response", "created_at": created,
        "status": "incomplete" if incomplete else "completed",
        "incomplete_details": {"reason": "max_output_tokens"} if incomplete else None,
        "model": model, "sangam_resolved_model": resolved_model,
        "output": output, "output_text": text,
        "usage": {
            "input_tokens": (usage or {}).get("prompt_tokens", 0),
            "output_tokens": (usage or {}).get("completion_tokens", 0),
            "total_tokens": (usage or {}).get("total_tokens", 0),
        } if usage else None,
    }


# ---------------------------------------------------------------------------
# Ollama
# ---------------------------------------------------------------------------

def translate_ollama(payload: Any, *, generate: bool) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise _bad("Request body must be a JSON object", "body")
    messages: list[dict[str, Any]] = []
    if generate:
        if payload.get("system"):
            messages.append({"role": "system", "content": str(payload["system"])})
        prompt = payload.get("prompt")
        if not isinstance(prompt, str) or not prompt:
            raise _bad("prompt is required", "prompt")
        messages.append({"role": "user", "content": prompt})
    else:
        raw = payload.get("messages")
        if not isinstance(raw, list) or not raw:
            raise _bad("messages must be a non-empty array", "messages")
        for message in raw:
            if not isinstance(message, dict):
                raise _bad("messages entries must be objects", "messages")
            if message.get("images"):
                raise GatewayError(
                    400, "Ollama image inputs are not supported through the "
                    "Sangam gateway; use /v1/chat/completions image_url parts",
                    code="unsupported_parameter", param="images")
            entry: dict[str, Any] = {
                "role": message.get("role") or "user",
                "content": message.get("content") or ""}
            if message.get("tool_calls"):
                entry["tool_calls"] = message["tool_calls"]
            if entry["role"] == "tool":
                entry["tool_call_id"] = str(message.get("tool_call_id") or "call")
            messages.append(entry)
    options = payload.get("options") or {}
    if not isinstance(options, dict):
        raise _bad("options must be an object", "options")
    tools, tool_choice = normalize_tools(
        {"tools": payload.get("tools")} if payload.get("tools") else {})
    params = _chat_params({
        "temperature": options.get("temperature"),
        "top_p": options.get("top_p"),
        "max_tokens": options.get("num_predict"),
        "stop": options.get("stop"),
    }, stream=payload.get("stream", True) is not False)
    return {
        "model": str(payload.get("model") or ""),
        "messages": normalize_messages(messages),
        "tools": tools, "tool_choice": tool_choice, "params": params,
    }


def ollama_body(*, model: str, text: str, tool_calls: list,  # noqa: PLR0913 — ollama shape fields
                usage: dict | None, finish: str, generate: bool,
                created_at: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model, "created_at": created_at, "done": True,
        "done_reason": "length" if finish == "length" else "stop",
        "prompt_eval_count": (usage or {}).get("prompt_tokens", 0),
        "eval_count": (usage or {}).get("completion_tokens", 0),
    }
    if generate:
        body["response"] = text
    else:
        message: dict[str, Any] = {"role": "assistant", "content": text}
        if tool_calls:
            message["tool_calls"] = tool_calls
        body["message"] = message
    return body


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------

def translate_gemini(payload: Any, model: str) -> dict[str, Any]:  # noqa: PLR0912, PLR0915 — one branch per part kind
    if not isinstance(payload, dict):
        raise _bad("Request body must be a JSON object", "body")
    contents = payload.get("contents")
    if not isinstance(contents, list) or not contents:
        raise _bad("contents must be a non-empty array", "contents")
    messages: list[dict[str, Any]] = []
    for index, content in enumerate(contents):
        if not isinstance(content, dict):
            raise _bad(f"contents[{index}] must be an object", "contents")
        role = {"user": "user", "model": "assistant"}.get(
            str(content.get("role") or "user"))
        if role is None:
            raise _bad(f"contents[{index}].role must be user or model", "contents")
        texts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        tool_results: list[dict[str, Any]] = []
        for part in content.get("parts") or []:
            if not isinstance(part, dict):
                continue
            if isinstance(part.get("text"), str):
                texts.append(part["text"])
            elif isinstance(part.get("functionCall"), dict):
                call = part["functionCall"]
                tool_calls.append({
                    "id": str(call.get("id") or f"call_{len(tool_calls)}"),
                    "type": "function",
                    "function": {"name": str(call.get("name") or ""),
                                 "arguments": json.dumps(call.get("args") or {})}})
            elif isinstance(part.get("functionResponse"), dict):
                response = part["functionResponse"]
                tool_results.append({
                    "role": "tool",
                    "tool_call_id": str(response.get("id") or "call"),
                    "content": json.dumps(response.get("response") or {})})
            elif isinstance(part.get("inlineData"), dict):
                raise GatewayError(
                    400, "Gemini inlineData is not supported through the "
                    "Sangam gateway; use /v1/chat/completions image_url parts",
                    code="unsupported_parameter", param="contents")
            else:
                raise _bad(f"contents[{index}] has an unsupported part", "contents")
        messages.extend(tool_results)
        if texts or tool_calls or not tool_results:
            entry: dict[str, Any] = {"role": role, "content": "\n".join(texts)}
            if tool_calls:
                entry["tool_calls"] = tool_calls
            messages.append(entry)
    system = payload.get("systemInstruction") or payload.get("system_instruction")
    if isinstance(system, dict):
        system_text = "\n".join(
            str(part.get("text") or "") for part in system.get("parts") or []
            if isinstance(part, dict))
        if system_text.strip():
            messages.insert(0, {"role": "system", "content": system_text})
    tools_payload: dict[str, Any] = {}
    raw_tools = payload.get("tools")
    if raw_tools:
        converted = []
        for group in raw_tools if isinstance(raw_tools, list) else []:
            declarations = (group or {}).get("functionDeclarations") or []
            for declaration in declarations:
                converted.append({"type": "function", "function": {
                    "name": declaration.get("name"),
                    "description": declaration.get("description"),
                    "parameters": declaration.get("parameters")}})
        if converted:
            tools_payload["tools"] = converted
            config = (payload.get("toolConfig") or {}).get(
                "functionCallingConfig") or {}
            mode = str(config.get("mode") or "AUTO").upper()
            if mode == "NONE":
                tools_payload["tool_choice"] = "none"
            elif mode == "ANY":
                names = config.get("allowedFunctionNames") or []
                tools_payload["tool_choice"] = (
                    {"type": "function", "function": {"name": names[0]}}
                    if names else "required")
    tools, tool_choice = normalize_tools(tools_payload)
    generation = payload.get("generationConfig") or {}
    params = _chat_params({
        "temperature": generation.get("temperature"),
        "top_p": generation.get("topP"),
        "max_tokens": generation.get("maxOutputTokens"),
        "stop": generation.get("stopSequences"),
    }, stream=False)
    return {
        "model": model, "messages": normalize_messages(messages),
        "tools": tools, "tool_choice": tool_choice, "params": params,
    }


def gemini_body(*, model: str, text: str, tool_calls: list,
                usage: dict | None, finish: str) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    if text:
        parts.append({"text": text})
    for call in tool_calls:
        function = call.get("function") or {}
        try:
            args = json.loads(function.get("arguments") or "{}")
        except ValueError:
            args = {"arguments": function.get("arguments") or ""}
        parts.append({"functionCall": {
            "id": call.get("id") or "", "name": function.get("name") or "",
            "args": args}})
    if not parts:
        parts.append({"text": ""})
    return {
        "candidates": [{
            "content": {"role": "model", "parts": parts},
            "finishReason": "MAX_TOKENS" if finish == "length" else "STOP",
            "index": 0}],
        "usageMetadata": {
            "promptTokenCount": (usage or {}).get("prompt_tokens", 0),
            "candidatesTokenCount": (usage or {}).get("completion_tokens", 0),
            "totalTokenCount": (usage or {}).get("total_tokens", 0)},
        "modelVersion": model,
    }
