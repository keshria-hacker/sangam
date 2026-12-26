"""
llm.py — Unified LLM provider facade.

This module is the stable import surface over ``backend/providers/``. App code
(api.py, summarizer.py, skills/) and tests import from here instead of reaching
into provider internals, so the provider implementation can evolve freely.

The async API functions resolve their implementation from the providers package
at call time, so patching either ``backend.llm.<name>`` or
``backend.providers.<name>`` works in tests.
"""
import contextlib
from collections.abc import AsyncGenerator
from typing import Any

# --- Re-exported types and values (single source of truth: backend/providers) ---
from .providers import (
    CURATED_MODELS,
    InvalidModelIdError,
    MODELS,
    PROVIDERS,
    ModelInfo,
    ProviderConfig,
    _inaccessible_models,
    clear_inaccessible_models,
    list_providers_static,
    registry,
)
from .providers.base import ProviderStreamChunk
from .providers.mock_provider import MOCK_MODEL_ID, mock_enabled, mock_model_info
from .providers.model_discovery import (
    cleanup_ollama,
    fetch_ollama_models,
)
from .response_events import redact_secrets

# Backward compatibility: some code mutates this set directly via
# ``llm.inaccessible_models.add(...)``.
inaccessible_models = _inaccessible_models

# Lazily-populated cache for the ``_providers_static`` module attribute
# (see ``__getattr__``).
_providers_static: dict[str, dict] | None = None


# ---------------------------------------------------------------------------
# Model ID helpers
# ---------------------------------------------------------------------------

def _model_id_for(provider: str, litellm_id: str) -> str:
    """Generate the internal model ID from provider and litellm_id."""
    return f"{provider}::{litellm_id}"


def recipient_for_model(model_id: str | None) -> dict[str, str] | None:
    """Per-call recipient record for an LLM model id (SG-0139, D-SN-12).

    Returns ``{"model": <id>, "provider": <provider>}`` for the id the
    caller actually passes to the provider, or None when there is no
    model id (no provider call). Provider parsing mirrors
    ``_resolve_model``: ``provider::litellm_id`` splits on ``::`` and
    the legacy ``ollama:<model>`` form maps to provider ``ollama``.
    Nothing is invented: an unparseable id still names itself as the
    model with provider ``unknown`` rather than guessing a provider.
    """
    if not model_id or not str(model_id).strip():
        return None
    model_id = str(model_id).strip()
    if model_id.startswith("ollama:") and not model_id.startswith("ollama::"):
        return {"model": f"ollama::{model_id.split(':', 1)[1]}", "provider": "ollama"}
    if "::" in model_id:
        return {"model": model_id, "provider": model_id.split("::", 1)[0] or "unknown"}
    return {"model": model_id, "provider": "unknown"}


def _resolve_model(model_id: str) -> ModelInfo | None:
    """Resolve a model ID string to a ModelInfo (None for unknown formats)."""
    if model_id == MOCK_MODEL_ID:
        # BB-FLOWS: return the mock's declared ModelInfo (supports_tools)
        # instead of the generic fallback below, which reported
        # tools=False and made Agent mode reject the mock with 422.
        return mock_model_info() if mock_enabled() else None
    # Handle ollama:<model> format
    if model_id.startswith("ollama:") and not model_id.startswith("ollama::"):
        model_name = model_id.split(":", 1)[1]
        return ModelInfo(
            id=f"ollama::{model_name}",
            name=model_name,
            provider_id="ollama",
            provider_label="Ollama",
            litellm_id=f"ollama/{model_name}",
        )
    # Handle provider::litellm_id format
    if "::" in model_id:
        provider, litellm_id = model_id.split("::", 1)
        # Prefer a curated entry when one matches
        for m in CURATED_MODELS.values():
            if m.litellm_id == litellm_id and m.provider_id == provider:
                return m
        # Fallback: build a basic ModelInfo on the fly
        return ModelInfo(
            id=model_id,
            name=litellm_id.split("/")[-1],
            provider_id=provider,
            provider_label=PROVIDERS.get(provider, {}).get("label", provider),
            litellm_id=litellm_id,
        )
    return None



# ---------------------------------------------------------------------------
# Budget pre-flight + usage ledger (P7-3, D-P73-*)
# ---------------------------------------------------------------------------

def _budget_prices(model_id: str) -> tuple[str | None, tuple[float, float] | None]:
    """(provider, prices) for budget estimation. Catalog prices win,
    then LiteLLM's table; local providers (and the mock test double)
    are a known zero — they bill nobody. Anything else unknown."""
    from .budgets import prices_for_model

    info = None
    with contextlib.suppress(Exception):
        info = _resolve_model(model_id)
    provider = info.provider_id if info else (
        model_id.split("::", 1)[0] if "::" in (model_id or "") else None)
    catalog = None
    if info is not None and info.input_price_per_token_usd is not None \
            and info.output_price_per_token_usd is not None:
        catalog = (info.input_price_per_token_usd,
                   info.output_price_per_token_usd)
    prices = prices_for_model(model_id, catalog)
    if prices is None and provider is not None and (
            provider in ("ollama", "mock")
            or PROVIDERS.get(provider, {}).get("local")):
        prices = (0.0, 0.0)
    return provider, prices


async def _budget_gate(db: Any, user_id: str | None, model_id: str,
                       messages: list[dict], max_tokens: int | None,
                       confirmed: bool, modality: str) -> dict[str, Any]:
    """Worst-case pre-flight for one send. Returns a context dict the
    caller uses to record the outcome; raises BudgetExceededError
    when the account budget refuses (or asks) before any spend."""
    import time as _time

    from .budgets import (
        BudgetExceededError,
        messages_prompt_chars,
        preflight,
        record_usage_own_session,
        worst_case_estimate,
    )

    provider, prices = _budget_prices(model_id)
    estimate = worst_case_estimate(
        prompt_chars=messages_prompt_chars(messages),
        max_tokens=max_tokens, prices=prices)
    ctx: dict[str, Any] = {
        "provider": provider, "prices": prices, "estimate": estimate,
        "warnings": [], "started": _time.monotonic(),
        "modality": modality, "model": model_id,
    }
    if not user_id:
        return ctx
    verdict = await preflight(
        db, user_id, provider=provider, model=model_id,
        estimate=estimate, confirmed=confirmed)
    ctx["warnings"] = verdict.get("warnings") or []
    if not verdict.get("allowed", True):
        await record_usage_own_session(
            user_id, modality=modality, provider=provider, model=model_id,
            status="refused",
            worst_case_cost_usd=estimate.get("estimated_cost_usd"),
            input_price_per_token_usd=prices[0] if prices else None,
            error_category="budget_cap")
        raise BudgetExceededError(verdict)
    return ctx


async def _budget_record(ctx: dict[str, Any] | None, user_id: str | None, *,
                         status: str, usage: Any = None,
                         model: str | None = None,
                         provider: str | None = None,
                         error_category: str | None = None) -> None:
    """Record one finished call in the usage ledger (best-effort)."""
    if ctx is None or not user_id:
        return
    from .budgets import actual_cost, monotonic_ms, record_usage_own_session

    def _field(name: str) -> int | None:
        value = getattr(usage, name, None) if usage is not None else None
        if value is None and isinstance(usage, dict):
            value = usage.get(name)
        return int(value) if isinstance(value, int) and value >= 0 else None

    input_tokens = _field("input_tokens")
    output_tokens = _field("output_tokens")
    prices = ctx.get("prices")
    # The answering model may differ after fallback; reprice honestly
    # for that model when it changed.
    if model and model != ctx.get("model"):
        provider, prices = _budget_prices(model)
    await record_usage_own_session(
        user_id, modality=ctx.get("modality") or "chat",
        provider=provider or ctx.get("provider"),
        model=model or ctx.get("model"), status=status,
        input_tokens=input_tokens, output_tokens=output_tokens,
        cached_input_tokens=_field("cached_input_tokens"),
        estimated_cost_usd=actual_cost(
            input_tokens=input_tokens, output_tokens=output_tokens,
            prices=prices),
        worst_case_cost_usd=(ctx.get("estimate") or {}).get(
            "estimated_cost_usd"),
        input_price_per_token_usd=prices[0] if prices else None,
        latency_ms=monotonic_ms(ctx["started"]) if ctx.get("started") else None,
        error_category=error_category)

# ---------------------------------------------------------------------------
# Key / provider helpers
# ---------------------------------------------------------------------------

def _linked_providers(keys: dict[str, str]) -> set[str]:
    """Provider ids (cloud only) that have a key available at runtime."""
    linked: set[str] = set()
    for pid, meta in PROVIDERS.items():
        if meta.get("local", False):
            continue
        if keys.get(pid) or meta.get("env_key"):
            linked.add(pid)
    return linked


def sanitize_error(msg: str) -> str:
    """Strip potential API key values from error messages before logging.

    Delegates to the canonical set in ``response_events.redact_secrets``
    (decision D-STAB3-1): this function used to keep its own 10-pattern
    list, which missed GitHub/AWS/Slack/Hugging Face/GitLab tokens, JWTs
    and private keys, and over-redacted with two generic 40+-char
    catch-alls that also ate git SHAs and content hashes. Callers slice
    the result to 500 chars; that cap is unchanged.
    """
    return redact_secrets(msg)


# ---------------------------------------------------------------------------
# Async API — delegated to the providers package at call time
# ---------------------------------------------------------------------------

async def list_models(db: Any, *, incomplete: set[str] | None = None, user_id: str | None = None,
                      include_virtual: bool = False) -> list[ModelInfo]:
    """Return all selectable models from all linked providers.

    P7-6: with ``include_virtual`` (the model-picker surface,
    GET /models) the selectable auto variants plus the account's
    combos and aliases are appended — but only when at least one
    real model is connected, so an empty setup never offers an
    ``auto`` that cannot resolve. Internal catalog consumers keep
    the real-models-only default."""
    from . import providers
    if incomplete is None:
        models = await providers.list_models(db, user_id=user_id)
    else:
        models = await providers.list_models(db, incomplete=incomplete, user_id=user_id)
    if include_virtual and models:
        try:
            from .auto_routing import (
                auto_model_entries,
                load_user_aliases,
                virtual_model_entries,
            )
            from .quota_routing import load_user_combos
            from .response_events import ModelCapabilities

            combos = await load_user_combos(db, user_id)
            aliases = await load_user_aliases(db, user_id)
            entries = (auto_model_entries(models)
                       + virtual_model_entries(combos, aliases, models))
            models = [*models, *(
                ModelInfo(
                    id=entry["id"], name=entry["name"],
                    provider_id=entry["provider_id"],
                    provider_label=entry["provider_label"],
                    litellm_id=entry["litellm_id"],
                    context_window=entry["context_window"],
                    description=entry["description"],
                    capabilities=ModelCapabilities(**entry["capabilities"]),
                ) for entry in entries
            )]
        except Exception:  # noqa: BLE001 — virtual entries never break the catalog
            pass
    return models


async def list_provider_status(db: Any, *, user_id: str | None = None) -> list[dict[str, Any]]:
    """Return providers currently reachable with valid keys."""
    from . import providers
    return await providers.list_provider_status(db, user_id=user_id)


async def default_model_id(db: Any, *, user_id: str | None = None,
                           models: list[ModelInfo] | None = None) -> str | None:
    """Pick first available model (prefers Ollama)."""
    from . import providers
    return await providers.default_model_id(db, user_id=user_id, models=models)


async def get_db_keys(db: Any, *, user_id: str | None = None) -> dict[str, str]:
    """Fetch all stored provider keys from the database."""
    from . import providers
    return await providers.get_db_keys(db, user_id=user_id)


async def resolve_api_key(provider_id: str, db: Any, *, user_id: str | None = None) -> str | None:
    """Resolve API key for a provider: DB first, then env."""
    from . import providers
    return await providers.resolve_api_key(provider_id, db, user_id=user_id)


# ---------------------------------------------------------------------------
# Quota-aware fallback (P3-26, D-P326-2/3/4/5/6/7/12)
# ---------------------------------------------------------------------------

async def _guard_provider(chain: Any, provider_id: str) -> None:
    """Raise if ``provider_id`` cannot serve right now (hourly quota / circuit).

    This is the Phase 7 guard, factored out so both stream entry points
    share it. A guard failure is a failed *attempt* for fallback
    purposes (the provider cannot serve now), but it records no breaker
    failure — the breaker only counts real provider calls.
    """
    quota = chain.quotas.get(provider_id)
    if quota:
        ok, reason = quota.check()
        if not ok:
            raise RuntimeError(f"Provider {provider_id}: {reason}")
    await chain.breakers.get(provider_id).guard()


#: P7-5: same-model key rotations allowed per request on top of the
#: P3-26 cross-provider fallback cap. Each rotation benches/terminals/
#: locks the failed connection, so rotation always makes progress;
#: the cap is a hard bound, never infinite.
MAX_KEY_ROTATIONS = 4


async def _select_attempt_connection(
    db: Any, user_id: str | None, provider_id: str | None, model_id: str,
) -> Any:
    """Pool connection for this attempt (P7-5), or None to proceed
    exactly as before (no db / no provider / selection failure).
    ``none_configured`` also proceeds: local providers need no key
    and an unconfigured cloud provider errors honestly downstream."""
    if db is None or not provider_id:
        return None
    try:
        from .providers.key_resolver import select_connection

        return await select_connection(
            provider_id, db, user_id=user_id, model_id=model_id, touch=True)
    except Exception:  # noqa: BLE001 — selection never breaks a call
        return None


async def _rotation_available(
    db: Any, user_id: str | None, provider_id: str | None,
    model_id: str, failed_connection_id: str | None,
) -> bool:
    """Whether a sibling connection can serve the same model now."""
    if db is None or not provider_id or not failed_connection_id:
        return False
    try:
        from .providers.key_resolver import select_connection

        peek = await select_connection(
            provider_id, db, user_id=user_id, model_id=model_id)
        return (peek.status == "selected"
                and peek.connection_id != failed_connection_id)
    except Exception:  # noqa: BLE001
        return False


async def _record_attempt_outcome(
    chain: Any, db: Any, selection: Any, provider_id: str | None,
    model_id: str, error: Any,
) -> str:
    """Bench/terminal/lock the failed connection (P7-5).

    With a selected connection the effect is scoped to that key (or
    the env connection) for that account — never the provider
    globally. Without one (no key configured / unknown connection)
    the legacy P3-26 global provider cooldown applies to quota
    errors, unchanged.
    """
    from .quota_routing import is_quota_error

    if selection is not None and selection.status == "selected":
        from .providers.key_resolver import record_connection_outcome

        return await record_connection_outcome(
            db, selection, error, model_id=model_id)
    if provider_id and is_quota_error(error):
        chain.record_quota_exhausted(
            provider_id,
            retry_after_seconds=getattr(error, "retry_after_seconds", None),
            reason=str(getattr(getattr(error, "category", None), "value",
                               getattr(error, "category", None))),
        )
        return "cooldown"
    return "failure"


async def _next_fallback_model(
    chain: Any,
    db: Any,
    user_id: str | None,
    requested_model_id: str,
    tried: list[str],
    *,
    holder: dict[str, Any],
) -> str | None:
    """Next untried model in the lazily-resolved fallback chain (D-P326-7).

    The chain is built once, after the first failure, from the user's
    combos + the live catalog's same-model cross-provider matches; the
    happy path never pays for it. ``holder`` carries the cached chain.
    """
    if holder.get("chain") is None:
        from .quota_routing import load_user_combos, resolve_fallback_chain

        combos = await load_user_combos(db, user_id)
        try:
            available = await list_models(db, user_id=user_id)
        except Exception:  # noqa: BLE001 — no catalog means no implicit chain
            available = []
        holder["chain"] = resolve_fallback_chain(
            requested_model_id,
            combos,
            available,
            provider_order=chain.provider_order,
            cooled_down_providers=chain.cooled_down_providers(user_id),
        )
    for candidate in holder["chain"]:
        if candidate not in tried:
            return candidate
    return None


def _fallback_reason(error: Any) -> dict[str, Any]:
    """Fallback metadata for the answering attempt's message_start (D-P326-9)."""
    from .quota_routing import is_quota_error

    category = getattr(error, "category", None)
    category_value = getattr(category, "value", category)
    return {
        "error_category": str(category_value) if category_value is not None else "unknown",
        "error_message": str(getattr(error, "message", error) or "")[:500],
        "quota": bool(is_quota_error(error)),
    }


async def _budget_gate_candidates(  # noqa: PLR0913 — one gate walk
    db: Any, user_id: str | None, candidates: list[str],
    messages: list[dict], max_tokens: int | None, confirmed: bool,
    modality: str,
) -> tuple[str, dict[str, Any], list[str], BaseException | None]:
    """P39-CHATFIX: budget gate over a virtual selection's candidates.

    The gate used to judge only Auto's first pick and refuse the whole
    turn terminally — a paid pick over the cap meant chat was dead
    even with a free local model connected (the P38 fix made local
    itself unrefusable, but Auto never reached it). Walk the ranked
    candidates: the first the budget allows answers; skipped picks
    are returned so the caller can announce the switch and never
    retry them. When every candidate is refused, the FIRST refusal
    raises (the confirm-and-resend flow judges the original pick).
    """
    from .budgets import BudgetExceededError

    skipped: list[str] = []
    first_exc: BudgetExceededError | None = None
    for candidate in candidates:
        try:
            ctx = await _budget_gate(
                db, user_id, candidate, messages, max_tokens,
                confirmed, modality)
        except BudgetExceededError as exc:
            if first_exc is None:
                first_exc = exc
            skipped.append(candidate)
            continue
        return candidate, ctx, skipped, first_exc
    assert first_exc is not None  # candidates is never empty
    raise first_exc


def _virtual_all_failed_message(
    requested: str | None, tried: list[str], first_error: Any,
) -> str:
    """Plain cause + next step when Auto/combo routing cannot answer.

    The raw first error alone ("The provider could not authenticate
    this request") names neither the Auto selection the user made nor
    that other connected models were tried — on the laptop it read as
    a generic connection failure with no way forward."""
    from .auto_routing import AUTO_MODELS

    label = AUTO_MODELS.get(requested or "", {}).get("label") or requested or "Auto"
    names = ", ".join(dict.fromkeys(tried)) or "no connected model"
    detail = str(getattr(first_error, "message", first_error) or "").strip()
    message = f"{label} could not get a reply. It tried: {names}."
    if detail:
        message += f" First failure: {detail}" + ("" if detail.endswith(".") else ".")
    message += (" Check the provider key in Settings, start your local "
                "model, or pick a model yourself in the model box. "
                "Your message is kept in the box below.")
    return message


async def _resolve_virtual_or_raise(
    model_id: str, db: Any, *, user_id: str | None,
    messages: list[dict], reasoning_effort: str | None,
    allow_tools: bool = False, routing_mode: str | None = None,
) -> dict[str, Any] | None:
    """P7-6: resolve auto/combo/alias to a concrete model (or None).

    A bare unknown name is not virtual and returns None, preserving
    the existing unknown-model behaviour. A virtual model that
    cannot resolve raises VirtualModelError with a user-facing
    message (thrifty refusal, missing combo, alias cycle)."""
    from .auto_routing import is_virtual_model, resolve_virtual_model

    if not is_virtual_model(model_id):
        return None
    return await resolve_virtual_model(
        model_id, db, user_id=user_id, messages=messages,
        reasoning_effort=reasoning_effort, allow_tools=allow_tools,
        routing_mode=routing_mode)


# ---------------------------------------------------------------------------
# Context efficiency (P7-7): lossless compression, exact cache, affinity, relay
# ---------------------------------------------------------------------------

async def _efficiency_prepare(
    db: Any, user_id: str | None, model_id: str, messages: list[dict],
    params: dict[str, Any], *, cache_eligible_request: bool,
) -> dict[str, Any]:
    """Load toggles, compress (opt-in), and look up the exact cache.

    Returns {config, messages, report, cache_key, cached}. A cache hit
    means zero provider spend — callers replay and return before the
    budget gate. Compression runs before the cache key so identical
    requests key identically, and before budget estimation so the
    estimate prices what will actually be sent."""
    from .context_efficiency import (
        cache_key,
        compress_messages,
        load_config,
        response_cache,
    )

    config = await load_config(db, user_id)
    prepared: dict[str, Any] = {
        "config": config, "messages": messages, "report": None,
        "cache_key": None, "cached": None,
    }
    if not user_id or db is None:
        # No account store to read filters from (internal/test
        # calls pass db=None with a user id; load_config treats it
        # the same way). Fail-closed below guards a REAL store
        # whose filters cannot be read or run — with no store
        # there are no saved filters to honour. (Phase 25
        # milestone seam: db=None raised AttributeError inside
        # load_filters_strict and blocked every such send.)
        return prepared
    # P8-EXT-1 inlet filters: the owner's redact rules run before
    # compression/cache/budget so every downstream step (and the
    # provider) sees only the filtered text. Both stream paths come
    # through here. P25-AUTO-AGENT decision — FAIL CLOSED: this
    # used to swallow every filter error and send UNREDACTED (a
    # timing-out pattern, a corrupt stored list). The owner set a
    # filter because that text must not leave this machine; a
    # silent unredacted send breaks the promise exactly when it
    # matters, while a blocked send is visible and recoverable
    # (the typed prompt is preserved) and spends nothing. So any
    # failure to read or run the filters blocks the send with a
    # plain message that echoes neither pattern nor message text.
    # No filters / all filters off still passes straight through.
    try:
        from .declarative_ext import filter_messages, load_filters_strict

        _filters = await load_filters_strict(db, user_id)
        if _filters:
            prepared["messages"] = filter_messages(messages, _filters)
            messages = prepared["messages"]
    except Exception:  # noqa: BLE001 — fail closed, plain refusal
        from .declarative_ext import (
            FILTER_BLOCKED_MESSAGE,
            FilterBlockedError,
        )

        raise FilterBlockedError(FILTER_BLOCKED_MESSAGE) from None
    if config.compression:
        compressed, report = compress_messages(messages, user_id)
        prepared["messages"] = compressed
        prepared["report"] = report
    if config.response_cache and cache_eligible_request:
        key = cache_key(user_id, model_id, prepared["messages"], params)
        prepared["cache_key"] = key
        if key:
            prepared["cached"] = response_cache.get(user_id, key)
    return prepared


def _efficiency_store(
    prepared: dict[str, Any], user_id: str | None, model_id: str,
    payload: dict[str, Any],
) -> None:
    if not user_id or not prepared.get("cache_key"):
        return
    from .context_efficiency import estimate_tokens, response_cache

    prompt_text = "".join(
        str(m.get("content") or "") for m in prepared["messages"]
        if isinstance(m, dict))
    payload = {**payload, "est_tokens": estimate_tokens(
        prompt_text + str(payload.get("text") or ""))}
    response_cache.put(
        user_id, prepared["cache_key"], model_id, payload,
        prepared["config"].cache_ttl_seconds)


def _relay_attempt_messages(
    prepared: dict[str, Any], messages: list[dict],
    from_model: str, to_model: str,
) -> tuple[list[dict], bool]:
    """Fallback messages with the context-relay handoff injected once."""
    if not prepared["config"].context_relay:
        return messages, False
    from .context_efficiency import inject_relay, relay_summary

    summary = relay_summary(messages, from_model, to_model)
    if summary is None:
        return messages, False
    return inject_relay(messages, summary), True


async def stream_completion(  # noqa: PLR0913, PLR0912, PLR0915, PLR0917 — one linear attempt loop + fallback bookkeeping; splitting would scatter the give-up path
    model_id: str,
    messages: list[dict],
    db: Any,
    temperature: float = 0.7,
    max_tokens: int | None = None,
    reasoning_effort: str | None = None,
    *,
    user_id: str | None = None,
    routing_rules: bool = True,
    budget_confirmed: bool = False,
    usage_modality: str = "agent",
    routing_mode: str | None = None,
    tools: list[dict] | None = None,
    tool_choice: Any = None,
    sampling: dict[str, Any] | None = None,
    cache_bypass: bool = False,
) -> AsyncGenerator[str | ProviderStreamChunk]:
    """Stream completion from the appropriate provider.

    Phase 7: wrapped with the fallback chain's circuit breaker + quota.
    Records success/failure so the UI can show provider health.

    P3-26: on a fallback-eligible failure (429 / 5xx / timeout /
    quota-exceeded) before the first chunk, the next model in the
    fallback chain answers instead (combos first, then same-model
    cross-provider matches; at most 4 fallbacks). Once a chunk has
    been yielded the error propagates unchanged — a half-streamed
    reply is never restarted on another provider. When every provider
    fails, the FIRST provider's original exception is re-raised.
    Fallback here is silent (no event channel on this path); the
    reporting path is :func:`stream_response_events`.
    """
    from . import providers
    from .providers.fallback_chain import get_fallback_chain
    from .quota_routing import MAX_FALLBACK_ATTEMPTS, is_fallback_eligible
    from .response_events import normalize_error

    chain = get_fallback_chain()
    model_to_try = model_id
    # P7-6: an explicitly selected auto/combo/alias model IS the
    # routing decision — resolve it first and do not let keyword
    # routing rules silently override it. The ranked runners-up
    # become the fallback chain. A refusal (thrifty with no free
    # model, missing combo) raises honestly before any provider call.
    _virtual = await _resolve_virtual_or_raise(
        model_id, db, user_id=user_id, messages=messages,
        reasoning_effort=reasoning_effort, routing_mode=routing_mode)
    _combo_name = None
    if _virtual is not None:
        model_to_try = _virtual["model"]
        _combo_name = _virtual.get("combo_name")
    # P3-76 (#80): routing rules evaluate on this path too (previously
    # only stream_response_events did, so compare/automation/agent
    # callers bypassed the user's rules). Callers whose model choice
    # is the point — compare (blind integrity) and benchmark (local
    # only, billing) — pass routing_rules=False. A rule naming an
    # unavailable/cooled-down model falls through to the requested
    # model; evaluation failure never breaks the call.
    if routing_rules and user_id and _virtual is None:
        try:
            from .quota_routing import apply_routing_rules, load_user_routing_rules

            _rules = await load_user_routing_rules(db, user_id)
            _last_user = ""
            for _m in reversed(messages or []):
                if isinstance(_m, dict) and _m.get("role") == "user":
                    _content = _m.get("content")
                    _last_user = _content if isinstance(_content, str) else ""
                    break
            _decision = apply_routing_rules(_last_user, _rules) if _rules else None
            if _decision is not None and _decision.get("model_id") \
                    and _decision["model_id"] != model_id:
                try:
                    _catalog = await list_models(db, user_id=user_id)
                    _available = {m.id for m in _catalog}
                except Exception:  # noqa: BLE001 — no catalog: fall through
                    _available = None
                _checked = apply_routing_rules(
                    _last_user, _rules, available_model_ids=_available,
                    cooled_down_providers=chain.cooled_down_providers(user_id))
                if _checked is not None and _checked.get("model_id"):
                    model_to_try = _checked["model_id"]
        except Exception:  # noqa: BLE001 — routing rules never break a call
            model_to_try = model_id
    if _virtual is None and model_to_try != model_id:
        # A routing rule may name an auto/combo/alias model.
        _virtual = await _resolve_virtual_or_raise(
            model_to_try, db, user_id=user_id, messages=messages,
            reasoning_effort=reasoning_effort, routing_mode=routing_mode)
        if _virtual is not None:
            model_to_try = _virtual["model"]
            _combo_name = _virtual.get("combo_name")
    # P7-7: lossless compression (opt-in) + exact-match cache lookup
    # before budget pre-flight — a hit spends nothing. Caller tools
    # or sampled requests are never cached (side effects / variance).
    from .context_efficiency import cache_eligible as _cache_eligible

    _eff = await _efficiency_prepare(
        db, user_id, model_to_try, messages,
        {"temperature": temperature, "max_tokens": max_tokens,
         "reasoning_effort": reasoning_effort, "sampling": sampling},
        cache_eligible_request=(
            not cache_bypass and _cache_eligible(
                temperature=temperature, tools=tools,
                tool_choice=tool_choice)))
    attempt_messages = _eff["messages"]
    if _eff["cached"] is not None:
        yield _eff["cached"]["payload"].get("text") or ""
        return
    # P7-3: worst-case budget pre-flight before any provider spend
    # (raises BudgetExceededError on refusal / confirmation needed).
    # P39-CHATFIX: a virtual selection walks its ranked candidates —
    # a budget-refused paid pick falls through to a free/local one
    # instead of killing the turn.
    holder: dict[str, Any] = {
        "chain": list(_virtual["fallback_models"]) if _virtual else None}
    tried: list[str] = []
    if _virtual is not None and holder["chain"]:
        _candidates = list(dict.fromkeys([model_to_try, *holder["chain"]]))
        model_to_try, budget_ctx, _skipped, _budget_exc = \
            await _budget_gate_candidates(
                db, user_id, _candidates, attempt_messages, max_tokens,
                budget_confirmed, usage_modality)
        tried.extend(_skipped)
        holder["chain"] = [m for m in holder["chain"] if m != model_to_try]
    else:
        budget_ctx = await _budget_gate(
            db, user_id, model_to_try, attempt_messages, max_tokens,
            budget_confirmed, usage_modality)
    budget_usage: Any = None
    _cache_text_parts: list[str] = []
    _cache_has_tools = False
    first_raised: BaseException | None = None
    if holder["chain"] and user_id and _eff["config"].prompt_cache_affinity:
        from .context_efficiency import order_by_affinity

        holder["chain"] = order_by_affinity(
            holder["chain"], user_id, attempt_messages)
    rotations = 0

    while True:
        tried.append(model_to_try)
        provider_id = None
        try:
            info = _resolve_model(model_to_try)
            provider_id = info.provider_id if info else None
        except Exception:
            pass

        # P7-5: select this attempt's pool connection. All keys
        # benched/terminal/locked is a guard failure (skippable to
        # the next provider, honest error when none) — a dead key
        # is never retried.
        selection = await _select_attempt_connection(
            db, user_id, provider_id, model_to_try)
        guard_exc: BaseException | None = None
        if selection is not None and selection.status == "all_unavailable":
            guard_exc = RuntimeError(selection.describe_unavailable())
            if user_id and provider_id:
                chain.record_scoped_provider_cooldown(
                    user_id, provider_id, reason="all_connections_unavailable")
        elif provider_id:
            try:
                await _guard_provider(chain, provider_id)
            except Exception as exc:  # noqa: BLE001 — guard failure is an attempt failure
                guard_exc = exc
        rotate = False
        if guard_exc is not None:
            if first_raised is None:
                first_raised = guard_exc
            eligible = True  # a provider that cannot serve now is always skippable
        else:
            yielded_anything = False
            from .providers.quota_telemetry import (
                reset_attempt_context,
                set_attempt_context,
            )

            _quota_token = set_attempt_context(user_id, provider_id)
            try:
                from .context_efficiency import prompt_cache_kwargs

                async for chunk in providers.stream_completion(
                    model_to_try, attempt_messages, db, temperature, max_tokens, reasoning_effort,
                    user_id=user_id, tools=tools, tool_choice=tool_choice,
                    sampling=sampling,
                    **prompt_cache_kwargs(
                        provider_id, user_id or "", model_to_try,
                        attempt_messages,
                        _eff["config"].prompt_cache_affinity),
                    **({"api_key_override": selection.api_key}
                       if selection is not None
                       and selection.status == "selected" else {}),
                ):
                    yielded_anything = True
                    if getattr(chunk, "usage", None) is not None:
                        budget_usage = chunk.usage
                    _chunk_text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
                    if _chunk_text:
                        _cache_text_parts.append(_chunk_text)
                    if getattr(chunk, "tool_calls", None):
                        _cache_has_tools = True
                    yield chunk
            except Exception as exc:
                reset_attempt_context(_quota_token)
                if yielded_anything:
                    # Content already left the building: no fallback,
                    # propagate the failure that actually happened.
                    if provider_id:
                        with contextlib.suppress(Exception):
                            await chain.breakers.get(provider_id).record_failure()
                    await _budget_record(
                        budget_ctx, user_id, status="error",
                        usage=budget_usage, model=model_to_try,
                        provider=provider_id,
                        error_category=normalize_error(
                            exc, provider=provider_id,
                            model=model_to_try).category)
                    raise
                if first_raised is None:
                    first_raised = exc
                normalized = normalize_error(exc, provider=provider_id, model=model_to_try)
                # P39-CHATFIX: Auto/combo chose this provider, so a
                # provider-specific failure (dead key, vanished
                # model) moves on instead of ending the turn.
                eligible = is_fallback_eligible(
                    normalized, virtual=_virtual is not None)
                if provider_id:
                    with contextlib.suppress(Exception):
                        await chain.breakers.get(provider_id).record_failure()
                # P7-5: bench/terminal/lock THIS connection; a sibling
                # key then retries the same model before any
                # cross-provider fallback (auth/model errors rotate
                # too — they are per-key/per-model, not per-request).
                action = await _record_attempt_outcome(
                    chain, db, selection, provider_id, model_to_try, normalized)
                if (action != "failure" and rotations < MAX_KEY_ROTATIONS
                        and selection is not None
                        and await _rotation_available(
                            db, user_id, provider_id, model_to_try,
                            selection.connection_id)):
                    rotate = True
            else:
                reset_attempt_context(_quota_token)
                # Success: record it
                if provider_id:
                    await chain.breakers.get(provider_id).record_success()
                    if provider_id in chain.quotas:
                        chain.quotas[provider_id].record()
                if selection is not None:
                    from .providers.key_resolver import record_connection_success

                    await record_connection_success(db, selection)
                await _budget_record(
                    budget_ctx, user_id, status="ok", usage=budget_usage,
                    model=model_to_try, provider=provider_id)
                if _combo_name:
                    from .auto_routing import record_combo_success

                    record_combo_success(user_id, _combo_name, model_to_try)
                # P7-7: cache only a complete, tool-free reply; warm
                # the prompt-cache affinity for this prefix.
                if not _cache_has_tools and _cache_text_parts:
                    _efficiency_store(
                        _eff, user_id, model_to_try,
                        {"text": "".join(_cache_text_parts)})
                if user_id and _eff["config"].prompt_cache_affinity:
                    from .context_efficiency import record_affinity

                    record_affinity(
                        user_id, attempt_messages, model_to_try, provider_id)
                return

        if rotate:
            rotations += 1
            continue  # same model, next key in the pool
        if not eligible or len(set(tried)) - 1 >= MAX_FALLBACK_ATTEMPTS:
            await _budget_record(
                budget_ctx, user_id, status="error", usage=budget_usage,
                model=model_to_try, provider=provider_id,
                error_category=normalize_error(
                    first_raised, provider=provider_id,
                    model=model_to_try).category)
            if _virtual is not None and len(set(tried)) > 1:
                raise RuntimeError(_virtual_all_failed_message(
                    model_id, tried,
                    normalize_error(first_raised, provider=provider_id,
                                    model=model_to_try))) from first_raised
            raise first_raised  # type: ignore[misc]  # the original error, preserved
        next_model = await _next_fallback_model(
            chain, db, user_id, model_id, tried, holder=holder)
        if next_model is None:
            await _budget_record(
                budget_ctx, user_id, status="error", usage=budget_usage,
                model=model_to_try, provider=provider_id,
                error_category=normalize_error(
                    first_raised, provider=provider_id,
                    model=model_to_try).category)
            if _virtual is not None and len(set(tried)) > 1:
                raise RuntimeError(_virtual_all_failed_message(
                    model_id, tried,
                    normalize_error(first_raised, provider=provider_id,
                                    model=model_to_try))) from first_raised
            raise first_raised  # type: ignore[misc]  # no fallback exists: original error
        attempt_messages, _relayed = _relay_attempt_messages(
            _eff, attempt_messages, model_to_try, next_model)
        model_to_try = next_model


async def stream_response_events(  # noqa: PLR0913, PLR0912, PLR0915, PLR0917 — one linear attempt loop + fallback bookkeeping; splitting would scatter the give-up path
    model_id: str,
    messages: list[dict],
    db: Any,
    temperature: float | None = 0.7,
    max_tokens: int | None = None,
    reasoning_effort: str | None = None,
    message_id: str | None = None,
    request_id: str | None = None,
    *,
    sampling: dict[str, float | int] | None = None,
    allow_tools: bool = True,
    tool_names: list[str] | None = None,
    ollama_details: dict | None = None,
    tool_prompt: str | None = None,
    reply_media: str | None = None,
    user_id: str | None = None,
    budget_confirmed: bool = False,
    routing_mode: str | None = None,
    routing_decision: dict[str, Any] | None = None,
    fallback_models: list[str] | None = None,
    combo_name: str | None = None,
    cache_bypass: bool = False,
) -> AsyncGenerator[Any]:
    """Stream canonical Sangam response events from providers.

    Phase 8 (D6): wrapped with the fallback chain's circuit breaker + quota,
    same as stream_completion. This is the chat request path, so provider
    health now reflects real chat traffic.

    P3-26: on a fallback-eligible failure (429 / 5xx / timeout /
    quota-exceeded) BEFORE the first content event, the next model in
    the fallback chain answers instead (combos first, then same-model
    cross-provider matches; at most 4 fallbacks). Pre-content events
    (``message_start``) are buffered and discarded on a failed attempt,
    so the consumer never sees a dead attempt; once content has been
    yielded, errors pass through unchanged. When every provider fails,
    the FIRST attempt's original ERROR event is yielded. The answering
    attempt's ``message_start`` carries ``metadata["fallback"]``
    (from/to model + provider, reason, error category) so the chat
    route can surface the switch and attribute usage to the provider
    that actually answered (D-P326-9).
    """
    from . import providers
    from .providers.fallback_chain import get_fallback_chain
    from .quota_routing import (
        MAX_FALLBACK_ATTEMPTS,
        is_fallback_eligible,
        split_model_id,
    )
    from .response_events import ResponseEventType, normalize_error

    chain = get_fallback_chain()
    model_to_try = model_id
    tried: list[str] = []
    holder: dict[str, Any] = {
        "chain": list(fallback_models) if fallback_models is not None else None}
    # P7-6: a preset routing_decision means the caller (the chat
    # route) already resolved an auto/combo/alias model to this
    # concrete model and validated against it; the decision record
    # rides message_start so the user sees why this model answered.
    # Without a preset, resolve a virtual model here. Either way an
    # explicit virtual selection is the routing decision — keyword
    # rules do not silently override it.
    _virtual: dict[str, Any] | None = None
    _virtual_error: BaseException | None = None
    _combo_name = combo_name
    if routing_decision is None:
        try:
            _virtual = await _resolve_virtual_or_raise(
                model_id, db, user_id=user_id, messages=messages,
                reasoning_effort=reasoning_effort, allow_tools=allow_tools,
                routing_mode=routing_mode)
        except Exception as exc:  # noqa: BLE001 — yielded as an ERROR event below
            _virtual_error = exc
        if _virtual is not None:
            model_to_try = _virtual["model"]
            _combo_name = _virtual.get("combo_name")
            holder["chain"] = list(_virtual["fallback_models"])
    # P3-34 (D-P334-4): routing rules are evaluated BEFORE the
    # quota/fallback chain, as a thin layer over the P3-26 router.
    # The gap they close is server-side: the Routes tab already
    # evaluates rules in the browser (chat.js), but every other
    # path — API clients, automations, agent runs that end up here
    # — bypassed them entirely, with no fall-through and no "why
    # this model" note. Rules load is one cheap settings read; the
    # model catalog is only loaded when a rule actually matches
    # (lazy, D-P326-7 — the happy path with no rules pays nothing).
    # A rule naming an unavailable or cooled-down provider falls
    # through to the next matching rule, then to the requested
    # model — never a hard failure.
    class _SkipRoutingRules(Exception):
        pass

    routing_info: dict[str, Any] | None = routing_decision
    if _virtual is not None:
        from .auto_routing import decision_out

        routing_info = decision_out(_virtual)
    try:
        if routing_decision is not None or _virtual is not None \
                or _virtual_error is not None:
            raise _SkipRoutingRules
        from .quota_routing import apply_routing_rules, load_user_routing_rules

        _rules = await load_user_routing_rules(db, user_id)
        _last_user = ""
        for _m in reversed(messages or []):
            if isinstance(_m, dict) and _m.get("role") == "user":
                _content = _m.get("content")
                _last_user = _content if isinstance(_content, str) else ""
                break
        _decision = apply_routing_rules(_last_user, _rules) if _rules else None
        if _decision is not None and _decision.get("model_id"):
            _target = _decision["model_id"]
            if _target != model_id:
                # Availability check, only on the matched path: the
                # catalog + the cooled-down set decide whether the
                # rule's model can serve right now.
                try:
                    _catalog = await list_models(db, user_id=user_id)
                    _available = {m.id for m in _catalog}
                except Exception:  # noqa: BLE001 — no catalog: fall through, never fail
                    _available = None
                _checked = apply_routing_rules(
                    _last_user, _rules,
                    available_model_ids=_available,
                    cooled_down_providers=chain.cooled_down_providers(user_id))
                if _checked is not None and _checked.get("model_id"):
                    _target = _checked["model_id"]
                    _decision = _checked
                    if _target != model_id:
                        routing_info = {
                            "requested_model": model_id,
                            "model": _target,
                            "keywords": _decision.get("keywords", ""),
                            "matched_keyword": _decision.get("matched_keyword", ""),
                            "reason": _decision.get("reason", ""),
                            "fell_through": _decision.get("fell_through") or [],
                        }
                        model_to_try = _target
                elif _checked is not None:
                    # Every matching rule fell through: keep the
                    # requested model, but record why no rule
                    # applied so the run can show it.
                    routing_info = {
                        "requested_model": model_id,
                        "model": model_id,
                        "keywords": "",
                        "matched_keyword": "",
                        "reason": _checked.get("reason", ""),
                        "fell_through": _checked.get("fell_through") or [],
                    }
            else:
                # The rule agrees with the requested model: still
                # record it — the "why this model" note is the
                # rule, not the switch.
                routing_info = {
                    "requested_model": model_id,
                    "model": model_id,
                    "keywords": _decision.get("keywords", ""),
                    "matched_keyword": _decision.get("matched_keyword", ""),
                    "reason": _decision.get("reason", ""),
                    "fell_through": _decision.get("fell_through") or [],
                }
    except _SkipRoutingRules:
        pass
    except Exception as exc:  # noqa: BLE001 — routing rules never break a chat turn
        import logging as _logging  # noqa: PLC0415 — local, mirrors the module's lazy style

        _logging.getLogger(__name__).warning(
            "routing-rule evaluation failed, using requested model: %s", exc)
        routing_info = None
    # A routing rule may name an auto/combo/alias model: resolve it
    # and merge the two reasons into the one decision the user sees.
    if _virtual is None and _virtual_error is None and model_to_try != model_id:
        try:
            _virtual = await _resolve_virtual_or_raise(
                model_to_try, db, user_id=user_id, messages=messages,
                reasoning_effort=reasoning_effort, allow_tools=allow_tools,
                routing_mode=routing_mode)
        except Exception as exc:  # noqa: BLE001 — yielded as an ERROR event below
            _virtual_error = exc
        if _virtual is not None:
            from .auto_routing import decision_out

            _rule_reason = (routing_info or {}).get("reason", "")
            routing_info = decision_out(_virtual)
            if _rule_reason:
                routing_info["reason"] = f"{_rule_reason}. {routing_info['reason']}"
            model_to_try = _virtual["model"]
            _combo_name = _virtual.get("combo_name")
            holder["chain"] = list(_virtual["fallback_models"])
    # P7-7: lossless compression (opt-in) + exact-match cache lookup
    # before budget pre-flight — a hit spends nothing and replays the
    # stored text-only event stream under fresh ids. Media replies
    # and sampled requests are never cached; a stored reply that used
    # tools is never written (see success path), so no side effect
    # can be replayed.
    from .context_efficiency import cache_eligible as _cache_eligible
    from .declarative_ext import FilterBlockedError as _FilterBlocked

    try:
        _eff = await _efficiency_prepare(
            db, user_id, model_to_try, messages,
            {"temperature": temperature, "max_tokens": max_tokens,
             "reasoning_effort": reasoning_effort, "sampling": sampling,
             "allow_tools": allow_tools, "tool_names": tool_names,
             "tool_prompt": tool_prompt},
            cache_eligible_request=(
                not cache_bypass and _virtual_error is None
                and _cache_eligible(temperature=temperature,
                                    reply_media=reply_media)))
    except _FilterBlocked as _filter_exc:
        # P25-AUTO-AGENT fail-closed: a privacy filter could not
        # run, so nothing was sent. Terminal ERROR event pair with
        # the plain message (the budget-refusal shape), no provider
        # call, no spend; the chat UI keeps the typed prompt.
        from .response_events import (
            Errteamstegory,
            NormalizedError,
            ResponseEventBuilder,
        )

        _builder = ResponseEventBuilder(
            None, model_to_try, message_id, request_id)
        yield _builder.message_start()
        yield _builder.error(NormalizedError(
            category=Errteamstegory.INVALID_REQUEST,
            message=str(_filter_exc), retryable=False,
            provider=None, model=model_to_try))
        return
    attempt_messages = _eff["messages"]
    if _eff["cached"] is not None:
        from .response_events import ResponseEvent as _ResponseEvent

        for _seq, _stored in enumerate(
                _eff["cached"]["payload"].get("events") or []):
            _event = _ResponseEvent(**_stored)
            _event.sequence = _seq
            if message_id:
                _event.message_id = message_id
            if request_id:
                _event.request_id = request_id
            if str(_event.type) == "message_start":
                _event.metadata = {
                    **(_event.metadata or {}),
                    "cache_hit": True,
                    "cache_model": _eff["cached"]["model"],
                }
            yield _event
        return
    # P7-3: worst-case budget pre-flight before any provider spend.
    # A refusal is a terminal ERROR event pair (the chat path's native
    # failure shape) carrying the refusal in metadata — the call
    # never reaches a provider.
    from .budgets import BudgetExceededError as _BudgetExceeded

    # P39-CHATFIX: Auto/combo/alias routing chose the provider, not
    # the user — provider-specific failures and a budget-refused paid
    # pick move on to the next ranked model (local included) instead
    # of ending the turn. An explicit choice keeps D-P326-2.
    virtual_selection = routing_decision is not None or _virtual is not None
    budget_fallback_info: dict[str, Any] | None = None
    budget_skipped: list[str] = []
    try:
        if virtual_selection and holder["chain"]:
            _candidates = list(dict.fromkeys([model_to_try, *holder["chain"]]))
            _first_pick = model_to_try
            (model_to_try, budget_ctx, budget_skipped,
             _budget_first_exc) = await _budget_gate_candidates(
                db, user_id, _candidates, attempt_messages, max_tokens,
                budget_confirmed, "chat")
            holder["chain"] = [m for m in holder["chain"]
                               if m != model_to_try]
            if budget_skipped:
                budget_fallback_info = {
                    "from_model": _first_pick,
                    "from_provider": split_model_id(_first_pick)[0],
                    "to_model": model_to_try,
                    "to_provider": split_model_id(model_to_try)[0],
                    "error_category": "budget_cap",
                    "error_message": str(_budget_first_exc or "")[:500],
                    "quota": False,
                }
        else:
            budget_ctx = await _budget_gate(
                db, user_id, model_to_try, attempt_messages, max_tokens,
                budget_confirmed, "chat")
    except _BudgetExceeded as _budget_exc:
        from .response_events import (
            Errteamstegory,
            NormalizedError,
            ResponseEventBuilder,
        )

        _provider, _prices = _budget_prices(model_to_try)
        _builder = ResponseEventBuilder(
            _provider, model_to_try, message_id, request_id)
        _start = _builder.message_start()
        _start.metadata = {
            **(_start.metadata or {}),
            "budget_refusal": _budget_exc.verdict.get("refusal"),
            "budget_estimate": _budget_exc.verdict.get("estimate"),
        }
        yield _start
        yield _builder.error(NormalizedError(
            category=Errteamstegory.QUOTA_EXCEEDED,
            message=str(_budget_exc), retryable=False,
            provider=_provider, model=model_to_try))
        return
    budget_usage: Any = None
    # The first failed attempt, preserved verbatim for the give-up path
    # (D-P326-5): its buffered pre-content events + its ERROR event, or
    # the exception it raised when no ERROR event exists.
    first_error_events: list[Any] | None = None
    first_raised: BaseException | None = None
    # Which form the FIRST failure took (D-P326-5): "events" (an ERROR
    # event was yielded) or "raise" (an exception / guard failure).
    # The give-up path honours the first failure's form, even when a
    # later attempt failed differently.
    first_failure_kind: str | None = None
    # A budget walk already switched models: announce it on the
    # answering attempt and never retry a refused pick.
    fallback_info: dict[str, Any] | None = budget_fallback_info
    tried.extend(budget_skipped)
    rotations = 0  # P7-5 same-model key rotations used
    _cache_events: list[dict[str, Any]] = []
    if holder["chain"] and user_id and _eff["config"].prompt_cache_affinity:
        from .context_efficiency import order_by_affinity

        holder["chain"] = order_by_affinity(
            holder["chain"], user_id, attempt_messages)

    def _plain_virtual_failure(events: list[Any]) -> list[Any]:
        """P39-CHATFIX: when Auto/combo routing gives up, the ERROR
        event says plainly what was tried and the next step — the raw
        first-provider error alone read as a generic connection
        failure. Safety refusals keep their own wording."""
        if not virtual_selection:
            return events
        for event in events:
            error = getattr(event, "error", None)
            if error is None:
                continue
            category = getattr(getattr(error, "category", None),
                               "value", getattr(error, "category", None))
            if category != "content_filter":
                requested = (routing_info or {}).get("requested_model") \
                    or model_id
                error.message = _virtual_all_failed_message(
                    requested, tried, error)
        return events

    def _synthetic_error_events(
        error_provider: str | None, error_model: str, error: Any,
    ) -> list[Any]:
        """message_start + ERROR pair for a failure that produced no event.

        The provider raised (or ended silently) instead of yielding an
        ERROR event; the consumer still needs a terminal pair, and the
        buffered message_start is dropped — one message_start per
        response.
        """
        from .response_events import ResponseEventBuilder

        error_builder = ResponseEventBuilder(
            error_provider, error_model, message_id, request_id)
        return [error_builder.message_start(), error_builder.error(error)]

    if _virtual_error is not None:
        # Honest refusal (thrifty with no free model, missing combo,
        # alias cycle): an ERROR event, no provider call.
        for _event in _synthetic_error_events(
                None, model_id,
                normalize_error(_virtual_error, provider=None, model=model_id)):
            yield _event
        return

    while True:
        tried.append(model_to_try)
        provider_id = None
        try:
            info = _resolve_model(model_to_try)
            provider_id = info.provider_id if info else None
        except Exception:
            pass

        # P7-5: select this attempt's pool connection (see
        # stream_completion). All keys benched/terminal/locked is a
        # guard failure — a dead key is never retried.
        selection = await _select_attempt_connection(
            db, user_id, provider_id, model_to_try)
        guard_exc: BaseException | None = None
        if selection is not None and selection.status == "all_unavailable":
            guard_exc = RuntimeError(selection.describe_unavailable())
            if user_id and provider_id:
                chain.record_scoped_provider_cooldown(
                    user_id, provider_id, reason="all_connections_unavailable")
        elif provider_id:
            try:
                await _guard_provider(chain, provider_id)
            except Exception as exc:  # noqa: BLE001 — guard failure is an attempt failure
                guard_exc = exc

        attempt_error: Any = None
        attempt_error_event: Any = None
        attempt_eligible = False
        attempt_failed = False
        buffered: list[Any] = []

        if guard_exc is not None:
            # The provider cannot serve right now: skippable by
            # construction, no breaker record (D-P326-6: only live
            # provider errors cool a provider down).
            attempt_failed = True
            attempt_eligible = True
            attempt_error = normalize_error(
                guard_exc, provider=provider_id, model=model_to_try)
            if first_failure_kind is None:
                first_raised = guard_exc
                first_failure_kind = "raise"
        else:
            released = False
            succeeded = False
            from .providers.quota_telemetry import (
                reset_attempt_context,
                set_attempt_context,
            )

            _quota_token = set_attempt_context(user_id, provider_id)
            try:
                from .context_efficiency import prompt_cache_kwargs

                async for event in providers.stream_response_events(
                    model_to_try, attempt_messages, db, temperature, max_tokens, reasoning_effort,
                    message_id, request_id,
                    user_id=user_id,
                    **prompt_cache_kwargs(
                        provider_id, user_id or "", model_to_try,
                        attempt_messages,
                        _eff["config"].prompt_cache_affinity),
                    **({"sampling": sampling} if sampling else {}),
                    **({"allow_tools": False} if not allow_tools else {}),
                    **({"tool_names": tool_names} if tool_names is not None else {}),
                    **({"ollama_details": ollama_details} if ollama_details is not None else {}),
                    **({"tool_prompt": tool_prompt} if tool_prompt is not None else {}),
                    **({"reply_media": reply_media} if reply_media else {}),
                    **({"api_key_override": selection.api_key}
                       if selection is not None
                       and selection.status == "selected" else {}),
                ):
                    if not released and event.type == ResponseEventType.MESSAGE_START:
                        buffered.append(event)
                        continue
                    if event.type == ResponseEventType.ERROR and not released:
                        # Failed before any content left the building:
                        # hold the error for the fallback decision —
                        # the buffer is NOT flushed for an error.
                        attempt_failed = True
                        attempt_error_event = event
                        attempt_error = event.error
                        attempt_eligible = is_fallback_eligible(
                            event.error, virtual=virtual_selection)
                        break
                    if not released:
                        # First content-bearing event: flush the buffer.
                        # The answering attempt's message_start carries
                        # the fallback note (D-P326-9) and, when a
                        # routing rule decided the model, the routing
                        # note (P3-34: "why this model").
                        if fallback_info is not None and buffered:
                            for buffered_event in buffered:
                                buffered_event.metadata = {
                                    **(buffered_event.metadata or {}),
                                    "fallback": fallback_info,
                                }
                        if routing_info is not None and buffered:
                            for buffered_event in buffered:
                                buffered_event.metadata = {
                                    **(buffered_event.metadata or {}),
                                    "routing": routing_info,
                                }
                        if budget_ctx.get("warnings") and buffered:
                            for buffered_event in buffered:
                                buffered_event.metadata = {
                                    **(buffered_event.metadata or {}),
                                    "budget_warnings":
                                        budget_ctx["warnings"],
                                }
                        if _eff["report"] and _eff["report"].get("applied") and buffered:
                            for buffered_event in buffered:
                                buffered_event.metadata = {
                                    **(buffered_event.metadata or {}),
                                    "compression": {
                                        k: _eff["report"][k] for k in (
                                            "saved_chars", "saved_est_tokens",
                                            "transforms", "raw_ids")},
                                }
                        for buffered_event in buffered:
                            _cache_events.append(
                                buffered_event.model_dump(mode="json"))
                            yield buffered_event
                        buffered = []
                        released = True
                    if getattr(event, "usage", None) is not None:
                        budget_usage = event.usage
                    if event.type == ResponseEventType.ERROR:
                        # Content already streamed: pass the error
                        # through unchanged — a half-streamed reply
                        # is never restarted on another provider.
                        if provider_id:
                            with contextlib.suppress(Exception):
                                await chain.breakers.get(provider_id).record_failure()
                        await _budget_record(
                            budget_ctx, user_id, status="error",
                            usage=budget_usage, model=model_to_try,
                            provider=provider_id,
                            error_category=getattr(
                                event.error, "category", None))
                        yield event
                        return
                    _cache_events.append(event.model_dump(mode="json"))
                    yield event
                    if event.type == ResponseEventType.MESSAGE_END:
                        succeeded = True
                        break
            except Exception as exc:
                reset_attempt_context(_quota_token)
                if released:
                    # Content already streamed: no fallback, propagate.
                    if provider_id:
                        with contextlib.suppress(Exception):
                            await chain.breakers.get(provider_id).record_failure()
                    raise
                attempt_failed = True
                attempt_error = normalize_error(
                    exc, provider=provider_id, model=model_to_try)
                attempt_eligible = is_fallback_eligible(
                    attempt_error, virtual=virtual_selection)
                if first_failure_kind is None:
                    first_raised = exc
                    first_failure_kind = "raise"
                    first_error_events = _synthetic_error_events(
                        provider_id, model_to_try, attempt_error)
            if not succeeded and not attempt_failed:
                # The provider stream ended with no reply and no error:
                # a failed attempt, not a silent success.
                attempt_failed = True
                attempt_error = normalize_error(
                    RuntimeError("Provider stream ended without a reply"),
                    provider=provider_id, model=model_to_try)
                attempt_eligible = False
                if first_failure_kind is None:
                    first_failure_kind = "raise"
                    first_error_events = _synthetic_error_events(
                        provider_id, model_to_try, attempt_error)
            reset_attempt_context(_quota_token)
            if succeeded:
                if provider_id:
                    await chain.breakers.get(provider_id).record_success()
                    if provider_id in chain.quotas:
                        chain.quotas[provider_id].record()
                if selection is not None:
                    from .providers.key_resolver import record_connection_success

                    await record_connection_success(db, selection)
                await _budget_record(
                    budget_ctx, user_id, status="ok", usage=budget_usage,
                    model=model_to_try, provider=provider_id)
                if _combo_name:
                    from .auto_routing import record_combo_success

                    record_combo_success(user_id, _combo_name, model_to_try)
                # P7-7: store only a pure text/reasoning/usage reply —
                # tool/citation/artifact/media replies are never
                # cached, so a replay cannot re-present a side effect.
                from .context_efficiency import event_payload_cacheable

                _types = [str(e.get("type")) for e in _cache_events]
                _text = "".join(
                    str(e.get("content") or "") for e in _cache_events
                    if e.get("type") == "text_delta")
                if _text and event_payload_cacheable(_types):
                    _efficiency_store(
                        _eff, user_id, model_to_try,
                        {"events": _cache_events, "text": _text})
                if user_id and _eff["config"].prompt_cache_affinity:
                    from .context_efficiency import record_affinity

                    record_affinity(
                        user_id, attempt_messages, model_to_try, provider_id)
                return

        if not attempt_failed:
            return  # pragma: no cover — the loop always fails or succeeds

        # Bookkeeping for a failed pre-content attempt.
        rotate = False
        if provider_id and guard_exc is None:
            with contextlib.suppress(Exception):
                await chain.breakers.get(provider_id).record_failure()
            if attempt_error is not None:
                # P7-5: bench/terminal/lock THIS connection only; a
                # sibling key retries the same model before any
                # cross-provider fallback.
                action = await _record_attempt_outcome(
                    chain, db, selection, provider_id, model_to_try,
                    attempt_error)
                if (action != "failure" and rotations < MAX_KEY_ROTATIONS
                        and selection is not None
                        and await _rotation_available(
                            db, user_id, provider_id, model_to_try,
                            selection.connection_id)):
                    rotate = True
        if attempt_error_event is not None and first_failure_kind is None:
            first_error_events = [*buffered, attempt_error_event]
            first_failure_kind = "events"
        if rotate:
            rotations += 1
            fallback_info = {
                "from_model": model_to_try,
                "from_provider": provider_id,
                "to_model": model_to_try,
                "to_provider": provider_id,
                "key_rotation": True,
                **_fallback_reason(attempt_error),
            }
            continue  # same model, next key in the pool
        if not attempt_eligible or len(set(tried)) - 1 >= MAX_FALLBACK_ATTEMPTS:
            await _budget_record(
                budget_ctx, user_id, status="error", usage=budget_usage,
                model=model_to_try, provider=provider_id,
                error_category=getattr(attempt_error, "category", None))
            if first_failure_kind == "events" and first_error_events is not None:
                for buffered_event in _plain_virtual_failure(first_error_events):
                    yield buffered_event
                return
            raise first_raised  # type: ignore[misc]  # the original error, preserved
        next_model = await _next_fallback_model(
            chain, db, user_id, model_id, tried, holder=holder)
        if next_model is None:
            await _budget_record(
                budget_ctx, user_id, status="error", usage=budget_usage,
                model=model_to_try, provider=provider_id,
                error_category=getattr(attempt_error, "category", None))
            if first_failure_kind == "events" and first_error_events is not None:
                for buffered_event in _plain_virtual_failure(first_error_events):
                    yield buffered_event
                return
            raise first_raised  # type: ignore[misc]  # no fallback exists: original error
        attempt_messages, _relayed = _relay_attempt_messages(
            _eff, attempt_messages, model_to_try, next_model)
        fallback_info = {
            "from_model": model_to_try,
            "from_provider": provider_id,
            "to_model": next_model,
            "to_provider": split_model_id(next_model)[0],
            "context_relay": _relayed,
            **_fallback_reason(attempt_error),
        }
        model_to_try = next_model


# ---------------------------------------------------------------------------
# Ollama lifecycle
# ---------------------------------------------------------------------------

async def list_ollama_models(base_url: str = "http://localhost:11434") -> list[ModelInfo]:
    """Return models from the local Ollama server."""
    from .providers import model_discovery
    return await model_discovery.fetch_ollama_models(base_url)


async def _try_start_ollama() -> None:
    """Attempt to start the Ollama server (kept so tests can patch it here)."""
    from .providers.ollama import _try_start_ollama as _real_try_start_ollama
    await _real_try_start_ollama()


def _cleanup_ollama() -> None:
    """Clean up an auto-started Ollama process on shutdown."""
    from . import providers
    providers.cleanup_ollama()


def __getattr__(name: str) -> Any:
    """Lazy attributes for backward compatibility (tests inspect these)."""
    global _providers_static
    if name == "_providers_static":
        if globals().get("_providers_static") is None:
            from . import providers
            _providers_static = providers.list_providers_static()
        return _providers_static
    if name == "_ollama_start_attempted":
        from .providers.model_discovery import _ollama_start_attempted
        return _ollama_start_attempted
    if name == "_ollama_process":
        from .providers.model_discovery import _ollama_process
        return _ollama_process
    raise AttributeError(f"module 'llm' has no attribute '{name}'")


# ---------------------------------------------------------------------------
# Backward-compatible model-fetch wrappers (old flat-parameter API)
# ---------------------------------------------------------------------------

async def fetch_models_from_provider(  # noqa: PLR0913 — legacy signature
    api_key: str,
    endpoint_url: str,
    provider_id: str,
    provider_label: str,
    auth_type: str = "bearer",
    auth_header_name: str | None = None,
    extra_headers: dict[str, str] | None = None,
    query_key: str | None = None,
    json_path: str = "data",
    id_field: str = "id",
    strip_prefix: str = "",
    name_field: str | None = None,
    description_field: str | None = None,
    timeout_seconds: float = 10.0,
) -> list[dict]:
    """Translate the legacy flat-parameter API onto ProviderConfig-based fetch.

    Returns plain dicts (id/name/provider/litellm_id/...) as before, with
    duplicate raw ids removed.
    """
    from .providers.model_discovery import fetch_models_from_provider as new_fetch_models

    config = ProviderConfig(
        provider_id=provider_id,
        label=provider_label,
        local=False,
        env_key_name=None,
        api_base=endpoint_url,
        model_endpoint=endpoint_url,
        auth_type=auth_type,
        auth_header_name=auth_header_name or "Authorization",
        extra_headers=extra_headers,
        json_path=json_path,
        id_field=id_field,
        strip_prefix=strip_prefix,
        litellm_prefix=f"{provider_id}/",
        name_field=name_field,
        description_field=description_field,
        query_key=query_key,
    )

    models = await new_fetch_models(api_key, config, timeout_seconds=timeout_seconds)

    result = []
    seen_ids: set[str] = set()
    for m in models:
        raw_id = m.model_id if m.model_id else (m.litellm_id or m.id)
        if raw_id in seen_ids:
            continue
        seen_ids.add(raw_id)
        result.append({
            "id": raw_id,
            "name": m.name,
            "provider": provider_id,
            "provider_label": provider_label,
            "description": m.description or "",
            "litellm_id": m.litellm_id,
        })
    return result


async def _fetch_provider_models(provider_id: str, api_key: str) -> list[str]:
    """Return LiteLLM-prefixed model IDs for a provider (legacy API).

    Uses the static provider registry to build the fetch config. Unknown or
    local providers and any fetch failure return an empty list.
    """
    from .providers.model_discovery import fetch_models_from_provider as new_fetch_models

    static = list_providers_static()
    if provider_id not in static:
        return []

    config = registry.get_config(provider_id)
    if config is None or config.local:
        return []

    try:
        models = await new_fetch_models(api_key, config)
    except Exception:  # noqa: BLE001 — callers treat failures as "no models"
        return []

    seen: set[str] = set()
    result = []
    for m in models:
        if m.litellm_id and m.litellm_id not in seen:
            seen.add(m.litellm_id)
            result.append(m.litellm_id)
    return result


__all__ = [
    # Main async API
    "list_models",
    "list_provider_status",
    "default_model_id",
    "stream_completion",
    "stream_response_events",
    "get_db_keys",
    "resolve_api_key",
    "list_providers_static",
    "clear_inaccessible_models",
    # Provider registry
    "registry",
    # Types
    "ModelInfo",
    "ProviderConfig",
    "ProviderStreamChunk",
    # Legacy compatibility
    "CURATED_MODELS",
    "MODELS",
    "PROVIDERS",
    "_inaccessible_models",
    "inaccessible_models",
    # Model discovery
    "fetch_models_from_provider",
    "fetch_ollama_models",
    "cleanup_ollama",
    "_fetch_provider_models",
    # Utilities
    "sanitize_error",
    "_cleanup_ollama",
    "_linked_providers",
]
