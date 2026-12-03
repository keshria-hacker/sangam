"""SG-0045/SG-0054: Agent mode truthfulness — backend gate for /agent/run.

Agent mode is a tool-using loop, but POST /api/agent/run used to accept any
model and fail only at runtime (or silently degrade to plain chat when the
model never emitted tool calls). The route now resolves the model and
rejects, before any work starts, a model whose capabilities say it cannot
call tools — the same resolve-then-check pattern as the SG-0043
reasoning-effort guard in the Chat route. A tool-free run (explicit empty
tool list) needs no tool capability and is allowed through unchanged, and
an Ollama model is judged by its installed-model advertised capabilities,
not by the catalog heuristic that gives Ollama tools=False.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/sg0045.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth_headers(client):
    creds = {"username": "sg0045_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _fake_run_agent(answer="done"):
    async def fake_run_agent(*args, on_usage_detail=None, **kwargs):
        yield SimpleNamespace(kind="answer", content=answer,
                              tool_name="", approval_id="")
    return fake_run_agent


def test_agent_run_rejects_model_without_tool_capability(tmp_path, monkeypatch):
    import backend.api_routes.code_agent_routes as routes

    async def never_called(*args, **kwargs):
        pytest.fail("run_agent must not start for a model without tool calling")
        yield  # pragma: no cover

    monkeypatch.setattr(routes, "run_agent", never_called)
    client = _api_client(tmp_path, monkeypatch)
    r = client.post("/api/agent/run", headers=_auth_headers(client), json={
        "message": "hi", "model": "custom::plain-model"})
    assert r.status_code == 422, r.text
    assert "does not support tool calling" in r.text


def test_agent_run_accepts_tool_capable_model(tmp_path, monkeypatch):
    import backend.api_routes.code_agent_routes as routes

    monkeypatch.setattr(routes, "run_agent", _fake_run_agent())
    client = _api_client(tmp_path, monkeypatch)
    with client:
        headers = _auth_headers(client)
        r = client.post("/api/agent/run", headers=headers, json={
            "message": "hi", "model": "openai::gpt-4o-mini"})
        assert r.status_code == 200, r.text
        assert '"kind": "answer"' in r.text


def test_agent_run_ollama_reprobe_advertised_tools(tmp_path, monkeypatch):
    import backend.api_routes.code_agent_routes as routes

    async def fake_details(model_id):
        assert model_id == "ollama::llama3"
        return {"capabilities": ["tools"]}

    monkeypatch.setattr(routes, "read_ollama_chat_details", fake_details)
    monkeypatch.setattr(routes, "run_agent", _fake_run_agent())
    client = _api_client(tmp_path, monkeypatch)
    with client:
        headers = _auth_headers(client)
        r = client.post("/api/agent/run", headers=headers, json={
            "message": "hi", "model": "ollama::llama3"})
        assert r.status_code == 200, r.text
        assert '"kind": "answer"' in r.text


def test_agent_run_ollama_without_advertised_tools_is_rejected(tmp_path, monkeypatch):
    import backend.api_routes.code_agent_routes as routes

    async def fake_details(model_id):
        return {"capabilities": []}

    async def never_called(*args, **kwargs):
        pytest.fail("run_agent must not start for an Ollama model without tools")
        yield  # pragma: no cover

    monkeypatch.setattr(routes, "read_ollama_chat_details", fake_details)
    monkeypatch.setattr(routes, "run_agent", never_called)
    client = _api_client(tmp_path, monkeypatch)
    r = client.post("/api/agent/run", headers=_auth_headers(client), json={
        "message": "hi", "model": "ollama::llama3"})
    assert r.status_code == 422, r.text
    assert "does not support tool calling" in r.text


def test_agent_run_tool_free_run_skips_capability_gate(tmp_path, monkeypatch):
    import backend.api_routes.code_agent_routes as routes

    monkeypatch.setattr(routes, "run_agent", _fake_run_agent())
    client = _api_client(tmp_path, monkeypatch)
    with client:
        headers = _auth_headers(client)
        r = client.post("/api/agent/run", headers=headers, json={
            "message": "Draft a note.", "model": "custom::plain-model",
            "tools": []})
        assert r.status_code == 200, r.text
        assert '"kind": "answer"' in r.text


def test_agent_run_unknown_model_returns_400(tmp_path, monkeypatch):
    import backend.api_routes.code_agent_routes as routes

    async def never_called(*args, **kwargs):
        pytest.fail("run_agent must not start for an unknown model")
        yield  # pragma: no cover

    monkeypatch.setattr(routes, "run_agent", never_called)
    client = _api_client(tmp_path, monkeypatch)
    r = client.post("/api/agent/run", headers=_auth_headers(client), json={
        "message": "hi", "model": "not-a-model"})
    assert r.status_code == 400, r.text
    assert "Unknown model" in r.text
