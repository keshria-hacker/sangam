"""P1 resilience contracts (SG-0402/0403/0425/0426/0429) — December 5 batch.

One file for the four provider-contract rows plus the shared
cancellation primitive of SG-0429 (the media-jobs / crawl cancel
endpoints are tested in `tests/test_resilience_cancel_endpoints.py`).

- SG-0402: the safe-retry policy (written in
  `backend/providers/resilience.py`) and its first production use —
  the idempotent model-catalog fetch retries transient page failures.
- SG-0403: the per-operation backoff table `RETRY_POLICIES` and the
  delay growth/cap it produces; `_stream_with_resilience` reads it.
- SG-0425: the per-provider retry matrix `PROVIDER_RETRY_CONTRACTS`
  and `normalize_error` consulting it (408, transient codes, exotic
  5xx, Anthropic 529, Retry-After surfaced not waited).
- SG-0426: the per-provider timeout table `PROVIDER_TIMEOUTS`, the
  adapters reading it at call time, and a hung provider failing
  within the bound.
- SG-0429: cancellation propagates at the shared streaming primitive
  (consumer cancel stops the provider factory and runs its cleanup).

Every test uses fake errors, fake providers and mocked transports
only — no live accounts, no real network. Live-provider behaviour
stays BLOCKED in each row's decision text (D-R5).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

os.environ["TEST_MODE"] = "1"

import httpx
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.providers.base import ProviderConfig  # noqa: E402
from backend.providers.resilience import (  # noqa: E402
    CATALOG_FETCH_TIMEOUT_SECONDS,
    DEFAULT_STREAM_TIMEOUT_SECONDS,
    PROVIDER_PROBE_TIMEOUT_SECONDS,
    PROVIDER_RETRY_CONTRACTS,
    PROVIDER_TIMEOUTS,
    RETRY_POLICIES,
    ProviderTimeouts,
    _backoff_delay,
    is_retryable_error,
    provider_retry_contract,
    provider_stream_timeout,
    retry_policy,
)
from backend.response_events import Errteamstegory, normalize_error  # noqa: E402

ALL_PROVIDERS = (
    "openai", "anthropic", "nvidia", "together", "groq",
    "openrouter", "deepseek", "mistral", "gemini", "ollama", "gateway",
)


def _http_status_error(status: int, *, code: str | None = None,
                       error_type: str | None = None,
                       headers: dict | None = None) -> httpx.HTTPStatusError:
    """Fake provider HTTP error with an optional error-body code/type."""
    error: dict = {}
    if code is not None:
        error["code"] = code
    if error_type is not None:
        error["type"] = error_type
    request = httpx.Request("POST", "https://provider.example.test/chat")
    response = httpx.Response(status, request=request,
                              json={"error": error} if error else {},
                              headers=headers or {})
    return httpx.HTTPStatusError(f"status {status}", request=request, response=response)


# =============================================================================
# SG-0403 / SG-0425 / SG-0426 — the contract tables
# =============================================================================


def test_retry_policies_cover_all_operations():
    assert set(RETRY_POLICIES) == {
        "chat_stream", "response_events_stream", "catalog_fetch", "provider_probe",
    }
    assert (RETRY_POLICIES["chat_stream"].attempts,
            RETRY_POLICIES["chat_stream"].base_delay,
            RETRY_POLICIES["chat_stream"].max_delay) == (3, 0.5, 8.0)
    assert (RETRY_POLICIES["response_events_stream"].attempts,
            RETRY_POLICIES["response_events_stream"].base_delay,
            RETRY_POLICIES["response_events_stream"].max_delay) == (3, 0.5, 8.0)
    assert (RETRY_POLICIES["catalog_fetch"].attempts,
            RETRY_POLICIES["catalog_fetch"].base_delay,
            RETRY_POLICIES["catalog_fetch"].max_delay) == (3, 0.5, 8.0)
    # A probe is a health check: it never retries (SG-0403).
    assert RETRY_POLICIES["provider_probe"].attempts == 1
    assert retry_policy("unknown-operation").attempts == 3  # default: chat stream


def test_backoff_delay_grows_exponentially_and_caps(monkeypatch):
    """SG-0403: delay = min(max, base * 2**attempt) + 0-25% jitter."""
    monkeypatch.setattr(
        "backend.providers.resilience.random.uniform", lambda _low, _high: 0.0)
    assert [_backoff_delay(a, 0.5, 8.0) for a in range(7)] == [
        0.5, 1.0, 2.0, 4.0, 8.0, 8.0, 8.0,
    ]
    # Jitter stays within 0-25% of the uncapped delay.
    calls = []
    monkeypatch.setattr(
        "backend.providers.resilience.random.uniform",
        lambda low, high: calls.append((low, high)) or 0.2)
    assert _backoff_delay(1, 0.5, 8.0) == 1.2
    assert calls == [(0.0, 0.25)]


def test_retry_contracts_cover_all_registry_providers():
    """SG-0425: one matrix entry per registry provider, same core set."""
    assert set(PROVIDER_RETRY_CONTRACTS) == set(ALL_PROVIDERS)
    core = {408, 429, 500, 502, 503, 504}
    for pid, contract in PROVIDER_RETRY_CONTRACTS.items():
        assert core <= contract.retryable_statuses, pid
        assert contract.rate_limit_statuses == {429}, pid
        assert contract.honor_retry_after is True, pid
        assert contract.transient_error_codes, pid
    # Only Anthropic documents an extra retryable status (529 Overloaded).
    assert 529 in PROVIDER_RETRY_CONTRACTS["anthropic"].retryable_statuses
    for pid in ALL_PROVIDERS:
        if pid != "anthropic":
            assert 529 not in PROVIDER_RETRY_CONTRACTS[pid].retryable_statuses, pid
    assert provider_retry_contract("openai") is PROVIDER_RETRY_CONTRACTS["openai"]
    assert provider_retry_contract("unknown-provider") is None
    assert provider_retry_contract(None) is None


def test_provider_timeouts_cover_all_registry_providers():
    """SG-0426: one timeout entry per registry provider, pinned values."""
    assert set(PROVIDER_TIMEOUTS) == set(ALL_PROVIDERS)
    expected = {
        "openai": (60.0, None), "anthropic": (60.0, 60.0),
        "nvidia": (120.0, 10.0), "together": (60.0, None),
        "groq": (60.0, None), "openrouter": (60.0, None),
        "deepseek": (60.0, None), "mistral": (60.0, 60.0),
        "gemini": (60.0, None), "ollama": (90.0, 5.0),
        "gateway": (60.0, None),
    }
    for pid, (stream, connect) in expected.items():
        entry = PROVIDER_TIMEOUTS[pid]
        assert (entry.stream_seconds, entry.connect_seconds) == (stream, connect), pid
    assert provider_stream_timeout("unknown-provider") == DEFAULT_STREAM_TIMEOUT_SECONDS
    assert provider_stream_timeout(None) == DEFAULT_STREAM_TIMEOUT_SECONDS
    assert CATALOG_FETCH_TIMEOUT_SECONDS == 20.0
    assert PROVIDER_PROBE_TIMEOUT_SECONDS == 5.0


# =============================================================================
# SG-0425 — normalize_error consults the per-provider matrix
# =============================================================================


@pytest.mark.parametrize("provider", ALL_PROVIDERS)
def test_normalize_error_retry_matrix_per_provider(provider):
    """SG-0425: retryable flags pinned per provider with fake errors."""
    never = [401, 403, 404, 402]
    for status in never:
        failure = normalize_error(_http_status_error(status), provider=provider)
        assert failure.retryable is False, (provider, status)
    always = [408, 429, 500, 502, 503, 504]
    for status in always:
        failure = normalize_error(_http_status_error(status), provider=provider)
        assert failure.retryable is True, (provider, status)
    # Exotic 5xx are NOT retried for known providers (contract set).
    failure = normalize_error(_http_status_error(501), provider=provider)
    assert failure.retryable is False, (provider, 501)
    # Anthropic 529 Overloaded is retryable; for other vendors it is not.
    failure = normalize_error(_http_status_error(529), provider=provider)
    assert failure.retryable is (provider == "anthropic"), (provider, 529)
    if provider == "anthropic":
        assert failure.category == Errteamstegory.PROVIDER_UNAVAILABLE
    # 408 is a timeout, whatever the vendor.
    failure = normalize_error(_http_status_error(408), provider=provider)
    assert failure.category == Errteamstegory.TIMEOUT


@pytest.mark.parametrize("provider", ALL_PROVIDERS)
def test_normalize_error_quota_and_auth_never_retryable(provider):
    """SG-0425: quota/billing/auth win over any retryable status or code."""
    cases = [
        _http_status_error(429, code="insufficient_quota"),
        _http_status_error(429, error_type="insufficient_quota"),
        _http_status_error(402),
        _http_status_error(401, code="server_error"),
        _http_status_error(403, code="overloaded"),
    ]
    for exc in cases:
        failure = normalize_error(exc, provider=provider)
        assert failure.retryable is False, (provider, exc.response.status_code)
    failure = normalize_error(_http_status_error(429, code="insufficient_quota"),
                              provider=provider)
    assert failure.category == Errteamstegory.QUOTA_EXCEEDED


def test_normalize_error_transient_codes_are_retryable():
    """SG-0425: provider transient codes retry whatever the status."""
    for code_kwargs in ({"code": "server_error"}, {"error_type": "overloaded_error"},
                        {"code": "service_unavailable"}, {"code": "internal_error"},
                        {"code": "temporarily_unavailable"}):
        failure = normalize_error(_http_status_error(400, **code_kwargs), provider="openai")
        assert failure.retryable is True, code_kwargs
        assert failure.category == Errteamstegory.PROVIDER_UNAVAILABLE
    # The generic rule applies to unknown providers too.
    failure = normalize_error(_http_status_error(400, code="server_error"),
                              provider="fixture")
    assert failure.retryable is True
    # ... but an unknown provider keeps the generic 5xx range (501 retries).
    assert normalize_error(_http_status_error(501), provider="fixture").retryable is True
    assert normalize_error(_http_status_error(501), provider="openai").retryable is False


def test_normalize_error_retry_after_is_surfaced_not_waited():
    """SG-0425/D-R2: a 429 with Retry-After stays retryable=True (the flag
    describes the error) but the retry sites must NOT auto-retry it."""
    exc = _http_status_error(429, headers={"Retry-After": "31"})
    failure = normalize_error(exc, provider="openai")
    assert failure.category == Errteamstegory.RATE_LIMIT
    assert failure.retry_after_seconds == 31
    assert failure.retryable is True
    assert "31" in failure.message
    # The shared retry rule (used by retry_async and the stream loop)
    # refuses to auto-retry when a wait was published.
    assert is_retryable_error(exc, "openai") is False
    assert is_retryable_error(_http_status_error(429), "openai") is True
    assert is_retryable_error(_http_status_error(503), "openai") is True
    assert is_retryable_error(_http_status_error(401), "openai") is False

# =============================================================================
# SG-0403 — _stream_with_resilience reads the backoff table
# =============================================================================


async def test_stream_with_resilience_applies_policy_backoff(monkeypatch):
    """SG-0403: the stream loop sleeps the table delays (0.5s, 1.0s)."""
    from backend import providers as providers_pkg

    monkeypatch.setattr(
        "backend.providers.resilience.random.uniform", lambda _low, _high: 0.0)
    sleeps: list[float] = []

    async def capture_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", capture_sleep)
    calls = {"n": 0}

    async def factory():
        calls["n"] += 1
        if calls["n"] < 3:
            raise _http_status_error(503)
        yield "recovered"

    chunks = [c async for c in providers_pkg._stream_with_resilience(
        "test-policy-backoff", factory)]
    assert chunks == ["recovered"]
    assert calls["n"] == 3
    assert sleeps == [0.5, 1.0]


async def test_stream_with_resilience_attempts_come_from_policy(monkeypatch):
    """SG-0403: attempts default to the policy (3); an explicit override wins."""
    from backend import providers as providers_pkg

    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    calls = {"n": 0}

    async def factory():
        calls["n"] += 1
        raise _http_status_error(503)
        yield "never"  # pragma: no cover

    with pytest.raises(httpx.HTTPStatusError):
        async for _ in providers_pkg._stream_with_resilience("test-policy-attempts", factory):
            pass
    assert calls["n"] == 3
    calls["n"] = 0
    with pytest.raises(httpx.HTTPStatusError):
        async for _ in providers_pkg._stream_with_resilience(
                "test-policy-attempts", factory, attempts=1):
            pass
    assert calls["n"] == 1


# =============================================================================
# SG-0429 — cancellation propagates at the shared streaming primitive
# =============================================================================


async def test_stream_with_resilience_consumer_cancel_stops_factory():
    """SG-0429: cancelling the consumer mid-stream stops the provider
    factory (no retry, no breaker failure) and runs its cleanup."""
    from backend import providers as providers_pkg

    calls = {"n": 0}
    cleaned = {"done": False}
    started = asyncio.Event()

    async def factory():
        calls["n"] += 1
        try:
            yield "first"
            started.set()
            await asyncio.Event().wait()  # hang until cancelled
            yield "never"  # pragma: no cover
        finally:
            cleaned["done"] = True

    async def consume():
        return [c async for c in providers_pkg._stream_with_resilience(
            "test-cancel-consumer", factory)]

    task = asyncio.create_task(consume())
    await asyncio.wait_for(started.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert calls["n"] == 1  # no retry after a cancel
    assert cleaned["done"] is True  # provider stream torn down
    assert providers_pkg.breakers.get("test-cancel-consumer").failures == 0


async def test_stream_completion_close_stops_mock_provider_stream():
    """SG-0429: cancelling a resilient stream over the mock provider
    stops iteration (no further factory calls, no retry) and runs
    cleanup — the same task-cancellation path a client disconnect
    takes in production (chat_stream_routes cancels the endpoint
    task). Note: ``aclose()`` alone does NOT propagate cleanup
    synchronously to nested async generators (CPython defers inner
    asyncgen finalization; verified by a scratch probe), so the
    production-relevant primitive is task cancellation, tested here.
    """
    from backend import providers as providers_pkg
    from backend.providers.mock_provider import MockProvider

    config = ProviderConfig(
        provider_id="mock", label="Mock", local=True, env_key_name=None,
        api_base="", model_endpoint="", auth_type="none",
        json_path="", id_field="", litellm_prefix="mock/",
    )
    provider = MockProvider(config, None)
    calls = {"n": 0}
    cleaned = {"done": False}
    started = asyncio.Event()

    async def factory():
        calls["n"] += 1
        try:
            async for chunk in provider.stream_completion(
                    "mock/smoke-test", [{"role": "user", "content": "Hello"}]):
                yield chunk
                started.set()
                # Hang so the cancel lands deterministically mid-stream
                # (the mock provider would otherwise finish instantly).
                await asyncio.Event().wait()
        finally:
            cleaned["done"] = True

    seen: list = []

    async def consume():
        async for c in providers_pkg._stream_with_resilience(
                "test-mock-close", factory):
            seen.append(c)
        return seen

    task = asyncio.create_task(consume())
    await asyncio.wait_for(started.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(seen) == 1 and seen[0].text  # canned mock reply started
    assert calls["n"] == 1
    assert cleaned["done"] is True
    assert providers_pkg.breakers.get("test-mock-close").failures == 0


# =============================================================================
# SG-0402 — the catalog fetch retries transient failures (first use of retry_async)
# =============================================================================


class _CatalogResponse:
    """Minimal httpx.Response stand-in for catalog-fetch tests."""

    def __init__(self, json_data, status_code=200, headers=None):
        self._json_data = json_data
        self.status_code = status_code
        self.headers = dict(headers or {})

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"{self.status_code} error",
                request=httpx.Request("GET", "https://catalog.example.test/models"),
                response=self,
            )

    def json(self):
        return self._json_data


class _CatalogClient:
    """Minimal httpx.AsyncClient stand-in dispatching to a handler."""

    def __init__(self, handler, *_args, **_kwargs):
        self._handler = handler

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args, **kwargs):
        return False

    async def get(self, url, **kwargs):
        return self._handler(url, **kwargs)


def _run_catalog_fetch(handler):
    from backend import llm

    # Gate R4: patching httpx.AsyncClient is process-global, so
    # under full-suite contention a leaked background catalog
    # fetch from another test can land in this handler and
    # inflate the attempt count (seen once: 3 vs 2, passes
    # alone; the production retry loop itself is deterministic
    # — one 503 then success is exactly 2 calls, no third-call
    # path). Scope the fake to this test's own endpoint: foreign
    # URLs get an empty catalog and never reach the handler, so
    # the counts below pin this fetch's attempts only.
    def scoped_handler(url, **kwargs):
        if str(url) != "https://catalog.example.test/models":
            return _CatalogResponse({"data": []})
        return handler(url, **kwargs)

    with patch.object(
            httpx, "AsyncClient",
            lambda *a, **kw: _CatalogClient(scoped_handler, *a, **kw)):
        return asyncio.run(llm.fetch_models_from_provider(
            api_key="<redacted>",
            endpoint_url="https://catalog.example.test/models",
            provider_id="example",
            provider_label="Example",
        ))


def test_catalog_fetch_retries_transient_page_failure(monkeypatch):
    """SG-0402: one 503 blip is retried in place; the models arrive."""
    monkeypatch.setattr(
        "backend.providers.resilience.random.uniform", lambda _low, _high: 0.0)
    calls = {"n": 0}

    def handler(url, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _http_status_error(503)
        return _CatalogResponse({"data": [{"id": "fixture-one"}]})

    models = _run_catalog_fetch(handler)
    assert calls["n"] == 2
    assert [m["id"] for m in models] == ["fixture-one"]


def test_catalog_fetch_does_not_retry_auth_failure():
    """SG-0402: a 401 is terminal — one attempt, empty list, no retry."""
    calls = {"n": 0}

    def handler(url, **kwargs):
        calls["n"] += 1
        raise _http_status_error(401)

    models = _run_catalog_fetch(handler)
    assert calls["n"] == 1
    assert models == []


def test_catalog_fetch_does_not_retry_rate_limit_with_retry_after():
    """SG-0402/D-R2: a 429 with Retry-After is surfaced, not waited out."""
    calls = {"n": 0}

    def handler(url, **kwargs):
        calls["n"] += 1
        raise _http_status_error(429, headers={"Retry-After": "30"})

    models = _run_catalog_fetch(handler)
    assert calls["n"] == 1
    assert models == []


# =============================================================================
# SG-0426 — adapters read their stream timeout from the table
# =============================================================================


def _make_registry_anthropic_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="anthropic", label="Anthropic", local=False,
        env_key_name="ANTHROPIC_API_KEY", api_base="https://api.anthropic.com/v1",
        model_endpoint="https://api.anthropic.com/v1/models",
        auth_type="header", auth_header_name="x-api-key",
        extra_headers={"anthropic-version": "2023-06-01"},
        json_path="data", id_field="id", litellm_prefix="anthropic/",
    )


def _make_registry_gemini_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="gemini", label="Gemini", local=False,
        env_key_name="GEMINI_API_KEY",
        api_base="https://generativelanguage.googleapis.com/v1beta",
        model_endpoint="https://generativelanguage.googleapis.com/v1beta/models",
        auth_type="header", auth_header_name="x-goog-api-key",
        json_path="models", id_field="name", name_field="displayName",
        description_field="description", strip_prefix="models/",
        litellm_prefix="gemini/",
    )


def _make_ollama_config() -> ProviderConfig:
    return ProviderConfig(
        provider_id="ollama", label="Ollama", local=True, env_key_name=None,
        api_base="http://localhost:11434",
        model_endpoint="http://localhost:11434/api/tags",
        auth_type="none", json_path="models", id_field="name",
        litellm_prefix="ollama/",
    )


def _captured_timeout_kwargs(captured):
    """(stream, connect) pair from a captured httpx.Timeout (or scalar).

    ``stream_seconds`` is the per-read timeout, so it is the Timeout's
    ``read`` attribute; ``connect`` is the connect timeout.
    """
    timeout = captured["timeout"]
    if isinstance(timeout, httpx.Timeout):
        return (timeout.read, timeout.connect)
    return (timeout, None)


def _claude_sse_reply(text):
    """Minimal native Claude SSE round (message_start … message_stop)."""
    frames = [
        {"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
        {"type": "content_block_start", "index": 0,
         "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0,
         "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
         "usage": {"output_tokens": 4}},
        {"type": "message_stop"},
    ]
    return "".join(f"event: {frame['type']}\ndata: {json.dumps(frame)}\n\n"
                   for frame in frames)


async def test_anthropic_native_stream_uses_table_timeout(monkeypatch):
    """SG-0426: the native Claude path passes the table timeout to httpx.

    Non-vacuous: the table value is monkeypatched to a distinct 61s, so
    a reverted literal 60s would fail this test.
    """
    from backend.providers.anthropic import AnthropicProvider

    monkeypatch.setitem(PROVIDER_TIMEOUTS, "anthropic",
                        ProviderTimeouts(stream_seconds=61.0, connect_seconds=61.0))
    captured: dict = {}
    real_client = httpx.AsyncClient

    def respond(request):
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                              text=_claude_sse_reply("Reply"))

    transport = httpx.MockTransport(respond)

    def fake_client(**kwargs):
        captured.update(kwargs)
        return real_client(transport=transport, **kwargs)

    provider = AnthropicProvider(_make_registry_anthropic_config(), "fixture")
    with patch("backend.providers.anthropic.httpx.AsyncClient",
               side_effect=fake_client):
        chunks = [chunk async for chunk in provider.stream_completion(
            "anthropic/claude-opus-5-5", [{"role": "user", "content": "Hi"}],
            temperature=None, api_key="<redacted>",
        )]
    assert _captured_timeout_kwargs(captured) == (61.0, 61.0)
    assert chunks == ["Reply"]


async def test_mistral_native_stream_uses_table_timeout(monkeypatch):
    """SG-0426: the native Mistral path passes the table timeout to httpx."""
    from backend.providers.openai_compatible import MistralProvider

    monkeypatch.setitem(PROVIDER_TIMEOUTS, "mistral",
                        ProviderTimeouts(stream_seconds=61.0, connect_seconds=61.0))
    captured: dict = {}
    real_client = httpx.AsyncClient

    def respond(request):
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

    transport = httpx.MockTransport(respond)

    def fake_client(**kwargs):
        captured.update(kwargs)
        return real_client(transport=transport, **kwargs)

    config = ProviderConfig(
        provider_id="mistral", label="Mistral", local=False,
        env_key_name="MISTRAL_API_KEY", api_base="https://api.mistral.ai/v1",
        model_endpoint="https://api.mistral.ai/v1/models",
        auth_type="bearer", json_path="data", id_field="id",
        litellm_prefix="mistral/",
    )
    provider = MistralProvider(config, "fixture")
    with patch("backend.providers.openai_compatible.httpx.AsyncClient",
               side_effect=fake_client):
        chunks = [chunk async for chunk in provider.stream_completion(
            "mistral/mistral-large", [{"role": "user", "content": "Hello"}],
            temperature=0.5, max_tokens=512, reasoning_effort="medium",
            api_key="<redacted>",
        )]
    assert _captured_timeout_kwargs(captured) == (61.0, 61.0)
    assert [chunk.text for chunk in chunks if chunk.text] == ["Reply"]


async def test_nvidia_stream_uses_table_timeout(monkeypatch):
    """SG-0426: the NVIDIA path passes the table timeout to httpx."""
    from backend.providers.nvidia import NVIDIAProvider

    monkeypatch.setitem(PROVIDER_TIMEOUTS, "nvidia",
                        ProviderTimeouts(stream_seconds=121.0, connect_seconds=11.0))
    captured: dict = {}
    real_client = httpx.AsyncClient
    model = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    hosted = "https://integrate.api.nvidia.com/v1"

    def respond(request):
        chunks = [
            {"choices": [{"delta": {"reasoning_content": "Thinking"}}]},
            {"choices": [{"delta": {"content": "Answer"}, "finish_reason": "stop"}]},
        ]
        return httpx.Response(200, text="".join(
            f"data: {json.dumps(chunk)}\n\n" for chunk in chunks) + "data: [DONE]\n\n")

    transport = httpx.MockTransport(respond)

    def fake_client(**kwargs):
        captured.update(kwargs)
        return real_client(transport=transport, **kwargs)

    provider = NVIDIAProvider(_make_ollama_config())
    with patch("backend.providers.nvidia.settings") as settings, patch(
            "backend.providers.nvidia.httpx.AsyncClient", side_effect=fake_client):
        settings.NVIDIA_NIM_BASE_URL = hosted
        chunks = [chunk async for chunk in provider.stream_completion(
            f"nvidia::nvidia_nim/{model}", [{"role": "user", "content": "Hello"}],
            temperature=None, reasoning_effort="low", api_key="<redacted>",
            include_metadata=True,
        )]
    assert _captured_timeout_kwargs(captured) == (121.0, 11.0)
    assert chunks[0].reasoning == "Thinking"
    assert chunks[1].text == "Answer"


async def test_ollama_stream_uses_table_timeout(monkeypatch):
    """SG-0426: the Ollama path passes the table timeout to httpx."""
    from backend.providers.ollama import OllamaProvider

    monkeypatch.setitem(PROVIDER_TIMEOUTS, "ollama",
                        ProviderTimeouts(stream_seconds=91.0, connect_seconds=6.0))
    captured: dict = {}
    real_client = httpx.AsyncClient

    def respond(request):
        # RZ-C: bounded /api/tags probe runs before the stream.
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []})
        assert request.url.path == "/api/chat"
        return httpx.Response(200, text="\n".join([
            json.dumps({"message": {"content": "Reply"}, "done": False}),
            json.dumps({"message": {"content": ""}, "done": True,
                        "prompt_eval_count": 3, "eval_count": 2}),
        ]))

    transport = httpx.MockTransport(respond)

    def fake_client(**kwargs):
        captured.update(kwargs)
        return real_client(transport=transport, **kwargs)

    provider = OllamaProvider(_make_ollama_config())
    with patch("backend.providers.ollama._try_start_ollama", new_callable=AsyncMock), patch(
            "backend.providers.ollama.httpx.AsyncClient", side_effect=fake_client):
        chunks = [chunk async for chunk in provider.stream_completion(
            "ollama/fixture", [{"role": "user", "content": "Hello"}], temperature=None,
        )]
    assert _captured_timeout_kwargs(captured) == (91.0, 6.0)
    assert [chunk.text for chunk in chunks if chunk.text] == ["Reply"]


async def test_hung_ollama_stream_fails_within_table_bound(monkeypatch):
    """SG-0426: a hung provider fails with a timeout error within the
    bound instead of hanging forever (table value shrunk for the test).

    A real socket server is used, not a MockTransport: httpx does not
    enforce read timeouts inside MockTransport handlers, so a mocked
    slow handler would never time out and the test would prove
    nothing. The server sleeps 5s before answering; the table timeout
    is 0.2s, so the provider must fail in well under 2s.
    """
    import http.server
    import threading

    from backend.config import settings
    from backend.providers.ollama import OllamaProvider

    class SlowHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - stdlib handler name
            time.sleep(5)
            body = json.dumps(
                {"message": {"content": "too late"}, "done": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # keep the test log clean
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setitem(PROVIDER_TIMEOUTS, "ollama",
                            ProviderTimeouts(stream_seconds=0.2, connect_seconds=0.05))
        monkeypatch.setattr(
            settings, "OLLAMA_BASE_URL",
            f"http://127.0.0.1:{server.server_address[1]}")
        provider = OllamaProvider(_make_ollama_config())
        started = time.monotonic()
        with patch("backend.providers.ollama._try_start_ollama",
                   new_callable=AsyncMock), pytest.raises(RuntimeError) as exc_info:
            async for _ in provider.stream_completion(
                    "ollama/fixture", [{"role": "user", "content": "Hello"}],
                    temperature=None):
                pass
        elapsed = time.monotonic() - started
        # httpx.ReadTimeout carries an empty message in this httpx
        # version, so assert on the cause type, not the text.
        assert isinstance(exc_info.value.__cause__, httpx.TimeoutException)
        assert elapsed < 2.0, f"hung provider took {elapsed:.2f}s to fail"
    finally:
        server.shutdown()
        server.server_close()


async def test_litellm_paths_use_table_timeout(monkeypatch):
    """SG-0426: every LiteLLM path passes the table timeout to litellm.

    Covers Gemini (native LiteLLM), Together via the shared
    OpenAI-compatible base, and the LiteLLM fallback provider itself.
    Non-vacuous: each table value is monkeypatched to a distinct
    number, so a reverted literal 60 would fail.
    """
    from backend.providers.gemini import GeminiProvider
    from backend.providers.litellm_fallback import LiteLLMProvider
    from backend.providers.openai_compatible import TogetherProvider

    async def empty_stream(*args, **kwargs):
        if False:
            yield None

    cases = [
        ("gemini", 62.0, GeminiProvider(_make_registry_gemini_config(), "fixture"),
         "gemini/gemini-2.0-flash"),
        ("together", 63.0, TogetherProvider(ProviderConfig(
            provider_id="together", label="Together AI", local=False,
            env_key_name="TOGETHER_API_KEY", api_base="https://api.together.xyz/v1",
            model_endpoint="https://api.together.xyz/v1/models",
            auth_type="bearer", json_path="data", id_field="id",
            litellm_prefix="together_ai/",
         ), "fixture"), "together_ai/meta-llama/Llama-3-70b-chat-hf"),
        ("openrouter", 65.0, LiteLLMProvider(ProviderConfig(
            provider_id="openrouter", label="OpenRouter", local=False,
            env_key_name="OPENROUTER_API_KEY", api_base="https://openrouter.ai/api/v1",
            model_endpoint="https://openrouter.ai/api/v1/models",
            auth_type="bearer", json_path="data", id_field="id",
            litellm_prefix="openrouter/",
         ), "fixture"), "openrouter/openai/gpt-4o-mini"),
    ]
    for provider_id, distinct, provider, model_id in cases:
        monkeypatch.setitem(PROVIDER_TIMEOUTS, provider_id,
                            ProviderTimeouts(stream_seconds=distinct, connect_seconds=None))
        with patch("litellm.acompletion", return_value=empty_stream()) as completion:
            chunks = [chunk async for chunk in provider.stream_completion(
                model_id, [{"role": "user", "content": "Hi"}],
                temperature=0.5, api_key="<redacted>",
            )]
        assert chunks == []
        assert completion.call_args.kwargs["timeout"] == distinct, provider_id
