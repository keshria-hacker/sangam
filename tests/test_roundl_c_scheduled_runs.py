"""Round L lane C: scheduler-off was a dead end.

Reproduced in real Chromium (desktop + 390px): a switched-on daily
automation showed "scheduled runs are off in this Sangam, so it
will not run by itself. Run now still works" — with no way in the
UI to turn scheduled runs on (only an environment variable set
before launch, which a desktop customer cannot do).

Fix pinned here: the owner turns scheduled runs on/off in the
Automations page (GET/PUT /api/scheduled-runs); scheduler truth
everywhere follows env OR that switch; the switch alone runs
nothing (items still born off, each switched on itself); a PAT or
paired phone cannot flip it; a restored backup cannot revive it;
the screens say how to turn it on in plain words.
Every credential here is synthetic.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FE = _ROOT / "mainfiles" / "frontend"
PASSWORD = "RoundLpass123"


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base,
        _register_models,
        get_engine,
        reset_engine_for_testing,
    )
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/a.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir(exist_ok=True)
    monkeypatch.delenv("SANGAM_RUN_TRIGGERS", raising=False)
    monkeypatch.delenv("SANGAM_WORKFLOW_SCHEDULER", raising=False)
    reset_engine_for_testing()
    _register_models()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _headers(client, username="roundlc"):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": PASSWORD})
    assert r.status_code in (200, 201), r.text
    auth = r.json()
    return {"Authorization": f"Bearer {auth['access_token']}",
            "X-CSRF-Token": auth["csrf_token"]}


def test_owner_switch_turns_scheduler_truth_on_and_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _headers(client)

    state = client.get("/api/scheduled-runs", headers=h).json()
    assert state.get("enabled") is False, state
    assert "Turn them on here" in state["message"]
    assert "still ask you first" in state["message"]

    # A switched-on automation honestly will not run yet.
    r = client.post("/api/automations", headers=h, json={
        "name": "Morning ping", "trigger": "daily@09:00",
        "action": "chat", "config": {"message": "Namaste"},
        "enabled": True})
    assert r.status_code == 201, r.text
    listed = client.get("/api/automations", headers=h).json()
    assert listed["automations"][0]["scheduler_enabled"] is False
    assert listed["automations"][0]["effectively_enabled"] is False

    r = client.put("/api/scheduled-runs", headers=h,
                   json={"enabled": True})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True
    assert r.json()["switched_on_by_you"] is True

    listed = client.get("/api/automations", headers=h).json()
    assert listed["automations"][0]["scheduler_enabled"] is True
    assert listed["automations"][0]["effectively_enabled"] is True

    # Trigger + workflow truth follow the same switch.
    r = client.post("/api/run-triggers", headers=h, json={
        "name": "Morning", "kind": "cron", "cron_expr": "0 9 * * *",
        "target_kind": "agent_task", "config": {"task": "Summarise"},
        "enabled": True})
    assert r.status_code == 201, r.text
    assert r.json()["scheduler_enabled"] is True
    assert r.json()["effectively_enabled"] is True

    # Wrong shape is a plain refusal, nothing changed.
    r = client.put("/api/scheduled-runs", headers=h,
                   json={"enabled": "yes"})
    assert r.status_code == 422, r.text
    assert client.get("/api/scheduled-runs",
                      headers=h).json()["enabled"] is True

    # A generic settings save must not silently drop the switch.
    r = client.put("/api/user/settings", headers=h,
                   json={"settings": {}})
    assert r.status_code == 200, r.text
    assert client.get("/api/scheduled-runs",
                      headers=h).json()["enabled"] is True

    r = client.put("/api/scheduled-runs", headers=h,
                   json={"enabled": False})
    assert r.json()["enabled"] is False
    listed = client.get("/api/automations", headers=h).json()
    assert listed["automations"][0]["scheduler_enabled"] is False


def test_switch_alone_runs_nothing_items_stay_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _headers(client)
    client.put("/api/scheduled-runs", headers=h,
               json={"enabled": True})
    r = client.post("/api/automations", headers=h, json={
        "name": "Draft only", "trigger": "daily@09:00",
        "action": "chat", "config": {"message": "Namaste"}})
    assert r.status_code == 201, r.text
    listed = client.get("/api/automations", headers=h).json()
    row = listed["automations"][0]
    # AI-drafted / newly created automations never auto-activate,
    # even with scheduled runs on.
    assert row["enabled"] is False
    assert row["effectively_enabled"] is False


def test_pat_and_paired_phone_cannot_flip_the_switch():
    from backend.account_security import pat_allows
    from backend.effect_kernel import paired_device_refusal

    assert not pat_allows(["admin-lite"], "PUT",
                          "/api/scheduled-runs")
    assert pat_allows(["read"], "GET", "/api/scheduled-runs")
    assert paired_device_refusal("PUT", "/api/scheduled-runs")
    assert paired_device_refusal("GET", "/api/scheduled-runs") is None


def test_restore_quarantine_switches_scheduled_runs_off(tmp_path):
    from backend.restore_quarantine import (
        plain_quarantine_summary,
        quarantine_authority_db,
    )

    db = tmp_path / "restored.db"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE user_preferences "
                 "(user_id TEXT PRIMARY KEY, settings_json TEXT)")
    conn.execute(
        "INSERT INTO user_preferences VALUES (?, ?)",
        ("u1", json.dumps({"theme": "dark",
                           "scheduled_runs": {"enabled": True}})))
    conn.execute(
        "INSERT INTO user_preferences VALUES (?, ?)",
        ("u2", json.dumps({"scheduled_runs": {"enabled": False}})))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db)
    assert counts["scheduled_runs_off"] == 1
    assert "scheduled runs switched off" in \
        plain_quarantine_summary(counts)
    conn = sqlite3.connect(str(db))
    rows = dict(conn.execute(
        "SELECT user_id, settings_json FROM user_preferences"))
    conn.close()
    blob = json.loads(rows["u1"])
    assert blob["scheduled_runs"] == {"enabled": False}
    assert blob["theme"] == "dark"  # content/settings kept


def test_screens_show_how_to_turn_scheduled_runs_on():
    ui = (_FE / "js/features/automations/ui.js").read_text(
        encoding="utf-8")
    assert "Turn scheduled runs on" in ui
    assert "/scheduled-runs" in ui
    assert "of this Automations page" in ui
    wf = (_FE / "js/features/workflows/workflows.js").read_text(
        encoding="utf-8")
    assert "top of the Automations page" in wf
    night = (_FE / "js/features/night/night.js").read_text(
        encoding="utf-8")
    assert "top of the Automations page" in night
    # No customer-facing dead end / environment-variable wording.
    for src in (ui, wf, night):
        assert "SANGAM_RUN_TRIGGERS" not in src
