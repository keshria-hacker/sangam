"""Model pricing from LiteLLM's bundled cost table.

Sangam's agent CostMeter previously needed an explicit
``price_per_1k_usd`` to report any cost at all, and no production
caller passed one — so a saved agent ``cost_budget`` could never be
enforced and every run reported ``cost_known: False``. This module
derives per-token input/output prices from the model LiteLLM already
knows, offline, with no network call and no fabricated fallback:

- Lookup order: the id as given, then the id with a provider prefix
  stripped (``openai/gpt-4o-mini`` -> ``gpt-4o-mini``), because
  LiteLLM's table is keyed mostly by bare model names.
- Any failure (LiteLLM missing, model absent, price fields absent or
  non-numeric) returns ``None``: an unknown price stays unknown, it
  is never replaced with a made-up rate.
"""
from __future__ import annotations

import sys
from typing import Any

# P9-PERF: resolve LiteLLM's cost table once per process. The import
# itself is cached by sys.modules when it succeeds, but a FAILED
# import (LiteLLM absent, or its import raising — e.g. a proxy env
# httpx cannot parse) is retried in full on every call, and pricing
# is consulted twice per gateway/chat turn: measured ~120-170 ms CPU
# per retry on the Phase 9 VM, i.e. a third of a second of pure
# overhead before the first token. The cache is keyed by the module
# object in sys.modules, so a stub installed later (tests) or a real
# module replacing a stub re-resolves; a cached failure is only
# reused while no litellm module has appeared.
_MISSING = object()
_table_cache: tuple[Any, dict | None] | None = None


def _cost_table() -> dict | None:
    global _table_cache  # noqa: PLW0603 — process-wide cache (cf. http_client)
    module = sys.modules.get("litellm", _MISSING)
    if _table_cache is not None and _table_cache[0] is module:
        return _table_cache[1]
    try:
        import litellm

        table = litellm.model_cost
    except Exception:  # noqa: BLE001 — pricing is best-effort, never fatal
        _table_cache = (sys.modules.get("litellm", _MISSING), None)
        return None
    resolved = table if isinstance(table, dict) else None
    _table_cache = (litellm, resolved)
    return resolved


def model_prices(litellm_model_id: str | None) -> tuple[float, float] | None:
    """Return (input_cost_per_token, output_cost_per_token) or None."""
    if not litellm_model_id or not isinstance(litellm_model_id, str):
        return None
    table = _cost_table()
    if table is None:
        return None
    candidates = [litellm_model_id]
    if "/" in litellm_model_id:
        candidates.append(litellm_model_id.split("/", 1)[1])
    for candidate in candidates:
        entry = table.get(candidate)
        if not isinstance(entry, dict):
            continue
        try:
            input_price = float(entry["input_cost_per_token"])
            output_price = float(entry["output_cost_per_token"])
        except (KeyError, TypeError, ValueError):
            continue
        if input_price < 0 or output_price < 0:
            continue
        return (input_price, output_price)
    return None
