"""Round AH lane E — judge pass on life/email/calendar/
automations/goals/memory.

Reproduce-first: the RAG-E no-silent-drop family still lived
one layer out. A goal created with ``status: done`` or a
``due_at`` saved planned with no date, a task created with
``status: done`` saved as backlog, goal/task/memory patches
with a misspelt key answered 200 and changed nothing, memory
create/move/edit/check/sweep/forget dropped unknown keys,
a memory import row ``kindd``/``valid_untill`` imported with
defaults and exact duplicate rows piled up, a life import
row ``due``/``timezone`` imported with the date dropped or
read as UTC, calendar import wrapper keys were ignored,
email flags/triage/reply/send/duplicate dropped unknown
keys (a misspelt bulk-triage ``accountt`` silently widened
to all mail), and scheduled-runs/run-now/life calculate/
convert accepted unknown keys beside the real ones.
Born-off, IST truth, never-auto-send and undo quarantine
still hold after the refusals.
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


def _client(tmp_path, monkeypatch, name="rah_e.db"):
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


def _auth(client, username="rah_e_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_goals_tasks_unknown_keys_refuse(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # status/due_at on create used to vanish (planned, no date).
    for payload in ({"title": "G", "status": "done"},
                    {"title": "G", "due_at": "2027-01-04T09:00:00+05:30"},
                    {"title": "G", "frobnicate": 1}):
        r = client.post("/api/goals", headers=h, json=payload)
        assert r.status_code == 422, r.text
    assert client.get("/api/goals", headers=h).json()["goals"] == []

    r = client.post("/api/goals", headers=h, json={"title": "Real"})
    assert r.status_code == 201, r.text
    gid = r.json()["id"]
    # Misspelt patch keys used to answer 200 and change nothing.
    for payload in ({"statuz": "done"}, {"parent_id": "x"}):
        r = client.patch(f"/api/goals/{gid}", headers=h, json=payload)
        assert r.status_code == 422, r.text
    r = client.patch(f"/api/goals/{gid}", headers=h,
                     json={"status": "done"})
    assert r.status_code == 200 and r.json()["status"] == "done"

    # Task status/due/timezone on create used to vanish too.
    for payload in ({"title": "T", "status": "done"},
                    {"title": "T", "due_at": "2027-01-04T09:00:00",
                     "timezone": "Asia/Kolkata"}):
        r = client.post(f"/api/goals/{gid}/tasks", headers=h,
                        json=payload)
        assert r.status_code == 422, r.text
    r = client.post(f"/api/goals/{gid}/tasks", headers=h,
                    json={"title": "T", "priority": "urgent"})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    assert r.json()["priority"] == "high"
    r = client.patch(f"/api/tasks/{tid}", headers=h,
                     json={"statuz": "done"})
    assert r.status_code == 422, r.text

    # Undo still restores the goal and relinks its task.
    r = client.delete(f"/api/goals/{gid}", headers=h)
    assert r.status_code == 200, r.text
    journal_id = r.json()["undo_journal_id"]
    r = client.post(f"/api/undo/{journal_id}", headers=h, json={})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/goals/{gid}", headers=h)
    assert r.status_code == 200, r.text
    r = client.get(f"/api/tasks/{tid}", headers=h)
    assert r.json()["goal_id"] == gid


def test_memory_unknown_keys_and_import_duplicates(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    r = client.post("/api/memory", headers=h, json={
        "content": "likes tea", "pinned": True})
    assert r.status_code == 422, r.text
    r = client.post("/api/memory", headers=h,
                    json={"content": "movable fact"})
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    for method, url, payload in (
            ("put", f"/api/memory/{mid}/move",
             {"room": "kitchen", "drawer": "notes", "frobnicate": 1}),
            ("put", f"/api/memory/{mid}",
             {"content": "changed", "pinned": True}),
            ("post", "/api/memory/check",
             {"content": "x", "frobnicate": 1}),
            ("post", f"/api/memory/{mid}/review",
             {"decision": "approve", "frobnicate": 1}),
            ("post", "/api/memory/sweep", {"frobnicate": 1}),
            ("post", "/api/memory/forget",
             {"room": "nope", "confirm": True, "frobnicate": 1}),
            ("post", "/api/memory/extract",
             {"text": "x", "frobnicate": 1}),
            ("post", "/api/memory/transcripts",
             {"chat_id": "c1", "role": "user", "text": "hi",
              "frobnicate": 1})):
        r = getattr(client, method)(url, headers=h, json=payload)
        assert r.status_code == 422, (url, r.text)
    rows = client.get("/api/memory", headers=h).json()
    assert [row["content"] for row in rows] == ["movable fact"]

    # Misspelt import keys refuse the whole file; nothing lands.
    r = client.post("/api/memory/import", headers=h, json=[
        {"content": "imported one", "kindd": "episodic",
         "valid_untill": "2027-01-01"}])
    assert r.status_code == 422, r.text
    # Exact duplicate rows in one file import once, counted.
    # Export-shaped rows (id/status/origin) still restore,
    # born pending — the file cannot approve itself.
    row = {"id": "old-id", "content": "imported one",
           "kind": "semantic", "status": "active",
           "origin": "manual", "chat_id": "old-chat",
           "access_count": 3, "created_at": "2026-01-01T00:00:00Z"}
    r = client.post("/api/memory/import", headers=h,
                    json=[row, dict(row)])
    assert r.status_code == 201, r.text
    assert r.json()["imported"] == 1, r.text
    assert r.json()["skipped_duplicates"] == 1, r.text
    rows = client.get("/api/memory?limit=50", headers=h).json()
    imported = [x for x in rows if x["content"] == "imported one"]
    assert len(imported) == 1
    assert imported[0]["status"] == "pending"


def test_life_calendar_import_unknown_keys(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    for url, payload in (
            ("/api/life/calculate",
             {"expression": "2+2", "frobnicate": 1}),
            ("/api/life/convert",
             {"value": 1, "from_unit": "km", "to_unit": "m",
              "frobnicate": 1})):
        r = client.post(url, headers=h, json=payload)
        assert r.status_code == 422, r.text

    # Misspelt due / a timezone beside a naive due used to
    # import with the date dropped or read as UTC. The row is
    # counted unreadable instead; nothing silently shifts.
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "entries": [
            {"kind": "reminder", "title": "Call",
             "due": "2027-01-04T09:00:00+05:30"},
            {"kind": "reminder", "title": "Call2",
             "due_at": "2027-01-04T09:00:00",
             "timezone": "Asia/Kolkata"},
            {"kind": "reminder", "title": "Call3",
             "due_at": "2027-01-04T09:00:00+05:30"}]})
    assert r.status_code == 201, r.text
    assert r.json() == {"imported": 1, "skipped_duplicates": 0,
                        "skipped_invalid": 2}, r.text
    entries = client.get("/api/life/entries", headers=h).json()
    assert entries["total"] == 1
    assert entries["entries"][0]["due_at"] == "2027-01-04T03:30:00Z"
    # Top-level unknown keys refuse; export round-trip dedupes.
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1,
        "frobnicate": 1,
        "entries": [{"kind": "reminder", "title": "X"}]})
    assert r.status_code == 422, r.text
    exported = client.get("/api/life/export", headers=h).json()
    r = client.post("/api/life/import", headers=h, json=exported)
    assert r.status_code == 201, r.text
    assert r.json()["skipped_duplicates"] == 1, r.text

    # Calendar wrapper keys refuse; IST import + re-import
    # dedupe by UID still hold.
    ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
           "UID:rah1@x\r\nDTSTAMP:20270101T000000Z\r\n"
           "DTSTART;TZID=Asia/Kolkata:20270104T090000\r\n"
           "DTEND;TZID=Asia/Kolkata:20270104T100000\r\n"
           "SUMMARY:IST event\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    r = client.post("/api/calendar/import", headers=h, json={
        "ics_text": ics, "timezone": "Asia/Kolkata"})
    assert r.status_code == 422, r.text
    r = client.post("/api/calendar/import", headers=h,
                    json={"ics_text": ics})
    assert r.status_code == 200 and r.json()["imported"] == 1, r.text
    r = client.post("/api/calendar/import", headers=h,
                    json={"ics_text": ics})
    assert r.json()["imported"] == 0 and r.json()["updated"] == 1
    r = client.get("/api/calendar/events", headers=h, params={
        "start": "2027-01-01T00:00:00Z",
        "end": "2027-02-01T00:00:00Z"})
    events = r.json()["events"]
    assert len(events) == 1
    assert events[0]["starts_at"] == "2027-01-04T03:30:00Z"
    assert events[0]["timezone"] == "Asia/Kolkata"


def test_email_unknown_keys_never_widen_or_send(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # A misspelt bulk-triage account used to widen to all mail.
    r = client.post("/api/email/triage", headers=h,
                    json={"accountt": "some-account"})
    assert r.status_code == 422, r.text
    # Flags/triage/reply unknown keys refuse before any effect.
    for url, payload in (
            ("/api/email/messages/nope/flags", {"read": True}),
            ("/api/email/messages/nope/triage",
             {"use_modell": True}),
            ("/api/email/messages/nope/reply-draft",
             {"instructoin": "be brief"})):
        r = client.post(url, headers=h, json=payload)
        assert r.status_code == 422, (url, r.text)

    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": "Hi", "body": "x"})
    assert r.status_code == 201, r.text
    did = r.json()["id"]
    # Duplicate/send unknown keys refuse; copy never appears,
    # draft stays unsent (never auto-send).
    r = client.post(f"/api/email/drafts/{did}/duplicate",
                    headers=h, json={"send_now": True})
    assert r.status_code == 422, r.text
    r = client.post(f"/api/email/drafts/{did}/send", headers=h,
                    json={"confirm": True, "frobnicate": 1})
    assert r.status_code == 422, r.text
    drafts = client.get("/api/email/drafts", headers=h).json()
    assert drafts["total"] == 1
    assert drafts["drafts"][0]["status"] == "draft"
    # A plain copy still works and is born an unsent draft.
    r = client.post(f"/api/email/drafts/{did}/duplicate",
                    headers=h, json={})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "draft"
    assert r.json()["sent_at"] is None


def test_automation_switches_unknown_keys_born_off(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # Unknown key beside enabled must not switch anything on.
    r = client.put("/api/scheduled-runs", headers=h, json={
        "enabled": True, "frobnicate": 1})
    assert r.status_code == 422, r.text
    r = client.get("/api/scheduled-runs", headers=h)
    assert r.json()["enabled"] is False

    r = client.post("/api/automations", headers=h, json={
        "name": "Morning", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "hi", "timezone": "IST"}})
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]
    r = client.get(f"/api/automations/{auto_id}", headers=h)
    assert r.json()["enabled"] is False
    assert r.json()["next_run"].endswith("T03:30:00")
    # Run-now with an unknown key refuses instead of running
    # (or answering as if the key had been understood).
    r = client.post(f"/api/automations/{auto_id}/run", headers=h,
                    json={"frobnicate": 1})
    assert r.status_code == 422, r.text
