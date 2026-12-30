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

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

# P9-PERF: resolve LiteLLM's cost table once per process; a FAILED
# resolution is cached too (pricing is consulted twice per
# gateway/chat turn). The cache is keyed by the module object in
# sys.modules, so a stub installed later (tests) or a real module
# replacing a stub re-resolves.
#
# WB-STARTUP: never IMPORT litellm just to price a turn. Importing it
# measured 11 s wall on the verification VM (it also fetches its
# remote price map at import), and pricing runs on the first chat
# turn even for Ollama/mock/native providers — the first message
# after opening Sangam stalled for seconds before the first token
# (first mock reply 6-11 s; 0.56 s once warm). Instead read the
# price table JSON bundled in the installed litellm package
# directly, the same no-import trick context_manager uses for its
# tokenizer files. If litellm is already loaded (a litellm-backed
# provider turn imported it), its fuller in-memory table wins; the
# bundled file covers the common models and anything absent stays
# honestly unknown.
_MISSING = object()
_table_cache: tuple[Any, dict | None] | None = None


def _bundled_table() -> dict | None:
    try:
        spec = importlib.util.find_spec("litellm")
        if spec is None or not spec.origin:
            return None
        path = (Path(spec.origin).parent
                / "model_prices_and_context_window_backup.json")
        table = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — pricing is best-effort, never fatal
        return None
    return table if isinstance(table, dict) else None


def _cost_table() -> dict | None:
    global _table_cache  # noqa: PLW0603 — process-wide cache (cf. http_client)
    module = sys.modules.get("litellm", _MISSING)
    if _table_cache is not None and _table_cache[0] is module:
        return _table_cache[1]
    if module is _MISSING:
        resolved = _bundled_table()
    else:
        table = getattr(module, "model_cost", None)
        resolved = table if isinstance(table, dict) else None
    _table_cache = (module, resolved)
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
        # P32-AUTO-AGENT: NaN/infinity prices are not prices.
        # NaN compared false against every budget cap and the
        # estimate reserved as zero cost — a broken price must
        # read as honestly unknown, never as a number.
        import math

        if not (math.isfinite(input_price)
                and math.isfinite(output_price)) \
                or input_price < 0 or output_price < 0:
            continue
        return (input_price, output_price)
    return None
