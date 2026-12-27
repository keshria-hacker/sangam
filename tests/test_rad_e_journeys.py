"""Round AD lane E — life/email/calendar/automation IST + shapes.

Reproduce-first hunt on the RAC seam found the same silent-change
family still open beside the RAC-E fixes: a wrong-shape trigger
timezone read as "no timezone" (9am India fired 9am UTC), trigger
names cut and list/oversize tasks saved, a naive automation end
time stored as UTC, a list check-file path stringified, calendar
repeat-until trailing words cut, an all-day end before the start
silently becoming one day, empty repeat days silently becoming
the start day, email attachment names stringified/cut, a reply
instruction stringified/cut in the model prompt, clearing a
draft's sending account silently keeping the old one, local
since:/before: days read as UTC days, sub-paise money rounded
(0.001 became a zero expense), an amount on a reminder dropped,
and list limit 0 silently becoming 1.
"""
from __future__ import annotations

import asyncio
import base64
import os
import sys
import time
from datetime import datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="rad_e.db"):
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


def _auth(client, username="rad_e_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_trigger_timezone_name_task_never_silently_changed(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    base = {"name": "Morning", "kind": "cron",
            "cron_expr": "0 9 * * *", "target_kind": "agent_task"}
    for config in ({"task": "hi", "timezone": ["Asia/Kolkata"]},
                   {"task": "hi", "timezone": 530},
                   {"task": "hi", "timezone": "Not/AZone"},
                   {"task": ["hi"], "timezone": "Asia/Kolkata"},
                   {"task": "x" * 20001, "timezone": "Asia/Kolkata"}):
        r = client.post("/api/run-triggers", headers=h,
                        json={**base, "config": config})
        assert r.status_code == 422, (str(config)[:60], r.text)
    r = client.post("/api/run-triggers", headers=h, json={
        **base, "name": "n" * 201,
        "config": {"task": "hi", "timezone": "Asia/Kolkata"}})
    assert r.status_code == 422, r.text
    assert client.get("/api/run-triggers", headers=h).json()[
        "triggers"] == []

    # 9am in India is 03:30 UTC; born off, as always.
    r = client.post("/api/run-triggers", headers=h, json={
        **base, "config": {"task": "hi", "timezone": "Asia/Kolkata"}})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    assert r.json()["next_fire_at"][11:16] == "03:30", r.json()
    trigger_id = r.json()["id"]
    # An update with a wrong-shape timezone changes nothing.
    r = client.put(f"/api/run-triggers/{trigger_id}", headers=h, json={
        **base, "config": {"task": "hi", "timezone": ["Asia/Kolkata"]}})
    assert r.status_code == 422, r.text
    got = client.get(f"/api/run-triggers/{trigger_id}",
                     headers=h).json()
    assert got["config"]["timezone"] == "Asia/Kolkata"
    assert got["next_fire_at"][11:16] == "03:30"


def test_automation_end_time_and_check_path_shapes(tmp_path, monkeypatch):
    from backend.automations import parse_expires_at

    # Naive end time = wall time in the automation's timezone.
    assert parse_expires_at(
        "2027-01-31T09:00:00", "Asia/Kolkata").isoformat() == \
        "2027-01-31T03:30:00+00:00"
    assert parse_expires_at("2027-01-31T09:00:00").isoformat() == \
        "2027-01-31T09:00:00+00:00"  # no timezone keeps UTC
    assert parse_expires_at(
        "2027-01-31T09:00:00+05:30", "UTC").isoformat() == \
        "2027-01-31T03:30:00+00:00"  # explicit offset is exact

    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", headers=h, json={
        "name": "Ends 9am IST", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "hi", "timezone": "Asia/Kolkata"},
        "expires_at": "2027-01-31T09:00:00"})
    assert r.status_code == 201, r.text
    got = client.get(f"/api/automations/{r.json()['id']}",
                     headers=h).json()
    assert got["expires_at"].startswith("2027-01-31T03:30:00"), got
    assert got["enabled"] is False  # born off

    for check in ({"kind": "file", "path": ["notes.txt"]},
                  {"kind": "url", "url": ["https://example.com"]}):
        r = client.post("/api/automations", headers=h, json={
            "name": "Watch", "trigger": "daily@09:00",
            "action": "chat",
            "config": {"message": "hi", "check": check}})
        assert r.status_code == 422, (check, r.text)

    # Undoing a delete never revives authority: back, switched off.
    auto_id = got["id"]
    r = client.put(f"/api/automations/{auto_id}", headers=h, json={
        "name": "Ends 9am IST", "trigger": "daily@09:00",
        "action": "chat", "enabled": True,
        "config": {"message": "hi", "timezone": "Asia/Kolkata"},
        "expires_at": "2027-01-31T09:00:00"})
    assert r.status_code == 200, r.text
    deleted = client.delete(f"/api/automations/{auto_id}", headers=h)
    assert deleted.status_code == 200, deleted.text
    undone = client.post(
        f"/api/undo/{deleted.json()['undo_journal_id']}",
        headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/automations/{auto_id}", headers=h).json()
    assert back["enabled"] is False


def test_calendar_until_allday_and_repeat_days(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    base = {"title": "Class", "timezone": "Asia/Kolkata",
            "starts_at": "2027-01-04T09:00:00"}
    for recurrence in (
            {"freq": "daily", "until": "2027-01-31GARBAGE"},
            {"freq": "daily", "until": "2027-01-31T09:00:00"},
            {"freq": "daily", "until": ["2027-01-31"]},
            {"freq": "weekly", "by_weekday": []}):
        r = client.post("/api/calendar/events", headers=h,
                        json={**base, "recurrence": recurrence})
        assert r.status_code == 422, (recurrence, r.text)
    # Plain and natural until dates, and named repeat days, work.
    r = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": {"freq": "weekly", "by_weekday": [0],
                               "until": "31 Jan 2027"}})
    assert r.status_code == 201, r.text
    assert r.json()["recurrence"]["until"] == "2027-01-31"

    # All-day: end before start refuses; equal means one day.
    r = client.post("/api/calendar/events", headers=h, json={
        "title": "Holiday", "all_day": True,
        "timezone": "Asia/Kolkata", "starts_at": "2027-02-10",
        "ends_at": "2027-02-05"})
    assert r.status_code == 422, r.text
    r = client.post("/api/calendar/events", headers=h, json={
        "title": "Holiday", "all_day": True,
        "timezone": "Asia/Kolkata", "starts_at": "2027-02-10",
        "ends_at": "2027-02-10"})
    assert r.status_code == 201, r.text
    assert r.json()["starts_at"] == "2027-02-09T18:30:00Z"
    assert r.json()["ends_at"] == "2027-02-10T18:30:00Z"


def _seed_message(date_at=None):
    from backend.database import AsyncSessionLocal
    from backend.email_inbox import EmailAccount, EmailMessageRow
    from backend.models import User
    from sqlalchemy import select

    async def _seed():
        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            acct = EmailAccount(
                user_id=user.id, email_address="me@example.com",
                password_encrypted=b"x", imap_host="imap.example.com")
            db.add(acct)
            await db.flush()
            msg = EmailMessageRow(
                user_id=user.id, account_id=acct.id, folder="INBOX",
                uid="1", subject="Hello", sender="a@example.com",
                seen=False, flagged=False, date_at=date_at)
            db.add(msg)
            await db.commit()
            return acct.id, msg.id

    return asyncio.run(_seed())


def test_email_attachment_account_instruction_and_local_day(
        tmp_path, monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Kolkata")
    time.tzset()
    try:
        client = _client(tmp_path, monkeypatch)
        h = _auth(client)
        # 12:30am IST on 1 Jan 2027 = 31 Dec 19:00 UTC.
        acct_id, msg_id = _seed_message(datetime(2026, 12, 31, 19, 0))
        found = client.get("/api/email/messages",
                           params={"q": "since:2027-01-01"},
                           headers=h).json()
        assert [m["id"] for m in found["messages"]] == [msg_id]
        found = client.get("/api/email/messages",
                           params={"q": "before:2027-01-01"},
                           headers=h).json()
        assert found["messages"] == []

        b64 = base64.b64encode(b"hello").decode()
        for attachment in (
                {"filename": ["x.pdf"], "content_b64": b64},
                {"filename": "f" * 301, "content_b64": b64},
                {"filename": "x.pdf", "content_type": ["text/plain"],
                 "content_b64": b64}):
            r = client.post("/api/email/drafts", headers=h, json={
                "to": ["a@example.com"], "subject": "s", "body": "b",
                "attachments": [attachment]})
            assert r.status_code == 422, (str(attachment)[:60], r.text)
        assert client.get("/api/email/drafts",
                          headers=h).json()["total"] == 0

        # Clearing the sending account really clears it; a
        # wrong shape refuses and changes nothing.
        r = client.post("/api/email/drafts", headers=h, json={
            "account_id": acct_id, "to": ["a@example.com"],
            "subject": "s", "body": "b"})
        assert r.status_code == 201, r.text
        draft_id = r.json()["id"]
        r = client.put(f"/api/email/drafts/{draft_id}", headers=h, json={
            "account_id": ["x"], "to": ["a@example.com"],
            "subject": "s", "body": "b"})
        assert r.status_code == 422, r.text
        r = client.put(f"/api/email/drafts/{draft_id}", headers=h, json={
            "account_id": None, "to": ["a@example.com"],
            "subject": "s", "body": "b"})
        assert r.status_code == 200, r.text
        assert r.json()["account_id"] is None
        assert r.json()["status"] == "draft"  # never sent

        # Reply instruction: wrong shape / too long refuses
        # before any model spend; no draft is made.
        for instruction in (["be brief"], "x" * 501):
            r = client.post(
                f"/api/email/messages/{msg_id}/reply-draft",
                headers=h, json={"use_model": True,
                                 "instruction": instruction})
            assert r.status_code == 422, r.text
        assert client.get("/api/email/drafts",
                          headers=h).json()["total"] == 1
    finally:
        monkeypatch.delenv("TZ", raising=False)
        time.tzset()


def test_life_money_exact_and_list_limits(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    for payload in ({"kind": "expense", "title": "Tea",
                     "amount": 10.999},
                    {"kind": "expense", "title": "Tiny",
                     "amount": 0.001},
                    {"kind": "reminder", "title": "Pay",
                     "amount": 500}):
        r = client.post("/api/life/entries", headers=h, json=payload)
        assert r.status_code == 422, (payload, r.text)
    r = client.post("/api/life/entries", headers=h, json={
        "kind": "expense", "title": "Tea", "amount": 10.99})
    assert r.status_code == 201, r.text
    assert r.json()["entry"]["amount"] == 10.99
    # Import counts a sub-paise row unreadable, never rounds it.
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "entries": [
            {"kind": "expense", "title": "Bad", "amount": 1.234},
            {"kind": "reminder", "title": "Call school"}]})
    assert r.status_code == 201, r.text
    assert r.json() == {"imported": 1, "skipped_duplicates": 0,
                        "skipped_invalid": 1}

    # Limit 0 / negative offset refuse; over the cap still
    # clamps so Load more keeps working.
    for path in ("/api/life/entries?limit=0",
                 "/api/email/messages?limit=0",
                 "/api/email/messages?offset=-1",
                 "/api/email/drafts?limit=0"):
        r = client.get(path, headers=h)
        assert r.status_code == 422, (path, r.text)
    r = client.get("/api/life/entries?limit=9999", headers=h)
    assert r.status_code == 200 and r.json()["limit"] == 500
