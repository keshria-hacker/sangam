"""Round AO lane E — life/email/calendar/automations/goals/habits.

Judge probes (wrong-shape/empty details, IST, no silent cuts,
never auto-send/activate, undo) found, each reproduced before
fixing:

1. A briefing section written plainly (" Calendar ", "TASKS")
   refused as unknown while every neighbouring picker reads
   spaces/case as that choice (wrong shapes like
   ``include: [["calendar"]]`` already refuse plainly).
2. The on-demand brief refused timezone spellings the calendar
   and automations already read ("India Standard Time",
   "asia/kolkata"), and an empty ``?timezone=`` refused instead
   of meaning the default day like every other empty filter.
3. "This month" money in the life summary had no month end: a
   money entry dated next month (imported with its real date)
   was counted in this month's totals.
4. Goal/task edits journaled no undo — every neighbouring edit
   (life, calendar, automation, habit rename, email draft)
   journals one, so a mistyped goal/task edit was permanent.
5. Surrounding spaces on a real date/repeat choice refused
   (habit day, habit ``?today=``, calendar repeat ``freq``)
   while every neighbouring picker reads spaces as that choice.

Invariants re-checked: a briefing automation is born off and
refuses to run until switched on; a draft is never auto-sent;
undoing an automation delete brings it back switched off.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="raoe.db"):
    import asyncio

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


def _auth(client, username="raoe_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_briefing_wrong_shape_sections_refuse_plainly(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    for include in ([["calendar"]], [{"section": "calendar"}],
                    ["calendar", ["tasks"]], [None], [True]):
        refused = client.post("/api/automations", headers=h, json={
            "name": "Morning brief", "trigger": "daily@08:00",
            "action": "briefing", "config": {"include": include}})
        assert refused.status_code == 422, (include, refused.text)
    listed = client.get("/api/automations", headers=h).json()
    assert listed["total"] == 0  # nothing was saved
    # Spaces/case on a real section read as that section, like
    # every neighbouring picker; a repeat after cleaning refuses.
    made = client.post("/api/automations", headers=h, json={
        "name": "Morning brief", "trigger": "daily@08:00",
        "action": "briefing",
        "config": {"include": [" Calendar ", "TASKS"],
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    detail = client.get(
        f"/api/automations/{made.json()['id']}", headers=h).json()
    assert detail["enabled"] is False  # born off
    assert detail["config"]["include"] == ["calendar", "tasks"]
    refused = client.post(
        f"/api/automations/{made.json()['id']}/run",
        headers=h, json={})
    assert refused.status_code == 409, refused.text  # never auto-runs
    dup = client.post("/api/automations", headers=h, json={
        "name": "Dup", "trigger": "daily@08:00",
        "action": "briefing",
        "config": {"include": ["calendar", " calendar"]}})
    assert dup.status_code == 422, dup.text


def test_brief_today_timezone_spellings_and_empty(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    ist_today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    for query in ("timezone=India%20Standard%20Time",
                  "timezone=asia%2Fkolkata",
                  "timezone=%20Asia%2FKolkata%20",
                  "timezone=IST"):
        brief = client.get(f"/api/briefing/today?{query}", headers=h)
        assert brief.status_code == 200, (query, brief.text)
        assert brief.json()["timezone"] == "Asia/Kolkata", query
        assert brief.json()["date"] == ist_today.isoformat(), query
    # An empty filter is the default day, not a refusal.
    for query in ("timezone=", "timezone=%20%20"):
        brief = client.get(f"/api/briefing/today?{query}", headers=h)
        assert brief.status_code == 200, (query, brief.text)
        assert brief.json()["timezone"] == "UTC", query
    # A real unknown zone still refuses plainly.
    bad = client.get("/api/briefing/today?timezone=Kolkata-ish",
                     headers=h)
    assert bad.status_code == 422, bad.text


def test_life_summary_month_money_stops_at_month_end_ist(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    ist = ZoneInfo("Asia/Kolkata")
    today_ist = datetime.now(ist).date()
    next_month = (today_ist.replace(day=28) + timedelta(days=4)) \
        .replace(day=1)
    # Next month's money, imported with its real (future) date:
    # 00:30 IST on the 1st is still this month in UTC, so only a
    # real IST month end keeps it out of "this month".
    imported = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "total": 1,
        "entries": [{
            "kind": "expense", "title": "Next month rent",
            "amount": 999, "currency": "INR",
            "created_at": f"{next_month.isoformat()}T00:30:00+05:30",
            "updated_at": f"{next_month.isoformat()}T00:30:00+05:30",
        }]})
    assert imported.status_code == 201, imported.text
    made = client.post("/api/life/entries", headers=h, json={
        "kind": "expense", "title": "Groceries", "amount": 100,
        "currency": "INR"})
    assert made.status_code == 201, made.text
    summary = client.get(
        "/api/life/summary?tz_offset_minutes=330", headers=h)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["month"] == today_ist.strftime("%Y-%m")
    inr = next(b for b in body["month_money"]
               if b["currency"] == "INR")
    assert inr["expense"] == 100, body["month_money"]


def test_goal_and_task_edit_undo_restores_previous(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    goal_id = client.post("/api/goals", headers=h, json={
        "title": "Learn piano",
        "description": "One song"}).json()["id"]
    edited = client.patch(f"/api/goals/{goal_id}", headers=h, json={
        "title": "Learn guitar", "status": "active"})
    assert edited.status_code == 200, edited.text
    undo_id = edited.json().get("undo_journal_id")
    assert undo_id, edited.text
    # A newer edit is never overwritten by the older undo.
    newer = client.patch(f"/api/goals/{goal_id}", headers=h, json={
        "title": "Learn drums"})
    assert newer.status_code == 200, newer.text
    refused = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert refused.status_code in (409, 422), refused.text
    kept = client.get(f"/api/goals/{goal_id}", headers=h).json()
    assert kept["title"] == "Learn drums"
    # Undo the newer edit first, then the older one works.
    undone = client.post(
        f"/api/undo/{newer.json()['undo_journal_id']}",
        headers=h, json={})
    assert undone.status_code == 200, undone.text
    undone = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/goals/{goal_id}", headers=h).json()
    assert back["title"] == "Learn piano"
    assert back["status"] == "planned"
    assert back["description"] == "One song"
    # No change, no journal entry.
    same = client.patch(f"/api/goals/{goal_id}", headers=h, json={
        "title": "Learn piano"})
    assert same.status_code == 200, same.text
    assert not same.json().get("undo_journal_id")

    task_id = client.post(f"/api/goals/{goal_id}/tasks", headers=h,
                          json={"title": "Practise",
                                "priority": "high"}).json()["id"]
    edited = client.patch(f"/api/tasks/{task_id}", headers=h, json={
        "title": "Practise scales", "priority": "low",
        "status": "in_progress"})
    assert edited.status_code == 200, edited.text
    undo_id = edited.json().get("undo_journal_id")
    assert undo_id, edited.text
    undone = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/tasks/{task_id}", headers=h).json()
    assert back["title"] == "Practise"
    assert back["priority"] == "high"
    assert back["status"] == "backlog"


def test_spaces_on_real_date_and_repeat_choices(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    habit_id = client.post("/api/everyday/habits", headers=h,
                           json={"title": "Walk"}).json(
                               )["habit"]["id"]
    utc_today = datetime.now(ZoneInfo("UTC")).date()
    ticked = client.post(f"/api/everyday/habits/{habit_id}/check",
                         headers=h,
                         json={"day": f" {utc_today.isoformat()} "})
    assert ticked.status_code == 200, ticked.text
    assert ticked.json()["habit"]["checked_today"] is True
    listed = client.get(
        f"/api/everyday/habits?today=%20{utc_today.isoformat()}%20",
        headers=h)
    assert listed.status_code == 200, listed.text
    assert listed.json()["habits"][0]["checked_today"] is True

    made = client.post("/api/calendar/events", headers=h, json={
        "title": "Standup",
        "starts_at": "2027-01-04T09:00:00",
        "ends_at": "2027-01-04T09:30:00",
        "timezone": "Asia/Kolkata",
        "recurrence": {"freq": " Daily "}})
    assert made.status_code == 201, made.text
    assert made.json()["recurrence"]["freq"] == "daily"


def test_undo_automation_delete_restores_off_and_draft_unsent(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = client.post("/api/automations", headers=h, json={
        "name": "Morning brief", "trigger": "daily@08:00",
        "action": "briefing", "enabled": True,
        "config": {"include": ["calendar"],
                   "timezone": "Asia/Kolkata"}}).json()["id"]
    deleted = client.delete(f"/api/automations/{auto_id}",
                            headers=h)
    assert deleted.status_code == 200, deleted.text
    undone = client.post(
        f"/api/undo/{deleted.json()['undo_journal_id']}",
        headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/automations/{auto_id}", headers=h)
    assert back.status_code == 200, back.text
    assert back.json()["enabled"] is False  # undo restores OFF
    refused = client.post(f"/api/automations/{auto_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text

    draft = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "Hi",
        "body": "Body"})
    assert draft.status_code == 201, draft.text
    assert draft.json()["status"] == "draft"  # never auto-sent
    refused = client.post(
        f"/api/email/drafts/{draft.json()['id']}/send",
        headers=h, json={})
    assert refused.status_code == 422, refused.text
