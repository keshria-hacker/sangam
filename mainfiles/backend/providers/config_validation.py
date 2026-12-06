"""Exhaustive per-provider configuration validation (SG-0541, D-PROV2-6).

One place that answers "is this provider configuration usable?" for
every registered provider: the id is registered, authentication is
available, and — when a model is named — the model's capability flags,
output limit and reasoning efforts come from the same per-provider
helpers the adapters already use (never re-derived here).

Two honesty rules govern the whole module:

1. A flag is only ever *authoritative* when the provider's own helper
   positively sets it. A ``False`` that merely falls out of a fresh
   ``ModelCapabilities`` default (or out of a native-path view that a
   LiteLLM fallthrough bypasses) is reported as *unknown* with a
   warning — never as a hard "unsupported". The validator validates
   against what Sangam will actually do with the configuration, and it
   must never reject a configuration the adapters would accept.
2. Catalog-driven providers (nvidia, together, openrouter, gateway)
   have no static per-model facts at all: their models are reported
   unknown with a warning, never with invented flags.

``VALIDATED_PROVIDERS`` is the explicit coverage set: the completeness
test asserts it equals the registry ids (minus test-only ``"mock"``),
so registering a new provider without a validation entry fails the
test — the same discipline as ``test_matrix_covers_registry``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..response_events import ModelCapabilities
from .anthropic import anthropic_chat_capabilities, anthropic_chat_efforts, anthropic_chat_output_limit
from .deepseek_models import deepseek_chat_capabilities, deepseek_chat_slug
from .gemini import gemini_accepts_chat_images, gemini_chat_output_limit, gemini_reasoning_options
from .groq_models import GROQ_GPT_OSS_EFFORTS, GROQ_GPT_OSS_OUTPUT_LIMIT, groq_gpt_oss_capabilities, groq_gpt_oss_slug
from .key_resolver import get_static_env_key
from .mistral_models import mistral_chat_capabilities, mistral_chat_profile
from .ollama import ollama_chat_capabilities
from .openai_models import openai_chat_profile
from .registry import init_provider_registry, registry

#: Every static registry provider that has a validation entry. A new
#: registered provider must be added here (and given its per-model
#: facts below) or the completeness test fails.
VALIDATED_PROVIDERS = frozenset({
    "openai", "anthropic", "nvidia", "together", "groq", "openrouter",
    "deepseek", "mistral", "gemini", "ollama", "gateway",
})

#: Providers whose per-model facts come only from the live catalog —
#: no static helper can describe their models.
_CATALOG_DRIVEN = frozenset({"nvidia", "together", "openrouter", "gateway"})

#: Effort values that always mean "no reasoning" and are accepted for
#: every provider, even one whose effort set is otherwise known.
_DISABLE_EFFORTS = frozenset({"off", "none"})


@dataclass
class ProviderConfigurationReport:
    """Result of validating one provider's configuration."""

    provider_id: str
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)


@dataclass
class _ModelFacts:
    """Static per-model facts, or the honest admission that none exist."""

    known: bool = False
    capabilities: ModelCapabilities | None = None
    max_output_tokens: int | None = None
    reasoning_efforts: list[str] | None = None
    tools_authoritative: bool = False
    vision_authoritative: bool = False
    note: str = ""


def _model_facts(provider_id: str, model_id: str) -> _ModelFacts:
    """Resolve static per-model facts from the provider's own helpers."""
    # App-side ids carry a "provider::" prefix
    # ("deepseek::deepseek/deepseek-flash"); the slug helpers below
    # expect the native form. Strip it once here — every helper also
    # tolerates the native form, so the other providers are unaffected.
    model_id = model_id.split("::", 1)[1] if "::" in model_id else model_id
    if provider_id in _CATALOG_DRIVEN:
        return _ModelFacts(
            known=False,
            note=f"{provider_id} models are catalog-driven; no static capability record exists",
        )
    if provider_id == "openai":
        profile = openai_chat_profile(model_id)
        if profile is None:
            return _ModelFacts(known=False, note="No OpenAI chat profile for this model; catalog-driven")
        capabilities = profile.capabilities()
        return _ModelFacts(
            known=True, capabilities=capabilities,
            max_output_tokens=profile.max_output_tokens,
            reasoning_efforts=list(profile.reasoning_efforts),
            # Only a profile that explicitly sets chat_tools speaks
            # authoritatively about tools; None means "not stated".
            tools_authoritative=profile.chat_tools is not None,
            vision_authoritative=False,
        )
    if provider_id == "anthropic":
        slug = model_id.removeprefix("anthropic::").removeprefix("anthropic/")
        if not slug.startswith("claude"):
            return _ModelFacts(known=False, note="Not a Claude model id")
        capabilities = anthropic_chat_capabilities(slug)
        efforts = anthropic_chat_efforts(slug)
        return _ModelFacts(
            known=True, capabilities=capabilities,
            max_output_tokens=anthropic_chat_output_limit(slug),
            # An empty effort map means the model is not adaptive: the
            # adapter forwards the effort to LiteLLM instead of
            # validating it, so the effort set is not authoritative.
            reasoning_efforts=list(efforts) if efforts else None,
            tools_authoritative=False,
            vision_authoritative=False,
        )
    if provider_id == "deepseek":
        slug = deepseek_chat_slug(model_id)
        if slug is None:
            return _ModelFacts(known=False, note="Not a DeepSeek chat model (flash / pro)")
        capabilities = deepseek_chat_capabilities(slug)
        return _ModelFacts(
            known=True, capabilities=capabilities,
            max_output_tokens=capabilities.max_output_tokens,
            reasoning_efforts=list(capabilities.reasoning_efforts or []),
            tools_authoritative=True,
            vision_authoritative=True,
        )
    if provider_id == "groq":
        slug = groq_gpt_oss_slug(model_id)
        if slug is None:
            return _ModelFacts(known=False, note="Not a Groq GPT-OSS model; catalog-driven")
        capabilities = groq_gpt_oss_capabilities(ModelCapabilities())
        return _ModelFacts(
            known=True, capabilities=capabilities,
            max_output_tokens=GROQ_GPT_OSS_OUTPUT_LIMIT,
            reasoning_efforts=list(GROQ_GPT_OSS_EFFORTS),
            tools_authoritative=False,
            vision_authoritative=False,
        )
    if provider_id == "mistral":
        profile = mistral_chat_profile(model_id)
        if profile is None:
            return _ModelFacts(known=False, note="No Mistral chat profile for this model; catalog-driven")
        capabilities = mistral_chat_capabilities(model_id, ModelCapabilities())
        return _ModelFacts(
            known=True, capabilities=capabilities,
            max_output_tokens=None,
            reasoning_efforts=list(profile.efforts),
            # The helper's tools=False is the native-path view; tools
            # force the LiteLLM fallthrough, which supports them — so
            # the flag is not authoritative here.
            tools_authoritative=False,
            vision_authoritative=False,
        )
    if provider_id == "gemini":
        name = model_id.removeprefix("gemini::").removeprefix("gemini/").removeprefix("models/")
        efforts = gemini_reasoning_options(model_id)
        limit = gemini_chat_output_limit(model_id)
        image = gemini_accepts_chat_images(model_id)
        if not efforts and limit is None and not image:
            return _ModelFacts(known=False, note="No Gemini chat record for this model; catalog-driven")
        capabilities = ModelCapabilities(
            reasoning=bool(efforts), reasoning_efforts=list(efforts),
            vision=image, chat_image_input=image,
            max_output_tokens=limit,
        )
        return _ModelFacts(
            known=True, capabilities=capabilities,
            max_output_tokens=limit,
            reasoning_efforts=list(efforts) if efforts else None,
            tools_authoritative=False,
            # The image-model set is the app's own routing record: a
            # model outside it never receives chat images.
            vision_authoritative=True,
        )
    if provider_id == "ollama":
        return _ModelFacts(
            known=False, capabilities=ollama_chat_capabilities({}),
            note="Ollama capabilities need a running server (/api/show); static check covers the id only",
        )
    return _ModelFacts(known=False, note=f"No static model facts for provider {provider_id}")


def _model_belongs_to_provider(provider_id: str, model_id: str) -> str | None:
    """Return an error string when the model id names another provider."""
    if "::" in model_id:
        owner = model_id.split("::", 1)[0]
        if owner == "mock":
            return None
        if owner != provider_id:
            return f"Model {model_id!r} belongs to provider {owner!r}, not {provider_id!r}"
        return None
    if model_id.startswith("ollama:") and provider_id != "ollama":
        return f"Model {model_id!r} belongs to provider 'ollama', not {provider_id!r}"
    return None


def validate_provider_configuration(
    provider_id: str,
    *,
    api_key: str | None = None,
    model_id: str | None = None,
    max_tokens: int | None = None,
    reasoning_effort: str | None = None,
    requires_tools: bool = False,
    requires_vision: bool = False,
) -> ProviderConfigurationReport:
    """Validate one provider's configuration and return a report.

    Checks, in order: the id is registered; authentication is
    available (local providers need no key; hosted providers need an
    explicit ``api_key`` or a static env key — DB-stored keys are out
    of scope for this pure function and the report says so); and, when
    a model is named, that it belongs to the provider and its
    capability flags, output limit and reasoning efforts accept the
    requested configuration. Unknown model facts produce warnings,
    never invented flags and never a false rejection.
    """
    init_provider_registry()
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, bool] = {}
    config = registry.get_config(provider_id)
    checks["registered"] = config is not None
    if config is None:
        errors.append(f"Unknown provider: {provider_id!r}")
        return ProviderConfigurationReport(
            provider_id=provider_id, valid=False, errors=errors,
            warnings=warnings, checks=checks,
        )
    checks["local"] = bool(config.local)
    if config.local:
        checks["auth_available"] = True
    else:
        key = (api_key.strip() if isinstance(api_key, str) else "") or get_static_env_key(provider_id)
        checks["auth_available"] = bool(key and key.strip())
        if not checks["auth_available"]:
            errors.append(
                f"No API key available for {provider_id}: pass api_key or set "
                f"{config.env_key_name or 'the provider key'} (DB-stored keys are not consulted here)",
            )
            warnings.append("DB-stored keys are not consulted by this check; link a key in Settings to use one")
    if model_id is not None:
        belongs_error = _model_belongs_to_provider(provider_id, model_id)
        if belongs_error is not None:
            errors.append(belongs_error)
            checks["model_known"] = False
        else:
            facts = _model_facts(provider_id, model_id)
            checks["model_known"] = facts.known
            checks["capabilities_known"] = facts.known and facts.capabilities is not None
            checks["limits_known"] = facts.max_output_tokens is not None
            if not facts.known:
                warnings.append(f"Model {model_id!r}: {facts.note}")
            else:
                capabilities = facts.capabilities or ModelCapabilities()
                if requires_tools and facts.tools_authoritative and not capabilities.tools:
                    errors.append(f"Model {model_id!r} does not support tool calls")
                elif requires_tools and not facts.tools_authoritative:
                    warnings.append(
                        f"Model {model_id!r}: tool support is not statically known; the adapter decides at call time",
                    )
                if requires_vision and facts.vision_authoritative and not (
                    capabilities.vision or capabilities.chat_image_input
                ):
                    errors.append(f"Model {model_id!r} does not accept image input")
                elif requires_vision and not facts.vision_authoritative:
                    warnings.append(
                        f"Model {model_id!r}: image-input support is not statically known; the adapter decides at call time",
                    )
                if max_tokens is not None and facts.max_output_tokens is not None:
                    if max_tokens > facts.max_output_tokens:
                        errors.append(
                            f"Model {model_id!r} supports at most "
                            f"{facts.max_output_tokens:,} output tokens, got {max_tokens:,}",
                        )
                elif max_tokens is not None:
                    warnings.append(
                        f"Model {model_id!r}: output limit is not statically known; the adapter enforces it",
                    )
                if reasoning_effort is not None and reasoning_effort not in _DISABLE_EFFORTS:
                    if facts.reasoning_efforts is not None:
                        if reasoning_effort not in facts.reasoning_efforts:
                            errors.append(
                                f"Model {model_id!r} does not support reasoning effort "
                                f"{reasoning_effort!r} (supported: {', '.join(facts.reasoning_efforts)})",
                            )
                    else:
                        warnings.append(
                            f"Model {model_id!r}: reasoning efforts are not statically known; the adapter decides at call time",
                        )
    return ProviderConfigurationReport(
        provider_id=provider_id, valid=not errors,
        errors=errors, warnings=warnings, checks=checks,
    )
