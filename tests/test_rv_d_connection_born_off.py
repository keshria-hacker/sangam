"""Round V lane D: a new automation connection starts off.

The Automations screen promises "a new connection starts off —
switch it on when you are ready", and automations, workflows and
triggers are all born off. The connection create route was the
outlier: omitting ``enabled`` created a live sender that posts run
results to Slack/GitHub/a webhook with no switch-on step. Create
must be born off; an update that omits the switch keeps the
current state (never silently flips it either way).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    async def _create_all():
        monkeypatch.setattr(
            settings, "DATABASE_URL",
            f"sqlite+aiosqlite:///{tmp_path}/rvd-test.db")
        reset_engine_for_testing()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    client = TestClient(create_app())
    creds = {"username": "rvd_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return client, headers


def test_connection_born_off_and_update_keeps_switch(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    # Omitting the switch: born off, as the screen promises.
    r = client.post("/api/automation-integrations", headers=h, json={
        "type": "webhook_out", "name": "Born off",
        "target": "https://example.com/hook"})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    conn_id = r.json()["id"]

    # A born-off connection cannot post, even a test event.
    r = client.post(f"/api/automation-integrations/{conn_id}/test",
                    headers=h, json={})
    assert r.status_code == 409, r.text
    assert "switched off" in r.text

    # Explicit switch-on at create still works (the UI checkbox).
    r = client.post("/api/automation-integrations", headers=h, json={
        "type": "webhook_out", "name": "Explicit on",
        "target": "https://example.com/hook2", "enabled": True})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is True
    on_id = r.json()["id"]

    # Update omitting the switch keeps the current state.
    r = client.put(f"/api/automation-integrations/{on_id}", headers=h,
                   json={"type": "webhook_out", "name": "Renamed",
                         "target": "https://example.com/hook2"})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True

    # Update with an explicit off switches it off.
    r = client.put(f"/api/automation-integrations/{on_id}", headers=h,
                   json={"type": "webhook_out", "name": "Renamed",
                         "target": "https://example.com/hook2",
                         "enabled": False})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False
