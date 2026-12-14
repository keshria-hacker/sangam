"""prompt_variables.py — ``{{variable}}`` placeholders in saved prompts (P7-11).

Syntax (Sangam's own, ideas only from peer prompt libraries):

* ``{{name}}`` — required variable, filled in at use time.
* ``{{name=default}}`` — variable with a default (may be empty:
  ``{{name=}}``); the fill-in dialog prefills it and it may be left
  as-is. The first declaration of a name wins for its default.
* ``\\{{name}}`` — escaped: renders literally as ``{{name}}``.

Names are ``[A-Za-z][A-Za-z0-9_-]{0,63}``. Anything else inside
``{{ }}`` (spaces, punctuation, an unclosed brace) is plain text and
is left untouched — a prompt about templating itself must not break.
Rendering never invents values: a required variable with no value
and no default is reported missing, and the caller refuses.
"""
from __future__ import annotations

import re

MAX_VARIABLES = 50
MAX_VALUE_LENGTH = 20_000

# Escaped form first so the renderer can tell them apart.
_TOKEN = re.compile(
    r"\\(?P<escaped>\{\{[A-Za-z][A-Za-z0-9_-]{0,63}(?:=[^}]*)?\}\})"
    r"|\{\{(?P<name>[A-Za-z][A-Za-z0-9_-]{0,63})(?:=(?P<default>[^}]*))?\}\}"
)


def parse_variables(body: str) -> list[dict]:
    """Declared variables in first-appearance order.

    Each entry: ``{"name", "default" (str|None), "required" (bool)}``.
    Escaped placeholders declare nothing.
    """
    seen: dict[str, dict] = {}
    for match in _TOKEN.finditer(body or ""):
        name = match.group("name")
        if name is None or name in seen:
            continue
        default = match.group("default")
        seen[name] = {
            "name": name,
            "default": default,
            "required": default is None,
        }
        if len(seen) >= MAX_VARIABLES:
            break
    return list(seen.values())


def render_prompt(body: str, values: dict | None = None) -> tuple[str, list[str]]:
    """Render ``body`` with ``values``; return (text, missing_names).

    A supplied value wins over the default (an explicitly empty
    string is a value). Unknown supplied names are ignored. When
    ``missing`` is non-empty the text still renders with the missing
    placeholders left in place, so callers can show exactly what is
    unfilled — but they must not send it as a finished prompt.
    """
    supplied = {}
    for key, value in (values or {}).items():
        if isinstance(key, str) and isinstance(value, str):
            supplied[key] = value[:MAX_VALUE_LENGTH]
    declared = {v["name"]: v for v in parse_variables(body)}
    missing: list[str] = []

    def _sub(match: re.Match) -> str:
        if match.group("escaped") is not None:
            return match.group("escaped")
        name = match.group("name")
        if name in supplied:
            return supplied[name]
        default = declared.get(name, {}).get("default")
        if default is not None:
            return default
        if name not in missing:
            missing.append(name)
        return match.group(0)

    return _TOKEN.sub(_sub, body or ""), missing
