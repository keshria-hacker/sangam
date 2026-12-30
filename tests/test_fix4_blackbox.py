"""FIX4 BLACKBOX-MOBILE regression pins.

BB-1: live-events WebSocket refused every handshake in the supported
split-origin dev layout (frontend :5500, API :8001) because FIX3's
Origin check required same-host only — 403 + reconnect loop, live
updates silently dead. Operator-allowlisted CORS origins are now
trusted for the socket too; other cross-origins still close 4403
(pinned in test_fix3_reliability.py).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402


@pytest.fixture
async def client(tmp_path):
    settings.DATABASE_URL = f"sqlite+aiosqlite:///{tmp_path / 'fix4bb.db'}"
    reset_engine_for_testing()
    assert "history/sangam.db" not in str(settings.DATABASE_URL)
    app = create_app()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test") as ac:
        ac.fix4_app = app  # type: ignore[attr-defined]
        yield ac
    await engine.dispose()


async def test_run_events_ws_accepts_allowlisted_split_origin(client):
    from starlette.testclient import TestClient

    resp = await client.post("/api/auth/register", json={
        "username": "alice_fix4bb", "password": "TestPass123!"})
    assert resp.status_code == 201, resp.text
    token = client.cookies.get("sangam_session")
    assert "http://localhost:5500" in settings.ALLOWED_ORIGINS
    with TestClient(client.fix4_app, raise_server_exceptions=False) as tc:
        # Split-origin dev frontend (allowlisted for CORS): accepted.
        with tc.websocket_connect(
                "/api/runs/events/ws",
                headers={"origin": "http://localhost:5500",
                         "cookie": f"sangam_session={token}"}) as ws:
            first = ws.receive_json()
            assert first["type"] == "snapshot", first
        # Non-allowlisted cross-origin: still refused.
        try:
            with tc.websocket_connect(
                    "/api/runs/events/ws",
                    headers={"origin": "http://evil.example.com",
                             "cookie": f"sangam_session={token}"}) as ws:
                ws.receive_json()
            raise AssertionError("cross-origin socket was accepted")  # noqa: TRY301
        except Exception as exc:  # WebSocketDisconnect 4403
            assert "4403" in str(exc) or getattr(exc, "code", None) == 4403, exc
