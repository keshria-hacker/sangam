"""Round AF lane E — life/email/calendar/automation no-silent-change.

Reproduce-first hunt on the RAE seam found the same family still
open beside the RAE-E fixes: an explicit empty calendar timezone
silently became UTC (a 9am India event moved), a naive skipped
date inside a repeat rule was read as UTC instead of the event's
own timezone (the occurrence still happened), "every 0 days" /
"every 999 days" silently saved as a one-off, a misspelt repeat
or check key was silently dropped, and a calendar subscription
asked to stay off was born on and synced anyway; an .ics title
past the cap was silently cut, a 90-second reminder silently
became one minute, and extra reminders vanished unreported; a
life import row with due_at:"" silently lost its date and the
life tool dropped/crashed on a wrong-shape due date; bulk mail
triage stopped at 500 with no word and an empty account/folder
silently widened to all mail, a blank attachment name or bogus
attachment type was silently renamed/retyped, and a reply draft
silently dropped the quoted tail; IST was refused for
automations/triggers while the calendar reads it as India time,
the automation tool had no timezone at all (9am fired 2:30pm
India) and silently cut long names, trigger refusals echoed raw
field words, and the calendar/email tools silently dropped
wrong-shape end/repeat/reminder/reply shapes. Email still never
auto-sends and automations/triggers are still born off.
"""
from __future__ import annotations

import asyncio
import base64
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="raf_e.db"):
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
    return TestClient(create_app(), raise_server_exceptions=False)


def _auth(client, username="raf_e_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _owner_id():
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async def _get():
        async with AsyncSessionLocal() as db:
            return (await db.execute(
                select(User.id))).scalars().first()

    return asyncio.run(_get())


def test_calendar_timezone_exdates_and_subscription_off(
        tmp_path, monkeypatch):
    import backend.api_routes.calendar_routes as cal_routes

    synced = []

    async def _fake_sync(db, sub):
        synced.append(sub.id)
        return {"ok": True, "imported": 0, "updated": 0,
                "removed": 0, "skipped": 0, "unsupported": []}

    monkeypatch.setattr(cal_routes, "sync_subscription", _fake_sync)
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    base = {"title": "Class", "timezone": "Asia/Kolkata",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T10:00:00"}

    # An explicit empty timezone is not a choice of UTC: it
    # refuses plainly on create and on edit, and the stored
    # India time does not move.
    for payload in ({**base, "timezone": ""},
                    {**base, "timezone": "   "}):
        r = client.post("/api/calendar/events", headers=h,
                        json=payload)
        assert r.status_code == 422, r.text
    r = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": {
            "freq": "weekly", "by_weekday": [0],
            # Naive skipped date = 9am in the event's own
            # timezone (03:30 UTC), like the skip route.
            "exdates": ["2027-01-11T09:00:00"]}})
    assert r.status_code == 201, r.text
    event = r.json()
    assert event["starts_at"] == "2027-01-04T03:30:00Z"
    assert event["recurrence"]["exdates"] == ["2027-01-11T03:30:00Z"]
    window = client.get("/api/calendar/events", headers=h, params={
        "start": "2027-01-01T00:00:00Z",
        "end": "2027-01-20T00:00:00Z"}).json()
    starts = [e["occurrence_start"] for e in window["events"]]
    assert "2027-01-11T03:30:00Z" not in starts
    assert "2027-01-18T03:30:00Z" in starts

    r = client.put(f"/api/calendar/events/{event['id']}",
                   headers=h, json={"timezone": ""})
    assert r.status_code == 422, r.text
    got = client.get(f"/api/calendar/events/{event['id']}",
                     headers=h).json()
    assert got["timezone"] == "Asia/Kolkata"
    assert got["starts_at"] == "2027-01-04T03:30:00Z"

    # Impossible plain-words repeats and misspelt repeat keys
    # refuse instead of silently saving a different repeat.
    for recurrence in ("every 0 days", "every 999 days",
                       {"freq": "weekly", "weekdays": [0]},
                       {"freq": "daily", "untill": "2027-02-01"}):
        r = client.post("/api/calendar/events", headers=h,
                        json={**base, "recurrence": recurrence})
        assert r.status_code == 422, (recurrence, r.text)

    # A subscription asked to stay off is born off and is not
    # synced; a wrong-shape switch refuses plainly.
    r = client.post("/api/calendar/subscriptions", headers=h, json={
        "url": "https://example.com/cal.ics", "name": "Work",
        "enabled": "false"})
    assert r.status_code == 422, r.text
    r = client.post("/api/calendar/subscriptions", headers=h, json={
        "url": "https://example.com/cal.ics", "name": "Work",
        "enabled": False})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    assert synced == []
    subs = client.get("/api/calendar/subscriptions",
                      headers=h).json()["subscriptions"]
    assert [s["enabled"] for s in subs] == [False]

    # .ics import: an over-long title is skipped and counted,
    # never silently cut; a 90-second reminder and reminders
    # past the cap are reported in plain words, not changed
    # or dropped silently.
    alarms = "".join(
        "BEGIN:VALARM\nACTION:DISPLAY\n"
        f"TRIGGER:-PT{minutes}M\nEND:VALARM\n"
        for minutes in (5, 10, 15, 30, 60, 120))
    ics = (
        "BEGIN:VCALENDAR\nVERSION:2.0\n"
        "BEGIN:VEVENT\nUID:long@example.com\n"
        f"SUMMARY:{'x' * 201}\n"
        "DTSTART:20270104T033000Z\nDTEND:20270104T043000Z\n"
        "END:VEVENT\n"
        "BEGIN:VEVENT\nUID:ok@example.com\nSUMMARY:Dentist\n"
        "DTSTART:20270105T033000Z\nDTEND:20270105T043000Z\n"
        "BEGIN:VALARM\nACTION:DISPLAY\nTRIGGER:-PT90S\n"
        "END:VALARM\n"
        f"{alarms}"
        "END:VEVENT\nEND:VCALENDAR\n")
    r = client.post("/api/calendar/import", headers=h,
                    json={"ics_text": ics})
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == 1, r.json()
    assert r.json()["skipped"] == 1, r.json()
    assert r.json()["unsupported"], r.json()
    window = client.get("/api/calendar/events", headers=h, params={
        "start": "2027-01-01T00:00:00Z",
        "end": "2027-01-20T00:00:00Z"}).json()
    dentist = [e for e in window["events"]
               if e["title"] == "Dentist"]
    assert dentist and dentist[0]["reminder_minutes"] == [
        5, 10, 15, 30, 60]


def test_life_import_and_tool_shapes(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # due_at:"" in an import row is unreadable and counted,
    # never imported with the date silently dropped.
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "entries": [
            {"kind": "reminder", "title": "Bad due",
             "due_at": ""},
            {"kind": "reminder", "title": "Bad created",
             "created_at": ""},
            {"kind": "reminder", "title": "Call school"}]})
    assert r.status_code == 201, r.text
    assert r.json() == {"imported": 1, "skipped_duplicates": 0,
                        "skipped_invalid": 2}

    # The agent tool refuses a wrong-shape due date plainly
    # instead of dropping it or crashing; nothing is saved.
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import add_life_entry_handler

    token = tool_owner_id.set(_owner_id())
    try:
        for due_at in (False, 0, ["2027-01-04T09:00:00"]):
            out = asyncio.run(add_life_entry_handler(
                "reminder", "Call bank", due_at=due_at))
            assert "error" in out, (due_at, out)
    finally:
        tool_owner_id.reset(token)
    entries = client.get("/api/life/entries", headers=h).json()
    assert [e["title"] for e in entries["entries"]] == [
        "Call school"]


def test_email_triage_attachments_and_reply_tail(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # More untriaged mail than one batch: every message is
    # triaged and the count is exact. An empty account/folder
    # refuses instead of silently widening to all mail.
    from backend.database import AsyncSessionLocal
    from backend.email_inbox import EmailAccount, EmailMessageRow

    owner_id = _owner_id()

    async def _seed():
        async with AsyncSessionLocal() as db:
            db.add(EmailAccount(
                id="acct-raf", user_id=owner_id,
                email_address="me@example.com",
                password_encrypted=b"x",
                imap_host="imap.example.com"))
            for i in range(505):
                db.add(EmailMessageRow(
                    id=f"rafmsg{i:04d}", user_id=owner_id,
                    account_id="acct-raf", folder="INBOX", uid=i,
                    subject=f"Invoice {i}", sender="a@example.com",
                    body_text="Please pay the invoice."))
            await db.commit()

    asyncio.run(_seed())
    for payload in ({"account_id": "", "all": True},
                    {"folder": "", "all": True}):
        r = client.post("/api/email/triage", headers=h,
                        json=payload)
        assert r.status_code == 422, (payload, r.text)
    r = client.post("/api/email/triage", headers=h,
                    json={"all": True})
    assert r.status_code == 200, r.text
    assert r.json() == {"triaged": 505}

    # A blank attachment name or a bogus attachment type
    # refuses plainly; the file is never silently renamed or
    # retyped, and nothing is sent.
    b64 = base64.b64encode(b"hello").decode()
    for attachment in (
            {"filename": "", "content_b64": b64},
            {"filename": "   ", "content_b64": b64},
            {"filename": "x.pdf", "content_type": "not a type",
             "content_b64": b64},
            {"filename": "x.pdf", "content_type": "",
             "content_b64": b64}):
        r = client.post("/api/email/drafts", headers=h, json={
            "to": ["a@example.com"], "subject": "s", "body": "b",
            "attachments": [attachment]})
        assert r.status_code == 422, (attachment, r.text)
    assert client.get("/api/email/drafts",
                      headers=h).json()["drafts"] == []

    # A reply draft over a long mail says plainly that the
    # quoted tail was left out; it stays a draft, never sent.
    async def _seed_long():
        async with AsyncSessionLocal() as db:
            db.add(EmailMessageRow(
                id="rafmsglong", user_id=owner_id,
                account_id="acct-raf", folder="INBOX", uid=9999,
                subject="Long thread", sender="a@example.com",
                body_text="\n".join(
                    f"line {i}" for i in range(100))))
            await db.commit()

    asyncio.run(_seed_long())
    r = client.post("/api/email/messages/rafmsglong/reply-draft",
                    headers=h, json={})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "draft"
    assert "left out" in (r.json().get("note") or ""), r.json()

    # The draft tool refuses a wrong-shape reply link instead
    # of silently dropping the threading.
    from backend.auth import tool_owner_id
    from backend.tools.builtin import email_create_draft_handler

    token = tool_owner_id.set(_owner_id())
    try:
        out = asyncio.run(email_create_draft_handler(
            ["a@example.com"], "s", "b", reply_to_message_id=False))
        assert "error" in out, out
    finally:
        tool_owner_id.reset(token)


def test_automation_trigger_ist_and_tool_shapes(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # IST means India time for automations and triggers too,
    # stored plainly as Asia/Kolkata: 9am India is 03:30 UTC.
    # Both are born off.
    r = client.post("/api/automations", headers=h, json={
        "name": "Morning", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "hi", "timezone": "IST"}})
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]
    got = client.get(f"/api/automations/{auto_id}",
                     headers=h).json()
    assert got["enabled"] is False
    assert got["config"]["timezone"] == "Asia/Kolkata"
    assert got["next_run"][11:16] == "03:30"

    # A misspelt check key refuses instead of silently
    # becoming a plain changed-check.
    r = client.post("/api/automations", headers=h, json={
        "name": "Watch", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "hi", "check": {
            "kind": "internal", "source": "tasks",
            "compar": "contains", "threshold": "done"}}})
    assert r.status_code == 422, r.text

    r = client.post("/api/run-triggers", headers=h, json={
        "name": "Morning trigger", "kind": "cron",
        "cron_expr": "0 9 * * *", "target_kind": "automation",
        "target_id": auto_id, "config": {"timezone": "IST"}})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    assert r.json()["config"]["timezone"] == "Asia/Kolkata"
    assert r.json()["next_fire_at"][11:16] == "03:30"

    # Trigger refusals are plain words, never raw field names
    # or an echo of what was typed.
    r = client.post("/api/run-triggers", headers=h, json={
        "name": "Bad", "kind": "bogusXYZ",
        "target_kind": "automation", "target_id": auto_id,
        "config": {}})
    assert r.status_code == 422, r.text
    assert "bogusXYZ" not in r.text
    assert "Invalid trigger kind" not in r.text

    # The automation tool takes a timezone (9am India, born
    # off) and refuses a too-long name instead of cutting it.
    from backend.auth import tool_owner_id
    from backend.tools.feature_tools import (
        create_automation_handler, update_automation_handler)

    token = tool_owner_id.set(_owner_id())
    try:
        out = asyncio.run(create_automation_handler(
            "Tool morning", "daily@09:00", "hi",
            timezone="IST"))
        assert out.get("ok") is True, out
        assert out["automation"]["enabled"] is False
        assert out["automation"]["next_run"][11:16] == "03:30"
        tool_auto_id = out["automation"]["id"]
        out = asyncio.run(create_automation_handler(
            "x" * 201, "daily@09:00", "hi"))
        assert "error" in out, out
        out = asyncio.run(update_automation_handler(
            tool_auto_id, name="y" * 201))
        assert "error" in out, out
    finally:
        tool_owner_id.reset(token)
    got = client.get(f"/api/automations/{tool_auto_id}",
                     headers=h).json()
    assert got["name"] == "Tool morning"
    assert got["config"]["timezone"] == "Asia/Kolkata"
    assert got["enabled"] is False

    # The calendar tool refuses wrong-shape end/repeat/
    # reminder shapes instead of silently dropping them.
    from backend.tools.builtin import calendar_create_event_handler

    token = tool_owner_id.set(_owner_id())
    try:
        for kwargs in ({"ends_at": False},
                       {"recurrence_freq": False},
                       {"reminder_minutes": False},
                       {"timezone": ""}):
            out = asyncio.run(calendar_create_event_handler(
                "Dentist", "2027-01-04T09:00:00",
                **{"timezone": "Asia/Kolkata", **kwargs}))
            assert "error" in out, (kwargs, out)
    finally:
        tool_owner_id.reset(token)
    window = client.get("/api/calendar/events", headers=h, params={
        "start": "2027-01-01T00:00:00Z",
        "end": "2027-01-20T00:00:00Z"}).json()
    assert window["events"] == []
