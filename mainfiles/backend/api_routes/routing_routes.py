"""
api_routes/routing_routes.py — backend routing rule evaluation (Phase 7)
+ latency/cost-aware selection and task presets (SG-0715/0716, D-EVAL-5–8).

Routing rules are stored in user settings (routingRules as JSON).
This endpoint evaluates them server-side so every client and automation
uses the same logic.

Selection (``POST /routing/select``) is a pure ranking over a candidate
catalog (supplied by the caller, or the live model catalog when omitted)
using recorded per-model latency/cost and an optional per-run cost cap.
The cap governs selection only (D-EVAL-6); enforcement on sends is
the account budget (``backend/budgets.py``, P7-3).
"""
from __future__ import annotations

import json

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..analytics.stats import get_model_performance
from ..auth import get_current_user
from ..database import get_db
from ..model_routing import (
    TASK_PRESETS,
    RoutingCandidateIn,
    RoutingSelectIn,
    select_routing_model,
)
from .common import router


class RoutingEvaluateIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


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
        except (ValueError, TypeError, AttributeError, RecursionError):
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

    Thin handler: the decision lives in ``backend.model_routing``
    (``select_routing_model``), shared with ``POST /runs/estimate``.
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
    try:
        return await select_routing_model(payload, db, user)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class FallbackChainIn(BaseModel):
    model_id: str = Field(min_length=1, max_length=200)
    candidates: list[RoutingCandidateIn] | None = None


@router.get("/routing/health")
async def routing_health(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Live provider health as the router sees it (P3-26, P7-5).

    Per-provider circuit + quota state from the fallback chain, plus
    the providers currently usable for routing — scoped to the
    caller: a 429 benches one connection for one account, so
    ``cooled_down_providers`` and ``connections`` here are THIS
    account's pool (per-key state, model lockouts, env connection),
    never another account's. This is the routing decision surface;
    the breaker/quota bookkeeping underneath is GET /providers/status.
    """
    from ..provider_keys import (
        key_entry_out,
        list_model_lockouts,
        list_provider_key_rows,
        lockout_out,
        primary_order,
    )
    from ..providers.fallback_chain import STRATEGIES, choose_provider, get_fallback_chain
    from ..providers.key_resolver import get_static_env_key

    chain = get_fallback_chain()
    states = chain.get_states(user_id=user.id)
    usable: list[str] = []
    for provider_id in chain.provider_order:
        chosen, _reasons = choose_provider(
            [provider_id], "priority", states)
        if chosen is not None:
            usable.append(provider_id)

    rows = await list_provider_key_rows(db, user.id)
    lockouts = await list_model_lockouts(db, user.id)
    lockouts_by_key: dict[str, list] = {}
    for lock in lockouts:
        if lock.provider_key_id:
            lockouts_by_key.setdefault(lock.provider_key_id, []).append(lock)
    pools: dict[str, list] = {}
    for row in rows:
        if row.user_id == user.id:
            pools.setdefault(row.provider_id, []).append(row)
    connections: dict[str, dict] = {}
    for provider_id in sorted(set(pools) | set(chain.provider_order)):
        entries = [key_entry_out(row, lockouts_by_key.get(row.id, []))
                   for row in primary_order(pools.get(provider_id, []))]
        env_state = None
        if get_static_env_key(provider_id):
            blocked = chain.connection_state(user.id, provider_id, "env")
            env_state = {"connection_id": "env", "source": "env",
                         "state": (blocked or {}).get("state", "healthy"),
                         **({k: v for k, v in (blocked or {}).items()
                             if k != "state"})}
        if entries or env_state:
            connections[provider_id] = {
                "keys": entries,
                "env": env_state,
                "healthy_keys": sum(
                    1 for e in entries if e["state"] == "healthy"),
            }
    from ..auto_routing import AUTO_MODELS, COMBO_STRATEGIES
    from ..providers.quota_telemetry import quota_by_provider

    return {
        "providers": states,
        "provider_order": chain.provider_order,
        "usable_providers": usable,
        "cooled_down_providers": sorted(chain.cooled_down_providers(user.id)),
        "strategies": list(STRATEGIES),
        # P7-6: combo strategies, auto variants, and the live
        # provider-reported quota the router ranks on.
        "combo_strategies": COMBO_STRATEGIES,
        "auto_models": [
            {"id": model_id, "label": spec["label"], "blurb": spec["blurb"]}
            for model_id, spec in AUTO_MODELS.items()
        ],
        "quota": quota_by_provider(user.id, chain.provider_order),
        "connections": connections,
        "model_lockouts": [lockout_out(lock) for lock in lockouts],
        "scoped_connection_state": chain.connection_states(user.id),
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
        cooled_down_providers=chain.cooled_down_providers(user.id),
    )
    return {
        "model_id": payload.model_id,
        "chain": resolved,
        "combo": matching_combo["name"] if matching_combo else None,
        "combo_strategy": matching_combo.get("strategy") if matching_combo else None,
        "cooled_down_providers": sorted(chain.cooled_down_providers(user.id)),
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


class RoutingAutoIn(BaseModel):
    """Dry-run one auto/combo/alias resolution (P7-6) — no provider call."""

    model_id: str = Field(min_length=1, max_length=200)
    routing_mode: str | None = Field(default=None, max_length=20)


@router.post("/routing/auto")
async def routing_auto(
    payload: RoutingAutoIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Preview what an auto/combo/alias model would pick right now,
    and why — the same decision record a chat turn renders. A
    refusal (thrifty with no free model, missing combo) is a 422
    with the honest reason; a non-virtual model is a 422 too."""
    from ..auto_routing import (
        VirtualModelError,
        decision_out,
        resolve_virtual_model,
    )

    try:
        resolved = await resolve_virtual_model(
            payload.model_id, db, user_id=user.id,
            routing_mode=payload.routing_mode)
    except VirtualModelError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if resolved is None:
        raise HTTPException(
            status_code=422,
            detail=f"{payload.model_id!r} is not an auto, combo or alias model.")
    return decision_out(resolved)


@router.get("/routing/quota")
async def routing_quota(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Live provider-reported quota per linked provider (P7-6).

    Known only where the provider reported it (rate-limit headers
    from a real response, or the OpenRouter key endpoint after a
    refresh); everything else is honestly ``known: false``."""
    from .. import llm
    from ..providers.quota_telemetry import (
        QUOTA_ENDPOINT_PROVIDERS,
        snapshot_out,
    )

    status = await llm.list_provider_status(db, user_id=user.id)
    provider_ids = [row["id"] for row in status if isinstance(row, dict) and row.get("id")]
    # Keyed-but-currently-unreachable providers still belong on the
    # quota card (honest unknown), not silently absent.
    try:
        for pid in await llm.get_db_keys(db, user_id=user.id):
            if pid not in provider_ids:
                provider_ids.append(pid)
    except Exception:  # noqa: BLE001 — status list alone still answers
        pass
    return {
        "providers": [
            {**snapshot_out(user.id, pid),
             "quota_endpoint": pid in QUOTA_ENDPOINT_PROVIDERS}
            for pid in provider_ids
        ],
        "note": ("Quota is shown only where the provider itself reported "
                 "it. Unknown means the provider has not reported quota "
                 "to Sangam yet — it is never estimated."),
    }


@router.post("/routing/quota/refresh")
async def routing_quota_refresh(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Refresh quota from providers that publish a per-key quota
    endpoint (OpenRouter today). Other providers keep learning from
    response headers; the response says so per provider."""
    from .. import llm
    from ..providers.quota_telemetry import refresh_provider_quota

    status = await llm.list_provider_status(db, user_id=user.id)
    results = []
    for row in status:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        pid = row["id"]
        api_key = await llm.resolve_api_key(pid, db, user_id=user.id)
        results.append(await refresh_provider_quota(user.id, pid, api_key))
    return {"providers": results}
