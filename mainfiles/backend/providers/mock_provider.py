"""
Mock LLM provider for smoke testing.

Registered only when both ``TEST_MODE=1`` and ``SANGAM_MOCK_PROVIDER=1`` are set.
This is test infrastructure, not a user-facing feature: it lets the Playwright
smoke test send a real chat message through the real backend completion path
(chat_stream_routes -> llm.stream_completion -> provider) without an LLM key.

The model answers with a short canned response that echoes the last user
message, so the frontend streaming path is exercised end to end.

OPT-2 (D-OPT2-2 / D-OPT2-3): the same mock also answers the agent loop
(``code_agent._llm_with_tools`` -> ``MockProvider.complete_with_tools``),
so agent runs, Code Agent runs, and Design Studio generation work locally
without a live provider key. The tool behaviour is scripted and
deterministic — a small rule set over the task text, documented on
``complete_with_tools`` — not a model: an explicit JSON directive, the
Design Studio "Save the entry page at <path>" shape, and verb heuristics
for list/read/write/code_map. Usage is reported as unknown (``usage=None``),
never a fabricated token estimate.
"""
from __future__ import annotations

import html
import json
import os
import re
import uuid
from types import SimpleNamespace
from typing import Any, AsyncGenerator

from .base import BaseProvider, ModelInfo, ProviderConfig, ProviderStreamChunk

MOCK_MODEL_ID = "mock::smoke-test"
MOCK_MODEL_NAME = "Mock (smoke test)"


def mock_enabled() -> bool:
    return os.environ.get("TEST_MODE") == "1" and os.environ.get("SANGAM_MOCK_PROVIDER") == "1"


def mock_model_info() -> ModelInfo:
    return ModelInfo(
        id=MOCK_MODEL_ID,
        name=MOCK_MODEL_NAME,
        provider_id="mock",
        provider_label="Mock",
        litellm_id="mock/smoke-test",
        # P9-AGENT-LIVE: the mock can drive tools in chat too
        # (scripted directives), so probes exercise the live path.
        supports_tools=True,
    )


class MockProvider(BaseProvider):
    """Canned streaming provider for the smoke test."""

    async def list_models(self, api_key: str | None = None) -> list[ModelInfo]:
        return [mock_model_info()]

    async def stream_response_events(  # noqa: PLR0913
        self,
        model_id: str,
        messages: list[dict],
        temperature: float = 0.7,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
        **kwargs: Any,
    ):
        """Yield canonical response events for the canned reply."""
        # Import here to avoid circular imports.
        from backend.response_events import FinishReason, ResponseEventBuilder

        last_user = ""
        for m in reversed(messages or []):
            if m.get("role") == "user":
                last_user = str(m.get("content", ""))[:200]
                break
        reply = (
            "Smoke test reply. You said: "
            + (last_user or "(no message)")
            + " This is a canned mock-provider response."
        )
        builder = ResponseEventBuilder(
            provider="mock",
            model=model_id,
            message_id=kwargs.get("message_id"),
            request_id=kwargs.get("request_id"),
        )
        yield builder.message_start()
        yield builder.text_start()
        # Yield in small chunks to exercise the streaming path.
        for i in range(0, len(reply), 24):
            for event in builder.text_delta(reply[i : i + 24]):
                yield event
        text_end = builder.text_end()
        if text_end:
            yield text_end
        yield builder.message_end(FinishReason.STOP)

    async def stream_completion(  # noqa: PLR0913
        self,
        model_id: str,
        messages: list[dict],
        temperature: float = 0.7,
        max_tokens: int | None = None,
        reasoning_effort: str | None = None,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> AsyncGenerator[str | ProviderStreamChunk]:
        last_user = ""
        for m in reversed(messages or []):
            if m.get("role") == "user":
                last_user = str(m.get("content", ""))
                break
        # P9-AGENT-LIVE: scripted chat tool calls. When tools are
        # offered and the user message carries a JSON directive
        # ({"tool": ..., "arguments": {...}} or {"tools": [...]}),
        # emit those calls for offered tools only — the deterministic
        # probe surface for "agent performs features live". After a
        # tool result is in the history, answer in plain text.
        offered = _offered_tool_names(kwargs.get("tools"))
        already_ran = any(m.get("role") == "tool" for m in messages or [])
        if offered and not already_ran:
            directives = _extract_tool_directives(last_user, offered)
            if directives:
                from backend.response_events import FinishReason

                yield ProviderStreamChunk(
                    text="Doing that now.",
                    tool_calls=[{
                        "id": f"call-mock-{index + 1}-{uuid.uuid4().hex[:8]}",
                        "type": "function",
                        "function": {"name": name,
                                     "arguments": json.dumps(args)},
                    } for index, (name, args) in enumerate(directives)],
                    finish_reason=FinishReason.TOOL, terminal=True)
                return
        if already_ran:
            reply = "Done. I performed the requested actions in Sangam."
        else:
            reply = (
                "Smoke test reply. You said: "
                + (last_user[:200] or "(no message)")
                + " This is a canned mock-provider response."
            )
        # Yield in small chunks to exercise the streaming path.
        for i in range(0, len(reply), 24):
            yield ProviderStreamChunk(text=reply[i : i + 24])
        # Terminal chunk: without a finish_reason the response-event adapter
        # treats the stream as broken ("Stream terminated without
        # finish_reason") and the UI shows an error instead of the reply.
        from backend.response_events import FinishReason

        yield ProviderStreamChunk(text="", finish_reason=FinishReason.STOP)

    # ------------------------------------------------------------------
    # OPT-2: tool-aware completion for the agent loop (D-OPT2-2/3).
    # ------------------------------------------------------------------
    async def complete_with_tools(  # noqa: PLR0912 — the rule set is the point
        self,
        model_id: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> Any:
        """Answer one agent-loop turn with a scripted, deterministic reply.

        Returns a duck-typed LiteLLM ``ModelResponse`` (``SimpleNamespace``
        with ``.choices[0].message.{content, tool_calls}``,
        ``.choices[0].finish_reason``, ``.model``, ``.id`` and
        ``.usage=None``) — the same shape the agent engine already consumes
        via ``_field``/``extract_usage``. Usage is unknown, never estimated.

        Policy, in priority order (D-OPT2-3):

        1. A ``tool``-role message in the history means a tool result was
           already observed: return a final text answer summarising it.
           Scripted runs therefore terminate in at most 2 model calls.
        2. Explicit JSON directive: a fenced `````json`` block (or bare JSON
           object) in the task with ``{"tool": "<name>", "arguments": {...}}``
           is emitted verbatim — the deterministic escape hatch for any
           offered tool whose arguments cannot be parsed from prose.
        3. Design brief: the Design Studio task shape
           ``Save the entry page at <path>`` emits ``write_file`` for that
           path with a canned responsive HTML page embedding the brief.
        4. Verb heuristics, arguments extracted from the task text:
           ``list_files`` / "list files", ``read_file`` / "read file <path>",
           ``write_file`` / "create/write file <path>" (content after
           ``content:`` / ``with content`` / ``containing``),
           ``code_map`` / "code map". ``web_search`` is deliberately NOT a
           heuristic (the live search path is dead in this environment,
           F-OPT7 — an ~8 s timeout per call); it stays reachable only via
           the explicit JSON directive.
        5. Otherwise a final text answer echoing the task, mirroring the
           chat mock's canned reply.

        A chosen tool is emitted only when it is in the run's offered tool
        list; otherwise the policy falls through to the next rule / final
        answer. At most one tool call per response; finish reason is
        ``tool_calls`` when emitting a call, ``stop`` otherwise.
        """
        offered = _offered_tool_names(tools)
        task = _first_user_text(messages)
        tool_calls_made = sum(1 for m in messages or [] if m.get("role") == "tool")

        call: tuple[str, dict] | None = None
        thought = ""
        if tool_calls_made:
            name, obs = _last_tool_observation(messages)
            text = (
                "Mock agent reply. I called "
                + (name or "a tool")
                + " and observed: " + (obs or "(no output)")[:300]
                + " Task complete."
            )
            return _mock_response(model_id, text, None, tool_calls_made)
        directive = _extract_json_directive(task)
        if directive is not None and directive[0] in offered:
            call = directive
            thought = f"I'll use {call[0]} as directed."
        if call is None:
            design_path = _design_entry_path(task)
            if design_path and "write_file" in offered:
                brief = task.split("\n\n")[-1].strip() or task
                call = ("write_file", {
                    "path": design_path,
                    "content": _design_html(brief),
                })
                thought = f"I'll build the prototype and save it at {design_path}."
        if call is None:
            heuristic = _heuristic_call(task, offered)
            if heuristic is not None:
                call = heuristic
                thought = f"I'll use {call[0]} for this task."
        if call is None:
            text = (
                "Mock agent reply. You said: "
                + (task or "(no message)")[:200]
                + " This is a canned mock-provider response."
            )
            return _mock_response(model_id, text, None, tool_calls_made)
        name, args = call
        tool_call = SimpleNamespace(
            id=f"call-mock-{tool_calls_made + 1}-{uuid.uuid4().hex[:8]}",
            type="function",
            function=SimpleNamespace(name=name, arguments=json.dumps(args)),
        )
        return _mock_response(model_id, thought, [tool_call], tool_calls_made)


def _mock_response(model_id: str, text: str, tool_calls: list | None,
                   tool_calls_made: int) -> Any:
    """Build the duck-typed LiteLLM response the agent loop consumes."""
    message = SimpleNamespace(content=text, tool_calls=tool_calls or [])
    choice = SimpleNamespace(
        message=message,
        finish_reason="tool_calls" if tool_calls else "stop",
        index=0,
    )
    return SimpleNamespace(
        id=f"mock-{uuid.uuid4().hex[:12]}",
        model=model_id,
        choices=[choice],
        usage=None,  # unknown — never a fabricated estimate (D-OPT2-2)
    )


def _offered_tool_names(tools: list[dict] | None) -> set[str]:
    names = set()
    for tool in tools or []:
        if isinstance(tool, dict):
            fn = tool.get("function") or {}
            if isinstance(fn, dict) and fn.get("name"):
                names.add(str(fn["name"]))
    return names


def _first_user_text(messages: list[dict] | None) -> str:
    for m in messages or []:
        if m.get("role") == "user":
            return str(m.get("content", "") or "")
    return ""


def _last_tool_observation(messages: list[dict] | None) -> tuple[str, str]:
    for m in reversed(messages or []):
        if m.get("role") == "tool":
            return str(m.get("name", "") or ""), str(m.get("content", "") or "")
    return "", ""


def _extract_json_directive(task: str) -> tuple[str, dict] | None:
    """Find ``{"tool": ..., "arguments": {...}}`` in the task, if present.

    Accepts a fenced ```json block or a bare object. Brace-matching
    respects JSON strings, so nested argument objects survive.
    """
    candidates = []
    for m in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", task, re.DOTALL):
        candidates.append(m.group(1))
    idx = task.find('"tool"')
    if idx != -1:
        start = task.rfind("{", 0, idx)
        if start != -1:
            depth = 0
            in_str = False
            esc = False
            for i in range(start, len(task)):
                ch = task[i]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                elif ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidates.append(task[start : i + 1])
                        break
    for raw in candidates:
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            continue
        if (isinstance(parsed, dict) and isinstance(parsed.get("tool"), str)
                and isinstance(parsed.get("arguments"), dict)):
            return parsed["tool"], parsed["arguments"]
    return None


_DESIGN_PATH_RE = re.compile(r"save the entry page at\s+([A-Za-z0-9_./][^\s,;\"']*)",
                             re.IGNORECASE)


def _design_entry_path(task: str) -> str | None:
    m = _DESIGN_PATH_RE.search(task)
    return m.group(1).rstrip("/") if m else None


def _design_html(brief: str) -> str:
    """Canned responsive prototype page embedding the (escaped) brief."""
    safe = html.escape(brief[:500])
    return (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        f"<title>{safe}</title>\n"
        "<style>body{font-family:system-ui,sans-serif;margin:0;padding:2rem;"
        "background:#faf7f2;color:#222}header{max-width:720px;margin:0 auto}"
        "h1{font-size:2rem}main{max-width:720px;margin:2rem auto}"
        ".card{border:1px solid #ddd;border-radius:12px;padding:1rem;"
        "background:#fff}</style>\n</head>\n<body>\n"
        f"<header><h1>{safe}</h1></header>\n"
        "<main><section class=\"card\"><p>This is a mock-generated prototype "
        "for the brief above. Replace this section with the real design.</p>"
        "</section></main>\n</body>\n</html>\n"
    )


_PATH_TOKEN_RE = re.compile(r"[^\s,;\"']+")


def _path_after(task: str, pattern: str) -> str | None:
    m = re.search(pattern, task, re.IGNORECASE)
    if not m:
        return None
    token = _PATH_TOKEN_RE.search(task[m.end():])
    if not token:
        return None
    return token.group(0).rstrip(".,;:")


def _heuristic_call(task: str, offered: set[str]) -> tuple[str, dict] | None:
    """Verb heuristics (D-OPT2-3 rule 4). Order: list, read, write, code_map."""
    lowered = task.lower()
    if ("list_files" in lowered or "list files" in lowered
            or "list the files" in lowered) and "list_files" in offered:
        path = _path_after(task, r"(?:list_files|list (?:the )?files)\b[^.]*?(?:in|under|of|at)\s+")
        # Only a path-like token counts ("List the files in the current
        # directory" has none — "the" is not a path); else list ".".
        if path and not (path.startswith((".", "/")) or "/" in path):
            path = None
        return ("list_files", {"path": (path or ".").rstrip("/") or "."})
    if ("read_file" in lowered or re.search(r"\bread (?:the )?file\b", lowered)) \
            and "read_file" in offered:
        path = _path_after(task, r"(?:read_file|read (?:the )?file)\s+")
        if path:
            return ("read_file", {"path": path})
    if ("write_file" in lowered
            or re.search(r"\b(?:create|write) (?:a )?file\b", lowered)) \
            and "write_file" in offered:
        path = _path_after(task, r"(?:write_file|(?:create|write) (?:a )?file)\s+")
        if path:
            content_m = re.search(
                r"(?:content\s*:|with content\s*:?|containing\s*:?)\s*(.*)",
                task, re.IGNORECASE | re.DOTALL)
            content = content_m.group(1).strip().strip("\"'") if content_m else ""
            return ("write_file", {
                "path": path,
                "content": content or "Hello from the mock agent.",
            })
    if ("code_map" in lowered or "code map" in lowered or "find code" in lowered) \
            and "code_map" in offered:
        m = re.search(r"(?:code_map|code map|find code)\s*(?:for\s+)?(.*)",
                      task, re.IGNORECASE | re.DOTALL)
        query = (m.group(1).strip() if m else "") or task
        return ("code_map", {"query": query[:500]})
    return None


_MOCK_PROVIDER: MockProvider | None = None


def get_mock_provider() -> MockProvider:
    """The mock provider instance for the agent loop (no key, local config)."""
    global _MOCK_PROVIDER
    if _MOCK_PROVIDER is None:
        _MOCK_PROVIDER = MockProvider(ProviderConfig(
            provider_id="mock",
            label="Mock",
            local=True,
            env_key_name="",
            api_base="",
            model_endpoint="",
            litellm_prefix="mock/",
        ))
    return _MOCK_PROVIDER


def _extract_tool_directives(task: str, offered: set[str]) -> list[tuple[str, dict]]:
    """All ``{"tool"/"tools": ...}`` directives naming offered tools.

    Brace-matching respects JSON strings so nested argument objects
    and escaped newlines survive. Unoffered tools never emit.
    """
    directives: list[tuple[str, dict]] = []
    for start, char in enumerate(task or ""):
        if char != "{":
            continue
        depth = 0
        in_string = False
        escaped = False
        for end in range(start, len(task)):
            ch = task[end]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        payload = json.loads(task[start:end + 1])
                    except (ValueError, TypeError):
                        break
                    items = []
                    if isinstance(payload, dict):
                        if isinstance(payload.get("tools"), list):
                            items = payload["tools"]
                        elif payload.get("tool"):
                            items = [payload]
                    for item in items:
                        if (isinstance(item, dict)
                                and item.get("tool") in offered
                                and isinstance(item.get("arguments"), dict)):
                            directives.append(
                                (str(item["tool"]), item["arguments"]))
                    if directives:
                        return directives
                    break
    return directives
