"""Phase 3 P3-26 (quota-aware provider routing + auto-fallback + usage ledger).

Proves behaviour with stub providers, not just config:

- a provider answering 429 is skipped and the next provider answers
  (stub providers; the failed attempt's message_start is discarded,
  the answering attempt's message_start carries the fallback note);
- a quota-exhausted provider stays cooled down until its cooldown
  lapses (and is skipped by strategy choice while cooled);
- all providers failing yields the ORIGINAL (first) error, not a
  masked one; auth errors and post-content errors never fall back;
- the usage ledger records tokens + cost per provider/model from a
  real routed chat call, attributed to the answering provider, with
  the fallback counted;
- GET /api/routing/health + POST /api/routing/fallback-chain work.

No live providers, no network, no credentials.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

os.environ["TEST_MODE"] = "1"

import httpx
import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import llm  # noqa: E402
from backend.api_routes import chat_stream_routes as csr  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.providers import fallback_chain as fallback_chain_module  # noqa: E402
from backend.providers.base import ModelInfo  # noqa: E402
from backend.providers.fallback_chain import FallbackChain  # noqa: E402
from backend.quota_routing import (  # noqa: E402
    is_fallback_eligible,
    normalize_litellm_id,
    quota_cooldown_seconds,
    resolve_fallback_chain,
)
from backend.response_events import (  # noqa: E402
    ResponseEventBuilder,
    UsageInfo,
    normalize_error,
)
from fastapi.testclient import TestClient  # noqa: E402

MODEL_A = "provider-a::shared/model"
MODEL_A2 = "provider-a::shared/model-alt"  # same provider + litellm, other model id
MODEL_B = "provider-b::shared/model"
MODEL_C = "provider-c::other-model"
MESSAGES = [{"role": "user", "content": "Hello"}]


def _http_error(status: int, *, retry_after: int | None = None,
                body: dict | None = None) -> httpx.HTTPStatusError:
    """A real httpx error carrying a real status + optional Retry-After."""
    headers = {"retry-after": str(retry_after)} if retry_after else {}
    request = httpx.Request("POST", "https://provider.invalid/v1/chat")
    response = httpx.Response(
        status, headers=headers, request=request,
        json=body or {"error": {"message": f"HTTP {status}", "code": "error", "type": "error"}},
    )
    return httpx.HTTPStatusError(f"{status} error", request=request, response=response)


def _provider_of(model_id: str) -> str:
    return model_id.split("::", 1)[0]


class _StubProviders:
    """Scripted provider streams: model_id -> list of steps.

    Steps: ("error", exc) — message_start + ERROR event, then end;
    ("raise", exc) — message_start, then raise; ("text", s) — a full
    text reply; ("usage_text", s, in_tokens, out_tokens) — text reply
    with a USAGE event; ("text_then_error", s, exc) — text, then ERROR.
    """

    def __init__(self, script: dict[str, list[tuple]]):
        self.script = script
        self.calls: list[str] = []

    async def stream_response_events(  # noqa: PLR0917 — mirrors the provider signature
            self, model_id, _messages, _db, _temperature=0.7,
            _max_tokens=None, _reasoning_effort=None,
            message_id=None, request_id=None, **_kwargs):
        self.calls.append(model_id)
        provider = _provider_of(model_id)
        builder = ResponseEventBuilder(provider, model_id, message_id, request_id)
        for step in self.script.get(model_id, [("text", "stub reply")]):
            kind = step[0]
            if kind == "error":
                yield builder.message_start()
                yield builder.error(normalize_error(step[1], provider=provider, model=model_id))
                return
            if kind == "raise":
                yield builder.message_start()
                raise step[1]
            if kind == "text":
                yield builder.message_start()
                for event in builder.text_delta(step[1]):
                    yield event
                yield builder.text_end()
                yield builder.message_end()
                return
            if kind == "usage_text":
                yield builder.message_start()
                for event in builder.text_delta(step[1]):
                    yield event
                yield builder.text_end()
                yield builder.usage(UsageInfo(
                    input_tokens=step[2], output_tokens=step[3],
                    total_tokens=step[2] + step[3]))
                yield builder.message_end()
                return
            if kind == "text_then_error":
                yield builder.message_start()
                for event in builder.text_delta(step[1]):
                    yield event
                yield builder.error(normalize_error(step[2], provider=provider, model=model_id))
                return
        raise AssertionError(f"stub script for {model_id} ran out of steps")


class _StubCompletions:
    """Scripted plain completions: model_id -> ("raise", exc) | ("text", s)."""

    def __init__(self, script: dict[str, tuple]):
        self.script = script
        self.calls: list[str] = []

    async def stream_completion(  # noqa: PLR0917 — mirrors the provider signature
            self, model_id, _messages, _db, _temperature=0.7,
            _max_tokens=None, _reasoning_effort=None, **_kwargs):
        self.calls.append(model_id)
        kind, value = self.script.get(model_id, ("text", "stub reply"))
        if kind == "raise":
            raise value
        yield value


def _catalog(*models: SimpleNamespace) -> list[SimpleNamespace]:
    return list(models)


def _model(model_id: str, litellm_id: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=model_id, litellm_id=litellm_id,
        provider_id=_provider_of(model_id), provider=_provider_of(model_id))


@pytest.fixture
def fresh_chain(monkeypatch):
    """A fresh FallbackChain per test (the global singleton leaks state).

    Configured with the stub providers so get_states() reports them.
    """
    chain = FallbackChain()
    chain.configure(["provider-a", "provider-b", "provider-c"])
    monkeypatch.setattr(
        fallback_chain_module, "get_fallback_chain", lambda: chain)
    return chain


@pytest.fixture
def stub_providers(monkeypatch, fresh_chain):
    """Install scripted provider streams; returns the stub to script."""
    from backend import providers as providers_pkg

    stub = _StubProviders({})
    monkeypatch.setattr(
        providers_pkg, "stream_response_events", stub.stream_response_events)
    monkeypatch.setattr(
        llm, "list_models",
        AsyncMock(return_value=_catalog(
            _model(MODEL_A, "shared/model"), _model(MODEL_B, "shared/model"))))
    return stub


async def _collect(model_id: str, **kwargs):
    return [event async for event in llm.stream_response_events(
        model_id, MESSAGES, None, user_id="u1", **kwargs)]


def _text(events) -> str:
    return "".join(e.content or "" for e in events if e.type == "text_delta")


# ------------------------------------------------------- chain resolution

def test_normalize_litellm_id_strips_provider_prefixes():
    assert normalize_litellm_id("openai/gpt-4o-mini") == normalize_litellm_id("gpt-4o-mini")
    assert normalize_litellm_id("openrouter/openai/gpt-4o-mini") == normalize_litellm_id("gpt-4o-mini")
    assert normalize_litellm_id("meta-llama/Llama-3.3-70B-Instruct-Turbo") != normalize_litellm_id("llama-3.3-70b-versatile")
    assert normalize_litellm_id(None) == ""
    assert normalize_litellm_id("") == ""


def test_resolve_chain_combo_first_then_implicit_same_model():
    combos = [{"name": "fast", "steps": [MODEL_A, MODEL_C]}]
    available = _catalog(
        _model(MODEL_A, "shared/model"), _model(MODEL_B, "shared/model"),
        _model(MODEL_C, "other/model"))
    chain = resolve_fallback_chain(
        MODEL_A, combos, available, provider_order=["provider-b", "provider-c"])
    assert chain == [MODEL_C, MODEL_B]


def test_resolve_chain_deprioritizes_cooled_down_providers():
    # D-P326-13: a cooled-down provider sorts last, never drops out —
    # the provider that just rate-limited is always cooled by the time
    # the chain is built, so dropping it would make same-provider
    # fallback impossible.
    available = _catalog(
        _model(MODEL_A, "shared/model"), _model(MODEL_B, "shared/model"),
        _model(MODEL_C, "shared/model"))
    chain = resolve_fallback_chain(
        MODEL_A, [], available, provider_order=["provider-b", "provider-c"],
        cooled_down_providers=frozenset({"provider-b"}))
    assert chain == [MODEL_C, MODEL_B]
    # With only a cooled-down provider to fall back to, it is still tried.
    chain = resolve_fallback_chain(
        MODEL_A, [], available[:2], cooled_down_providers=frozenset({"provider-b"}))
    assert chain == [MODEL_B]
    # Explicit combo steps keep the user's order even when cooled.
    combos = [{"name": "c", "steps": [MODEL_A, MODEL_B]}]
    chain = resolve_fallback_chain(
        MODEL_A, combos, [], cooled_down_providers=frozenset({"provider-b"}))
    assert chain == [MODEL_B]


def test_resolve_chain_is_capped():
    combos = [{"name": "long", "steps": [MODEL_A] + [f"p{i}::m{i}" for i in range(9)]}]
    chain = resolve_fallback_chain(MODEL_A, combos, [], max_fallbacks=4)
    assert len(chain) == 4


def test_quota_cooldown_seconds_clamps_retry_after():
    assert quota_cooldown_seconds(120) == 120.0
    assert quota_cooldown_seconds(None) == 60.0
    assert quota_cooldown_seconds(5000) == 900.0
    assert quota_cooldown_seconds(0) == 1.0
    assert quota_cooldown_seconds("bogus") == 60.0


# ------------------------------------------------------- llm fallback

@pytest.mark.asyncio
async def test_429_skips_to_next_provider(stub_providers, fresh_chain):
    stub_providers.script = {
        MODEL_A: [("error", _http_error(429, retry_after=120))],
        MODEL_B: [("usage_text", "hello from B", 12, 7)],
    }
    events = await _collect(MODEL_A)
    assert _text(events) == "hello from B"
    # The failed attempt's message_start is discarded: exactly one.
    starts = [e for e in events if e.type == "message_start"]
    assert len(starts) == 1
    assert starts[0].model == MODEL_B
    # The answering attempt announces the switch (D-P326-9).
    fallback = starts[0].metadata.get("fallback")
    assert fallback["from_model"] == MODEL_A
    assert fallback["to_model"] == MODEL_B
    assert fallback["from_provider"] == "provider-a"
    assert fallback["to_provider"] == "provider-b"
    assert fallback["error_category"] == "rate_limit"
    assert stub_providers.calls == [MODEL_A, MODEL_B]
    # The 429 cooled provider-a down (Retry-After honoured).
    assert fresh_chain.quota_exhausted("provider-a")
    state = fresh_chain.quota_exhaustion("provider-a")
    assert state["cooldown_seconds"] == 120.0
    assert state["seconds_remaining"] > 0
    # ...and the breaker counted the failure.
    assert fresh_chain.get_states()["provider-a"]["failures"] == 1


@pytest.mark.asyncio
async def test_429_falls_back_to_same_provider_other_model(
        stub_providers, fresh_chain, monkeypatch):
    """Regression (D-P326-13, found by the browser probe): a 429 cools
    the provider, but the fallback chain must still try another model
    on the SAME provider — per-model rate-limit buckets differ, and
    excluding the cooled provider would make this fallback impossible."""
    monkeypatch.setattr(
        llm, "list_models",
        AsyncMock(return_value=_catalog(
            _model(MODEL_A, "shared/model"), _model(MODEL_A2, "shared/model"))))
    stub_providers.script = {
        MODEL_A: [("error", _http_error(429, retry_after=30))],
        MODEL_A2: [("usage_text", "hello from A2", 5, 3)],
    }
    events = await _collect(MODEL_A)
    assert _text(events) == "hello from A2"
    assert stub_providers.calls == [MODEL_A, MODEL_A2]
    starts = [e for e in events if e.type == "message_start"]
    assert len(starts) == 1
    fallback = starts[0].metadata.get("fallback")
    assert fallback["from_model"] == MODEL_A
    assert fallback["to_model"] == MODEL_A2
    assert fallback["from_provider"] == fallback["to_provider"] == "provider-a"
    assert fresh_chain.quota_exhausted("provider-a")


@pytest.mark.asyncio
async def test_quota_error_cools_down_and_lapses(fresh_chain):
    fresh_chain.record_quota_exhausted("provider-a", retry_after_seconds=120,
                                       reason="rate_limit")
    assert fresh_chain.quota_exhausted("provider-a")
    # Strategy choice skips a cooled-down provider while it is cooled.
    from backend.providers.fallback_chain import choose_provider

    states = fresh_chain.get_states()
    assert "provider-a" in states
    chosen, _ = choose_provider(["provider-a", "provider-b"], "priority", states)
    assert chosen == "provider-b"
    # A 1 s cooldown really lapses (Retry-After is honoured, not sticky).
    fresh_chain.record_quota_exhausted("provider-b", retry_after_seconds=1)
    assert fresh_chain.quota_exhausted("provider-b")
    time.sleep(1.2)
    assert not fresh_chain.quota_exhausted("provider-b")
    assert fresh_chain.quota_exhaustion("provider-b") is None


@pytest.mark.asyncio
async def test_all_providers_fail_returns_original_error(stub_providers, fresh_chain):
    stub_providers.script = {
        MODEL_A: [("error", _http_error(429, retry_after=30))],
        MODEL_B: [("error", _http_error(503))],
    }
    events = await _collect(MODEL_A)
    assert _text(events) == ""
    errors = [e for e in events if e.type == "error"]
    assert len(errors) == 1
    # The ORIGINAL error (provider-a's 429), not provider-b's 503 and
    # not a masked "all providers failed" wrapper.
    assert errors[0].error.category == "rate_limit"
    assert "limiting requests" in errors[0].error.message
    assert errors[0].provider == "provider-a"
    assert stub_providers.calls == [MODEL_A, MODEL_B]


@pytest.mark.asyncio
async def test_auth_error_does_not_fall_back(stub_providers, fresh_chain):
    stub_providers.script = {
        MODEL_A: [("error", _http_error(401))],
        MODEL_B: [("text", "must not answer")],
    }
    events = await _collect(MODEL_A)
    assert _text(events) == ""
    errors = [e for e in events if e.type == "error"]
    assert len(errors) == 1
    assert errors[0].error.category == "authentication_error"
    assert stub_providers.calls == [MODEL_A]  # provider-b never tried


@pytest.mark.asyncio
async def test_error_after_first_chunk_never_falls_back(stub_providers, fresh_chain):
    stub_providers.script = {
        MODEL_A: [("text_then_error", "partial", _http_error(503))],
        MODEL_B: [("text", "must not answer")],
    }
    events = await _collect(MODEL_A)
    assert _text(events) == "partial"
    errors = [e for e in events if e.type == "error"]
    assert len(errors) == 1
    assert errors[0].error.category == "provider_unavailable"
    assert stub_providers.calls == [MODEL_A]


@pytest.mark.asyncio
async def test_quota_exceeded_billing_falls_back(stub_providers, fresh_chain):
    stub_providers.script = {
        MODEL_A: [("error", _http_error(402, body={
            "error": {"message": "insufficient_quota: billing hard limit",
                      "code": "insufficient_quota", "type": "insufficient_quota"}}))],
        MODEL_B: [("text", "answered by B")],
    }
    events = await _collect(MODEL_A)
    assert _text(events) == "answered by B"
    assert fresh_chain.quota_exhausted("provider-a")


@pytest.mark.asyncio
async def test_stream_completion_falls_back_before_first_chunk(monkeypatch, fresh_chain):
    from backend import providers as providers_pkg

    stub = _StubCompletions({
        MODEL_A: ("raise", _http_error(429, retry_after=30)),
        MODEL_B: ("text", "completion from B"),
    })
    monkeypatch.setattr(providers_pkg, "stream_completion", stub.stream_completion)
    monkeypatch.setattr(
        llm, "list_models",
        AsyncMock(return_value=_catalog(
            _model(MODEL_A, "shared/model"), _model(MODEL_B, "shared/model"))))
    chunks = [c async for c in llm.stream_completion(MODEL_A, MESSAGES, None, user_id="u1")]
    assert "".join(chunks) == "completion from B"
    assert stub.calls == [MODEL_A, MODEL_B]


@pytest.mark.asyncio
async def test_stream_completion_all_fail_raises_original(monkeypatch, fresh_chain):
    from backend import providers as providers_pkg

    first = _http_error(429, retry_after=30)
    stub = _StubCompletions({
        MODEL_A: ("raise", first),
        MODEL_B: ("raise", _http_error(503)),
    })
    monkeypatch.setattr(providers_pkg, "stream_completion", stub.stream_completion)
    monkeypatch.setattr(
        llm, "list_models",
        AsyncMock(return_value=_catalog(
            _model(MODEL_A, "shared/model"), _model(MODEL_B, "shared/model"))))
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        _ = [c async for c in llm.stream_completion(MODEL_A, MESSAGES, None, user_id="u1")]
    assert exc_info.value is first


@pytest.mark.asyncio
async def test_execute_with_fallback_raises_first_error():
    chain = FallbackChain()
    chain.configure(["bad", "worse"])

    async def _bad():
        raise RuntimeError("first boom")

    async def _worse():
        raise ValueError("second boom")

    with pytest.raises(RuntimeError, match="first boom"):
        await chain.execute_with_fallback({"bad": _bad, "worse": _worse})


def test_is_fallback_eligible_matrix():
    assert is_fallback_eligible(normalize_error(_http_error(429))) is True
    assert is_fallback_eligible(normalize_error(_http_error(503))) is True
    assert is_fallback_eligible(normalize_error(_http_error(401))) is False
    assert is_fallback_eligible(normalize_error(_http_error(404))) is False
    assert is_fallback_eligible(normalize_error(_http_error(402, body={
        "error": {"message": "insufficient_quota", "code": "insufficient_quota",
                  "type": "insufficient_quota"}}))) is True
    assert is_fallback_eligible(None) is False


# ------------------------------------------------------- API: routes + ledger

def _api_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/test.db")
    reset_engine_for_testing()
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing

    reset_rate_limit_store_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "p326_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _sse_frames(text: str) -> list[tuple[str | None, str]]:
    frames = []
    for raw_block in text.split("\n\n"):
        block = raw_block.strip()
        if not block:
            continue
        ev = None
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].lstrip())
        if ev or data_lines:
            frames.append((ev, "\n".join(data_lines)))
    return frames


def test_routing_health_reports_states(client):
    headers = _auth_headers(client)
    r = client.get("/api/routing/health", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "providers" in body and "usable_providers" in body
    assert "openai" in body["providers"]
    assert body["providers"]["openai"]["quota_exhausted"] is None
    assert "priority" in body["strategies"]
    assert body["cooled_down_providers"] == []


def test_routing_fallback_chain_preview(client, monkeypatch):
    headers = _auth_headers(client)
    body = {
        "model_id": MODEL_A,
        "candidates": [
            {"id": MODEL_A, "litellm_id": "shared/model", "provider": "provider-a"},
            {"id": MODEL_B, "litellm_id": "shared/model", "provider": "provider-b"},
            {"id": MODEL_C, "litellm_id": "other/model", "provider": "provider-c"},
        ],
    }
    r = client.post("/api/routing/fallback-chain", headers=headers, json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["chain"] == [MODEL_B]  # same model, other provider only
    assert data["combo"] is None
    assert data["max_fallbacks"] == 4
    # A cooled-down provider is deprioritized, never dropped (D-P326-13).
    chain = fallback_chain_module.get_fallback_chain()
    chain.record_quota_exhausted("provider-b", retry_after_seconds=60)
    try:
        r = client.post("/api/routing/fallback-chain", headers=headers, json=body)
        assert r.json()["chain"] == [MODEL_B]
    finally:
        # The global chain is shared: clear the test cooldown so later
        # tests see a clean provider-b.
        chain._quota_exhaustions.pop("provider-b", None)


def test_ledger_records_tokens_cost_and_fallback_from_real_routed_call(
        client, monkeypatch):
    """End-to-end: a real chat stream through llm (stub providers) with
    a combo chain — provider-a 429s, provider-b answers with usage —
    lands in the Usage ledger attributed to provider-b, with the
    fallback counted and visible as an SSE event."""
    from backend import providers as providers_pkg

    headers = _auth_headers(client)
    # Opt in (MESSAGE_SENT recording is opt-in) and set the combo chain.
    assert client.put("/api/user/settings", headers=headers, json={
        "settings": {
            "analyticsOptIn": True,
            "modelCombos": json.dumps([{
                "name": "p326 combo",
                "steps": ["openai::gpt-4o-mini", "groq::llama-3.3-70b-versatile"],
            }]),
        },
    }).status_code == 200
    monkeypatch.setattr(settings, "FEATURE_ANALYTICS", True)

    stub = _StubProviders({
        "openai::gpt-4o-mini": [("error", _http_error(429, retry_after=30))],
        "groq::llama-3.3-70b-versatile": [
            ("usage_text", "ledger reply", 12, 7)],
    })
    monkeypatch.setattr(
        providers_pkg, "stream_response_events", stub.stream_response_events)
    monkeypatch.setattr(
        llm, "list_models", AsyncMock(return_value=[]))

    def _catalog_model(model_id):
        if model_id == "openai::gpt-4o-mini":
            return ModelInfo(
                id=model_id, name="gpt-4o-mini", provider_id="openai",
                provider_label="OpenAI", litellm_id="gpt-4o-mini",
                context_window=128000,
                input_price_per_token_usd=0.00000015,
                output_price_per_token_usd=0.0000006)
        if model_id == "groq::llama-3.3-70b-versatile":
            return ModelInfo(
                id=model_id, name="llama-3.3-70b-versatile", provider_id="groq",
                provider_label="Groq", litellm_id="llama-3.3-70b-versatile",
                context_window=32768,
                input_price_per_token_usd=0.00000059,
                output_price_per_token_usd=0.00000079)
        return None

    monkeypatch.setattr(csr, "get_catalog_model", _catalog_model)

    resp = client.post("/api/chat/stream", headers=headers, json={
        "model": "openai::gpt-4o-mini",
        "messages": [{"role": "user", "content": "Ledger check, please."}],
    })
    assert resp.status_code == 200, resp.text
    frames = _sse_frames(resp.text)
    # The fallback is visible in the stream as a route-level event.
    fallback_frames = [json.loads(d) for ev, d in frames if ev == "provider_fallback"]
    assert len(fallback_frames) == 1
    assert fallback_frames[0]["from_model"] == "openai::gpt-4o-mini"
    assert fallback_frames[0]["to_model"] == "groq::llama-3.3-70b-versatile"
    # The reply text came from the fallback provider.
    response_events = [json.loads(d) for ev, d in frames if ev == "response_event"]
    assert any(e.get("type") == "text_delta" and "ledger reply" in (e.get("content") or "")
               for e in response_events)

    stats = client.get("/api/analytics/stats?days=14", headers=headers).json()
    assert stats["enabled"] is True
    rows = stats["by_provider_model"]
    assert len(rows) == 1, rows
    row = rows[0]
    # Attributed to the ANSWERING provider/model, with the stub's exact
    # token counts and a real (nonzero) cost — not the requested model.
    assert row["provider"] == "groq"
    assert row["model"] == "groq::llama-3.3-70b-versatile"
    assert row["messages"] == 1
    assert row["input_tokens"] == 12
    assert row["output_tokens"] == 7
    assert row["cost_usd"] is not None and row["cost_usd"] > 0
    assert stats["fallbacks"]["count"] == 1
    recent = stats["fallbacks"]["recent"][0]
    assert recent["from_model"] == "openai::gpt-4o-mini"
    assert recent["to_model"] == "groq::llama-3.3-70b-versatile"
    assert recent["reason"] == "rate_limit"
