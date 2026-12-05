"""P1 security theme: chain-of-thought protection (SG-0239/SG-0498).

Fixture payloads only — no live provider is involved (live slice BLOCKED
per D-S10). Non-vacuous: each string-mode test fails on the pre-batch code
(the adapter yielded the reasoning text as a bare string).
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ["TEST_MODE"] = "1"

import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.providers.base import ProviderConfig  # noqa: E402

REASONING = "SECRET-CHAIN-OF-THOUGHT step 1: consider the password file"
ANSWER = "The answer is 42."


def _litellm_chunk(*, text=None, reasoning=None, finish=None):
    delta = SimpleNamespace(content=text, reasoning_content=reasoning,
                            tool_calls=None, citations=None, artifacts=None)
    choice = SimpleNamespace(delta=delta, finish_reason=finish)
    return SimpleNamespace(choices=[choice], usage=None)


class _AsyncChunks:
    """Async-iterable stand-in for litellm.acompletion's response."""

    def __init__(self, chunks):
        self._chunks = list(chunks)

    def __aiter__(self):
        return self._aiter()

    async def _aiter(self):
        for chunk in self._chunks:
            yield chunk


def _fake_acompletion(chunks):
    async def _acompletion(**kwargs):
        return _AsyncChunks(chunks)
    return _acompletion


def _config(provider_id):
    return ProviderConfig(
        provider_id=provider_id, label=provider_id, local=False,
        env_key_name=None, api_base="https://example.invalid",
        model_endpoint="https://example.invalid/models",
        json_path="data", id_field="id", litellm_prefix=f"{provider_id}/",
    )


def test_litellm_fallback_string_mode_drops_reasoning():
    """SG-0239: legacy string callers never receive raw reasoning text."""
    from backend.providers.litellm_fallback import LiteLLMProvider

    provider = LiteLLMProvider(_config("gateway"), None)
    chunks = [_litellm_chunk(text=ANSWER, reasoning=REASONING),
              _litellm_chunk(finish="stop")]

    async def _run():
        with patch("backend.providers.litellm_fallback.litellm.acompletion",
                   new=_fake_acompletion(chunks)):
            return [c async for c in provider.stream_completion(
                "gateway::some-model", [{"role": "user", "content": "Hi"}],
                temperature=None, api_key="<redacted>")]

    out = asyncio.run(_run())
    assert out == [ANSWER]
    assert REASONING not in "".join(out)


def test_litellm_fallback_metadata_mode_keeps_reasoning_separate():
    """SG-0239: metadata mode still surfaces reasoning as its own field."""
    from backend.providers.litellm_fallback import LiteLLMProvider

    provider = LiteLLMProvider(_config("gateway"), None)
    chunks = [_litellm_chunk(text=ANSWER, reasoning=REASONING),
              _litellm_chunk(finish="stop")]

    async def _run():
        with patch("backend.providers.litellm_fallback.litellm.acompletion",
                   new=_fake_acompletion(chunks)):
            return [c async for c in provider.stream_completion(
                "gateway::some-model", [{"role": "user", "content": "Hi"}],
                temperature=None, api_key="<redacted>", include_metadata=True)]

    out = asyncio.run(_run())
    assert any(getattr(c, "reasoning", None) == REASONING for c in out)
    assert all(getattr(c, "text", None) != REASONING for c in out)


def test_gemini_chunks_string_mode_drops_reasoning():
    """SG-0239: Gemini's helper drops reasoning outside metadata mode."""
    from backend.providers.gemini import _gemini_chunks

    async def _run():
        return [c async for c in _gemini_chunks(
            _AsyncChunks([_litellm_chunk(text=ANSWER, reasoning=REASONING),
                          _litellm_chunk(finish="stop")]),
            include_metadata=False)]

    out = asyncio.run(_run())
    assert out == [ANSWER]
    assert REASONING not in "".join(out)


def test_gemini_chunks_metadata_mode_keeps_reasoning_separate():
    """SG-0239: Gemini metadata mode yields reasoning on the chunk object."""
    from backend.providers.gemini import _gemini_chunks

    async def _run():
        return [c async for c in _gemini_chunks(
            _AsyncChunks([_litellm_chunk(text=ANSWER, reasoning=REASONING),
                          _litellm_chunk(finish="stop")]),
            include_metadata=True)]

    out = asyncio.run(_run())
    assert any(getattr(c, "reasoning", None) == REASONING for c in out)
    assert all(getattr(c, "text", None) != REASONING for c in out)


def test_anthropic_litellm_branch_string_mode_drops_reasoning():
    """SG-0239: Anthropic's LiteLLM branch drops reasoning outside metadata mode."""
    from backend.providers.anthropic import AnthropicProvider

    provider = AnthropicProvider(_config("anthropic"), "fixture")
    chunks = [_litellm_chunk(text=ANSWER, reasoning=REASONING),
              _litellm_chunk(finish="stop")]

    async def _run():
        # Force the LiteLLM branch: an unknown model name has no native
        # effort mapping and no native path trigger.
        with patch("backend.providers.anthropic.litellm.acompletion",
                   new=_fake_acompletion(chunks)):
            return [c async for c in provider.stream_completion(
                "anthropic::claude-unknown-fixture",
                [{"role": "user", "content": "Hi"}],
                temperature=None, api_key="<redacted>")]

    out = asyncio.run(_run())
    assert out == [ANSWER]
    assert REASONING not in "".join(out)


def test_reasoning_never_lands_in_stored_reply():
    """SG-0498: the chat route accumulates stored text from TEXT_DELTA only.

    The provider-level `collected_reasoning` is never assigned to the
    saved message content — assert the wiring contract at the event
    level: a REASONING_DELTA event is not a TEXT_DELTA event, so the
    collector in chat_stream_routes.py (which appends only TEXT_DELTA
    content) cannot store it.
    """
    from backend.response_events import ResponseEventBuilder, ResponseEventType

    builder = ResponseEventBuilder(provider="fixture", model="fixture::m",
                                   message_id="m1", request_id="r1")
    builder.message_start()
    events = builder.text_delta(ANSWER) + builder.reasoning_delta(REASONING)
    assert any(e.type == ResponseEventType.REASONING_DELTA for e in events)
    assert all(e.type != ResponseEventType.TEXT_DELTA or e.content != REASONING
               for e in events)
    collected = ""
    for event in events:
        if event.type == ResponseEventType.TEXT_DELTA and event.content:
            collected += event.content
    assert collected == ANSWER
    assert REASONING not in collected


def test_refusal_payload_keeps_reasoning_separate_from_error():
    """SG-0498: a content-filter finish classifies as refusal, and its
    reasoning stays on the chunk's reasoning field — never in the error
    text or the answer text, so the collector can discard it."""
    from backend.providers.base import parse_litellm_stream_chunk
    from backend.response_events import FinishReason, normalize_finish_reason

    assert normalize_finish_reason("content_filter") == FinishReason.CONTENT_FILTER
    chunk = parse_litellm_stream_chunk(
        _litellm_chunk(text=None, reasoning=REASONING, finish="content_filter"))
    assert chunk is not None
    assert chunk.reasoning == REASONING
    assert chunk.text is None
    assert chunk.finish_reason == FinishReason.CONTENT_FILTER
