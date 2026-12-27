"""Round AE lane E — life/email/calendar/automation no-silent-change.

Reproduce-first hunt on the RAD seam found the same family still
open beside the RAD-E fixes: calendar repeat days/until/skipped
dates given as 0/false/"" were silently dropped (the event then
repeated on a different day, or forever), a falsy start/end on
edit silently kept the old time, skipping an occurrence read a
naive time as UTC instead of the event's own timezone and
accepted dates that never occur (nothing was skipped, yet it
said ok); life reminders past the first batch were never
notified and the due count was capped, and an import row with
due_at:false silently lost its date; a draft edit with
attachments:false silently wiped the attached files and a
wrong-shape attachments_mode silently replaced instead of
appending, an empty/wrong-shape mail security silently became
the default (changing ssl<->starttls on edit), and duplicating
a 500-character-subject draft made a copy that could not be
saved again; a trigger aimed at no automation / with no agent
task saved born-dead, an edit could point it at a missing
automation, and editing a trigger into a webhook (or undoing a
webhook delete, whose note says "edit it to make a new secret")
never minted a secret, so the webhook could never fire.
"""
from __future__ import annotations

import asyncio
import base64
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="rae_e.db"):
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


def _auth(client, username="rae_e_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_calendar_repeat_shapes_and_skip_occurrence(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    base = {"title": "Class", "timezone": "Asia/Kolkata",
            "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T10:00:00"}
    for recurrence in (
            {"freq": "weekly", "by_weekday": 0},
            {"freq": "weekly", "by_weekday": False},
            {"freq": "weekly", "by_weekday": ""},
            {"freq": "daily", "until": 0},
            {"freq": "daily", "until": False},
            {"freq": "daily", "exdates": 0},
            {"freq": "daily", "exdates": False}):
        r = client.post("/api/calendar/events", headers=h,
                        json={**base, "recurrence": recurrence})
        assert r.status_code == 422, (recurrence, r.text)

    r = client.post("/api/calendar/events", headers=h, json={
        **base, "recurrence": {"freq": "weekly", "by_weekday": [0]}})
    assert r.status_code == 201, r.text
    event = r.json()
    assert event["starts_at"] == "2027-01-04T03:30:00Z"  # 9am IST

    # A falsy/wrong-shape start or end on edit refuses and the
    # stored times do not move.
    for patch in ({"starts_at": False}, {"starts_at": 0},
                  {"starts_at": ""}, {"ends_at": False},
                  {"ends_at": ""}):
        r = client.put(f"/api/calendar/events/{event['id']}",
                       headers=h, json=patch)
        assert r.status_code == 422, (patch, r.text)
    got = client.get(f"/api/calendar/events/{event['id']}",
                     headers=h).json()
    assert got["starts_at"] == "2027-01-04T03:30:00Z"
    assert got["ends_at"] == "2027-01-04T04:30:00Z"

    # Skipping a date the series never lands on (Tuesday) or a
    # wrong time refuses plainly instead of saying ok while the
    # occurrence still happens.
    for occurrence in ("2027-01-05T09:00:00", "2027-01-11T11:00:00"):
        r = client.post(
            f"/api/calendar/events/{event['id']}/exceptions",
            headers=h, json={"occurrence_start": occurrence})
        assert r.status_code == 422, (occurrence, r.text)

    # A naive occurrence time is wall time in the event's own
    # timezone: Monday 11 Jan 9am IST = 03:30 UTC, and that
    # occurrence really disappears from the window.
    r = client.post(f"/api/calendar/events/{event['id']}/exceptions",
                    headers=h,
                    json={"occurrence_start": "2027-01-11T09:00:00"})
    assert r.status_code == 200, r.text
    assert r.json()["exdates"] == ["2027-01-11T03:30:00Z"]
    window = client.get("/api/calendar/events", headers=h, params={
        "start": "2027-01-01T00:00:00Z",
        "end": "2027-01-20T00:00:00Z"}).json()
    starts = [e["occurrence_start"] for e in window["events"]]
    assert "2027-01-11T03:30:00Z" not in starts
    assert "2027-01-18T03:30:00Z" in starts

    # Un-skipping with the same naive IST time brings it back;
    # un-skipping a date that was never skipped refuses.
    r = client.request(
        "DELETE", f"/api/calendar/events/{event['id']}/exceptions",
        headers=h, params={"occurrence_start": "2027-01-11T09:00:00"})
    assert r.status_code == 200, r.text
    assert r.json()["exdates"] == []
    r = client.request(
        "DELETE", f"/api/calendar/events/{event['id']}/exceptions",
        headers=h, params={"occurrence_start": "2027-01-11T09:00:00"})
    assert r.status_code == 422, r.text


def test_life_reminders_all_notified_and_import_shapes(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # More due reminders than one batch: every one is notified,
    # and the due count is exact, never the batch cap.
    from backend.database import AsyncSessionLocal
    from backend.life_data import LifeEntry
    from backend.models import User
    from sqlalchemy import select

    async def _seed():
        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            past = datetime.now() - timedelta(hours=1)
            for i in range(205):
                db.add(LifeEntry(
                    user_id=user.id, kind="reminder",
                    title=f"Reminder {i}", due_at=past, done=False))
            await db.commit()

    asyncio.run(_seed())
    r = client.post("/api/life/reminders/notify-due", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["due"] == 205, r.json()
    assert r.json()["notified"] == 205, r.json()
    # Again: deduped, nothing re-notified.
    r = client.post("/api/life/reminders/notify-due", headers=h)
    assert r.json() == {"ok": True, "due": 205, "notified": 0}

    # An import row whose date is false/0 is unreadable and
    # counted, never imported with the date silently dropped;
    # version:true is not version 1.
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": True, "entries": [
            {"kind": "reminder", "title": "Call"}]})
    assert r.status_code == 422, r.text
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "entries": [
            {"kind": "reminder", "title": "Bad due", "due_at": False},
            {"kind": "reminder", "title": "Bad created",
             "created_at": 0},
            {"kind": "reminder", "title": "Call school"}]})
    assert r.status_code == 201, r.text
    assert r.json() == {"imported": 1, "skipped_duplicates": 0,
                        "skipped_invalid": 2}


def test_email_attachments_security_and_duplicate(
        tmp_path, monkeypatch):
    import backend.email_inbox as email_inbox

    monkeypatch.setattr(
        email_inbox, "_resolver",
        lambda host, port=None: [(2, 1, 6, "", ("93.184.216.34", port))])
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    b64 = base64.b64encode(b"hello").decode()
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": "s", "body": "b",
        "attachments": [{"filename": "x.pdf", "content_b64": b64}]})
    assert r.status_code == 201, r.text
    draft_id = r.json()["id"]

    # attachments:false / a wrong-shape mode must not wipe or
    # replace the attached file; the draft stays untouched.
    for patch in ({"attachments": False},
                  {"attachments": 0},
                  {"attachments": "", "attachments_mode": "append"},
                  {"attachments": [], "attachments_mode": ["append"]},
                  {"attachments": [], "attachments_mode": "keep"}):
        r = client.put(f"/api/email/drafts/{draft_id}", headers=h,
                       json={"to": ["a@example.com"], "subject": "s",
                             "body": "b", **patch})
        assert r.status_code == 422, (patch, r.text)
    # "Append" written plainly still appends (keeps the file).
    r = client.put(f"/api/email/drafts/{draft_id}", headers=h, json={
        "to": ["a@example.com"], "subject": "s", "body": "b",
        "attachments": [], "attachments_mode": "Append"})
    assert r.status_code == 200, r.text
    got = client.get(f"/api/email/drafts/{draft_id}", headers=h).json()
    assert [a["filename"] for a in got["attachments"]] == ["x.pdf"]
    assert got["status"] == "draft"  # never sent

    # Mail security: an explicit empty/wrong shape refuses
    # instead of silently becoming the default; omitting it on
    # create still defaults, and a real choice is kept exact.
    account = {"email_address": "me@example.com",
               "imap_host": "imap.example.com", "password": "app-pass"}
    for bad in ("", 0, False, ["ssl"], None):
        r = client.post("/api/email/accounts", headers=h,
                        json={**account, "imap_security": bad})
        assert r.status_code == 422, (bad, r.text)
    r = client.post("/api/email/accounts", headers=h, json={
        **account, "imap_security": "starttls"})
    assert r.status_code == 201, r.text
    assert r.json()["imap_security"] == "starttls"
    acct_id = r.json()["id"]
    r = client.put(f"/api/email/accounts/{acct_id}", headers=h, json={
        "email_address": "me@example.com",
        "imap_host": "imap.example.com", "imap_security": ""})
    assert r.status_code == 422, r.text
    accounts = client.get("/api/email/accounts", headers=h).json()
    assert accounts["accounts"][0]["imap_security"] == "starttls"

    # Duplicating a longest-allowed subject makes a copy that
    # can be opened and saved again unchanged (never sent).
    subject = "x" * 500
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": subject, "body": "b"})
    assert r.status_code == 201, r.text
    r = client.post(f"/api/email/drafts/{r.json()['id']}/duplicate",
                    headers=h)
    assert r.status_code == 201, r.text
    copy = r.json()
    assert len(copy["subject"]) <= 500
    assert copy["status"] == "draft"
    r = client.put(f"/api/email/drafts/{copy['id']}", headers=h, json={
        "to": ["a@example.com"], "subject": copy["subject"],
        "body": "b"})
    assert r.status_code == 200, r.text


def test_trigger_born_dead_target_and_webhook_secret(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    r = client.post("/api/automations", headers=h, json={
        "name": "Morning", "trigger": "daily@09:00", "action": "chat",
        "config": {"message": "hi", "timezone": "Asia/Kolkata"}})
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]

    # Born-dead shapes refuse when switched on, like the form
    # does; a switched-off draft may stay incomplete.
    for payload in (
            {"name": "No target", "kind": "cron",
             "cron_expr": "0 9 * * *", "target_kind": "automation",
             "target_id": None, "config": {}, "enabled": True},
            {"name": "Missing target", "kind": "cron",
             "cron_expr": "0 9 * * *", "target_kind": "automation",
             "target_id": "auto-missing", "config": {}},
            {"name": "No task", "kind": "cron",
             "cron_expr": "0 9 * * *", "target_kind": "agent_task",
             "config": {}, "enabled": True},
            {"name": "Blank task", "kind": "cron",
             "cron_expr": "0 9 * * *", "target_kind": "agent_task",
             "config": {"task": "   "}, "enabled": True}):
        r = client.post("/api/run-triggers", headers=h, json=payload)
        assert r.status_code == 422, (payload["name"], r.text)
    assert client.get("/api/run-triggers", headers=h).json()[
        "triggers"] == []
    # The same incomplete shape as a switched-off draft saves
    # off, but switching it on refuses until it is finished.
    r = client.post("/api/run-triggers", headers=h, json={
        "name": "Draft task", "kind": "cron",
        "cron_expr": "0 9 * * *", "target_kind": "agent_task",
        "config": {}})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    r = client.put(f"/api/run-triggers/{r.json()['id']}", headers=h,
                   json={"name": "Draft task", "kind": "cron",
                         "cron_expr": "0 9 * * *",
                         "target_kind": "agent_task", "config": {},
                         "enabled": True})
    assert r.status_code == 422, r.text
    r = client.delete(
        f"/api/run-triggers/{client.get('/api/run-triggers', headers=h).json()['triggers'][0]['id']}",
        headers=h)
    assert r.status_code == 200, r.text

    # 9am India is 03:30 UTC; born off, as always.
    r = client.post("/api/run-triggers", headers=h, json={
        "name": "Morning trigger", "kind": "cron",
        "cron_expr": "0 9 * * *", "target_kind": "automation",
        "target_id": auto_id, "config": {"timezone": "Asia/Kolkata"}})
    assert r.status_code == 201, r.text
    trigger = r.json()
    assert trigger["enabled"] is False
    assert trigger["next_fire_at"][11:16] == "03:30"
    trigger_id = trigger["id"]

    # An edit cannot point it at a missing automation.
    r = client.put(f"/api/run-triggers/{trigger_id}", headers=h, json={
        "name": "Morning trigger", "kind": "cron",
        "cron_expr": "0 9 * * *", "target_kind": "automation",
        "target_id": "auto-missing",
        "config": {"timezone": "Asia/Kolkata"}})
    assert r.status_code == 422, r.text
    got = client.get(f"/api/run-triggers/{trigger_id}",
                     headers=h).json()
    assert got["target_id"] == auto_id

    # Editing it into a webhook mints the shown-once secret, so
    # the webhook can really fire once switched on; editing
    # away and back mints a fresh secret, never revives the old.
    def _edit(kind):
        return client.put(f"/api/run-triggers/{trigger_id}",
                          headers=h, json={
                              "name": "Morning trigger", "kind": kind,
                              "cron_expr": "0 9 * * *",
                              "target_kind": "automation",
                              "target_id": auto_id,
                              "config": {"timezone": "Asia/Kolkata"}})

    r = _edit("webhook")
    assert r.status_code == 200, r.text
    first_token = r.json().get("webhook_token")
    assert first_token and r.json()["webhook_token_set"] is True
    assert r.json()["enabled"] is False  # still off until chosen
    # Saving the webhook again keeps the same secret (no new
    # token is shown, the old address keeps working).
    r = _edit("webhook")
    assert r.status_code == 200, r.text
    assert not r.json().get("webhook_token")
    r = _edit("cron")
    assert r.status_code == 200, r.text
    assert r.json()["webhook_token_set"] is False
    r = _edit("webhook")
    assert r.status_code == 200, r.text
    second_token = r.json().get("webhook_token")
    assert second_token and second_token != first_token
