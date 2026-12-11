"""Phase 7 P7-3: budget enforcement + all-modality usage ledger.

Proves behaviour, not config:
- worst-case pre-flight refuses BEFORE the provider call when spent +
  estimate would cross a hard cap (stub provider never invoked);
- soft caps warn and allow; "ask" refuses with confirmation_required
  and a confirmed resend proceeds; "refuse" cannot be overridden;
- unknown-price policy (allow/ask/refuse) with honest unknown cost;
- per-provider caps; owner scoping (another account's spend/policy
  never counts);
- ledger analytics across modalities: p95 latency, cache savings
  upper bound, estimate-vs-actual, unknown-cost counts, CSV export;
- a real chat stream records a ledger entry without analytics opt-in.

No live providers, no network, no credentials.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock

os.environ["TEST_MODE"] = "1"

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.budgets import (  # noqa: E402
    preflight,
    record_usage,
    save_policy,
    usage_analytics,
    validate_policy,
    worst_case_estimate,
)
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PRICES = (0.000001, 0.000002)  # $1 / $2 per 1M tokens


def _estimate(cost_tokens=(1000, 1000)):
    return worst_case_estimate(
        prompt_chars=cost_tokens[0] * 4, max_tokens=cost_tokens[1],
        prices=PRICES)


async def _maker(tmp_path):
    import backend.budgets  # noqa: F401 — register tables
    import backend.models  # noqa: F401

    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path}/p73.db"
    reset_engine_for_testing()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    from sqlalchemy.ext.asyncio import async_sessionmaker

    return async_sessionmaker(engine, expire_on_commit=False)


async def _user(db, username):
    from backend.models import User

    user = User(username=username, password_salt="s", password_hash="h")
    db.add(user)
    await db.flush()
    return user.id


# --------------------------------------------------------------- pure

def test_validate_policy_rejects_bad_shapes():
    with pytest.raises(ValueError):
        validate_policy({"daily_soft_usd": 5, "daily_hard_usd": 1})
    with pytest.raises(ValueError):
        validate_policy({"on_hard_cap": "shrug"})
    with pytest.raises(ValueError):
        validate_policy({"unknown_price": "guess"})
    with pytest.raises(ValueError):
        validate_policy({"daily_hard_usd": -1})
    with pytest.raises(ValueError):
        validate_policy({"surprise": 1})
    with pytest.raises(ValueError):
        validate_policy({"per_provider": {"openai": {"weekly": 1}}})
    policy = validate_policy({"daily_hard_usd": 0})
    assert policy["daily_hard_usd"] is None  # 0 = no cap


def test_worst_case_unknown_price_stays_unknown():
    est = worst_case_estimate(prompt_chars=400, max_tokens=None, prices=None)
    assert est["estimated_cost_usd"] is None
    assert est["cost_known"] is False
    assert est["estimated_output_tokens"] == 4096
    est = _estimate()
    assert est["estimated_cost_usd"] == pytest.approx(0.003)


# --------------------------------------------------------------- preflight

@pytest.mark.asyncio
async def test_preflight_hard_soft_ask_and_owner_scope(tmp_path):
    maker = await _maker(tmp_path)
    async with maker() as db:
        uid = await _user(db, "p73_a")
        other = await _user(db, "p73_b")
        await db.commit()

        # No policy: allowed, no warnings.
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::m", estimate=_estimate())
        assert verdict["allowed"] and not verdict["warnings"]

        # Another account's spend never counts against this one.
        await save_policy(db, uid, {"daily_hard_usd": 0.01})
        await record_usage(db, other, modality="chat", provider="openai",
                           estimated_cost_usd=100.0)
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::m", estimate=_estimate())
        assert verdict["allowed"]

        # Worst case alone crossing the hard cap refuses before spend.
        verdict = await preflight(
            db, uid, provider="openai", model="openai::m",
            estimate=_estimate((100_000, 100_000)))
        assert not verdict["allowed"]
        assert verdict["refusal"]["kind"] == "hard_cap"
        assert verdict["refusal"]["confirmation_required"] is False
        # Confirming cannot override a "refuse" policy.
        verdict = await preflight(
            db, uid, provider="openai", model="openai::m",
            estimate=_estimate((100_000, 100_000)), confirmed=True)
        assert not verdict["allowed"]

        # Soft cap warns and allows.
        await save_policy(db, uid, {"daily_soft_usd": 0.001,
                                    "daily_hard_usd": 10})
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::m", estimate=_estimate())
        assert verdict["allowed"]
        assert any("Soft" in w for w in verdict["warnings"])

        # Ask policy: confirmation_required, confirmed proceeds.
        await save_policy(db, uid, {"daily_hard_usd": 0.001,
                                    "on_hard_cap": "ask"})
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::m", estimate=_estimate())
        assert not verdict["allowed"]
        assert verdict["refusal"]["confirmation_required"] is True
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::m", estimate=_estimate(),
                                  confirmed=True)
        assert verdict["allowed"]
        assert any("Confirmed" in w for w in verdict["warnings"])

        # Spent already at cap refuses even a zero-cost estimate;
        # refused entries themselves never count as spend.
        await save_policy(db, uid, {"daily_hard_usd": 0.005})
        await record_usage(db, uid, modality="chat", provider="openai",
                           status="refused", estimated_cost_usd=50.0)
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::m",
                                  estimate=worst_case_estimate(
                                      prompt_chars=4, max_tokens=1,
                                      prices=(0.0, 0.0)))
        assert verdict["allowed"]  # refused row is not spend
        await record_usage(db, uid, modality="chat", provider="openai",
                           estimated_cost_usd=0.005)
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::m",
                                  estimate=worst_case_estimate(
                                      prompt_chars=4, max_tokens=1,
                                      prices=(0.0, 0.0)))
        assert not verdict["allowed"]


@pytest.mark.asyncio
async def test_preflight_unknown_price_and_per_provider(tmp_path):
    maker = await _maker(tmp_path)
    unknown_est = worst_case_estimate(prompt_chars=400, max_tokens=100,
                                      prices=None)
    async with maker() as db:
        uid = await _user(db, "p73_c")
        await db.commit()
        await save_policy(db, uid, {"daily_hard_usd": 1,
                                    "unknown_price": "allow"})
        verdict = await preflight(db, uid, provider="x", model="x::m",
                                  estimate=unknown_est)
        assert verdict["allowed"]
        assert any("unknown" in w for w in verdict["warnings"])

        await save_policy(db, uid, {"daily_hard_usd": 1,
                                    "unknown_price": "refuse"})
        verdict = await preflight(db, uid, provider="x", model="x::m",
                                  estimate=unknown_est)
        assert not verdict["allowed"]
        assert verdict["refusal"]["kind"] == "unknown_price"

        await save_policy(db, uid, {"daily_hard_usd": 1,
                                    "unknown_price": "ask"})
        verdict = await preflight(db, uid, provider="x", model="x::m",
                                  estimate=unknown_est, confirmed=True)
        assert verdict["allowed"]

        # Per-provider cap binds only that provider.
        await save_policy(db, uid, {
            "per_provider": {"openai": {"daily_hard_usd": 0.001}}})
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::m", estimate=_estimate())
        assert not verdict["allowed"]
        assert "provider openai" in verdict["refusal"]["cap_label"]
        verdict = await preflight(db, uid, provider="groq",
                                  model="groq::m", estimate=_estimate())
        assert verdict["allowed"]

        # Per-model cap binds only that model.
        await save_policy(db, uid, {
            "per_model": {"openai::big": {"monthly_hard_usd": 0.001}}})
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::big", estimate=_estimate())
        assert not verdict["allowed"]
        verdict = await preflight(db, uid, provider="openai",
                                  model="openai::small", estimate=_estimate())
        assert verdict["allowed"]


@pytest.mark.asyncio
async def test_usage_analytics_modalities_percentiles_cache(tmp_path):
    maker = await _maker(tmp_path)
    async with maker() as db:
        uid = await _user(db, "p73_d")
        other = await _user(db, "p73_e")
        await db.commit()
        for i in range(20):
            await record_usage(
                db, uid, modality="chat", provider="openai",
                model="openai::m", input_tokens=100, output_tokens=50,
                cached_input_tokens=40, estimated_cost_usd=0.001,
                worst_case_cost_usd=0.01,
                input_price_per_token_usd=0.000001,
                latency_ms=float((i + 1) * 10))
        await record_usage(db, uid, modality="image", provider="openrouter",
                           estimated_cost_usd=None, latency_ms=500)
        await record_usage(db, uid, modality="voice_tts", provider="voice",
                           estimated_cost_usd=None)
        await record_usage(db, uid, modality="embedding", provider="local",
                           estimated_cost_usd=0.0)
        await record_usage(db, uid, modality="agent", provider="openai",
                           status="error", estimated_cost_usd=0.002,
                           error_category="timeout")
        await record_usage(db, uid, modality="chat", status="refused",
                           error_category="budget_cap")
        await record_usage(db, other, modality="chat",
                           estimated_cost_usd=999.0)

        data = await usage_analytics(db, uid, days=30)
        totals = data["totals"]
        assert totals["calls"] == 25
        assert totals["unknown_cost_calls"] == 2
        assert totals["refused"] == 1
        assert totals["cost_usd"] == pytest.approx(0.022)
        modalities = {r["modality"] for r in data["by_modality"]}
        assert modalities == {"chat", "image", "voice_tts", "embedding",
                              "agent"}
        assert data["latency_ms"]["p50"] == 110  # 21 samples incl. image
        assert data["latency_ms"]["p95"] == 200
        assert data["cache"]["cached_input_tokens"] == 800
        assert data["cache"]["savings_upper_bound_usd"] == pytest.approx(
            800 * 0.000001)
        assert data["estimate_vs_actual"][
            "worst_case_minus_actual_usd"] == pytest.approx(20 * 0.009)
        assert data["error_rate"] == pytest.approx(1 / 25)


# --------------------------------------------------------------- API + chat

def _client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/api.db")
    reset_engine_for_testing()
    from backend.ratelimit_redis import reset_rate_limit_store_for_testing

    reset_rate_limit_store_for_testing()

    async def _create_all():
        import backend.budgets  # noqa: F401

        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p73_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_budget_api_crud_usage_csv_and_isolation(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.get("/api/budgets", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["has_caps"] is False

    r = client.put("/api/budgets", headers=headers, json={
        "daily_soft_usd": 0.01, "daily_hard_usd": 0.05,
        "on_hard_cap": "ask", "unknown_price": "ask",
        "per_provider": {"openai": {"daily_hard_usd": 0.5}},
    })
    assert r.status_code == 200, r.text
    assert r.json()["policy"]["daily_hard_usd"] == 0.05
    assert r.json()["spend"]["daily"]["spent_usd"] == 0

    r = client.put("/api/budgets", headers=headers, json={
        "daily_soft_usd": 5, "daily_hard_usd": 1})
    assert r.status_code == 422

    # Preflight dry-run: known-price model, huge ceiling crosses cap.
    r = client.post("/api/budgets/preflight", headers=headers, json={
        "model": "openai::gpt-4o-mini", "prompt_chars": 4000,
        "max_tokens": 128000})
    assert r.status_code == 200, r.text
    assert r.json()["allowed"] is False
    assert r.json()["refusal"]["confirmation_required"] is True
    assert r.json()["estimate"]["cost_known"] is True

    r = client.get("/api/budgets/usage?days=30", headers=headers)
    assert r.status_code == 200
    assert r.json()["totals"]["calls"] == 0  # preflight records nothing

    r = client.get("/api/budgets/usage.csv", headers=headers)
    assert r.status_code == 200
    assert r.text.startswith("created_at,modality")

    # Second account sees none of it. (Registration is single-account,
    # so the second row is inserted directly and signed in.)
    async def _second_user():
        import secrets

        from backend.auth import _hash_password
        from backend.models import User
        from sqlalchemy.ext.asyncio import async_sessionmaker

        maker = async_sessionmaker(get_engine(), expire_on_commit=False)
        async with maker() as db:
            salt = secrets.token_hex(16)
            db.add(User(username="p73_other", password_salt=salt,
                        password_hash=_hash_password(
                            "StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_second_user())
    other = _auth(client, "p73_other")
    r = client.get("/api/budgets", headers=other)
    assert r.json()["has_caps"] is False


def _stub_chat(monkeypatch, calls):
    from backend import llm
    from backend import providers as providers_pkg
    from backend.api_routes import chat_stream_routes as csr
    from backend.providers.base import ModelInfo
    from backend.response_events import ResponseEventBuilder, UsageInfo

    async def _stream(model_id, messages, db, *args, **kwargs):
        calls.append(model_id)
        builder = ResponseEventBuilder("openai", model_id, "m1", "r1")
        yield builder.message_start()
        for event in builder.text_delta("budget reply"):
            yield event
        yield builder.text_end()
        yield builder.usage(UsageInfo(
            input_tokens=100, output_tokens=50, cached_input_tokens=40))
        yield builder.message_end()

    monkeypatch.setattr(providers_pkg, "stream_response_events", _stream)
    monkeypatch.setattr(llm, "list_models", AsyncMock(return_value=[]))
    monkeypatch.setattr(csr, "get_catalog_model", lambda model_id: ModelInfo(
        id=model_id, name="gpt-4o-mini", provider_id="openai",
        provider_label="OpenAI", litellm_id="gpt-4o-mini",
        context_window=128000,
        input_price_per_token_usd=0.000001,
        output_price_per_token_usd=0.000002))


def test_chat_refused_before_provider_and_ledger_records(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    calls: list[str] = []
    _stub_chat(monkeypatch, calls)

    # Hard cap below the worst case (4096 output tokens * $2/1M).
    r = client.put("/api/budgets", headers=headers, json={
        "daily_hard_usd": 0.001, "on_hard_cap": "refuse"})
    assert r.status_code == 200
    resp = client.post("/api/chat/stream", headers=headers, json={
        "model": "openai::gpt-4o-mini",
        "messages": [{"role": "user", "content": "Hello budget"}],
    })
    assert resp.status_code == 200, resp.text
    assert "budget_refusal" in resp.text
    assert "Budget cap reached" in resp.text
    assert calls == []  # provider never invoked

    usage = client.get("/api/budgets/usage", headers=headers).json()
    assert usage["totals"]["refused"] == 1
    assert usage["totals"]["cost_usd"] is None

    # Raise the cap: the send proceeds and lands in the ledger even
    # though analytics opt-in was never granted.
    client.put("/api/budgets", headers=headers, json={
        "daily_soft_usd": 0.0000001, "daily_hard_usd": 100})
    resp = client.post("/api/chat/stream", headers=headers, json={
        "model": "openai::gpt-4o-mini",
        "messages": [{"role": "user", "content": "Hello again"}],
    })
    assert resp.status_code == 200, resp.text
    assert "budget reply" in resp.text
    assert "budget_warning" in resp.text  # soft cap warning surfaced
    assert calls == ["openai::gpt-4o-mini"]

    usage = client.get("/api/budgets/usage", headers=headers).json()
    assert usage["totals"]["calls"] == 2, usage
    chat_rows = [r for r in usage["by_modality"]
                 if r["modality"] == "chat"]
    assert chat_rows[0]["input_tokens"] == 100
    assert chat_rows[0]["cached_input_tokens"] == 40
    # Priced from the real catalog entry for gpt-4o-mini
    # ($0.15/$0.60 per 1M tokens), not the stub's prices.
    assert chat_rows[0]["cost_usd"] == pytest.approx(
        100 * 0.00000015 + 50 * 0.0000006)


def test_chat_ask_policy_confirmed_resend_proceeds(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    calls: list[str] = []
    _stub_chat(monkeypatch, calls)
    client.put("/api/budgets", headers=headers, json={
        "daily_hard_usd": 0.001, "on_hard_cap": "ask"})

    resp = client.post("/api/chat/stream", headers=headers, json={
        "model": "openai::gpt-4o-mini",
        "messages": [{"role": "user", "content": "Ask first"}],
    })
    assert "budget_refusal" in resp.text
    assert "confirmation needed" in resp.text
    assert calls == []

    resp = client.post("/api/chat/stream", headers=headers, json={
        "model": "openai::gpt-4o-mini", "budget_confirmed": True,
        "messages": [{"role": "user", "content": "Ask first"}],
    })
    assert "budget reply" in resp.text
    assert calls == ["openai::gpt-4o-mini"]


def test_stream_completion_agent_modality_and_refusal(tmp_path, monkeypatch):
    """The non-chat send path (agents) is gated + recorded too."""
    from backend import llm
    from backend import providers as providers_pkg
    from backend.budgets import BudgetExceededError
    from backend.providers.base import ProviderStreamChunk
    from backend.response_events import UsageInfo

    client = _client(tmp_path, monkeypatch)
    headers = _auth(client)
    # Resolve the user id through the API spend endpoint shape: use a
    # direct DB read on the same engine.
    async def _uid():
        from backend.models import User
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import async_sessionmaker

        maker = async_sessionmaker(get_engine(), expire_on_commit=False)
        async with maker() as db:
            return await db.scalar(
                select(User.id).where(User.username == "p73_user"))

    uid = asyncio.run(_uid())
    client.put("/api/budgets", headers=headers, json={
        "daily_hard_usd": 0.001, "on_hard_cap": "refuse"})

    calls = []

    async def _stream(model_id, messages, db, *args, **kwargs):
        calls.append(model_id)
        yield ProviderStreamChunk(
            text="agent reply",
            usage=UsageInfo(input_tokens=10, output_tokens=5))

    monkeypatch.setattr(providers_pkg, "stream_completion", _stream)

    async def _run(confirmed=False):
        from sqlalchemy.ext.asyncio import async_sessionmaker

        maker = async_sessionmaker(get_engine(), expire_on_commit=False)
        async with maker() as db:
            chunks = []
            async for chunk in llm.stream_completion(
                    "openai::gpt-4o-mini",
                    [{"role": "user", "content": "agent task"}],
                    db, user_id=uid, budget_confirmed=confirmed):
                chunks.append(chunk)
            return chunks

    with pytest.raises(BudgetExceededError):
        asyncio.run(_run())
    assert calls == []

    client.put("/api/budgets", headers=headers, json={
        "daily_hard_usd": 100})
    chunks = asyncio.run(_run())
    assert chunks and chunks[0].text == "agent reply"
    usage = client.get("/api/budgets/usage", headers=headers).json()
    agent_rows = [r for r in usage["by_modality"]
                  if r["modality"] == "agent"]
    assert agent_rows and agent_rows[0]["calls"] == 2  # refused + ok
    assert agent_rows[0]["refused"] == 1
