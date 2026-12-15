"""BB-FLOWS: Agent mode must not reject a provider-declared tool model.

Black-box journey (real server, mock provider): POST /api/agent/run with
model mock::smoke-test returned 422 "does not support tool calling" even
though the mock declares supports_tools=True (P9-AGENT-LIVE) and drives
the agent loop (OPT-2). Root cause: _resolve_agent_model replaced the
declared capabilities with the name heuristic (_infer_capabilities),
which knows nothing about the mock and reports tools=False.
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


def test_resolve_agent_model_keeps_declared_tools():
    from backend.api_routes.code_agent_routes import _resolve_agent_model

    info = asyncio.run(_resolve_agent_model("mock::smoke-test", None))
    assert info is not None
    assert info.supports_tools is True
    assert info.capabilities.tools is True


def test_agent_run_accepts_mock_model(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/bb.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    with TestClient(create_app()) as client:
        creds = {"username": "bb_agent_user", "password": "StrongPass123!"}
        r = client.post("/api/auth/register", json=creds)
        data = r.json() if r.status_code == 201 else client.post(
            "/api/auth/login", json=creds).json()
        headers = {"Authorization": f"Bearer {data['access_token']}",
                   "X-CSRF-Token": data["csrf_token"]}
        r = client.post("/api/agent/run", headers=headers, json={
            "message": "Say hello in one word.", "model": "mock::smoke-test"})
        assert r.status_code == 200, r.text
        assert "data:" in r.text  # SSE activity streamed, not a refusal
