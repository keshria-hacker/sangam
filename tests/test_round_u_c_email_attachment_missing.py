"""Round U lane C — email attachment missing-content refusal.

Defect reproduced before fixing (real Chromium desktop 1280 +
phone 390, isolated backend, plus API):

1. ``POST /api/email/drafts`` with attachment metadata but no
   ``content_b64`` returned 201 and stored a 0-byte
   ``report.pdf``. The drafts row said "attached: report.pdf"
   and the phone send confirmation asked approval with
   "Attached: report.pdf" for a file that was not in Sangam.
2. Confirming the send then failed with an unrelated SMTP-host
   error, masking the real problem — the refusal came only
   after approval, if at all.

Fix: missing/empty/unreadable/size-mismatched attachment
content refuses plainly, naming the file, at draft create,
draft edit (append or replace), draft copy and send — before
the confirmation dialog, SMTP checks and the send claim.
The saved draft is preserved, nothing is silently dropped or
sent without its file, and email still never auto-sends.

Fresh journeys in the same area: an IST automation and an IST
calendar event are born/kept honest (automation switched off,
09:00 IST = 03:30 UTC), and a life entry round-trips.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
FE = _ROOT / "mainfiles/frontend/js/features"


def _client(tmp_path, monkeypatch, name="ruc.db"):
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


def _auth(client, username="ruc_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _att(name, body=b"words"):
    return {"filename": name, "content_type": "text/plain",
            "content_b64": base64.b64encode(body).decode()}


MISSING = [
    {"filename": "report.pdf", "content_type": "application/pdf",
     "size": 12345},
    {"filename": "report.pdf", "content_b64": ""},
    {"filename": "report.pdf", "content_b64": None, "size": 10},
    {"filename": "report.pdf", "content_b64": "   "},
    {"filename": "report.pdf", "content_b64": 42},
    # Declared size the stored content cannot match (truncated).
    {"filename": "report.pdf", "content_b64": "aGk=", "size": 999},
    {"filename": "report.pdf", "content_b64": "!!!not-base64!!!"},
]


@pytest.mark.parametrize("att", MISSING)
def test_normalise_refuses_missing_attachment_content(att):
    from backend.email_inbox import EmailError, normalise_draft_payload

    with pytest.raises(EmailError) as exc:
        normalise_draft_payload({
            "to": ["friend@example.com"], "subject": "s",
            "body": "b", "attachments": [att]})
    assert "report.pdf" in str(exc.value)
    assert "Nothing was sent" in str(exc.value)
    assert "content_b64" not in str(exc.value)  # plain words


def test_normalise_keeps_real_attachment():
    from backend.email_inbox import normalise_draft_payload

    values = normalise_draft_payload({
        "to": ["friend@example.com"],
        "attachments": [_att("note.txt", b"hello")]})
    assert values["attachments"][0]["size"] == 5
    assert values["attachments"][0]["filename"] == "note.txt"


def test_create_draft_missing_attachment_refused_no_draft(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    for att in MISSING:
        resp = client.post("/api/email/drafts", headers=h, json={
            "to": ["friend@example.com"], "subject": "Missing file",
            "body": "see attached", "attachments": [att]})
        assert resp.status_code == 422, resp.text
        assert "report.pdf" in resp.text
        assert "missing its file" in resp.text or \
            "could not be read" in resp.text
    rows = client.get("/api/email/drafts", headers=h).json()["drafts"]
    assert rows == []  # refused whole, no 0-byte draft left behind


def test_edit_missing_attachment_refused_draft_preserved(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "With file",
        "body": "original", "attachments": [_att("keep.txt")]})
    assert draft.status_code == 201, draft.text
    draft = draft.json()
    for payload in (
            {"attachments": [MISSING[0]],
             "attachments_mode": "append",
             "remove_attachment_indexes": []},
            {"attachments": [MISSING[0]]}):  # replace mode
        resp = client.put(f"/api/email/drafts/{draft['id']}",
                          headers=h, json={
                              "to": ["friend@example.com"],
                              "subject": "Changed", "body": "changed",
                              **payload})
        assert resp.status_code == 422, resp.text
        assert "report.pdf" in resp.text
    back = client.get(f"/api/email/drafts/{draft['id']}",
                      headers=h).json()
    assert back["subject"] == "With file"  # preserved exactly
    assert back["body"] == "original"
    assert [a["filename"] for a in back["attachments"]] == ["keep.txt"]
    assert back["status"] == "draft"  # never sent


def _seed_legacy_missing_draft(tmp_path, client, h):
    """A pre-fix stored draft: named attachment, no content,
    plus a sending account whose SMTP host would otherwise
    mask the real refusal."""
    draft = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "Legacy missing",
        "body": "see attached", "attachments": [_att("report.pdf")]})
    assert draft.status_code == 201, draft.text
    draft_id = draft.json()["id"]
    db = sqlite3.connect(tmp_path / "ruc.db")
    uid = db.execute(
        "select user_id from email_drafts where id=?",
        (draft_id,)).fetchone()[0]
    db.execute(
        "insert into email_accounts (id,user_id,label,email_address,"
        "username,password_encrypted,imap_host,imap_port,imap_security,"
        "smtp_host,smtp_port,smtp_security,smtp_username,from_name,"
        "enabled,created_at,updated_at) values "
        "('acct-ruc',?,'Test','me@example.com','me@example.com','x',"
        "'imap.example.com',993,'ssl','smtp.example.com',587,"
        "'starttls','me@example.com','Me',1,"
        "'2026-12-27 00:00:00','2026-12-27 00:00:00')", (uid,))
    db.execute(
        "update email_drafts set account_id='acct-ruc',"
        "attachments_json=? where id=?",
        (json.dumps([{"filename": "report.pdf",
                      "content_type": "application/pdf",
                      "size": 0, "content_b64": ""}]), draft_id))
    db.commit()
    db.close()
    return draft_id


def test_legacy_missing_named_in_list_detail_and_send_refused_first(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft_id = _seed_legacy_missing_draft(tmp_path, client, h)

    rows = client.get("/api/email/drafts", headers=h).json()["drafts"]
    assert rows[0]["attachment_names"] == ["report.pdf"]
    assert rows[0]["attachment_missing_names"] == ["report.pdf"]
    assert "attachments" not in rows[0]  # light row stays light

    detail = client.get(f"/api/email/drafts/{draft_id}",
                        headers=h).json()
    assert detail["attachments"][0]["missing_content"] is True

    # Send without confirm still needs the explicit yes first.
    resp = client.post(f"/api/email/drafts/{draft_id}/send",
                       headers=h, json={})
    assert resp.status_code == 422
    assert "explicit yes" in resp.text

    # With confirm: the attachment refusal comes first, plainly
    # named — not masked by SMTP host/password checks, and the
    # draft stays a draft (no claim, no partial send).
    resp = client.post(f"/api/email/drafts/{draft_id}/send",
                       headers=h, json={"confirm": True})
    assert resp.status_code == 422, resp.text
    assert "report.pdf" in resp.text
    assert "missing its file" in resp.text
    assert "SMTP" not in resp.text
    back = client.get(f"/api/email/drafts/{draft_id}",
                      headers=h).json()
    assert back["status"] == "draft"
    assert back["subject"] == "Legacy missing"

    # Copying it would make a second broken draft: refused,
    # original unchanged.
    resp = client.post(f"/api/email/drafts/{draft_id}/duplicate",
                       headers=h, json={})
    assert resp.status_code == 422, resp.text
    assert "report.pdf" in resp.text
    rows = client.get("/api/email/drafts", headers=h).json()["drafts"]
    assert len(rows) == 1

    # Editing the words alone preserves the draft (nothing
    # silently dropped); removing the broken attachment by
    # name then saves cleanly.
    resp = client.put(f"/api/email/drafts/{draft_id}", headers=h,
                      json={"to": ["friend@example.com"],
                            "subject": "Legacy missing",
                            "body": "edited words",
                            "attachments_mode": "append",
                            "remove_attachment_indexes": []})
    assert resp.status_code == 200, resp.text
    assert resp.json()["attachments"][0]["missing_content"] is True
    resp = client.put(f"/api/email/drafts/{draft_id}", headers=h,
                      json={"to": ["friend@example.com"],
                            "subject": "Legacy missing",
                            "body": "edited words",
                            "attachments_mode": "append",
                            "remove_attachment_indexes": [0]})
    assert resp.status_code == 200, resp.text
    assert resp.json()["attachments"] == []


def test_send_ui_refuses_missing_before_confirmation():
    email = (FE / "email/email.js").read_text(encoding="utf-8")
    # Row warns, editor marks it, empty picked file refused.
    assert "attachment missing its file" in email
    assert "missing_content" in email
    assert "is empty, so there is no file content" in email
    # The missing refusal sits before the approval dialog and
    # judges the freshly fetched saved draft.
    assert email.index("Attachment missing its file") < \
        email.index("Send this email?")
    assert "/email/drafts/${encodeURIComponent(draft.id)}" in email
    # Approval still names real attached files.
    assert "Attached: ${attached.join(', ')}" in email


def test_fresh_ist_automation_calendar_life_journeys(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto = client.post("/api/automations", headers=h, json={
        "name": "India morning note", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "Namaste", "timezone": "Asia/Kolkata"}})
    assert auto.status_code in (200, 201), auto.text
    rows = client.get("/api/automations",
                      headers=h).json()["automations"]
    assert rows[0]["enabled"] is False  # born off, never auto-on
    assert rows[0]["next_run"].endswith("T03:30:00")  # 09:00 IST

    ev = client.post("/api/calendar/events", headers=h, json={
        "title": "IST standup",
        "starts_at": "2026-12-28T10:00:00+05:30",
        "ends_at": "2026-12-28T11:00:00+05:30",
        "timezone": "Asia/Kolkata"})
    assert ev.status_code == 201, ev.text
    assert ev.json()["timezone"] == "Asia/Kolkata"

    life = client.post("/api/life/entries", headers=h, json={
        "kind": "expense", "title": "Chai", "amount": 30})
    assert life.status_code == 201, life.text
    entries = client.get("/api/life/entries", headers=h).json()
    rows = entries.get("entries", entries if isinstance(entries, list)
                       else [])
    assert any(x["title"] == "Chai" for x in rows)
