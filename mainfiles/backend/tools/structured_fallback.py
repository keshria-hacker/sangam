"""Structured tool fallback for models without native tool calling
(P9-AGENT-LIVE, deepened P10-AGENT).

Any capable model should be able to drive Sangam live. Models with
native tool calling use the provider tool path; models without it
(some local / small models) get this structured path instead: the
offered tools are described in a system instruction, the model
answers with a fenced ``sangam-tool`` JSON directive, and Sangam
parses, validates against the offered set, and executes it through
the same executor, approval tiers and activity events as a native
call. A directive naming an unoffered tool never executes.

P10-AGENT weaker-model robustness: the parser repairs the
malformations small models actually produce — trailing commas,
single-quoted (Python-dict-style) JSON, arguments as a JSON string,
``args``/``parameters``/``input`` alias keys, a ``json`` fence
instead of ``sangam-tool``, a missing closing fence, and a bare
directive with no fence. Repair is syntactic only: the tool must
still be offered and the arguments still pass schema validation
(with the executor's argument repair) before anything runs. Plain
prose JSON that is not a directive shape is left alone. When a
directive attempt is unrepairable, the provider loop gives the model
one bounded repair round (see providers/__init__.py) instead of a
dead end.

P25-AUTO-AGENT: also repaired — a directive with no arguments key
(or ``arguments: null``) for a no-argument tool, name variants
(``Create-Note`` / ``create note``) that map unambiguously to one
offered tool, a ``{"tool_call": {...}}`` wrapper, and the
``<tool_call>`` tags / ``tool`` fence local models emit (whose
markup used to leak into the text shown to the user).
"""
from __future__ import annotations

import ast
import json
import re
from typing import Any

_DIRECTIVE = re.compile(
    r"```sangam-tool\s*\n(?P<body>.*?)(?:\n?```|\Z)", re.DOTALL)
_JSON_FENCE = re.compile(
    r"```(?:json)?\s*\n(?P<body>\{.*?\})\s*\n?```", re.DOTALL)
# P25-AUTO-AGENT: shapes local models emit instead of the taught
# fence. Taken only when they parse to an offered-tool directive,
# like the json fence — quoted examples in prose stay prose.
_TOOL_CALL_TAG = re.compile(
    r"<tool_call>\s*(?P<body>.*?)\s*</tool_call>",
    re.DOTALL | re.IGNORECASE)
_TOOL_FENCE = re.compile(
    r"```(?:tool|function_call|function)\s*\n(?P<body>.*?)"
    r"(?:\n?```|\Z)", re.DOTALL)
_BARE = re.compile(r"\{[^{}]*\"(?:tool|name)\"\s*:.*\}", re.DOTALL)
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_ARG_KEYS = ("arguments", "args", "parameters", "input", "params")


def _loads_tolerant(text: str) -> Any:  # noqa: PLR0912 — tolerant-parse ladder
    """Parse JSON tolerantly: strict, then trailing-comma repair,
    then Python-literal (single quotes / True / None). None on fail."""
    text = (text or "").strip()
    if not text:
        return None
    for candidate in (text, _TRAILING_COMMA.sub(r"\1", text)):
        try:
            return json.loads(candidate)
        except (ValueError, TypeError, RecursionError):
            pass
    # First balanced {...} / [...] span, ignoring trailing prose.
    start = next((i for i, ch in enumerate(text) if ch in "{["), None)
    if start is not None:
        depth = 0
        in_string = False
        escape = False
        for index in range(start, len(text)):
            ch = text[index]
            if in_string:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch in "{[":
                depth += 1
            elif ch in "}]":
                depth -= 1
                if depth == 0:
                    span = text[start:index + 1]
                    parsed = _loads_tolerant(span) \
                        if span != text else None
                    if parsed is not None:
                        return parsed
                    break
    try:
        return ast.literal_eval(_TRAILING_COMMA.sub(r"\1", text))
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None


def parse_arguments_json(text: Any) -> dict[str, Any]:
    """Native tool-call arguments string -> dict, tolerantly.

    Providers stream arguments as a JSON string; weaker models emit
    trailing commas / single quotes / trailing prose. Anything that
    does not parse to an object becomes {} (validation then reports
    the missing required arguments and the model can retry) — never
    a guessed value.
    """
    if isinstance(text, dict):
        return text
    if not isinstance(text, str) or not text.strip():
        return {}
    parsed = _loads_tolerant(text)
    return parsed if isinstance(parsed, dict) else {}


def _normalised_name_map(offered_names: set[str]) -> dict[str, str]:
    """Variant spelling -> offered name, unambiguous entries only.

    P25-AUTO-AGENT: small models emit ``Create-Note`` / ``create
    note`` for ``create_note``. A variant repairs only when it maps
    to exactly one offered tool; if two offered tools normalise to
    the same key, that key is dropped — never guess which ran.
    """
    mapping: dict[str, str] = {}
    ambiguous: set[str] = set()
    for offered in offered_names:
        key = re.sub(r"[\s\-]+", "_", offered.strip().lower())
        if key in mapping and mapping[key] != offered:
            ambiguous.add(key)
        else:
            mapping[key] = offered
    for key in ambiguous:
        mapping.pop(key, None)
    return mapping


def _directive_calls(payload: Any,
                     offered_names: set[str]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    items = payload if isinstance(payload, list) else [payload]
    variants = _normalised_name_map(offered_names)
    for item in items:
        if not isinstance(item, dict):
            continue
        # {"tool_call": {...}} / {"function_call": {...}} wrapper.
        for wrapper in ("tool_call", "function_call"):
            if isinstance(item.get(wrapper), dict):
                item = item[wrapper]  # noqa: PLW2901 — unwrap in place
                break
        name = item.get("tool") or item.get("name") or item.get("function")
        if isinstance(name, dict):  # {"function": {"name": ..., ...}}
            arguments = name.get("arguments")
            name = name.get("name")
        else:
            arguments = next((item[key] for key in _ARG_KEYS
                              if key in item), None)
        if isinstance(arguments, str):
            arguments = parse_arguments_json(arguments)
        if arguments is None:
            # No arguments key (or null): a no-argument tool call —
            # but only in directive shape. Prose data that merely
            # names a tool ({"name": "list_notes", "age": 3}) is
            # not a call. Schema validation still refuses the call
            # if the tool in fact needs arguments; repair never
            # invents values.
            directive_keys = {"tool", "name", "function", "id",
                              "type", *_ARG_KEYS}
            if set(item) - directive_keys:
                continue
            arguments = {}
        if isinstance(name, str) and name not in offered_names:
            name = variants.get(
                re.sub(r"[\s\-]+", "_", name.strip().lower()), name)
        if name in offered_names and isinstance(arguments, dict):
            calls.append({"name": name, "arguments": arguments})
    return calls


def _schema_shorthand(parameters: dict[str, Any]) -> str:
    """Compact argument list: ``title* (string), pinned (boolean)``.

    ``*`` marks required. Far fewer tokens than a raw JSON-schema
    dump, and small models follow it better.
    """
    properties = parameters.get("properties") or {}
    required = set(parameters.get("required") or [])
    parts = []
    for name, schema in properties.items():
        kind = schema.get("type") or "value"
        if "enum" in schema:
            kind = "|".join(str(option) for option in schema["enum"])
        mark = "*" if name in required else ""
        parts.append(f"{name}{mark} ({kind})")
    return ", ".join(parts) or "no arguments"


def fallback_instruction(tools: list[dict[str, Any]]) -> str:
    """System instruction describing the offered tools + directive format."""
    lines = [
        "You can perform actions in Sangam for the user. To do one, "
        "reply with a fenced block exactly like:",
        "```sangam-tool",
        '{"tool": "<tool name>", "arguments": {<arguments>}}',
        "```",
        "Rules: valid JSON only (double quotes, no trailing commas); "
        "numbers and true/false without quotes; use exactly the "
        "argument names listed (* = required); one block per action, "
        "then stop. Sangam will run it and show you the result; then "
        "answer the user in plain language. If no action is needed, "
        "just answer normally without a block.",
        "Tools you may use:",
    ]
    example = None
    for entry in tools:
        function = entry.get("function") or {}
        name = function.get("name") or ""
        if not name:
            continue
        parameters = function.get("parameters") or {}
        lines.append(
            f"- {name}: {function.get('description') or ''} "
            f"Arguments: {_schema_shorthand(parameters)}")
        if example is None:
            required = parameters.get("required") or []
            example_args = dict.fromkeys(required, "...")
            example = json.dumps({"tool": name,
                                  "arguments": example_args})
    if example:
        lines.append(f"Example: ```sangam-tool\n{example}\n```")
    return "\n".join(lines)


_DIRECTIVE_OPENERS = ("```sangam-tool", "```tool", "```function_call",
                      "```function", "<tool_call")


def streamable_prefix(text: str, emitted: str) -> str:
    """P46-CHAT: the part of ``text`` safe to stream to the user now.

    Structured-fallback replies used to be withheld whole until the
    round ended, so a model without native tools never streamed.
    Prose streams as it arrives; only a possible directive tail is
    held back: an open directive fence/tag, or a trailing partial
    opener (`` `` ``, `` ```sanga ``) that could still become one.
    ``emitted`` is what was already streamed for this round.
    """
    hold = len(text)
    lowered = text.lower()
    for opener in _DIRECTIVE_OPENERS:
        index = lowered.find(opener)
        if index != -1:
            hold = min(hold, index)
    # Trailing partial opener: the longest suffix that is a prefix of
    # an opener (covers a lone backtick run still forming a fence).
    for opener in _DIRECTIVE_OPENERS:
        for size in range(min(len(opener) - 1, len(text)), 0, -1):
            if lowered.endswith(opener[:size]):
                hold = min(hold, len(text) - size)
                break
    safe = text[:hold]
    if safe.startswith(emitted):
        return safe[len(emitted):]
    return ""


def parse_tool_directives(
        text: str, offered_names: set[str]) -> tuple[list[dict[str, Any]], str]:
    """Extract valid directives for offered tools from model text.

    Returns ``(calls, cleaned_text)`` where each call is
    ``{"name": ..., "arguments": {...}}`` and cleaned text has every
    directive block removed (valid or not — the raw block is never
    shown to the user). Invalid blocks simply produce no call.
    """
    calls: list[dict[str, Any]] = []
    cleaned = text or ""
    # P10-STRESS: one model reply must not queue thousands of tool
    # executions; extra directives stay unexecuted text.
    max_calls = 16

    def _take(match: re.Match) -> str:
        if len(calls) < max_calls:
            calls.extend(_directive_calls(
                _loads_tolerant(match.group("body")), offered_names)
                [:max_calls - len(calls)])
        return ""

    cleaned = _DIRECTIVE.sub(_take, cleaned)
    if not calls:
        # A tool_call tag, a tool/json fence, or a bare directive:
        # only taken when it parses to an offered-tool directive
        # shape — ordinary prose JSON (data the user asked for) is
        # never swallowed, and the markup of a taken directive
        # never leaks into the shown text.
        for pattern in (_TOOL_CALL_TAG, _TOOL_FENCE, _JSON_FENCE, _BARE):
            found: list[dict[str, Any]] = []

            def _take_maybe(match: re.Match, found=found) -> str:
                parsed_calls = _directive_calls(
                    _loads_tolerant(match.group("body")
                                    if "body" in match.re.groupindex
                                    else match.group(0)),
                    offered_names)
                if parsed_calls:
                    found.extend(parsed_calls)
                    return ""
                return match.group(0)

            cleaned = pattern.sub(_take_maybe, cleaned)
            if found:
                calls = found[:max_calls]
                break
    return calls, cleaned.strip()


def attempted_directive(text: str) -> bool:
    """Whether the model tried to emit a directive (for repair round).

    True when a sangam-tool fence or tool_call tag is present but
    produced no valid call — the provider loop then asks the model
    once to fix it.
    """
    lowered = (text or "").lower()
    return "sangam-tool" in lowered or "<tool_call>" in lowered
