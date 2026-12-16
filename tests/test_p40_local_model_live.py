"""P40-LOCAL-MODEL — live tiny-model defects (2026-12-17).

Found by running Sangam A-to-Z against a real local model
(qwen2.5:0.5b Q4_K_M served by Ollama), not stubs:

1. Agent/automation runs on a local model failed with "No API key
   configured for provider 'ollama'" — the agent provider adapter
   demanded a key from a no-auth local provider, while plain chat
   worked. A no-money user with only a local model could chat but
   never run an agent or an AI automation.
2. The automation run-now endpoint re-raised a recorded run failure,
   turning its plain reason into a generic 500 "Internal server
   error" toast.
3. The provider registry hardcoded Ollama at localhost:11434,
   ignoring the configured OLLAMA_BASE_URL.
"""
from __future__ import annotations

import os
import pathlib
import sys
import types

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet as _Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", _Fernet.generate_key().decode())

import pytest  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _fake_litellm(monkeypatch, captured):
    async def acompletion(**kwargs):
        captured.update(kwargs)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(
            message=types.SimpleNamespace(content="ok", tool_calls=None))])

    monkeypatch.setitem(sys.modules, "litellm",
                        types.SimpleNamespace(acompletion=acompletion))


@pytest.mark.asyncio
async def test_agent_adapter_local_model_needs_no_key(monkeypatch):
    from backend.agent_runtime.provider import LiteLLMAdapter
    from backend.providers import key_resolver

    async def no_key(provider_id, db, user_id=None):
        return None

    monkeypatch.setattr(key_resolver, "resolve_api_key", no_key)
    captured = {}
    _fake_litellm(monkeypatch, captured)
    adapter = LiteLLMAdapter("ollama", "ollama/qwen2.5:0.5b")
    resp = await adapter.complete_with_tools(
        "ollama::ollama/qwen2.5:0.5b",
        [{"role": "user", "content": "hi"}], [])
    assert resp.choices[0].message.content == "ok"
    # Chat+tools route, configured base, and no key sent.
    assert captured["model"] == "ollama_chat/qwen2.5:0.5b"
    from backend.config import settings

    assert captured["api_base"] == settings.OLLAMA_BASE_URL.rstrip("/")
    assert not captured["api_key"]


@pytest.mark.asyncio
async def test_agent_adapter_online_model_still_needs_key(monkeypatch):
    from backend.agent_runtime.provider import LiteLLMAdapter
    from backend.providers import key_resolver

    async def no_key(provider_id, db, user_id=None):
        return None

    monkeypatch.setattr(key_resolver, "resolve_api_key", no_key)
    _fake_litellm(monkeypatch, {})
    adapter = LiteLLMAdapter("groq", "groq/llama-3.3-70b-versatile")
    with pytest.raises(RuntimeError, match="No API key configured"):
        await adapter.complete_with_tools(
            "groq::groq/llama-3.3-70b-versatile",
            [{"role": "user", "content": "hi"}], [])


def test_registry_ollama_base_follows_settings(monkeypatch):
    from backend.config import settings
    from backend.providers.registry import registry
    from backend.providers import init_provider_registry

    init_provider_registry()
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL",
                        "http://127.0.0.1:22434/")
    cfg = registry.get_config("ollama")
    assert cfg.api_base == "http://127.0.0.1:22434"
    assert cfg.model_endpoint == "http://127.0.0.1:22434/api/tags"
    assert cfg.local and cfg.auth_type == "none"


@pytest.mark.asyncio
async def test_automation_run_failure_is_recorded_not_500(
        client, monkeypatch):
    from backend import automations as automations_module
    from backend.database import reset_db

    await reset_db()
    resp = await client.post("/api/auth/register", json={
        "username": "p40lmuser", "password": "TestPass123!"})
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    headers = {"Authorization":
               f"Bearer {data.get('access_token') or data.get('token', '')}"}
    csrf = resp.cookies.get("sangam_csrf") or data.get("csrf_token")
    if csrf:
        headers["X-CSRF-Token"] = csrf

    resp = await client.post("/api/automations", headers=headers, json={
        "name": "P40 local", "trigger": "daily@09:00", "action": "agent",
        "config": {"task": "say hi", "model": "ollama::ollama/qwen2.5:0.5b"},
        "enabled": False})
    assert resp.status_code == 201, resp.text
    auto_id = resp.json()["id"]

    async def failing_execute(auto, db):
        exc = RuntimeError("LLM call failed: local model is not running")
        exc.run_id = "run-p40test0001"
        raise exc

    monkeypatch.setattr(automations_module, "execute_automation",
                        failing_execute)
    resp = await client.post(
        f"/api/automations/{auto_id}/run", headers=headers, json={})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert body["status"] == "failed"
    assert "local model is not running" in body["detail"]
    assert body["run_id"] == "run-p40test0001"


def test_local_model_price_is_known_zero_not_unknown():
    from backend.budgets import prices_for_model, worst_case_estimate

    assert prices_for_model("ollama::ollama/qwen2.5:0.5b") == (0.0, 0.0)
    assert prices_for_model("ollama/qwen2.5:0.5b") == (0.0, 0.0)
    estimate = worst_case_estimate(
        prompt_chars=100, max_tokens=64,
        prices=prices_for_model("ollama::ollama/qwen2.5:0.5b"))
    assert estimate["estimated_cost_usd"] == 0
    assert estimate["cost_known"] is True
