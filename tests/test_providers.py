"""test_providers — consolidated tests.

Merged from:
- test_providers.py
- test_providers_init_coverage.py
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
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from backend.database import AsyncSessionLocal, reset_db
from backend.providers import ollama as _ollama_module
from backend.providers.base import BaseProvider, ModelInfo, ProviderConfig
from backend.providers.key_resolver import get_db_keys, get_static_env_key, resolve_api_key
from backend.providers.model_discovery import fetch_models_from_provider, fetch_ollama_models
from backend.providers.ollama import OllamaProvider, reset_model_details_cache
from backend.providers.openai_compatible import OpenAICompatibleProvider
from backend.providers.registry import ProviderRegistry
from cryptography.fernet import Fernet

# --- tests ---

_test_key = Fernet.generate_key().decode()


def _make_ollama_config() -> ProviderConfig:
    """Create an Ollama provider config for testing."""
    return ProviderConfig(
        provider_id="ollama",
        label="Ollama",
        local=True,
        env_key_name=None,
        api_base="http://localhost:11434",
        model_endpoint="http://localhost:11434/api/tags",
        auth_type="none",
        json_path="models",
        id_field="name",
        litellm_prefix="ollama/",
    )


class OllamaThinkingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # FIX3-PERF /api/show cache is process-wide (120 s TTL);
        # each test advertises its own fixture capabilities.
        reset_model_details_cache()
        # P51B88-B: the num_ctx tier is process-wide and never
        # shrinks (a change reloads the model), so a larger tier
        # from an earlier file leaked in and broke the 4096 pins
        # only in section runs. Reset it for isolation; product
        # never-shrink behaviour is unchanged.
        _ollama_module._ctx_tier_by_model.clear()

    async def test_native_chat_sends_supported_sampling_options_only(self):
        def respond(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": []})
            self.assertEqual(request.url.path, "/api/chat")
            # FIX1: stable num_ctx tier rides every native chat.
            self.assertEqual(json.loads(request.content)["options"], {
                "num_ctx": 4096,
                "top_p": 0.8, "top_k": 17, "repeat_penalty": 1.2,
            })
            return httpx.Response(200, json={"message": {"content": "Reply"}, "done": True})

        client = httpx.AsyncClient
        transport = httpx.MockTransport(respond)
        with patch("backend.providers.ollama._try_start_ollama", new_callable=AsyncMock), patch(
            "backend.providers.ollama.httpx.AsyncClient",
            side_effect=lambda **kwargs: client(transport=transport, **kwargs),
        ):
            provider = OllamaProvider(_make_ollama_config())
            reply = [chunk async for chunk in provider.stream_completion(
                "ollama/fixture", [{"role": "user", "content": "Hello"}], temperature=None,
                sampling={"top_p": 0.8, "top_k": 17, "repeat_penalty": 1.2, "frequency_penalty": 0},
            )]
        self.assertEqual([chunk.text for chunk in reply], ["Reply"])

    async def test_discovery_uses_configured_runtime_without_starting_it(self):
        from backend.config import settings
        from backend.providers.model_discovery import reset_ollama_cooldown

        def respond(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": []})
            self.assertEqual(str(request.url), 'http://127.0.0.1:19382/api/tags')
            raise httpx.ConnectError('Offline fixture', request=request)

        client = httpx.AsyncClient
        transport = httpx.MockTransport(respond)
        reset_ollama_cooldown()
        with patch.object(settings, 'OLLAMA_BASE_URL', 'http://127.0.0.1:19382'), patch.object(
            settings, 'OLLAMA_AUTO_START', False,
        ), patch('backend.providers.ollama._try_start_ollama', new_callable=AsyncMock) as start, patch(
            'backend.providers.model_discovery.httpx.AsyncClient',
            side_effect=lambda **kwargs: client(transport=transport, **kwargs),
        ):
            self.assertEqual(await fetch_ollama_models(), [])
        start.assert_not_called()

    async def test_image_parts_become_native_ollama_images(self):
        first = {'role': 'system', 'content': 'Image fixture'}
        user = {'role': 'user', 'content': 'Describe', 'content_parts': [
            {'type': 'text', 'text': 'Describe'},
            {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,iVBORw0KGgo='}},
            {'type': 'image_url', 'image_url': {'url': '/api/media/unavailable'}},
        ]}

        def respond(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": []})
            self.assertEqual(request.url.path, '/api/chat')
            body = json.loads(request.content)
            self.assertEqual(body.get('options'), {'num_ctx': 4096})
            self.assertEqual(body['messages'], [first, {
                'role': 'user', 'content': 'Describe', 'images': ['iVBORw0KGgo='],
            }])
            return httpx.Response(200, json={'message': {'content': 'Fixture answer'}, 'done': True})

        client = httpx.AsyncClient
        transport = httpx.MockTransport(respond)
        with patch('backend.providers.ollama._try_start_ollama', new_callable=AsyncMock), patch(
            'backend.providers.ollama.httpx.AsyncClient',
            side_effect=lambda **kwargs: client(transport=transport, **kwargs),
        ):
            provider = OllamaProvider(_make_ollama_config())
            chunks = [chunk async for chunk in provider.stream_completion('ollama/fixture', [first, user], temperature=None)]
        self.assertEqual(chunks[0].text, 'Fixture answer')
        self.assertIn('content_parts', user)

    async def test_native_thinking_options_and_stream(self):
        payloads = []
        cases = [(['low', 'high'], 'high', 'high'), ([True, False], 'on', True),
                 ([True, False], 'off', False), ([False], 'off', None),
                 (['low', 'high'], 'medium', None), (None, 'high', None),
                 (['low', 'high'], 'none', None)]
        for advertised, selection, expected in cases:
            reset_model_details_cache()
            with self.subTest(advertised=advertised, selection=selection):
                def respond(request, _advertised=advertised):
                    if request.url.path == "/api/tags":
                        return httpx.Response(200, json={"models": []})
                    body = json.loads(request.content)
                    self.assertEqual(body['model'], 'fixture:latest')
                    if request.url.path == '/api/show':
                        return httpx.Response(200, json={'thinking': {'values': _advertised}})
                    self.assertEqual(request.url.path, '/api/chat')
                    payloads.append(body)
                    return httpx.Response(200, text='\n'.join([
                        json.dumps({'message': {'thinking': 'Fixture thinking'}, 'done': False}),
                        json.dumps({'message': {'content': 'Fixture answer'}, 'done': True}),
                    ]))

                client = httpx.AsyncClient
                transport = httpx.MockTransport(respond)
                with patch('backend.providers.ollama._try_start_ollama', new_callable=AsyncMock), patch(
                    'backend.providers.ollama.httpx.AsyncClient',
                    side_effect=lambda _client=client, _transport=transport, **kwargs: _client(transport=_transport, **kwargs),
                ):
                    provider = OllamaProvider(_make_ollama_config())
                    chunks = [chunk async for chunk in provider.stream_completion(
                        'ollama/fixture:latest', [{'role': 'user', 'content': 'Hello'}],
                        reasoning_effort=selection,
                    )]
                if expected is None:
                    self.assertNotIn('think', payloads[-1])
                else:
                    self.assertEqual(payloads[-1]['think'], expected)
                self.assertEqual(chunks[0].reasoning, 'Fixture thinking')
                self.assertIsNone(chunks[0].text)
                self.assertEqual(chunks[1].text, 'Fixture answer')
                self.assertTrue(chunks[1].terminal)


def _make_openai_config() -> ProviderConfig:
    """Create an OpenAI-compatible provider config for testing."""
    return ProviderConfig(
        provider_id="test",
        label="Test Provider",
        local=False,
        env_key_name="TEST_API_KEY",
        api_base="http://localhost:8000/v1",
        model_endpoint="http://localhost:8000/v1/models",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="test/",
    )


class OllamaCatalogToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_installed_metadata_drives_a_native_chart_round_trip(self):
        from backend import providers
        from backend.response_events import ResponseEventType
        from backend.tools.charts import CHART_TOOL_NAME

        requests = []
        details = {"capabilities": ["completion", "tools", "thinking"], "thinking": {"values": [True, False]}}
        data = {"title": "Fixture", "rows": [{"label": "North", "value": 4}]}

        def respond(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": []})
            body = json.loads(request.content)
            self.assertEqual(body["model"], "renamed-fixture:latest")
            requests.append((request.url.path, body))
            if request.url.path == "/api/show":
                return httpx.Response(200, json=details)
            self.assertEqual(request.url.path, "/api/chat")
            self.assertEqual([tool["function"]["name"] for tool in body["tools"]], [CHART_TOOL_NAME])
            self.assertIs(body["think"], False)
            if body["messages"][-1]["role"] == "tool":
                self.assertEqual(body["messages"][-1]["tool_name"], CHART_TOOL_NAME)
                self.assertEqual(body["messages"][-2]["tool_calls"][0]["function"]["arguments"], data)
                return httpx.Response(200, json={"message": {"content": "Chart ready."}, "done": True, "done_reason": "stop"})
            return httpx.Response(200, text="\n".join([
                json.dumps({"message": {"tool_calls": [{"function": {"name": CHART_TOOL_NAME, "arguments": data}}]},
                            "done": False}),
                json.dumps({"message": {}, "done": True, "done_reason": "stop", "eval_count": 9}),
            ]))

        client = httpx.AsyncClient
        transport = httpx.MockTransport(respond)
        with (patch("backend.providers.ollama._try_start_ollama", new_callable=AsyncMock),
              patch("backend.providers.ollama.httpx.AsyncClient",
                    side_effect=lambda **kwargs: client(transport=transport, **kwargs)),
              patch.object(providers, "resolve_api_key", new_callable=AsyncMock, return_value=None),
              patch.object(providers, "list_models", new_callable=AsyncMock) as unrelated):
            events = [event async for event in providers.stream_response_events(
                "ollama::ollama/renamed-fixture:latest", [{"role": "user", "content": "Create a bar chart."}],
                None, reasoning_effort="off",
            )]
            unrelated.assert_not_awaited()
        self.assertEqual([path for path, _ in requests], ["/api/show", "/api/chat", "/api/chat"])
        self.assertTrue(any(event.type == ResponseEventType.USAGE for event in events))
        self.assertTrue(any(event.type == ResponseEventType.ARTIFACT_START for event in events))
        self.assertEqual(events[-1].type, ResponseEventType.MESSAGE_END)


class NVIDIAThinkingTests(unittest.IsolatedAsyncioTestCase):
    async def test_hosted_nemotron_controls_and_separate_reasoning(self):
        from backend.providers.nvidia import NVIDIAProvider, nvidia_reasoning_options

        model = 'nvidia/nemotron-3.5-super-vl-120b-a12b'
        hosted = 'https://integrate.api.nvidia.com/v1'
        local = 'http://127.0.0.1:8080/v1'
        cases = [
            (model, hosted, 'low', 'low'), (model, hosted, 'high', 'high'),
            (model, hosted, 'off', 'none'), (model, hosted, None, None),
            (model, hosted, 'medium', None), (model, local, 'high', None),
            ('stepfun-ai/step-5-preview', hosted, 'high', None),
        ]
        self.assertEqual(list(nvidia_reasoning_options(f'nvidia::nvidia_nim/{model}', hosted)), ['low', 'high', 'off'])
        client = httpx.AsyncClient
        provider = NVIDIAProvider(_make_ollama_config())
        for name, base_url, effort, wire_effort in cases:
            with self.subTest(name=name, base_url=base_url, effort=effort):
                def respond(request, _base_url=base_url, _name=name, _wire_effort=wire_effort):
                    self.assertEqual(str(request.url), f'{_base_url}/chat/completions')
                    body = json.loads(request.content)
                    self.assertEqual(body['model'], _name)
                    if _wire_effort is None:
                        self.assertNotIn('reasoning_effort', body)
                    else:
                        self.assertEqual(body['reasoning_effort'], _wire_effort)
                    self.assertNotIn('temperature', body)
                    self.assertNotIn('max_tokens', body)
                    chunks = [
                        {'choices': [{'delta': {'reasoning_content': 'Thinking'}}]},
                        {'choices': [{'delta': {'content': 'Answer'}, 'finish_reason': 'stop'}]},
                    ]
                    return httpx.Response(200, text=''.join(f'data: {json.dumps(chunk)}\n\n' for chunk in chunks)
                                          + 'data: [DONE]\n\n')

                transport = httpx.MockTransport(respond)
                with patch('backend.providers.nvidia.settings') as settings, patch(
                    'backend.providers.nvidia.httpx.AsyncClient',
                    side_effect=lambda _transport=transport, **kwargs: client(transport=_transport, **kwargs),
                ):
                    settings.NVIDIA_NIM_BASE_URL = base_url
                    chunks = [chunk async for chunk in provider.stream_completion(
                        f'nvidia::nvidia_nim/{name}', [{'role': 'user', 'content': 'Hello'}],
                        temperature=None, reasoning_effort=effort, api_key='fixture', include_metadata=True,
                    )]
                self.assertEqual(chunks[0].reasoning, 'Thinking')
                self.assertIsNone(chunks[0].text)
                self.assertEqual(chunks[1].text, 'Answer')
                self.assertTrue(chunks[-1].terminal)


class ProviderTemperatureTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_openai_filters_sampling_against_the_effective_reasoning_effort(self):
        from dataclasses import replace

        from backend.providers.openai_compatible import OpenAIProvider
        from openai import AsyncOpenAI

        requests = []

        def respond(request):
            self.assertEqual(request.url.path, "/v1/chat/completions")
            self.assertEqual(request.headers["Authorization"], "Bearer fixture")
            body = json.loads(request.content)
            requests.append(body)
            chunk = {
                "id": "fixture", "object": "chat.completion.chunk", "created": 0, "model": body["model"],
                "choices": [{"index": 0, "delta": {"content": "Reply"}, "finish_reason": "stop"}],
            }
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                                  text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n")

        config = replace(_make_ollama_config(), provider_id="openai", api_base="https://openai.example.test/v1")
        provider = OpenAIProvider(config)
        transport = httpx.MockTransport(respond)
        cases = [
            ("gpt-6-astra", "off", None, {}),
            ("gpt-6.1-sol", "extra_high", "xhigh", {}),
            ("gpt-6-luna", None, None, {}),
            ("gpt-6-luna", "off", "none", {"temperature": 0, "top_p": 0.8}),
            ("gpt-5.4-2026-03-05", None, None, {"temperature": 0, "top_p": 0.8}),
            ("gpt-4.1-mini", "high", None, {"temperature": 0, "top_p": 0.8, "presence_penalty": 0}),
        ]
        with patch("backend.providers.openai_compatible.AsyncOpenAI", side_effect=lambda **kwargs: AsyncOpenAI(
            http_client=httpx.AsyncClient(transport=transport), **kwargs,
        )):
            for model, effort, wire_effort, sampling in cases:
                with self.subTest(model=model, effort=effort):
                    chunks = [chunk async for chunk in provider.stream_completion(
                        f"openai/{model}", [{"role": "user", "content": "Hello"}], temperature=0,
                        max_tokens=4096, reasoning_effort=effort, api_key="fixture",
                        sampling={"top_p": 0.8, "top_k": 15, "presence_penalty": 0},
                    )]
                    self.assertTrue(any(chunk.text == "Reply" for chunk in chunks))
                    body = requests[-1]
                    self.assertEqual(body["model"], model)
                    self.assertEqual(body.get("reasoning_effort"), wire_effort)
                    self.assertEqual(body["max_completion_tokens"], 4096)
                    self.assertNotIn("max_tokens", body)
                    actual = {key: body[key] for key in ("temperature", "top_p", "top_k", "presence_penalty") if key in body}
                    self.assertEqual(actual, sampling)

    async def test_openrouter_uses_the_completion_token_parameter(self):
        from dataclasses import replace

        from backend.providers.openai_compatible import OpenRouterProvider

        requests = []

        def respond(request):
            self.assertEqual(str(request.url), "https://openrouter.example.test/api/v1/chat/completions")
            requests.append(json.loads(request.content))
            return httpx.Response(
                200, headers={"Content-Type": "text/event-stream"},
                text='data: {"id":"fixture","object":"chat.completion.chunk","created":0,'
                     '"model":"openai/gpt-4","choices":[{"index":0,"delta":{"content":"Reply"},'
                     '"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',
            )

        config = replace(
            _make_ollama_config(), provider_id="openrouter", api_base="https://openrouter.example.test/api/v1",
        )
        provider = OpenRouterProvider(config)
        messages = [{"role": "user", "content": "Hello"}]
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch("litellm.aclient_session", client):
                for model, limit in (("openrouter/openai/gpt-4", 512), ("openrouter/auto", None), ("openai/gpt-4", None)):
                    chunks = [chunk async for chunk in provider.stream_completion(
                        model, messages, max_tokens=limit, api_key="openrouter-limit-fixture",
                        sampling={"top_k": 17, "top_p": 0.8, "frequency_penalty": -0.5, "presence_penalty": 0}
                        if limit else None,
                    )]
                    self.assertTrue(any(chunk.text == "Reply" for chunk in chunks))
        self.assertEqual([body["model"] for body in requests], ["openai/gpt-4", "openrouter/auto", "openai/gpt-4"])
        self.assertEqual(requests[0]["max_completion_tokens"], 512)
        self.assertNotIn("max_completion_tokens", requests[1])
        self.assertTrue(all("max_tokens" not in request for request in requests))
        self.assertTrue(all(request.get("stream_options") == {"include_usage": True} for request in requests))
        sampling = {"top_k": 17, "top_p": 0.8, "frequency_penalty": -0.5, "presence_penalty": 0}
        self.assertEqual({key: requests[0].get(key) for key in sampling}, sampling)
        self.assertTrue(all(key not in requests[1] for key in sampling))

    async def test_litellm_adapters_omit_auto_temperature_and_keep_zero(self):
        from backend.providers.anthropic import AnthropicProvider
        from backend.providers.gemini import GeminiProvider
        from backend.providers.litellm_fallback import LiteLLMProvider

        async def empty_stream():
            for chunk in ():
                yield chunk

        for provider_class in (OpenAICompatibleProvider, AnthropicProvider, GeminiProvider, LiteLLMProvider):
            provider = provider_class(_make_ollama_config())
            for temperature in (None, 0.0):
                with self.subTest(provider=provider_class.__name__, temperature=temperature):
                    with patch('litellm.acompletion', return_value=empty_stream()) as completion:
                        async for _ in provider.stream_completion('fixture', [], temperature=temperature):
                            self.fail('Empty fixture stream should not produce chunks')
                    sent = completion.call_args.kwargs
                    if temperature is None:
                        self.assertNotIn('temperature', sent)
                    else:
                        self.assertEqual(sent['temperature'], 0.0)

    async def test_anthropic_preserves_older_temperature_controls(self):
        from backend.providers.anthropic import AnthropicProvider

        async def empty_stream():
            for chunk in ():
                yield chunk

        provider = AnthropicProvider(_make_ollama_config())
        cases = (
            ('anthropic/claude-sonnet-4-6', True),
            ('anthropic/claude-opus-4-7', False),
            ('anthropic::anthropic/claude-sonnet-5', False),
            ('anthropic/claude-fable-5-2-20261021', False),
        )
        for model_id, supports_temperature in cases:
            with self.subTest(model=model_id):
                with patch('litellm.acompletion', return_value=empty_stream()) as completion:
                    chunks = [chunk async for chunk in provider.stream_completion(
                        model_id, [], temperature=0, sampling={'top_p': 0.9},
                    )]
                self.assertEqual(chunks, [])
                sent = completion.call_args.kwargs
                if supports_temperature:
                    self.assertEqual(sent['temperature'], 0)
                else:
                    self.assertNotIn('temperature', sent)
                self.assertNotIn('top_p', sent)


class ClaudeAdaptiveStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_failures_can_be_normalized_without_reading_provider_body(self):
        from backend.providers.anthropic import AnthropicProvider
        from backend.response_events import normalize_error

        cases = (
            (429, "rate limit body", httpx.HTTPStatusError, True),
            (200, 'data: {"type":"error","error":{"type":"overloaded_error"}}\n\n', httpx.HTTPStatusError, True),
            (200, 'data: {"type":"message_stop"}\n\n', httpx.RemoteProtocolError, True),
        )
        client_type = httpx.AsyncClient
        for status, body, error_type, retryable in cases:
            with self.subTest(status=status, error=error_type.__name__):
                transport = httpx.MockTransport(lambda _request, _body=body, _status=status: httpx.Response(_status, text=_body))
                provider = AnthropicProvider(_make_ollama_config())
                with patch("backend.providers.anthropic.httpx.AsyncClient", side_effect=lambda _transport=transport, **options: client_type(
                    transport=_transport, **options,
                )), self.assertRaises(error_type) as raised:
                    async for _ in provider.stream_completion(
                        "anthropic/claude-haiku-5-5", [{"role": "user", "content": "A short note"}],
                        api_key="fixture-key", include_metadata=True,
                    ):
                        self.fail("A failed stream must not emit a terminal chunk")
                self.assertEqual(normalize_error(raised.exception).retryable, retryable)
                self.assertNotIn(body, str(raised.exception))


class GeminiThinkingTests(unittest.IsolatedAsyncioTestCase):
    async def test_auto_image_request_uses_google_compatibility_endpoint(self):
        from backend.providers.gemini import GeminiProvider
        from openai import AsyncOpenAI

        model = 'gemini-2.5-flash'
        parts = [
            {'type': 'text', 'text': 'Describe the image'},
            {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,iVBORw0KGgo='}},
        ]

        def respond(request):
            self.assertEqual(str(request.url),
                             'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions')
            body = json.loads(request.content)
            self.assertEqual(body['model'], model)
            self.assertEqual(body['messages'], [{'role': 'user', 'content': parts}])
            self.assertNotIn('reasoning_effort', body)
            return httpx.Response(200, headers={'Content-Type': 'text/event-stream'}, text='data: [DONE]\n\n')

        provider = GeminiProvider(_make_ollama_config())
        transport = httpx.MockTransport(respond)
        with patch('backend.providers.gemini.AsyncOpenAI', side_effect=lambda **kwargs: AsyncOpenAI(
            http_client=httpx.AsyncClient(transport=transport), **kwargs,
        )):
            self.assertEqual([chunk async for chunk in provider.stream_completion(
                f'gemini/{model}', [{'role': 'user', 'content': 'Describe the image', 'content_parts': parts}],
                temperature=None, api_key='gemini-fixture',
            )], [])

    async def test_supported_effort_reaches_google_compatibility_endpoint(self):
        from backend.providers.gemini import GeminiProvider, gemini_reasoning_options
        from openai import AsyncOpenAI

        cases = [
            ('gemini-2.5-flash', 'off', 'none'),
            ('gemini-2.5-pro', 'medium', 'medium'),
            ('gemini-3.1-flash-lite', 'minimal', 'minimal'),
            ('gemini-3.8-flash', 'high', 'high'),
            ('gemini-4-carbon', 'low', 'low'),
            ('gemini-4-argon', 'extra_high', None),
            ('gemini-4-hydrogen', 'extra_high', 'xhigh'),
            ('gemini-4-hydrogen', None, None),
        ]
        provider = GeminiProvider(_make_ollama_config())
        for model, choice, wire_choice in cases:
            with self.subTest(model=model, choice=choice):
                self.assertEqual(gemini_reasoning_options(f'gemini::gemini/{model}').get(choice), wire_choice)

                def respond(request, _model=model, _wire_choice=wire_choice):
                    self.assertEqual(str(request.url),
                                     'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions')
                    self.assertEqual(request.headers['Authorization'], 'Bearer gemini-fixture')
                    body = json.loads(request.content)
                    self.assertEqual(body['model'], _model)
                    if _wire_choice is None:
                        self.assertNotIn('reasoning_effort', body)
                    else:
                        self.assertEqual(body['reasoning_effort'], _wire_choice)
                    if _model.startswith(('gemini-3.', 'gemini-4-')):
                        self.assertNotIn('temperature', body)
                    else:
                        self.assertEqual(body['temperature'], 0)
                    self.assertEqual(body['messages'], [{'role': 'user', 'content': 'Explain'}])
                    chunk = {'id': 'fixture', 'object': 'chat.completion.chunk', 'created': 0, 'model': _model,
                             'choices': [{'index': 0, 'delta': {'reasoning_content': 'Reason', 'content': 'Answer'},
                                          'finish_reason': 'stop'}]}
                    return httpx.Response(200, headers={'Content-Type': 'text/event-stream'},
                                          text=f'data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n')

                transport = httpx.MockTransport(respond)
                with patch('backend.providers.gemini.AsyncOpenAI', side_effect=lambda _transport=transport, **kwargs: AsyncOpenAI(
                    http_client=httpx.AsyncClient(transport=_transport), **kwargs,
                )):
                    chunks = [chunk async for chunk in provider.stream_completion(
                        f'gemini/{model}', [{'role': 'user', 'content': 'Explain', 'parts': None}],
                        temperature=0, reasoning_effort=choice, api_key='gemini-fixture', include_metadata=True,
                    )]
                self.assertEqual(chunks[0].reasoning, 'Reason')
                self.assertEqual(chunks[0].text, 'Answer')
                self.assertTrue(chunks[0].terminal)

    async def test_unknown_and_unsupported_effort_keep_native_gemini_request(self):
        from backend.providers.gemini import GeminiProvider

        async def empty_stream():
            for chunk in ():
                yield chunk

        provider = GeminiProvider(_make_ollama_config())
        for model, choice in [('gemini-2.5-pro', 'off'), ('gemini-2.0-flash', 'high'), ('gemini-3.8-flash', None)]:
            with self.subTest(model=model, choice=choice):
                with patch('backend.providers.gemini.AsyncOpenAI') as compat, patch(
                    'litellm.acompletion', return_value=empty_stream(),
                ) as completion:
                    async for _ in provider.stream_completion(f'gemini/{model}', [], reasoning_effort=choice):
                        self.fail('Empty fixture stream should not produce chunks')
                compat.assert_not_called()
                self.assertEqual(completion.call_args.kwargs['model'], f'gemini/{model}')
                self.assertNotIn('reasoning_effort', completion.call_args.kwargs)
                if model.startswith('gemini-3.'):
                    self.assertNotIn('temperature', completion.call_args.kwargs)
                else:
                    self.assertEqual(completion.call_args.kwargs['temperature'], 0.7)


class TestBaseProvider(unittest.TestCase):
    """Tests for BaseProvider abstract class."""

    def test_base_provider_is_abstract(self):
        """BaseProvider should not be instantiable directly."""
        with self.assertRaises(TypeError):
            BaseProvider()

    def test_base_provider_subclass_must_implement(self):
        """Subclasses must implement abstract methods."""
        class IncompleteProvider(BaseProvider):
            pass

        with self.assertRaises(TypeError):
            IncompleteProvider()


class TestKeyResolver(unittest.IsolatedAsyncioTestCase):
    """Tests for resolve_api_key function."""

    async def asyncSetUp(self):
        await reset_db()
        self.session = AsyncSessionLocal()

    async def asyncTearDown(self):
        await self.session.close()

    async def test_resolve_api_key_returns_none_for_unknown_provider(self):
        """Should return None for unknown provider."""
        result = await resolve_api_key("unknown_provider", self.session)
        self.assertIsNone(result)

    async def test_resolve_api_key_returns_none_for_provider_without_key(self):
        """Should return None for provider with no API key set."""
        result = await resolve_api_key("ollama", self.session)
        self.assertIsNone(result)

    async def test_get_db_keys_returns_dict(self):
        """Should return dict of provider keys from DB."""
        keys = await get_db_keys(self.session)
        self.assertIsInstance(keys, dict)

    def test_get_static_env_key_returns_none_for_unknown(self):
        """Should return None for unknown provider ID."""
        result = get_static_env_key("unknown_provider_id_that_does_not_exist")
        self.assertIsNone(result)


class TestOllamaProvider(unittest.IsolatedAsyncioTestCase):
    """Tests for OllamaProvider."""

    async def asyncSetUp(self):
        await reset_db()
        self.session = AsyncSessionLocal()

    async def asyncTearDown(self):
        await self.session.close()

    def test_ollama_provider_creation(self):
        """Test OllamaProvider can be instantiated with config."""
        config = _make_ollama_config()
        provider = OllamaProvider(config)
        self.assertEqual(provider.config.provider_id, "ollama")
        self.assertEqual(provider.config.label, "Ollama")

    def test_ollama_provider_requires_config(self):
        """Test OllamaProvider requires config parameter."""
        with self.assertRaises(TypeError):
            OllamaProvider()

    @patch('backend.providers.ollama.httpx.AsyncClient')
    async def test_list_models_empty_on_connection_error(self, mock_client):
        """Should return empty list on connection error."""
        import httpx

        mock_client.return_value.__aenter__.return_value.get.side_effect = httpx.ConnectError("Connection refused")

        config = _make_ollama_config()
        provider = OllamaProvider(config)
        models = await provider.list_models()

        self.assertEqual(models, [])

    @patch('backend.providers.ollama.httpx.AsyncClient')
    async def test_list_models_filters_non_chat(self, mock_client):
        """Should filter out non-chat models."""
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "models": [
                {"name": "llama3:latest", "details": {"families": ["llama"], "parameter_size": "8B"}},
                {"name": "nomic-embed-text:latest", "details": {"families": ["bert"], "parameter_size": "137M"}},
            ]
        }
        mock_client.return_value.__aenter__.return_value.get.return_value = mock_response

        config = _make_ollama_config()
        provider = OllamaProvider(config)
        models = await provider.list_models()

        # Only llama3:latest should be returned (chat model)
        self.assertEqual(len(models), 1)
        self.assertEqual(models[0].litellm_id, "ollama/llama3:latest")


class TestOpenAICompatibleProvider(unittest.IsolatedAsyncioTestCase):
    """Tests for OpenAICompatibleProvider."""

    async def asyncSetUp(self):
        await reset_db()
        self.session = AsyncSessionLocal()

    async def asyncTearDown(self):
        await self.session.close()

    def test_openai_compatible_creation(self):
        """Test OpenAICompatibleProvider can be instantiated with config."""
        config = _make_openai_config()
        provider = OpenAICompatibleProvider(config, api_key="test-key")
        self.assertEqual(provider.config.provider_id, "test")
        self.assertEqual(provider.api_key, "test-key")

    def test_openai_compatible_requires_config(self):
        """Test OpenAICompatibleProvider requires config parameter."""
        with self.assertRaises(TypeError):
            OpenAICompatibleProvider()

    @patch('backend.providers.openai_compatible.httpx.AsyncClient')
    async def test_list_models_handles_error(self, mock_client):
        """Should handle API errors gracefully."""
        import httpx

        mock_client.return_value.__aenter__.return_value.get.side_effect = httpx.HTTPStatusError(
            "Not Found", request=MagicMock(), response=MagicMock(status_code=404)
        )

        config = _make_openai_config()
        provider = OpenAICompatibleProvider(config, api_key="test-key")
        models = await provider.list_models()

        self.assertEqual(models, [])

    @patch('backend.providers.openai_compatible.httpx.AsyncClient')
    async def test_list_models_filters_completion_models(self, mock_client):
        """Should filter out non-chat models based on NON_CHAT_MARKERS."""
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "data": [
                {"id": "gpt-4", "owned_by": "openai"},
                {"id": "text-embedding-ada-002", "owned_by": "openai"},  # embedding model - should be filtered
                {"id": "gpt-3.5-turbo", "owned_by": "openai"},
            ]
        }
        mock_client.return_value.__aenter__.return_value.get.return_value = mock_response

        config = _make_openai_config()
        provider = OpenAICompatibleProvider(config, api_key="test-key")
        models = await provider.list_models()

        # Should keep gpt-4 and gpt-3.5-turbo, filter out text-embedding-ada-002
        model_ids = [m.litellm_id for m in models]
        self.assertIn("test/gpt-4", model_ids)
        self.assertIn("test/gpt-3.5-turbo", model_ids)
        self.assertNotIn("test/text-embedding-ada-002", model_ids)


class TestProviderRegistry(unittest.IsolatedAsyncioTestCase):
    """Tests for ProviderRegistry."""

    async def asyncSetUp(self):
        await reset_db()
        self.session = AsyncSessionLocal()
        # Initialize the registry
        from backend.providers.registry import init_provider_registry
        init_provider_registry()
        self.registry = ProviderRegistry()

    async def asyncTearDown(self):
        await self.session.close()

    def test_registry_creation(self):
        """Test registry can be created."""
        self.assertIsNotNone(self.registry)

    def test_get_all_configs(self):
        """Should return dict of all provider configs."""
        configs = self.registry.get_all_configs()
        self.assertIsInstance(configs, dict)
        self.assertGreater(len(configs), 0)

        # Check structure
        for pid, config in configs.items():
            self.assertEqual(pid, config.provider_id)
            self.assertIsInstance(config.label, str)
            self.assertIsInstance(config.local, bool)

    def test_get_provider_config(self):
        """Should return config for known provider."""
        config = self.registry.get_config("ollama")
        self.assertIsNotNone(config)
        self.assertEqual(config.provider_id, "ollama")

    def test_get_provider_config_unknown(self):
        """Should return None for unknown provider."""
        config = self.registry.get_config("unknown_provider")
        self.assertIsNone(config)

    def test_get_provider_config_openai(self):
        """Should return config for OpenAI."""
        config = self.registry.get_config("openai")
        self.assertIsNotNone(config)
        self.assertEqual(config.provider_id, "openai")

    def test_all_provider_ids(self):
        """Should return list of all provider IDs."""
        ids = self.registry.all_provider_ids()
        self.assertIsInstance(ids, list)
        self.assertGreater(len(ids), 0)
        self.assertIn("ollama", ids)
        self.assertIn("openai", ids)

    def test_all_non_local_ids(self):
        """Should return list of non-local provider IDs."""
        ids = self.registry.all_non_local_ids()
        self.assertIsInstance(ids, list)
        self.assertIn("openai", ids)
        self.assertIn("anthropic", ids)
        self.assertNotIn("ollama", ids)


class TestModelDiscovery(unittest.IsolatedAsyncioTestCase):
    """Tests for model discovery module."""

    async def asyncSetUp(self):
        await reset_db()
        self.session = AsyncSessionLocal()

    async def asyncTearDown(self):
        await self.session.close()

    def test_fetch_ollama_models_importable(self):
        """fetch_ollama_models should be importable."""
        from backend.providers.model_discovery import fetch_ollama_models
        self.assertTrue(callable(fetch_ollama_models))

    @patch('backend.providers.model_discovery.httpx.AsyncClient')
    async def test_fetch_models_from_provider_empty_on_error(self, mock_client):
        """Should return empty list on API error."""
        import httpx

        mock_client.return_value.__aenter__.return_value.get.side_effect = httpx.HTTPStatusError(
            "Not Found", request=MagicMock(), response=MagicMock(status_code=404)
        )

        config = _make_openai_config()
        config.provider_id = "test"

        models = await fetch_models_from_provider("test-key", config)

        self.assertEqual(models, [])


def test_mock_provider_requires_explicit_test_mode(monkeypatch):
    from backend import llm, providers
    from backend.providers.mock_provider import MOCK_MODEL_ID, mock_enabled
    from pytest import raises

    monkeypatch.setenv("SANGAM_MOCK_PROVIDER", "1")
    monkeypatch.delenv("TEST_MODE", raising=False)
    assert not mock_enabled()
    assert llm._resolve_model(MOCK_MODEL_ID) is None
    with raises(ValueError, match="requires explicit test mode"):
        providers._resolve_model(MOCK_MODEL_ID)
    assert "mock" not in providers.list_providers_static()
    monkeypatch.setenv("TEST_MODE", "1")
    assert mock_enabled()
    assert llm._resolve_model(MOCK_MODEL_ID).provider_id == "mock"
    assert providers._resolve_model(MOCK_MODEL_ID) == ("mock", "smoke-test")
    monkeypatch.delenv("SANGAM_MOCK_PROVIDER")
    assert not mock_enabled()
    assert llm._resolve_model(MOCK_MODEL_ID) is None


class TestProviderInit(unittest.TestCase):
    """Tests for providers __init__ module."""

    def test_imports_work(self):
        """All provider modules should import without error."""
        self.assertTrue(True)


class ProviderAdapterLocalPathTests(unittest.IsolatedAsyncioTestCase):
    """December 5 P1 batch (SG-0431/0435/0436/0440/0439/0442): the
    registry-only adapters gain chat-boundary coverage. Every test uses
    fake keys/models and mocked transports only — live account acceptance
    stays BLOCKED in each row's decision text."""

    async def test_openai_non_profile_model_uses_litellm_fallthrough(self):
        """SG-0431: gpt-4o-mini has no openai_chat_profile, so the native
        SDK branch is skipped and litellm.acompletion carries the call."""
        from types import SimpleNamespace

        from backend.providers.openai_compatible import OpenAIProvider

        tools = [{"type": "function", "function": {"name": "calculator", "parameters": {}}}]

        async def fake_stream(*args, **kwargs):
            yield SimpleNamespace(choices=[SimpleNamespace(
                delta=SimpleNamespace(content="Reply", reasoning_content=None, tool_calls=None),
                finish_reason=None,
            )], usage=None)
            yield SimpleNamespace(choices=[SimpleNamespace(
                delta=SimpleNamespace(content=None, reasoning_content=None, tool_calls=[
                    SimpleNamespace(index=0, id="call-1", type="function", function=SimpleNamespace(
                        name="calculator", arguments='{"expression": "6*7"}',
                    )),
                ]),
                finish_reason="tool_calls",
            )], usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15})

        provider = OpenAIProvider(_make_registry_openai_config(), "fixture")
        with patch("litellm.acompletion", return_value=fake_stream()) as completion:
            chunks = [chunk async for chunk in provider.stream_completion(
                "openai/gpt-4o-mini", [{"role": "user", "content": "What is 6 times 7?"}],
                temperature=0, max_tokens=512, reasoning_effort="high",
                api_key="fixture", tools=tools, include_metadata=True,
            )]
        sent = completion.call_args.kwargs
        self.assertEqual(sent["model"], "openai/gpt-4o-mini")
        self.assertEqual(sent["temperature"], 0)
        self.assertEqual(sent["max_tokens"], 512)
        self.assertEqual(sent["tools"], tools)
        self.assertEqual(sent["reasoning_effort"], "high")
        self.assertEqual(sent["api_base"], "https://api.openai.com/v1")
        self.assertEqual(sent["api_key"], "fixture")
        self.assertTrue(sent["stream"])
        self.assertEqual(chunks[0].text, "Reply")
        self.assertEqual(chunks[1].tool_calls[0]["function"]["name"], "calculator")
        self.assertTrue(chunks[1].terminal)
        self.assertEqual(chunks[1].usage.input_tokens, 10)
        self.assertEqual(chunks[1].usage.output_tokens, 5)

    async def test_openai_litellm_fallthrough_omits_none_temperature_and_propagates_errors(self):
        """SG-0431: temperature None is omitted (never sent as null) and a
        LiteLLM failure surfaces instead of an empty reply."""
        from backend.providers.openai_compatible import OpenAIProvider

        async def empty_stream(*args, **kwargs):
            if False:
                yield None

        provider = OpenAIProvider(_make_registry_openai_config(), "fixture")
        with patch("litellm.acompletion", return_value=empty_stream()) as completion:
            chunks = [chunk async for chunk in provider.stream_completion(
                "openai/gpt-4o-mini", [{"role": "user", "content": "Hi"}], temperature=None, api_key="fixture",
            )]
        self.assertEqual(chunks, [])
        self.assertNotIn("temperature", completion.call_args.kwargs)
        with patch("litellm.acompletion", side_effect=RuntimeError("fixture provider failure")), self.assertRaises(RuntimeError):
            async for _ in provider.stream_completion(
                "openai/gpt-4o-mini", [{"role": "user", "content": "Hi"}], api_key="fixture",
            ):
                pass

    async def test_groq_gpt_oss_native_path(self):
        """SG-0435: GPT-OSS models use the native AsyncOpenAI path with the
        published controls; reasoning is suppressed and x_groq usage kept."""
        from backend.providers.groq_models import GROQ_GPT_OSS_OUTPUT_LIMIT
        from backend.providers.openai_compatible import GroqProvider
        from openai import AsyncOpenAI

        requests = []

        def respond(request):
            self.assertEqual(str(request.url), "https://api.groq.com/openai/v1/chat/completions")
            self.assertEqual(request.headers["Authorization"], "Bearer fixture")
            body = json.loads(request.content)
            requests.append(body)
            chunks = [
                {"id": "fixture", "object": "chat.completion.chunk", "created": 0, "model": body["model"],
                 "choices": [{"index": 0, "delta": {"reasoning_content": "Hidden", "content": "Reply"},
                              "finish_reason": None}]},
                {"id": "fixture", "object": "chat.completion.chunk", "created": 0, "model": body["model"],
                 "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                 "x_groq": {"usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}}},
            ]
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                                  text="".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)
                                  + "data: [DONE]\n\n")

        config = _make_registry_groq_config()
        provider = GroqProvider(config, "fixture")
        transport = httpx.MockTransport(respond)
        with patch("backend.providers.openai_compatible.AsyncOpenAI", side_effect=lambda **kwargs: AsyncOpenAI(
            http_client=httpx.AsyncClient(transport=transport), **kwargs,
        )):
            chunks = [chunk async for chunk in provider.stream_completion(
                "groq/openai/gpt-oss-20b", [{"role": "user", "content": "Hello"}],
                temperature=0.5, max_tokens=1024, reasoning_effort="medium",
                api_key="fixture", sampling={"top_p": 0.8},
            )]
        body = requests[0]
        self.assertEqual(body["model"], "openai/gpt-oss-20b")
        # The SDK flattens extra_body into the top-level request body.
        self.assertIs(body["include_reasoning"], False)
        self.assertEqual(body["reasoning_effort"], "medium")
        self.assertEqual(body["temperature"], 0.5)
        self.assertEqual(body["max_completion_tokens"], 1024)
        self.assertEqual(body["top_p"], 0.8)
        self.assertEqual(body["tool_choice"], "none")
        self.assertEqual([chunk.text for chunk in chunks if chunk.text], ["Reply"])
        self.assertTrue(all(chunk.reasoning is None for chunk in chunks))
        terminal = [chunk for chunk in chunks if chunk.terminal]
        self.assertEqual(len(terminal), 1)
        self.assertEqual(terminal[0].usage.input_tokens, 7)
        self.assertEqual(terminal[0].usage.output_tokens, 3)
        with self.assertRaises(ValueError):
            async for _ in provider.stream_completion(
                "groq/openai/gpt-oss-120b", [{"role": "user", "content": "Hello"}],
                max_tokens=GROQ_GPT_OSS_OUTPUT_LIMIT + 1, api_key="fixture",
            ):
                pass

    async def test_groq_non_gpt_oss_model_uses_litellm_fallthrough(self):
        """SG-0435: a Groq model outside the GPT-OSS set routes to LiteLLM."""
        from backend.providers.openai_compatible import GroqProvider

        async def fake_stream(*args, **kwargs):
            if False:
                yield None

        provider = GroqProvider(_make_registry_groq_config(), "fixture")
        with patch("litellm.acompletion", return_value=fake_stream()) as completion:
            chunks = [chunk async for chunk in provider.stream_completion(
                "groq/llama-3.3-70b-versatile", [{"role": "user", "content": "Hi"}],
                temperature=0, api_key="fixture",
            )]
        self.assertEqual(chunks, [])
        sent = completion.call_args.kwargs
        self.assertEqual(sent["model"], "groq/llama-3.3-70b-versatile")
        self.assertEqual(sent["temperature"], 0)
        self.assertEqual(sent["api_base"], "https://api.groq.com/openai/v1")
        self.assertEqual(sent["api_key"], "fixture")

    async def test_mistral_profile_model_uses_native_path(self):
        """SG-0436: a profiled Mistral model uses the native httpx path with
        the published controls and normalized content/thinking chunks."""
        from backend.providers.openai_compatible import MistralProvider

        requests = []

        def respond(request):
            self.assertEqual(str(request.url), "https://api.mistral.ai/v1/chat/completions")
            self.assertEqual(request.headers["Authorization"], "Bearer fixture")
            body = json.loads(request.content)
            requests.append(body)
            frames = [
                {"choices": [{"delta": {"content": [
                    {"type": "thinking", "thinking": [{"type": "text", "text": "Plan"}]},
                    {"type": "text", "text": "Reply"},
                ]}, "finish_reason": None}]},
                {"choices": [{"delta": {}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13}},
            ]
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                                  text="".join(f"data: {json.dumps(frame)}\n\n" for frame in frames)
                                  + "data: [DONE]\n\n")

        provider = MistralProvider(_make_registry_mistral_config(), "fixture")
        client = httpx.AsyncClient
        transport = httpx.MockTransport(respond)
        with patch("backend.providers.openai_compatible.httpx.AsyncClient",
                   side_effect=lambda **kwargs: client(transport=transport, **kwargs)):
            chunks = [chunk async for chunk in provider.stream_completion(
                "mistral/mistral-large", [{"role": "user", "content": "Hello"}],
                temperature=0.5, max_tokens=512, reasoning_effort="medium",
                api_key="fixture", sampling={"top_p": 0.9, "top_k": 40},
            )]
        body = requests[0]
        self.assertEqual(body["model"], "mistral-large")
        self.assertEqual(body["temperature"], 0.5)
        self.assertEqual(body["max_tokens"], 512)
        self.assertEqual(body["reasoning_effort"], "medium")
        self.assertEqual(body["top_p"], 0.9)
        self.assertEqual(body["top_k"], 40)
        self.assertEqual([chunk.reasoning for chunk in chunks if chunk.reasoning], ["Plan"])
        self.assertEqual([chunk.text for chunk in chunks if chunk.text], ["Reply"])
        terminal = [chunk for chunk in chunks if chunk.terminal]
        self.assertEqual(len(terminal), 1)
        self.assertEqual(terminal[0].usage.input_tokens, 9)

    async def test_mistral_temperature_zero_requires_full_top_p(self):
        """SG-0436: Mistral rejects a non-1 top-p at temperature 0 before
        any request is sent."""
        from backend.providers.openai_compatible import MistralProvider

        provider = MistralProvider(_make_registry_mistral_config(), "fixture")
        with patch("backend.providers.openai_compatible.httpx.AsyncClient") as client, self.assertRaises(ValueError):
            async for _ in provider.stream_completion(
                "mistral/mistral-large", [{"role": "user", "content": "Hi"}],
                temperature=0, api_key="fixture", sampling={"top_p": 0.8},
            ):
                pass
        client.assert_not_called()

    async def test_mistral_non_profile_and_tools_use_litellm_fallthrough(self):
        """SG-0436: a non-profile Mistral model, and a profile model with
        tools, both route to LiteLLM instead of the native path."""
        from backend.providers.openai_compatible import MistralProvider

        async def empty_stream(*args, **kwargs):
            if False:
                yield None

        provider = MistralProvider(_make_registry_mistral_config(), "fixture")
        tools = [{"type": "function", "function": {"name": "calculator", "parameters": {}}}]
        cases = [
            ("mistral/mistral-foo", {}),
            ("mistral/mistral-large", {"tools": tools}),
        ]
        for model_id, extra in cases:
            with self.subTest(model=model_id, tools=bool(extra)):
                with patch("litellm.acompletion", return_value=empty_stream()) as completion:
                    chunks = [chunk async for chunk in provider.stream_completion(
                        model_id, [{"role": "user", "content": "Hi"}], temperature=0, api_key="fixture", **extra,
                    )]
                self.assertEqual(chunks, [])
                sent = completion.call_args.kwargs
                self.assertEqual(sent["model"], model_id)
                self.assertEqual(sent["api_base"], "https://api.mistral.ai/v1")
                if extra:
                    self.assertEqual(sent["tools"], tools)

    async def test_together_model_uses_litellm_fallthrough(self):
        """SG-0440: Together AI has no native path — the registry mapping
        routes the chat call through LiteLLM with the provider's base URL."""
        from backend.providers.openai_compatible import TogetherProvider

        tools = [{"type": "function", "function": {"name": "calculator", "parameters": {}}}]

        async def empty_stream(*args, **kwargs):
            if False:
                yield None

        provider = TogetherProvider(_make_registry_together_config(), "fixture")
        with patch("litellm.acompletion", return_value=empty_stream()) as completion:
            chunks = [chunk async for chunk in provider.stream_completion(
                # Probe model grounded in tests/test_models.py:487.
                "together/together_ai/qwq-32b", [{"role": "user", "content": "Hi"}],
                temperature=0, api_key="fixture", tools=tools,
            )]
        self.assertEqual(chunks, [])
        sent = completion.call_args.kwargs
        self.assertEqual(sent["model"], "together/together_ai/qwq-32b")
        self.assertEqual(sent["temperature"], 0)
        self.assertEqual(sent["tools"], tools)
        self.assertEqual(sent["api_base"], "https://api.together.xyz/v1")
        self.assertEqual(sent["api_key"], "fixture")

    async def test_gateway_targets_openai_compatible_servers(self):
        """SG-0439/SG-0442: the Smart Gateway provider discovers models and
        chats against an OpenAI-style server at a configurable base URL —
        the LM Studio default (1234) and the vLLM default (8000)."""
        from backend.providers.openai_compatible import SmartGatewayProvider

        async def empty_stream(*args, **kwargs):
            if False:
                yield None

        for base_url in ("http://localhost:1234/v1", "http://localhost:8000/v1"):
            with self.subTest(base_url=base_url):
                config = _make_registry_gateway_config(base_url)
                provider = SmartGatewayProvider(config)

                def respond(request, _base_url=base_url):
                    self.assertEqual(str(request.url), f"{_base_url}/models")
                    return httpx.Response(200, json={"data": [
                        {"id": "local-model"}, {"id": "embeddings-only", "type": "embeddings"},
                    ]})

                client = httpx.AsyncClient
                transport = httpx.MockTransport(respond)
                with patch("backend.providers.openai_compatible.httpx.AsyncClient",
                           side_effect=lambda _client=client, _transport=transport, **kwargs: _client(transport=_transport, **kwargs)):
                    models = await provider.list_models(api_key="local-fixture")
                self.assertEqual([m.id for m in models], ["gateway::openai/local-model"])
                self.assertTrue(all(m.provider_id == "gateway" for m in models))
                with patch("litellm.acompletion", return_value=empty_stream()) as completion:
                    chunks = [chunk async for chunk in provider.stream_completion(
                        "gateway/openai/local-model", [{"role": "user", "content": "Hi"}],
                        temperature=0, api_key="local-fixture",
                    )]
                self.assertEqual(chunks, [])
                sent = completion.call_args.kwargs
                self.assertEqual(sent["model"], "gateway/openai/local-model")
                self.assertEqual(sent["api_base"], base_url)
                self.assertEqual(sent["api_key"], "local-fixture")


def _make_registry_openai_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="openai", label="OpenAI", local=False, env_key_name="OPENAI_API_KEY",
        api_base="https://api.openai.com/v1", model_endpoint="https://api.openai.com/v1/models",
        auth_type="bearer", json_path="data", id_field="id", litellm_prefix="openai/",
    )


def _make_registry_groq_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="groq", label="Groq", local=False, env_key_name="GROQ_API_KEY",
        api_base="https://api.groq.com/openai/v1", model_endpoint="https://api.groq.com/openai/v1/models",
        auth_type="bearer", json_path="data", id_field="id", litellm_prefix="groq/",
    )


def _make_registry_mistral_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="mistral", label="Mistral", local=False, env_key_name="MISTRAL_API_KEY",
        api_base="https://api.mistral.ai/v1", model_endpoint="https://api.mistral.ai/v1/models",
        auth_type="bearer", json_path="data", id_field="id", litellm_prefix="mistral/",
    )


def _make_registry_together_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="together", label="Together AI", local=False, env_key_name="TOGETHER_API_KEY",
        api_base="https://api.together.xyz/v1", model_endpoint="https://api.together.xyz/v1/models",
        auth_type="bearer", json_path="data", id_field="id", litellm_prefix="together_ai/",
    )


def _make_registry_gateway_config(base_url: str) -> ProviderConfig:
    return ProviderConfig(
        provider_id="gateway", label="smart gateway", local=True, env_key_name="GATEWAY_API_KEY",
        api_base=base_url, model_endpoint=f"{base_url}/models",
        auth_type="bearer", json_path="data", id_field="id", litellm_prefix="openai/",
    )


if __name__ == "__main__":
    unittest.main()


_test_key = Fernet.generate_key().decode()


class ListModelsCoverageTests(unittest.TestCase):
    """Tests for list_models function covering error paths."""

    def test_list_models_resolve_api_key_returns_none(self):
        """When resolve_api_key returns None, provider is skipped (line 247)."""
        import asyncio

        from backend.providers import list_models

        mock_db = AsyncMock()

        with patch("backend.providers.list_linked_providers", new_callable=AsyncMock) as mock_linked:
            mock_linked.return_value = ["openai"]

            with patch("backend.providers.resolve_api_key", new_callable=AsyncMock) as mock_resolve:
                mock_resolve.return_value = None  # No key available

                with patch("backend.providers.fetch_ollama_models", new_callable=AsyncMock) as mock_ollama:
                    mock_ollama.return_value = []

                    async def test():
                        result = await list_models(mock_db)
                        # Should return empty list since no keys available
                        self.assertEqual(result, [])

                    asyncio.run(test())

    def test_list_models_ollama_exception_caught(self):
        """Exception in fetch_ollama_models is caught and ignored (lines 239-241)."""
        import asyncio

        from backend.providers import list_models

        mock_db = AsyncMock()

        with patch("backend.providers.list_linked_providers", new_callable=AsyncMock) as mock_linked:
            mock_linked.return_value = ["openai"]

            with patch("backend.providers.resolve_api_key", new_callable=AsyncMock) as mock_resolve:
                mock_resolve.return_value = "test-key"

                with patch("backend.providers.fetch_ollama_models", new_callable=AsyncMock) as mock_ollama:
                    mock_ollama.side_effect = Exception("Ollama connection failed")

                    with patch("backend.providers.registry.registry.get_config") as mock_get_config:
                        mock_config = MagicMock()
                        mock_config.model_endpoint = "https://api.openai.com/v1/models"
                        mock_get_config.return_value = mock_config

                        with patch("backend.providers.fetch_models_from_provider", new_callable=AsyncMock) as mock_fetch:
                            mock_fetch.return_value = []

                            async def test():
                                result = await list_models(mock_db)
                                # Should handle Ollama exception and continue
                                self.assertEqual(result, [])

                            asyncio.run(test())

    def test_list_models_registry_get_config_returns_none(self):
        """When registry.get_config returns None, provider is skipped (line 250)."""
        import asyncio

        from backend.providers import list_models

        mock_db = AsyncMock()

        with patch("backend.providers.list_linked_providers", new_callable=AsyncMock) as mock_linked:
            mock_linked.return_value = ["unknown_provider"]

            with patch("backend.providers.resolve_api_key", new_callable=AsyncMock) as mock_resolve:
                mock_resolve.return_value = "test-key"

                # Patch registry.registry.get_config (the registry object has get_config)
                with patch("backend.providers.registry.registry.get_config") as mock_get_config:
                    mock_get_config.return_value = None  # Unknown provider config

                    with patch("backend.providers.fetch_ollama_models", new_callable=AsyncMock) as mock_ollama:
                        mock_ollama.return_value = []

                        async def test():
                            result = await list_models(mock_db)
                            self.assertEqual(result, [])

                        asyncio.run(test())

    def test_list_models_fetch_models_from_provider_exception(self):
        """fetch_models_from_provider exception is caught and returns empty list (lines 253-254)."""
        import asyncio

        from backend.providers import list_models

        mock_db = AsyncMock()

        with patch("backend.providers.list_linked_providers", new_callable=AsyncMock) as mock_linked:
            mock_linked.return_value = ["openai"]

            with patch("backend.providers.resolve_api_key", new_callable=AsyncMock) as mock_resolve:
                mock_resolve.return_value = "test-key"

                with patch("backend.providers.registry.registry.get_config") as mock_get_config:
                    mock_config = MagicMock()
                    mock_config.model_endpoint = "https://api.openai.com/v1/models"
                    mock_get_config.return_value = mock_config

                    with patch("backend.providers.fetch_models_from_provider", new_callable=AsyncMock) as mock_fetch:
                        mock_fetch.side_effect = Exception("Network error")

                        with patch("backend.providers.fetch_ollama_models", new_callable=AsyncMock) as mock_ollama:
                            mock_ollama.return_value = []

                            async def test():
                                result = await list_models(mock_db)
                                # Exception caught, should return empty list for that provider
                                self.assertEqual(result, [])

                            asyncio.run(test())

    def test_list_models_asyncio_gather_exception_handling(self):
        """asyncio.gather with return_exceptions=True handles exceptions (line 264)."""
        import asyncio

        from backend.providers import list_models

        mock_db = AsyncMock()

        with patch("backend.providers.list_linked_providers", new_callable=AsyncMock) as mock_linked:
            mock_linked.return_value = ["openai", "anthropic"]

            with patch("backend.providers.resolve_api_key", new_callable=AsyncMock) as mock_resolve:
                mock_resolve.return_value = "test-key"

                with patch("backend.providers.registry.registry.get_config") as mock_get_config:
                    mock_config = MagicMock()
                    mock_config.model_endpoint = "https://api.openai.com/v1/models"
                    mock_get_config.return_value = mock_config

                    call_count = 0

                    async def mock_fetch_models(*args, **kwargs):
                        nonlocal call_count
                        call_count += 1
                        if call_count == 1:
                            raise RuntimeError("First provider failed")
                        return []

                    with patch("backend.providers.fetch_models_from_provider", side_effect=mock_fetch_models), patch("backend.providers.fetch_ollama_models", new_callable=AsyncMock) as mock_ollama:
                        mock_ollama.return_value = []

                        async def test():
                            result = await list_models(mock_db)
                            # Should continue after exception in first provider
                            self.assertEqual(result, [])

                        asyncio.run(test())


class ProviderReachableTests(unittest.TestCase):
    """Tests for _provider_reachable function covering HTTP error paths (lines 312-333)."""

    def setUp(self):
        # Import the function to test
        from backend.providers import _provider_reachable
        from backend.providers.base import ProviderConfig
        self._provider_reachable = _provider_reachable
        self.ProviderConfig = ProviderConfig

    @patch("httpx.AsyncClient")
    def test_provider_reachable_success(self, mock_client_class):
        """Provider reachable returns True on 200 response."""
        import asyncio

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()

        mock_client_instance = AsyncMock()
        mock_client_instance.get.return_value = mock_response
        mock_client_class.return_value.__aenter__.return_value = mock_client_instance

        config = self.ProviderConfig(
            provider_id="test", label="Test", local=False, env_key_name="TEST_KEY",
            api_base="https://api.test.com", model_endpoint="https://api.test.com/models",
            auth_type="bearer", json_path="", id_field="", litellm_prefix=""
        )

        async def test():
            result = await self._provider_reachable(config, "test-key")
            self.assertTrue(result)

        asyncio.run(test())

    @patch("httpx.AsyncClient")
    def test_provider_reachable_http_error(self, mock_client_class):
        """Provider reachable returns False on HTTP error (line 332-333)."""
        import asyncio

        import httpx

        mock_client_instance = AsyncMock()
        mock_client_instance.get.side_effect = httpx.HTTPError("Connection failed")
        mock_client_class.return_value.__aenter__.return_value = mock_client_instance

        config = self.ProviderConfig(
            provider_id="test", label="Test", local=False, env_key_name="TEST_KEY",
            api_base="https://api.test.com", model_endpoint="https://api.test.com/models",
            auth_type="bearer", json_path="", id_field="", litellm_prefix=""
        )

        async def test():
            result = await self._provider_reachable(config, "test-key")
            self.assertFalse(result)

        asyncio.run(test())

    @patch("httpx.AsyncClient")
    def test_provider_reachable_bearer_auth(self, mock_client_class):
        """Bearer auth adds Authorization header (lines 315-316)."""
        import asyncio

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()

        mock_client_instance = AsyncMock()
        mock_client_instance.get.return_value = mock_response
        mock_client_class.return_value.__aenter__.return_value = mock_client_instance

        config = self.ProviderConfig(
            provider_id="test", label="Test", local=False, env_key_name="TEST_KEY",
            api_base="https://api.test.com", model_endpoint="https://api.test.com/models",
            auth_type="bearer", json_path="", id_field="", litellm_prefix=""
        )

        async def test():
            await self._provider_reachable(config, "my-bearer-token")

        asyncio.run(test())

        # Verify Authorization header was set
        call_kwargs = mock_client_instance.get.call_args
        headers = call_kwargs.kwargs.get("headers", {})
        self.assertIn("Authorization", headers)
        self.assertEqual(headers["Authorization"], "Bearer my-bearer-token")

    @patch("httpx.AsyncClient")
    def test_provider_reachable_header_auth(self, mock_client_class):
        """Header auth adds custom header (lines 317-318)."""
        import asyncio

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()

        mock_client_instance = AsyncMock()
        mock_client_instance.get.return_value = mock_response
        mock_client_class.return_value.__aenter__.return_value = mock_client_instance

        config = self.ProviderConfig(
            provider_id="test", label="Test", local=False, env_key_name="TEST_KEY",
            api_base="https://api.test.com", model_endpoint="https://api.test.com/models",
            auth_type="header", auth_header_name="x-api-key",
            json_path="", id_field="", litellm_prefix=""
        )

        async def test():
            await self._provider_reachable(config, "my-api-key")

        asyncio.run(test())

        call_kwargs = mock_client_instance.get.call_args
        headers = call_kwargs.kwargs.get("headers", {})
        self.assertIn("x-api-key", headers)
        self.assertEqual(headers["x-api-key"], "my-api-key")

    @patch("httpx.AsyncClient")
    def test_provider_reachable_query_auth(self, mock_client_class):
        """Query auth adds key to URL (lines 323-325)."""
        import asyncio

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()

        mock_client_instance = AsyncMock()
        mock_client_instance.get.return_value = mock_response
        mock_client_class.return_value.__aenter__.return_value = mock_client_instance

        config = self.ProviderConfig(
            provider_id="test", label="Test", local=False, env_key_name="TEST_KEY",
            api_base="https://api.test.com", model_endpoint="https://api.test.com/models",
            auth_type="query", query_key="key",
            json_path="", id_field="", litellm_prefix=""
        )

        async def test():
            await self._provider_reachable(config, "my-query-key")

        asyncio.run(test())

        call_kwargs = mock_client_instance.get.call_args
        url = call_kwargs.args[0]
        self.assertIn("key=my-query-key", url)

    @patch("httpx.AsyncClient")
    def test_provider_reachable_extra_headers(self, mock_client_class):
        """Extra headers are included (lines 319-320)."""
        import asyncio

        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()

        mock_client_instance = AsyncMock()
        mock_client_instance.get.return_value = mock_response
        mock_client_class.return_value.__aenter__.return_value = mock_client_instance

        config = self.ProviderConfig(
            provider_id="test", label="Test", local=False, env_key_name="TEST_KEY",
            api_base="https://api.test.com", model_endpoint="https://api.test.com/models",
            auth_type="bearer", extra_headers={"custom-header": "custom-value"},
            json_path="", id_field="", litellm_prefix=""
        )

        async def test():
            await self._provider_reachable(config, "test-key")

        asyncio.run(test())

        call_kwargs = mock_client_instance.get.call_args
        headers = call_kwargs.kwargs.get("headers", {})
        self.assertIn("custom-header", headers)
        self.assertEqual(headers["custom-header"], "custom-value")


class ListProviderStatusCoverageTests(unittest.TestCase):
    """Tests for list_provider_status covering exception paths (lines 304-305)."""

    def test_list_provider_status_cloud_provider_exception(self):
        """Exception in _provider_reachable is caught (lines 304-305)."""
        import asyncio

        from backend.providers import list_provider_status, reset_provider_status_cache

        mock_db = AsyncMock()
        reset_provider_status_cache()

        with patch("backend.providers.get_db_keys", new_callable=AsyncMock) as mock_db_keys, \
                patch("backend.providers.chosen_key_ciphertexts",
                      new_callable=AsyncMock,
                      return_value={"openai": b"ciphertext"}):
            mock_db_keys.return_value = {"openai": "test-key"}

            with patch("backend.providers.get_static_env_key") as mock_static_key:
                mock_static_key.return_value = None

                # Patch model_discovery._ollama_reachable where it's imported in list_provider_status
                with patch("backend.providers.model_discovery._ollama_reachable", new_callable=AsyncMock) as mock_ollama:
                    mock_ollama.return_value = False

                    # Patch _provider_reachable where it's used in list_provider_status
                    with patch("backend.providers._provider_reachable", new_callable=AsyncMock) as mock_reachable:
                        mock_reachable.side_effect = Exception("Unexpected error")

                        async def test():
                            result = await list_provider_status(mock_db)
                            # Should handle exception and continue
                            self.assertEqual(result, [])

                        asyncio.run(test())


    def test_connection_checks_run_concurrently_and_keep_healthy_results(self):
        import asyncio

        from backend.providers import list_provider_status, reset_provider_status_cache

        reset_provider_status_cache()

        async def check():
            both_started = asyncio.Event()
            started = set()

            async def probe(config, _key):
                started.add(config.provider_id)
                if len(started) == 2:
                    both_started.set()
                await both_started.wait()
                if config.provider_id == "openai":
                    raise httpx.ConnectError("fixture provider unavailable")
                return True

            with (
                patch("backend.providers.get_db_keys", new_callable=AsyncMock,
                      return_value={"openai": "fixture", "anthropic": "fixture"}),
                patch("backend.providers.chosen_key_ciphertexts",
                      new_callable=AsyncMock,
                      return_value={"openai": b"c1", "anthropic": b"c2"}),
                patch("backend.providers.get_static_env_key", return_value=None),
                patch("backend.providers.model_discovery._ollama_reachable", new_callable=AsyncMock, return_value=True),
                patch("backend.providers._provider_reachable", side_effect=probe),
            ):
                return await asyncio.wait_for(list_provider_status(AsyncMock()), timeout=2)

        statuses = asyncio.run(check())
        self.assertEqual([(status["id"], status["state"]) for status in statuses],
                         [("ollama", "local"), ("anthropic", "online")])


class StreamCompletionCoverageTests(unittest.TestCase):
    """Tests for stream_completion covering fallback paths (lines 363-364, 372)."""

    async def _mock_stream_completion(self, *_args, **_kwargs):
        """Mock async generator for LLM stream."""
        for chunk in ["Hello", " ", "World"]:
            yield chunk

    def test_stream_completion_litellm_fallback(self):
        """Falls back to LiteLLM when provider class not found (lines 363-364)."""
        import asyncio

        from backend.providers import stream_completion

        mock_db = AsyncMock()

        async def mock_stream(*args, **kwargs):
            for chunk in ["fallback"]:
                yield chunk

        with patch("backend.providers._resolve_model", return_value=("openai", "gpt-4")), patch("backend.providers.resolve_api_key", new_callable=AsyncMock) as mock_resolve:
            mock_resolve.return_value = "test-key"

            with patch("backend.providers.registry.registry.get_provider_class") as mock_get_class:
                mock_get_class.return_value = None  # No custom class

                with patch("backend.providers.registry.registry.get_config") as mock_get_config:
                    mock_config = MagicMock()
                    mock_config.provider_id = "openai"
                    mock_config.label = "OpenAI"
                    mock_config.local = False
                    mock_config.env_key_name = "OPENAI_API_KEY"
                    mock_config.api_base = ""
                    mock_config.model_endpoint = ""
                    mock_config.json_path = ""
                    mock_config.id_field = ""
                    mock_config.litellm_prefix = ""
                    mock_get_config.return_value = mock_config

                    with patch("backend.providers.litellm_fallback.LiteLLMProvider") as mock_litellm_class:
                        mock_provider = MagicMock()
                        mock_provider.stream_completion = mock_stream
                        mock_litellm_class.return_value = mock_provider

                        async def test():
                            result = []
                            async for chunk in stream_completion("openai::gpt-4", [{"role": "user", "content": "hi"}], mock_db):
                                result.append(chunk)
                            self.assertEqual(result, ["fallback"])

                        asyncio.run(test())

    def test_stream_completion_custom_provider_class(self):
        """Uses custom provider class when available (lines 370-374)."""
        import asyncio

        from backend.providers import stream_completion

        mock_db = AsyncMock()

        async def mock_stream(*args, **kwargs):
            for chunk in ["custom"]:
                yield chunk

        mock_provider_class = MagicMock()
        mock_provider_class.return_value.stream_completion = mock_stream

        with patch("backend.providers._resolve_model", return_value=("openai", "gpt-4")), patch("backend.providers.resolve_api_key", new_callable=AsyncMock) as mock_resolve:
            mock_resolve.return_value = "test-key"

            with patch("backend.providers.registry.registry.get_provider_class") as mock_get_class:
                mock_get_class.return_value = mock_provider_class

                with patch("backend.providers.registry.registry.get_config") as mock_get_config:
                    mock_config = MagicMock()
                    mock_config.provider_id = "openai"
                    mock_config.label = "OpenAI"
                    mock_config.local = False
                    mock_config.env_key_name = "OPENAI_API_KEY"
                    mock_config.api_base = ""
                    mock_config.model_endpoint = ""
                    mock_config.json_path = ""
                    mock_config.id_field = ""
                    mock_config.litellm_prefix = ""
                    mock_get_config.return_value = mock_config

                    async def test():
                        result = []
                        async for chunk in stream_completion("openai::gpt-4", [{"role": "user", "content": "hi"}], mock_db):
                            result.append(chunk)
                        self.assertEqual(result, ["custom"])

                    asyncio.run(test())


class StreamCompletionUnknownProviderTests(unittest.TestCase):
    """Tests for stream_completion unknown provider error (lines 370-372)."""

    def test_stream_completion_unknown_provider_with_class_but_no_config_raises(self):
        """Provider class exists but config missing raises ValueError (lines 370-372)."""
        import asyncio

        from backend.providers import stream_completion

        mock_db = AsyncMock()

        with patch("backend.providers._resolve_model", return_value=("unknown", "model")), patch("backend.providers.resolve_api_key", new_callable=AsyncMock) as mock_resolve:
            mock_resolve.return_value = "test-key"

            # Provider class exists (not None), but config is None
            with patch("backend.providers.registry.registry.get_provider_class") as mock_get_class:
                mock_get_class.return_value = MagicMock()  # Class exists

                with patch("backend.providers.registry.registry.get_config") as mock_get_config:
                    mock_get_config.return_value = None  # But no config

                    async def test():
                        with self.assertRaises(ValueError) as ctx:
                            async for _ in stream_completion("unknown::model", [], mock_db):
                                pass
                            self.assertIn("Unknown provider", str(ctx.exception))

                    asyncio.run(test())


class ResolveModelTests(unittest.TestCase):
    """Tests for _resolve_model function."""

    def test_resolve_model_valid(self):
        """Valid model ID is parsed correctly."""
        from backend.providers import _resolve_model
        provider_id, litellm_id = _resolve_model("openai::gpt-4")
        self.assertEqual(provider_id, "openai")
        self.assertEqual(litellm_id, "gpt-4")

    def test_resolve_model_invalid_format(self):
        """Invalid model ID format raises ValueError."""
        from backend.providers import _resolve_model
        with self.assertRaises(ValueError) as ctx:
            _resolve_model("invalid-format")
        self.assertIn("Invalid model ID format", str(ctx.exception))

    def test_resolve_model_no_separator(self):
        """Model ID without :: raises ValueError."""
        from backend.providers import _resolve_model
        with self.assertRaises(ValueError):
            _resolve_model("just-a-string")


class DefaultModelIdTests(unittest.TestCase):
    """Tests for default_model_id function (lines 338-339)."""

    def test_default_model_id_with_models(self):
        """Returns first model ID when models exist."""
        import asyncio

        from backend.providers import default_model_id

        mock_db = AsyncMock()

        mock_models = [
            ModelInfo(id="ollama::llama3", name="Llama 3", provider_id="ollama", provider_label="Ollama"),
            ModelInfo(id="openai::gpt-4", name="GPT-4", provider_id="openai", provider_label="OpenAI"),
        ]

        with patch("backend.providers.list_models", new_callable=AsyncMock) as mock_list:
            mock_list.return_value = mock_models

            async def test():
                result = await default_model_id(mock_db)
                self.assertEqual(result, "ollama::llama3")

            asyncio.run(test())

    def test_default_model_id_no_models(self):
        """Returns None when no models available."""
        import asyncio

        from backend.providers import default_model_id

        mock_db = AsyncMock()

        with patch("backend.providers.list_models", new_callable=AsyncMock) as mock_list:
            mock_list.return_value = []

            async def test():
                result = await default_model_id(mock_db)
                self.assertIsNone(result)

            asyncio.run(test())


class ClearInaccessibleModelsTests(unittest.TestCase):
    """Tests for clear_inaccessible_models function (line 416)."""

    def test_clear_inaccessible_models_returns_count(self):
        """Calls clear_inaccessible and returns count."""
        from backend.providers import clear_inaccessible_models

        with patch("backend.providers.clear_inaccessible", return_value=5) as mock_clear:
            result = clear_inaccessible_models()
            self.assertEqual(result, 5)
            mock_clear.assert_called_once()


class ListProvidersStaticTests(unittest.TestCase):
    """Tests for list_providers_static function."""

    def test_list_providers_static_includes_env_key_set(self):
        """Returns provider metadata with env_key_set."""
        from backend.providers import list_providers_static
        from backend.providers.base import ProviderConfig

        mock_config = ProviderConfig(
            provider_id="openai", label="OpenAI", local=False, env_key_name="OPENAI_API_KEY",
            api_base="https://api.openai.com", model_endpoint="https://api.openai.com/v1/models",
            auth_type="bearer", json_path="", id_field="", litellm_prefix="openai"
        )

        with patch("backend.providers.registry.registry.get_all_configs") as mock_get_all:
            mock_get_all.return_value = {"openai": mock_config}

            with patch("backend.providers.get_static_env_key", return_value="test-key"):
                result = list_providers_static()
                self.assertIn("openai", result)
                self.assertEqual(result["openai"]["label"], "OpenAI")
                self.assertEqual(result["openai"]["local"], False)
                self.assertTrue(result["openai"]["env_key_set"])

    def test_list_providers_static_no_env_key(self):
        """Returns env_key_set=False when no key in environment."""
        from backend.providers import list_providers_static
        from backend.providers.base import ProviderConfig

        mock_config = ProviderConfig(
            provider_id="anthropic", label="Anthropic", local=False, env_key_name="ANTHROPIC_API_KEY",
            api_base="https://api.anthropic.com", model_endpoint="https://api.anthropic.com/v1/models",
            auth_type="bearer", json_path="", id_field="", litellm_prefix="anthropic"
        )

        with patch("backend.providers.registry.registry.get_all_configs") as mock_get_all:
            mock_get_all.return_value = {"anthropic": mock_config}

            with patch("backend.providers.get_static_env_key", return_value=None):
                result = list_providers_static()
                self.assertIn("anthropic", result)
                self.assertFalse(result["anthropic"]["env_key_set"])


if __name__ == "__main__":
    unittest.main()
