"""Structured tool fallback for models without native tool calling
(P9-AGENT-LIVE).

Any capable model should be able to drive Sangam live. Models with
native tool calling use the provider tool path; models without it
(some local / small models) get this structured path instead: the
offered tools are described in a system instruction, the model
answers with a fenced ``sangam-tool`` JSON directive, and Sangam
parses, validates against the offered set, and executes it through
the same executor, approval tiers and activity events as a native
call. A directive naming an unoffered tool, or malformed JSON, never
executes — it is treated as ordinary text.
"""
from __future__ import annotations

import json
import re
from typing import Any

_DIRECTIVE = re.compile(
    r"```sangam-tool\s*\n(?P<body>.*?)\n?```", re.DOTALL)


def fallback_instruction(tools: list[dict[str, Any]]) -> str:
    """System instruction describing the offered tools + directive format."""
    lines = [
        "You can perform actions in Sangam for the user. To do one, "
        "reply with a fenced block exactly like:",
        "```sangam-tool",
        '{"tool": "<tool name>", "arguments": {<arguments>}}',
        "```",
        "Use only these tools, with exactly their argument names:",
    ]
    for entry in tools:
        function = entry.get("function") or {}
        name = function.get("name") or ""
        if not name:
            continue
        lines.append(
            f"- {name}: {function.get('description') or ''} "
            f"arguments schema: {json.dumps(function.get('parameters') or {})}")
    lines.append(
        "Emit one block per action, then stop. Sangam will run it and "
        "show you the result; then answer the user in plain language. "
        "If no action is needed, just answer normally without a block.")
    return "\n".join(lines)


def parse_tool_directives(
        text: str, offered_names: set[str]) -> tuple[list[dict[str, Any]], str]:
    """Extract valid directives for offered tools from model text.

    Returns ``(calls, cleaned_text)`` where each call is
    ``{"name": ..., "arguments": {...}}`` and cleaned text has every
    directive block removed (valid or not — the raw block is never
    shown to the user). Invalid blocks simply produce no call.
    """
    calls: list[dict[str, Any]] = []

    def _take(match: re.Match) -> str:
        try:
            payload = json.loads(match.group("body").strip())
        except (ValueError, TypeError):
            return ""
        items = payload if isinstance(payload, list) else [payload]
        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get("tool") or item.get("name")
            arguments = item.get("arguments")
            if name in offered_names and isinstance(arguments, dict):
                calls.append({"name": name, "arguments": arguments})
        return ""

    cleaned = _DIRECTIVE.sub(_take, text or "")
    return calls, cleaned.strip()
