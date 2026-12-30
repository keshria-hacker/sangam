"""G3 lane — calendar/tasks/life + email safety labels.

Browser journeys (desktop + 390px, Asia/Kolkata) found: life
entries (task/money) and habits could not be edited/renamed in
the UI (delete + recreate, losing history); habit "today" was
the UTC date, so an IST user after midnight ticked yesterday;
life reminders only notified on a manual button press; the
email send confirmation appeared even when sending was
impossible (no account) and never named Cc recipients; draft
rows showed raw status/source codes. These tests pin the fixes.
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


def _client(tmp_path, monkeypatch, name="g3.db"):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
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
    return TestClient(create_app())


def _auth(client, username="g3_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    if resp.status_code != 201:
        # Registration closes after the first account; seed the
        # second user directly (same pattern as test_p17).
        import secrets

        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User

        async def _seed():
            salt = secrets.token_hex(16)
            async with AsyncSessionLocal() as db:
                db.add(User(username=username, password_salt=salt,
                            password_hash=_hash_password(
                                creds["password"], salt)))
                await db.commit()

        asyncio.run(_seed())
        resp = client.post("/api/auth/login", json=creds)
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_habit_rename_keeps_streak_and_history(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    habit = client.post("/api/everyday/habits", headers=h,
                        json={"title": "Morning walk"}).json()["habit"]
    client.post(f"/api/everyday/habits/{habit['id']}/check",
                headers=h, json={})
    r = client.patch(f"/api/everyday/habits/{habit['id']}", headers=h,
                     json={"title": "Evening walk"})
    assert r.status_code == 200, r.text
    renamed = r.json()["habit"]
    assert renamed["title"] == "Evening walk"
    assert renamed["checked_today"] is True
    assert renamed["streak"] == 1
    assert renamed["total_checkins"] == 1
    # Blank name and another account are refused plainly.
    r = client.patch(f"/api/everyday/habits/{habit['id']}", headers=h,
                     json={"title": "   "})
    assert r.status_code == 422
    h2 = _auth(client, "g3_other")
    r = client.patch(f"/api/everyday/habits/{habit['id']}", headers=h2,
                     json={"title": "Stolen"})
    assert r.status_code == 404


def test_habit_today_is_the_users_local_day(tmp_path, monkeypatch):
    """IST after midnight: local date = UTC date + 1. That tick
    is today, not a rejected 'future' day, and the list agrees."""
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    habit = client.post("/api/everyday/habits", headers=h,
                        json={"title": "Read"}).json()["habit"]
    ist_today = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
    r = client.post(f"/api/everyday/habits/{habit['id']}/check",
                    headers=h, json={"day": ist_today})
    assert r.status_code == 200, r.text
    assert r.json()["habit"]["checked_today"] is True
    assert r.json()["habit"]["streak"] == 1
    listed = client.get(f"/api/everyday/habits?today={ist_today}",
                        headers=h).json()["habits"]
    assert listed[0]["checked_today"] is True
    # A date that cannot be any timezone's today is refused.
    far = (datetime.now(UTC).date() + timedelta(days=30)).isoformat()
    assert client.get(f"/api/everyday/habits?today={far}",
                      headers=h).status_code == 422
    assert client.post(f"/api/everyday/habits/{habit['id']}/check",
                       headers=h,
                       json={"day": far}).status_code == 422


def test_life_entry_edit_contract_and_summary_timezone(tmp_path,
                                                       monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    entry = client.post("/api/life/entries", headers=h, json={
        "kind": "expense", "title": "Groceries", "amount": 450.5,
    }).json()["entry"]
    r = client.patch(f"/api/life/entries/{entry['id']}", headers=h,
                     json={"title": "Groceries edited", "amount": 500})
    assert r.status_code == 200, r.text
    assert r.json()["entry"]["title"] == "Groceries edited"
    assert r.json()["entry"]["amount"] == 500
    # The editor clears a due date by sending an empty string.
    task = client.post("/api/life/entries", headers=h, json={
        "kind": "reminder", "title": "Pay bill",
        "due_at": "2026-12-27T13:00:00Z"}).json()["entry"]
    r = client.patch(f"/api/life/entries/{task['id']}", headers=h,
                     json={"due_at": ""})
    assert r.json()["entry"]["due_at"] is None
    # IST month label follows the user's calendar.
    summary = client.get("/api/life/summary?tz_offset_minutes=330",
                         headers=h).json()
    ist_now = datetime.now(UTC) + timedelta(minutes=330)
    assert summary["month"] == ist_now.strftime("%Y-%m")
    assert summary["month_money"][0]["expense"] == 500
    assert client.get("/api/life/summary?tz_offset_minutes=99999",
                      headers=h).status_code == 422


def test_due_life_reminder_notifies_once(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    client.post("/api/life/entries", headers=h, json={
        "kind": "reminder", "title": "Water plants", "due_at": past})
    first = client.post("/api/life/reminders/notify-due",
                        headers=h, json={}).json()
    second = client.post("/api/life/reminders/notify-due",
                         headers=h, json={}).json()
    assert first == {"ok": True, "due": 1, "notified": 1}
    assert second == {"ok": True, "due": 1, "notified": 0}
    # The every-minute loop runs the same helper for all accounts,
    # so the manual button is no longer the only path.
    loop = (_ROOT / "mainfiles/backend/calendar_events.py").read_text(
        encoding="utf-8")
    assert "notify_due_life_reminders(db, limit=500)" in loop


def test_draft_list_names_cc_for_send_approval(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "cc": ["copy@example.com"],
        "subject": "Hello", "body": "Namaste"})
    assert r.status_code in (200, 201), r.text
    drafts = client.get("/api/email/drafts", headers=h).json()["drafts"]
    assert drafts[0]["status"] == "draft"  # never auto-sent
    assert drafts[0]["cc"] == ["copy@example.com"]


def test_frontend_labels_and_edit_affordances():
    life = (FE / "calendar/life.js").read_text(encoding="utf-8")
    calendar = (FE / "calendar/calendar.js").read_text(encoding="utf-8")
    email = (FE / "email/email.js").read_text(encoding="utf-8")
    # Edit/rename exist; habit day + summary offset come from device.
    assert "data-life-edit" in life and "Save changes" in life
    assert "data-ev-habit-rename" in life
    assert "localToday()" in life
    assert "tz_offset_minutes=${-new Date().getTimezoneOffset()}" in life
    assert "automatically\n      while Sangam is running" in life
    assert "while Sangam is running" in calendar
    # Email: plain safety labels, no impossible-send approval.
    assert "Saving a draft never sends it" in email
    assert "No account connected — draft only" in email
    assert "Draft — not sent" in email
    assert "AI draft — check it before sending" in email
    assert "Connect an email account first" in email
    assert "Nothing was sent." in email
    assert "copy to ${cc.join(', ')}" in email
