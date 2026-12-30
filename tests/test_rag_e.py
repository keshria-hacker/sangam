"""Round AG lane E — life/email/calendar/automation no-silent-drop.

Reproduce-first hunt on the RAF seam found the same family one
layer out: a misspelt top-level/config key was silently dropped
everywhere the repeat/check keys already refuse — calendar
``timezome`` saved the 9am India event as 9am UTC (2:30pm
India), automation/trigger config ``timezome`` fired 9am UTC,
an email draft ``bcc`` vanished (blind copies never sent, no
word) and ``subjct`` saved an empty subject, life ``status``
saved not-done and a patch ``kind`` change was ignored with a
200, and unknown keys on accounts/subscriptions/integrations
were dropped the same way. Beside that: calendar refused the
lowercase ``asia/kolkata`` automations read, triggers refused
lowercase/Windows zone names automations read, a junk life
currency (``RUPEES!!``) and a currency on a reminder were
stored as-is, and an explicit empty automation end date
silently meant "never ends". Email still never auto-sends,
automations/triggers/connections are still born off, and undo
still quarantines (restored automation/trigger off, restored
draft unsent).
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


def _client(tmp_path, monkeypatch, name="rag_e.db"):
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


def _auth(client, username="rag_e_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_calendar_unknown_key_and_lowercase_zone(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    base = {"title": "Class", "starts_at": "2027-01-04T09:00:00",
            "ends_at": "2027-01-04T10:00:00"}

    # Only a misspelt timezone given: used to save 9am UTC.
    r = client.post("/api/calendar/events", headers=h,
                    json={**base, "timezome": "Asia/Kolkata"})
    assert r.status_code == 422, r.text
    assert "not" in r.json()["detail"]
    # Unknown key beside good ones refuses too, nothing saved.
    r = client.post("/api/calendar/events", headers=h, json={
        **base, "timezone": "Asia/Kolkata", "frobnicate": 1})
    assert r.status_code == 422, r.text
    # Lowercase IANA reads as India time, stored plainly.
    r = client.post("/api/calendar/events", headers=h,
                    json={**base, "timezone": "asia/kolkata"})
    assert r.status_code == 201, r.text
    assert r.json()["timezone"] == "Asia/Kolkata"
    assert r.json()["starts_at"] == "2027-01-04T03:30:00Z"
    ev_id = r.json()["id"]
    # Edit with a misspelt key refuses and keeps India time.
    r = client.put(f"/api/calendar/events/{ev_id}", headers=h,
                   json={"timezome": "UTC"})
    assert r.status_code == 422, r.text
    r = client.get(f"/api/calendar/events/{ev_id}", headers=h)
    assert r.json()["timezone"] == "Asia/Kolkata"
    # Subscription/exception unknown keys refuse plainly too
    # (before any secret-key setup is even reached).
    r = client.post("/api/calendar/subscriptions", headers=h, json={
        "url": "https://example.com/cal.ics", "name": "Ext",
        "frobnicate": 1})
    assert r.status_code == 422, r.text
    r = client.post(f"/api/calendar/events/{ev_id}/exceptions",
                    headers=h, json={
                        "occurrence_start": "2027-01-04T09:00:00",
                        "frobnicate": 1})
    assert r.status_code == 422, r.text


def test_life_unknown_key_currency_and_kind_patch(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # Unknown/misspelt keys refuse instead of silently dropping.
    for payload in ({"kind": "reminder", "title": "x",
                     "status": "done"},
                    {"kind": "reminder", "title": "x",
                     "frobnicate": 1}):
        r = client.post("/api/life/entries", headers=h, json=payload)
        assert r.status_code == 422, r.text
    # Junk currency and currency on a non-money entry refuse.
    for payload in ({"kind": "expense", "title": "Tea",
                     "amount": 20, "currency": "RUPEES!!"},
                    {"kind": "reminder", "title": "Call",
                     "currency": "INR"}):
        r = client.post("/api/life/entries", headers=h, json=payload)
        assert r.status_code == 422, r.text
        assert "currency" in r.json()["detail"].lower()
    # A real entry still saves; patching its kind or adding an
    # unknown key refuses plainly and changes nothing.
    r = client.post("/api/life/entries", headers=h, json={
        "kind": "expense", "title": "Tea", "amount": 20,
        "currency": "inr"})
    assert r.status_code == 201, r.text
    entry = r.json()["entry"]
    assert entry["currency"] == "INR"
    for payload in ({"kind": "reminder"}, {"frobnicate": 1},
                    {"currency": "RUPEES!!"}):
        r = client.patch(f"/api/life/entries/{entry['id']}",
                         headers=h, json=payload)
        assert r.status_code == 422, r.text
    r = client.get("/api/life/entries", headers=h)
    saved = r.json()["entries"][0]
    assert saved["kind"] == "expense"
    assert saved["currency"] == "INR"


def test_email_bcc_and_unknown_keys_never_silent(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    draft = {"to": ["a@example.com"], "subject": "Hi", "body": "x"}

    # Bcc used to vanish: the blind copy was never sent and
    # nothing said so. Refuse plainly; nothing is saved/sent.
    r = client.post("/api/email/drafts", headers=h, json={
        **draft, "bcc": ["b@example.com"]})
    assert r.status_code == 422, r.text
    assert "blind" in r.json()["detail"].lower()
    # Misspelt/unknown keys refuse instead of emptying fields.
    for payload in ({"to": ["a@example.com"], "subjct": "Hi",
                     "body": "x"},
                    {**draft, "send_now": True},
                    {**draft, "status": "sent"}):
        r = client.post("/api/email/drafts", headers=h, json=payload)
        assert r.status_code == 422, r.text
    r = client.get("/api/email/drafts", headers=h)
    assert r.json()["drafts"] == []
    # A normal draft saves unsent; editing in a bcc refuses and
    # the saved draft is unchanged. Sending still needs the
    # explicit confirm — no auto-send path appeared.
    r = client.post("/api/email/drafts", headers=h, json=draft)
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved["status"] == "draft"
    r = client.put(f"/api/email/drafts/{saved['id']}", headers=h,
                   json={**draft, "bcc": ["b@example.com"]})
    assert r.status_code == 422, r.text
    r = client.post(f"/api/email/drafts/{saved['id']}/send",
                    headers=h, json={})
    assert r.status_code == 422, r.text
    r = client.get(f"/api/email/drafts/{saved['id']}", headers=h)
    assert r.json()["status"] == "draft"
    # Account unknown keys refuse before any host check.
    r = client.post("/api/email/accounts", headers=h, json={
        "label": "Home", "email_address": "me@example.com",
        "imap_host": "imap.example.com", "frobnicate": 1})
    assert r.status_code == 422, r.text
    assert "extra" in r.json()["detail"].lower() or \
        "not" in r.json()["detail"].lower()


def test_automation_trigger_config_keys_zones_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto = {"name": "Morning", "trigger": "daily@09:00",
            "action": "chat",
            "config": {"message": "hi", "timezone": "IST"}}

    # Misspelt config timezone used to fire 9am UTC; unknown
    # top-level/config keys and an empty end date refuse too.
    for payload in (
            {**auto, "config": {"message": "hi",
                                "timezome": "Asia/Kolkata"}},
            {**auto, "config": {"message": "hi", "frobnicate": 1}},
            {**auto, "frobnicate": 1},
            {**auto, "expires_at": ""}):
        r = client.post("/api/automations", headers=h, json=payload)
        assert r.status_code == 422, r.text
    # Born off, IST stored as Asia/Kolkata, 9am = 03:30 UTC.
    r = client.post("/api/automations", headers=h, json=auto)
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]
    r = client.get(f"/api/automations/{auto_id}", headers=h)
    assert r.json()["enabled"] is False
    assert r.json()["config"]["timezone"] == "Asia/Kolkata"
    assert r.json()["next_run"].endswith("T03:30:00")
    # Editing in a misspelt timezone refuses; zone unchanged.
    r = client.put(f"/api/automations/{auto_id}", headers=h, json={
        **auto, "config": {"message": "hi",
                           "timezome": "Asia/Kolkata"}})
    assert r.status_code == 422, r.text
    r = client.get(f"/api/automations/{auto_id}", headers=h)
    assert r.json()["config"]["timezone"] == "Asia/Kolkata"

    # Triggers read the same zone spellings automations do,
    # refuse misspelt config keys, and are born off.
    trig = {"name": "T", "kind": "cron", "cron_expr": "0 9 * * *",
            "target_kind": "agent_task",
            "config": {"task": "hi", "timezone": "asia/kolkata"}}
    r = client.post("/api/run-triggers", headers=h, json=trig)
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    assert r.json()["config"]["timezone"] == "Asia/Kolkata"
    assert r.json()["next_fire_at"].endswith("T03:30:00+00:00") or \
        "T03:30:00" in r.json()["next_fire_at"]
    r = client.post("/api/run-triggers", headers=h, json={
        **trig, "name": "T2",
        "config": {"task": "hi",
                   "timezone": "India Standard Time"}})
    assert r.status_code == 201, r.text
    assert r.json()["config"]["timezone"] == "Asia/Kolkata"
    for payload in (
            {**trig, "name": "T3",
             "config": {"task": "hi", "timezome": "Asia/Kolkata"}},
            {**trig, "name": "T4", "frobnicate": 1}):
        r = client.post("/api/run-triggers", headers=h, json=payload)
        assert r.status_code == 422, r.text
    # Connections: unknown key refuses, omitted switch is off.
    r = client.post("/api/automation-integrations", headers=h, json={
        "type": "webhook", "name": "Hook",
        "target": "https://example.com/hook", "frobnicate": 1})
    assert r.status_code == 422, r.text
    r = client.post("/api/automation-integrations", headers=h, json={
        "type": "webhook", "name": "Hook",
        "target": "https://example.com/hook"})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False


def test_undo_quarantine_still_holds(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # Automation delete -> undo brings it back switched off.
    r = client.post("/api/automations", headers=h, json={
        "name": "Undo me", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "hi", "timezone": "IST"}})
    auto_id = r.json()["id"]
    r = client.delete(f"/api/automations/{auto_id}", headers=h)
    assert r.status_code == 200, r.text
    journal_id = r.json().get("undo_journal_id")
    assert journal_id, r.text
    r = client.post(f"/api/undo/{journal_id}", headers=h, json={})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/automations/{auto_id}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False

    # Draft delete -> undo brings back an unsent draft.
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": "Hi", "body": "x"})
    draft_id = r.json()["id"]
    r = client.delete(f"/api/email/drafts/{draft_id}", headers=h)
    assert r.status_code == 200, r.text
    journal_id = r.json().get("undo_journal_id")
    assert journal_id, r.text
    r = client.post(f"/api/undo/{journal_id}", headers=h, json={})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/email/drafts/{draft_id}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "draft"
    assert r.json()["sent_at"] is None
