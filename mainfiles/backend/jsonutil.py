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
