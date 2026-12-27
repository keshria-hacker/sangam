"""quota_routing.py — quota-aware provider routing + auto-fallback chains (P3-26).

Idea-level adaptation of OmniRoute (#12, ADAPT P1): quota-aware routing,
automatic fallback and per-provider usage accounting — reimplemented
natively on Sangam's own provider layer. The token-compression pipeline
is explicitly NOT adopted (unverified savings claim, quality risk).

What this module owns (pure, no provider calls):

- :func:`resolve_fallback_chain` — the ordered fallback chain for one
  requested model: explicit user combos first (the combo whose first
  step is the requested model), then implicit same-model cross-provider
  matches (same normalized litellm id on another provider, in the
  global provider priority order). Cooled-down (quota-exhausted)
  providers are skipped. Resolution is lazy — the caller builds the
  chain only after the first failure, never on the happy path.
- :func:`is_fallback_eligible` — which provider errors may move to the
  next provider: retryable per ``normalize_error`` (429 / 5xx / timeout)
  or quota-exceeded. Auth, 404, content-filter and context-length
  errors never fall back (D-P326-2).
- :func:`quota_cooldown_seconds` — Retry-After when present (clamped
  1–900 s), else the 60 s default.
- :func:`load_user_combos` — the user's ``modelCombos`` setting.

The live quota-exhaustion state itself lives on the FallbackChain
singleton (``providers.fallback_chain``), next to the circuit breakers
— in-process and global, not per-account (D-P326-6). The durable,
per-account usage ledger is the MESSAGE_SENT aggregation in
``analytics.stats.get_chat_usage`` (D-P326-8).
"""
from __future__ import annotations

import json
import math
import re
from typing import Any

from .models import UserPreference

#: Hard bound on fallback attempts per request (D-P326-4): the requested
#: model plus at most this many fallbacks — never infinite.
MAX_FALLBACK_ATTEMPTS = 4

#: Default quota-exhaustion cooldown when the provider gives no
#: Retry-After (D-P326-6).
DEFAULT_QUOTA_COOLDOWN_SECONDS = 60.0

#: Retry-After clamp (D-P326-6): a provider asking for a day-long wait
#: still cools for at most 15 minutes; below 1 s is meaningless.
MIN_QUOTA_COOLDOWN_SECONDS = 1.0
MAX_QUOTA_COOLDOWN_SECONDS = 900.0

#: Provider prefixes stripped (longest first) when normalizing a litellm
#: id for same-model matching. A bare ``gpt-4o-mini`` and
#: ``openai/gpt-4o-mini`` (or ``openrouter/openai/gpt-4o-mini``) are the
#: same model; ``llama-3.3-70b-versatile`` and
#: ``llama-3.3-70b-instruct-turbo`` are not (D-P326-7).
_PROVIDER_PREFIXES = tuple(sorted((
    "meta-llama", "openrouter", "openai", "anthropic", "google",
    "gemini", "groq", "together", "deepseek", "mistral", "nvidia",
    "ollama", "gateway", "mock", "meta", "microsoft", "xai", "cohere",
    "perplexity",
), key=len, reverse=True))

_NON_ALNUM = re.compile(r"[^a-z0-9]")


def normalize_litellm_id(litellm_id: str | None) -> str:
    """Normalize a litellm model id for same-model matching.

    Provider prefixes are stripped repeatedly, then the remainder is
    lowercased with non-alphanumerics dropped. Returns "" for a
    missing/blank id (never matches anything).
    """
    if not isinstance(litellm_id, str):
        return ""
    rest = litellm_id.strip().lower()
    changed = True
    while changed:
        changed = False
        for prefix in _PROVIDER_PREFIXES:
            if rest.startswith(prefix + "/"):
                rest = rest[len(prefix) + 1:]
                changed = True
                break
    return _NON_ALNUM.sub("", rest)


def split_model_id(model_id: str) -> tuple[str | None, str]:
    """Split a Sangam model id into (provider, litellm_id).

    ``provider::litellm_id`` is the canonical form; the legacy
    ``ollama:<model>`` form maps to provider ``ollama``; anything else
    has no known provider.
    """
    if not isinstance(model_id, str):
        return None, ""
    model_id = model_id.strip()
    if "::" in model_id:
        provider, litellm_id = model_id.split("::", 1)
        return (provider or None), litellm_id
    if model_id.startswith("ollama:"):
        return "ollama", model_id.split(":", 1)[1]
    return None, model_id


def _model_field(model: Any, field: str) -> Any:
    if isinstance(model, dict):
        return model.get(field)
    return getattr(model, field, None)


def _provider_of(model_id: str, models: list[Any] | None = None) -> str | None:
    provider, _ = split_model_id(model_id)
    if provider:
        return provider
    for model in models or []:
        if _model_field(model, "id") == model_id:
            return _model_field(model, "provider_id") or _model_field(model, "provider")
    return None


def _litellm_of(model_id: str, models: list[Any] | None = None) -> str:
    _, litellm_id = split_model_id(model_id)
    for model in models or []:
        if _model_field(model, "id") == model_id:
            return str(_model_field(model, "litellm_id") or litellm_id)
    return litellm_id


def resolve_fallback_chain(  # noqa: PLR0913 — one call: requested + combos + catalog + order + cooled-down + cap
    requested_model_id: str,
    combos: list[dict[str, Any]] | None = None,
    available_models: list[Any] | None = None,
    *,
    provider_order: list[str] | None = None,
    cooled_down_providers: frozenset[str] | set[str] | None = None,
    max_fallbacks: int = MAX_FALLBACK_ATTEMPTS,
) -> list[str]:
    """Ordered fallback chain for ``requested_model_id`` (excluding it).

    Explicit combos first: the first combo whose steps start with the
    requested model contributes its remaining steps in order, exactly
    as the user wrote them. Then the implicit chain: available models
    whose normalized litellm id equals the requested model's, on
    another provider, ordered by ``provider_order`` (unknown providers
    last, model id as tiebreak). Cooled-down providers are
    deprioritized — never skipped (D-P326-13): the provider that just
    rate-limited is always cooled by the time the chain is built, so
    skipping it would make same-provider fallback (including explicit
    combos) impossible; the cooldown still bites on fresh strategy
    choices and in health reporting. The result is de-duplicated and
    capped at ``max_fallbacks``. No provider is ever called here.
    """
    cooled = set(cooled_down_providers or ())
    chain: list[str] = []
    seen: set[str] = set()

    def _add(model_id: Any) -> None:
        if not isinstance(model_id, str) or not model_id.strip():
            return
        model_id = model_id.strip()
        if model_id == requested_model_id or model_id in seen:
            return
        seen.add(model_id)
        chain.append(model_id)

    for combo in combos or []:
        if not isinstance(combo, dict):
            continue
        steps = combo.get("steps")
        if not isinstance(steps, list) or not steps:
            continue
        if steps[0] != requested_model_id:
            continue
        for step in steps[1:]:
            _add(step)
        break  # only the first matching combo applies

    requested_norm = normalize_litellm_id(
        _litellm_of(requested_model_id, available_models))
    if requested_norm:
        order = list(provider_order or [])
        order_index = {pid: i for i, pid in enumerate(order)}

        def _implicit_key(model: Any) -> tuple[int, int, str]:
            pid = _model_field(model, "provider_id") or _model_field(model, "provider") or ""
            # Cooled-down providers last (D-P326-13) — still tried,
            # just after healthy ones.
            return (1 if pid in cooled else 0,
                    order_index.get(pid, len(order)),
                    str(_model_field(model, "id") or ""))

        implicit = []
        for model in available_models or []:
            model_id = _model_field(model, "id")
            if not isinstance(model_id, str) or model_id == requested_model_id:
                continue
            if normalize_litellm_id(str(_model_field(model, "litellm_id") or "")) != requested_norm:
                continue
            # Same provider, different model id is still a fallback:
            # a 429 is usually a per-model rate-limit bucket, and a
            # billing-quota failure on the next model fails fast and
            # moves on. What never qualifies is the same model id.
            implicit.append(model)
        for model in sorted(implicit, key=_implicit_key):
            _add(_model_field(model, "id"))
    return chain[:max(0, max_fallbacks)]


def is_fallback_eligible(error: Any, *, virtual: bool = False) -> bool:
    """Whether a provider failure may move to the next provider (D-P326-2).

    Eligible: ``retryable`` per ``normalize_error`` (429 / 5xx / timeout
    — including a 429 that carries Retry-After: we switch providers
    instead of waiting it out, per D-R2) or category
    ``quota_exceeded`` (429-with-quota-message / 402 — another provider
    has its own quota). Never eligible for an explicit model choice:
    auth, model-not-found, content-filter, context-length, other 4xx —
    the user picked that model and must hear why it cannot answer.

    P39-CHATFIX: ``virtual=True`` (Auto/combo/alias routing chose the
    provider, not the user) also moves on from provider-specific
    failures — a dead key, a vanished model, a request shape that
    provider rejects, an unknown/stream error — because another
    connected model (above all the local one) can still answer, and
    the switch is announced. A content-filter refusal is never
    shopped around, even by Auto.
    """
    if error is None:
        return False
    if bool(getattr(error, "retryable", False)):
        return True
    category = getattr(error, "category", None)
    value = getattr(category, "value", category)
    if value == "quota_exceeded":
        return True
    if virtual:
        return value in {
            "authentication_error", "model_not_found", "invalid_request",
            "context_length", "stream_error", "provider_unavailable",
            "network_error", "timeout", "unknown",
        }
    return False


def is_quota_error(error: Any) -> bool:
    """Whether the error means this provider's quota/rate limit is hit."""
    if error is None:
        return False
    category = getattr(error, "category", None)
    value = getattr(category, "value", category)
    return value in ("rate_limit", "quota_exceeded")


def quota_cooldown_seconds(retry_after_seconds: float | int | None) -> float:
    """Cooldown for a quota-exhausted provider (D-P326-6).

    The provider's Retry-After when usable, clamped to 1–900 s;
    the 60 s default otherwise.
    """
    try:
        value = float(retry_after_seconds) if retry_after_seconds is not None else None
    except (TypeError, ValueError):
        value = None
    if value is None or math.isnan(value) or value in (float("inf"), float("-inf")):
        return DEFAULT_QUOTA_COOLDOWN_SECONDS
    return min(MAX_QUOTA_COOLDOWN_SECONDS, max(MIN_QUOTA_COOLDOWN_SECONDS, value))


async def load_user_combos(db: Any, user_id: str | None) -> list[dict[str, Any]]:
    """Load the user's ``modelCombos`` setting (validated shape).

    Returns [] when there is no db/user, no preference, or no valid
    combos — a missing combo list is "no explicit chains", never an
    error. A combo is ``{"name": str, "steps": [model_id, ...],
    "strategy": str}`` (P7-6: strategy orders the steps per request
    when the combo is used as a model; absent/unknown strategy means
    "priority", the written order — exactly the pre-P7-6 behaviour).
    Malformed entries are dropped, never guessed at.
    """
    if db is None or not user_id:
        return []
    try:
        pref = await db.get(UserPreference, user_id)
        settings_json = getattr(pref, "settings_json", None) if pref else None
        settings = json.loads(settings_json) if settings_json else {}
        raw = settings.get("modelCombos", []) if isinstance(settings, dict) else []
        if isinstance(raw, str):
            raw = json.loads(raw)
        if not isinstance(raw, list):
            return []
    except Exception:  # noqa: BLE001 — combos are best-effort, never fatal
        return []
    combos = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        steps = entry.get("steps")
        if not isinstance(name, str) or not name.strip():
            continue
        if not isinstance(steps, list) or not steps:
            continue
        clean_steps = [s.strip() for s in steps if isinstance(s, str) and s.strip()]
        if not clean_steps:
            continue
        from .auto_routing import COMBO_STRATEGIES

        strategy = entry.get("strategy")
        if strategy not in COMBO_STRATEGIES:
            strategy = "priority"
        combos.append({"name": name.strip(), "steps": clean_steps,
                       "strategy": strategy})
    return combos


def _load_rules_from_settings(settings: Any) -> list[dict[str, Any]]:
    """Validated routing rules from a parsed settings dict.

    A rule is ``{"keywords": "code, python", "model_id": "...",
    "enabled": true}`` — the same shape the Routes tab writes and
    ``POST /routing/evaluate`` reads. Malformed entries are dropped,
    never guessed at; a disabled rule stays in the list with
    ``enabled: False`` so ``apply_routing_rules`` can skip it in
    order (first match wins among enabled rules).
    """
    if not isinstance(settings, dict):
        return []
    raw = settings.get("routingRules", [])
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, TypeError):
            return []
    if not isinstance(raw, list):
        return []
    rules = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        keywords = entry.get("keywords")
        model_id = entry.get("model_id")
        if not isinstance(keywords, str) or not keywords.strip():
            continue
        if not isinstance(model_id, str) or not model_id.strip():
            continue
        rules.append({
            "keywords": keywords.strip(),
            "model_id": model_id.strip(),
            "enabled": bool(entry.get("enabled", True)),
        })
    return rules


async def load_user_routing_rules(db: Any, user_id: str | None) -> list[dict[str, Any]]:
    """Load the user's ``routingRules`` setting (validated shape).

    P3-34 (D-P334-4): the per-account ordered rules, read from the
    same ``UserPreference.settings_json`` the Routes tab writes.
    Returns [] when there is no db/user, no preference, or no valid
    rules — a missing rule list is "no rules", never an error.
    """
    if db is None or not user_id:
        return []
    try:
        pref = await db.get(UserPreference, user_id)
        settings_json = getattr(pref, "settings_json", None) if pref else None
        settings = json.loads(settings_json) if settings_json else {}
    except Exception:  # noqa: BLE001 — rules are best-effort, never fatal
        return []
    return _load_rules_from_settings(settings)


def apply_routing_rules(
    message: str,
    rules: list[dict[str, Any]] | None,
    *,
    available_model_ids: set[str] | frozenset[str] | list[str] | None = None,
    cooled_down_providers: set[str] | frozenset[str] | None = None,
) -> dict[str, Any] | None:
    """Apply ordered routing rules to a message (pure, D-P334-4).

    First enabled rule whose keywords match wins. A rule whose
    model is NOT available (when ``available_model_ids`` is given)
    or whose provider is cooled down (``cooled_down_providers``)
    FALLS THROUGH to the next matching rule — it is recorded in
    ``fell_through`` and never a hard failure. Returns::

        {"model_id": ..., "keywords": ..., "rule_index": int,
         "reason": "Your routing rule for the word 'code' chose X.",
         "fell_through": [{"model_id": ..., "reason": ...}, ...]}

    or None when no rule matches (or every matching rule fell
    through — the caller then uses the normal chain). Keyword
    matching is the same substring rule ``/routing/evaluate``
    uses, so the server and the Routes tab agree.
    """
    if not isinstance(rules, list) or not rules:
        return None
    lower = (message or "").lower()
    fell_through: list[dict[str, str]] = []
    available = set(available_model_ids) if available_model_ids is not None else None
    cooled = set(cooled_down_providers or ())
    for index, rule in enumerate(rules):
        if not isinstance(rule, dict) or rule.get("enabled", True) is False:
            continue
        model_id = rule.get("model_id")
        keywords = rule.get("keywords")
        if not isinstance(model_id, str) or not model_id.strip():
            continue
        if not isinstance(keywords, str) or not keywords.strip():
            continue
        words = [k.strip().lower() for k in keywords.split(",") if k.strip()]
        if not words or not any(w in lower for w in words):
            continue
        model_id = model_id.strip()
        if available is not None and model_id not in available:
            fell_through.append({
                "model_id": model_id,
                "reason": "that model is not connected right now",
            })
            continue
        provider, _ = split_model_id(model_id)
        if provider and provider in cooled:
            fell_through.append({
                "model_id": model_id,
                "reason": "its provider has used up its allowance for now",
            })
            continue
        matched = next((w for w in words if w in lower), words[0])
        return {
            "model_id": model_id,
            "keywords": keywords.strip(),
            "matched_keyword": matched,
            "rule_index": index,
            "reason": (f"Your routing rule for the word '{matched}' "
                       f"chose {model_id.split('::')[-1]}."),
            "fell_through": fell_through,
        }
    if fell_through:
        # Every matching rule fell through: report it so the caller
        # can show why no rule applied, instead of silently
        # pretending no rule matched.
        return {"model_id": None, "keywords": "", "matched_keyword": "",
                "rule_index": -1,
                "reason": "Your routing rules matched, but none of their "
                          "models can answer right now",
                "fell_through": fell_through}
    return None
