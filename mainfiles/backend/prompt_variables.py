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

MAX_VARIABLES = 50
MAX_VALUE_LENGTH = 20_000

_NAME_START = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")
_NAME_CHARS = _NAME_START | frozenset(
    "0123456789_-")


def _token_at(body: str, start: int, close_hint: int):
    """Parse one ``{{name(=default)?}}`` at ``start`` (the first
    ``{``). Returns ((end, name, default) or None, first ``}`` at
    or after the default scan) — the hint keeps repeated failed
    defaults linear instead of rescanning for ``}`` each time.

    FIX23-SPEED: this replaces a regex whose ``[^}]*`` default
    backtracked quadratically on unclosed placeholders — a saved
    prompt body of ``{{a=`` x 8,000 (32 KB, inside the 100 KB cap)
    took ~13.6 s of event-loop time in parse/render, and x 20,000
    did not finish in 60 s. The manual scan is linear and matches
    the regex exactly: a default cannot contain ``}``, so the
    first ``}`` must be the closing pair.
    """
    n = len(body)
    i = start + 2
    if i >= n or body[i] not in _NAME_START:
        return None, close_hint
    j = i + 1
    limit = min(n, i + 64)
    while j < limit and body[j] in _NAME_CHARS:
        j += 1
    name = body[i:j]
    if body.startswith("}}", j):
        return (j + 2, name, None), close_hint
    if j < n and body[j] == "=":
        close = close_hint if close_hint > j else body.find("}", j + 1)
        if close != -1 and body.startswith("}}", close):
            return (close + 2, name, body[j + 1:close]), close
        return None, close
    return None, close_hint


def _tokens(body: str):
    """Yield (start, end, name, default, escaped) per placeholder,
    left to right, non-overlapping — the old regex finditer order.
    A failed ``{{`` advances one character, so ``{{{name}}}`` still
    finds the token at index 1."""
    pos = 0
    close_hint = body.find("}")
    while True:
        start = body.find("{{", pos)
        if start == -1 or close_hint == -1:
            # No closing brace left: no later token can complete.
            return
        if close_hint < start:
            close_hint = body.find("}", start)
            if close_hint == -1:
                return
        parsed, close_hint = _token_at(body, start, close_hint)
        if parsed is None:
            pos = start + 1
            continue
        end, name, default = parsed
        escaped = start > pos and body[start - 1] == "\\"
        yield (start - 1 if escaped else start), end, name, default, escaped
        pos = end


def parse_variables(body: str) -> list[dict]:
    """Declared variables in first-appearance order.

    Each entry: ``{"name", "default" (str|None), "required" (bool)}``.
    Escaped placeholders declare nothing.
    """
    seen: dict[str, dict] = {}
    for _start, _end, name, default, escaped in _tokens(body or ""):
        if escaped or name in seen:
            continue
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
    text = body or ""
    matches = list(_tokens(text))
    # Declared defaults: first declaration wins, capped exactly as
    # parse_variables caps (a 51st variable's default is not
    # declared, so it renders missing unless supplied).
    declared: dict[str, str | None] = {}
    for _start, _end, name, default, escaped in matches:
        if escaped or name in declared:
            continue
        declared[name] = default
        if len(declared) >= MAX_VARIABLES:
            break
    missing: list[str] = []
    parts: list[str] = []
    pos = 0
    for start, end, name, _default, escaped in matches:
        parts.append(text[pos:start])
        if escaped:
            parts.append(text[start + 1:end])
        elif name in supplied:
            parts.append(supplied[name])
        elif declared.get(name) is not None:
            parts.append(declared[name])
        else:
            if name not in missing:
                missing.append(name)
            parts.append(text[start:end])
        pos = end
    parts.append(text[pos:])
    return "".join(parts), missing
