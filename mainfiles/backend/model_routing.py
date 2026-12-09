"""model_routing.py — latency- and cost-aware model selection (SG-0715/0716).

Pure functions over caller-supplied data: a candidate catalog, recorded
per-model performance, and an optional per-run cost cap. Nothing here
calls a provider or invents a number:

- Prices come from the candidate's own catalog prices, else LiteLLM's
  bundled cost table via ``providers.pricing.model_prices``. A model
  with no known price reports an unknown estimated cost (``None``) —
  it is never assigned a made-up rate, and an unknown cost never
  excludes a model from selection (the cap cannot be proven exceeded).
- Latency comes from recorded analytics (``analytics.stats``
  ``get_model_performance``: average ``duration_ms`` over the user's
  own ``MESSAGE_SENT`` events). A model with no recorded runs sorts
  after models with known latency, never ahead of them on a guess.
- Capability needs are a soft score, never a hard filter (D-EVAL-7):
  a catalog without capability flags still yields a recommendation,
  with ``capability_matches`` reported so the UI can show what was
  and wasn't met.

The cost cap governs selection/recommendation only (D-EVAL-6): there
is no server-side enforcement point on chat sends, and this module
does not add one.
"""
from __future__ import annotations

from typing import Any

DEFAULT_EST_INPUT_TOKENS = 1000
DEFAULT_EST_OUTPUT_TOKENS = 500

TASK_PRESETS: dict[str, dict[str, Any]] = {
    "coding": {
        "label": "Coding",
        "needs": ["tools", "reasoning"],
        "prefer": "latency",
        "blurb": "A model that can call tools and reason about code, preferring the fastest recorded reply.",
    },
    "research": {
        "label": "Research",
        "needs": ["citations", "documents"],
        "prefer": "latency",
        "blurb": "A model that can cite sources and read documents, preferring the fastest recorded reply.",
    },
    "writing": {
        "label": "Writing",
        "needs": ["structured_output"],
        "prefer": "cost",
        "blurb": "A model that can follow a structured output shape, preferring the cheapest estimated run.",
    },
    "learning": {
        "label": "Learning",
        "needs": [],
        "prefer": "context",
        "blurb": "No capability gate: the largest context window for study material, then the cheapest estimated run.",
    },
    # Vision batch (D-VIS-8): capability-aware routing to compatible
    # vision / generation models. "vision" needs image input; "multimodal"
    # needs image + audio input. The soft-score rule (D-EVAL-7) still
    # applies: a model missing a need is ranked down, never hard-filtered.
    "vision": {
        "label": "Vision",
        "needs": ["chat_image_input"],
        "prefer": "latency",
        "blurb": "A model that can receive images, preferring the fastest recorded reply.",
    },
    "multimodal": {
        "label": "Multimodal",
        "needs": ["chat_image_input", "chat_audio_input"],
        "prefer": "latency",
        "blurb": "A model that can receive images and audio, preferring the fastest recorded reply.",
    },
}


def _candidate_field(candidate: dict[str, Any], field: str) -> Any:
    if isinstance(candidate, dict):
        return candidate.get(field)
    return getattr(candidate, field, None)


def _capabilities(candidate: dict[str, Any]) -> dict[str, Any]:
    caps = _candidate_field(candidate, "capabilities")
    if caps is None:
        return {}
    if isinstance(caps, dict):
        return caps
    if hasattr(caps, "model_dump"):
        try:
            dumped = caps.model_dump()
            return dumped if isinstance(dumped, dict) else {}
        except Exception:  # noqa: BLE001 — a broken capabilities object is "no flags"
            return {}
    return {k: getattr(caps, k) for k in dir(caps) if not k.startswith("_")}


def _prices(candidate: dict[str, Any]) -> tuple[float | None, float | None]:
    """(input_price_per_token, output_price_per_token) or (None, None)."""
    in_price = _candidate_field(candidate, "input_price_per_token_usd")
    out_price = _candidate_field(candidate, "output_price_per_token_usd")
    if in_price is not None and out_price is not None:
        try:
            return float(in_price), float(out_price)
        except (TypeError, ValueError):
            return None, None
    litellm_id = (
        _candidate_field(candidate, "litellm_id")
        or _candidate_field(candidate, "id")
    )
    if not isinstance(litellm_id, str) or not litellm_id:
        return None, None
    try:
        from .providers.pricing import model_prices
    except Exception:  # noqa: BLE001 — pricing is best-effort, never fatal
        return None, None
    priced = model_prices(litellm_id)
    return priced if priced is not None else (None, None)


def estimate_run_cost_usd(
    candidate: dict[str, Any],
    input_tokens: int = DEFAULT_EST_INPUT_TOKENS,
    output_tokens: int = DEFAULT_EST_OUTPUT_TOKENS,
) -> float | None:
    """Estimated USD for one run, or None when the price is unknown."""
    in_price, out_price = _prices(candidate)
    if in_price is None or out_price is None:
        return None
    if in_price < 0 or out_price < 0:
        return None
    return round(in_price * input_tokens + out_price * output_tokens, 10)


def _capability_matches(candidate: dict[str, Any], required: tuple[str, ...] | list[str]) -> int:
    caps = _capabilities(candidate)
    return sum(1 for flag in required if caps.get(flag) is True)


def select_model(
    candidates: list[dict[str, Any]],
    stats: dict[str, dict[str, Any]] | None = None,
    *,
    max_cost_usd: float | None = None,
    required_capabilities: tuple[str, ...] | list[str] = (),
    prefer: str = "latency",
    est_input_tokens: int = DEFAULT_EST_INPUT_TOKENS,
    est_output_tokens: int = DEFAULT_EST_OUTPUT_TOKENS,
) -> dict[str, Any]:
    """Pick one model from ``candidates`` by capability, latency, cost.

    ``stats`` maps model id -> ``{"avg_duration_ms": float|None,
    "avg_cost_usd": float|None, "runs": int}`` (recorded analytics).
    ``max_cost_usd`` (None or <= 0 = no limit) excludes candidates whose
    estimated cost exceeds it; when every candidate is excluded the
    selection refuses (``model_id`` None, ``refused`` True) instead of
    silently picking an over-cap model. ``prefer`` is "latency", "cost"
    or "context".
    """
    stats = stats or {}
    required = list(required_capabilities)
    if prefer not in ("latency", "cost", "context"):
        raise ValueError(f"Unknown preference: {prefer!r}")
    if est_input_tokens < 0 or est_output_tokens < 0:
        raise ValueError("Estimated token counts must be >= 0.")
    if max_cost_usd is not None and max_cost_usd < 0:
        raise ValueError("max_cost_usd must be >= 0.")

    cap = max_cost_usd if (max_cost_usd and max_cost_usd > 0) else None
    scored: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for candidate in candidates:
        model_id = _candidate_field(candidate, "id")
        if not isinstance(model_id, str) or not model_id:
            continue
        est_cost = estimate_run_cost_usd(candidate, est_input_tokens, est_output_tokens)
        if cap is not None and est_cost is not None and est_cost > cap:
            excluded.append({
                "model": model_id,
                "reason": f"estimated cost ${est_cost:.4f} exceeds the ${cap:.4f} per-run cap",
                "estimated_cost_usd": est_cost,
            })
            continue
        stat = stats.get(model_id) or {}
        latency = stat.get("avg_duration_ms")
        latency = float(latency) if isinstance(latency, (int, float)) else None
        scored.append({
            "model": model_id,
            "estimated_cost_usd": est_cost,
            "avg_duration_ms": latency,
            "runs": stat.get("runs", 0) if isinstance(stat.get("runs"), int) else 0,
            "capability_matches": _capability_matches(candidate, required),
            "context_window": _candidate_field(candidate, "context_window"),
        })

    base = {
        "model_id": None,
        "refused": False,
        "reason": "",
        "estimated_cost_usd": None,
        "avg_duration_ms": None,
        "capability_matches": 0,
        "required_capabilities": required,
        "prefer": prefer,
        "max_cost_usd": cap,
        "estimate_tokens": {"input": est_input_tokens, "output": est_output_tokens},
        "excluded": excluded,
        "candidates_considered": len(scored),
        # P3-11: the scored audit log — every considered candidate
        # with its dimension values, in rank order (filled below).
        # These are the same numbers the ranking itself used, so a
        # pre-run estimate can show the choice AND its audit log
        # without re-scoring (and without inventing a score).
        "scores": [],
    }
    if not scored:
        base["refused"] = True
        base["reason"] = (
            "Every candidate exceeds the per-run cost cap."
            if excluded
            else "No usable candidates were supplied."
        )
        return base

    def prefer_key(row: dict[str, Any]) -> tuple:
        if prefer == "latency":
            latency = row["avg_duration_ms"]
            return (latency is None, latency if latency is not None else 0)
        if prefer == "cost":
            cost = row["estimated_cost_usd"]
            return (cost is None, cost if cost is not None else 0)
        context = row["context_window"]
        context = context if isinstance(context, int) else 0
        return (-context,)

    scored.sort(key=lambda row: (-row["capability_matches"], prefer_key(row), row["model"]))
    best = scored[0]
    base["scores"] = [dict(row) for row in scored]
    base.update({
        "model_id": best["model"],
        "estimated_cost_usd": best["estimated_cost_usd"],
        "avg_duration_ms": best["avg_duration_ms"],
        "capability_matches": best["capability_matches"],
        "reason": (
            f"Best match: {best['capability_matches']}/{len(required)} required "
            f"capabilities, preferred by {prefer}."
            if required
            else f"Best match, preferred by {prefer}."
        ),
    })
    return base


def select_preset(
    task: str,
    candidates: list[dict[str, Any]],
    stats: dict[str, dict[str, Any]] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Apply a named task preset (coding/research/writing/learning)."""
    preset = TASK_PRESETS.get(task)
    if preset is None:
        raise ValueError(f"Unknown preset task: {task!r} (expected one of {sorted(TASK_PRESETS)})")
    decision = select_model(
        candidates,
        stats,
        required_capabilities=preset["needs"],
        prefer=preset["prefer"],
        **kwargs,
    )
    decision.update({
        "task": task,
        "preset_label": preset["label"],
        "preset_blurb": preset["blurb"],
    })
    return decision
