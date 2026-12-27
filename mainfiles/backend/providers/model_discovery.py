"""
Live model discovery - fetches available models from provider APIs.
"""
import asyncio
import logging
import math
import re
import time
from dataclasses import dataclass

import httpx
from ..http_client import async_client

from ..config import clean_base_url, settings
from ..response_events import ModelCapabilities
from .anthropic import anthropic_chat_capabilities
from .base import NON_CHAT_MARKERS, ModelInfo, ProviderConfig
from .deepseek_models import DEEPSEEK_CONTEXT_WINDOW, deepseek_chat_capabilities, deepseek_chat_slug
from .gemini import gemini_chat_output_limit, gemini_has_separate_output_budget, gemini_prefers_default_sampling
from .groq_models import GROQ_GPT_OSS_CONTEXT_WINDOW, groq_gpt_oss_capabilities, groq_gpt_oss_slug
from .inaccessible import is_inaccessible
from .mistral_models import mistral_chat_capabilities, mistral_chat_profile
from .ollama import ollama_models_from_tags
from .openai_models import openai_chat_profile
from .resilience import (
    CATALOG_FETCH_TIMEOUT_SECONDS,
    is_retryable_error,
    retry_async,
    retry_policy,
)

logger = logging.getLogger(__name__)
OPENROUTER_CHAT_IMAGE_BYTES = 10 * 1024 * 1024
OPENROUTER_CHAT_IMAGE_MIMES = frozenset({"image/png", "image/jpeg", "image/webp"})


def _positive_token_limit(value: object) -> int | None:
    return value if type(value) is int and value > 0 else None


def _catalog_token_price(entry: dict, field: str) -> float | None:
    pricing = entry.get("pricing")
    published = pricing.get(field) if isinstance(pricing, dict) else None
    if isinstance(published, bool):
        return None
    try:
        price = float(published)
    except (TypeError, ValueError, OverflowError):
        return None
    return price if math.isfinite(price) and price >= 0 else None


def _openrouter_catalog_metadata(
    model_id: str, entry: dict, capabilities: ModelCapabilities,
) -> tuple[int | None, float | None, float | None]:
    context_window = _positive_token_limit(entry.get("context_length"))
    input_price = output_price = None
    is_fixed_model = model_id not in {"auto", "openrouter/auto"}
    if is_fixed_model:
        input_price = _catalog_token_price(entry, "prompt")
        output_price = _catalog_token_price(entry, "completion")
        top_provider = entry.get("top_provider")
        if isinstance(top_provider, dict):
            context_window = context_window or _positive_token_limit(top_provider.get("context_length"))
            capabilities.max_output_tokens = _positive_token_limit(top_provider.get("max_completion_tokens"))
        architecture = entry.get("architecture")
        if isinstance(architecture, dict):
            inputs = architecture.get("input_modalities")
            outputs = architecture.get("output_modalities")
            text_output = isinstance(outputs, list) and "text" in outputs
            capabilities.chat_image_input = text_output and isinstance(inputs, list) and "image" in inputs
            capabilities.chat_image_output = text_output and "image" in outputs
            if isinstance(inputs, list):
                capabilities.vision = capabilities.chat_image_input
    capabilities.tools = False
    capabilities.reasoning = False
    capabilities.reasoning_efforts = []
    supported = entry.get("supported_parameters")
    if isinstance(supported, list) and all(isinstance(value, str) for value in supported):
        capabilities.tools = "tools" in supported
        capabilities.reasoning = any(field in supported for field in ("reasoning", "reasoning_effort", "include_reasoning"))
        capabilities.temperature_adjustable = "temperature" in supported
        capabilities.max_tokens_adjustable = any(
            field in supported for field in ("max_tokens", "max_completion_tokens")
        )
        if is_fixed_model:
            capabilities.sampling_parameters = [
                field for field in ("top_p", "top_k", "frequency_penalty", "presence_penalty") if field in supported
            ]
    return context_window, input_price, output_price


def openrouter_model_slug(model_id: str) -> str:
    """Read the OpenRouter slug from a raw, app-side or LiteLLM model identifier."""
    value = model_id.removeprefix("openrouter::")
    if value.startswith("openrouter/") and value.count("/") == 2:
        value = value.removeprefix("openrouter/")
    return "openrouter/auto" if value == "auto" else value


def openrouter_catalog_slug(model_id: str) -> str | None:
    if not model_id.startswith("openrouter::") or len(model_id) > 200:
        return None
    raw_id = openrouter_model_slug(model_id)
    if raw_id == "openrouter/auto" or not re.fullmatch(
        r"~?[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*(?::[A-Za-z0-9][A-Za-z0-9_.-]*)*",
        raw_id,
    ):
        return None
    return raw_id


async def fetch_openrouter_catalog_model(model_id: str, api_key: str) -> ModelInfo | None:
    """Fetch the fixed model's public catalog fields with the configured provider key."""
    if not (slug := openrouter_catalog_slug(model_id)):
        return None
    try:
        async with asyncio.timeout(settings.HTTP_PROBE_TIMEOUT_SECONDS), async_client(timeout=settings.HTTP_PROBE_TIMEOUT_SECONDS, follow_redirects=False) as client:
            response = await client.get(
                f"https://openrouter.ai/api/v1/model/{slug}",
                headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            )
            response.raise_for_status()
            payload = response.json()
    except (httpx.HTTPError, TimeoutError, ValueError):
        return None
    entry = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(entry, dict) or entry.get("id") != slug:
        return None
    capabilities = _infer_capabilities(slug, "openrouter", entry)
    context_window, input_price, output_price = _openrouter_catalog_metadata(slug, entry, capabilities)
    name = entry.get("name")
    return ModelInfo(
        id=model_id, name=name if isinstance(name, str) and name else slug,
        provider_id="openrouter", provider_label="OpenRouter", litellm_id=model_id.split("::", 1)[1],
        model_id=slug, context_window=context_window, capabilities=capabilities,
        input_price_per_token_usd=input_price, output_price_per_token_usd=output_price,
    )


def _infer_capabilities(model_id: str, provider_id: str, entry: dict | None = None) -> ModelCapabilities:
    """Infer model capabilities from model ID/provider and optional raw entry data.

    This is a heuristic based on model naming conventions and known provider capabilities.
    For more accurate capabilities, providers should supply them directly in their model listing.
    """
    lower = model_id.lower()

    # Base capabilities from provider
    capabilities = ModelCapabilities(
        streaming=True,  # All supported providers stream
        tools=False,
        reasoning=False,
        vision=False,
        documents=False,
        citations=False,
        structured_output=False,
    )

    # Provider-specific heuristics
    if provider_id in {"openai", "anthropic", "gemini", "nvidia", "together", "groq", "openrouter", "deepseek", "mistral"}:
        # These providers generally support tools on most modern models
        capabilities.tools = True

        # Vision models (common naming patterns)
        if any(pattern in lower for pattern in ["vision", "gpt-4o", "claude-3", "gemini-1.5", "pixtral", "llava"]):
            capabilities.vision = True

        # Reasoning models
        if any(pattern in lower for pattern in ["o1", "o3", "r1", "reasoning", "qwq"]):
            capabilities.reasoning = True

        # Structured output (newer models)
        if any(pattern in lower for pattern in ["gpt-4o", "gpt-4.1", "claude-3.5", "gemini-1.5", "mistral-large"]):
            capabilities.structured_output = True

    # Check entry metadata for explicit capabilities
    if entry:
        # Some providers include capability fields
        if entry.get("supports_vision") or entry.get("vision"):
            capabilities.vision = True
        # Check for tools in various formats: boolean flags or capabilities array
        entry_tools = entry.get("tools") or entry.get("supports_tools") or entry.get("function_calling")
        entry_capabilities = entry.get("capabilities", [])
        if isinstance(entry_capabilities, list) and "tools" in entry_capabilities:
            entry_tools = True
        if entry_tools:
            capabilities.tools = True
        if entry.get("supports_reasoning") or entry.get("reasoning"):
            capabilities.reasoning = True
        # Check for reasoning in capabilities array
        entry_capabilities = entry.get("capabilities", [])
        if isinstance(entry_capabilities, list) and "reasoning" in entry_capabilities:
            capabilities.reasoning = True
        if entry.get("structured_output") or entry.get("json_mode"):
            capabilities.structured_output = True

    if provider_id == "gemini" and gemini_prefers_default_sampling(model_id):
        capabilities.temperature_adjustable = False
    if provider_id == "anthropic":
        return anthropic_chat_capabilities(model_id, capabilities)

    return capabilities


def _next_catalog_page(
    endpoint: httpx.URL,
    current: httpx.URL,
    provider_id: str,
    payload: dict,
) -> httpx.URL | None:
    if provider_id == "gemini":
        token = payload.get("nextPageToken")
        if isinstance(token, str) and token:
            return endpoint.copy_set_param("pageToken", token)
    if provider_id == "anthropic" and payload.get("has_more") is True:
        last_id = payload.get("last_id")
        if isinstance(last_id, str) and last_id:
            return endpoint.copy_remove_param("before_id").copy_set_param("after_id", last_id)

    link = payload.get("next")
    if not isinstance(link, str) or not link:
        return None
    candidate = current.join(link).copy_with(fragment=None)
    # Each page carries the same provider credentials.
    if candidate.userinfo or (candidate.scheme, candidate.host, candidate.port) != (
        endpoint.scheme, endpoint.host, endpoint.port
    ):
        raise ValueError("Model catalog continuation must use the configured origin")
    return candidate


async def fetch_models_from_provider(
    api_key: str,
    config: ProviderConfig,
    timeout_seconds: float = CATALOG_FETCH_TIMEOUT_SECONDS,
    *,
    incomplete: set[str] | None = None,
) -> list[ModelInfo]:
    """Fetch all available models from a provider's model listing endpoint.

    The catalog fetch is an idempotent GET, so each page is retried on
    transient failures per the ``catalog_fetch`` backoff policy
    (SG-0402: this is the first production use of :func:`retry_async`,
    which was previously imported but never called). The overall
    deadline still bounds the whole fetch: pages completed before the
    deadline (or before retries are exhausted) are kept.
    """
    if not api_key or not config.model_endpoint:
        return []

    headers = {"Accept": "application/json"}
    if config.auth_type == "bearer":
        headers["Authorization"] = f"Bearer {api_key}"
    elif config.auth_type == "header":
        headers[config.auth_header_name] = api_key
    if config.extra_headers:
        headers.update(config.extra_headers)

    query_key_name = config.query_key if config.auth_type == "query" else None

    all_models: list[ModelInfo] = []
    seen_ids: set[str] = set()
    try:
        endpoint = httpx.URL(config.model_endpoint).copy_with(fragment=None)
        url = endpoint
        async with (
            asyncio.timeout(timeout_seconds),
            async_client(
                timeout=httpx.Timeout(timeout_seconds, connect=min(10.0, timeout_seconds / 2)),
                follow_redirects=False,
            ) as client,
        ):
            visited: set[httpx.URL] = set()
            while url is not None and len(visited) < 10:
                request_url = url.copy_set_param(query_key_name, api_key) if query_key_name else url
                if request_url in visited:
                    raise ValueError("Model catalog repeated a continuation")
                visited.add(request_url)
                # Idempotent GET: retry transient page failures in place
                # (SG-0402) so one blip does not drop the whole provider.
                # The provider-aware rule skips retry for auth/quota and
                # for 429s carrying a Retry-After (surfaced, not waited).
                async def _get_page(_url=request_url):
                    page_response = await client.get(str(_url), headers=headers)
                    page_response.raise_for_status()
                    return page_response

                response = await retry_async(
                    _get_page,
                    **retry_policy("catalog_fetch").kwargs(),
                    is_retryable=lambda exc: is_retryable_error(exc, config.provider_id),
                )
                payload = response.json()
                entries = payload.get(config.json_path) if isinstance(payload, dict) else None
                if config.provider_id == "mistral" and isinstance(payload, list):
                    entries = payload
                if not isinstance(entries, list):
                    raise ValueError("Invalid model catalog response")

                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    mistral_card = entry.get("capabilities") if config.provider_id == "mistral" else None

                    if config.provider_id == "anthropic" and entry.get("lifecycle") == "retired":
                        continue
                    if config.provider_id == "groq" and entry.get("active") is False:
                        continue
                    if config.provider_id == "mistral":
                        if entry.get("archived") is True or (
                            isinstance(mistral_card, dict) and mistral_card.get("completion_chat") is False
                        ):
                            continue
                    if config.provider_id == "gemini":
                        methods = entry.get("supportedGenerationMethods")
                        if isinstance(methods, list) and not (
                            "generateContent" in methods or "streamGenerateContent" in methods
                        ):
                            continue

                    raw_id = entry.get(config.id_field)
                    if not raw_id or not isinstance(raw_id, str):
                        continue

                    model_id = str(raw_id)
                    if config.strip_prefix and model_id.startswith(config.strip_prefix):
                        model_id = model_id[len(config.strip_prefix):]
                    if not model_id or model_id in seen_ids:
                        continue

                    # Filter non-chat models
                    lowered = model_id.lower()
                    if any(marker in lowered for marker in NON_CHAT_MARKERS):
                        continue

                    seen_ids.add(model_id)

                    # Derive name
                    name = _derive_name(model_id, entry, config)

                    # Extract description if available
                    description = ""
                    if config.description_field:
                        raw_desc = entry.get(config.description_field)
                        if raw_desc and isinstance(raw_desc, str):
                            description = raw_desc

                    # Build litellm_id with prefix
                    litellm_id = model_id
                    if config.litellm_prefix and not model_id.startswith(config.litellm_prefix):
                        litellm_id = f"{config.litellm_prefix}{model_id}"

                    # Skip if known inaccessible
                    if is_inaccessible(litellm_id):
                        continue

                    capabilities = _infer_capabilities(model_id, config.provider_id, entry)
                    profile = openai_chat_profile(model_id) if config.provider_id == "openai" else None
                    context_window = profile.context_window if profile else None
                    if profile:
                        capabilities = profile.capabilities(capabilities)
                    if config.provider_id == "groq" and groq_gpt_oss_slug(model_id):
                        context_window = min(
                            _positive_token_limit(entry.get("context_window")) or GROQ_GPT_OSS_CONTEXT_WINDOW,
                            GROQ_GPT_OSS_CONTEXT_WINDOW,
                        )
                        capabilities.max_output_tokens = _positive_token_limit(entry.get("max_completion_tokens"))
                        capabilities = groq_gpt_oss_capabilities(capabilities)
                    if config.provider_id == "deepseek" and (slug := deepseek_chat_slug(model_id)):
                        capabilities = deepseek_chat_capabilities(slug, entry)
                        context_window = _positive_token_limit(entry.get("context_window")) or DEEPSEEK_CONTEXT_WINDOW
                        if isinstance(entry.get("name"), str) and entry["name"].strip():
                            name = entry["name"].strip()
                    if config.provider_id == "anthropic":
                        context_window = _positive_token_limit(entry.get("max_input_tokens"))
                        capabilities.max_output_tokens = _positive_token_limit(entry.get("max_tokens"))
                    if config.provider_id == "mistral":
                        mistral_profile = mistral_chat_profile(model_id)
                        context_window = _positive_token_limit(entry.get("max_context_length")) or (
                            mistral_profile.context_window if mistral_profile else None
                        )
                        if isinstance(mistral_card, dict) and isinstance(mistral_card.get("vision"), bool):
                            capabilities.vision = mistral_card["vision"]
                        capabilities = mistral_chat_capabilities(
                            model_id, capabilities,
                            published_chat=isinstance(mistral_card, dict) and mistral_card.get("completion_chat") is True,
                        )
                    if config.provider_id == "gemini":
                        context_window = _positive_token_limit(entry.get("inputTokenLimit"))
                        capabilities.separate_output_budget = gemini_has_separate_output_budget(model_id)
                        capabilities.max_output_tokens = gemini_chat_output_limit(
                            model_id, _positive_token_limit(entry.get("outputTokenLimit")),
                        )
                    input_price = None
                    output_price = None
                    if config.provider_id == "openrouter":
                        context_window, input_price, output_price = _openrouter_catalog_metadata(model_id, entry, capabilities)

                    all_models.append(ModelInfo(
                        id=f"{config.provider_id}::{litellm_id}",
                        name=name,
                        provider_id=config.provider_id,
                        provider_label=config.label,
                        litellm_id=litellm_id,
                        description=description,
                        model_id=model_id,
                        context_window=context_window,
                        input_price_per_token_usd=input_price,
                        output_price_per_token_usd=output_price,
                        capabilities=capabilities,
                    ))

                url = _next_catalog_page(endpoint, url, config.provider_id, payload) if isinstance(payload, dict) else None
            if url is not None:
                raise ValueError("Model catalog reached the page limit before completing")

    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValueError) as exc:
        rejected_key = isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {401, 403}
        if incomplete is not None and (all_models or not rejected_key):
            incomplete.add(config.provider_id)
        logger.warning(
            "Model discovery for %s failed after collecting %d models (%s)",
            config.provider_id,
            len(all_models),
            type(exc).__name__,
        )

    return all_models


# ---------------------------------------------------------------------------
# Invalid-key probe (SG-0397)
# ---------------------------------------------------------------------------

@dataclass
class KeyProbeResult:
    """Structured verdict for one provider-key probe.

    ``outcome`` is ``valid`` (the key was accepted), ``invalid_key``
    (the provider rejected the credentials with its auth-error shape),
    ``no_credits`` (billing/quota exhausted), ``rate_limited`` (429
    without a quota shape), ``unreachable`` (no HTTP response at all)
    or ``error`` (any other HTTP failure). ``provider_code`` is the vendor's own auth-error
    code when the body carries one (OpenAI ``error.code``, Anthropic
    ``error.type``, Google ``error.status``); it is None when the
    verdict comes from the bare HTTP status alone.
    """

    outcome: str
    http_status: int | None = None
    provider_code: str | None = None
    detail: str = ""


def _probe_provider_code(payload: object) -> str | None:
    """Extract the vendor's auth-error code from a model-list error body.

    Precedence matters: Google's error shape carries the HTTP status as
    an int ``code`` alongside the semantic string ``status``
    (``UNAUTHENTICATED``) — the string code wins. OpenAI shapes carry
    the specific code as a string ``code`` (``invalid_api_key``);
    Anthropic shapes carry it as ``type`` (``authentication_error``).
    """
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    if not isinstance(error, dict):
        return None
    code = error.get("code")
    if isinstance(code, str) and code:
        return code
    for field in ("type", "status"):
        value = error.get(field)
        if isinstance(value, str) and value:
            return value
    if isinstance(code, int):
        return str(code)
    return None


async def probe_provider_key(
    api_key: str,
    config: ProviderConfig,
    timeout_seconds: float = CATALOG_FETCH_TIMEOUT_SECONDS,
) -> KeyProbeResult:
    """Probe one provider's model-list endpoint and classify the key.

    This is the detection primitive behind the Settings model refresh
    (SG-0397): the catalog fetch swallows 401/403 and returns ``[]``,
    so without a probe a rejected key is indistinguishable from an
    empty catalog or an unreachable provider. The probe performs the
    same GET the catalog fetch does — same endpoint, same auth shape —
    and classifies the outcome instead of returning models. It never
    raises for an HTTP outcome: network/timeout failures are
    ``unreachable``, other HTTP failures are ``error``.
    """
    if not api_key or not config.model_endpoint:
        return KeyProbeResult(outcome="error", detail="No API key or model endpoint configured")

    headers = {"Accept": "application/json"}
    if config.auth_type == "bearer":
        headers["Authorization"] = f"Bearer {api_key}"
    elif config.auth_type == "header":
        headers[config.auth_header_name] = api_key
    if config.extra_headers:
        headers.update(config.extra_headers)

    try:
        endpoint = httpx.URL(config.model_endpoint).copy_with(fragment=None)
        url = endpoint
        if config.auth_type == "query" and config.query_key:
            url = endpoint.copy_set_param(config.query_key, api_key)
        async with async_client(
            timeout=httpx.Timeout(timeout_seconds, connect=min(10.0, timeout_seconds / 2)),
            follow_redirects=False,
        ) as client:
            response = await client.get(str(url), headers=headers)
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError) as exc:
        return KeyProbeResult(outcome="unreachable", detail=f"{type(exc).__name__}: {exc}")
    if response.is_success:
        return KeyProbeResult(
            outcome="valid", http_status=response.status_code,
            detail="The provider accepted the key",
        )
    status = response.status_code
    provider_code = None
    payload = None
    try:
        payload = response.json()
        provider_code = _probe_provider_code(payload)
    except (ValueError, TypeError):
        provider_code = None
    # RK-B: "no credits" wears many statuses (402, 400, 429) — the
    # provider's own code/message decides, like chat's normalize_error.
    # Collapsing it into a generic failure made setup tell a person
    # with an empty balance to check their internet connection.
    error = payload.get("error") if isinstance(payload, dict) else None
    message = error.get("message") if isinstance(error, dict) else ""
    # RP-B: Google buries the real reason in error.details[].reason
    # (API_KEY_INVALID) under a generic INVALID_ARGUMENT status.
    reasons = ""
    if isinstance(error, dict) and isinstance(error.get("details"), list):
        reasons = " ".join(
            str(d.get("reason")) for d in error["details"]
            if isinstance(d, dict) and d.get("reason"))
    words = (f"{provider_code or ''} {reasons} "
             f"{message if isinstance(message, str) else ''}").lower()
    if status == 402 or any(marker in words for marker in (
            "insufficient_quota", "insufficient credits", "insufficient balance",
            "insufficient funds", "credit balance is too low", "billing hard limit",
            "no credits", "out of credits", "payment required", "add credits",
            "quota exhausted", "exceeded your current quota")):
        return KeyProbeResult(
            outcome="no_credits", http_status=status, provider_code=provider_code,
            detail="The provider account has no credits or hit its billing limit",
        )
    # RP-B: a rejected key does not always wear 401/403 — Gemini,
    # the wizard's free-starter default, answers 400 "API key not
    # valid" (reason API_KEY_INVALID). That fell through to "error",
    # so setup blamed the provider's side and told the beginner to
    # retry the same bad key. The provider's own words decide.
    if status in {401, 403} or any(marker in words for marker in (
            "api_key_invalid", "api key not valid", "api key expired",
            "invalid_api_key", "invalid api key", "authentication_error",
            "unauthenticated")):
        return KeyProbeResult(
            outcome="invalid_key", http_status=status, provider_code=provider_code,
            detail="The provider rejected the API key",
        )
    if status == 429:
        return KeyProbeResult(
            outcome="rate_limited", http_status=status, provider_code=provider_code,
            detail="The provider is limiting requests",
        )
    return KeyProbeResult(
        outcome="error", http_status=status, provider_code=provider_code,
        detail=f"The provider returned HTTP {status}",
    )


def _derive_name(model_id: str, entry: dict, config: ProviderConfig) -> str:
    """Derive a human-readable name from the model entry."""
    if config.name_field:
        raw_name = entry.get(config.name_field)
        if raw_name and isinstance(raw_name, str):
            return raw_name
    # Fallback: last segment after /
    return model_id.rsplit("/", maxsplit=1)[-1] if "/" in model_id else model_id


async def _ollama_reachable(base_url: str | None = None) -> bool:
    """Check if Ollama server is reachable."""
    try:
        async with async_client(timeout=settings.HTTP_PROBE_TIMEOUT_SECONDS) as client:
            base = clean_base_url(base_url) or clean_base_url(
                settings.OLLAMA_BASE_URL)
            response = await client.get(f"{base}/api/tags")
            return response.status_code == 200
    except (httpx.HTTPError, httpx.InvalidURL):
        # InvalidURL (malformed configured base) is not an
        # HTTPError subclass; a probe reports, never raises.
        return False


async def fetch_ollama_models(
    base_url: str | None = None, *, incomplete: set[str] | None = None,
) -> list[ModelInfo]:
    """Fetch models from local Ollama server."""
    def unavailable() -> list[ModelInfo]:
        if incomplete is not None:
            incomplete.add("ollama")
        return []

    base = clean_base_url(base_url) or clean_base_url(
        settings.OLLAMA_BASE_URL)
    endpoint = f"{base}/api/tags"

    async def _fetch_and_process() -> list[ModelInfo]:
        async with async_client(timeout=2.5) as client:
            response = await client.get(endpoint)
            response.raise_for_status()
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
                logger.warning("Ollama returned an invalid model list")
                return unavailable()
            return ollama_models_from_tags(payload)

    # Try direct connection first
    try:
        result = await _fetch_and_process()
        _note_ollama_success()
        return result
    except httpx.InvalidURL as exc:
        # Malformed configured base: auto-start cannot fix it,
        # and httpx.URL(endpoint) below would raise again.
        logger.debug("Ollama base URL is malformed (%s): %s", endpoint, exc)
        return unavailable()
    except httpx.HTTPError as exc:
        local = httpx.URL(endpoint).host in {"localhost", "127.0.0.1", "::1"}
        if not settings.OLLAMA_AUTO_START or not local or _ollama_in_cooldown():
            logger.debug("Ollama not reachable at %s: %s", endpoint, exc)
            return unavailable()
        logger.debug("Ollama not reachable at %s (%s); attempting auto-start", endpoint, exc)

    # Auto-start Ollama and retry with backoff
    from .ollama import _try_start_ollama as _async_ollama_start
    if not await _async_ollama_start():
        _note_ollama_failure()
        return unavailable()

    backoff_delays = [1.0, 2.0, 3.0, 5.0]
    for delay in backoff_delays:
        await asyncio.sleep(delay)
        try:
            result = await _fetch_and_process()
            _note_ollama_success()
            return result
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            logger.debug("Ollama retry failed (delay=%ss): %s", delay, exc)
            continue

    _note_ollama_failure()
    logger.warning(
        "Ollama unreachable at %s after %d retries; returning empty model list",
        endpoint,
        len(backoff_delays),
    )
    return unavailable()


# Let direct probes detect a manually restarted runtime immediately. Avoid
# repeating the auto-start backoff until the cooldown elapses.
_OLLAMA_FAIL_COOLDOWN_S = 120.0
_ollama_last_failure_ts: float = 0.0


def _note_ollama_success() -> None:
    global _ollama_last_failure_ts
    _ollama_last_failure_ts = 0.0


def _note_ollama_failure() -> None:
    global _ollama_last_failure_ts
    _ollama_last_failure_ts = time.monotonic()


def _ollama_in_cooldown() -> bool:
    return (
        _ollama_last_failure_ts > 0
        and (time.monotonic() - _ollama_last_failure_ts) < _OLLAMA_FAIL_COOLDOWN_S
    )


def reset_ollama_cooldown() -> None:
    """Clear the failure cooldown (used by tests to get deterministic retries)."""
    global _ollama_last_failure_ts
    _ollama_last_failure_ts = 0.0


# Re-export Ollama process management from ollama.py (single source of truth).
# Aliased as cleanup_ollama because the providers package and llm facade export
# it under that public name.
from .ollama import _cleanup_ollama as cleanup_ollama  # noqa: F401
from .ollama import _ollama_process, _ollama_start_attempted  # noqa: F401
