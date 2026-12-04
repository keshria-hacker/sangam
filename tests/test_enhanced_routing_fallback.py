"""Enhanced-routing prototype fallback fixes (2026-12-03 batch).

Narrow scope: the prototype is still UNUSED — no production caller imports
``backend.providers.enhanced.integration`` and Chat goes via
``llm.stream_response_events``. These tests prove only the mechanical
fixes, with fake providers and no network, credentials, or litellm calls:

- the LiteLLM fallback block is reachable and builds a valid base
  ``ProviderConfig`` (previously a bad ``..providers`` import plus a
  bare, unimported ``ProviderConfig`` raised inside a broad ``except``
  and silently fell back to the original path);
- the ``stream_completion`` / ``stream_response_events`` wrappers are
  async generators (previously ``return await`` on an async generator,
  which raises ``TypeError``);
- the chunk-to-event conversion branch yields individual events in a
  valid sequence (previously it yielded ``text_delta`` lists, called
  non-existent ``message_finish``, never called ``text_end()``, and
  crashed on ``chunk.text is None`` — and on ``FinishReason.stop``);
- ``_config_to_dict`` output reloads through ``_dict_to_config``
  without losing customised config (previously duplicate kwargs raised
  ``TypeError``, ``_load_config`` discarded the file and overwrote the
  YAML with defaults);
- the prototype is fail-closed: ``EnhancedRoutingConfig.enabled``
  defaults to ``False``.

No test here asserts scoring, the "quality-optimized" strategy name,
per-user consent, or model compatibility — those are not fixed.
"""
from __future__ import annotations

import inspect
import os
import sys
import types
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest

from backend.providers.base import ProviderConfig, ProviderStreamChunk
from backend.providers.enhanced import integration
from backend.providers.enhanced.config import (
    ConfigManager,
    EnhancedRoutingConfig,
    RoutingStrategy,
)
from backend.response_events import FinishReason, ResponseEvent, ResponseEventType

MODEL_ID = "orig-provider::test-model"
MESSAGES = [{"role": "user", "content": "Hello"}]

DUMMY_CONFIG = ProviderConfig(
    provider_id="orig-provider",
    label="orig-provider",
    local=False,
    env_key_name=None,
    api_base="",
    model_endpoint="",
    json_path="",
    id_field="",
    litellm_prefix="",
)


def _routing_config(enabled: bool) -> SimpleNamespace:
    return SimpleNamespace(
        enabled=enabled,
        enable_model_routing=True,
        enable_time_based_routing=False,
        enable_geo_routing=False,
        enable_cost_optimization=True,
        enable_quality_optimization=True,
    )


class _FakeRegistry:
    def __init__(self, configs, classes):
        self._configs = configs
        self._classes = classes

    def get_config(self, provider_id):
        return self._configs.get(provider_id)

    def get_provider_class(self, provider_id):
        return self._classes.get(provider_id)


def _fake_router(selected_provider_id):
    class FakeRouter:
        def __init__(self, *args, **kwargs):
            pass

        def register_provider(self, provider_id, config, is_local=False):
            pass

        async def select_provider(self, context):
            return selected_provider_id

    return FakeRouter


def _patch_common(monkeypatch, *, enabled=True, api_keys=None,
                  configs=None, classes=None, selected="orig-provider"):
    """Patch integration-module seams shared by the enabled-path tests."""
    monkeypatch.setattr(integration, "get_routing_config",
                        lambda: _routing_config(enabled))
    monkeypatch.setattr(integration, "_resolve_model",
                        lambda model_id: ("orig-provider", "orig::test-model"))
    keys = {"orig-provider": "fake-key", **(api_keys or {})}

    async def fake_resolve_api_key(provider_id, db, user_id=None):
        return keys.get(provider_id)

    monkeypatch.setattr(integration, "resolve_api_key", fake_resolve_api_key)

    async def fake_analyze_request(**kwargs):
        return SimpleNamespace(complexity=0.5, urgency=0.5, task_type="general")

    monkeypatch.setattr(integration, "analyze_request", fake_analyze_request)

    async def fake_available(model_id, db, user_id=None):
        return [("orig-provider", DUMMY_CONFIG, False)]

    monkeypatch.setattr(integration, "_get_available_providers_for_model",
                        fake_available)
    monkeypatch.setattr(integration, "EnhancedRouter", _fake_router(selected))
    monkeypatch.setattr(integration, "registry",
                        _FakeRegistry(configs or {}, classes or {}))


# ------------------------------------------------------------ LiteLLM fallback

class _FakeLiteLLMProvider:
    """Stands in for backend.providers.litellm_fallback.LiteLLMProvider.

    Records the config it was constructed with; streams fixed chunks so
    no litellm import or network is involved.
    """

    instances: list["_FakeLiteLLMProvider"] = []

    def __init__(self, config, api_key=None):
        self.config = config
        self.api_key = api_key
        type(self).instances.append(self)

    async def stream_completion(self, **kwargs):
        yield "hello "
        yield ProviderStreamChunk(text="world")


def _install_fake_litellm(monkeypatch):
    module = types.ModuleType("backend.providers.litellm_fallback")
    module.LiteLLMProvider = _FakeLiteLLMProvider
    monkeypatch.setitem(sys.modules, "backend.providers.litellm_fallback", module)
    _FakeLiteLLMProvider.instances.clear()
    return _FakeLiteLLMProvider


async def test_litellm_fallback_builds_dummy_provider_config(monkeypatch):
    """provider_class None reaches LiteLLM with a valid dummy ProviderConfig.

    The router selects "sel-provider" but it has no API key, so routing
    falls back to "orig-provider", whose registry config is None — the
    ``selected_config or ProviderConfig(...)`` expression must then build
    the dummy instead of raising NameError/ModuleNotFoundError.
    """
    _install_fake_litellm(monkeypatch)
    _patch_common(
        monkeypatch,
        api_keys={"sel-provider": None},
        configs={"sel-provider": DUMMY_CONFIG},
        classes={},
        selected="sel-provider",
    )
    chunks = [c async for c in integration.enhanced_stream_completion(
        MODEL_ID, MESSAGES, db=None)]
    assert len(_FakeLiteLLMProvider.instances) == 1
    built = _FakeLiteLLMProvider.instances[0].config
    assert isinstance(built, ProviderConfig)
    assert built.provider_id == "orig-provider"
    assert built.label == "orig-provider"
    assert built.local is False
    assert built.env_key_name is None
    assert built.api_base == ""
    assert built.model_endpoint == ""
    assert built.json_path == ""
    assert built.id_field == ""
    assert built.litellm_prefix == ""
    assert chunks[0] == "hello "
    assert isinstance(chunks[1], ProviderStreamChunk)
    assert chunks[1].text == "world"


# ------------------------------------------------------------ wrappers

async def test_wrappers_are_async_generators_yielding_chunks_and_events(monkeypatch):
    assert inspect.isasyncgenfunction(integration.stream_completion)
    assert inspect.isasyncgenfunction(integration.stream_response_events)
    assert inspect.isasyncgenfunction(integration.enhanced_stream_completion)
    assert inspect.isasyncgenfunction(integration.enhanced_stream_response_events)

    async def fake_enhanced_completion(*args, **kwargs):
        yield "chunk-a"
        yield ProviderStreamChunk(text="chunk-b")

    async def fake_enhanced_events(*args, **kwargs):
        yield "event-a"
        yield "event-b"

    monkeypatch.setattr(integration, "enhanced_stream_completion",
                        fake_enhanced_completion)
    monkeypatch.setattr(integration, "enhanced_stream_response_events",
                        fake_enhanced_events)
    # Previously `return await <async generator>` raised TypeError here.
    assert [c async for c in integration.stream_completion(
        MODEL_ID, MESSAGES, db=None)] == ["chunk-a", ProviderStreamChunk(text="chunk-b")]
    assert [e async for e in integration.stream_response_events(
        MODEL_ID, MESSAGES, db=None)] == ["event-a", "event-b"]


# ------------------------------------------------------------ disabled delegates

async def test_disabled_completion_delegates_to_original(monkeypatch):
    _patch_common(monkeypatch, enabled=False)

    async def fake_original(*args, **kwargs):
        yield "orig-chunk"

    monkeypatch.setattr(integration, "original_stream_completion", fake_original)
    assert [c async for c in integration.enhanced_stream_completion(
        MODEL_ID, MESSAGES, db=None)] == ["orig-chunk"]


async def test_disabled_events_delegate_to_original(monkeypatch):
    _patch_common(monkeypatch, enabled=False)
    import backend.providers as providers_pkg

    async def fake_original_events(*args, **kwargs):
        yield "orig-event"

    monkeypatch.setattr(providers_pkg, "stream_response_events",
                        fake_original_events)
    assert [e async for e in integration.enhanced_stream_response_events(
        MODEL_ID, MESSAGES, db=None)] == ["orig-event"]


# ------------------------------------------------------------ event conversion

class _ChunkOnlyProvider:
    """Fake provider with stream_completion but no stream_response_events."""

    def __init__(self, config, api_key=None):
        self.config = config
        self.api_key = api_key

    async def stream_completion(self, **kwargs):
        yield "Hello "
        yield ProviderStreamChunk(text="world")
        yield ProviderStreamChunk(text=None)  # must be skipped, not crash
        yield ProviderStreamChunk(text="")  # empty text yields no delta
        yield "!"


async def test_conversion_branch_yields_valid_event_sequence(monkeypatch):
    _patch_common(
        monkeypatch,
        configs={"orig-provider": DUMMY_CONFIG},
        classes={"orig-provider": _ChunkOnlyProvider},
        selected="orig-provider",
    )
    events = [e async for e in integration.enhanced_stream_response_events(
        MODEL_ID, MESSAGES, db=None)]
    # Every yielded item is a single event, never a list.
    assert events and all(isinstance(e, ResponseEvent) for e in events)
    assert [e.type for e in events] == [
        ResponseEventType.MESSAGE_START,
        ResponseEventType.TEXT_START,
        ResponseEventType.TEXT_DELTA,
        ResponseEventType.TEXT_DELTA,
        ResponseEventType.TEXT_DELTA,
        ResponseEventType.TEXT_END,
        ResponseEventType.MESSAGE_END,
    ]
    deltas = [e.content for e in events if e.type == ResponseEventType.TEXT_DELTA]
    assert deltas == ["Hello ", "world", "!"]
    assert sum(1 for e in events if e.type == ResponseEventType.MESSAGE_END) == 1
    assert events[-1].finish_reason == FinishReason.STOP
    assert events[0].type == ResponseEventType.MESSAGE_START


# ------------------------------------------------------------ config round-trip

def test_config_round_trip_preserves_policies_providers_strategies(tmp_path):
    manager = ConfigManager(config_dir=str(tmp_path))
    config = manager.get_config()
    config.policies["default"].default_strategy = RoutingStrategy.QUALITY_OPTIMIZED
    config.policies["default"].fallback_chain = [
        RoutingStrategy.COST_OPTIMIZED, RoutingStrategy.BALANCED]
    dumped = manager._config_to_dict(config)
    reloaded = manager._dict_to_config(dumped)
    policy = reloaded.policies["default"]
    assert policy.default_strategy is RoutingStrategy.QUALITY_OPTIMIZED
    assert policy.fallback_chain == [
        RoutingStrategy.COST_OPTIMIZED, RoutingStrategy.BALANCED]
    assert all(isinstance(s, RoutingStrategy)
               for s in policy.strategy_map.values())
    provider = reloaded.provider_configs["openai"]
    assert provider.provider_id == "openai"
    assert provider.supported_strategies
    assert all(isinstance(s, RoutingStrategy)
               for s in provider.supported_strategies)
    assert set(reloaded.strategy_configs) == set(RoutingStrategy)
    assert all(isinstance(cfg.name, RoutingStrategy)
               for cfg in reloaded.strategy_configs.values())
    # A second dump works and is identical: the round-trip is stable.
    assert manager._config_to_dict(reloaded) == dumped


def test_customised_config_survives_save_and_reload(tmp_path):
    manager = ConfigManager(config_dir=str(tmp_path))
    config = manager.get_config()
    config.policies["default"].fallback_chain = [
        RoutingStrategy.COST_OPTIMIZED, RoutingStrategy.BALANCED]
    manager.save_config(config)
    # Previously _load_config hit the TypeError, discarded the file and
    # overwrote the YAML with defaults, silently losing the customisation.
    reloaded = ConfigManager(config_dir=str(tmp_path)).get_config()
    assert reloaded.policies["default"].fallback_chain == [
        RoutingStrategy.COST_OPTIMIZED, RoutingStrategy.BALANCED]
    assert reloaded.policies["default"].default_strategy is RoutingStrategy.BALANCED


def test_dict_to_config_skips_invalid_enum_strings(tmp_path):
    manager = ConfigManager(config_dir=str(tmp_path))
    dumped = manager._config_to_dict(manager.get_config())
    dumped["policies"]["default"]["default_strategy"] = "not_a_strategy"
    dumped["policies"]["default"]["fallback_chain"].append("bogus")
    dumped["provider_configs"]["openai"]["supported_strategies"].append("bogus")
    dumped["strategy_configs"]["bogus_strategy"] = {
        "name": "bogus_strategy", "enabled": True, "weight": 1.0,
        "parameters": {}}
    reloaded = manager._dict_to_config(dumped)  # must not raise
    assert reloaded.policies["default"].default_strategy is RoutingStrategy.ROUND_ROBIN
    assert "bogus" not in [s.value for s in
                           reloaded.policies["default"].fallback_chain]
    assert all(isinstance(s, RoutingStrategy) for s in
               reloaded.provider_configs["openai"].supported_strategies)
    assert all(isinstance(s, RoutingStrategy)
               for s in reloaded.strategy_configs)


# ------------------------------------------------------------ fail-closed default

def test_routing_disabled_by_default(tmp_path):
    assert EnhancedRoutingConfig().enabled is False
    assert ConfigManager(config_dir=str(tmp_path)).get_config().enabled is False
