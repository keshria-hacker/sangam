"""Round AA lane E — deep journeys (automation/calendar/life/email).

Fresh hunt found wrong-shape booleans doing the opposite of what
was asked: ``"false"`` is truthy in Python, so a timed calendar
event became all-day (dates shifted), an email account asked to
stay off came on, ``use_model: "false"`` spent a model, a life
import marked reminders done, and undoing a toggle revived a
backup automation (file-write authority) while agent/chat/
briefing automations were quarantined. An email-account edit
onto a duplicate also 500'd instead of answering plainly.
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


def _client(tmp_path, monkeypatch, name="raa_e.db"):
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


def _auth(client, username="raa_e_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def _seed_message():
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
                uid="1", subject="Hello", seen=False, flagged=False)
            db.add(msg)
            await db.commit()
            return acct.id, msg.id

    return asyncio.run(_seed())


def test_calendar_all_day_wrong_shape_refused_plainly(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    base = {"title": "Dentist", "timezone": "Asia/Kolkata",
            "starts_at": "2026-12-28T09:00:00+05:30",
            "ends_at": "2026-12-28T10:00:00+05:30"}
    for bad in ("false", "yes", 1, 0):
        r = client.post("/api/calendar/events", headers=h,
                        json={**base, "all_day": bad})
        assert r.status_code == 422, (bad, r.text)
        assert "all-day" in r.json()["detail"].lower()
    r = client.post("/api/calendar/events", headers=h,
                    json={**base, "all_day": False})
    assert r.status_code == 201, r.text
    assert r.json()["all_day"] is False
    assert r.json()["starts_at"].startswith("2026-12-28T03:30")


def test_email_wrong_shape_booleans_never_act(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    _acct_id, msg_id = _seed_message()
    # Account asked to stay off must not come on.
    r = client.post("/api/email/accounts", headers=h, json={
        "email_address": "two@example.com", "password": "app-pass",
        "imap_host": "imap.example.com", "enabled": "false"})
    assert r.status_code == 422, r.text
    assert "on or off" in r.json()["detail"]
    # Flags: "false" must not mark seen/flagged.
    r = client.post(f"/api/email/messages/{msg_id}/flags", headers=h,
                    json={"seen": "false", "flagged": True})
    assert r.status_code == 422, r.text
    got = client.get(f"/api/email/messages/{msg_id}", headers=h).json()
    assert got["seen"] is False and got["flagged"] is False
    # Model spend: "false" must not spend, and no draft is made.
    r = client.post(f"/api/email/messages/{msg_id}/triage", headers=h,
                    json={"use_model": "false"})
    assert r.status_code == 422, r.text
    r = client.post(f"/api/email/messages/{msg_id}/reply-draft",
                    headers=h, json={"use_model": "false"})
    assert r.status_code == 422, r.text
    assert client.get("/api/email/drafts", headers=h).json()["total"] == 0
    r = client.post("/api/email/triage", headers=h, json={"all": "false"})
    assert r.status_code == 422, r.text
    # Real booleans still work.
    r = client.post(f"/api/email/messages/{msg_id}/flags", headers=h,
                    json={"seen": True})
    assert r.status_code == 200 and r.json()["seen"] is True


def test_email_account_edit_onto_duplicate_is_plain_422(
        tmp_path, monkeypatch):
    import backend.email_inbox as inbox

    monkeypatch.setattr(
        inbox, "validate_mail_host",
        lambda host, port, allowed, label: (host, port))
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    first_id, _msg_id = _seed_message()
    second = client.post("/api/email/accounts", headers=h, json={
        "email_address": "two@example.com", "password": "app-pass",
        "imap_host": "imap.example.com", "enabled": False})
    assert second.status_code == 201, second.text
    assert second.json()["enabled"] is False
    r = client.put(f"/api/email/accounts/{second.json()['id']}",
                   headers=h, json={
                       "email_address": "me@example.com",
                       "imap_host": "imap.example.com"})
    assert r.status_code == 422, r.text
    assert "already connected" in r.json()["detail"]
    assert first_id != second.json()["id"]


def test_life_wrong_shape_done_and_amount_refused(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    r = client.post("/api/life/entries", headers=h, json={
        "kind": "reminder", "title": "Pay rent", "done": "yes"})
    assert r.status_code == 422, r.text
    r = client.post("/api/life/entries", headers=h, json={
        "kind": "expense", "title": "Tea", "amount": True})
    assert r.status_code == 422, r.text
    assert "amount" in r.json()["detail"].lower()
    # Import: a "false" done row is unreadable, never silently done;
    # the good row beside it still imports, still open.
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "entries": [
            {"kind": "reminder", "title": "Call bank", "done": "false"},
            {"kind": "reminder", "title": "Call school", "done": False},
        ]})
    assert r.status_code == 201, r.text
    assert r.json() == {"imported": 1, "skipped_duplicates": 0,
                        "skipped_invalid": 1}
    rows = client.get("/api/life/entries", headers=h).json()["entries"]
    assert [(row["title"], row["done"]) for row in rows] == [
        ("Call school", False)]


def test_undo_toggle_never_revives_backup_automation(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    created = client.post("/api/automations", headers=h, json={
        "name": "Nightly backup", "trigger": "daily@02:00",
        "action": "backup", "config": {}, "enabled": False})
    assert created.status_code == 201, created.text
    auto_id = created.json()["id"]

    async def _undo():
        from backend.database import AsyncSessionLocal
        from backend.models import Automation, User
        from backend.undo_journal import _restore_automation
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            message = await _restore_automation(db, user.id, {
                "automation_id": auto_id, "previous_enabled": True,
                "after_enabled": False})
            await db.commit()
            auto = await db.get(Automation, auto_id)
            return message, bool(auto.enabled), auto.next_run

    message, enabled, next_run = asyncio.run(_undo())
    assert enabled is False and next_run is None
    assert "turned off" in message
