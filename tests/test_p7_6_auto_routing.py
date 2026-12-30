"""Phase 7 P7-6 — auto models, combo strategies, aliases, quota telemetry.

Proves behaviour, not just config:

- ``auto`` / ``auto/cheap`` / ``auto/fast`` / ``auto/coding`` /
  ``auto/thrifty`` resolve over capability + estimated cost +
  recorded latency + provider-reported quota headroom, with cooled
  providers and reported-empty quota windows excluded, unknown
  numbers never invented, and thrifty refusing rather than spending;
- the decision reason names the picked model and the known facts;
- combo ``strategy`` ordering (the genuine subset of the deleted
  dead ``providers/enhanced`` classes) over real candidate rows;
- aliases resolve (incl. alias -> auto, alias -> combo), cycles and
  dangling targets refuse honestly, bare unknown names stay unknown;
- quota telemetry parses OpenAI/Groq, Anthropic and generic
  rate-limit headers + the OpenRouter key payload, is per-account,
  goes stale after its reset, and reports honest unknown otherwise;
- the live llm event path resolves auto, annotates message_start
  with the routing decision, and falls back to the ranked runner-up;
- the API dry-run + quota endpoints answer for the caller only.

No live providers, no network, fake keys only.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import random
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

import httpx  # noqa: E402
import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.routing_routes  # noqa: E402,F401
from backend import auto_routing, llm  # noqa: E402
from backend.auto_routing import (  # noqa: E402
    VirtualModelError,
    order_combo_steps,
    parse_aliases,
    rank_auto_candidates,
    resolve_virtual_model,
)
from backend.config import settings  # noqa: E402
from backend.database import (  # noqa: E402
    Base,
    get_engine,
    reset_engine_for_testing,
)
from backend.main import create_app  # noqa: E402
from backend.providers import quota_telemetry  # noqa: E402
from backend.providers.quota_telemetry import (  # noqa: E402
    parse_openrouter_key_payload,
    parse_rate_limit_headers,
    record_snapshot,
    refresh_provider_quota,
    snapshot_out,
)
from fastapi.testclient import TestClient  # noqa: E402


def _cand(model_id, provider, *, cost=None, caps=None, context=None):
    return {
        "id": model_id, "name": model_id.split("::")[-1],
        "provider_id": provider, "litellm_id": model_id.split("::")[-1],
        "context_window": context,
        "input_price_per_token_usd": (cost / 1500.0) if cost is not None else None,
        "output_price_per_token_usd": (cost / 1500.0) if cost is not None else None,
        "capabilities": caps or {},
    }


CHEAP = _cand("groq::small", "groq", cost=0.0015,
              caps={"tools": True, "reasoning": False})
PRICEY = _cand("openai::big", "openai", cost=0.03,
               caps={"tools": True, "reasoning": True, "vision": True,
                     "documents": True, "citations": True})
LOCAL = _cand("ollama::llama", "ollama", caps={})
UNKNOWN_PRICE = _cand("together::mystery", "together", caps={"tools": True})
CATALOG = [CHEAP, PRICEY, LOCAL, UNKNOWN_PRICE]
STATS = {
    "groq::small": {"avg_duration_ms": 900.0, "runs": 5},
    "openai::big": {"avg_duration_ms": 4000.0, "runs": 5},
}


@pytest.fixture(autouse=True)
def _clean_telemetry():
    quota_telemetry.clear_quota_telemetry()
    auto_routing.clear_combo_state()
    yield
    quota_telemetry.clear_quota_telemetry()
    auto_routing.clear_combo_state()


# --------------------------------------------------------------- auto ranking

def test_auto_cheap_picks_local_then_cheapest_known_unknown_last():
    ranked = rank_auto_candidates(CATALOG, "auto/cheap", stats=STATS)
    assert ranked["ordered"][0] == "ollama::llama"  # local = known $0
    assert ranked["ordered"][1] == "groq::small"
    assert ranked["ordered"][-1] == "together::mystery"  # unknown price last
    assert "Auto · Cheap picked" in ranked["reason"]
    assert "costs nothing" in ranked["reason"]


def test_auto_fast_uses_recorded_latency_only():
    ranked = rank_auto_candidates(CATALOG, "auto/fast", stats=STATS)
    assert ranked["ordered"][:2] == ["groq::small", "openai::big"]
    # No recorded runs -> after known latency, never ahead on a guess.
    assert set(ranked["ordered"][2:]) == {"ollama::llama", "together::mystery"}
    assert "taken about 0.9s on average" in ranked["reason"]  # plain words (Round S-A)


def test_auto_coding_requires_tools_and_reasoning_tier():
    ranked = rank_auto_candidates(CATALOG, "auto/coding", stats=STATS)
    assert ranked["ordered"][0] == "openai::big"
    assert ranked["scores"][0]["capability_matches"] == 2
    assert "can do everything this message needs (using tools, deeper reasoning)" in ranked["reason"]


def test_auto_balanced_and_quota_headroom():
    quota = {
        "groq": {"known": True, "stale": False, "remaining_fraction": 0.02,
                 "reset_at": time.time() + 600, "source": "response_headers"},
        "openai": {"known": True, "stale": False, "remaining_fraction": 0.9,
                   "reset_at": None, "source": "response_headers"},
    }
    ranked = rank_auto_candidates([CHEAP, PRICEY], "auto", stats=STATS, quota=quota)
    assert ranked["ordered"][0] == "openai::big"
    assert "about 90% of its allowance is left" in ranked["reason"]


def test_auto_excludes_cooled_and_reported_empty():
    quota = {"groq": {"known": True, "stale": False,
                      "remaining_fraction": 0.0, "reset_at": None,
                      "source": "response_headers"}}
    ranked = rank_auto_candidates(
        CATALOG, "auto/cheap", stats=STATS, quota=quota,
        cooled_down_providers={"ollama"})
    assert "ollama::llama" not in ranked["ordered"]
    assert "groq::small" not in ranked["ordered"]
    reasons = {e["model"]: e["excluded_reason"] for e in ranked["excluded"]}
    assert "used up its allowance" in reasons["ollama::llama"]
    assert "allowance is used up" in reasons["groq::small"]


def test_auto_thrifty_fail_closed():
    ranked = rank_auto_candidates([CHEAP, PRICEY], "auto/thrifty", stats=STATS)
    assert ranked["refused"] is True and ranked["ordered"] == []
    assert "will not spend money" in ranked["reason"]
    ranked = rank_auto_candidates(CATALOG, "auto/thrifty", stats=STATS)
    assert ranked["ordered"] == ["ollama::llama"]


def test_auto_mode_dial_bias():
    # Fast mode biases even plain auto to recorded latency; heavy
    # mode demands reasoning+tools capability first.
    ranked = rank_auto_candidates(
        [CHEAP, PRICEY], "auto", stats=STATS, prefer_override="latency")
    assert ranked["ordered"][0] == "groq::small"
    ranked = rank_auto_candidates(
        [CHEAP, PRICEY], "auto", stats=STATS,
        extra_needs=["reasoning", "tools"], prefer_override="capability")
    assert ranked["ordered"][0] == "openai::big"


def test_auto_no_candidates_refuses_honestly():
    ranked = rank_auto_candidates([], "auto")
    assert ranked["refused"] is True
    assert "no connected model" in ranked["reason"]


# --------------------------------------------------------------- combo strategies

def _rows():
    base = [
        {"model": "a::1", "provider": "a", "estimated_cost_usd": 0.03,
         "avg_duration_ms": 1000.0, "quota_remaining_fraction": 0.2,
         "quota_remaining": 20, "quota_reset_at": 2000.0,
         "context_window": 8000, "capability_richness": 0.5, "local": False},
        {"model": "b::2", "provider": "b", "estimated_cost_usd": 0.001,
         "avg_duration_ms": 3000.0, "quota_remaining_fraction": 0.9,
         "quota_remaining": 900, "quota_reset_at": 1000.0,
         "context_window": 128000, "capability_richness": 0.5, "local": False},
        {"model": "c::3", "provider": "c", "estimated_cost_usd": None,
         "avg_duration_ms": None, "quota_remaining_fraction": None,
         "quota_remaining": None, "quota_reset_at": None,
         "context_window": None, "capability_richness": 0.0, "local": False},
    ]
    return [dict(row) for row in base]


def test_combo_strategies_order_genuinely():
    assert [r["model"] for r in order_combo_steps(_rows(), "priority")] == \
        ["a::1", "b::2", "c::3"]
    assert order_combo_steps(_rows(), "cost-optimized")[0]["model"] == "b::2"
    assert order_combo_steps(_rows(), "headroom")[0]["model"] == "b::2"
    assert order_combo_steps(_rows(), "quota-weighted")[0]["model"] == "b::2"
    # Soonest reset first (b resets at 1000 < a at 2000; unknown last).
    assert [r["model"] for r in order_combo_steps(_rows(), "reset-aware")] == \
        ["b::2", "a::1", "c::3"]
    assert order_combo_steps(_rows(), "fill-first")[0]["model"] == "b::2"
    # Context fit: smallest sufficient window first.
    assert order_combo_steps(_rows(), "context-optimized",
                             context_need_tokens=4000)[0]["model"] == "a::1"
    assert order_combo_steps(_rows(), "context-optimized",
                             context_need_tokens=64000)[0]["model"] == "b::2"
    with pytest.raises(ValueError):
        order_combo_steps(_rows(), "cache-optimized")  # deleted, not faked


def test_combo_stateful_strategies():
    state: dict = {}
    first = order_combo_steps(_rows(), "round-robin", state=state)[0]["model"]
    second = order_combo_steps(_rows(), "round-robin", state=state)[0]["model"]
    assert (first, second) == ("a::1", "b::2")
    state = {"usage": {"a::1": 5, "b::2": 1, "c::3": 0}}
    assert order_combo_steps(_rows(), "least-used", state=state)[0]["model"] == "c::3"
    state = {"last_good": "b::2"}
    assert order_combo_steps(_rows(), "lkgp", state=state)[0]["model"] == "b::2"
    rng = random.Random(7)
    picked = order_combo_steps(_rows(), "weighted", rng=rng)[0]["model"]
    assert picked in {"a::1", "b::2", "c::3"}
    picked = order_combo_steps(_rows(), "p2c", state={"usage": {}}, rng=rng)[0]
    assert picked["model"] in {"a::1", "b::2", "c::3"}


# --------------------------------------------------------------- quota telemetry

def test_quota_header_parsing_families():
    now = 1_700_000_000.0
    snap = parse_rate_limit_headers({
        "x-ratelimit-limit-requests": "100",
        "x-ratelimit-remaining-requests": "25",
        "x-ratelimit-reset-requests": "6m0s",
        "x-ratelimit-limit-tokens": "10000",
        "x-ratelimit-remaining-tokens": "9000",
        "x-ratelimit-reset-tokens": "7.66s",
    }, now=now)
    assert snap["requests"]["remaining"] == 25
    assert snap["requests"]["reset_at"] == now + 360
    assert snap["tokens"]["reset_at"] == pytest.approx(now + 7.66)

    snap = parse_rate_limit_headers({
        "anthropic-ratelimit-requests-limit": "50",
        "anthropic-ratelimit-requests-remaining": "49",
        "anthropic-ratelimit-requests-reset": "2023-11-14T22:20:00Z",
    }, now=now)
    assert snap["requests"]["remaining"] == 49
    assert snap["requests"]["reset_at"] > now

    snap = parse_rate_limit_headers({
        "ratelimit-limit": "10", "ratelimit-remaining": "3",
        "ratelimit-reset": "120",
    }, now=now)
    assert snap["requests"] == {"limit": 10.0, "remaining": 3.0,
                                "reset_at": now + 120}
    assert parse_rate_limit_headers({"content-type": "application/json"}) is None
    assert parse_rate_limit_headers(None) is None


def test_quota_snapshot_honest_unknown_stale_and_per_account():
    unknown = snapshot_out("alice", "groq")
    assert unknown["known"] is False
    assert unknown["remaining_fraction"] is None
    assert "not reported" in unknown["note"]

    now = time.time()
    record_snapshot("alice", "groq", {
        "requests": {"limit": 100.0, "remaining": 10.0,
                     "reset_at": now + 600},
        "tokens": None,
    }, source="response_headers", now=now)
    out = snapshot_out("alice", "groq", now=now)
    assert out["known"] is True and out["stale"] is False
    assert out["remaining_fraction"] == pytest.approx(0.1)
    # Another account sees nothing of Alice's quota.
    assert snapshot_out("bob", "groq", now=now)["known"] is False
    # After the reset the numbers are labelled stale and routing
    # treats headroom as unknown again.
    stale = snapshot_out("alice", "groq", now=now + 601)
    assert stale["stale"] is True and stale["remaining_fraction"] is None
    assert stale["requests"]["remaining"] == 10.0


def test_quota_openrouter_payload_and_refresh():
    snap = parse_openrouter_key_payload(
        {"data": {"limit": 10.0, "limit_remaining": 2.5, "usage": 7.5,
                  "is_free_tier": False}})
    assert snap["credits"]["remaining"] == 2.5
    assert parse_openrouter_key_payload({"data": {}}) is None

    class _Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"data": {"limit": 10.0, "limit_remaining": 2.5,
                             "usage": 7.5}}

    class _Client:
        async def get(self, url, headers=None):
            assert url.endswith("/auth/key")
            assert headers["Authorization"] == "Bearer fake-key"
            return _Response()

    out = asyncio.run(refresh_provider_quota(
        "alice", "openrouter", "fake-key", client=_Client()))
    assert out["refreshed"] is True
    assert out["credits"]["remaining_fraction"] == pytest.approx(0.25)

    out = asyncio.run(refresh_provider_quota("alice", "groq", "fake-key"))
    assert out["refreshed"] is False
    assert "does not publish" in out["refresh_note"]


def test_quota_headers_captured_from_error_response():
    token = quota_telemetry.set_attempt_context("alice", "groq")
    try:
        request = httpx.Request("POST", "https://provider.invalid/v1/chat")
        response = httpx.Response(429, request=request, headers={
            "x-ratelimit-limit-requests": "100",
            "x-ratelimit-remaining-requests": "0",
            "x-ratelimit-reset-requests": "60s",
        }, json={"error": {"message": "rate limit", "code": "rate_limit"}})
        from backend.response_events import normalize_error

        normalize_error(
            httpx.HTTPStatusError("429", request=request, response=response),
            provider="groq", model="groq::small")
    finally:
        quota_telemetry.reset_attempt_context(token)
    out = snapshot_out("alice", "groq")
    assert out["known"] is True and out["remaining_fraction"] == 0.0


# --------------------------------------------------------------- resolution service

def _patch_catalog(monkeypatch, combos=None, aliases=None):
    async def fake_list_models(db, *, incomplete=None, user_id=None,
                               include_virtual=False):
        from backend.providers.base import ModelInfo
        from backend.response_events import ModelCapabilities

        return [
            ModelInfo(
                id=c["id"], name=c["name"], provider_id=c["provider_id"],
                provider_label=c["provider_id"], litellm_id=c["litellm_id"],
                context_window=c["context_window"],
                input_price_per_token_usd=c["input_price_per_token_usd"],
                output_price_per_token_usd=c["output_price_per_token_usd"],
                capabilities=ModelCapabilities(**c["capabilities"]),
            ) for c in CATALOG
        ]

    monkeypatch.setattr(llm, "list_models", fake_list_models)

    async def fake_combos(db, user_id):
        return combos or []

    monkeypatch.setattr("backend.quota_routing.load_user_combos", fake_combos)

    async def fake_aliases(db, user_id):
        return aliases or {}

    monkeypatch.setattr(auto_routing, "load_user_aliases", fake_aliases)


def test_resolve_auto_alias_combo_and_refusals(monkeypatch):
    combos = [{"name": "draft", "steps": ["openai::big", "groq::small"],
               "strategy": "cost-optimized"}]
    _patch_catalog(monkeypatch, combos=combos,
                   aliases={"fast": "auto/fast", "mine": "combo:draft",
                            "loop": "loop2", "loop2": "loop",
                            "dangling": "nope::missing"})
    run = lambda model, **kw: asyncio.run(resolve_virtual_model(  # noqa: E731
        model, None, user_id="alice", **kw))

    resolved = run("auto/cheap")
    assert resolved["model"] == "ollama::llama"
    assert resolved["kind"] == "auto" and resolved["fallback_models"]

    resolved = run("fast")  # alias -> auto variant
    assert resolved["kind"] == "auto" and "Your shortcut 'fast'" in resolved["reason"]

    resolved = run("mine")  # alias -> combo, strategy orders steps
    assert resolved["kind"] == "combo"
    assert resolved["model"] == "groq::small"  # cheapest step first
    assert resolved["fallback_models"] == ["openai::big"]

    resolved = run("combo:draft")
    assert resolved["combo_name"] == "draft"

    assert run("some-unknown-bare-name") is None  # stays unknown model
    assert run("openai::big") is None  # concrete model untouched
    with pytest.raises(VirtualModelError, match="loops"):
        run("loop")
    with pytest.raises(VirtualModelError, match="no combo called 'ghost'"):
        run("combo:ghost")


def test_parse_aliases_validation():
    aliases = parse_aliases(
        '{"Fast": "auto/fast", "auto": "openai::big", "bad name": "x",'
        ' "ok-name": "combo:draft", "self": "self"}')
    assert aliases == {"fast": "auto/fast", "ok-name": "combo:draft"}
    assert parse_aliases("not json") == {}


def _fresh_chain(monkeypatch):
    from backend.providers import fallback_chain as chain_module
    from backend.providers.fallback_chain import FallbackChain

    chain = FallbackChain()
    chain.configure(["ollama", "groq", "openai", "together"])
    monkeypatch.setattr(chain_module, "get_fallback_chain", lambda: chain)
    return chain


def test_llm_event_path_resolves_auto_and_falls_back(monkeypatch):
    _fresh_chain(monkeypatch)
    _patch_catalog(monkeypatch)
    from backend import providers
    from backend.response_events import ResponseEventBuilder, normalize_error

    attempts = []

    async def fake_stream(model_id, messages, db, temperature, max_tokens,  # noqa: PLR0917 — mirrors provider signature
                          reasoning_effort, message_id, request_id, **kwargs):
        attempts.append(model_id)
        builder = ResponseEventBuilder(
            model_id.split("::")[0], model_id, message_id, request_id)
        yield builder.message_start()
        if len(attempts) == 1:
            request = httpx.Request("POST", "https://provider.invalid/v1")
            response = httpx.Response(429, request=request, json={
                "error": {"message": "rate limit", "code": "rate_limit"}})
            yield builder.error(normalize_error(
                httpx.HTTPStatusError("429", request=request, response=response),
                provider=model_id.split("::")[0], model=model_id))
            return
        for event in builder.text_delta("hello"):
            yield event
        end = builder.text_end()
        if end is not None:
            yield end
        yield builder.message_end()

    monkeypatch.setattr(providers, "stream_response_events", fake_stream)

    async def collect():
        return [event async for event in llm.stream_response_events(
            "auto/cheap", [{"role": "user", "content": "hi"}], None,
            user_id="alice")]

    events = asyncio.run(collect())
    # Tools are allowed on this path, so tool-capable models form
    # the top tier: cheapest of those first, ranked runner-up answers.
    assert attempts == ["groq::small", "openai::big"]
    starts = [e for e in events if e.type == "message_start"]
    assert len(starts) == 1
    routing = starts[0].metadata["routing"]
    assert routing["requested_model"] == "auto/cheap"
    assert routing["model"] == "groq::small"
    assert "Auto · Cheap picked" in routing["reason"]
    assert starts[0].metadata["fallback"]["to_model"] == "openai::big"
    assert any(e.type == "text_delta" and e.content == "hello" for e in events)


def test_llm_thrifty_refusal_is_error_event_no_provider_call(monkeypatch):
    _fresh_chain(monkeypatch)
    _patch_catalog(monkeypatch)
    # Remove the local model from the catalog.
    original = llm.list_models

    async def no_local(db, **kwargs):
        return [m for m in await original(db, **kwargs)
                if m.provider_id != "ollama"]

    monkeypatch.setattr(llm, "list_models", no_local)
    from backend import providers

    async def fake_stream(*args, **kwargs):
        raise AssertionError("provider must not be called")
        yield  # pragma: no cover

    monkeypatch.setattr(providers, "stream_response_events", fake_stream)

    async def collect():
        return [event async for event in llm.stream_response_events(
            "auto/thrifty", [{"role": "user", "content": "hi"}], None,
            user_id="alice")]

    events = asyncio.run(collect())
    errors = [e for e in events if e.type == "error"]
    assert len(errors) == 1
    assert "will not spend money" in errors[0].error.message


# --------------------------------------------------------------- API surface

def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(settings, "DATABASE_URL",
                        "sqlite+aiosqlite:" + "//" + f"/{tmp_path}/test.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(settings, "MASTER_KEY", os.environ["MASTER_KEY"])
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth(client, username):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": "StrongPass123!"})
    assert r.status_code == 201, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_api_auto_preview_quota_and_health(client, monkeypatch):
    headers = _auth(client, "alice")
    _patch_catalog(monkeypatch)

    r = client.post("/api/routing/auto", json={"model_id": "auto/coding"},
                    headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["model"] == "openai::big"
    assert body["kind"] == "auto"
    assert "Auto · Coding picked" in body["reason"]

    r = client.post("/api/routing/auto", json={"model_id": "openai::big"},
                    headers=headers)
    assert r.status_code == 422

    r = client.get("/api/routing/quota", headers=headers)
    assert r.status_code == 200, r.text
    assert "never estimated" in r.json()["note"]
    for row in r.json()["providers"]:
        assert row["known"] is False  # nothing reported yet: honest unknown

    r = client.get("/api/routing/health", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [m["id"] for m in body["auto_models"]] == [
        "auto", "auto/cheap", "auto/fast", "auto/coding", "auto/thrifty"]
    assert "cost-optimized" in body["combo_strategies"]
    assert body["quota"]["groq"]["known"] is False


def test_enhanced_package_is_gone():
    assert not (_ROOT / "mainfiles/backend/providers/enhanced").exists()
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("backend.providers.enhanced.strategies")
