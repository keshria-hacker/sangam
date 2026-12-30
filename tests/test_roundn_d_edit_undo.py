"""Round N lane D — edit saves offer Undo, like deletes already do.

Deep journeys (documents/code/design/media + automation/calendar/
life/email) found one defect class: editing a life entry (money
included), renaming a habit, editing a calendar event and editing
an automation saved with no way back, while every delete beside
them journals an Undo and the agent-tool edits already journal
theirs. A mistyped amount or moved event was permanent unless
remembered exactly. These tests pin edit-Undo end to end:
journal on save, visible Undo in the toast, conflict-guarded
restore, and the safety floors (undoing an automation edit never
turns it on; a pure on/off toggle journals nothing).
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
FE = _ROOT / "mainfiles/frontend/js/features"


def _client(tmp_path, monkeypatch, name="rnd.db"):
    import backend.calendar_events  # noqa: F401
    import backend.models  # noqa: F401
    import backend.rag as rag_mod
    from backend import memory as memory_mod
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/{name}")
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
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="rnd_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _undo(client, h, journal_id):
    return client.post(f"/api/undo/{journal_id}", headers=h, json={})


def test_life_money_edit_undo_restores_amount(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    entry = client.post("/api/life/entries", headers=h, json={
        "kind": "expense", "title": "Groceries", "amount": 450,
    }).json()["entry"]
    saved = client.patch(f"/api/life/entries/{entry['id']}", headers=h,
                         json={"title": "Groceries weekly",
                               "amount": 4500})
    assert saved.status_code == 200, saved.text
    journal_id = saved.json().get("undo_journal_id")
    assert journal_id, "money edit must journal an undo"
    undone = _undo(client, h, journal_id)
    assert undone.status_code == 200, undone.text
    rows = client.get("/api/life/entries", headers=h).json()["entries"]
    assert [(r["title"], r["amount"]) for r in rows] == \
        [("Groceries", 450)]


def test_life_edit_undo_refuses_after_newer_edit(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rnd2.db")
    h = _auth(client)
    entry = client.post("/api/life/entries", headers=h, json={
        "kind": "reminder", "title": "Call bank"}).json()["entry"]
    first = client.patch(f"/api/life/entries/{entry['id']}", headers=h,
                         json={"title": "Call bank Monday"}).json()
    client.patch(f"/api/life/entries/{entry['id']}", headers=h,
                 json={"title": "Call bank Tuesday"})
    refused = _undo(client, h, first["undo_journal_id"])
    assert refused.status_code in (400, 409, 422), refused.text
    rows = client.get("/api/life/entries", headers=h).json()["entries"]
    assert rows[0]["title"] == "Call bank Tuesday"


def test_habit_rename_undo_keeps_ticks(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rnd3.db")
    h = _auth(client)
    habit = client.post("/api/everyday/habits", headers=h,
                        json={"title": "Walk"}).json()["habit"]
    today = datetime.now(UTC).date().isoformat()
    client.post(f"/api/everyday/habits/{habit['id']}/check",
                headers=h, json={"day": today})
    saved = client.patch(f"/api/everyday/habits/{habit['id']}",
                         headers=h, json={"title": "Morning walk"})
    assert saved.status_code == 200, saved.text
    journal_id = saved.json().get("undo_journal_id")
    assert journal_id, "habit rename must journal an undo"
    assert _undo(client, h, journal_id).status_code == 200
    rows = client.get("/api/everyday/habits", headers=h).json()["habits"]
    assert rows[0]["title"] == "Walk"
    assert rows[0].get("checked_today") or rows[0].get("streak", 0) >= 1


def test_calendar_event_edit_undo_restores(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rnd4.db")
    h = _auth(client)
    soon = datetime.now(UTC) + timedelta(days=1)
    event = client.post("/api/calendar/events", headers=h, json={
        "title": "Dentist", "starts_at": soon.isoformat(),
        "ends_at": (soon + timedelta(hours=1)).isoformat(),
        "timezone": "Asia/Kolkata", "reminder_minutes": [15],
    }).json()
    saved = client.put(f"/api/calendar/events/{event['id']}", headers=h,
                       json={"title": "Dentist moved",
                             "reminder_minutes": [60]})
    assert saved.status_code == 200, saved.text
    journal_id = saved.json().get("undo_journal_id")
    assert journal_id, "event edit must journal an undo"
    assert _undo(client, h, journal_id).status_code == 200
    back = client.get(f"/api/calendar/events/{event['id']}",
                      headers=h).json()
    assert back["title"] == "Dentist"
    assert back["reminder_minutes"] == [15]
    assert back["timezone"] == "Asia/Kolkata"


def test_automation_edit_undo_never_turns_it_on(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rnd5.db")
    h = _auth(client)
    created = client.post("/api/automations", headers=h, json={
        "name": "Morning note", "trigger": "daily", "action": "chat",
        "config": {"message": "Good morning"}, "enabled": True})
    assert created.status_code == 201, created.text
    auto_id = created.json()["id"]
    saved = client.put(f"/api/automations/{auto_id}", headers=h, json={
        "name": "Morning note", "trigger": "daily", "action": "chat",
        "config": {"message": "Changed by mistake"}, "enabled": True})
    assert saved.status_code == 200, saved.text
    journal_id = saved.json().get("undo_journal_id")
    assert journal_id, "automation edit must journal an undo"
    undone = _undo(client, h, journal_id)
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert back["config"]["message"] == "Good morning"
    # Safety floor: restored config comes back off for review.
    assert back["enabled"] is False


def test_automation_pure_toggle_journals_nothing(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, "rnd6.db")
    h = _auth(client)
    created = client.post("/api/automations", headers=h, json={
        "name": "Toggle me", "trigger": "daily", "action": "chat",
        "config": {"message": "Hi"}, "enabled": False})
    auto_id = created.json()["id"]
    saved = client.put(f"/api/automations/{auto_id}", headers=h, json={
        "name": "Toggle me", "trigger": "daily", "action": "chat",
        "config": {"message": "Hi"}, "enabled": True})
    assert saved.status_code == 200, saved.text
    assert not saved.json().get("undo_journal_id")


def test_edit_saves_offer_visible_undo_in_ui():
    life = (FE / "calendar/life.js").read_text(encoding="utf-8")
    cal = (FE / "calendar/calendar.js").read_text(encoding="utf-8")
    auto = (FE / "automations/ui.js").read_text(encoding="utf-8")
    # Each edit-save toast carries the journal id into an Undo
    # action (the delete toasts beside them already do).
    assert "Entry saved" in life and "undo_journal_id" in life
    assert life.count("label: 'Undo'") >= 3  # entry, habit, delete
    assert "Event saved" in cal and "undo_journal_id" in cal
    assert "Automation updated" in auto and "undo_journal_id" in auto
