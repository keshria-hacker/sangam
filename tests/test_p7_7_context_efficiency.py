"""Phase 7 P7-7 — lossless compression + exact cache + affinity + relay.

Proves behaviour, not just config:

- every compression transform (dedup, tabular JSON, command-aware
  truncation, repeated lines) is byte-exactly reversible, with
  measured char/estimated-token savings; system + final user messages
  are never touched;
- the exact-match cache is owner/model/params keyed, TTL-bounded,
  invalidatable, deterministic-only, and never stores/replays a
  tool-using reply;
- prompt-cache keys are stable per prefix and only offered to
  providers with explicit support; affinity reorders fallbacks;
- context relay injects an extractive handoff only on a long-history
  fallback switch;
- the live llm paths compress, cache-hit with zero provider calls,
  and relay on fallback; the API serves stats/raw/invalidate/preview
  owner-scoped.

No live providers, no network, fake keys only.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

import httpx  # noqa: E402
import pytest  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.context_efficiency_routes  # noqa: E402,F401
from backend import context_efficiency as ce  # noqa: E402
from backend import llm  # noqa: E402
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402


@pytest.fixture(autouse=True)
def _clean():
    ce.reset_all_for_testing()
    yield
    ce.reset_all_for_testing()


def _tool_log(lines=300):
    body = [f"test_case_{i} PASSED in 0.0{i % 10}s" for i in range(lines)]
    body[150] = "ERROR: assertion failed in test_case_150"
    return "\n".join(body)


def _big_block(seed="alpha"):
    return (f"Block {seed}: " + " ".join(f"word{i}" for i in range(120)))


# --------------------------------------------------------------- compression

def test_command_truncation_lossless_with_measured_savings():
    original = [
        {"role": "tool", "content": _tool_log()},
        {"role": "user", "content": "what failed?"},
    ]
    compressed, report = ce.compress_messages(original, "alice")
    assert report["applied"] and report["transforms"]["command_truncation"] == 1
    assert report["saved_chars"] > 3000
    assert report["saved_est_tokens"] == report["saved_chars"] // 4 or \
        abs(report["saved_est_tokens"] - report["saved_chars"] / 4) <= 1
    assert "ERROR: assertion failed" in compressed[0]["content"]
    assert "[sangam:raw id=" in compressed[0]["content"]
    assert ce.fidelity_check(original, compressed, "alice")
    # Raw retrieve is owner-scoped.
    raw_id = report["raw_ids"][0]
    assert ce.raw_store.get("alice", raw_id)["text"] == _tool_log()
    assert ce.raw_store.get("bob", raw_id) is None


def test_tabular_json_types_and_bytes_exact():
    rows = [{"id": i, "name": f"item-{i}", "ok": i % 2 == 0,
             "score": i / 3, "note": None if i % 5 else "x\ty"}
            for i in range(60)]
    content = json.dumps(rows, indent=2)
    original = [{"role": "tool", "content": content},
                {"role": "user", "content": "summarize"}]
    compressed, report = ce.compress_messages(original, "alice")
    assert report["transforms"]["tabular_json"] == 1
    assert report["saved_chars"] > 0
    assert ce.tabular_decode(compressed[0]["content"]) == rows  # types exact
    assert ce.fidelity_check(original, compressed, "alice")  # bytes exact


def test_dedup_repeated_blocks_and_repeated_lines():
    block = _big_block()
    original = [
        {"role": "assistant", "content": block + "\n\n" + _big_block("beta")},
        {"role": "tool", "content": block + "\n\n" + _big_block("gamma")},
        {"role": "user", "content": "continue"},
    ]
    compressed, report = ce.compress_messages(original, "alice")
    assert report["transforms"]["dedup"] == 1
    assert "[sangam:dedup ref=" in compressed[1]["content"]
    assert ce.fidelity_check(original, compressed, "alice")

    repeated = "\n".join(["downloading chunk ..."] * 200 + ["done"] * 3)
    original2 = [{"role": "tool", "content": repeated},
                 {"role": "user", "content": "ok?"}]
    compressed2, report2 = ce.compress_messages(original2, "alice")
    assert report2["saved_chars"] > 0
    assert ce.fidelity_check(original2, compressed2, "alice")


def test_compression_never_touches_system_final_user_or_marked():
    big = _tool_log()
    original = [
        {"role": "system", "content": big},
        {"role": "user", "content": big},
    ]
    compressed, report = ce.compress_messages(original, "alice")
    assert compressed == original and not report["applied"]
    marked = [{"role": "tool", "content": big + "\n[sangam:raw id=abc]"},
              {"role": "user", "content": "go"}]
    compressed2, _ = ce.compress_messages(marked, "alice")
    assert compressed2 == marked  # ambiguity guard


def test_config_defaults_safe():
    config = ce.EfficiencyConfig.from_settings({})
    assert config.compression is False and config.response_cache is False
    assert config.prompt_cache_affinity is True and config.context_relay is True
    on = ce.EfficiencyConfig.from_settings(
        {"contextCompression": True, "responseCache": True,
         "responseCacheTtlMinutes": 5, "contextRelay": False})
    assert on.compression and on.response_cache
    assert on.cache_ttl_seconds == 300 and on.context_relay is False


# --------------------------------------------------------------------- cache

def test_cache_keying_ttl_invalidation_owner_scope():
    messages = [{"role": "user", "content": "hi"}]
    key = ce.cache_key("alice", "openai::m", messages, {"temperature": 0})
    assert key != ce.cache_key("bob", "openai::m", messages, {"temperature": 0})
    assert key != ce.cache_key("alice", "openai::other", messages, {"temperature": 0})
    assert key != ce.cache_key("alice", "openai::m", messages, {"temperature": 0.5})
    ce.response_cache.put("alice", key, "openai::m",
                          {"text": "hello", "est_tokens": 10}, 60, now=1000.0)
    assert ce.response_cache.get("alice", key, now=1030.0)["payload"]["text"] == "hello"
    assert ce.response_cache.get("bob", key, now=1030.0) is None
    assert ce.response_cache.get("alice", key, now=2000.0) is None  # TTL
    ce.response_cache.put("alice", key, "openai::m", {"text": "x"}, 60)
    assert ce.response_cache.invalidate("alice", "openai::other") == 0
    assert ce.response_cache.invalidate("alice") == 1
    stats = ce.response_cache.stats("alice")
    assert stats["hits"] == 1 and stats["entries"] == 0


def test_cache_eligibility_never_tools_media_or_sampled():
    assert ce.cache_eligible(temperature=0)
    assert ce.cache_eligible(temperature=None)
    assert not ce.cache_eligible(temperature=0.7)
    assert not ce.cache_eligible(temperature=0, tools=[{"type": "function"}])
    assert not ce.cache_eligible(temperature=0, reply_media="image")
    assert ce.event_payload_cacheable(
        ["message_start", "text_delta", "usage", "message_end"])
    assert not ce.event_payload_cacheable(
        ["message_start", "tool_start", "tool_result", "message_end"])
    assert not ce.event_payload_cacheable(["error"])


# ------------------------------------------------------- affinity and relay

def test_prompt_cache_key_stable_and_provider_scoped():
    messages = [{"role": "system", "content": "You are Sangam. " * 80},
                {"role": "user", "content": "hi"}]
    key1 = ce.prompt_cache_key("alice", "openai::m", messages)
    assert key1 and key1 == ce.prompt_cache_key("alice", "openai::m", messages)
    assert key1 != ce.prompt_cache_key("bob", "openai::m", messages)
    assert ce.prompt_cache_key("alice", "openai::m",
                               [{"role": "system", "content": "short"}]) is None
    assert ce.prompt_cache_kwargs("openai", "alice", "openai::m", messages, True)
    assert ce.prompt_cache_kwargs("anthropic", "alice", "anthropic::m",
                                  messages, True)["prompt_cache_system"] is True
    assert ce.prompt_cache_kwargs("groq", "alice", "groq::m", messages, True) == {}
    assert ce.prompt_cache_kwargs("openai", "alice", "openai::m", messages, False) == {}

    ce.record_affinity("alice", messages, "openai::warm", "openai")
    assert ce.order_by_affinity(
        ["groq::a", "openai::warm", "openai::b"], "alice", messages)[0] == "openai::warm"
    assert ce.order_by_affinity(["groq::a"], "bob", messages) == ["groq::a"]


def test_relay_summary_only_long_history():
    short = [{"role": "user", "content": "hi"},
             {"role": "assistant", "content": "hello"}]
    assert ce.relay_summary(short, "a::m", "b::m") is None
    long_history = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "Build the report about quarterly sales."},
        {"role": "assistant", "content": "Working on it. " * 200},
        {"role": "tool", "content": "ERROR: file not found"},
        {"role": "user", "content": "Use the other file instead. " * 100},
    ]
    summary = ce.relay_summary(long_history, "groq::a", "openai::b")
    assert summary and "Context relay" in summary
    assert "quarterly sales" in summary and "file not found" in summary
    injected = ce.inject_relay(long_history, summary)
    assert injected[1] == {"role": "system", "content": summary}
    assert injected[0]["content"] == "sys"  # prefix order preserved


# ------------------------------------------------------------------ llm path

class _FakeDb:
    def __init__(self, settings_dict):
        self._pref = SimpleNamespace(settings_json=json.dumps(settings_dict))

    async def get(self, _model, _user_id):
        return self._pref


def _fresh_chain(monkeypatch):
    from backend.providers import fallback_chain as chain_module
    from backend.providers.fallback_chain import FallbackChain

    chain = FallbackChain()
    chain.configure(["ollama", "groq", "openai", "together"])
    monkeypatch.setattr(chain_module, "get_fallback_chain", lambda: chain)
    return chain


def _patch_llm_infra(monkeypatch):
    async def fake_gate(db, user_id, model_id, messages, max_tokens,  # noqa: PLR0917 — mirrors provider signature
                        confirmed, modality):
        return {"warnings": [], "started": 0.0, "model": model_id,
                "provider": None, "prices": None, "estimate": {},
                "modality": modality}

    async def fake_record(*args, **kwargs):  # noqa: PLR0917 — mirrors provider signature
        return None

    async def fake_selection(db, user_id, provider_id, model_id):  # noqa: PLR0917 — mirrors provider signature
        return None

    monkeypatch.setattr(llm, "_budget_gate", fake_gate)
    monkeypatch.setattr(llm, "_budget_record", fake_record)
    monkeypatch.setattr(llm, "_select_attempt_connection", fake_selection)


def test_llm_stream_completion_compresses_and_caches(monkeypatch):
    _fresh_chain(monkeypatch)
    _patch_llm_infra(monkeypatch)
    from backend import providers

    calls = []

    async def fake_stream(  # noqa: PLR0917 — mirrors provider signature
        model_id, messages, db, temperature, max_tokens,
                          reasoning_effort, **kwargs):
        calls.append((model_id, messages, kwargs))
        yield "the answer"

    monkeypatch.setattr(providers, "stream_completion", fake_stream)
    db = _FakeDb({"contextCompression": True, "responseCache": True})
    messages = [
        {"role": "system", "content": "You are Sangam. " * 80},
        {"role": "tool", "content": _tool_log()},
        {"role": "user", "content": "what failed?"},
    ]

    async def run(**kwargs):
        return [c async for c in llm.stream_completion(
            "openai::m", messages, db, temperature=0, user_id="alice",
            routing_rules=False, **kwargs)]

    assert asyncio.run(run()) == ["the answer"]
    sent = calls[0][1]
    assert "[sangam:raw id=" in sent[1]["content"]  # compressed for model
    assert calls[0][2].get("prompt_cache_key", "").startswith("sangam-")
    # Second identical request: cache hit, zero provider calls.
    assert asyncio.run(run()) == ["the answer"]
    assert len(calls) == 1
    # Bypass forces a fresh call; sampled requests never cache.
    assert asyncio.run(run(cache_bypass=True)) == ["the answer"]
    assert len(calls) == 2

    async def run_sampled():
        return [c async for c in llm.stream_completion(
            "openai::m", messages, db, temperature=0.7, user_id="alice",
            routing_rules=False)]

    asyncio.run(run_sampled())
    asyncio.run(run_sampled())
    assert len(calls) == 4  # both sampled calls reached the provider


def test_llm_events_cache_replay_and_tool_reply_never_cached(monkeypatch):
    _fresh_chain(monkeypatch)
    _patch_llm_infra(monkeypatch)
    from backend import providers
    from backend.response_events import ResponseEventBuilder

    calls = []

    async def fake_events(model_id, messages, db, temperature, max_tokens,  # noqa: PLR0917 — mirrors provider signature
                          reasoning_effort, message_id, request_id, **kwargs):
        calls.append(model_id)
        builder = ResponseEventBuilder("openai", model_id, message_id, request_id)
        yield builder.message_start()
        if kwargs.get("tool_names"):
            yield builder.event("tool_result", content="side effect",
                                metadata={"name": "write_file"})
        for event in builder.text_delta("hello"):
            yield event
        end = builder.text_end()
        if end is not None:
            yield end
        yield builder.message_end()

    monkeypatch.setattr(providers, "stream_response_events", fake_events)
    db = _FakeDb({"responseCache": True})
    messages = [{"role": "user", "content": "hi"}]

    async def run(**kwargs):
        return [e async for e in llm.stream_response_events(
            "openai::m", messages, db, temperature=0, user_id="alice", **kwargs)]

    first = asyncio.run(run())
    second = asyncio.run(run())
    assert len(calls) == 1  # replayed
    assert second[0].metadata.get("cache_hit") is True
    assert any(e.type == "text_delta" and e.content == "hello" for e in second)
    assert [e.type for e in first] == [e.type for e in second]

    # A reply that used tools is never stored: both calls hit provider.
    asyncio.run(run(tool_names=["write_file"]))
    asyncio.run(run(tool_names=["write_file"]))
    assert len(calls) == 3


def test_llm_events_relay_injected_on_fallback(monkeypatch):
    _fresh_chain(monkeypatch)
    _patch_llm_infra(monkeypatch)
    from backend import providers
    from backend.response_events import ResponseEventBuilder, normalize_error

    seen = []

    async def fake_events(model_id, messages, db, temperature, max_tokens,  # noqa: PLR0917 — mirrors provider signature
                          reasoning_effort, message_id, request_id, **kwargs):
        seen.append((model_id, messages))
        builder = ResponseEventBuilder(
            model_id.split("::")[0], model_id, message_id, request_id)
        yield builder.message_start()
        if len(seen) == 1:
            request = httpx.Request("POST", "https://provider.invalid/v1")
            response = httpx.Response(429, request=request, json={
                "error": {"message": "rate limit", "code": "rate_limit"}})
            yield builder.error(normalize_error(
                httpx.HTTPStatusError("429", request=request, response=response),
                provider="groq", model=model_id))
            return
        for event in builder.text_delta("continued"):
            yield event
        end = builder.text_end()
        if end is not None:
            yield end
        yield builder.message_end()

    monkeypatch.setattr(providers, "stream_response_events", fake_events)

    async def fake_next(chain, db, user_id, requested, tried, *, holder):  # noqa: PLR0917 — mirrors provider signature
        return "openai::b" if "openai::b" not in tried else None

    monkeypatch.setattr(llm, "_next_fallback_model", fake_next)
    history = [
        {"role": "user", "content": "Build the quarterly sales report."},
        {"role": "assistant", "content": "Drafting. " * 400},
        {"role": "user", "content": "Now add the regional breakdown."},
    ]

    async def run():
        return [e async for e in llm.stream_response_events(
            "groq::a", history, None, temperature=0.7, user_id="alice")]

    events = asyncio.run(run())
    assert seen[1][0] == "openai::b"
    relay = [m for m in seen[1][1]
             if m.get("role") == "system" and "Context relay" in m["content"]]
    assert len(relay) == 1 and "quarterly sales" in relay[0]["content"]
    start = next(e for e in events if e.type == "message_start")
    assert start.metadata["fallback"]["context_relay"] is True


# ----------------------------------------------------------------------- API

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
    from fastapi.testclient import TestClient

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


def _second_auth(client):
    """Second account seeded directly (single-user register 403s)."""
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="bob", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed())
    r = client.post("/api/auth/login",
                    json={"username": "bob", "password": "StrongPass123!"})
    assert r.status_code == 200, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_api_stats_preview_raw_invalidate_owner_scoped(client):
    alice = _auth(client, "alice")

    r = client.get("/api/context-efficiency/stats", headers=alice)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["config"]["compression"] is False  # opt-in default
    assert body["config"]["prompt_cache_affinity"] is True

    r = client.post("/api/context-efficiency/preview",
                    json={"text": _tool_log(), "role": "tool"}, headers=alice)
    assert r.status_code == 200, r.text
    preview = r.json()
    assert preview["applied"] and preview["fidelity_exact"] is True
    assert preview["saved_chars"] > 3000
    raw_id = preview["raw_ids"][0]

    r = client.get(f"/api/context-efficiency/raw/{raw_id}", headers=alice)
    assert r.status_code == 200 and r.json()["text"] == _tool_log()
    r = client.post("/api/context-efficiency/cache/invalidate",
                    json={}, headers=alice)
    assert r.status_code == 200 and r.json()["removed"] == 0

    bob = _second_auth(client)  # last: login rotates the CSRF cookie
    r = client.get(f"/api/context-efficiency/raw/{raw_id}", headers=bob)
    assert r.status_code == 404  # another account: indistinguishable
