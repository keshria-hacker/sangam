"""jsonutil.py — one guarded pattern for parsing database-stored JSON.

Stabilisation batch 6 (D-STAB6-2): the codebase already had the guarded
pattern inlined at a dozen sites (``try/except (ValueError, TypeError)``
around ``json.loads``, e.g. ``agents_routes.py:54,376`` and
``chat_stream_routes.py:186,451,833,1529,1763``) but ~45 DB-stored-JSON
reads were unguarded, so one corrupt/hand-edited/legacy row 500d the
read. Forty-five inline try blocks would be a huge noisy diff, and the
``_out`` helpers build dict literals, which cannot hold a try/except
without restructuring every return — so the same pattern lives here
once, with the same exception types and the same fallback shape
(corrupt → the caller's default), and every newly-guarded site calls
it. Pre-existing inline guards are left as they are.

P33-STRESS adds the write-side mirror: several persisted ``*_json``
columns capped size by slicing the serialised string
(``json.dumps(steps)[:50000]``), which past the cap stores invalid
JSON — tolerant readers then degrade to ``[]``/``{}`` and a long
run's whole step history / a document checkpoint silently vanishes
on the next read, with append writers restarting from empty.
``dumps_bounded_list``/``dumps_bounded_value`` keep the same caps
but always store valid JSON (newest items kept, long strings
shortened before anything structural is dropped).

``loads_or(raw, default)`` returns ``default`` when ``raw`` is empty,
when parsing raises ``ValueError``/``TypeError``, or when the parsed
value is not the shape the caller asked for (a corrupt row could parse
as a bare string/number and break a later ``.get()``). ``default`` is
returned as-is, so callers that pass a literal ``{}``/``[]`` get a
fresh literal each call; callers passing a shared object should copy
it if they mutate the result.
"""

from __future__ import annotations

import json
from typing import Any


def loads_or(raw: Any, default: Any) -> Any:
    """Parse DB-stored JSON, returning ``default`` when it is corrupt.

    ``raw`` is normally a ``str`` column value (``*_json`` /
    ``settings_json`` / ``tags``). Empty/``None`` short-circuits to the
    default without parsing. A parsed value whose type does not match
    the default's (dict vs list vs scalar) is also treated as corrupt:
    the column is documented as holding that one shape, so a different
    shape is a hand-edited row, not a valid value.
    """
    if raw is None or raw == "":
        return default
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError, RecursionError):  # P12-STRESS: deep nesting
        return default
    if default is not None and not isinstance(parsed, type(default)):
        return default
    return parsed


def dumps_prefix(value: Any, cap: int, *,
                 ensure_ascii: bool = True) -> str:
    """``json.dumps(value, default=str)[:cap]`` without building
    the whole serialisation first (FIX44-D: workflow step
    previews serialised whole node inputs/outputs — megabytes —
    to keep 401 chars). The encoder streams; accumulation stops
    once the cap is covered, so the result is the exact prefix
    whenever dumps would have succeeded within the cap."""
    encoder = json.JSONEncoder(ensure_ascii=ensure_ascii,
                               default=str)
    parts: list[str] = []
    size = 0
    for chunk in encoder.iterencode(value):
        parts.append(chunk)
        size += len(chunk)
        if size >= cap:
            break
    return "".join(parts)[:cap]


def _shrink_strings(value: Any, max_str: int) -> Any:
    if isinstance(value, str):
        return value if len(value) <= max_str else value[:max_str]
    if isinstance(value, dict):
        return {key: _shrink_strings(item, max_str)
                for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_shrink_strings(item, max_str) for item in value]
    return value


def dumps_bounded_value(value: Any, cap: int) -> str:
    """Serialise ``value`` to at most ``cap`` chars of valid JSON.

    Long strings are shortened (binary search on the per-string
    limit) before anything structural is dropped; if even empty
    strings cannot fit (a huge key set), the value degrades to
    ``{}``/``[]`` rather than invalid JSON.
    """
    text = json.dumps(value, default=str)
    if len(text) <= cap:
        return text
    lo, hi = 0, max(len(text), 1)
    best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = json.dumps(_shrink_strings(value, mid), default=str)
        if len(candidate) <= cap:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    if best is not None:
        return best
    return "{}" if isinstance(value, dict) else "[]"


def dumps_bounded_list(items: list, cap: int, *,
                       keep_first: bool = False) -> str:
    """Serialise a list to at most ``cap`` chars of valid JSON,
    keeping the newest items that fit (plus the first item when
    ``keep_first``). Item sizes are measured once, so a very long
    history costs one serialisation per item, not per retry."""
    items = list(items or [])
    text = json.dumps(items, default=str)
    if len(text) <= cap:
        return text
    head = items[:1] if keep_first and items else []
    tail = items[len(head):]
    sizes = [len(json.dumps(item, default=str)) + 2 for item in tail]
    budget = cap - len(json.dumps(head, default=str)) - 2
    kept: list = []
    used = 0
    for item, size in zip(reversed(tail), reversed(sizes), strict=True):
        if used + size > budget and kept:
            break
        kept.append(item)
        used += size
    kept.reverse()
    result = head + kept
    text = json.dumps(result, default=str)
    if len(text) <= cap:
        return text
    # One oversized item (or head + newest still too big): shorten
    # strings inside what we kept rather than dropping it whole.
    return dumps_bounded_value(result, cap)
