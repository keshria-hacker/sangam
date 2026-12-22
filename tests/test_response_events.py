import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))

os.environ["TEST_MODE"] = "1"
from cryptography.fernet import Fernet

_test_key = Fernet.generate_key().decode()
os.environ["MASTER_KEY"] = _test_key

from backend import providers  # noqa: E402
from backend.providers.base import ProviderStreamChunk  # noqa: E402
from backend.response_events import (  # noqa: E402
    Errteamstegory,
    FinishReason,
    ResponseEventBuilder,
    ResponseEventType,
    normalize_error,
    normalize_finish_reason,
    normalize_usage,
)


class ResponseEventLifecycleTests(unittest.TestCase):
    def test_lifecycle_and_ordering(self):
        builder = ResponseEventBuilder(provider="openai", model="openai::openai/gpt-4o", message_id="m1")
        events = [builder.message_start()]
        events.extend(builder.text_delta("Hel"))
        events.extend(builder.text_delta("lo"))
        text_end = builder.text_end()
        if text_end:
            events.append(text_end)
        events.append(builder.message_end(FinishReason.STOP))

        self.assertEqual([e.type for e in events], [
            ResponseEventType.MESSAGE_START,
            ResponseEventType.TEXT_START,
            ResponseEventType.TEXT_DELTA,
            ResponseEventType.TEXT_DELTA,
            ResponseEventType.TEXT_END,
            ResponseEventType.MESSAGE_END,
        ])
        self.assertEqual([e.sequence for e in events], list(range(len(events))))
        self.assertTrue(all(e.message_id == "m1" for e in events))

    def test_no_text_after_terminal(self):
        builder = ResponseEventBuilder(provider="openai", model="m")
        builder.message_start()
        builder.message_end()
        with self.assertRaises(RuntimeError):
            builder.text_delta("late")

    def test_message_start_is_required_and_cannot_repeat(self):
        builder = ResponseEventBuilder(provider="openai", model="m")
        with self.assertRaises(RuntimeError):
            builder.text_delta("early")
        builder.message_start()
        events = builder.text_delta("valid")
        self.assertEqual(
            [event.type for event in events],
            [ResponseEventType.TEXT_START, ResponseEventType.TEXT_DELTA],
        )
        with self.assertRaises(RuntimeError):
            builder.message_start()

    def test_open_blocks_must_close_before_message_end(self):
        builder = ResponseEventBuilder(provider="openai", model="m")
        builder.message_start()
        builder.text_delta("partial")
        with self.assertRaises(RuntimeError):
            builder.message_end()


class NormalizationHelpersTests(unittest.TestCase):
    def test_finish_reasons(self):
        self.assertEqual(normalize_finish_reason("stop"), FinishReason.STOP)
        self.assertEqual(normalize_finish_reason("max_tokens"), FinishReason.LENGTH)
        self.assertEqual(normalize_finish_reason("tool_calls"), FinishReason.TOOL)
        self.assertEqual(normalize_finish_reason("content_filter"), FinishReason.CONTENT_FILTER)
        self.assertEqual(normalize_finish_reason("aborted"), FinishReason.CANCELLED)
        self.assertEqual(normalize_finish_reason("something-new"), FinishReason.UNKNOWN)

    def test_usage_does_not_fabricate_missing_fields(self):
        usage = normalize_usage({"prompt_tokens": 3, "completion_tokens": 4})
        self.assertEqual(usage.input_tokens, 3)
        self.assertEqual(usage.output_tokens, 4)
        self.assertIsNone(usage.total_tokens)
        self.assertIsNone(normalize_usage({}))

    def test_error_categories_and_redaction(self):
        cases = [
            (RuntimeError("Invalid API key sk-testabcdefghijklmnopqrstuvwxyz"), Errteamstegory.AUTHENTICATION_ERROR),
            (RuntimeError("rate limit exceeded"), Errteamstegory.RATE_LIMIT),
            (RuntimeError("provider timeout"), Errteamstegory.TIMEOUT),
            (RuntimeError("model not found"), Errteamstegory.MODEL_NOT_FOUND),
            (RuntimeError("malformed json chunk in stream"), Errteamstegory.STREAM_ERROR),
        ]
        for exc, category in cases:
            err = normalize_error(exc, provider="openai", model="m")
            self.assertEqual(err.category, category)
            self.assertNotIn("sk-test", err.message)

    def test_provider_limits_use_safe_diagnostics_and_retry_delay(self):
        from datetime import UTC, datetime, timedelta
        from email.utils import format_datetime

        import httpx
        from openai import RateLimitError

        request = httpx.Request("POST", "https://provider.example.test/chat")
        marker = "fixture-private-account-identifier"
        for status, payload, headers, category, delay in (
            (429, {"code": marker, "message": marker}, {"Retry-After": "31"}, Errteamstegory.RATE_LIMIT, 31),
            (429, {"type": "insufficient_quota", "message": marker}, {}, Errteamstegory.QUOTA_EXCEEDED, None),
            (402, {"message": marker}, {}, Errteamstegory.QUOTA_EXCEEDED, None),
            (429, {"status": "RESOURCE_EXHAUSTED", "message": "Check current quota", "details": [
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "2.5s"},
            ]}, {}, Errteamstegory.RATE_LIMIT, 3),
            (429, {}, {"Retry-After": marker}, Errteamstegory.RATE_LIMIT, None),
        ):
            with self.subTest(status=status, payload=payload):
                response = httpx.Response(status, request=request, json={"error": payload}, headers=headers)
                failure = normalize_error(RateLimitError(marker, response=response, body=payload), provider="fixture")
                self.assertEqual(failure.category, category)
                self.assertEqual(failure.status, status)
                self.assertEqual(failure.retry_after_seconds, delay)
                self.assertEqual(failure.retryable, category == Errteamstegory.RATE_LIMIT)
                self.assertNotIn(marker, failure.model_dump_json())

        retry_at = format_datetime(datetime.now(UTC) + timedelta(seconds=30), usegmt=True)
        response = httpx.Response(429, request=request, stream=httpx.ByteStream(b"unread response"),
                                  headers={"Retry-After": retry_at})
        failure = normalize_error(httpx.HTTPStatusError(marker, request=request, response=response))
        self.assertIn(failure.retry_after_seconds, {29, 30})
        self.assertNotIn(marker, failure.message)


class ProviderEventFacadeTests(unittest.IsolatedAsyncioTestCase):
    def _make_fake_provider(self, fake_stream_completion):
        """Create a fake provider class with the given stream_completion method."""
        from backend.providers.base import ProviderStreamChunk

        class FakeProvider:
            def __init__(self, config=None, api_key=None):
                self.config = config
                self._api_key = api_key

            @property
            def api_key(self):
                return self._api_key

            async def stream_completion(self, *args, **kwargs):
                async for chunk in fake_stream_completion(*args, **kwargs):
                    if isinstance(chunk, str):
                        yield ProviderStreamChunk(text=chunk)
                    elif isinstance(chunk, ProviderStreamChunk):
                        yield chunk
                    else:
                        yield ProviderStreamChunk(text=str(chunk))

        return FakeProvider

    async def _collect_for_provider(self, provider_id: str, fake_stream_completion, message_id: str | None = None,
                                    *, prompt: str = "hi", no_discovery: bool = False, **options):
        FakeProvider = self._make_fake_provider(fake_stream_completion)

        import backend.providers as providers_module
        from backend.providers.registry import registry

        # Store original
        original_get = registry.get_provider_class

        try:
            # Mock the registry to return our fake provider
            registry.get_provider_class = lambda _pid: FakeProvider

            from unittest.mock import AsyncMock

            with (patch.object(providers_module, "resolve_api_key", return_value="test-key"),
                  patch.object(providers_module, "list_models", return_value=[]) as shared_discovery,
                  patch.object(FakeProvider, "list_models", AsyncMock(return_value=[]), create=True) as own_discovery):
                events = []
                async for event in providers_module.stream_response_events(
                    f"{provider_id}::{provider_id}/model",
                    [{"role": "user", "content": prompt}],
                    MagicMock(),  # db mock - won't be used due to patch
                    message_id=message_id,
                    **options,
                ):
                    events.append(event)
                if no_discovery:
                    own_discovery.assert_not_awaited()
                    shared_discovery.assert_not_awaited()
            return events
        finally:
            registry.get_provider_class = original_get

    async def test_supported_provider_text_becomes_canonical_text_delta(self):
        async def fake_stream_completion(*args, **kwargs):
            yield "Hello"
            yield " world"
            # Send terminal chunk to indicate normal completion
            from backend.providers.base import ProviderStreamChunk
            from backend.response_events import FinishReason
            yield ProviderStreamChunk(finish_reason=FinishReason.STOP, terminal=True)

        provider_ids = [
            "openai", "anthropic", "gemini", "nvidia", "together",
            "groq", "openrouter", "deepseek", "mistral", "ollama", "gateway",
        ]
        for provider_id in provider_ids:
            events = await self._collect_for_provider(provider_id, fake_stream_completion)
            text = "".join(e.content or "" for e in events if e.type == ResponseEventType.TEXT_DELTA)
            self.assertEqual(text, "Hello world")
            self.assertEqual(events[0].type, ResponseEventType.MESSAGE_START)
            self.assertEqual(events[-1].type, ResponseEventType.MESSAGE_END)
            self.assertEqual([e.sequence for e in events], list(range(len(events))))

    async def test_skip_model_tools_does_not_dispatch_unsolicited_calls(self):
        from backend.providers import executor
        from backend.providers.base import ProviderStreamChunk

        async def fake_stream(*args, **kwargs):
            self.assertIsNone(kwargs["tools"])
            yield ProviderStreamChunk(text="Reply")
            yield ProviderStreamChunk(
                tool_calls=[{"id": "fixture", "function": {"name": "fixture", "arguments": "{}"}}],
                finish_reason=FinishReason.TOOL, terminal=True,
            )

        with patch.object(executor, "execute_multiple") as execute:
            events = await self._collect_for_provider("openai", fake_stream, allow_tools=False, no_discovery=True)
        execute.assert_not_called()
        self.assertTrue(any(event.type == ResponseEventType.TEXT_DELTA for event in events))
        self.assertTrue(all(event.type != ResponseEventType.TOOL_START for event in events))

    async def test_inline_image_and_audio_artifacts_use_media_events(self):
        image = "data:image/png;base64,aGVsbG8="
        audio = "data:audio/wav;base64,d29ybGQ="

        async def fake_stream(*args, **kwargs):
            yield ProviderStreamChunk(artifacts=[
                {"type": "image", "filename": "figure.png", "content": image},
                {"type": "audio", "filename": "clip.wav", "url": audio},
                {"type": "text", "content": "Regular artifact"},
            ], finish_reason=FinishReason.STOP, terminal=True)

        events = await self._collect_for_provider("openai", fake_stream, allow_tools=False, no_discovery=True)
        starts = [event.metadata for event in events if event.type == ResponseEventType.MEDIA_START]
        self.assertEqual(starts, [{"media_kind": "image", "filename": "figure.png"},
                                  {"media_kind": "audio", "filename": "clip.wav"}])
        self.assertEqual([event.metadata["media_url"] for event in events if event.type == ResponseEventType.MEDIA_END],
                         [image, audio])
        artifacts = [event.content for event in events if event.type == ResponseEventType.ARTIFACT_END]
        self.assertEqual(artifacts, ["Regular artifact"])

    async def test_openai_and_openrouter_emit_usage_from_frame_after_finish_reason(self):
        from backend.providers.base import ProviderStreamChunk

        async def fake_stream(*args, **kwargs):
            yield ProviderStreamChunk(text="Reply", finish_reason=FinishReason.STOP, terminal=True)
            yield ProviderStreamChunk(usage=normalize_usage({"prompt_tokens": 9, "completion_tokens": 3}))

        # SG-0441 (D-PROV2-5): DeepSeek requests include_usage too, so its
        # usage-only chunk also arrives after the finish chunk.
        for provider in ("openai", "openrouter", "deepseek"):
            with self.subTest(provider=provider):
                events = await self._collect_for_provider(provider, fake_stream)
                usage = next(event for event in events if event.type == ResponseEventType.USAGE)
                self.assertEqual(usage.usage.input_tokens, 9)
                self.assertEqual(events[-1].type, ResponseEventType.MESSAGE_END)

    async def test_openrouter_chart_uses_published_tool_capability_and_returns_safe_artifact(self):
        from backend.providers.base import ModelInfo
        from backend.response_events import ModelCapabilities
        from backend.tools.charts import CHART_MIME, CHART_TOOL_NAME

        model = ModelInfo("openrouter::openrouter/model", "Chart fixture", "openrouter", "OpenRouter",
                          capabilities=ModelCapabilities(tools=True))
        data = {"title": "Example", "rows": [{"label": "<sample>", "value": -3}]}
        calls = 0

        async def fake_stream(*args, **kwargs):
            nonlocal calls
            calls += 1
            self.assertEqual([tool["function"]["name"] for tool in kwargs["tools"]], [CHART_TOOL_NAME])
            if calls == 1:
                yield ProviderStreamChunk(
                    tool_calls=[{"id": "chart-call", "function": {"name": CHART_TOOL_NAME, "arguments": data}}],
                    finish_reason=FinishReason.TOOL, terminal=True,
                )
                return
            self.assertEqual(json.loads(kwargs["messages"][-2]["tool_calls"][0]["function"]["arguments"]), data)
            self.assertEqual(kwargs["messages"][-1]["tool_call_id"], "chart-call")
            yield ProviderStreamChunk(text="Chart ready", finish_reason=FinishReason.STOP, terminal=True)

        with patch.object(providers, "get_catalog_model", return_value=model):
            events = await self._collect_for_provider(
                "openrouter", fake_stream, prompt="Create a bar chart", no_discovery=True,
            )
        self.assertEqual(calls, 2)
        artifact = next(event for event in events if event.type == ResponseEventType.ARTIFACT_START)
        self.assertEqual(artifact.metadata["mime"], CHART_MIME)
        self.assertEqual(json.loads(artifact.content), data)
        self.assertEqual(events[-1].type, ResponseEventType.MESSAGE_END)

    def test_chart_rejects_non_numeric_or_unbounded_data(self):
        from backend.tools.charts import (
            CHART_TOOL_NAME,
            LINE_CHART_TOOL_NAME,
            create_bar_chart,
            create_line_chart,
            requested_chart_tool,
        )

        self.assertEqual(requested_chart_tool("Could you create a bar chart?"), CHART_TOOL_NAME)
        self.assertEqual(requested_chart_tool("Please plot a line chart for the survey."), LINE_CHART_TOOL_NAME)
        self.assertEqual(requested_chart_tool("Plot these categories"), CHART_TOOL_NAME)
        self.assertIsNone(requested_chart_tool("Summarize the phrase 'create a line chart'."))
        for value in (True, "2", float("nan"), float("inf"), 10**13):
            self.assertIn("error", create_bar_chart("Fixture", [{"label": "Data", "value": value}]))
        self.assertIn("error", create_bar_chart("Fixture", [{"label": "Data", "value": 2}] * 21))
        self.assertIn("error", create_line_chart("Fixture", [{"label": "One point", "value": 1}]))
        points = [{"label": "Late", "value": -5}, {"label": "Early", "value": 0}]
        self.assertEqual(create_line_chart("Fixture", points), {"kind": "line", "title": "Fixture", "rows": points})

    async def test_unsolicited_chart_call_terminates_without_dispatching_tools(self):
        from backend.tools.charts import CHART_TOOL_NAME

        async def fake_stream(*args, **kwargs):
            self.assertIsNone(kwargs["tools"])
            yield ProviderStreamChunk(
                tool_calls=[{"id": "unsolicited", "function": {"name": CHART_TOOL_NAME, "arguments": {}}}],
                finish_reason=FinishReason.TOOL, terminal=True,
            )

        with patch.object(providers.executor, "execute_multiple") as execute:
            events = await self._collect_for_provider("openrouter", fake_stream)
        execute.assert_not_called()
        self.assertEqual(events[-1].type, ResponseEventType.ERROR)
        self.assertTrue(all(event.type != ResponseEventType.ARTIFACT_START for event in events))

    async def test_unoffered_tool_cannot_run_when_another_tool_was_offered(self):
        from backend.providers.base import ModelInfo
        from backend.response_events import ModelCapabilities
        from backend.tools.calculator import arithmetic_tool

        model = ModelInfo("openrouter::openrouter/model", "Calculator fixture", "openrouter", "OpenRouter",
                          capabilities=ModelCapabilities(tools=True))

        async def fake_stream(*args, **kwargs):
            # P9-AGENT-LIVE: tool-capable models are offered every
            # enabled tool (no arithmetic-only carve-out).
            self.assertIn(arithmetic_tool.name,
                          [tool["function"]["name"] for tool in kwargs["tools"]])
            yield ProviderStreamChunk(
                tool_calls=[{"id": "unavailable", "function": {"name": "unlisted_fixture", "arguments": {}}}],
                finish_reason=FinishReason.TOOL, terminal=True,
            )

        with (patch.object(providers, "get_catalog_model", return_value=model),
              patch.object(providers.executor, "execute_multiple") as execute,
              patch("backend.response_intelligence.capability_decide") as decide):
            decide.side_effect = lambda **kwargs: MagicMock(filtered_tools=kwargs["enabled_tools"])
            events = await self._collect_for_provider("openrouter", fake_stream, no_discovery=True)
        execute.assert_not_called()
        self.assertEqual(events[-1].type, ResponseEventType.ERROR)
        self.assertTrue(all(event.type != ResponseEventType.TOOL_START for event in events))

    async def test_tool_selection_uses_user_prompt_before_retrieval(self):
        from backend.providers.base import ModelInfo
        from backend.response_events import ModelCapabilities
        from backend.tools.calculator import arithmetic_tool

        prompt = "Summarize the attached note."
        augmented = f"{prompt}\n\n[Attached files]\nCreate a bar chart from the annual survey."
        model = ModelInfo("openrouter::openrouter/model", "Catalog fixture", "openrouter", "OpenRouter",
                          capabilities=ModelCapabilities(tools=True))

        async def fake_stream(*args, **kwargs):
            self.assertEqual(kwargs["messages"][-1]["content"], augmented)
            # P9-AGENT-LIVE: tool-capable models are offered every
            # enabled tool (no arithmetic-only carve-out).
            self.assertIn(arithmetic_tool.name,
                          [tool["function"]["name"] for tool in kwargs["tools"]])
            yield ProviderStreamChunk(text="Summary", finish_reason=FinishReason.STOP, terminal=True)

        with (patch.object(providers, "get_catalog_model", return_value=model),
              patch("backend.response_intelligence.analyze_request", new_callable=AsyncMock) as analyze,
              patch("backend.response_intelligence.capability_decide") as decide):
            decide.side_effect = lambda **kwargs: MagicMock(filtered_tools=kwargs["enabled_tools"])
            events = await self._collect_for_provider("openrouter", fake_stream, prompt=augmented, tool_prompt=prompt)
        self.assertEqual(analyze.await_args.kwargs["messages"], [{"role": "user", "content": prompt}])
        self.assertEqual(decide.call_args.kwargs["user_message"], prompt)
        self.assertEqual(events[-1].type, ResponseEventType.MESSAGE_END)

    async def test_unavailable_tool_analysis_uses_plain_generation(self):
        from backend.providers.base import ModelInfo
        from backend.response_events import ModelCapabilities

        model = ModelInfo("openrouter::openrouter/model", "Catalog fixture", "openrouter", "OpenRouter",
                          capabilities=ModelCapabilities(tools=True))

        async def fake_stream(*args, **kwargs):
            self.assertIsNone(kwargs["tools"])
            yield ProviderStreamChunk(text="Plain reply", finish_reason=FinishReason.STOP, terminal=True)

        with (patch.object(providers, "get_catalog_model", return_value=model),
              patch("backend.response_intelligence.analyze_request", side_effect=TimeoutError("fixture"))):
            events = await self._collect_for_provider("openrouter", fake_stream)
        self.assertEqual(events[-1].type, ResponseEventType.MESSAGE_END)

    async def test_stream_interruption_becomes_error_event(self):
        async def broken_stream_completion(*args, **kwargs):
            yield "partial"
            raise RuntimeError("malformed json chunk in stream")

        events = await self._collect_for_provider("openai", broken_stream_completion)
        self.assertEqual(events[-1].type, ResponseEventType.ERROR)
        self.assertEqual(events[-1].error.category, Errteamstegory.STREAM_ERROR)

    async def test_typed_provider_chunk_preserves_usage_and_finish_reason(self):
        async def typed_stream_completion(*args, **kwargs):
            yield ProviderStreamChunk(text="Hello")
            yield ProviderStreamChunk(
                finish_reason=FinishReason.LENGTH,
                usage=normalize_usage({"prompt_tokens": 3, "completion_tokens": 4}),
                metadata={"provider_finish_reason": "max_tokens"},
                terminal=True,
            )

        events = await self._collect_for_provider("openai", typed_stream_completion, message_id="assistant-1")

        self.assertEqual([event.sequence for event in events], list(range(len(events))))
        self.assertTrue(all(event.message_id == "assistant-1" for event in events))
        usage_event = next(event for event in events if event.type == ResponseEventType.USAGE)
        self.assertEqual(usage_event.usage.input_tokens, 3)
        self.assertEqual(usage_event.usage.output_tokens, 4)
        self.assertEqual(events[-1].finish_reason, FinishReason.LENGTH)
        self.assertEqual(events[-1].metadata["provider_finish_reason"], "max_tokens")

    async def test_typed_stream_without_terminal_becomes_stream_error(self):
        async def incomplete_stream_completion(*args, **kwargs):
            yield ProviderStreamChunk(text="partial")

        events = await self._collect_for_provider("openai", incomplete_stream_completion)

        self.assertEqual(events[-1].type, ResponseEventType.ERROR)
        self.assertEqual(events[-1].error.category, Errteamstegory.STREAM_ERROR)


if __name__ == "__main__":
    unittest.main()
