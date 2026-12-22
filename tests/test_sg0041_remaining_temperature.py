"""SG-0041 fixture coverage for the remaining model families' temperature support.

The temperature-0 / omission behaviour was already fixture-verified for
native OpenAI, DeepSeek, Mistral, Gemini, Groq GPT-OSS, Ollama and
OpenRouter. Together, NVIDIA and Smart Gateway had no fixture pinning
whether an explicit temperature 0 reaches the wire or a None temperature
is omitted — this file closes that gap with fake keys and mocked
transports only (no live provider, no real key). It pins the adapter
behaviour the Chat API relies on when it forwards temperature for these
families (`temperature_adjustable` is None for all three, so the Chat
route forwards the caller's value rather than dropping it).
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ["TEST_MODE"] = "1"

import httpx  # noqa: E402
from backend.providers import _ensure_initialized  # noqa: E402
from backend.providers.registry import registry  # noqa: E402


class RemainingTemperatureTests(unittest.IsolatedAsyncioTestCase):
    """Temperature 0 is kept and None is omitted for Together/Gateway/NVIDIA."""

    async def test_together_and_gateway_forward_temperature_zero_and_omit_none(self):
        _ensure_initialized()

        async def empty_stream():
            for chunk in ():
                yield chunk

        cases = (
            ("together", "together_ai/qwq-32b"),
            ("gateway", "gateway::fixture-model"),
        )
        for provider_id, model_id in cases:
            provider_class = registry.get_provider_class(provider_id)
            self.assertIsNotNone(provider_class, provider_id)
            provider = provider_class(registry.get_config(provider_id), "sk-fake")
            for temperature, expected in ((0.0, 0.0), (None, None)):
                with self.subTest(provider=provider_id, temperature=temperature):
                    with mock.patch(
                        "litellm.acompletion", return_value=empty_stream()
                    ) as completion:
                        chunks = [chunk async for chunk in provider.stream_completion(
                            model_id, [{"role": "user", "content": "Hello"}],
                            temperature=temperature, api_key="sk-fake",
                        )]
                    self.assertEqual(chunks, [])
                    sent = completion.call_args.kwargs
                    if expected is None:
                        self.assertNotIn("temperature", sent)
                    else:
                        self.assertEqual(sent["temperature"], expected)

    async def test_nvidia_native_path_keeps_temperature_zero_and_omits_none(self):
        from backend.providers.nvidia import NVIDIAProvider

        _ensure_initialized()
        provider = NVIDIAProvider(registry.get_config("nvidia"), "sk-fake")
        base_url = "https://nvidia.example.test/v1"

        for temperature, expected in ((0.0, 0.0), (None, None)):
            with self.subTest(temperature=temperature):
                def respond(request, _expected=expected):
                    self.assertEqual(str(request.url), f"{base_url}/chat/completions")
                    body = json.loads(request.content)
                    if _expected is None:
                        self.assertNotIn("temperature", body)
                    else:
                        self.assertEqual(body["temperature"], _expected)
                    chunk = {"choices": [{"delta": {"content": "Reply"}, "finish_reason": "stop"}]}
                    return httpx.Response(
                        200, text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
                    )

                transport = httpx.MockTransport(respond)
                client = httpx.AsyncClient
                with mock.patch("backend.providers.nvidia.settings") as settings, mock.patch(
                    "backend.providers.nvidia.httpx.AsyncClient",
                    side_effect=lambda _client=client, _transport=transport, **kwargs: _client(transport=_transport, **kwargs),
                ):
                    settings.NVIDIA_NIM_BASE_URL = base_url
                    chunks = [chunk async for chunk in provider.stream_completion(
                        "nvidia::nvidia_nim/meta/llama-3.1-8b-instruct",
                        [{"role": "user", "content": "Hello"}],
                        temperature=temperature, api_key="sk-fake",
                    )]
                self.assertEqual(chunks, ["Reply"])


if __name__ == "__main__":
    unittest.main()
