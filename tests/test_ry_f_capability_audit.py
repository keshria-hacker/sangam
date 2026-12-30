"""RY-F capability audit regressions (owner: why can't Sangam act
like Claude Code/ChatGPT — file editing, MCP, tool/model calling).

Reproduced before the fix with the mock model through the real API:
- Agent mode could not write/edit files at all (tools not offered).
- Enabled MCP tools were offered in chat only, never Agent/Code.
- Model picker "Auto" failed in Agent ("Unknown model") and Code
  (generic error) while chat resolved it.
- ollama::<name> (a shape Sangam itself mints) reached litellm
  bare and died as a generic error; Agent called an unreachable
  Ollama "does not support tool calling".
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_ollama_id_shapes_normalise():
    from backend.providers import _resolve_model

    assert _resolve_model("ollama::qwen2.5:0.5b") == (
        "ollama", "ollama/qwen2.5:0.5b")
    assert _resolve_model("ollama::ollama/qwen2.5:0.5b") == (
        "ollama", "ollama/qwen2.5:0.5b")
    assert _resolve_model("openai::openai/gpt-4o") == (
        "openai", "openai/gpt-4o")


def test_agent_mode_offers_file_write_edit_not_shell():
    from backend.capability_manifest import MODE_EXCLUSIONS
    from backend.code_agent import CHAT_AGENT_TOOLS

    assert "write_file" in CHAT_AGENT_TOOLS
    assert "edit_file" in CHAT_AGENT_TOOLS
    # Shell/git stay code-only; the manifest record matches reality.
    assert "run_bash" not in CHAT_AGENT_TOOLS
    assert "write_file" not in MODE_EXCLUSIONS["agent"]
    assert "edit_file" not in MODE_EXCLUSIONS["agent"]
    assert "run_bash" in MODE_EXCLUSIONS["agent"]


async def _collect(run, approve=True):
    from backend.code_agent import resolve_approval

    steps = []
    async for step in run:
        steps.append(step)
        if step.kind == "approval_needed" and approve:
            assert resolve_approval(step.approval_id, True)
    return steps


def test_agent_run_writes_file_after_approval(tmp_path, monkeypatch):
    from backend.code_agent import run_agent
    from backend.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    steps = asyncio.run(_collect(run_agent(
        '{"tool":"write_file","arguments":'
        '{"path":"agent-made.txt","content":"from agent"}}',
        "mock::smoke-test", None, max_iterations=4)))
    kinds = [s.kind for s in steps]
    assert "approval_needed" in kinds  # ask-tier floor intact
    assert "tool_result" in kinds
    assert (tmp_path / "agent-made.txt").read_text(encoding="utf-8") == "from agent"


def test_agent_run_calls_enabled_mcp_tool_after_approval(monkeypatch):
    from backend.code_agent import run_agent
    from backend.tools.registry import registry
    from backend.tools.schemas import ToolDefinition

    async def _echo(text: str = ""):
        return {"echo": text}

    registry.register(ToolDefinition(
        name="mcp_fake_echo", description="Echo some text",
        parameters={"type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"]},
        handler=_echo, capabilities=["mcp"], safety_level="caution",
        read_only=False, category="general"))
    try:
        steps = asyncio.run(_collect(run_agent(
            '{"tool":"mcp_fake_echo","arguments":{"text":"hi mcp"}}',
            "mock::smoke-test", None, max_iterations=4,
            include_dynamic_tools=True)))
    finally:
        registry.unregister("mcp_fake_echo")
    kinds = [s.kind for s in steps]
    assert "approval_needed" in kinds  # untrusted dynamic tool asks
    results = [s.content for s in steps if s.kind == "tool_result"]
    assert any("hi mcp" in r for r in results), results


def test_agent_and_code_runs_resolve_auto_model(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/ryf.db")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    with TestClient(create_app()) as client:
        creds = {"username": "ryf_auto_user",
                 "password": "StrongPass123!"}
        r = client.post("/api/auth/register", json=creds)
        data = r.json() if r.status_code == 201 else client.post(
            "/api/auth/login", json=creds).json()
        headers = {"Authorization": f"Bearer {data['access_token']}",
                   "X-CSRF-Token": data["csrf_token"]}
        for path, body in (
                ("/api/agent/run",
                 {"message": "Say hello.", "model": "auto"}),
                ("/api/code-agent/run",
                 {"task": "Say hello.", "model": "auto"})):
            r = client.post(path, headers=headers, json=body)
            assert r.status_code == 200, (path, r.text)
            assert "mock::smoke-test" in r.text, (path, r.text)
            assert "Unknown model" not in r.text
            assert "something went wrong in Sangam" not in r.text
        # Unreachable Ollama: plain local-model message, not the
        # misleading tool-calling claim.
        r = client.post("/api/agent/run", headers=headers, json={
            "message": "hi", "model": "ollama::nope-not-installed"})
        assert r.status_code == 400, r.text
        assert "could not reach that local model" in r.text
        assert "does not support tool calling" not in r.text
