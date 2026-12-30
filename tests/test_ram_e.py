"""Round AM lane E — life/email/calendar/automation.

Judge probes (wrong-shape/misspelt/repeated keys, IST, born-off,
never-auto-send, undo restores off, paging totals, no silent cuts,
plain 422s) found, each reproduced before fixing:

1. A calendar window holding more than 1,000 occurrences was
   silently cut to 1,000: ``total`` said 1,000, ``has_more`` said
   false, and paging past 1,000 returned nothing — three daily
   India-time events over the allowed 400-day window lost their
   last weeks. A search (``q``) sent together with start/end
   silently ignored the dates, even unreadable ones.
2. Habits and goals/tasks never got the guards their neighbours
   have: an extra/misspelt body key, an unknown or repeated query
   key (``?confirm=false`` on a delete!) and a repeated JSON key
   all acted anyway; goals/tasks ``limit=0`` silently became 1;
   the habits list stated no total beside its 100-row cap.
3. A new email draft with ``account_id: ""`` (no account, as the
   edit path already reads it) died on a foreign-key conflict
   ("already exists…") instead of saving as an account-less
   draft; a spaces-only account and a wrong-shape account
   answered a misleading 404 / field-name jargon.

Invariants re-checked and already true: automations are born
off, a daily 9am Asia/Kolkata automation's next run is 9am IST,
undoing an automation edit restores it turned off, and a draft
is never auto-sent (send still needs the explicit confirm).
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="rame.db"):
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


def _auth(client, username="rame_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_calendar_window_total_honest_past_1000(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    for i in range(3):
        made = client.post("/api/calendar/events", headers=h, json={
            "title": f"Daily{i}",
            "starts_at": "2027-01-01T09:00:00",
            "ends_at": "2027-01-01T10:00:00",
            "timezone": "Asia/Kolkata",
            "recurrence": {"freq": "daily"}})
        assert made.status_code == 201, made.text
        # 9am India time, stored as 03:30 world time.
        assert made.json()["starts_at"] == "2027-01-01T03:30:00Z"
    window = ("start=2027-01-01T00:00:00Z"
              "&end=2028-02-04T00:00:00Z")
    whole = client.get(f"/api/calendar/events?{window}", headers=h)
    assert whole.status_code == 200, whole.text
    body = whole.json()
    # 399 days x 3 daily events: nothing silently cut.
    assert body["total"] == 1197, body["total"]
    assert len(body["events"]) == 1197
    assert body["has_more"] is False
    # Paging reaches past the old silent cap, totals exact.
    page = client.get(
        f"/api/calendar/events?{window}&limit=50&offset=1147",
        headers=h)
    assert page.status_code == 200, page.text
    assert page.json()["total"] == 1197
    assert len(page.json()["events"]) == 50
    assert page.json()["has_more"] is False
    page = client.get(
        f"/api/calendar/events?{window}&limit=50&offset=1100",
        headers=h)
    assert page.json()["has_more"] is True
    # Search together with dates refuses plainly instead of
    # silently ignoring the dates asked for.
    both = client.get(
        "/api/calendar/events?q=Daily0&start=garbage", headers=h)
    assert both.status_code == 422, both.text
    assert "search" in both.text.lower()
    # Ordinary search still works.
    found = client.get("/api/calendar/events?q=Daily0", headers=h)
    assert found.status_code == 200, found.text
    assert found.json()["total"] == 1


def test_habits_refuse_misspelt_repeated_and_unknown(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    extra = client.post("/api/everyday/habits", headers=h, json={
        "title": "Walk", "titel": "Run"})
    assert extra.status_code == 422, extra.text
    unknown_q = client.post("/api/everyday/habits?confirm=false",
                            headers=h, json={"title": "Swim"})
    assert unknown_q.status_code == 422, unknown_q.text
    repeated = client.post(
        "/api/everyday/habits",
        headers={**h, "Content-Type": "application/json"},
        content='{"title": "First", "title": "Second"}')
    assert repeated.status_code == 422, repeated.text
    assert client.get("/api/everyday/habits",
                      headers=h).json()["habits"] == []

    made = client.post("/api/everyday/habits", headers=h,
                       json={"title": "Walk"})
    assert made.status_code == 201, made.text
    habit_id = made.json()["habit"]["id"]
    listed = client.get("/api/everyday/habits", headers=h)
    assert listed.json()["total"] == 1
    assert listed.json()["has_more"] is False
    bad_list = client.get("/api/everyday/habits?todayy=2026-12-28",
                          headers=h)
    assert bad_list.status_code == 422, bad_list.text
    repeated_q = client.get(
        "/api/everyday/habits?today=2026-12-28&today=2026-12-27",
        headers=h)
    assert repeated_q.status_code == 422, repeated_q.text

    check_extra = client.post(
        f"/api/everyday/habits/{habit_id}/check", headers=h,
        json={"day": None, "done": True})
    assert check_extra.status_code == 422, check_extra.text
    check_q = client.post(
        f"/api/everyday/habits/{habit_id}/check?confirm=false",
        headers=h, json={})
    assert check_q.status_code == 422, check_q.text
    rename_extra = client.patch(
        f"/api/everyday/habits/{habit_id}", headers=h,
        json={"title": "Walk more", "extra": 1})
    assert rename_extra.status_code == 422, rename_extra.text
    # A delete carrying an unknown detail must not delete.
    refused = client.request(
        "DELETE", f"/api/everyday/habits/{habit_id}?confirm=false",
        headers=h)
    assert refused.status_code == 422, refused.text
    assert client.get("/api/everyday/habits",
                      headers=h).json()["total"] == 1
    # Ordinary flow still works: tick, rename, delete + undo.
    ticked = client.post(f"/api/everyday/habits/{habit_id}/check",
                         headers=h, json={})
    assert ticked.status_code == 200, ticked.text
    assert ticked.json()["habit"]["checked_today"] is True
    deleted = client.request(
        "DELETE", f"/api/everyday/habits/{habit_id}", headers=h)
    assert deleted.status_code == 200, deleted.text
    undone = client.post(
        f"/api/undo/{deleted.json()['undo_journal_id']}",
        headers=h, json={})
    assert undone.status_code == 200, undone.text
    assert client.get("/api/everyday/habits",
                      headers=h).json()["total"] == 1


def test_goals_tasks_refuse_misspelt_repeated_and_unknown(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    unknown_q = client.post("/api/goals?confirm=false", headers=h,
                            json={"title": "Learn piano"})
    assert unknown_q.status_code == 422, unknown_q.text
    repeated = client.post(
        "/api/goals",
        headers={**h, "Content-Type": "application/json"},
        content='{"title": "First", "title": "Second"}')
    assert repeated.status_code == 422, repeated.text
    assert client.get("/api/goals", headers=h).json()["total"] == 0
    # limit=0 refuses plainly like the neighbour lists.
    zero = client.get("/api/goals?limit=0", headers=h)
    assert zero.status_code == 422, zero.text
    assert "at least 1" in zero.text
    bad_list = client.get("/api/goals?limt=5", headers=h)
    assert bad_list.status_code == 422, bad_list.text
    bad_tasks = client.get("/api/tasks?open=true", headers=h)
    assert bad_tasks.status_code == 422, bad_tasks.text

    made = client.post("/api/goals", headers=h,
                       json={"title": "Learn piano"})
    assert made.status_code == 201, made.text
    goal_id = made.json()["id"]
    task_q = client.post(
        f"/api/goals/{goal_id}/tasks?confirm=false", headers=h,
        json={"title": "Practise scales"})
    assert task_q.status_code == 422, task_q.text
    task = client.post(f"/api/goals/{goal_id}/tasks", headers=h,
                       json={"title": "Practise scales"})
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]
    patch_q = client.patch(f"/api/tasks/{task_id}?confirm=false",
                           headers=h, json={"status": "done"})
    assert patch_q.status_code == 422, patch_q.text
    goal_patch_q = client.patch(
        f"/api/goals/{goal_id}?confirm=false", headers=h,
        json={"status": "done"})
    assert goal_patch_q.status_code == 422, goal_patch_q.text
    # Deletes carrying an unknown detail must not delete.
    for url in (f"/api/tasks/{task_id}?confirm=false",
                f"/api/goals/{goal_id}?confirm=false"):
        refused = client.request("DELETE", url, headers=h)
        assert refused.status_code == 422, refused.text
    assert client.get("/api/goals", headers=h).json()["total"] == 1
    assert client.get("/api/tasks?open_only=false",
                      headers=h).json()["total"] == 1
    # Ordinary flow still works.
    done = client.patch(f"/api/tasks/{task_id}", headers=h,
                        json={"status": "done"})
    assert done.status_code == 200, done.text
    assert client.get("/api/tasks", headers=h).json()["total"] == 0


def test_draft_empty_account_saves_never_auto_sends(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/email/drafts", headers=h, json={
        "account_id": "", "to": ["friend@example.com"],
        "subject": "Hello", "body": "Body"})
    assert made.status_code == 201, made.text
    assert made.json()["account_id"] is None
    assert made.json()["status"] == "draft"  # never auto-sent
    spaces = client.post("/api/email/drafts", headers=h, json={
        "account_id": "   ", "to": ["friend@example.com"],
        "subject": "Hello", "body": "Body"})
    assert spaces.status_code == 422, spaces.text
    assert "account" in spaces.text.lower()
    wrong_shape = client.post("/api/email/drafts", headers=h, json={
        "account_id": ["x"], "to": ["friend@example.com"],
        "subject": "Hello", "body": "Body"})
    assert wrong_shape.status_code == 422, wrong_shape.text
    assert "account_id" not in wrong_shape.json()["detail"]
    # Send still needs the explicit confirm first.
    refused = client.post(
        f"/api/email/drafts/{made.json()['id']}/send",
        headers=h, json={})
    assert refused.status_code == 422, refused.text
    # A negative page refuses in plain words, no field jargon.
    page = client.get("/api/email/drafts?offset=-1", headers=h)
    assert page.status_code == 422, page.text
    assert "offset" not in page.json()["detail"]


def test_automation_born_off_ist_undo_restores_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/automations", headers=h, json={
        "name": "Morning note", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "Namaste",
                   "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    auto_id = made.json()["id"]
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    assert detail["enabled"] is False  # born off
    nxt = datetime.fromisoformat(detail["next_run"])
    if nxt.tzinfo is None:
        nxt = nxt.replace(tzinfo=UTC)
    assert nxt.astimezone(
        ZoneInfo("Asia/Kolkata")).strftime("%H:%M") == "09:00"

    # Switch it on with an edit, edit again, then undo the
    # second edit: it comes back off for review, never live.
    on = client.put(f"/api/automations/{auto_id}", headers=h, json={
        "name": "Morning note", "trigger": "daily@09:00",
        "action": "chat", "enabled": True,
        "config": {"message": "Namaste",
                   "timezone": "Asia/Kolkata"}})
    assert on.status_code == 200, on.text
    edited = client.put(f"/api/automations/{auto_id}", headers=h,
                        json={
                            "name": "Morning note v2",
                            "trigger": "daily@09:00",
                            "action": "chat", "enabled": True,
                            "config": {"message": "Namaste again",
                                       "timezone": "Asia/Kolkata"}})
    assert edited.status_code == 200, edited.text
    undo_id = edited.json().get("undo_journal_id")
    assert undo_id, edited.text
    undone = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/automations/{auto_id}",
                      headers=h).json()
    assert back["name"] == "Morning note"
    assert back["enabled"] is False  # undo restores off
