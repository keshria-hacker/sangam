"""test_models — consolidated tests.

Merged from:
- test_model_selection.py
- test_model_fetch.py
"""

import os
import sys
from pathlib import Path

# --- Test environment (must run before backend imports) ---------------------
ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

# --- imports ---
import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from backend import llm

# --- tests ---

class ModelSelectionTests(unittest.TestCase):
    def setUp(self):
        # The Ollama failure cooldown is module-global; reset it so each
        # test gets the real retry behavior, not a previous test's cooldown.
        from backend.providers.model_discovery import reset_ollama_cooldown
        reset_ollama_cooldown()

    def test_live_fetch_returns_exactly_what_provider_api_exposes(self):
        """The picker must mirror the provider's API, not a static catalogue."""
        import httpx

        class FakeResp:
            def __init__(self, data):
                self._data = data
            def raise_for_status(self):
                pass
            def json(self):
                return self._data

        class FakeClient:
            def __init__(self, *a, **k):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *a):
                return False
            async def get(self, url, headers=None):  # noqa: ARG002 — FakeClient.get: fake httpx client; backend calls client.get(url, headers=...) with headers as keyword
                if "openai.com" in url:
                    # Include a non-chat model to prove filtering happens.
                    return FakeResp({"data": [{"id": "gpt-4o"}, {"id": "dall-e-3"}, {"id": "gpt-4o-mini"}]})
                if "googleapis.com" in url:
                    return FakeResp({"models": [{"name": "models/gemini-1.5-pro"}, {"name": "models/gemini-embedding-001"}]})
                return FakeResp({"data": []})

        with patch.object(httpx, "AsyncClient", lambda *_a, **_k: FakeClient()):
            openai_ids = asyncio.run(llm._fetch_provider_models("openai", "sk-x"))
            gemini_ids = asyncio.run(llm._fetch_provider_models("gemini", "key"))

        # Only chat-capable models, correct LiteLLM prefixes, no "random" ids.
        self.assertEqual(openai_ids, ["openai/gpt-4o", "openai/gpt-4o-mini"])
        self.assertEqual(gemini_ids, ["gemini/gemini-1.5-pro"])

    def test_nvidia_keeps_chat_models_and_drops_non_chat(self):
        """NVIDIA NIM exposes vision/guard/embedding/rerank models too. The
        picker must keep all chat-capable models (instruct AND others like the
        nemotron-nano chat model) but drop non-chat ones (embedding/guard)."""
        import httpx

        class FakeResp:
            def __init__(self, data):
                self._data = data
            def raise_for_status(self):
                pass
            def json(self):
                return self._data

        class FakeClient:
            def __init__(self, *a, **k):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *a):
                return False
            async def get(self, url, headers=None):  # noqa: ARG002 — FakeClient.get: fake httpx client; backend calls client.get(url, headers=...) with headers as keyword
                return FakeResp({"data": [
                    {"id": "meta/llama-3.3-70b-instruct"},
                    {"id": "nvidia/llama-3.1-nemotron-nano-8b-v1"},   # chat model, no -instruct
                    {"id": "nvidia/embed-qa-4"},                      # embedding -> drop
                    {"id": "nvidia/llama-3.1-nemotron-70b-instruct"},
                ]})

        with patch.object(httpx, "AsyncClient", lambda *_a, **_k: FakeClient()):
            ids = asyncio.run(llm._fetch_provider_models("nvidia", "key"))

        self.assertIn("nvidia_nim/meta/llama-3.3-70b-instruct", ids)
        self.assertIn("nvidia_nim/nvidia/llama-3.1-nemotron-nano-8b-v1", ids)
        self.assertIn("nvidia_nim/nvidia/llama-3.1-nemotron-70b-instruct", ids)
        self.assertNotIn("nvidia_nim/nvidia/embed-qa-4", ids)

    def test_live_fetch_returns_empty_without_key(self):
        self.assertEqual(asyncio.run(llm._fetch_provider_models("openai", "")), [])

    def test_models_prefers_live_fetch_over_currated_fallback(self):
        """When the live API answers, curated defaults must not be injected."""
        import httpx

        class FakeResp:
            def __init__(self, data):
                self._data = data
            def raise_for_status(self):
                pass
            def json(self):
                return self._data

        class FakeClient:
            def __init__(self, *a, **k):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *a):
                return False
            async def get(self, url, headers=None):  # noqa: ARG002 — FakeClient.get: fake httpx client; backend calls client.get(url, headers=...) with headers as keyword
                return FakeResp({"data": [{"id": "gpt-4o"}]})

        class FakeResult:
            def __init__(self, rows):
                self._rows = rows
            def all(self):  # FIX22 light-column rows / ciphertext pairs
                return list(self._rows)
            def scalars(self):
                class R:
                    def __init__(self, rows):
                        self._rows = rows
                    def __iter__(self):
                        return iter(self._rows)
                    def all(self):  # P7-5 list_pool_rows uses .all()
                        return list(self._rows)
                return R(self._rows)

        class FakeKey:
            # P7-5 pool shape: health columns (api_key property
            # decrypts on the real model, so plaintext here).
            def __init__(self, provider_id, api_key):
                self.id = "fakekey00001"
                self.provider_id = provider_id
                self.api_key = api_key
                self.user_id = "aaaaaaaaaaaa"
                self.label = ""
                self.priority = 0
                self.enabled = True
                self.terminal_reason = None
                self.cooldown_until = None
                self.last_used_at = None
                self.created_at = None

        class FakeDB:
            # FIX22-SPEED: get_db_keys first selects light pool
            # columns, then only the chosen row's ciphertext.
            async def execute(self, stmt, *_a, **_k):
                from types import SimpleNamespace

                from backend.security import encrypt_field
                columns = [getattr(c, "key", "") for c in
                           getattr(stmt, "selected_columns", [])]
                if columns == ["id", "api_key_encrypted"]:
                    return FakeResult(
                        [("fakekey00001", encrypt_field("sk-test"))])
                if "label" in columns:  # full pool row (select_connection)
                    return FakeResult([FakeKey("openai", "sk-test")])
                key = FakeKey("openai", "sk-test")
                return FakeResult([SimpleNamespace(
                    id=key.id, provider_id=key.provider_id,
                    priority=key.priority, enabled=key.enabled,
                    terminal_reason=key.terminal_reason,
                    cooldown_until=key.cooldown_until,
                    last_used_at=key.last_used_at,
                    created_at=key.created_at)])

        with patch.object(httpx, "AsyncClient", lambda *_a, **_k: FakeClient()):
            models = asyncio.run(llm.list_models(FakeDB(), user_id="aaaaaaaaaaaa"))

        openai = [m for m in models if m.provider == "openai"]
        self.assertEqual([m.litellm_id for m in openai], ["openai/gpt-4o"])
        # No curated gpt-5 / gpt-5-mini fabricated alongside the live answer.
        self.assertNotIn("openai/gpt-5", {m.litellm_id for m in openai})

    def test_resolve_model_handles_dynamic_and_ollama_ids(self):
        dynamic_id = llm._model_id_for("gemini", "gemini/gemini-1.5-pro")
        resolved = llm._resolve_model(dynamic_id)
        self.assertEqual(resolved.provider, "gemini")
        self.assertEqual(resolved.litellm_id, "gemini/gemini-1.5-pro")

        ollama_resolved = llm._resolve_model("ollama:llama3.2")
        self.assertEqual(ollama_resolved.provider, "ollama")
        self.assertEqual(ollama_resolved.litellm_id, "ollama/llama3.2")
        canonical = llm._resolve_model("ollama::ollama/llama3.2:latest")
        self.assertEqual(canonical.litellm_id, "ollama/llama3.2:latest")

    def test_ollama_lists_only_locally_pulled_models(self):
        """Ollama must surface only real, pulled models — never a hard-coded
        default list (no 'random' offline models)."""
        import httpx

        class FakeResp:
            def __init__(self, data):
                self._data = data
            def raise_for_status(self):
                pass
            def json(self):
                return self._data

        class FakeClient:
            def __init__(self, *a, **k):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *a):
                return False
            async def get(self, url, headers=None):  # noqa: ARG002 — FakeClient.get: fake httpx client; backend calls client.get(url, headers=...) with headers as keyword
                return FakeResp({"models": [{"name": "llama3.2"}, {"name": "mistral"}]})

        with patch.object(httpx, "AsyncClient", lambda *_a, **_k: FakeClient()):
            models = asyncio.run(llm.list_ollama_models())

        names = {m.litellm_id for m in models}
        self.assertEqual(names, {"ollama/llama3.2", "ollama/mistral"})
        # No fabrication of models the server didn't report.
        self.assertNotIn("ollama/llama3", names)

    def test_ollama_lists_nothing_when_server_unreachable(self):
        import httpx

        class FakeClient:
            def __init__(self, *a, **k):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *a):
                return False
            async def get(self, url, headers=None):  # noqa: ARG002 — FakeClient.get: fake httpx client; backend calls client.get(url, headers=...) with headers as keyword
                raise httpx.ConnectError("refused")

        with patch.object(httpx, "AsyncClient", lambda *_a, **_k: FakeClient()):
            models = asyncio.run(llm.list_ollama_models())

        self.assertEqual(models, [])

    def test_ollama_tries_to_auto_start_when_down(self):
        """When the local Ollama server isn't up, list_ollama_models should
        attempt to auto-start it (so it connects with no manual steps) and
        re-probe before giving up."""
        import httpx

        calls = {"count": 0}

        class FakeClient:
            def __init__(self, *a, **k):
                pass
            async def __aenter__(self):
                return self
            async def __aexit__(self, *a):
                return False
            async def get(self, url, headers=None):  # noqa: ARG002 — FakeClient.get: fake httpx client; backend calls client.get(url, headers=...) with headers as keyword
                calls["count"] += 1
                raise httpx.ConnectError("refused")

        with (
            patch.object(httpx, "AsyncClient", lambda *_a, **_k: FakeClient()),
            patch("backend.providers.model_discovery.settings.OLLAMA_AUTO_START", True),
            patch("backend.providers.ollama._try_start_ollama", new_callable=AsyncMock) as start_mock,
            patch("asyncio.sleep", new_callable=AsyncMock),
        ):
            models = asyncio.run(llm.list_ollama_models())

        self.assertEqual(models, [])
        # RAJ-A pin refresh: RZ-C bounded the probe to the
        # initial try plus one retry after requesting startup.
        self.assertEqual(calls["count"], 2)
        start_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()


class FakeResponse:
    """Simulates ``httpx.Response`` for our mocked ``AsyncClient.get()``."""
    def __init__(self, json_data, status_code=200):
        self._json_data = json_data
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"{self.status_code} error",
                request=None,
                response=self,
            )

    def json(self):
        return self._json_data


class FakeClient:
    """Simulates ``httpx.AsyncClient``.  Each test provides a ``responses``
    callable that receives the request URL and returns a ``FakeResponse``."""
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args, **kwargs):
        return False

    async def get(self, url, **kwargs):
        return self._handler(url, **kwargs)  # type: ignore[attr-defined]


def _make_client(handler):
    """Patch ``httpx.AsyncClient`` so every instance uses *handler* (a
    callable ``(url, **kwargs) -> FakeResponse``)."""
    return patch.object(
        httpx,
        "AsyncClient",
        lambda *_a, **_kw: type("FakeClient", (FakeClient,), {"_handler": staticmethod(handler)})(),
    )


class FetchModelsFromProviderTests(unittest.TestCase):
    """Every auth scheme, pagination, filtering, and error path."""

    # -- happy paths -------------------------------------------------------

    def test_openrouter_publishes_catalog_budget_and_price(self):
        from backend.providers import _ensure_initialized, registry
        from backend.providers.model_discovery import fetch_models_from_provider

        _ensure_initialized()
        def handler(url, **kw):
            return FakeResponse({"data": [
                {"id": "fixture/first", "context_length": 8192, "pricing": {"prompt": "0.000003", "completion": "0.000006"},
                 "supported_parameters": ["temperature", "top_p", "presence_penalty", "seed", "tools"]},
                {"id": "fixture/second", "context_length": -1, "pricing": {"prompt": "NaN", "completion": "0"},
                 "top_provider": {"context_length": 8192, "max_completion_tokens": 4096},
                 "supported_parameters": ["max_completion_tokens"]},
                {"id": "fixture/legacy", "top_provider": {"max_completion_tokens": True},
                 "supported_parameters": ["max_tokens"]},
                {"id": "openrouter/auto", "pricing": {"prompt": "0", "completion": "0"},
                 "top_provider": {"context_length": 8192, "max_completion_tokens": 4096}},
                {"id": "fixture/reasoning-model", "tools": True, "supported_parameters": ["tools", 3]},
                {"id": "fixture/reasoning-preview", "supported_parameters": ["tools", "reasoning"]},
            ]})

        with _make_client(handler):
            first, second, legacy, auto, malformed, advertised = asyncio.run(
                fetch_models_from_provider("fixture", registry.get_config("openrouter")),
            )
        self.assertEqual(first.context_window, 8192)
        self.assertEqual(first.input_price_per_token_usd, 0.000003)
        self.assertEqual(first.output_price_per_token_usd, 0.000006)
        self.assertTrue(first.capabilities.temperature_adjustable)
        self.assertTrue(first.capabilities.tools)
        self.assertEqual(first.capabilities.sampling_parameters, ["top_p", "presence_penalty"])
        self.assertFalse(first.capabilities.max_tokens_adjustable)
        self.assertEqual(second.context_window, 8192)
        self.assertEqual(second.capabilities.max_output_tokens, 4096)
        self.assertIsNone(second.input_price_per_token_usd)
        self.assertEqual(second.output_price_per_token_usd, 0)
        self.assertFalse(second.capabilities.temperature_adjustable)
        self.assertFalse(second.capabilities.tools)
        self.assertTrue(second.capabilities.max_tokens_adjustable)
        self.assertTrue(legacy.capabilities.max_tokens_adjustable)
        self.assertIsNone(legacy.capabilities.max_output_tokens)
        self.assertIsNone(auto.input_price_per_token_usd)
        self.assertIsNone(auto.output_price_per_token_usd)
        self.assertIsNone(auto.capabilities.max_tokens_adjustable)
        self.assertIsNone(auto.capabilities.max_output_tokens)
        self.assertFalse(auto.capabilities.tools)
        self.assertFalse(malformed.capabilities.tools)
        self.assertFalse(malformed.capabilities.reasoning)
        self.assertIsNone(malformed.capabilities.temperature_adjustable)
        self.assertIsNone(malformed.capabilities.max_tokens_adjustable)
        self.assertTrue(advertised.capabilities.tools)
        self.assertTrue(advertised.capabilities.reasoning)
        self.assertEqual(advertised.capabilities.reasoning_efforts, [])

    def test_deepseek_uses_advertised_levels_and_shared_window(self):
        from backend.providers import _ensure_initialized, registry
        from backend.providers.model_discovery import fetch_models_from_provider

        _ensure_initialized()

        def handler(url, **kwargs):
            self.assertEqual(url, registry.get_config("deepseek").model_endpoint)
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fixture")
            return FakeResponse({"data": [
                {"id": "deepseek-flash", "name": "Flash fixture", "context_window": 32768,
                 "max_output_tokens": 4096, "input_modalities": ["text"], "effort": {
                    "supported_levels": ["high", "invalid", "high", "max"],
                 }},
                {"id": "deepseek-v4-pro", "max_output_tokens": True},
            ]})

        with _make_client(handler):
            flash, pro = asyncio.run(fetch_models_from_provider("fixture", registry.get_config("deepseek")))
        self.assertEqual(flash.name, "Flash fixture")
        self.assertEqual(flash.context_window, 32768)
        self.assertEqual(flash.capabilities.max_output_tokens, 4096)
        self.assertEqual(flash.capabilities.reasoning_efforts, ["high", "max", "off"])
        self.assertEqual(flash.capabilities.thinking_top_p_min, 0.95)
        self.assertFalse(flash.capabilities.vision)
        self.assertFalse(flash.capabilities.chat_image_input)
        self.assertFalse(flash.capabilities.separate_output_budget)
        self.assertTrue(pro.capabilities.chat_tools_requires_reasoning_off)
        self.assertFalse(pro.capabilities.chat_image_input)
        self.assertEqual(pro.capabilities.max_output_tokens, 393216)
        self.assertIn("top_p", pro.capabilities.sampling_parameters)

    def test_mistral_catalog_respects_non_chat_and_archived_flags(self):
        from backend.providers import _ensure_initialized, registry
        from backend.providers.openai_compatible import MistralProvider

        _ensure_initialized()
        config = registry.get_config("mistral")
        entries = [
            {"id": "active-vision", "max_context_length": 32768, "capabilities": {
                "completion_chat": True, "vision": True, "function_calling": True,
            }},
            {"id": "vision-named-text", "capabilities": {"completion_chat": True, "vision": False}},
            {"id": "archived-custom", "archived": True},
            {"id": "specialized-model", "capabilities": {"completion_chat": False, "completion_fim": True}},
            {"id": "legacy-chat", "max_context_length": True},
            {"id": "mistral-small-2603", "capabilities": {"completion_chat": True}},
            {"id": "mistral-large-4-0", "max_context_length": 1_048_576, "capabilities": {"completion_chat": True}},
        ]
        for payload in ({"data": entries}, entries):
            with self.subTest(payload=type(payload).__name__), _make_client(lambda *_args, _payload=payload, **_kwargs: FakeResponse(_payload)):
                models = asyncio.run(MistralProvider(config, api_key="fixture").list_models())
                self.assertEqual([model.name for model in models], [
                    "active-vision", "vision-named-text", "legacy-chat", "mistral-small-2603", "mistral-large-4-0",
                ])
                self.assertEqual(models[0].context_window, 32768)
                self.assertTrue(models[0].capabilities.vision)
                self.assertFalse(models[0].capabilities.tools)
                self.assertFalse(models[1].capabilities.vision)
                self.assertIsNone(models[2].context_window)
                custom_chat = models[0].capabilities
                self.assertEqual(custom_chat.reasoning_efforts, [])
                self.assertFalse(custom_chat.temperature_adjustable)
                self.assertTrue(custom_chat.max_tokens_adjustable)
                self.assertFalse(models[2].capabilities.max_tokens_adjustable)
                small, large = models[-2:]
                self.assertEqual(small.context_window, 256_000)
                self.assertEqual(large.context_window, 1_048_576)
                self.assertEqual(small.capabilities.reasoning_efforts, ["high", "off"])
                self.assertEqual(large.capabilities.reasoning_efforts, ["low", "medium", "high"])
                self.assertTrue(large.capabilities.greedy_requires_full_top_p)
                self.assertEqual(large.capabilities.sampling_parameters, [
                    "top_p", "top_k", "frequency_penalty", "presence_penalty",
                ])

    def test_groq_catalog_uses_exact_gpt_oss_controls(self):
        from backend.providers import _ensure_initialized, registry
        from backend.providers.model_discovery import fetch_models_from_provider

        _ensure_initialized()
        config = registry.get_config("groq")
        entries = [
            {"id": "openai/gpt-oss-20b", "active": True, "context_window": 65_536, "max_completion_tokens": 20_000},
            {"id": "openai/gpt-oss-120b", "context_window": 200_000, "max_completion_tokens": True},
            {"id": "openai/retired", "active": False},
            {"id": "fixture-gpt-oss-preview"},
        ]
        with _make_client(lambda *_args, **_kwargs: FakeResponse({"data": entries})):
            small, large, other = asyncio.run(fetch_models_from_provider("fixture", config))
        self.assertEqual(small.id, "groq::groq/openai/gpt-oss-20b")
        self.assertEqual((small.context_window, small.capabilities.max_output_tokens), (65_536, 20_000))
        self.assertEqual((large.context_window, large.capabilities.max_output_tokens), (131_072, 65_536))
        for model in (small, large):
            self.assertTrue(model.capabilities.reasoning)
            self.assertEqual(model.capabilities.reasoning_efforts, ["low", "medium", "high"])
            self.assertTrue(model.capabilities.temperature_adjustable)
            self.assertTrue(model.capabilities.max_tokens_adjustable)
            self.assertEqual(model.capabilities.sampling_parameters, ["top_p"])
        self.assertEqual(other.name, "fixture-gpt-oss-preview")
        self.assertIsNone(other.capabilities.reasoning_efforts)

    def test_heuristic_reasoning_models_advertise_reasoning_without_efforts(self):
        # SG-0043: catalog discovery infers reasoning from the model name
        # (qwq / r1 / o1) but no provider publishes effort levels for these
        # models, so reasoning_efforts stays None. That is the input the
        # chat-stream guard must handle: an effort sent for one of these
        # models was invented by the client, never advertised by the
        # provider, and must be cleared before it reaches LiteLLM.
        from backend.providers import _ensure_initialized, registry
        from backend.providers.model_discovery import fetch_models_from_provider

        _ensure_initialized()
        cases = [
            ("together", [{"id": "together_ai/qwq-32b"}], "together::together_ai/qwq-32b"),
            ("nvidia", [{"id": "deepseek-ai/deepseek-r1"}], "nvidia::nvidia_nim/deepseek-ai/deepseek-r1"),
            ("openai", [{"id": "o1-mini"}], "openai::openai/o1-mini"),
        ]
        for provider_id, entries, expected_id in cases:
            with self.subTest(provider=provider_id), _make_client(
                lambda *_args, _entries=entries, **_kwargs: FakeResponse({"data": _entries}),
            ):
                models = asyncio.run(fetch_models_from_provider(
                    "fixture", registry.get_config(provider_id),
                ))
            self.assertEqual(len(models), 1)
            model = models[0]
            self.assertEqual(model.id, expected_id)
            self.assertTrue(model.capabilities.reasoning)
            self.assertIsNone(model.capabilities.reasoning_efforts)

    def test_bearer_auth(self):
        """Bearer token auth (OpenAI, Together, Groq, OpenRouter, …)."""
        def handler(url, **kw):
            self.assertIn("Authorization", kw.get("headers", {}))
            self.assertEqual(kw["headers"]["Authorization"], "Bearer sk-test")
            return FakeResponse({"data": [{"id": "gpt-4o"}, {"id": "gpt-4o-mini"}]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
                auth_type="bearer",
            ))

        self.assertEqual(len(models), 2)
        self.assertEqual(models[0]["id"], "gpt-4o")
        self.assertEqual(models[0]["provider"], "openai")
        self.assertEqual(models[0]["provider_label"], "OpenAI")
        self.assertEqual(models[0]["description"], "")
        self.assertEqual(models[1]["id"], "gpt-4o-mini")

    def test_header_auth(self):
        """Custom header auth (Anthropic-style X-API-Key)."""
        def handler(url, **kw):
            self.assertEqual(kw["headers"].get("x-api-key"), "sk-ant-test")
            self.assertEqual(kw["headers"].get("anthropic-version"), "2023-06-01")
            return FakeResponse({"data": [{"id": "claude-sonnet-5"}]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-ant-test",
                endpoint_url="https://api.anthropic.com/v1/models",
                provider_id="anthropic",
                provider_label="Anthropic",
                auth_type="header",
                auth_header_name="x-api-key",
                extra_headers={"anthropic-version": "2023-06-01"},
            ))

        self.assertEqual(len(models), 1)
        self.assertEqual(models[0]["id"], "claude-sonnet-5")
        self.assertEqual(models[0]["provider"], "anthropic")

    def test_query_auth(self):
        """Query-parameter auth (Gemini-style ``?key=...``)."""
        def handler(url, **kw):
            self.assertIn("key=AIza-test", url)
            return FakeResponse({"models": [{"name": "models/gemini-2.5-pro"}]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="AIza-test",
                endpoint_url="https://generativelanguage.googleapis.com/v1beta/models",
                provider_id="gemini",
                provider_label="Gemini",
                auth_type="query",
                query_key="key",
                json_path="models",
                id_field="name",
                strip_prefix="models/",
            ))

        self.assertEqual(len(models), 1)
        self.assertEqual(models[0]["id"], "gemini-2.5-pro")

    # -- name / description fields -----------------------------------------

    def test_name_field(self):
        """When a custom ``name_field`` is provided, it should be used."""
        def handler(url, **kw):
            return FakeResponse({"data": [
                {"id": "gpt-4o", "display_name": "GPT-4 Omni"},
            ]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
                name_field="display_name",
            ))

        self.assertEqual(models[0]["name"], "GPT-4 Omni")

    def test_name_field_falls_back_to_readable_name(self):
        """When ``name_field`` is set but missing in the entry, derive from id."""
        def handler(url, **kw):
            return FakeResponse({"data": [{"id": "nvidia/meta/llama-3.3-70b-instruct"}]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="key",
                endpoint_url="https://integrate.api.nvidia.com/v1/models",
                provider_id="nvidia",
                provider_label="NVIDIA NIM",
                name_field="display_name",  # not present in the entry
            ))

        # Falls back to last segment after "/"
        self.assertEqual(models[0]["name"], "llama-3.3-70b-instruct")

    def test_description_field(self):
        """Description is extracted when ``description_field`` is specified."""
        def handler(url, **kw):
            return FakeResponse({"data": [
                {"id": "gpt-4o", "description": "The latest multimodal model"},
            ]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
                description_field="description",
            ))

        self.assertEqual(models[0]["description"], "The latest multimodal model")

    def test_description_field_missing(self):
        """When ``description_field`` is set but missing, description is empty."""
        def handler(url, **kw):
            return FakeResponse({"data": [{"id": "gpt-4o"}]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
                description_field="description",
            ))

        self.assertEqual(models[0]["description"], "")

    # -- strip_prefix ------------------------------------------------------

    def test_strip_prefix(self):
        """Model IDs have a prefix stripped (Gemini ``models/`` -> ``gemini-...``)."""
        def handler(url, **kw):
            return FakeResponse({"models": [
                {"name": "models/gemini-2.5-pro"},
                {"name": "models/gemini-1.5-flash"},
            ]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="AIza-test",
                endpoint_url="https://generativelanguage.googleapis.com/v1beta/models",
                provider_id="gemini",
                provider_label="Gemini",
                auth_type="query",
                query_key="key",
                json_path="models",
                id_field="name",
                strip_prefix="models/",
            ))

        ids = [m["id"] for m in models]
        self.assertIn("gemini-2.5-pro", ids)
        self.assertIn("gemini-1.5-flash", ids)
        # No model id should still have the prefix
        self.assertFalse(any("models/" in mid for mid in ids))

    # -- pagination --------------------------------------------------------

    def test_pagination_follows_next_links(self):
        """When the API returns a ``next`` field, the function follows it
        and consumes every page."""
        pages = iter([
            FakeResponse({
                "data": [{"id": "page1-model-a"}, {"id": "page1-model-b"}],
                "next": "https://api.example.com/v1/models?page=2",
            }),
            FakeResponse({
                "data": [{"id": "page2-model-c"}],
                "next": "?page=3",
            }),
            FakeResponse({
                "data": [{"id": "page3-model-d"}, {"id": "page3-model-e"}],
                "next": None,
            }),
        ])

        def handler(url, **kw):
            return next(pages)

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.example.com/v1/models",
                provider_id="example",
                provider_label="Example",
            ))

        ids = [m["id"] for m in models]
        self.assertEqual(ids, [
            "page1-model-a", "page1-model-b",
            "page2-model-c",
            "page3-model-d", "page3-model-e",
        ])

    def test_pagination_avoids_infinite_loop_on_self_referencing_next(self):
        """A ``next`` URL that points back to a visited page must not loop."""
        pages = iter([
            FakeResponse({
                "data": [{"id": "a"}],
                "next": "https://api.example.com/v1/models",
            }),
        ])

        def handler(url, **kw):
            return next(pages)

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.example.com/v1/models",
                provider_id="example",
                provider_label="Example",
            ))

        self.assertEqual([m["id"] for m in models], ["a"])

    def test_pagination_keeps_requests_on_the_configured_origin(self):
        requests = []

        def handler(url, **_kwargs):
            requests.append(url)
            return FakeResponse({"data": [{"id": "first"}], "next": "https://other.example.test/models"})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="fixture-only",
                endpoint_url="https://catalog.example.test/models",
                provider_id="example",
                provider_label="Example",
            ))
        self.assertEqual(requests, ["https://catalog.example.test/models"])
        self.assertEqual([model["id"] for model in models], ["first"])

    def test_anthropic_and_gemini_catalog_cursors_and_limits(self):
        from backend.providers import _ensure_initialized, registry
        from backend.providers.model_discovery import fetch_models_from_provider

        _ensure_initialized()
        cases = (
            ("anthropic", "after_id", "data",
             {"id": "claude-first", "max_input_tokens": 200000, "max_tokens": 64000},
             {"id": "claude-obsolete", "lifecycle": "retired"},
             {"id": "claude-second", "max_input_tokens": True, "max_tokens": -1},
             {"has_more": True, "last_id": "cursor+one"}),
            ("gemini", "pageToken", "models",
             {"name": "models/gemini-2.5-pro", "inputTokenLimit": 200000, "outputTokenLimit": 64000,
              "supportedGenerationMethods": ["generateContent"]},
             {"name": "models/not-chat", "supportedGenerationMethods": ["predict"]},
             {"name": "models/gemini-2.5-flash", "inputTokenLimit": True, "outputTokenLimit": -1},
             {"nextPageToken": "cursor+one"}),
        )
        for provider, cursor_key, array_key, first, filtered, second, cursor in cases:
            with self.subTest(provider=provider):
                requests = []

                def handler(raw_url, _array_key=array_key, _cursor=cursor, _cursor_key=cursor_key, _filtered=filtered, _first=first, _provider=provider, _requests=requests, _second=second, **kwargs):
                    url = httpx.URL(raw_url)
                    _requests.append(url)
                    if _provider == "gemini":
                        self.assertEqual(kwargs["headers"].get("x-goog-api-key"), "fixture+key")
                        self.assertNotIn("key", url.params)
                    if url.params.get(_cursor_key) is None:
                        return FakeResponse({_array_key: [_first, _filtered], **_cursor})
                    self.assertEqual(url.params[_cursor_key], "cursor+one")
                    # A repeated cursor should stop after collecting this page.
                    return FakeResponse({_array_key: [_first, _second], **_cursor})

                with _make_client(handler):
                    models = asyncio.run(fetch_models_from_provider("fixture+key", registry.get_config(provider)))

                self.assertEqual(len(requests), 2)
                self.assertEqual(requests[0].host, requests[1].host)
                self.assertEqual(len(models), 2)
                self.assertEqual(models[0].context_window, 200000)
                self.assertEqual(models[0].capabilities.max_output_tokens, 64000)
                self.assertIsNone(models[1].context_window)
                self.assertIsNone(models[1].capabilities.max_output_tokens)

    def test_malformed_catalog_page_keeps_prior_models(self):
        pages = iter([
            FakeResponse({"data": [{"id": "first"}], "next": "?page=2"}),
            FakeResponse({"data": 4}),
        ])
        with _make_client(lambda *_args, **_kwargs: next(pages)):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="fixture",
                endpoint_url="https://catalog.example.test/models",
                provider_id="example",
                provider_label="Example",
            ))
        self.assertEqual([model["id"] for model in models], ["first"])

    def test_catalog_deadline_preserves_completed_pages(self):
        async def get_page(_client, url, **_kwargs):
            if "page=2" in url:
                await asyncio.Event().wait()
            return FakeResponse({"data": [{"id": "first"}], "next": "?page=2"})

        with patch.object(httpx, "AsyncClient", return_value=FakeClient()), patch.object(FakeClient, "get", get_page):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="fixture",
                endpoint_url="https://catalog.example.test/models",
                provider_id="example",
                provider_label="Example",
                timeout_seconds=0.05,
            ))
        self.assertEqual([model["id"] for model in models], ["first"])

    # -- non-chat filtering ------------------------------------------------

    def test_filters_out_non_chat_models(self):
        """Models whose id contains an ``_NON_CHAT_MARKERS`` substring
        (embed, rerank, tts, whisper, dall-e, moderation) are dropped."""
        def handler(url, **kw):
            return FakeResponse({"data": [
                {"id": "gpt-4o"},
                {"id": "text-embedding-ada-002"},      # "embed" -> drop
                {"id": "dall-e-3"},                     # "dall-e" -> drop
                {"id": "whisper-1"},                    # "whisper" -> drop
                {"id": "tts-1"},                        # "tts" -> drop
                {"id": "gpt-4o-mini"},
                {"id": "rerank-model-v2"},              # "rerank" -> drop
            ]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
            ))

        ids = [m["id"] for m in models]
        self.assertIn("gpt-4o", ids)
        self.assertIn("gpt-4o-mini", ids)
        self.assertNotIn("text-embedding-ada-002", ids)
        self.assertNotIn("dall-e-3", ids)
        self.assertNotIn("whisper-1", ids)
        self.assertNotIn("tts-1", ids)
        self.assertNotIn("rerank-model-v2", ids)

    def test_keeps_vision_and_other_valid_chat_models(self):
        """Models like ``llama-3.2-90b-vision-instruct`` and
        ``cosmos3-nano-reasoner`` must NOT be filtered out."""
        def handler(url, **kw):
            return FakeResponse({"data": [
                {"id": "meta/llama-3.2-90b-vision-instruct"},
                {"id": "nvidia/cosmos3-nano-reasoner"},
                {"id": "nvidia/nemotron-ocr-v2"},
                {"id": "qwen/qwen-image"},
            ]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="key",
                endpoint_url="https://integrate.api.nvidia.com/v1/models",
                provider_id="nvidia",
                provider_label="NVIDIA NIM",
            ))

        ids = [m["id"] for m in models]
        self.assertIn("meta/llama-3.2-90b-vision-instruct", ids)
        self.assertIn("nvidia/cosmos3-nano-reasoner", ids)
        self.assertIn("nvidia/nemotron-ocr-v2", ids)
        self.assertIn("qwen/qwen-image", ids)

    # -- deduplication -----------------------------------------------------

    def test_deduplicates_duplicate_ids(self):
        """Duplicate model IDs in the same page or across pages are
        collapsed to a single entry."""
        def handler(url, **kw):
            return FakeResponse({"data": [
                {"id": "gpt-4o"},
                {"id": "gpt-4o"},         # duplicate
                {"id": "gpt-4o-mini"},
                {"id": "gpt-4o"},         # another duplicate
            ]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
            ))

        self.assertEqual(len(models), 2)
        self.assertEqual(models[0]["id"], "gpt-4o")
        self.assertEqual(models[1]["id"], "gpt-4o-mini")

    # -- error / edge cases -------------------------------------------------

    def test_empty_api_key_returns_empty_list(self):
        """An empty or missing API key should short-circuit to []."""
        models = asyncio.run(llm.fetch_models_from_provider(
            api_key="",
            endpoint_url="https://api.openai.com/v1/models",
            provider_id="openai",
            provider_label="OpenAI",
        ))
        self.assertEqual(models, [])

    def test_empty_endpoint_url_returns_empty_list(self):
        """An empty endpoint should short-circuit to []."""
        models = asyncio.run(llm.fetch_models_from_provider(
            api_key="sk-test",
            endpoint_url="",
            provider_id="openai",
            provider_label="OpenAI",
        ))
        self.assertEqual(models, [])

    def test_connection_error_returns_empty_list(self):
        """A network connectivity error is caught and an empty list returned."""
        def handler(url, **kw):
            raise httpx.ConnectError("connection refused")

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
            ))
        self.assertEqual(models, [])

    def test_timeout_returns_empty_list(self):
        """A timeout error is caught and an empty list returned."""
        def handler(url, **kw):
            raise httpx.TimeoutException("timed out")

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
            ))
        self.assertEqual(models, [])

    def test_http_404_returns_partial_results(self):
        """If models were collected before a 404, they are returned."""
        def handler(url, **kw):
            if "page=2" in url:
                raise httpx.HTTPStatusError("404", request=None, response=FakeResponse({}, 404))
            return FakeResponse({"data": [{"id": "model-a"}], "next": "https://api.example.com/v1/models?page=2"})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.example.com/v1/models",
                provider_id="example",
                provider_label="Example",
                timeout_seconds=5.0,
            ))
        # Should have the models from page 1 even though page 2 failed.
        self.assertEqual([m["id"] for m in models], ["model-a"])

    def test_non_dict_entry_is_skipped(self):
        """String or other non-dict entries in the model array are skipped."""
        def handler(url, **kw):
            return FakeResponse({"data": [
                {"id": "valid-model"},
                "string-entry",
                42,
                None,
            ]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.example.com/v1/models",
                provider_id="example",
                provider_label="Example",
            ))

        self.assertEqual([m["id"] for m in models], ["valid-model"])

    def test_provider_label_is_set_correctly(self):
        """The ``provider_label`` field must match what was passed in."""
        def handler(url, **kw):
            return FakeResponse({"data": [{"id": "gpt-4o"}]})

        with _make_client(handler):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
            ))
        self.assertEqual(models[0]["provider_label"], "OpenAI")
        self.assertEqual(models[0]["provider"], "openai")


class FetchProviderModelsWrapperTests(unittest.TestCase):
    """The private wrapper that maps ``PROVIDER_MODEL_API`` config to
    ``fetch_models_from_provider()`` must still produce correct LiteLLM IDs."""

    def test_returns_openai_with_prefix(self):
        def handler(url, **kw):
            return FakeResponse({"data": [{"id": "gpt-4o"}, {"id": "gpt-4o-mini"}]})

        with _make_client(handler):
            ids = asyncio.run(llm._fetch_provider_models("openai", "sk-test"))

        self.assertEqual(ids, ["openai/gpt-4o", "openai/gpt-4o-mini"])

    def test_returns_gemini_with_prefix(self):
        def handler(url, **kw):
            return FakeResponse({"models": [
                {"name": "models/gemini-1.5-pro"},
                {"name": "models/gemini-embedding-001"},
            ]})

        with _make_client(handler):
            ids = asyncio.run(llm._fetch_provider_models("gemini", "key"))

        self.assertEqual(ids, ["gemini/gemini-1.5-pro"])

    def test_returns_nvidia_with_prefix(self):
        def handler(url, **kw):
            return FakeResponse({"data": [
                {"id": "meta/llama-3.3-70b-instruct"},
                {"id": "nvidia/embed-qa-4"},
                {"id": "nvidia/llama-3.1-nemotron-nano-8b-v1"},
            ]})

        with _make_client(handler):
            ids = asyncio.run(llm._fetch_provider_models("nvidia", "key"))

        self.assertIn("nvidia_nim/meta/llama-3.3-70b-instruct", ids)
        self.assertIn("nvidia_nim/nvidia/llama-3.1-nemotron-nano-8b-v1", ids)
        self.assertNotIn("nvidia_nim/nvidia/embed-qa-4", ids)

    def test_returns_empty_without_key(self):
        ids = asyncio.run(llm._fetch_provider_models("openai", ""))
        self.assertEqual(ids, [])

    def test_returns_empty_for_unknown_provider(self):
        ids = asyncio.run(llm._fetch_provider_models("not-a-provider", "key"))
        self.assertEqual(ids, [])

    def test_deduplicates_prefixed_ids(self):
        """If two raw IDs produce the same prefixed LiteLLM ID, dedup."""
        def handler(url, **kw):
            return FakeResponse({"data": [
                {"id": "gpt-4o"},
                {"id": "openai/gpt-4o"},   # same after prefix: openai/gpt-4o
            ]})

        with _make_client(handler):
            ids = asyncio.run(llm._fetch_provider_models("openai", "sk-test"))

        self.assertEqual(ids, ["openai/gpt-4o"])


class ModelDiscoveryLoggingTests(unittest.TestCase):
    """Silent failures in model discovery must now be logged.

    The graceful-degradation return contracts ([] / partial results) are
    preserved — the audit finding (C-006) is about *visibility*, not raising.
    """

    def setUp(self):
        from backend.providers.model_discovery import reset_ollama_cooldown
        reset_ollama_cooldown()

    def test_fetch_models_logs_connection_error(self):
        """A connection error is logged with provider context and returns []."""
        def handler(url, **kw):
            raise httpx.ConnectError("connection refused")

        with (
            _make_client(handler),
            patch("backend.providers.model_discovery.logger") as mock_logger,
        ):
            models = asyncio.run(llm.fetch_models_from_provider(
                api_key="sk-test",
                endpoint_url="https://api.openai.com/v1/models",
                provider_id="openai",
                provider_label="OpenAI",
            ))

        self.assertEqual(models, [])  # contract preserved
        mock_logger.warning.assert_called_once()
        logged = " ".join(str(a) for a in mock_logger.warning.call_args.args)
        self.assertIn("openai", logged)  # provider context logged

    def test_ollama_skips_backoff_when_no_process_started_and_probes_recovery(self):
        from backend.providers.model_discovery import fetch_ollama_models

        attempts = 0

        def handler(url, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise httpx.ConnectError("Fixture runtime is down")
            return FakeResponse({"models": [{"name": "fixture"}]})

        async def discover():
            absent = set()
            assert await fetch_ollama_models("http://127.0.0.1:11434", incomplete=absent) == []
            assert absent == {"ollama"}
            recovered = set()
            models = await fetch_ollama_models("http://127.0.0.1:11434", incomplete=recovered)
            assert recovered == set()
            return models

        with (
            _make_client(handler),
            patch("backend.providers.model_discovery.settings.OLLAMA_AUTO_START", True),
            patch("backend.providers.ollama._try_start_ollama", new_callable=AsyncMock, return_value=False) as start,
            patch("asyncio.sleep", new_callable=AsyncMock) as sleep,
        ):
            models = asyncio.run(discover())
        self.assertEqual([model.id for model in models], ["ollama::ollama/fixture"])
        self.assertEqual(attempts, 2)
        start.assert_awaited_once()
        sleep.assert_not_awaited()

    def test_fetch_ollama_logs_unreachable_and_returns_empty(self):
        """Ollama unreachable after retries logs a warning and returns []."""
        def handler(url, **kw):
            raise httpx.ConnectError("connection refused")

        from backend.providers.model_discovery import fetch_ollama_models

        with (
            _make_client(handler),
            patch("backend.providers.model_discovery.settings.OLLAMA_AUTO_START", True),
            patch("backend.providers.ollama._try_start_ollama", new_callable=AsyncMock),
            patch("asyncio.sleep", new_callable=AsyncMock),
            patch("backend.providers.model_discovery.logger") as mock_logger,
        ):
            models = asyncio.run(fetch_ollama_models(
                base_url="http://127.0.0.1:11434"
            ))

        self.assertEqual(models, [])  # contract preserved
        mock_logger.warning.assert_called_once()
        logged = " ".join(str(a) for a in mock_logger.warning.call_args.args)
        self.assertIn("Ollama unreachable", logged)


if __name__ == "__main__":
    unittest.main()
