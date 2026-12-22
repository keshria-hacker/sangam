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

The cost cap governs selection/recommendation only (D-EVAL-6).
Enforcement on actual sends is the account budget in
``backend/budgets.py`` (P7-3), which pre-flights both llm.py entry
points; this module still only ranks.

``select_routing_model`` (P4-B2, P2-12) is the one non-pure entry
point: it resolves the candidate catalog and recorded performance
for a caller, then delegates to the pure ``select_model`` /
``select_preset`` ranking. It lived in ``api_routes.routing_routes``
and was imported by ``api_routes.runs_routes`` (a cross-route
import); both route modules now call it here. Validation failures
raise ``ValueError``; the route handlers translate those to 422.
"""
from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import Float, case, cast, func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from .analytics.stats import get_model_performance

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
            prices = float(in_price), float(out_price)
        except (TypeError, ValueError):
            return None, None
        # FIX7-CHAT: NaN/inf/negative prices are unknown, not free —
        # NaN slipped past the cost cap and the sort.
        if not all(math.isfinite(p) and p >= 0 for p in prices):
            return None, None
        return prices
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
    if not (math.isfinite(in_price) and math.isfinite(out_price)) \
            or in_price < 0 or out_price < 0:
        return None
    return round(in_price * input_tokens + out_price * output_tokens, 10)


def _capability_matches(candidate: dict[str, Any], required: tuple[str, ...] | list[str]) -> int:
    caps = _capabilities(candidate)
    return sum(1 for flag in required if caps.get(flag) is True)


# P3-76 (D-P3-76-2) blind-routing policy: global signal (votes carry
# no task), 30-day half-life decay applied by the caller when building
# weighted wins/losses, shrinkage prior of 2 pseudo-votes at 0.5, and a
# bounded weight — the prefer metric moves by at most 15%.
BLIND_MAX_ADJUSTMENT = 0.15
BLIND_PRIOR_VOTES = 2.0
BLIND_HALF_LIFE_DAYS = 30.0


def blind_adjustment(weighted_wins: float, weighted_losses: float) -> float:
    """Signed adjustment in [-0.15, +0.15]: positive for a proven blind
    winner. Shrinkage keeps one lucky vote from moving routing."""
    total = weighted_wins + weighted_losses
    if total <= 0:
        return 0.0
    win_rate = (weighted_wins + BLIND_PRIOR_VOTES * 0.5) / (total + BLIND_PRIOR_VOTES)
    return round(BLIND_MAX_ADJUSTMENT * (2 * win_rate - 1), 6)


def select_model(
    candidates: list[dict[str, Any]],
    stats: dict[str, dict[str, Any]] | None = None,
    *,
    max_cost_usd: float | None = None,
    required_capabilities: tuple[str, ...] | list[str] = (),
    prefer: str = "latency",
    est_input_tokens: int = DEFAULT_EST_INPUT_TOKENS,
    est_output_tokens: int = DEFAULT_EST_OUTPUT_TOKENS,
    blind_preferences: dict[str, dict[str, Any]] | None = None,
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
        # FIX7-CHAT: impossible latency (NaN/inf/negative/bool) is
        # unknown — NaN sorted as the fastest model alive.
        latency = float(latency) if isinstance(latency, (int, float)) \
            and not isinstance(latency, bool) \
            and math.isfinite(latency) and latency >= 0 else None
        blind = (blind_preferences or {}).get(model_id) or {}

        def _weight(value):
            try:
                number = float(value or 0)
            except (TypeError, ValueError):
                return 0.0
            return number if math.isfinite(number) and number > 0 else 0.0

        bw = _weight(blind.get("weighted_wins"))
        bl = _weight(blind.get("weighted_losses"))
        adjustment = blind_adjustment(bw, bl)
        scored.append({
            "model": model_id,
            "estimated_cost_usd": est_cost,
            "avg_duration_ms": latency,
            "runs": stat.get("runs", 0) if isinstance(stat.get("runs"), int) else 0,
            "capability_matches": _capability_matches(candidate, required),
            "context_window": (
                ctx if isinstance(ctx := _candidate_field(candidate, "context_window"), int)
                and not isinstance(ctx, bool) and ctx > 0 else None),
            # P3-76: auditable blind signal actually used in ranking.
            "blind_win_rate": (
                round((bw + BLIND_PRIOR_VOTES * 0.5) / (bw + bl + BLIND_PRIOR_VOTES), 4)
                if bw + bl > 0 else None),
            "blind_votes": int(_weight(blind.get("votes"))),
            "blind_adjustment": adjustment,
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
        # P3-76: blind adjustment discounts latency/cost (a proven
        # winner looks up to 15% better) and boosts context; unknown
        # metrics stay unknown — blind votes never invent a number.
        adj = row.get("blind_adjustment") or 0.0
        if prefer == "latency":
            latency = row["avg_duration_ms"]
            return (latency is None,
                    latency * (1 - adj) if latency is not None else 0)
        if prefer == "cost":
            cost = row["estimated_cost_usd"]
            return (cost is None, cost * (1 - adj) if cost is not None else 0)
        context = row["context_window"]
        context = context if isinstance(context, int) \
            and not isinstance(context, bool) and context > 0 else 0
        return (-(context * (1 + adj)),)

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
        ) + (
            f" Blind preference applied ({best['blind_votes']} vote(s), "
            f"win rate {best['blind_win_rate']}, adjustment "
            f"{best['blind_adjustment']:+.1%})."
            if best.get("blind_votes") and best.get("blind_adjustment")
            else ""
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


# ---------------------------------------------------------------------------
# Routing selection service (P4-B2, P2-12): request shapes + the
# ``POST /routing/select`` decision, moved from api_routes/routing_routes.
# ---------------------------------------------------------------------------

class RoutingCandidateIn(BaseModel):
    id: str = Field(min_length=1)
    name: str | None = None
    provider: str | None = None
    litellm_id: str | None = None
    context_window: int | None = Field(default=None, ge=0)
    input_price_per_token_usd: float | None = Field(default=None, ge=0)
    output_price_per_token_usd: float | None = Field(default=None, ge=0)
    capabilities: dict[str, Any] | None = None


class RoutingSelectIn(BaseModel):
    task: str | None = Field(default=None, min_length=1)
    candidates: list[RoutingCandidateIn] | None = None
    max_cost_usd: float | None = Field(default=None, ge=0)
    est_input_tokens: int = Field(default=1000, ge=0, le=1_000_000)
    est_output_tokens: int = Field(default=500, ge=0, le=1_000_000)
    days: int = Field(default=14, ge=1, le=90)
    # Vision batch (D-VIS-8): capability-aware routing. Required flags
    # are validated against the ModelCapabilities flag names (422 on an
    # unknown flag) and unioned with the preset's needs when a task is
    # also given. The soft-score rule (D-EVAL-7) still applies: a model
    # missing a need is ranked down, never hard-filtered.
    required_capabilities: list[str] | None = None


async def select_routing_model(payload: "RoutingSelectIn", db: AsyncSession, user) -> dict:
    """Select one model by capability, recorded latency, and cost cap.

    ``candidates`` may be supplied (tests / callers with a catalog in
    hand); when omitted, the live model catalog is used. ``task`` applies
    a named preset (coding/research/writing/learning/vision/multimodal).
    ``required_capabilities`` (D-VIS-8) names ModelCapabilities flags the
    model should have; they are unioned with the preset's needs when a
    task is also given, and validated against the known flag names.
    ``max_cost_usd`` is the caller's configured per-run cap (0/None = no
    limit); models whose estimated cost exceeds it are excluded, and the
    selection refuses when none remain.

    Raises ``ValueError`` for an unknown task or capability flag — the
    route handlers translate it to HTTP 422.
    """
    from . import llm
    from .vision.multimodal import KNOWN_CAPABILITY_FLAGS

    if payload.task is not None and payload.task not in TASK_PRESETS:
        raise ValueError(
            f"Unknown preset task: {payload.task!r} (expected one of {sorted(TASK_PRESETS)})"
        )
    required = list(payload.required_capabilities or [])
    unknown = [flag for flag in required if flag not in KNOWN_CAPABILITY_FLAGS]
    if unknown:
        raise ValueError(
            f"Unknown capability flag(s): {unknown} "
            f"(expected one of {sorted(KNOWN_CAPABILITY_FLAGS)})"
        )
    if payload.candidates is not None:
        # P7-6: virtual auto/combo/alias entries are selectors, not
        # candidates — recommending "auto" to the auto scorer is a loop.
        candidates = [c.model_dump() for c in payload.candidates
                      if c.provider not in ("auto", "combo", "alias")]
    else:
        models = await llm.list_models(db, user_id=user.id)
        candidates = []
        for model in models:
            caps = getattr(model, "capabilities", None)
            candidates.append({
                "id": model.id,
                "name": getattr(model, "name", None),
                "provider": getattr(model, "provider", None),
                "litellm_id": getattr(model, "litellm_id", None) or model.id,
                "context_window": getattr(model, "context_window", None),
                "input_price_per_token_usd": getattr(model, "input_price_per_token_usd", None),
                "output_price_per_token_usd": getattr(model, "output_price_per_token_usd", None),
                "capabilities": caps.model_dump() if caps is not None and hasattr(caps, "model_dump") else None,
            })
    performance = await get_model_performance(db, user.id, days=payload.days)
    stats = {
        row["model"]: {
            "avg_duration_ms": row["avg_duration_ms"],
            "avg_cost_usd": row["avg_cost_usd"],
            "runs": row["runs"],
        }
        for row in performance["models"]
    }
    blind_prefs = await _blind_preferences_weighted(db, user.id)
    kwargs: dict[str, Any] = {
        "max_cost_usd": payload.max_cost_usd,
        "est_input_tokens": payload.est_input_tokens,
        "est_output_tokens": payload.est_output_tokens,
        "blind_preferences": blind_prefs,
    }
    if payload.task is not None:
        if required:
            # Union with the preset's needs (select_preset cannot take
            # a second required_capabilities, so select_model is called
            # directly with the union + the preset's preference).
            preset = TASK_PRESETS[payload.task]
            needs = list(dict.fromkeys([*preset["needs"], *required]))
            decision = select_model(
                candidates, stats, required_capabilities=needs,
                prefer=preset["prefer"], **kwargs)
            decision.update({
                "task": payload.task,
                "preset_label": preset["label"],
                "preset_blurb": preset["blurb"],
            })
        else:
            decision = select_preset(payload.task, candidates, stats, **kwargs)
    else:
        decision = select_model(candidates, stats,
                                required_capabilities=required, **kwargs)
    decision["performance_days"] = payload.days
    decision["blind_preferences"] = await _blind_preferences_summary(db, user.id)
    return decision


async def _blind_preferences_weighted(db: AsyncSession, user_id: str) -> dict:
    """Decayed blind win/loss weights per model (P3-76, D-P3-76-2).

    30-day half-life: a vote today weighs 1, a month ago 0.5. Global
    signal — votes carry no task field. Defensive like the summary:
    a pre-migration database yields no signal, never a failure.

    FIX22-SPEED: the decay sums aggregate in SQL over winner/loser
    only — the old shape hydrated every vote whole (prompt +
    models_compared included) and decayed it in Python on every
    routing selection. A NULL/unparseable created_at weighs 1
    (age 0), a future vote likewise, exactly as the Python fold.
    """
    try:
        from .models import BlindPreference  # noqa: PLC0415 — lazy: keeps routing importable without the ORM

        now = datetime.now(UTC).replace(tzinfo=None)
        age_days = func.coalesce(
            func.julianday(now) - func.julianday(
                BlindPreference.created_at), 0.0)
        weight = func.power(
            0.5, case((age_days > 0, age_days), else_=0.0)
            / BLIND_HALF_LIFE_DAYS)
        wins = select(
            BlindPreference.winner_model.label("model"),
            func.sum(weight).label("weighted_wins"),
            cast(literal(0.0), Float).label("weighted_losses"),
            func.count().label("votes"),
        ).where(BlindPreference.user_id == user_id).group_by(
            BlindPreference.winner_model)
        losses = select(
            BlindPreference.loser_model.label("model"),
            cast(literal(0.0), Float).label("weighted_wins"),
            func.sum(weight).label("weighted_losses"),
            func.count().label("votes"),
        ).where(BlindPreference.user_id == user_id).group_by(
            BlindPreference.loser_model)
        combined = union_all(wins, losses).subquery()
        rows = (await db.execute(
            select(combined.c.model,
                   func.sum(combined.c.weighted_wins),
                   func.sum(combined.c.weighted_losses),
                   func.sum(combined.c.votes))
            .group_by(combined.c.model))).all()
    except Exception:  # noqa: BLE001 — pre-migration DB: no table yet
        return {}
    return {
        model: {"weighted_wins": float(w or 0.0),
                "weighted_losses": float(losses_sum or 0.0),
                "votes": int(v or 0)}
        for model, w, losses_sum, v in rows
    }


async def _blind_preferences_summary(db: AsyncSession, user_id: str) -> dict:
    """The caller's blind-pick signal, for the router (P3-35, D-P335-8).

    P3-76: selection now reads the decayed signal (bounded 15%,
    D-P3-76-2); this summary stays the human-readable top model.
    Defensive: a database from before the blind_preferences migration
    has no table, and that must not break routing.

    FIX22-SPEED: two grouped counts instead of hydrating every
    vote whole to tally winners/losers in Python.
    """
    try:
        from .models import BlindPreference  # noqa: PLC0415 — lazy: keeps routing importable without the ORM

        win_rows = (await db.execute(
            select(BlindPreference.winner_model, func.count())
            .where(BlindPreference.user_id == user_id)
            .group_by(BlindPreference.winner_model))).all()
        loss_rows = (await db.execute(
            select(BlindPreference.loser_model, func.count())
            .where(BlindPreference.user_id == user_id)
            .group_by(BlindPreference.loser_model))).all()
    except Exception:  # noqa: BLE001 — pre-migration DB: no table yet
        return {"top_model": None, "wins": 0, "losses": 0, "total_blind_votes": 0}
    wins = {model: int(count) for model, count in win_rows}
    losses = {model: int(count) for model, count in loss_rows}
    if not wins:
        return {"top_model": None, "wins": 0, "losses": 0, "total_blind_votes": 0}
    top = max(sorted(wins), key=lambda m: (wins[m], -losses.get(m, 0)))
    return {"top_model": top, "wins": wins[top], "losses": losses.get(top, 0),
            "total_blind_votes": sum(wins.values())}
