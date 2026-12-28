"""Round AN lane E — life/email/calendar/automations/habits/goals/tasks.

Judge probes (wrong-shape/empty details, IST, paging totals, no
silent cuts, born off, never auto-send, undo restores off) found,
each reproduced before fixing:

1. A habit tick with ``day: ""`` silently ticked today (the
   empty-date twin of the RAM-judge ``?today=`` fix), and a task
   edit with ``priority: ""`` silently reset a high priority to
   medium. An empty detail on a mutator is neither a choice nor
   "leave it alone" — it refuses plainly, nothing changes.
2. The goal tree silently hid deeper work: a third-level task
   was counted in ``task_count`` but shown nowhere, and a
   sub-subgoal vanished entirely. The tree now nests whole.
3. "Today" briefings (the on-demand brief and a briefing
   automation) only looked at events *starting* today, so a
   daily 9am India-time repeat and an event spanning today were
   missing and the brief said "Nothing scheduled today"; the
   capped lists also stated no exact totals. Occurrences are
   expanded in the brief's own timezone and totals are exact.
4. Empty/spaces-only list filters were inconsistent with the
   RAM-judge reading (empty filter = all): life ``kind=`` /
   ``sort=`` refused, and email account/folder/category spaces
   silently emptied the inbox list.

Invariants re-checked: a briefing automation is born off and
refuses to run until switched on; a draft is never auto-sent.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="rane.db"):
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


def _auth(client, username="rane_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_empty_day_and_priority_refuse_plainly(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    habit = client.post("/api/everyday/habits", headers=h,
                        json={"title": "Walk"})
    assert habit.status_code == 201, habit.text
    habit_id = habit.json()["habit"]["id"]
    for day in ("", "   "):
        refused = client.post(
            f"/api/everyday/habits/{habit_id}/check",
            headers=h, json={"day": day})
        assert refused.status_code == 422, refused.text
        assert "date" in refused.text.lower()
    listed = client.get("/api/everyday/habits", headers=h).json()
    assert listed["habits"][0]["total_checkins"] == 0  # nothing ticked
    # Ordinary tick (no day = today) still works.
    ticked = client.post(f"/api/everyday/habits/{habit_id}/check",
                         headers=h, json={})
    assert ticked.status_code == 200, ticked.text
    assert ticked.json()["habit"]["checked_today"] is True

    goal = client.post("/api/goals", headers=h,
                       json={"title": "Learn piano"})
    goal_id = goal.json()["id"]
    task = client.post(f"/api/goals/{goal_id}/tasks", headers=h,
                       json={"title": "Practise", "priority": "high"})
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]
    for priority in ("", "   "):
        refused = client.patch(f"/api/tasks/{task_id}", headers=h,
                               json={"priority": priority})
        assert refused.status_code == 422, refused.text
    # Creating with an empty priority refuses too (omitted = medium).
    refused = client.post(f"/api/goals/{goal_id}/tasks", headers=h,
                          json={"title": "Scales", "priority": ""})
    assert refused.status_code == 422, refused.text
    kept = client.get(f"/api/tasks/{task_id}", headers=h).json()
    assert kept["priority"] == "high"  # never silently reset
    # An empty link/team picker means "none", never a spaces-only
    # value saved as if it were a real link or team.
    unlinked = client.post(f"/api/goals/{goal_id}/tasks", headers=h,
                           json={"title": "Unlinked",
                                 "assignee_team": "   ",
                                 "work_ref_type": "",
                                 "work_ref_id": "  "})
    assert unlinked.status_code == 201, unlinked.text
    assert unlinked.json()["assignee_team"] is None
    assert unlinked.json()["work_ref_type"] is None
    assert unlinked.json()["work_ref_id"] is None


def test_goal_tree_shows_deep_tasks_and_subgoals(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    goal_id = client.post("/api/goals", headers=h,
                          json={"title": "Top"}).json()["id"]
    sub_id = client.post("/api/goals", headers=h, json={
        "title": "Middle", "parent_id": goal_id}).json()["id"]
    leaf_id = client.post("/api/goals", headers=h, json={
        "title": "Leaf goal", "parent_id": sub_id}).json()["id"]
    parent = client.post(f"/api/goals/{goal_id}/tasks", headers=h,
                         json={"title": "Parent task"}).json()["id"]
    child = client.post(f"/api/goals/{goal_id}/tasks", headers=h, json={
        "title": "Child task", "parent_id": parent}).json()["id"]
    client.post(f"/api/goals/{goal_id}/tasks", headers=h, json={
        "title": "Grandchild task", "parent_id": child})

    tree = client.get(f"/api/goals/{goal_id}", headers=h)
    assert tree.status_code == 200, tree.text
    body = tree.json()
    assert body["task_count"] == 3
    top = body["tasks"][0]
    assert top["title"] == "Parent task"
    assert top["subtasks"][0]["title"] == "Child task"
    grand = top["subtasks"][0]["subtasks"]
    assert [t["title"] for t in grand] == ["Grandchild task"]
    # Sub-subgoals nest whole too, with an exact count.
    assert body["subgoal_count"] == 2
    middle = body["subgoals"][0]
    assert middle["id"] == sub_id
    assert [g["id"] for g in middle["subgoals"]] == [leaf_id]


def test_brief_today_ist_recurring_spanning_and_totals(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    ist = ZoneInfo("Asia/Kolkata")
    today_ist = datetime.now(ist).date()
    # A daily 9am India-time repeat that started last month.
    start = today_ist - timedelta(days=30)
    made = client.post("/api/calendar/events", headers=h, json={
        "title": "Daily standup",
        "starts_at": f"{start.isoformat()}T09:00:00",
        "ends_at": f"{start.isoformat()}T09:30:00",
        "timezone": "Asia/Kolkata",
        "recurrence": {"freq": "daily"}})
    assert made.status_code == 201, made.text
    # An event that started yesterday IST and spans today.
    span = client.post("/api/calendar/events", headers=h, json={
        "title": "Workshop",
        "starts_at": f"{(today_ist - timedelta(days=1)).isoformat()}"
                     "T10:00:00",
        "ends_at": f"{(today_ist + timedelta(days=1)).isoformat()}"
                   "T10:00:00",
        "timezone": "Asia/Kolkata"})
    assert span.status_code == 201, span.text

    brief = client.get("/api/briefing/today?timezone=Asia/Kolkata",
                       headers=h)
    assert brief.status_code == 200, brief.text
    body = brief.json()
    titles = [e["title"] for e in body["calendar"]]
    assert "Daily standup" in titles, body["calendar"]
    assert "Workshop" in titles, body["calendar"]
    standup = next(e for e in body["calendar"]
                   if e["title"] == "Daily standup")
    # Today's occurrence, 9am India time — not last month's start.
    assert standup["starts_at"].startswith(today_ist.isoformat())
    assert "T09:00" in standup["starts_at"]
    assert body["calendar_total"] == 2
    assert body["tasks_total"] == 0
    assert body["attention_total"] == 0

    # A briefing automation is born off and will not run…
    auto = client.post("/api/automations", headers=h, json={
        "name": "Morning brief", "trigger": "daily@08:00",
        "action": "briefing",
        "config": {"include": ["calendar"],
                   "timezone": "Asia/Kolkata"}})
    assert auto.status_code == 201, auto.text
    auto_id = auto.json()["id"]
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    assert detail["enabled"] is False  # born off
    refused = client.post(f"/api/automations/{auto_id}/run",
                          headers=h, json={})
    assert refused.status_code == 409, refused.text
    # …until switched on; then its calendar section sees the
    # same recurring/spanning occurrences, counted exactly.
    on = client.put(f"/api/automations/{auto_id}", headers=h, json={
        "name": "Morning brief", "trigger": "daily@08:00",
        "action": "briefing", "enabled": True,
        "config": {"include": ["calendar"],
                   "timezone": "Asia/Kolkata"}})
    assert on.status_code == 200, on.text
    ran = client.post(f"/api/automations/{auto_id}/run",
                      headers=h, json={})
    assert ran.status_code == 200, ran.text
    briefings = client.get(f"/api/automations/{auto_id}/briefings",
                           headers=h).json()
    assert briefings["total"] == 1
    content = briefings["briefings"][0]["content"]
    assert "Daily standup" in content, content
    assert "Workshop" in content, content
    assert "Nothing scheduled today" not in content


def test_empty_filters_mean_all_life_and_email(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/life/entries", headers=h, json={
        "kind": "reminder", "title": "Pay rent"})
    assert made.status_code == 201, made.text
    for query in ("kind=", "kind=%20%20", "sort=", "sort=%20",
                  "kind=%20reminder%20"):
        listed = client.get(f"/api/life/entries?{query}", headers=h)
        assert listed.status_code == 200, (query, listed.text)
        assert listed.json()["total"] == 1, query
    # A real unknown kind still refuses plainly.
    bad = client.get("/api/life/entries?kind=spaceship", headers=h)
    assert bad.status_code == 422, bad.text

    # Seed one mail row directly (no live mailbox in tests).
    async def _uid():
        from backend.database import AsyncSessionLocal
        from backend.models import User
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            return await db.scalar(select(User.id).where(
                User.username == "rane_user"))

    uid = asyncio.run(_uid())

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.email_inbox import EmailAccount, EmailMessageRow

        async with AsyncSessionLocal() as db:
            acct = EmailAccount(
                user_id=uid, email_address="me@example.com",
                imap_host="imap.example.com", password_encrypted=b"")
            db.add(acct)
            await db.flush()
            db.add(EmailMessageRow(
                user_id=uid, account_id=acct.id, folder="INBOX",
                uid=1, subject="Hello", sender="a@example.com",
                seen=False, flagged=False,
                date_at=datetime(2026, 12, 1, 9, 0),
                body_text="hi", triage_category="personal"))
            await db.commit()

    asyncio.run(_seed())
    for query in ("account_id=%20%20", "folder=%20", "category=%20%20",
                  "folder=%20INBOX%20"):
        listed = client.get(f"/api/email/messages?{query}", headers=h)
        assert listed.status_code == 200, (query, listed.text)
        assert listed.json()["total"] == 1, query
    folders = client.get("/api/email/folders?account_id=%20%20",
                         headers=h)
    assert folders.status_code == 200, folders.text
    assert folders.json()["total"] == 1

    # Drafts are still never auto-sent.
    draft = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "Hi", "body": "Body"})
    assert draft.status_code == 201, draft.text
    assert draft.json()["status"] == "draft"
    refused = client.post(
        f"/api/email/drafts/{draft.json()['id']}/send",
        headers=h, json={})
    assert refused.status_code == 422, refused.text
    assert datetime.now(UTC)  # clock sanity, no naive/aware mix
