"""
Universal AI Provider System - Public Facade

This module provides the main public API for the provider system.
All external code should import from here, not from individual modules.
"""
import asyncio
import json
from collections import OrderedDict
from collections.abc import AsyncGenerator, Callable
from time import monotonic
from typing import Any

from ..http_client import async_client
from backend.config import settings

from ..response_events import (
    Errteamstegory,
    FinishReason,
    ResponseEvent,
    ResponseEventBuilder,
    ResponseEventType,
    normalize_error,
)
# FIX6-SPEED: light tool submodules only at startup. The executor
# (+ hooks) and builtin registry population load at tool-use time
# below; importing them here put ~360 ms of tool machinery on the
# startup path via backend.llm. ``arithmetic_tool`` was imported
# and never used here.
from ..tools.charts import CHART_MIMES, requested_chart_tool
from ..tools.registry import is_tool_retryable
from ..tools.registry import registry as tool_registry
from ..tools.schemas import ToolCall

# Import provider implementations to register them
from . import (
    anthropic,  # noqa: F401
    gemini,  # noqa: F401
    litellm_fallback,  # noqa: F401
    nvidia,  # noqa: F401
    ollama,  # noqa: F401
    openai_compatible,  # noqa: F401
)
from .base import ModelInfo, ProviderConfig
from .deepseek_models import deepseek_chat_slug, deepseek_wire_effort
from .groq_models import groq_gpt_oss_slug
from .inaccessible import (
    clear_inaccessible,
)
from .key_resolver import (
    ConnectionSelection,
    chosen_key_ciphertexts,
    get_db_keys,
    get_static_env_key,
    list_linked_providers,
    record_connection_outcome,
    record_connection_success,
    resolve_api_key,
    select_connection,
)
from .model_discovery import (
    cleanup_ollama,
    fetch_models_from_provider,
    fetch_ollama_models,
    fetch_openrouter_catalog_model,
    openrouter_catalog_slug,
)
from .registry import init_provider_registry, registry
from .resilience import (
    CATALOG_FETCH_TIMEOUT_SECONDS,
    PROVIDER_PROBE_TIMEOUT_SECONDS,
    CircuitBreaker,
    CircuitBreakerRegistry,
    CircuitOpenError,
    CircuitState,
    _backoff_delay,
    breakers,
    is_retryable_error,
    retry_async,
    retry_policy,
)

# Initialize registry on import
_init_done = False
_catalog_models: dict[str, ModelInfo] = {}
_catalog_refresh_revision = 0
_openrouter_catalog_cache: OrderedDict[str, tuple[float, ModelInfo | None]] = OrderedDict()


def get_catalog_model(model_id: str) -> ModelInfo | None:
    """Return model metadata fetched by discovery or by Chat."""
    model = _catalog_models.get(model_id)
    if model is not None:
        return model
    cached = _openrouter_catalog_cache.get(model_id)
    if cached is not None:
        expiry, model = cached
        if expiry > monotonic():
            return model
        _openrouter_catalog_cache.pop(model_id, None)
    return None


async def load_openrouter_catalog_model(model_id: str, db: Any, user_id: str | None = None) -> ModelInfo | None:
    """Fetch catalog metadata once when a saved or API-selected model first sends a Chat."""
    if not openrouter_catalog_slug(model_id):
        return None
    if (model := get_catalog_model(model_id)) is not None:
        return model
    if model_id in _openrouter_catalog_cache:
        return None  # The last lookup failed recently.
    if not (api_key := await resolve_api_key("openrouter", db, user_id=user_id)):
        return None
    revision = _catalog_refresh_revision
    model = await fetch_openrouter_catalog_model(model_id, api_key)
    if revision != _catalog_refresh_revision:
        return get_catalog_model(model_id) or model
    _openrouter_catalog_cache[model_id] = (monotonic() + (300 if model is not None else 15), model)
    _openrouter_catalog_cache.move_to_end(model_id)
    if len(_openrouter_catalog_cache) > 128:
        _openrouter_catalog_cache.popitem(last=False)
    return model


def _mock_provider_config() -> ProviderConfig:
    """The test-only mock provider's config (extracted from
    ``_ensure_initialized`` so the mock can be (un)registered on
    re-evaluation, not only at the one-shot init)."""
    return ProviderConfig(
        provider_id="mock",
        label="Mock",
        local=True,
        env_key_name="",
        api_base="",
        model_endpoint="",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="mock/",
    )


def _reconcile_mock() -> None:
    """Make the mock's registry presence follow the live env.

    P4-B1 (P1-1, P3-16): ``_ensure_initialized`` sampled
    ``mock_enabled()`` once per process, so the mock leaked across env
    toggles in both directions — still registered after the flags were
    unset, and never registered when they were set after init. The
    mock is env state, not process state: register it when enabled and
    absent, unregister it when disabled and present.
    """
    from .mock_provider import MockProvider, mock_enabled

    if mock_enabled() and registry.get_config("mock") is None:
        registry.register(_mock_provider_config(), MockProvider)
    elif not mock_enabled() and registry.get_config("mock") is not None:
        registry.unregister("mock")


def reset_provider_registry() -> None:
    """Test helper: drop every registration and the init flag, so the
    next ``_ensure_initialized()`` re-reads the live env from scratch."""
    global _init_done
    registry.reset()
    _init_done = False


def _ensure_initialized() -> None:
    """Lazy initialization of provider registry."""
    global _init_done
    # P4-B1 (P1-1): also re-init when the registry is empty — a bare
    # registry.reset() must not leave the process with no providers
    # just because the one-shot flag is already set.
    if not _init_done or not registry.get_all_configs():
        init_provider_registry()
        # Register custom provider classes
        from .anthropic import AnthropicProvider
        from .gemini import GeminiProvider
        from .nvidia import NVIDIAProvider
        from .ollama import OllamaProvider
        from .openai_compatible import (
            DeepSeekProvider,
            GroqProvider,
            AzureProvider,
            MistralProvider,
            SmartGatewayProvider,
            OpenAIProvider,
            OpenRouterProvider,
            TogetherProvider,
        )

        # SG-0592 (D-CQ-8): the 10 static ProviderConfig literals used to
        # be re-stated here, duplicating registry._STATIC_PROVIDER_CONFIGS
        # field for field (verified by AST comparison). The configs already
        # live in the registry after init_provider_registry() above, so
        # attach each provider class to its existing config instead of
        # re-stating it. register() with the same config object is a
        # no-op for the config and only adds the class.
        for _provider_id, _provider_class in (
            ("openai", OpenAIProvider),
            ("anthropic", AnthropicProvider),
            ("nvidia", NVIDIAProvider),
            ("together", TogetherProvider),
            ("groq", GroqProvider),
            ("openrouter", OpenRouterProvider),
            ("deepseek", DeepSeekProvider),
            ("mistral", MistralProvider),
            ("gemini", GeminiProvider),
            ("ollama", OllamaProvider),
            ("azure", AzureProvider),
        ):
            _config = registry.get_config(_provider_id)
            if _config is None:  # pragma: no cover - static table always has it
                raise RuntimeError(f"Static provider config missing: {_provider_id}")
            registry.register(_config, _provider_class)
        registry.register(
            ProviderConfig(
                provider_id="gateway",
                label="smart gateway",
                local=True,
                env_key_name="GATEWAY_API_KEY",
                api_base=settings.GATEWAY_BASE_URL,
                model_endpoint=settings.GATEWAY_BASE_URL.rstrip("/") + "/models",
                auth_type="bearer",
                json_path="data",
                id_field="id",
                litellm_prefix="openai/",
            ),
            SmartGatewayProvider
        )
        _init_done = True
    # P4-B1 (P1-1): reconcile the mock against the LIVE env on every
    # call, not just at the one-shot init above — see _reconcile_mock.
    _reconcile_mock()


async def list_models(db: Any, *, incomplete: set[str] | None = None, user_id: str | None = None) -> list[ModelInfo]:
    """Return all selectable models from all linked providers."""
    global _catalog_models, _catalog_refresh_revision
    _ensure_initialized()
    _catalog_refresh_revision += 1
    revision = _catalog_refresh_revision
    incomplete = incomplete if incomplete is not None else set()

    linked = await list_linked_providers(db, user_id=user_id)

    async def _fetch_local() -> list[ModelInfo]:
        try:
            return await fetch_ollama_models(incomplete=incomplete)
        except Exception:
            incomplete.add("ollama")
            return []

    # Cloud providers - fetch concurrently
    async def _fetch_one(pid: str) -> list[ModelInfo]:
        # Mock provider (smoke test): static list, no HTTP, no key.
        if pid == "mock":
            from .mock_provider import mock_enabled, mock_model_info

            return [mock_model_info()] if mock_enabled() else []
        try:
            api_key = await resolve_api_key(pid, db, user_id=user_id)
            config = registry.get_config(pid)
            if not api_key or not config:
                return []
            return await fetch_models_from_provider(api_key, config, incomplete=incomplete)
        except Exception:
            incomplete.add(pid)
            return []

    # Probe local and hosted lists together. Local models keep their display order.
    results = await asyncio.gather(_fetch_local(), *(_fetch_one(pid) for pid in linked))

    # Filter out inaccessible models
    from .inaccessible import is_inaccessible
    models = [model for result in results for model in result if not is_inaccessible(model.litellm_id)]
    if revision == _catalog_refresh_revision:
        listed = {
            model.id: model for model in models
            if model.provider_id == "openrouter"
            or model.context_window is not None
            or model.capabilities.max_output_tokens is not None
            or model.capabilities.temperature_adjustable is not None
        }
        _catalog_models = {
            key: prior for key, prior in _catalog_models.items()
            if prior.provider_id in incomplete and not is_inaccessible(prior.litellm_id)
        }
        _catalog_models.update(listed)
        if "openrouter" not in incomplete:
            _openrouter_catalog_cache.clear()

    return models


# FIX6-SPEED: provider reachability was probed live (one HTTP
# request per linked provider + Ollama) on every boot and every
# routing-status read. Cache 30 s per user, fingerprinted by the
# keys themselves (hashed) so adding/removing a key re-probes at
# once; concurrent callers share one probe round.
_STATUS_CACHE_TTL_SECONDS = 30.0
_status_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_status_inflight: dict[str, asyncio.Task] = {}


def reset_provider_status_cache() -> None:
    """Forget cached reachability (tests)."""
    _status_cache.clear()


async def list_provider_status(db: Any, *, user_id: str | None = None) -> list[dict[str, Any]]:
    """Return only providers currently reachable with keys."""
    _ensure_initialized()
    import hashlib as _hashlib

    from .key_resolver import get_static_env_key as _env_key

    # FIX22-SPEED: fingerprint chosen ciphertexts and decrypt only
    # on a cache miss — a hit used to pay a Fernet decrypt per
    # provider plus full pool-row hydration to earn itself.
    ciphertexts = await chosen_key_ciphertexts(db, user_id=user_id)
    env_keys = {pid: _env_key(pid) for pid in (
        "openai", "anthropic", "nvidia", "together", "groq",
        "openrouter", "deepseek", "mistral", "gemini", "gateway", "azure")}
    material = repr((
        user_id, sorted(ciphertexts.items()),
        sorted((pid, key) for pid, key in env_keys.items() if key),
        settings.OLLAMA_BASE_URL,
    ))
    cache_key = _hashlib.sha256(material.encode()).hexdigest()
    cached = _status_cache.get(cache_key)
    if cached is not None and monotonic() - cached[0] < _STATUS_CACHE_TTL_SECONDS:
        return [dict(row) for row in cached[1]]
    task = _status_inflight.get(cache_key)
    if task is None or task.done():
        keys = await get_db_keys(db, user_id=user_id)
        task = _status_inflight.get(cache_key)
        if task is None or task.done():
            task = asyncio.get_running_loop().create_task(
                _probe_provider_status(keys))
            _status_inflight[cache_key] = task
            task.add_done_callback(
                lambda _t, k=cache_key: _status_inflight.pop(k, None))
    statuses = await asyncio.shield(task)
    if len(_status_cache) >= 8 and cache_key not in _status_cache:
        _status_cache.clear()
    _status_cache[cache_key] = (monotonic(), [dict(r) for r in statuses])
    return [dict(row) for row in statuses]


async def _probe_provider_status(keys: dict[str, str]) -> list[dict[str, Any]]:
    from .model_discovery import _ollama_reachable

    async def probe(pid: str) -> dict[str, str] | None:
        api_key = keys.get(pid) or get_static_env_key(pid)
        if not api_key or not isinstance(api_key, str):
            return None
        config = registry.get_config(pid)
        if config and await _provider_reachable(config, api_key):
            return {"id": pid, "label": config.label, "state": "online"}
        return None

    provider_ids = (
        "openai", "anthropic", "nvidia", "together", "groq",
        "openrouter", "deepseek", "mistral", "gemini", "gateway", "azure",
    )
    local, *results = await asyncio.gather(
        _ollama_reachable(), *(probe(pid) for pid in provider_ids), return_exceptions=True,
    )
    statuses = [{"id": "ollama", "label": "Ollama", "state": "local"}] if local is True else []
    statuses.extend(status for status in results if isinstance(status, dict))
    return statuses


async def _provider_reachable(config: ProviderConfig, api_key: str) -> bool:
    """Check if provider endpoint is reachable with given key."""
    import httpx

    headers = {"Accept": "application/json"}
    if config.auth_type == "bearer":
        headers["Authorization"] = f"Bearer {api_key}"
    elif config.auth_type == "header":
        headers[config.auth_header_name] = api_key
    if config.extra_headers:
        headers.update(config.extra_headers)

    url = config.model_endpoint
    if config.auth_type == "query" and config.query_key:
        url = str(httpx.URL(url).copy_set_param(config.query_key, api_key))

    try:
        async with async_client(timeout=PROVIDER_PROBE_TIMEOUT_SECONDS) as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            return True
    except httpx.HTTPError:
        return False


async def default_model_id(db: Any, *, user_id: str | None = None,
                           models: list[ModelInfo] | None = None) -> str | None:
    """Pick first available model (prefers Ollama).

    P3-28 (#31 open-notebook, ADAPT): a stored auto-assigned language
    default (``provider_role_defaults``) wins when it is still in the
    available list; otherwise the first available model is used, as
    before. Any lookup failure falls back silently — the default must
    never break chat.
    """
    # FIX47-D: callers that already fetched the catalogue (monitor
    # poll, gateway model list) pass it in — deriving the default
    # must not probe every provider a second time. The role-default
    # lookup below is unchanged, so the answer is identical.
    if models is None:
        models = await list_models(db, user_id=user_id)
    if not models:
        return None
    if db is not None and user_id:
        try:
            from sqlalchemy import select as _select

            from backend.models import ProviderRoleDefault

            rows = (await db.execute(_select(ProviderRoleDefault).where(
                ProviderRoleDefault.user_id == user_id,
            ))).scalars().all()
            available = {m.id for m in models}
            for row in rows:
                if row.language_model and row.language_model in available:
                    return row.language_model
        except Exception:  # noqa: BLE001 — fall back to first available
            pass
    return models[0].id


async def _stream_with_resilience(
    provider_id: str,
    stream_factory: Callable[[], AsyncGenerator[Any]],
    *,
    attempts: int | None = None,
    policy: str = "chat_stream",
) -> AsyncGenerator[Any]:
    """Yield provider stream chunks with circuit-breaker guard + retries.

    ``stream_factory`` is a zero-arg callable returning a NEW async generator
    on each call, so a failed attempt can restart the stream from scratch.
    The breaker is guarded once up front (raises :class:`CircuitOpenError`
    while the circuit is open). Attempts and backoff come from the
    per-operation table :data:`resilience.RETRY_POLICIES` (SG-0403);
    ``attempts`` overrides the table (reply-media turns pass 1: media
    completion is non-idempotent and never auto-retried, D-R3). A failed
    attempt is retried only when the error is retryable per the shared
    rule (:func:`resilience.is_retryable_error` — transient failures
    only, and never a 429 carrying a usable ``Retry-After``, which is
    surfaced to the user instead) and no chunk has been yielded yet —
    retrying a partially consumed stream would duplicate content for
    downstream consumers. ``asyncio.CancelledError`` is never retried.
    """
    breaker = breakers.get(provider_id)
    await breaker.guard()

    max_attempts = attempts if attempts is not None else retry_policy(policy).attempts
    backoff = retry_policy(policy)
    yielded_any = False
    for attempt in range(max_attempts):
        try:
            async for chunk in stream_factory():
                yielded_any = True
                yield chunk
        except asyncio.CancelledError:
            breaker.release_probe_now()  # FIX9-CHAT: never wedge half-open
            raise
        except Exception as exc:
            failure = normalize_error(exc, provider=provider_id)
            if failure.category in {
                Errteamstegory.AUTHENTICATION_ERROR, Errteamstegory.QUOTA_EXCEEDED,
                Errteamstegory.RATE_LIMIT, Errteamstegory.MODEL_NOT_FOUND,
            }:
                # An account or model limit confirms that the provider is reachable.
                await breaker.record_success()
            else:
                await breaker.record_failure()
            if yielded_any or attempt >= max_attempts - 1 or not is_retryable_error(exc, provider_id):
                raise
            await asyncio.sleep(_backoff_delay(attempt, backoff.base_delay, backoff.max_delay))
        else:
            await breaker.record_success()
            return


class InvalidModelIdError(ValueError):
    """The requested model id cannot name a provider model.

    FIX17-BACKEND: a typed refusal so routes can answer a plain
    422 ("pick a model") instead of dressing a client-input
    problem as a 502/503 provider failure. Still a ValueError,
    so existing broad handlers keep working.
    """


async def stream_completion(
    model_id: str,
    messages: list[dict],
    db: Any,
    temperature: float = 0.7,
    max_tokens: int | None = None,
    reasoning_effort: str | None = None,
    *,
    user_id: str | None = None,
    api_key_override: str | None = None,
    tools: list[dict] | None = None,
    tool_choice: Any = None,
    sampling: dict[str, Any] | None = None,
    prompt_cache_key: str | None = None,
    prompt_cache_system: bool = False,
) -> AsyncGenerator[str]:
    """Stream completion from the appropriate provider.

    ``api_key_override`` is the pool connection ``llm.py`` selected
    for this attempt (P7-5); without it the healthy pool key (or
    env) is resolved here, model-lockout aware.
    """
    _ensure_initialized()

    # Resolve which provider this model belongs to
    provider_id, litellm_id = _resolve_model(model_id)

    # Get API key
    api_key = api_key_override or await resolve_api_key(
        provider_id, db, user_id=user_id, model_id=model_id)

    # Get provider class
    provider_class = registry.get_provider_class(provider_id)
    if not provider_class:
        # Fallback to LiteLLM
        from .litellm_fallback import LiteLLMProvider
        provider = LiteLLMProvider(registry.get_config(provider_id) or ProviderConfig(
            provider_id=provider_id, label=provider_id, local=False,
            env_key_name=None, api_base="", model_endpoint="",
            json_path="", id_field="", litellm_prefix=""
        ))
    else:
        config = registry.get_config(provider_id)
        if not config:
            raise InvalidModelIdError(f"Unknown provider: {provider_id}")
        # Pass API key to provider constructor for validation
        provider = provider_class(config, api_key)

    # Stream with circuit-breaker guard + retry on retryable errors.
    # Default-arg binding captures the kwargs by value: the factory is
    # invoked later (and possibly more than once) by _stream_with_resilience.
    _kwargs = {
        "model_id": model_id,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "reasoning_effort": reasoning_effort,
        "api_key": api_key,
    }
    # P7-4 gateway pass-through: caller tools are the caller's to
    # execute; providers that support tools forward them, the rest
    # ignore the kwarg (their stream_completion takes **kwargs).
    if tools:
        _kwargs["tools"] = tools
    if tool_choice is not None:
        _kwargs["tool_choice"] = tool_choice
    if sampling:
        _kwargs["sampling"] = sampling
    # P7-7 prompt-cache affinity: only providers with explicit support
    # receive these (llm.py decides); the rest never see the kwargs.
    if prompt_cache_key:
        _kwargs["prompt_cache_key"] = prompt_cache_key
    if prompt_cache_system:
        _kwargs["prompt_cache_system"] = True
    async for chunk in _stream_with_resilience(
        provider_id,
        lambda _kw=_kwargs: provider.stream_completion(**_kw),
    ):
        yield chunk


def _resolve_model(model_id: str) -> tuple[str, str]:
    """Parse app-side model ID (provider::litellm_id) into components."""
    if not isinstance(model_id, str) or not model_id.strip() \
            or any(ch.isspace() for ch in model_id):
        raise InvalidModelIdError(f"Invalid model ID format: {model_id}")
    if "::" not in model_id:
        if model_id.startswith("ollama:") and (name := model_id.removeprefix("ollama:")):
            return "ollama", f"ollama/{name}"
        raise InvalidModelIdError(f"Invalid model ID format: {model_id}")
    provider_id, litellm_id = model_id.split("::", 1)
    if not provider_id or not litellm_id:
        raise InvalidModelIdError(f"Invalid model ID format: {model_id}")
    # RY-F: Ollama ids exist in two shapes — catalogue
    # ollama::ollama/<name> and the ollama::<name> shape llm.py
    # itself mints. Chat tolerated both; the agent adapter passed
    # the bare name to litellm, which failed "provider NOT
    # provided" and surfaced as a generic Sangam error. Normalise
    # here so every surface calls the same model.
    if provider_id == "ollama" and not litellm_id.startswith(
            ("ollama/", "ollama_chat/")):
        litellm_id = f"ollama/{litellm_id}"
    if provider_id == "mock":
        from .mock_provider import mock_enabled

        if not mock_enabled():
            raise InvalidModelIdError(
                "The mock provider requires explicit test mode.")
    return provider_id, litellm_id


def list_providers_static() -> dict[str, dict]:
    """Return provider metadata without exposing keys.

    ``env_key_set`` reflects *actual* availability of a key in the
    environment — not just whether a config slot exists — so the
    Settings UI correctly shows only linked providers.
    """
    _ensure_initialized()
    from .mock_provider import mock_enabled

    return {
        pid: {
            "label": cfg.label,
            "local": cfg.local,
            "env_key_set": bool(get_static_env_key(pid)),
        }
        for pid, cfg in registry.get_all_configs().items()
        if pid != "mock" or mock_enabled()
    }


def clear_inaccessible_models() -> int:
    """Clear the inaccessible model cache."""
    return clear_inaccessible()

MAX_TOOL_ROUNDS = 10

# P9-AGENT-LIVE chat approval gate: in chat, ordinary writes run
# live and visibly (activity card + undo), but delete / publish /
# spend actions wait for the user's Allow in the approval strip —
# the same tray the agent loop uses. There is no email-send tool.
CHAT_APPROVAL_TOOLS = frozenset({
    "calendar_delete_event",  # delete
    "publish_artifact",  # publish (external)
    "speak_text", "generate_image", "render_motion_scene",  # spend
    # P10-AGENT: every delete + turning an automation on/off
    # (schedule/spend) waits for the same Allow. Ordinary creates/
    # updates run live with undo; email still has no send tool.
    "delete_note", "delete_artifact", "delete_automation",
    "delete_life_entry", "set_automation_enabled",
    # P47-WORKFLOW-AGENT: editing a possibly-live flow, activating,
    # deleting, running and step-testing (spend/send) wait for
    # Allow. Creating a draft (off) and reading run live.
    "update_workflow", "set_workflow_enabled", "delete_workflow",
    "run_workflow", "test_workflow_node",
    # P48-UNDO: undo deletes/restores saved work — Allow first.
    "undo_action",
    # P48-DELEGATE: delegating spends model budget — Allow first.
    # Cancelling is deliberately absent: stopping spend never waits.
    "delegate_to_agent",
    # P48-NIGHT: queueing overnight work inside a budget cap is
    # schedule + spend — waits for Allow.
    "queue_for_night",
    # P50-JARVIS: changing telling rules (silencing Sangam, or
    # letting it speak urgent things) waits for Allow.
    # Cancelling a night task is deliberately absent: stopping
    # queued spend never waits (cancel_delegation precedent).
    "set_telling_preferences",
    # P51-JARVIS: editing a possibly-live automation and running
    # one now (spend) wait for Allow (update/run_workflow
    # precedent). History/extensions reads run live.
    "update_automation", "run_automation_now",
    # P51-E: shell/code/git tools are ask-tier in the
    # permission matrix but were missing here, so in chat they ran
    # live with no Allow — and a shell command can delete, publish,
    # spend or send mail, bypassing every gate above (and undo:
    # none of these is journalled). They wait for Allow like the
    # agent loop. Ordinary creates/updates with undo still run live.
    "run_bash", "execute_code", "git_commit",
    # P51B5-C: switching the default model can move every
    # later chat onto a paid provider — ask-tier in the agent
    # loop and tap-only by voice, but it ran live in chat.
    "switch_model",
    # (write_file/edit_file stay live: workspace-confined and
    # journalled for undo; email reads/draft stay live: a draft
    # never sends. Shell/code/git have no undo.)
})


def _event_arguments(arguments):
    """Tool arguments as shown/persisted, never as executed.

    P51-E: TOOL_START/DELTA carried raw arguments into the SSE
    stream and the saved reply's tool evidence, so a secret the
    model put in a command (``--token=…``, ``api_key: …``) was
    stored verbatim in chat history. The approval tray already
    scrubs its preview; the event now uses the same scrubber
    (which also bounds size, so a megabyte write_file body no
    longer rides the stream/history whole). Execution still
    receives the original arguments.
    """
    try:
        from backend.agent_runtime.approval import _redact_preview

        return _redact_preview(arguments)
    except Exception:  # noqa: BLE001 — display copy only
        return {}


def _event_text(text):
    """Tool result/error text for the stream + saved evidence.

    The model's own copy stays raw (it must reason on the real
    output); the copy shown and persisted is secret-scrubbed, so
    a key read from a file or echoed by a command is not stored
    in chat history. Ordinary output is unchanged.
    """
    if not isinstance(text, str) or not text:
        return text
    try:
        from backend.agent_runtime.approval import _scrub_preview_text

        return _scrub_preview_text(text)
    except Exception:  # noqa: BLE001 — display copy only
        return text


def _event_data(data, _depth=0):
    """Result ``data`` for the stream: secret-named keys and
    secret-shaped strings scrubbed, structure/values otherwise
    intact (media ids, chart rows the UI needs)."""
    if _depth > 8:
        return "[...]"
    if isinstance(data, dict):
        try:
            from backend.agent_runtime.approval import _is_secret_key
        except Exception:  # noqa: BLE001
            return data
        return {
            key: ("[redacted]" if _is_secret_key(str(key))
                  else _event_data(value, _depth + 1))
            for key, value in data.items()
        }
    if isinstance(data, (list, tuple)):
        return [_event_data(value, _depth + 1) for value in data]
    if isinstance(data, str):
        return _event_text(data)
    return data


async def _chat_approval(tool_call, *, db, user_id) -> bool:
    """Wait for the user's decision on one gated chat tool call.

    A stored allow_always choice skips asking; deny/timeout returns
    False and the call never executes. Only signed-in chat is gated
    (no user = no tray to ask in; owner-scoped handlers refuse).
    """
    # P47-SURFACE-SETTINGS: ordinary settings run live with undo,
    # but a sensitive key (LAN reach, privacy, spend cap, approval
    # rules) waits for the same Allow. The key is resolved through
    # the manifest aliases so "phone pairing" cannot slip past.
    sensitive_setting = False
    if tool_call.name == "set_setting":
        try:
            from backend.capability_manifest import (
                SENSITIVE_SETTINGS,
                resolve_setting_key,
            )

            # FIX5-JARVIS: the executor repairs argument-name
            # spellings ("Key", "key_", "KEY") to "key" AFTER this
            # gate, so reading only arguments["key"] let a weak
            # model's spelling slip a sensitive key past Allow.
            # Judge every spelling the repair would accept.
            import re as _re

            raw_args = tool_call.arguments or {}
            key_value = ""
            for arg_name, arg_value in raw_args.items():
                if _re.sub(r"[^a-z0-9]", "", str(arg_name).lower()) == "key":
                    key_value = str(arg_value or "")
                    break
            resolved = resolve_setting_key(key_value)
            sensitive_setting = resolved in SENSITIVE_SETTINGS
        except Exception:  # noqa: BLE001 — unknown key: handler refuses
            sensitive_setting = False
    # P51B3-C: ordinary file writes run live because they are
    # journalled for undo — but a secret/persistence path (.env,
    # .npmrc, .git/hooks/*) is never snapshotted, so overwriting
    # it was a silent, unrecoverable delete. Those wait for Allow
    # like a delete, and allow_always for ordinary writes does
    # not cover them (the sensitive-setting rule). Argument-name
    # spellings are judged like the set_setting key above.
    if tool_call.name in ("write_file", "edit_file"):
        try:
            import re as _re

            from backend.permission_policy import is_secret_file_path  # noqa: PLC0415

            for arg_name, arg_value in (
                    tool_call.arguments or {}).items():
                if _re.sub(r"[^a-z0-9]", "",
                           str(arg_name).lower()) == "path":
                    sensitive_setting = sensitive_setting or \
                        is_secret_file_path(str(arg_value or ""))
                    break
        except Exception:  # noqa: BLE001 — handler confines the path
            pass
    if not user_id:
        return True
    # RAC-A: SB-07 in chat too — a dynamic MCP/OpenAPI tool that
    # is not safe read-only asks for this exact call (the agent
    # loop already did; chat ran mcp_db_drop_table /
    # mcp_fs_write_file unasked, and allow_always covered them).
    try:
        from backend.permission_policy import dynamic_tool_tier

        dynamic_tier = dynamic_tool_tier(tool_call.name)
    except Exception:  # noqa: BLE001 — fail closed on dynamic names
        dynamic_tier = ("caution" if isinstance(tool_call.name, str)
                        and tool_call.name.startswith(
                            ("api_", "mcp_")) else None)
    dynamic_ask = dynamic_tier in ("confirm", "caution")
    gated = (tool_call.name in CHAT_APPROVAL_TOOLS
             or sensitive_setting or dynamic_ask)
    # FIX5-REL per-tool semantics: the stored choice is read for
    # EVERY tool, not only gated ones. Before, deny_always / ask on
    # a non-gated tool was silently ignored in chat (the code-agent
    # path honoured it), so "never" did not mean never. And
    # allow_always on set_setting no longer covers sensitive keys:
    # that grant was for ordinary settings, never a blanket for
    # LAN reach / spend / approval rules.
    choice = None
    try:
        from backend.permission_policy import load_tool_choice

        choice = await load_tool_choice(db, user_id, tool_call.name)
    except Exception:  # noqa: BLE001 — unreadable choice: gate decides
        choice = None
    if choice == "deny_always":
        # P19-AUTO-AGENT: a saved denial is a denial. Asking
        # anyway let one Allow click override the user's stored
        # "never" for a delete/publish/spend tool.
        return False
    # SB-01 never-Always floor: delete/publish/spend/send ask for
    # this exact call even with a stored allow_always.
    from backend.effect_kernel import is_never_always

    # RZ-A: shared-folder writes ask every time in chat too.
    _workspace_root = None
    if tool_call.name in ("write_file", "edit_file"):
        try:
            from backend.tools.builtin import _get_workspace_root

            _workspace_root = str(_get_workspace_root())
        except Exception:  # noqa: BLE001 — kernel asks instead
            _workspace_root = None
    floor = is_never_always(tool_call.name, tool_call.arguments,
                            _workspace_root)
    if choice == "allow_always" and not sensitive_setting \
            and not floor and not dynamic_ask:
        return True
    if not gated and not floor and choice != "ask":
        return True
    import os

    from backend.agent_runtime.approval import CHANNEL

    # RZ-E (judge A3): server-built diff preview at the gate —
    # the tray card shows the real before/after (bounded,
    # secret excluded) before Allow/Deny.
    file_change = None
    if tool_call.name in ("write_file", "edit_file"):
        try:
            from backend.tools.builtin import file_change_preview

            file_change = await file_change_preview(
                tool_call.name, tool_call.arguments,
                owner_id=user_id)
        except Exception:  # noqa: BLE001 — preview never blocks the gate
            file_change = None
    item = CHANNEL.defer("", tool_call.name, args=tool_call.arguments,
                         call_id=tool_call.id, owner_id=user_id,
                         file_change=file_change)
    try:
        from backend.run_events import publish_run_event

        publish_run_event(user_id, "approvals_changed", approval_id=item.id)
    except Exception:  # noqa: BLE001 — strip poll is the fallback
        pass
    try:
        timeout = float(
            os.environ.get("SANGAM_CHAT_APPROVAL_TIMEOUT_S", "120"))
    except (TypeError, ValueError):
        timeout = 120.0
    import math

    if not math.isfinite(timeout) or timeout <= 0:
        timeout = 120.0
    timeout = min(timeout, 3600.0)
    waited = 0.0
    try:
        while waited < timeout:
            current = CHANNEL.get(item.id)
            if current is None or current.status != "pending":
                return bool(current and current.status == "approved")
            await asyncio.sleep(0.25)
            waited += 0.25
    except asyncio.CancelledError:
        # FIX26-SEC: a cancelled chat turn left its approval pending
        # in the tray/telling — the owner could later Allow a call
        # nobody was waiting for, and the record said approved for
        # work that never ran. Close it as denied, then propagate.
        CHANNEL.decide(item.id, False, source="chat",
                       reason="approval cancelled", owner_id=user_id,
                       filter_owner=True)
        raise
    # FIX26-SEC: an Allow landing after the last poll but before
    # this timeout claim was reported as a denial (the code-agent
    # gate learned this in P22; the chat tray had not). The decide
    # is exactly-once: if it loses, the recorded decision stands.
    result = CHANNEL.decide(item.id, False, source="chat",
                            reason="approval timed out",
                            owner_id=user_id, filter_owner=True)
    if result.get("ok"):
        return False
    current = CHANNEL.get(item.id)
    return bool(current and current.status == "approved")

DEFAULT_TOOL_TIMEOUT = 30.0

async def stream_response_events(
    model_id: str,
    messages: list[dict],
    db: Any,
    temperature: float | None = 0.7,
    max_tokens: int | None = None,
    reasoning_effort: str | None = None,
    message_id: str | None = None,
    request_id: str | None = None,
    *,
    user_id: str | None = None,
    sampling: dict[str, float | int] | None = None,
    allow_tools: bool = True,
    tool_names: list[str] | None = None,
    ollama_details: dict | None = None,
    tool_prompt: str | None = None,
    reply_media: str | None = None,
    api_key_override: str | None = None,
    prompt_cache_key: str | None = None,
    prompt_cache_system: bool = False,
) -> AsyncGenerator[ResponseEvent]:
    """Stream canonical Sangam response events with tool execution support."""
    _ensure_initialized()
    provider_id, litellm_id = _resolve_model(model_id)
    # P7-5: llm.py selects the pool connection per attempt and passes
    # its key; direct callers resolve the healthy pool key here.
    api_key = api_key_override or await resolve_api_key(
        provider_id, db, user_id=user_id, model_id=model_id)
    provider_class = registry.get_provider_class(provider_id)
    if not provider_class:
        from .litellm_fallback import LiteLLMProvider
        provider = LiteLLMProvider(registry.get_config(provider_id) or ProviderConfig(
            provider_id=provider_id, label=provider_id, local=False,
            env_key_name=None, api_base="", model_endpoint="",
            json_path="", id_field="", litellm_prefix=""
        ))
    else:
        config = registry.get_config(provider_id)
        if not config:
            raise InvalidModelIdError(f"Unknown provider: {provider_id}")
        provider = provider_class(config, api_key)
    claude_native = provider_id == "anthropic" and bool(anthropic.anthropic_chat_efforts(litellm_id))
    deepseek_native = provider_id == "deepseek" and deepseek_chat_slug(litellm_id) is not None
    groq_native = provider_id == "groq" and groq_gpt_oss_slug(litellm_id) is not None
    usage_may_follow_finish = groq_native or provider_id in {"openai", "openrouter", "mistral", "deepseek"}
    # P9-AGENT-LIVE: no provider is excluded from tools by name —
    # Mistral included. Capability (below) decides the path: native
    # tool calling, or the structured fallback.
    if tool_names == [] or reply_media or (
        deepseek_native and deepseek_wire_effort(reasoning_effort) != "none"
    ):
        allow_tools = False
    last_user_msg = tool_prompt if tool_prompt is not None else next(
        (msg.get("content") or "" for msg in reversed(messages) if msg.get("role") == "user"), "",
    )
    chart_name = requested_chart_tool(last_user_msg) if allow_tools and isinstance(last_user_msg, str) else None
    if tool_names is not None and chart_name not in tool_names:
        chart_name = None
    model_info = get_catalog_model(model_id) if allow_tools and provider_id == "openrouter" else None
    if provider_id == "ollama" and allow_tools and ollama_details is None:
        ollama_details = await ollama.read_ollama_chat_details(model_id)
    local_tools = provider_id == "ollama" and ollama.ollama_chat_capabilities(ollama_details or {}).tools
    needs_tool_discovery = (
        allow_tools and not (claude_native or deepseek_native)
        and provider_id != "ollama" and model_info is None
    )
    # Fast path: ask only THIS provider for its models. The old code called
    # the full list_models(db) here, which refreshes every provider including
    # Ollama (auto-start retries ≈ 11s when Ollama is down) — stalling the
    # first token of every chat stream on an unrelated provider.
    if needs_tool_discovery:
        try:
            own_models = await provider.list_models(api_key)
            for m in own_models or []:
                if m.id == model_id:
                    model_info = m
                    break
        except Exception:
            pass
    if model_info is None and needs_tool_discovery:
        # Fallback: full cross-provider listing (slow, but complete).
        models = await list_models(db, user_id=user_id)
        for m in models:
            if m.id == model_id:
                model_info = m
                break
    builder = ResponseEventBuilder(
        provider=provider_id,
        model=model_id,
        message_id=message_id,
        request_id=request_id,
    )
    yield builder.message_start()
    collected_text = ""
    # P46-CHAT: prose already streamed on the structured-fallback
    # path (directive tail held back — see streamable_prefix).
    fallback_emitted = ""
    collected_reasoning = ""
    tool_round = 0
    fallback_repair_used = False  # P10-AGENT: one bounded repair round
    current_messages = messages
    standard_tools = claude_native or deepseek_native or local_tools or bool(
        model_info and model_info.capabilities and model_info.capabilities.tools
    )
    if allow_tools:
        # FIX6-SPEED: builtin tools used to register as a side
        # effect of importing backend.tools at startup; register
        # them now, on the first tool-capable turn (idempotent,
        # import-cached after the first call).
        from ..tools import builtin as _builtin_tools  # noqa: F401
    while tool_round < MAX_TOOL_ROUNDS:
        tools = None
        # P9-AGENT-LIVE structured fallback state for this round: a
        # model without native tool calling gets the offered tools as
        # a system instruction and answers with a sangam-tool
        # directive, executed through the same executor/events.
        fallback_tools: list[dict] | None = None
        round_messages = current_messages
        if chart_name and standard_tools and not (
            claude_native and any(message.get("content_parts") for message in current_messages)
        ):
            from backend.tools.schemas import tool_definition_to_openai_function

            tools = [tool_definition_to_openai_function(tool) for tool in tool_registry.get_enabled()
                     if tool.name == chart_name] or None
        elif not chart_name and allow_tools:
            enabled_tools = [
                tool for tool in tool_registry.get_enabled()
                if tool.name not in CHART_MIMES
                and (tool_names is None or tool.name in tool_names)
            ]
            if enabled_tools and last_user_msg:
                from backend.response_intelligence import analyze_request, capability_decide
                try:
                    # Retrieved documents, web results and tool output never select tools.
                    guidance = await analyze_request(
                        messages=[{"role": "user", "content": last_user_msg}],
                        model_id=model_id,
                        temperature=temperature,
                        chat_id=None,  # Could be enhanced with actual chat_id
                        db=db,
                    )
                    # Run Phase 7 capability decision
                    decision = capability_decide(
                        user_message=last_user_msg,
                        enabled_tools=enabled_tools,
                        guidance=guidance,
                    )
                    from backend.tools.schemas import tool_definition_to_openai_function
                    offered = [tool_definition_to_openai_function(t) for t in decision.filtered_tools]
                    if standard_tools:
                        tools = offered or None
                    elif decision.tool_requirement == "required" and offered:
                        # No native tool calling: structured fallback.
                        # Only for an explicit action request — plain
                        # chat with a chat-only model stays plain chat.
                        fallback_tools = offered
                        from backend.tools.structured_fallback import fallback_instruction

                        round_messages = [
                            {"role": "system",
                             "content": fallback_instruction(offered)},
                            *current_messages,
                        ]
                except Exception:
                    tools = None
                    fallback_tools = None
        # Each tool round gets a fresh stream, guarded by the circuit breaker
        # and retried on retryable errors. Default-arg binding captures the
        # round's messages/tools by value for the (possibly repeated) factory.
        provider_stream = _stream_with_resilience(
            provider_id,
            lambda _msgs=round_messages, _tools=tools: provider.stream_completion(
                model_id=litellm_id,
                messages=_msgs,
                temperature=temperature,
                max_tokens=max_tokens,
                reasoning_effort=reasoning_effort,
                api_key=api_key,
                tools=_tools,
                **({"include_metadata": True} if provider_id in {"anthropic", "gemini"} else {}),
                **({"sampling": sampling} if sampling else {}),
                **({"ollama_details": ollama_details} if provider_id == "ollama" and ollama_details is not None else {}),
                **({"reply_media": reply_media} if reply_media else {}),
                **({"prompt_cache_key": prompt_cache_key} if prompt_cache_key else {}),
                **({"prompt_cache_system": True} if prompt_cache_system else {}),
            ),
            attempts=1 if reply_media else 3,
            policy="response_events_stream",
        )
        accumulated_tool_calls = {}
        finish = None
        finish_metadata = None
        usage = None
        native_assistant_blocks = None
        try:
            async for chunk in provider_stream:
                if chunk.usage:
                    usage = chunk.usage
                if chunk.text:
                    collected_text += chunk.text
                    if not fallback_tools:
                        for e in builder.text_delta(chunk.text): yield e
                    else:
                        # P46-CHAT: stream prose live; hold back only
                        # a possible directive tail.
                        from backend.tools.structured_fallback import (
                            streamable_prefix,
                        )

                        piece = streamable_prefix(
                            collected_text, fallback_emitted)
                        if piece:
                            fallback_emitted += piece
                            for e in builder.text_delta(piece): yield e
                if chunk.reasoning:
                    collected_reasoning += chunk.reasoning
                    for e in builder.reasoning_delta(chunk.reasoning): yield e
                if allow_tools and chunk.tool_calls:
                    for position, tc in enumerate(chunk.tool_calls):
                        idx_tc = tc.get("index", position)
                        # Handle both string (OpenAI streaming) and dict (Ollama) arguments
                        raw_args = tc.get("function", {}).get("arguments") or ""
                        if isinstance(raw_args, dict):
                            raw_args = json.dumps(raw_args)
                        if idx_tc not in accumulated_tool_calls:
                            accumulated_tool_calls[idx_tc] = {
                                "id": tc.get("id"),
                                "type": tc.get("type", "function"),
                                "function": {
                                    "name": tc.get("function", {}).get("name"),
                                    "arguments": raw_args,
                                },
                            }
                        else:
                            accumulated_tool_calls[idx_tc]["function"]["arguments"] += raw_args
                if chunk.citations:
                    for citation in chunk.citations:
                        yield builder.event(ResponseEventType.CITATION, content=citation.get("text", ""), metadata=citation)
                if chunk.artifacts:
                    for artifact in chunk.artifacts:
                        kind = artifact.get("type")
                        data_url = artifact.get("url") or artifact.get("content")
                        if kind in ("image", "audio") and isinstance(data_url, str) and data_url.startswith("data:"):
                            yield builder.media_start(kind, {"filename": artifact.get("filename")})
                            yield builder.media_end(data_url)
                            continue
                        yield builder.event(ResponseEventType.ARTIFACT_START, content=artifact.get("content", ""), metadata=artifact)
                        if artifact.get("delta"):
                            yield builder.event(ResponseEventType.ARTIFACT_DELTA, content=artifact.get("delta"), metadata=artifact)
                        yield builder.event(ResponseEventType.ARTIFACT_END, content=artifact.get("content", ""), metadata=artifact)
                if chunk.tool_results:
                    for tool_result in chunk.tool_results:
                        # SG-0378 (D-CR-7): a failed call to a known,
                        # enabled, read-only tool is manually retryable
                        # from Chat; anything else never carries the flag.
                        _failed = bool(tool_result.get("is_error") or tool_result.get("error"))
                        yield builder.event(ResponseEventType.TOOL_RESULT, content=_event_text(tool_result.get("content", "")), metadata={"tool_call_id": tool_result.get("tool_call_id"), "name": tool_result.get("name"), "error": _event_text(tool_result.get("error")), "is_error": tool_result.get("is_error", False), **({"retryable": True} if _failed and is_tool_retryable(tool_result.get("name")) else {})})
                if chunk.finish_reason:
                    finish = chunk.finish_reason
                    finish_metadata = chunk.metadata
                    native_assistant_blocks = chunk.native_assistant_blocks
                    # These API streams can report usage after the finish reason.
                    if not usage_may_follow_finish or usage is not None:
                        break
                elif finish is not None and usage is not None:
                    break
        except Exception as e:
            # Stream error - emit ERROR event and end
            if builder._text_open:
                yield builder.text_end()
            if builder._reasoning_open:
                yield builder.reasoning_end()
            yield builder.error(normalize_error(e, provider=provider_id, model=model_id))
            return
        if fallback_tools and collected_text:
            from backend.tools.structured_fallback import (
                attempted_directive,
                parse_tool_directives,
            )

            offered_names = {entry["function"]["name"]
                             for entry in fallback_tools}
            directives, cleaned = parse_tool_directives(
                collected_text, offered_names)
            # P46-CHAT: prose before the directive already streamed;
            # emit only the part of the cleaned text not yet shown.
            remainder = (cleaned[len(fallback_emitted):]
                         if cleaned.startswith(fallback_emitted) else "")
            if directives:
                if remainder:
                    for e in builder.text_delta(remainder): yield e
                fallback_emitted = cleaned
                accumulated_tool_calls = {
                    index: {
                        "id": f"fallback-{tool_round}-{index}",
                        "type": "function",
                        "function": {
                            "name": directive["name"],
                            "arguments": json.dumps(directive["arguments"]),
                        },
                    }
                    for index, directive in enumerate(directives)
                }
                finish = FinishReason.TOOL
                collected_text = cleaned
            elif (not fallback_repair_used
                    and tool_round < MAX_TOOL_ROUNDS - 1
                    and attempted_directive(collected_text)):
                # P10-AGENT: the model tried a directive but it could
                # not be read even after syntactic repair. Give it ONE
                # bounded repair round with the exact format restated,
                # instead of a dead end. The malformed block was never
                # shown to the user (the directive tail is held back;
                # P46-CHAT prose before it already streamed).
                fallback_repair_used = True
                if usage:
                    yield builder.usage(usage)
                current_messages = [
                    *current_messages,
                    {"role": "assistant", "content": collected_text},
                    {"role": "user", "content": (
                        "[Your sangam-tool block could not be read. "
                        "Reply with exactly one block like:\n"
                        "```sangam-tool\n"
                        '{"tool": "<tool name>", "arguments": {...}}\n'
                        "```\nValid JSON only: double quotes, no "
                        "trailing commas, numbers unquoted, exactly "
                        "the argument names listed.]")},
                ]
                collected_text = ""
                fallback_emitted = ""
                tool_round += 1
                continue
            else:
                visible = cleaned or (
                    "I couldn't do that action with this model."
                    if attempted_directive(collected_text) else "")
                tail = (visible[len(fallback_emitted):]
                        if visible.startswith(fallback_emitted) else visible)
                if tail:
                    for e in builder.text_delta(tail): yield e
                fallback_emitted = visible
                collected_text = visible
        if usage:
            yield builder.usage(usage)
        if finish is not None and (finish != FinishReason.TOOL or not allow_tools):
            if builder._text_open:
                yield builder.text_end()
            if builder._reasoning_open:
                yield builder.reasoning_end()
            yield builder.message_end(finish, metadata=finish_metadata)
            return
        if claude_native and (finish == FinishReason.TOOL or accumulated_tool_calls):
            if builder._text_open:
                yield builder.text_end()
            if builder._reasoning_open:
                yield builder.reasoning_end()
            offered_names = {entry["function"]["name"]
                             for entry in (tools or fallback_tools or ())}
            if (finish != FinishReason.TOOL or not tools or not native_assistant_blocks or not accumulated_tool_calls
                    or any(call.get("function", {}).get("name") not in offered_names
                           for call in accumulated_tool_calls.values())):
                yield builder.error(normalize_error(
                    RuntimeError("Claude did not return a valid tool continuation"),
                    provider=provider_id, model=model_id,
                ))
                return
        if accumulated_tool_calls:
            tool_calls_to_execute = []
            offered_names = {entry["function"]["name"]
                             for entry in (tools or fallback_tools or ())}
            import json as _json
            for tc_data in accumulated_tool_calls.values():
                if not tc_data.get("id") or not tc_data.get("function", {}).get("name"):
                    continue
                # Parse accumulated arguments string to dict
                args_str = tc_data["function"].get("arguments", "") or "{}"
                # P10-AGENT: weaker models emit trailing commas /
                # single quotes in native arguments too — parse
                # tolerantly; unparseable stays {} and validation
                # teaches the retry. Never a guessed value.
                from backend.tools.structured_fallback import (
                    parse_arguments_json,
                )

                args_dict = parse_arguments_json(args_str)
                name = tc_data["function"]["name"]
                if name not in offered_names:
                    continue
                tool_call = ToolCall(id=tc_data["id"], name=name, arguments=args_dict)
                tool_calls_to_execute.append(tool_call)
            if not tool_calls_to_execute:
                yield builder.error(normalize_error(
                    RuntimeError("The model requested an unavailable tool"),
                    provider=provider_id, model=model_id,
                ))
                return
            for tool_call in tool_calls_to_execute:
                meta = {"tool_call_id": tool_call.id, "name": tool_call.name}
                yield builder.event(
                    ResponseEventType.TOOL_START, metadata={**meta, "arguments": _event_arguments(tool_call.arguments)},
                )
                yield builder.event(
                    ResponseEventType.TOOL_INPUT_DELTA, metadata={**meta, "arguments": _event_arguments(tool_call.arguments)},
                )
                yield builder.event(ResponseEventType.TOOL_END, metadata=meta)
            # D-AB-2 (SG-0268/SG-0269): the planner is the execution
            # mechanism now — groups run in order, calls inside a
            # group concurrently. Model calls declare no reads, so
            # they land in one group: identical behaviour, with
            # dependency-respecting execution available to callers
            # that do declare reads.
            # P9-AGENT-LIVE: delete/publish/spend calls wait for the
            # user's Allow (approval strip) before executing; denied
            # calls return an honest error result to the model.
            # P21-AUTO-AGENT: reassemble by position, never by call
            # id — a weaker model may reuse one id for two different
            # calls, and keying by id returned the second result
            # twice and lost the first (execute_planned already
            # executes duplicates correctly and returns input order).
            approved_calls = []
            approved_indices = []
            denied_results = {}
            for _index, _call in enumerate(tool_calls_to_execute):
                if await _chat_approval(_call, db=db, user_id=user_id):
                    approved_calls.append(_call)
                    approved_indices.append(_index)
                else:
                    from backend.tools.schemas import ToolResult as _ToolResult

                    denied_results[_index] = _ToolResult(
                        tool_call_id=_call.id, name=_call.name,
                        content=("The user did not approve this action, "
                                 "so it was not done."),
                        data={"ok": False, "approved": False},
                        error="not approved", is_error=True)
            from ..tools.executor import executor as _tool_executor

            executed = await _tool_executor.execute_planned(approved_calls) \
                if approved_calls else []
            tool_results = [denied_results.get(i)
                            for i in range(len(tool_calls_to_execute))]
            for _index, _result in zip(approved_indices, executed):
                tool_results[_index] = _result
            tool_results_for_model = []
            for tool_result in tool_results:
                # SG-0378 (D-CR-7): see the chunk.tool_results site above.
                _failed = bool(tool_result.is_error or tool_result.error)
                yield builder.event(ResponseEventType.TOOL_RESULT, content=_event_text(tool_result.content), metadata={"tool_call_id": tool_result.tool_call_id, "name": tool_result.name, "error": _event_text(tool_result.error), "is_error": tool_result.is_error, "data": _event_data(tool_result.data), **({"retryable": True} if _failed and is_tool_retryable(tool_result.name) else {})})
                if tool_result.name in CHART_MIMES and not tool_result.is_error and tool_result.data:
                    chart_id = f"chart-{tool_round}-{len(tool_results_for_model)}"
                    yield builder.event(
                        ResponseEventType.ARTIFACT_START,
                        content=json.dumps(tool_result.data, ensure_ascii=False, allow_nan=False),
                        metadata={"id": chart_id, "type": "chart", "mime": CHART_MIMES[tool_result.name],
                                  "title": tool_result.data["title"]},
                    )
                    yield builder.event(ResponseEventType.ARTIFACT_END, metadata={"id": chart_id})
                # SB-08: model-bound tool results are fenced
                # untrusted data (the TOOL_RESULT event above keeps
                # the raw copy for the owner).
                from backend.prompt_injection import wrap_tool_result

                _fenced = wrap_tool_result(
                    tool_result.content or "", tool_result.name)
                if fallback_tools:
                    tool_results_for_model.append({
                        "role": "user",
                        "content": (f"[Sangam ran {tool_result.name} for you. "
                                    f"Result: {_fenced}] "
                                    "Now answer the user in plain language."),
                    })
                else:
                    tool_results_for_model.append({
                        "role": "tool", "tool_call_id": tool_result.tool_call_id, "content": _fenced,
                        **({"tool_name": tool_result.name} if provider_id == "ollama" else {}),
                        **({"is_error": tool_result.is_error} if claude_native else {}),
                    })
            assistant_calls = [
                {"id": tc.id, "type": "function", "function": {
                    "name": tc.name,
                    "arguments": json.dumps(tc.arguments, ensure_ascii=False)
                    if deepseek_native or provider_id == "openrouter" else tc.arguments,
                }}
                for tc in tool_calls_to_execute
            ]
            assistant_message = {"role": "assistant", "content": collected_text, "tool_calls": assistant_calls}
            if claude_native:
                assistant_message["native_assistant_blocks"] = native_assistant_blocks
            # P7-7: lossless tool-output compression for the model's
            # copy only (opt-in) — the TOOL_RESULT events above already
            # carried the raw output to the user, and the raw original
            # stays retrievable behind the marker.
            if user_id:
                try:
                    from backend.context_efficiency import (
                        compress_messages,
                        load_config,
                    )

                    if (await load_config(db, user_id)).compression:
                        tool_results_for_model, _report = compress_messages(
                            tool_results_for_model, user_id)
                except Exception:  # noqa: BLE001 — compression never breaks a turn
                    pass
            current_messages = [*current_messages, assistant_message, *tool_results_for_model]
            collected_text = ""
            fallback_emitted = ""
            tool_round += 1
            continue
        if builder._text_open:
            yield builder.text_end()
        if builder._reasoning_open:
            yield builder.reasoning_end()
        if finish is None:
            # Stream ended without terminal chunk - this is a stream error
            yield builder.error(normalize_error(
                RuntimeError("Stream terminated without finish_reason"),
                provider=provider_id,
                model=model_id
            ))
            return
        break
    if builder._text_open:
        yield builder.text_end()
    if builder._reasoning_open:
        yield builder.reasoning_end()
    yield builder.message_end(FinishReason.LENGTH, metadata={"max_tool_rounds_reached": True})


# Backwards compatibility exports
from .compat import CURATED_MODELS, MODELS, PROVIDERS  # noqa: E402,F401
from .inaccessible import _inaccessible_models  # noqa: F401

__all__ = [
    # Main API
    "list_models",
    "list_provider_status",
    "default_model_id",
    "stream_completion",
    "list_providers_static",
    "clear_inaccessible_models",
    # Key resolution
    "resolve_api_key",
    "get_db_keys",
    "select_connection",
    "record_connection_outcome",
    "record_connection_success",
    "ConnectionSelection",
    # Models
    "ModelInfo",
    "ProviderConfig",
    # Provider registry
    "registry",
    # Resilience (circuit breakers + retry)
    "breakers",
    "retry_async",
    "CircuitBreaker",
    "CircuitBreakerRegistry",
    "CircuitOpenError",
    "CircuitState",
    "CATALOG_FETCH_TIMEOUT_SECONDS",
    # Legacy (for compatibility)
    "CURATED_MODELS",
    "MODELS",
    "PROVIDERS",
    "_inaccessible_models",
    "cleanup_ollama",
    # Response events
    "stream_response_events",
]




def __getattr__(name):
    # FIX6 seam: `providers.executor` was an import side effect
    # before the lazy-tools startup change; resolve it lazily so
    # existing callers/tests keep working without eager import.
    if name == "executor":
        from ..tools.executor import executor as _executor
        globals()["executor"] = _executor
        return _executor
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
