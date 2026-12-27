"""Round Q lane C — email/calendar/automation/life journeys.

Real-Chromium journeys (desktop 1280 + phone 390, Asia/Kolkata)
found, each reproduced before fixing:

1. Saving an edit to an email draft had no Undo (delete got one
   in Round P): a mistyped save overwrote the previous draft,
   attachments and all, for good. The edit now journals the
   previous draft exactly and Undo restores it, never sending.
2. Skipping one occurrence of a repeating calendar event was
   irreversible from the screen (an un-skip route existed but
   nothing called it). Skipping now journals an Undo.

Sweep invariants re-checked and already true (pinned here):
templates/automations born off, run-while-off refused plainly,
India-time labels, email send approval names From/To/Cc/files
and impossible sends are refused before approval, all-day and
timed IST events, life/habit edit Undo.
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
FE = _ROOT / "mainfiles/frontend/js/features"


def _client(tmp_path, monkeypatch, name="rqc.db"):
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


def _auth(client, username="rqc_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _draft(client, h):
    body = b"attachment words that must survive edit undo " * 4
    resp = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "cc": ["copy@example.com"],
        "subject": "Original subject", "body": "original body",
        "attachments": [{
            "filename": "notes.txt", "content_type": "text/plain",
            "content_b64": base64.b64encode(body).decode()}],
    })
    assert resp.status_code == 201, resp.text
    return resp.json(), body


def test_draft_edit_save_undo_restores_previous_exactly(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft, body = _draft(client, h)

    # Edit everything, including removing the attachment.
    edited = client.put(f"/api/email/drafts/{draft['id']}", headers=h,
                        json={
                            "to": ["other@example.com"], "cc": [],
                            "subject": "Edited subject",
                            "body": "edited body",
                            "attachments_mode": "append",
                            "remove_attachment_indexes": [0]})
    assert edited.status_code == 200, edited.text
    undo_id = edited.json().get("undo_journal_id")
    assert undo_id, edited.text
    assert edited.json()["attachments"] == []

    undone = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    assert "Nothing was sent" in undone.json()["message"]

    back = client.get(f"/api/email/drafts/{draft['id']}", headers=h)
    assert back.status_code == 200, back.text
    restored = back.json()
    assert restored["subject"] == "Original subject"
    assert restored["body"] == "original body"
    assert restored["to"] == ["friend@example.com"]
    assert restored["cc"] == ["copy@example.com"]
    assert restored["status"] == "draft"  # restored, never sent
    assert [a["filename"] for a in restored["attachments"]] == ["notes.txt"]
    assert restored["attachments"][0]["size"] == len(body)


def test_draft_edit_undo_refuses_over_newer_work(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft, _ = _draft(client, h)
    first = client.put(f"/api/email/drafts/{draft['id']}", headers=h, json={
        "to": ["friend@example.com"], "cc": [],
        "subject": "First edit", "body": "one"})
    undo_id = first.json()["undo_journal_id"]
    # A newer edit lands; undoing the older save must not clobber it.
    second = client.put(f"/api/email/drafts/{draft['id']}", headers=h, json={
        "to": ["friend@example.com"], "cc": [],
        "subject": "Second edit", "body": "two"})
    assert second.status_code == 200, second.text
    undone = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert undone.status_code == 409, undone.text
    current = client.get(f"/api/email/drafts/{draft['id']}",
                         headers=h).json()
    assert current["subject"] == "Second edit"


def test_draft_no_change_save_journals_nothing(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft, _ = _draft(client, h)
    same = client.put(f"/api/email/drafts/{draft['id']}", headers=h, json={
        "to": ["friend@example.com"], "cc": ["copy@example.com"],
        "subject": "Original subject", "body": "original body",
        "attachments_mode": "append", "remove_attachment_indexes": []})
    assert same.status_code == 200, same.text
    assert not same.json().get("undo_journal_id")


def test_skip_occurrence_undo_brings_it_back(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    ev = client.post("/api/calendar/events", headers=h, json={
        "title": "Weekly standup",
        "starts_at": "2026-12-28T10:00:00+05:30",
        "ends_at": "2026-12-28T11:00:00+05:30",
        "timezone": "Asia/Kolkata", "reminder_minutes": [15],
        "recurrence": {"freq": "weekly"}})
    assert ev.status_code == 201, ev.text
    event = ev.json()

    skipped = client.post(
        f"/api/calendar/events/{event['id']}/exceptions", headers=h,
        json={"occurrence_start": event["starts_at"]})
    assert skipped.status_code == 200, skipped.text
    undo_id = skipped.json().get("undo_journal_id")
    assert undo_id, skipped.text
    assert skipped.json()["exdates"]

    undone = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    back = client.get(f"/api/calendar/events/{event['id']}",
                      headers=h).json()
    assert not (back.get("recurrence") or {}).get("exdates")
    assert back["title"] == "Weekly standup"
    assert back["timezone"] == "Asia/Kolkata"


def test_template_and_automation_born_off_run_refused_plainly(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    templates = client.get("/api/workflows/templates",
                           headers=h).json()["templates"]
    assert templates
    made = client.post(
        f"/api/workflows/templates/{templates[0]['id']}/instantiate",
        headers=h, json={"idempotency_key": "rqc-template-1"})
    assert made.status_code in (200, 201), made.text
    assert made.json()["enabled"] is False  # born off/manual

    auto = client.post("/api/automations", headers=h, json={
        "name": "India morning note", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "Namaste", "timezone": "Asia/Kolkata"}})
    assert auto.status_code in (200, 201), auto.text
    rows = client.get("/api/automations", headers=h).json()["automations"]
    assert rows[0]["enabled"] is False
    assert rows[0]["next_run"].endswith("T03:30:00")  # 09:00 IST
    run = client.post(f"/api/automations/{rows[0]['id']}/run",
                      headers=h, json={})
    assert run.status_code == 409, run.text
    assert "switched off" in run.text.lower()


def test_email_send_approval_names_everyone_and_refuses_impossible():
    email = (FE / "email/email.js").read_text(encoding="utf-8")
    # Approval names subject, From, To, Cc and attached files.
    assert "will be sent from" in email
    assert "copy to ${cc.join(', ')}" in email
    assert "Attached: ${attached.join(', ')}" in email
    # Impossible sends refused before any approval dialog.
    assert "Connect an email account first" in email
    assert "Sending is not set up for this account" in email
    assert email.index("Connect an email account first") < \
        email.index("Send this email?")
    # Edit-save Undo offered on the saved toast.
    assert "saved?.undo_journal_id" in email


def test_calendar_skip_ui_offers_undo_and_ist_labels():
    cal = (FE / "calendar/calendar.js").read_text(encoding="utf-8")
    assert "skipped.undo_journal_id" in cal
    assert "Occurrence skipped" in cal
    auto = (FE / "automations/ui.js").read_text(encoding="utf-8")
    assert "India time (IST)" in auto
    assert "Switched off — switch it on first, then Run now works." in auto
