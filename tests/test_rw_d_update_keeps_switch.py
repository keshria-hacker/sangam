"""Round W lane D — automation/trigger/workflow update keeps switch.

Real-Chromium journeys (desktop 1280 + phone 390) plus API probes:
the Automations screen promises a new automation/trigger/connection
starts off, and Round V fixed the connection so an update omitting
``enabled`` keeps the current switch. The three siblings did not:
renaming a switched-on automation, trigger or workflow through the
API/agent path without repeating ``enabled`` silently switched it
off (a workflow also lost its send acknowledgement), so a schedule
the owner had armed quietly stopped. Create omitting the switch
must stay born off; update omitting it must keep the current state;
an explicit on/off still wins. An API token still cannot arm or
edit-armed: the token guard sees the effective switch.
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
    import backend.calendar_events  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/rwd.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setenv("CHROMA_DB_PATH", str(tmp_path / "chroma"))
    rag_mod._client = None
    rag_mod._collection = None
    memory_mod.reset_memory_for_testing()
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(create_app(), raise_server_exceptions=False)
    creds = {"username": "rwd_user", "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return client, headers


_AUTO = {"name": "Morning note", "trigger": "daily@09:00",
         "action": "chat",
         "config": {"message": "Good morning",
                    "timezone": "Asia/Kolkata"}}


def test_automation_update_omitting_switch_keeps_it(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    # Born off when the switch is omitted.
    r = client.post("/api/automations", headers=h, json=dict(_AUTO))
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]
    r = client.get(f"/api/automations/{auto_id}", headers=h)
    assert r.json()["enabled"] is False

    # Owner switches it on explicitly.
    r = client.put(f"/api/automations/{auto_id}", headers=h,
                   json={**_AUTO, "enabled": True})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/automations/{auto_id}", headers=h)
    assert r.json()["enabled"] is True

    # Rename without repeating the switch: stays on.
    r = client.put(f"/api/automations/{auto_id}", headers=h,
                   json={**_AUTO, "name": "Morning note renamed"})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/automations/{auto_id}", headers=h)
    assert r.json()["name"] == "Morning note renamed"
    assert r.json()["enabled"] is True, r.text

    # Explicit off still switches it off.
    r = client.put(f"/api/automations/{auto_id}", headers=h,
                   json={**_AUTO, "enabled": False})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/automations/{auto_id}", headers=h)
    assert r.json()["enabled"] is False


def test_trigger_update_omitting_switch_keeps_it(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    body = {"name": "Salary day", "kind": "cron",
            "cron_expr": "0 9 15 * *", "target_kind": "agent_task",
            "config": {"task": "Check salary",
                       "timezone": "Asia/Kolkata"}}
    r = client.post("/api/run-triggers", headers=h, json=dict(body))
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    trg_id = r.json()["id"]

    r = client.put(f"/api/run-triggers/{trg_id}", headers=h,
                   json={**body, "enabled": True})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True

    r = client.put(f"/api/run-triggers/{trg_id}", headers=h,
                   json={**body, "name": "Salary day renamed"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Salary day renamed"
    assert r.json()["enabled"] is True, r.text

    r = client.put(f"/api/run-triggers/{trg_id}", headers=h,
                   json={**body, "enabled": False})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False


def test_workflow_update_omitting_switch_keeps_it(tmp_path, monkeypatch):
    client, h = _client(tmp_path, monkeypatch)
    definition = {"nodes": [
        {"id": "t", "type": "text", "config": {"text": "hello"}}],
        "edges": []}
    body = {"name": "Daily tidy", "definition": definition,
            "trigger": "daily@09:00"}
    r = client.post("/api/workflows", headers=h, json=dict(body))
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    wf_id = r.json()["id"]

    r = client.put(f"/api/workflows/{wf_id}", headers=h,
                   json={**body, "enabled": True})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True

    r = client.put(f"/api/workflows/{wf_id}", headers=h,
                   json={**body, "name": "Daily tidy renamed"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Daily tidy renamed"
    assert r.json()["enabled"] is True, r.text

    r = client.put(f"/api/workflows/{wf_id}", headers=h,
                   json={**body, "enabled": False})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False
