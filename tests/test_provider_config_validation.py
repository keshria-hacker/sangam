"""Exhaustive per-provider configuration validation (SG-0541, D-PROV2-6).

Every registered provider must have a validation entry: the
completeness test fails if a provider is registered without one.
Per-provider checks cover registered IDs, authentication availability,
capability flags, output limits and reasoning efforts — composed from
the same per-provider helpers the adapters use, never re-derived.
"""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.providers.config_validation import VALIDATED_PROVIDERS, validate_provider_configuration  # noqa: E402
from backend.providers.registry import init_provider_registry, registry  # noqa: E402


def test_every_registered_provider_has_a_validation_entry():
    """SG-0541: the coverage set equals the registry exactly (minus the
    test-only mock provider) — registering a new provider without a
    validation entry fails this test."""
    init_provider_registry()
    registered = set(registry.all_provider_ids()) - {"mock"}
    assert registered == set(VALIDATED_PROVIDERS)
    for provider_id in sorted(registered):
        report = validate_provider_configuration(provider_id, api_key="fixture-key")
        assert report.checks["registered"] is True, provider_id
        assert "unknown provider" not in " ".join(report.errors).lower(), provider_id


def test_unknown_provider_id_is_rejected():
    report = validate_provider_configuration("no-such-provider", api_key="x")
    assert report.valid is False
    assert report.checks["registered"] is False
    assert any("Unknown provider" in error for error in report.errors)


def test_local_providers_need_no_key():
    for provider_id in ("ollama", "gateway"):
        report = validate_provider_configuration(provider_id)
        assert report.valid is True, (provider_id, report.errors)
        assert report.checks["local"] is True
        assert report.checks["auth_available"] is True


def test_hosted_provider_without_any_key_is_invalid(monkeypatch):
    """SG-0541: auth availability — no explicit key and no env key."""
    from backend.config import settings

    for provider_id, attr in (
        ("openai", "OPENAI_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY"),
        ("deepseek", "DEEPSEEK_API_KEY"), ("groq", "GROQ_API_KEY"),
        ("mistral", "MISTRAL_API_KEY"), ("gemini", "GEMINI_API_KEY"),
    ):
        monkeypatch.setattr(settings, attr, None)
        report = validate_provider_configuration(provider_id)
        assert report.valid is False, provider_id
        assert report.checks["auth_available"] is False
        assert any("No API key available" in error for error in report.errors)


def test_explicit_key_satisfies_auth(monkeypatch):
    from backend.config import settings

    monkeypatch.setattr(settings, "OPENAI_API_KEY", None)
    report = validate_provider_configuration("openai", api_key="sk-fixture")
    assert report.valid is True
    assert report.checks["auth_available"] is True


def test_model_from_another_provider_is_rejected():
    report = validate_provider_configuration(
        "openai", api_key="x", model_id="deepseek::deepseek/deepseek-flash")
    assert report.valid is False
    assert any("belongs to provider 'deepseek'" in error for error in report.errors)
    report = validate_provider_configuration(
        "deepseek", api_key="x", model_id="openai::openai/gpt-5")
    assert report.valid is False
    assert any("belongs to provider 'openai'" in error for error in report.errors)


@pytest.mark.parametrize(("provider_id", "model_id", "max_tokens"), [
    ("deepseek", "deepseek::deepseek/deepseek-flash", 393_216),
    ("deepseek", "deepseek::deepseek/deepseek-flash", 393_217),
    ("groq", "groq::groq/openai/gpt-oss-20b", 65_536),
    ("groq", "groq::groq/openai/gpt-oss-20b", 65_537),
    ("openai", "openai::openai/gpt-5", 128_000),
    ("openai", "openai::openai/gpt-5", 128_001),
    ("gemini", "gemini::gemini/gemini-3.8-flash", 65_536),
    ("gemini", "gemini::gemini/gemini-3.8-flash", 65_537),
])
def test_output_limits_are_enforced_from_the_model_record(provider_id, model_id, max_tokens):
    """SG-0541: limits — the model's known output cap is enforced; one
    token over it is an error, exactly at it is valid."""
    report = validate_provider_configuration(
        provider_id, api_key="x", model_id=model_id, max_tokens=max_tokens)
    cap = {"deepseek": 393_216, "groq": 65_536, "openai": 128_000, "gemini": 65_536}[provider_id]
    if max_tokens > cap:
        assert report.valid is False
        assert any("supports at most" in error for error in report.errors)
    else:
        assert report.valid is True, report.errors


def test_unknown_model_limit_is_a_warning_not_an_error():
    """SG-0541: limits — a model with no static limit record warns
    instead of inventing a cap or rejecting the configuration."""
    report = validate_provider_configuration(
        "mistral", api_key="x", model_id="mistral::mistral/mistral-large-latest",
        max_tokens=100_000)
    assert report.valid is True
    assert report.checks["limits_known"] is False
    assert any("output limit is not statically known" in w for w in report.warnings)


@pytest.mark.parametrize(("provider_id", "model_id", "effort", "valid"), [
    ("deepseek", "deepseek::deepseek/deepseek-flash", "low", True),
    ("deepseek", "deepseek::deepseek/deepseek-flash", "max", True),
    ("deepseek", "deepseek::deepseek/deepseek-flash", "off", True),
    ("deepseek", "deepseek::deepseek/deepseek-flash", "turbo", False),
    ("groq", "groq::groq/openai/gpt-oss-20b", "medium", True),
    ("groq", "groq::groq/openai/gpt-oss-20b", "ultra", False),
    ("mistral", "mistral::mistral/mistral-large-latest", "high", True),
    ("mistral", "mistral::mistral/mistral-large-latest", "max", False),
    ("gemini", "gemini::gemini/gemini-2.5-flash", "low", True),
    ("gemini", "gemini::gemini/gemini-2.5-flash", "ultra", False),
    ("openai", "openai::openai/gpt-5", "high", True),
    ("openai", "openai::openai/gpt-5", "ultra", False),
    ("anthropic", "anthropic::anthropic/claude-sonnet-5-5", "medium", True),
    ("anthropic", "anthropic::anthropic/claude-sonnet-5-5", "ultra", False),
])
def test_reasoning_efforts_are_validated_from_the_model_record(provider_id, model_id, effort, valid):
    """SG-0541: reasoning efforts — only the efforts the model's own
    record supports are accepted; anything else is an error."""
    report = validate_provider_configuration(
        provider_id, api_key="x", model_id=model_id, reasoning_effort=effort)
    assert report.valid is valid, (provider_id, model_id, effort, report.errors)
    if not valid:
        assert any("does not support reasoning effort" in e for e in report.errors)


def test_non_adaptive_claude_effort_is_forwarded_not_validated():
    """SG-0541: a non-adaptive Claude model has no static effort set —
    the adapter forwards the effort to LiteLLM, so validation warns
    instead of rejecting."""
    report = validate_provider_configuration(
        "anthropic", api_key="x", model_id="anthropic::anthropic/claude-sonnet-4",
        reasoning_effort="medium")
    assert report.valid is True
    assert any("reasoning efforts are not statically known" in w for w in report.warnings)


def test_tool_and_vision_requirements_against_known_flags():
    """SG-0541: capability flags — DeepSeek Flash supports tools and
    vision; DeepSeek Pro does not accept image input; a GPT-6 model
    with chat_tools=False rejects tools."""
    flash = validate_provider_configuration(
        "deepseek", api_key="x", model_id="deepseek::deepseek/deepseek-flash",
        requires_tools=True, requires_vision=True)
    assert flash.valid is True, flash.errors
    pro = validate_provider_configuration(
        "deepseek", api_key="x", model_id="deepseek::deepseek/deepseek-v4-pro",
        requires_vision=True)
    assert pro.valid is False
    assert any("does not accept image input" in e for e in pro.errors)
    gpt6 = validate_provider_configuration(
        "openai", api_key="x", model_id="openai::openai/gpt-6-astra",
        requires_tools=True)
    assert gpt6.valid is False
    assert any("does not support tool calls" in e for e in gpt6.errors)


def test_catalog_driven_providers_warn_instead_of_inventing_flags():
    """SG-0541: catalog-driven providers (nvidia/together/openrouter/
    gateway) never get invented capability flags — the model is
    reported unknown with a warning, and the configuration stays valid."""
    for provider_id in ("nvidia", "together", "openrouter", "gateway"):
        report = validate_provider_configuration(
            provider_id, api_key="x", model_id=f"{provider_id}::some-model",
            max_tokens=1000, reasoning_effort="medium",
            requires_tools=True, requires_vision=True)
        assert report.valid is True, (provider_id, report.errors)
        assert report.checks["model_known"] is False
        assert any("catalog-driven" in w for w in report.warnings)


def test_ollama_model_is_id_only_without_a_running_server():
    """SG-0541: Ollama capabilities need /api/show on a running server,
    so static validation covers the id only and warns."""
    report = validate_provider_configuration(
        "ollama", model_id="ollama::ollama/llama3", max_tokens=1000,
        requires_tools=True)
    assert report.valid is True
    assert report.checks["model_known"] is False
    assert any("running server" in w for w in report.warnings)
