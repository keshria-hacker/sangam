"""
api_routes/routing_routes.py — backend routing rule evaluation (Phase 7)
+ latency/cost-aware selection and task presets (SG-0715/0716, D-EVAL-5–8).

Routing rules are stored in user settings (routingRules as JSON).
This endpoint evaluates them server-side so every client and automation
uses the same logic.

Selection (``POST /routing/select``) is a pure ranking over a candidate
catalog (supplied by the caller, or the live model catalog when omitted)
using recorded per-model latency/cost and an optional per-run cost cap.
The cap governs selection only — there is no server-side enforcement
point on chat sends (D-EVAL-6).
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..analytics.stats import get_model_performance
from ..auth import get_current_user
from ..database import get_db
from ..model_routing import TASK_PRESETS, select_model, select_preset
from .common import router


class RoutingEvaluateIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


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


class MultimodalPartIn(BaseModel):
    kind: str = Field(min_length=1, max_length=20)


class RoutingMultimodalIn(BaseModel):
    model_id: str = Field(min_length=1, max_length=200)
    parts: list[MultimodalPartIn] = Field(min_length=1, max_length=20)
    candidates: list[RoutingCandidateIn] | None = None


def evaluate_routing_rules(message: str, rules: object) -> str | None:
    """Evaluate routing rules against a message. Returns model_id or None."""
    if not isinstance(rules, list):
        return None
    lower = message.lower()
    for r in rules:
        if not isinstance(r, dict) or not r.get("enabled", True):
            continue
        model_id = r.get("model_id")
        source = r.get("keywords")
        if not isinstance(source, str) or not isinstance(model_id, str) or not model_id.strip():
            continue
        keywords = [
            k.strip().lower()
            for k in source.split(",")
            if k.strip()
        ]
        if any(k in lower for k in keywords):
            return model_id
    return None


@router.post("/routing/evaluate")
async def evaluate_routing(
    payload: RoutingEvaluateIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Evaluate the user's routing rules against a message.

    Returns {"model_id": ...} if a rule matches, {"model_id": None} otherwise.
    """
    from ..models import UserPreference

    from sqlalchemy import select
    result = await db.execute(
        select(UserPreference).where(UserPreference.user_id == user.id)
    )
    pref = result.scalar_one_or_none()

    rules = []
    if pref and pref.settings_json:
        try:
            settings = json.loads(pref.settings_json)
            rules_raw = settings.get("routingRules", "[]")
            rules = json.loads(rules_raw) if isinstance(rules_raw, str) else rules_raw
        except (ValueError, TypeError, AttributeError):
            rules = []

    model_id = evaluate_routing_rules(payload.message, rules)
    return {"model_id": model_id, "matched": model_id is not None}


@router.get("/routing/presets")
async def routing_presets(user=Depends(get_current_user)):
    """The named task presets (SG-0716): capability needs + preference."""
    return {
        "presets": [
            {"task": task, "label": preset["label"], "needs": preset["needs"],
             "prefer": preset["prefer"], "blurb": preset["blurb"]}
            for task, preset in TASK_PRESETS.items()
        ]
    }


@router.get("/routing/performance")
async def routing_performance(
    days: int = 14,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Recorded per-model latency/cost from the user's own runs (SG-0715)."""
    days = min(max(days, 1), 90)
    return await get_model_performance(db, user.id, days=days)


@router.post("/routing/select")
async def routing_select(
    payload: RoutingSelectIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Select one model by capability, recorded latency, and cost cap.

    ``candidates`` may be supplied (tests / callers with a catalog in
    hand); when omitted, the live model catalog is used. ``task`` applies
    a named preset (coding/research/writing/learning/vision/multimodal).
    ``required_capabilities`` (D-VIS-8) names ModelCapabilities flags the
    model should have; they are unioned with the preset's needs when a
    task is also given, and validated against the known flag names (422
    on an unknown flag). ``max_cost_usd`` is the caller's configured
    per-run cap (0/None = no limit); models whose estimated cost exceeds
    it are excluded, and the selection refuses when none remain.
    """
    from .. import llm
    from ..vision.multimodal import KNOWN_CAPABILITY_FLAGS

    if payload.task is not None and payload.task not in TASK_PRESETS:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail=f"Unknown preset task: {payload.task!r} (expected one of {sorted(TASK_PRESETS)})",
        )
    required = list(payload.required_capabilities or [])
    unknown = [flag for flag in required if flag not in KNOWN_CAPABILITY_FLAGS]
    if unknown:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail=f"Unknown capability flag(s): {unknown} "
                   f"(expected one of {sorted(KNOWN_CAPABILITY_FLAGS)})",
        )
    if payload.candidates is not None:
        candidates = [c.model_dump() for c in payload.candidates]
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
    kwargs: dict[str, Any] = {
        "max_cost_usd": payload.max_cost_usd,
        "est_input_tokens": payload.est_input_tokens,
        "est_output_tokens": payload.est_output_tokens,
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


async def _blind_preferences_summary(db: AsyncSession, user_id: str) -> dict:
    """The caller's blind-pick signal, for the router (P3-35, D-P335-8).

    Informational only — selection never reads it, so a blind vote
    cannot silently change which model a run picks. Defensive: a
    database from before the blind_preferences migration has no
    table, and that must not break routing; the lookup then reports
    zero votes instead of failing the selection.
    """
    try:
        from ..models import BlindPreference

        rows = (await db.execute(
            select(BlindPreference).where(BlindPreference.user_id == user_id)
        )).scalars().all()
    except Exception:  # noqa: BLE001 — pre-migration DB: no table yet
        return {"top_model": None, "wins": 0, "losses": 0, "total_blind_votes": 0}
    wins: dict[str, int] = {}
    losses: dict[str, int] = {}
    for row in rows:
        wins[row.winner_model] = wins.get(row.winner_model, 0) + 1
        losses[row.loser_model] = losses.get(row.loser_model, 0) + 1
    if not wins:
        return {"top_model": None, "wins": 0, "losses": 0, "total_blind_votes": 0}
    top = max(sorted(wins), key=lambda m: (wins[m], -losses.get(m, 0)))
    return {"top_model": top, "wins": wins[top], "losses": losses.get(top, 0),
            "total_blind_votes": len(rows)}


class FallbackChainIn(BaseModel):
    model_id: str = Field(min_length=1, max_length=200)
    candidates: list[RoutingCandidateIn] | None = None


@router.get("/routing/health")
async def routing_health(user=Depends(get_current_user)):
    """Live provider health as the router sees it (P3-26).

    Per-provider circuit + quota state from the fallback chain,
    including live quota-exhaustion cooldowns (a 429 cools a provider
    down until its Retry-After elapses), plus the providers currently
    usable for routing. This is the routing decision surface; the
    breaker/quota bookkeeping underneath is GET /providers/status.
    """
    from ..providers.fallback_chain import STRATEGIES, choose_provider, get_fallback_chain

    chain = get_fallback_chain()
    states = chain.get_states()
    usable: list[str] = []
    for provider_id in chain.provider_order:
        chosen, _reasons = choose_provider(
            [provider_id], "priority", states)
        if chosen is not None:
            usable.append(provider_id)
    return {
        "providers": states,
        "provider_order": chain.provider_order,
        "usable_providers": usable,
        "cooled_down_providers": sorted(chain.cooled_down_providers()),
        "strategies": list(STRATEGIES),
    }


@router.post("/routing/fallback-chain")
async def routing_fallback_chain(
    payload: FallbackChainIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Dry-run the fallback chain for one model (P3-26) — no provider calls.

    Returns the ordered models a failed request would fall back
    through: the user's combo steps first (the combo whose first step
    is this model), then same-model cross-provider matches from the
    live catalog (or the supplied ``candidates``). Cooled-down
    providers are skipped; the chain is capped at 4 fallbacks.
    """
    from .. import llm
    from ..quota_routing import (
        MAX_FALLBACK_ATTEMPTS,
        load_user_combos,
        resolve_fallback_chain,
    )
    from ..providers.fallback_chain import get_fallback_chain

    chain = get_fallback_chain()
    combos = await load_user_combos(db, user.id)
    matching_combo = next(
        (c for c in combos if c["steps"][0] == payload.model_id), None)
    if payload.candidates is not None:
        available = [
            {"id": c.id, "litellm_id": c.litellm_id, "provider_id": c.provider}
            for c in payload.candidates
        ]
    else:
        models = await llm.list_models(db, user_id=user.id)
        available = [
            {"id": m.id, "litellm_id": getattr(m, "litellm_id", None),
             "provider_id": getattr(m, "provider_id", getattr(m, "provider", None))}
            for m in models
        ]
    resolved = resolve_fallback_chain(
        payload.model_id, combos, available,
        provider_order=chain.provider_order,
        cooled_down_providers=chain.cooled_down_providers(),
    )
    return {
        "model_id": payload.model_id,
        "chain": resolved,
        "combo": matching_combo["name"] if matching_combo else None,
        "cooled_down_providers": sorted(chain.cooled_down_providers()),
        "max_fallbacks": MAX_FALLBACK_ATTEMPTS,
        "note": ("No fallback available: no combo starts with this model "
                 "and no other provider offers the same model.")
        if not resolved else None,
    }


@router.post("/routing/multimodal")
async def routing_multimodal(
    payload: RoutingMultimodalIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Pre-flight check for a multimodal message against one model's
    recorded capabilities (D-VIS-5).

    ``parts`` are ``{kind}`` entries (``text`` / ``image`` / ``audio`` /
    ``video``). ``candidates`` may be supplied (a catalog in hand, as
    with ``POST /routing/select``); when omitted, the live model catalog
    is used. Returns per-part support, whether the message is routable
    to this model at all, and the missing capability flags. Video has
    no model capability flag: it is always reported unsupported, with
    the reason naming the local frame-analysis path instead.
    """
    from .. import llm
    from ..vision.multimodal import validate_parts

    if payload.candidates is not None:
        candidates = [c.model_dump() for c in payload.candidates]
    else:
        models = await llm.list_models(db, user_id=user.id)
        candidates = []
        for model in models:
            caps = getattr(model, "capabilities", None)
            candidates.append({
                "id": model.id,
                "capabilities": caps.model_dump() if caps is not None and hasattr(caps, "model_dump") else None,
            })
    match = next((c for c in candidates if c.get("id") == payload.model_id), None)
    if match is None:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail=f"Unknown model: {payload.model_id!r} (not in the supplied/live catalog)",
        )
    checked = validate_parts([p.model_dump() for p in payload.parts],
                             match.get("capabilities"))
    return {"model_id": payload.model_id, **checked}
