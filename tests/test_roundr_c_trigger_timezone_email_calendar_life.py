"""Round R lane C — automation triggers / calendar / life / email.

Real-Chromium journeys (desktop 1280 + phone 390, Asia/Kolkata)
found, each reproduced before fixing:

1. Cron triggers had no timezone at all: the form said
   "0 9 * * * means 9am every day", but the backend evaluated the
   code in world time (UTC), so an India-time owner got 2:30pm.
   The timezone now rides the trigger config like an automation's,
   the form fills in the person's own timezone for a new trigger
   (and a new automation), and the card names the zone. Existing
   triggers with no timezone keep firing in UTC, unchanged.
2. Copying an email draft kept the exact subject, leaving two
   identical rows; the copy is now "Copy of ...", still a draft,
   never sent.
3. Removing a calendar subscription asked a generic question and
   then said nothing; it now names the subscription, says plainly
   there is no undo (the private link is forgotten), and confirms
   the removal. Life summary said "1 shopping items open".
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
FE = _ROOT / "mainfiles/frontend/js/features"


def _client(tmp_path, monkeypatch, name="rrc.db"):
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


def _auth(client, username="rrc_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_next_cron_fire_reads_the_code_in_its_timezone():
    from backend.run_guardrails import next_cron_fire

    after = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
    # 9am India time is 03:30 world time; no timezone stays UTC.
    assert next_cron_fire("0 9 * * *", after, "Asia/Kolkata") == \
        datetime(2026, 12, 27, 3, 30, tzinfo=UTC)
    assert next_cron_fire("0 9 * * *", after) == \
        datetime(2026, 12, 27, 9, 0, tzinfo=UTC)
    assert next_cron_fire("0 9 * * *", after, "Not/AZone") == \
        datetime(2026, 12, 27, 9, 0, tzinfo=UTC)
    # A wall time inside the spring-forward gap never fires shifted:
    # 2:30am does not exist in New York on 2026-03-08, so the next
    # fire is 2:30am the following day (06:30 UTC, EDT).
    gap = next_cron_fire("30 2 * * *",
                         datetime(2026, 3, 8, 0, 0, tzinfo=UTC),
                         "America/New_York")
    assert gap == datetime(2026, 3, 9, 6, 30, tzinfo=UTC)


def test_cron_trigger_ist_born_off_and_labelled(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/run-triggers", headers=h, json={
        "name": "Morning trigger", "kind": "cron",
        "cron_expr": "0 9 * * *", "target_kind": "agent_task",
        "config": {"task": "Say namaste", "timezone": "Asia/Kolkata"}})
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["enabled"] is False  # born off, never auto-activates
    nxt = datetime.fromisoformat(body["next_fire_at"])
    if nxt.tzinfo is None:
        nxt = nxt.replace(tzinfo=UTC)
    # The next fire is 9:00 in India time, not 9:00 UTC.
    assert nxt.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%H:%M") \
        == "09:00"
    rows = client.get("/api/run-triggers", headers=h).json()["triggers"]
    assert rows[0]["timezone"] == "Asia/Kolkata"

    # An unknown timezone refuses plainly instead of silently
    # falling back to world time.
    bad = client.post("/api/run-triggers", headers=h, json={
        "name": "Bad zone", "kind": "cron", "cron_expr": "0 9 * * *",
        "target_kind": "agent_task",
        "config": {"task": "x", "timezone": "Kolkata-ish"}})
    assert bad.status_code == 422, bad.text
    assert "Asia/Kolkata" in bad.text

    # Editing the timezone recomputes the next fire in the new zone.
    edited = client.put(f"/api/run-triggers/{body['id']}", headers=h,
                        json={
                            "name": "Morning trigger", "kind": "cron",
                            "cron_expr": "0 9 * * *",
                            "target_kind": "agent_task",
                            "config": {"task": "Say namaste"},
                            "enabled": False})
    assert edited.status_code == 200, edited.text
    nxt = datetime.fromisoformat(edited.json()["next_fire_at"])
    if nxt.tzinfo is None:
        nxt = nxt.replace(tzinfo=UTC)
    assert nxt.strftime("%H:%M") == "09:00"  # back to world time


def test_draft_copy_is_named_and_never_sent(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "Monthly update",
        "body": "hello"})
    assert draft.status_code == 201, draft.text
    copy = client.post(
        f"/api/email/drafts/{draft.json()['id']}/duplicate",
        headers=h, json={})
    assert copy.status_code == 201, copy.text
    assert copy.json()["subject"] == "Copy of Monthly update"
    assert copy.json()["status"] == "draft"  # copied, never sent
    again = client.post(
        f"/api/email/drafts/{copy.json()['id']}/duplicate",
        headers=h, json={})
    assert again.json()["subject"] == "Copy of Monthly update"
    blank = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "", "body": ""})
    blank_copy = client.post(
        f"/api/email/drafts/{blank.json()['id']}/duplicate",
        headers=h, json={})
    assert blank_copy.json()["subject"] == ""


def test_frontend_timezone_and_plain_words_pins():
    ui = (FE / "automations/ui.js").read_text(encoding="utf-8")
    # New trigger/automation forms fill in the person's own zone;
    # editing keeps the stored one (never silently re-zones).
    assert "localTimezone()" in ui
    assert "isEdit ? (t.config?.timezone || '') : localTimezone()" in ui
    assert "isEdit ? (cfg.timezone || '') : localTimezone()" in ui
    assert "zoneLabel(t.timezone)" in ui
    assert "in the timezone below" in ui
    assert "Asia/Calcutta" in ui  # Chromium's name for the same zone
    calendar = (FE / "calendar/calendar.js").read_text(encoding="utf-8")
    assert "There is no undo" in calendar
    assert "paste the link again" in calendar
    life = (FE / "calendar/life.js").read_text(encoding="utf-8")
    assert "shopping item${" in life
