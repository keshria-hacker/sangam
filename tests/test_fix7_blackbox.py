"""FIX7-BB regression pins (black-box + real mini local model).

BB7-1: automation/agent run on qwen2.5:0.5b failed live with
"request (2105 tokens) exceeds the available context size (2048
tokens)" — the agent adapter passed no num_ctx, so Ollama used its
2048 default while chat floors at 4096.
BB7-2: "Use the calculator tool to compute 17*24" matched no
tool-intent word, so the tiny-model plain-chat shortcut stripped
tools from an explicit tool request (3/3 live attempts, no tool
event, answer from memory).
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


@pytest.mark.asyncio
async def test_agent_adapter_ollama_passes_num_ctx(monkeypatch):
    from backend.agent_runtime.provider import LiteLLMAdapter
    from backend.providers import key_resolver

    async def no_key(provider_id, db, user_id=None):
        return None

    monkeypatch.setattr(key_resolver, "resolve_api_key", no_key)
    captured = {}

    async def acompletion(**kwargs):
        captured.update(kwargs)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(
            message=types.SimpleNamespace(content="ok", tool_calls=None))])

    monkeypatch.setitem(sys.modules, "litellm",
                        types.SimpleNamespace(acompletion=acompletion))
    adapter = LiteLLMAdapter("ollama", "ollama/qwen2.5:0.5b")
    # Agent-sized prompt: system + tool schemas past 2048 tokens.
    big = "word " * 4000
    await adapter.complete_with_tools(
        "ollama::ollama/qwen2.5:0.5b",
        [{"role": "system", "content": big},
         {"role": "user", "content": "hi"}],
        [{"type": "function", "function": {"name": "calc"}}])
    assert captured["model"] == "ollama_chat/qwen2.5:0.5b"
    assert captured["num_ctx"] >= 4096
    assert captured["max_tokens"] == 512


def test_tiny_plain_chat_keeps_tools_for_calculation_asks():
    from backend.providers.ollama import tiny_local_plain_chat

    model = "ollama::ollama/qwen2.5:0.5b"
    for prompt in (
        "Use the calculator tool to compute 17*24. Then tell me the result.",
        "What is 17*24? Use your calculator tool.",
        "Calculate 17 times 24 using the calculator.",
        "undo that automation",
    ):
        assert tiny_local_plain_chat(model, prompt) is False, prompt
    # Plain short chat still skips the tool loop (speed pin).
    assert tiny_local_plain_chat(model, "hi") is True
    assert tiny_local_plain_chat(model, "how are you today") is True


@pytest.mark.asyncio
async def test_lease_heartbeat_accepts_async_bind(monkeypatch):
    """BB7-3: heartbeat got the sync Engine from db.get_bind(), so
    AsyncSession(bind=...) raised every beat and long automation
    runs never renewed their lease (seen live, 45 s warnings)."""
    import asyncio

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from backend import automations

    monkeypatch.setattr(automations, "_LEASE_HEARTBEAT_SECONDS", 0.01)
    calls = []

    async def fake_renew(db, auto_id, token):
        calls.append((auto_id, token))
        return False  # taken over -> heartbeat exits

    monkeypatch.setattr(automations, "_renew_run_lease", fake_renew)
    engine = create_async_engine("sqlite+aiosqlite://")
    async with async_sessionmaker(engine)() as session:
        bind = getattr(session, "bind", None)
    await asyncio.wait_for(
        automations._lease_heartbeat(bind, "auto-x", "tok"), timeout=5)
    assert calls == [("auto-x", "tok")]
    await engine.dispose()
