"""Refine lane F: automation/workflows + artifacts/documents polish.

Reproduced defects pinned here:
- Automation Edit: the "check first" count (check_source) was never
  marked selected, so editing an internal-check automation silently
  re-pointed it at unread email on save; unknown check keys and
  trigger config keys (model/project) were dropped by Edit saves.
- Run-while-off honesty: the scheduler is opt-in and off by
  default, yet switched-on automations/triggers/workflows showed
  a next run / "will run on its schedule" with no caveat. Trigger
  rows did not even carry scheduler truth.
- Undo visibility: automation/workflow/document deletes are
  journaled and return undo_journal_id, but the screens said
  "permanently removed" and offered no Undo. Slide/block delete
  had no undo at all.
- AI-draft note sent the owner to Work > Agents for an automation.
Every credential here is synthetic.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FE = _ROOT / "mainfiles" / "frontend"
PASSWORD = "Refine-f-synthetic-pass-1"


def _client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, _register_models, get_engine, reset_engine_for_testing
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


def _headers(client, username="refinef"):
    r = client.post("/api/auth/register",
                    json={"username": username, "password": PASSWORD})
    assert r.status_code in (200, 201), r.text
    auth = r.json()
    return {"Authorization": f"Bearer {auth['access_token']}",
            "X-CSRF-Token": auth["csrf_token"]}


def _read(rel):
    return (_FE / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------- edit config

def test_automation_edit_keeps_check_source_and_unknown_keys():
    ui = _read("js/features/automations/ui.js")
    # The count select must mark the stored source selected, like
    # every sibling select in the form already does.
    assert "check.source === src ? ' selected'" in ui
    # Edit save preserves check keys the form does not show, and
    # trigger config keys (model/project_id) it does not show.
    assert "...(savedConfig.check || {})" in ui
    assert "{ ...(trigger?.config || {}) }" in ui \
        or "{ ...savedTriggerConfig }" in ui


# --------------------------------------------------- scheduler honesty

def test_trigger_rows_carry_scheduler_truth(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _headers(client)
    r = client.post("/api/run-triggers", headers=h, json={
        "name": "Morning", "kind": "cron", "cron_expr": "0 9 * * *",
        "target_kind": "agent_task", "config": {"task": "Summarise"},
        "enabled": True})
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["scheduler_enabled"] is False
    assert created["effectively_enabled"] is False
    listed = client.get("/api/run-triggers", headers=h).json()["triggers"]
    assert listed[0]["scheduler_enabled"] is False
    assert listed[0]["effectively_enabled"] is False
    # A webhook trigger fires when called; no scheduler needed.
    r = client.post("/api/run-triggers", headers=h, json={
        "name": "Hook", "kind": "webhook",
        "target_kind": "agent_task", "config": {"task": "Summarise"},
        "enabled": True})
    assert r.status_code == 201, r.text
    assert r.json()["effectively_enabled"] is True


def test_screens_say_scheduled_runs_are_off():
    ui = _read("js/features/automations/ui.js")
    assert "scheduled runs are off" in ui
    assert "scheduler_enabled" in ui
    wf = _read("js/features/workflows/workflows.js")
    assert "scheduled runs are off" in wf
    assert "scheduler_enabled" in wf


# ------------------------------------------------------ undo visibility

def test_delete_screens_offer_undo_from_journal_id():
    for rel in ("js/features/automations/ui.js",
                "js/features/workflows/workflows.js",
                "js/features/create/hub.js",
                "js/features/runs/runs.js"):
        src = _read(rel)
        assert "undo_journal_id" in src, rel
        assert "label: 'Undo'" in src, rel
    # The false "permanent" claim is gone where undo exists.
    assert "This automation will be permanently removed" not in \
        _read("js/features/automations/ui.js")
    assert "This document and all its versions will be permanently" \
        not in _read("js/features/create/hub.js")
    assert "This artifact will be permanently removed" not in \
        _read("js/features/runs/runs.js")


def test_slide_and_block_delete_offer_undo():
    src = _read("js/features/create/slide_editor.js")
    assert "There is no undo here" not in src
    assert "label: 'Undo'" in src


def test_delete_then_undo_round_trip_stays_off(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _headers(client)
    r = client.post("/api/automations", headers=h, json={
        "name": "Brief", "trigger": "daily", "action": "chat",
        "config": {"message": "Hello"}, "enabled": True})
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]
    deleted = client.delete(f"/api/automations/{auto_id}", headers=h)
    assert deleted.status_code == 200, deleted.text
    entry = deleted.json().get("undo_journal_id")
    assert entry
    undone = client.post(f"/api/undo/{entry}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    assert "turned off" in undone.json()["message"]
    back = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert back["enabled"] is False
    assert back["config"]["message"] == "Hello"


# ------------------------------------------------------------ AI draft

def test_ai_draft_note_names_automations_not_agents():
    src = (_ROOT / "mainfiles/backend/tools/feature_tools.py") \
        .read_text(encoding="utf-8")
    assert "turn it on in Work > Agents" not in src
    assert "turn it on in Work > Automations" in src
