"""Round AL lane E — life/email/calendar/automations.

Reproduce-first, fresh beyond RAK-E: the unread notification
total counted read mail too (total 3 / has_more true beside the
one unread row); five lists stated has_more with no offset to
reach the rest (notifications, undo, night queue, briefings,
runs, attempts) and the calendar window validated limit/offset
then ignored them; a repeated query key silently kept one value
(?kind=reminder&kind=expense) and a repeated JSON key kept the
last ({"enabled":false,"enabled":true} was born on,
{"confirm":false,"confirm":true} passed the send gate); a night
budget cap of true/"0.5" coerced to $1.00/$0.50; draft-create
silently ignored edit-only attachments_mode/remove indexes; a
life import ignored a wrong total and dropped updated_at (and
accepted wrong-shape id/overdue); an automation check kept
kind-irrelevant keys and a chat automation kept two different
messages, delivering one. Born-off, IST 9am = 9am,
never-auto-send and undo-restores-off hold.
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


def _client(tmp_path, monkeypatch, name="ral_e.db"):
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


def _auth(client, username="ral_e_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed(rows):
    from backend.database import AsyncSessionLocal

    async def _add():
        async with AsyncSessionLocal() as db:
            db.add_all(rows)
            await db.commit()

    asyncio.run(_add())


def _user_id():
    from sqlalchemy import select

    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _get():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User))).scalars().first().id

    return asyncio.run(_get())


_AUTO = {"name": "Morning", "trigger": "daily@09:00",
         "action": "chat",
         "config": {"message": "hi", "timezone": "Asia/Kolkata"}}


def _make_automation(client, h):
    r = client.post("/api/automations", headers=h, json=_AUTO)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _raw(client, method, url, h, text):
    return getattr(client, method)(
        url, headers={**h, "Content-Type": "application/json"},
        content=text)


def test_duplicate_query_and_json_keys_refuse(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h)
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": "S", "body": "b"})
    draft_id = r.json()["id"]

    for url in ("/api/life/entries?kind=reminder&kind=expense",
                "/api/notifications?limit=1&limit=50",
                "/api/calendar/events?limit=1&limit=50",
                "/api/email/messages?unread=true&unread=false",
                "/api/automations?x=1&x=2"):
        r = client.get(url, headers=h)
        assert r.status_code == 422, (url, r.text)

    # Repeated JSON keys: the last value used to win silently,
    # so a born-off / do-not-send spelling still acted.
    cases = [
        ("post", "/api/automations",
         '{"name":"A","trigger":"daily@09:00","action":"chat",'
         '"config":{"message":"hi","timezone":"Asia/Kolkata"},'
         '"enabled":false,"enabled":true}'),
        ("put", f"/api/automations/{auto_id}",
         '{"name":"Morning","trigger":"daily@09:00",'
         '"action":"chat","config":{"message":"hi",'
         '"timezone":"Asia/Kolkata"},"enabled":false,'
         '"enabled":true}'),
        ("put", "/api/scheduled-runs",
         '{"enabled":false,"enabled":true}'),
        ("post", f"/api/email/drafts/{draft_id}/send",
         '{"confirm":false,"confirm":true}'),
        ("post", "/api/email/drafts",
         '{"to":["a@example.com"],"subject":"one",'
         '"subject":"two","body":"b"}'),
        ("post", "/api/calendar/events",
         '{"title":"Class","title":"Other",'
         '"timezone":"Asia/Kolkata",'
         '"starts_at":"2027-01-01T09:00:00+05:30",'
         '"ends_at":"2027-01-01T10:00:00+05:30"}'),
        ("post", "/api/life/entries",
         '{"kind":"reminder","kind":"expense","title":"X",'
         '"amount":5}'),
        ("post", "/api/night/queue",
         '{"kind":"briefing","title":"T","title":"U"}'),
        ("put", "/api/telling/settings",
         '{"settings":{"enabled":true,"enabled":false}}'),
        ("post", "/api/automation-integrations",
         '{"type":"webhook_out","name":"H",'
         '"target":"https://example.com/hook",'
         '"enabled":false,"enabled":true}'),
    ]
    for method, url, text in cases:
        r = _raw(client, method, url, h, text)
        assert r.status_code == 422, (method, url, r.text)

    # Nothing acted on the repeated spelling.
    autos = client.get("/api/automations", headers=h).json()
    assert autos["total"] == 1
    assert autos["automations"][0]["enabled"] is False
    assert client.get("/api/scheduled-runs",
                      headers=h).json()["enabled"] is False
    drafts = client.get("/api/email/drafts", headers=h).json()
    assert drafts["total"] == 1
    assert drafts["drafts"][0]["status"] == "draft"
    assert client.get("/api/calendar/events",
                      headers=h).json()["total"] == 0
    assert client.get("/api/life/entries",
                      headers=h).json()["total"] == 0
    assert client.get("/api/night/queue",
                      headers=h).json()["items"] == []
    assert client.get("/api/automation-integrations",
                      headers=h).json()["integrations"] == []


def test_pagination_reaches_every_row_and_totals_are_exact(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = _user_id()
    from backend.automation_integration_models import (
        IntegrationPostAttempt,
    )
    from backend.models import (
        AutomationRun,
        BriefingDelivery,
        Notification,
    )
    from backend.night_models import NightItem
    auto_id = _make_automation(client, h)
    r = client.post("/api/automation-integrations", headers=h, json={
        "type": "webhook_out", "name": "Hook",
        "target": "https://example.com/hook"})
    intg_id = r.json()["id"]
    _seed(
        [Notification(id=f"noteral{i}", user_id=uid,
                      dedup_key=f"ral-note-{i}",
                      kind="automation_done", title=f"N{i}",
                      body="x", source_type="automation",
                      source_id="a1", read=i < 2)
         for i in range(3)]
        + [NightItem(id=f"nightral{i}", user_id=uid,
                     kind="briefing", title=f"T{i}",
                     night_date="2027-01-01", status="queued")
           for i in range(2)]
        + [BriefingDelivery(id=f"briefral{i}", user_id=uid,
                            automation_id=auto_id, title=f"B{i}",
                            content="c") for i in range(2)]
        + [AutomationRun(id=f"runral{i}", user_id=uid,
                         automation_id=auto_id, status="done")
           for i in range(2)]
        + [IntegrationPostAttempt(
            id=f"attral{i}", user_id=uid,
            integration_id=intg_id, status="failed")
           for i in range(2)])

    # Unread total counts unread only, not every notification.
    unread = client.get(
        "/api/notifications?unread_only=true&limit=50",
        headers=h).json()
    assert len(unread["notifications"]) == 1
    assert unread["total"] == 1 and unread["has_more"] is False

    # Every has_more list can page to its tail, disjointly.
    pages = [
        ("/api/notifications", "notifications", 3),
        ("/api/night/queue", "items", 2),
        (f"/api/automations/{auto_id}/briefings", "briefings", 2),
        (f"/api/automations/{auto_id}/runs", "runs", 2),
        (f"/api/automation-integrations/{intg_id}/attempts",
         "attempts", 2),
    ]
    for url, key, total in pages:
        first = client.get(f"{url}?limit=1&offset=0",
                           headers=h).json()
        second = client.get(f"{url}?limit=1&offset=1",
                            headers=h).json()
        assert first["total"] == total, (url, first)
        assert first["has_more"] is True, (url, first)
        assert len(first[key]) == 1 and len(second[key]) == 1
        assert first[key][0]["id"] != second[key][0]["id"], url
        tail = client.get(f"{url}?limit=1&offset={total - 1}",
                          headers=h).json()
        assert tail["has_more"] is False, (url, tail)
        r = client.get(f"{url}?limit=1&offset=-1", headers=h)
        assert r.status_code == 422, (url, r.text)

    # Undo history pages too.
    for _ in range(2):
        aid = _make_automation(client, h)
        assert client.delete(f"/api/automations/{aid}",
                             headers=h).status_code == 200
    first = client.get("/api/undo?limit=1&offset=0",
                       headers=h).json()
    second = client.get("/api/undo?limit=1&offset=1",
                        headers=h).json()
    assert first["total"] >= 2 and first["has_more"] is True
    assert first["entries"][0]["id"] != second["entries"][0]["id"]
    assert client.get("/api/undo?limit=1&offset=-1",
                      headers=h).status_code == 422

    # Calendar window: explicit limit/offset page the window;
    # no paging keys still returns the whole window (month view).
    for i in range(3):
        r = client.post("/api/calendar/events", headers=h, json={
            "title": f"E{i}", "timezone": "Asia/Kolkata",
            "starts_at": f"2027-01-0{i + 1}T09:00:00+05:30",
            "ends_at": f"2027-01-0{i + 1}T10:00:00+05:30"})
        assert r.status_code == 201, r.text
    window = ("start=2027-01-01T00:00:00Z"
              "&end=2027-01-10T00:00:00Z")
    whole = client.get(f"/api/calendar/events?{window}",
                       headers=h).json()
    assert len(whole["events"]) == 3 and whole["total"] == 3
    assert whole["has_more"] is False
    page = client.get(
        f"/api/calendar/events?{window}&limit=1&offset=1",
        headers=h).json()
    assert len(page["events"]) == 1 and page["total"] == 3
    assert page["has_more"] is True
    assert page["events"][0]["title"] == "E1"

    # Email lists state has_more / total like their neighbours.
    messages = client.get("/api/email/messages?limit=1",
                          headers=h).json()
    assert messages["total"] == 0 and messages["has_more"] is False
    folders = client.get("/api/email/folders", headers=h).json()
    assert folders["total"] == 0 and folders["has_more"] is False


def test_wrong_shape_and_ignored_details_refuse(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # Night budget cap: true / "0.5" coerced to a real cap.
    for cap in (True, "0.5"):
        r = client.post("/api/night/queue", headers=h, json={
            "kind": "agent", "title": "T", "task": "do",
            "budget_usd_cap": cap})
        assert r.status_code == 422, (cap, r.text)
    assert client.get("/api/night/queue",
                      headers=h).json()["items"] == []

    # Edit-only attachment details on draft create were ignored.
    for extra in ({"attachments_mode": "append"},
                  {"remove_attachment_indexes": [0]}):
        r = client.post("/api/email/drafts", headers=h, json={
            "to": ["a@example.com"], "subject": "S", "body": "b",
            **extra})
        assert r.status_code == 422, (extra, r.text)
    assert client.get("/api/email/drafts",
                      headers=h).json()["total"] == 0

    # Life import: a wrong total is not the export it claims;
    # wrong-shape id/overdue rows are counted, updated_at kept.
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "total": 99,
        "entries": [{"kind": "reminder", "title": "Imp"}]})
    assert r.status_code == 422, r.text
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "total": "1",
        "entries": [{"kind": "reminder", "title": "Imp"}]})
    assert r.status_code == 422, r.text
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "total": 3,
        "entries": [
            {"kind": "reminder", "title": "Kept",
             "created_at": "2026-01-01T00:00:00Z",
             "updated_at": "2026-06-01T00:00:00Z"},
            {"kind": "reminder", "title": "BadId", "id": 123},
            {"kind": "reminder", "title": "BadOverdue",
             "overdue": "yes"}]})
    assert r.status_code == 201, r.text
    assert r.json() == {"imported": 1, "skipped_duplicates": 0,
                        "skipped_invalid": 2}
    kept = client.get("/api/life/entries?q=Kept",
                      headers=h).json()["entries"][0]
    assert kept["created_at"] == "2026-01-01T00:00:00Z"
    assert kept["updated_at"] == "2026-06-01T00:00:00Z"

    # Automation check keys that belong to another kind, a
    # threshold a changed-check never reads, and two different
    # chat messages were kept while only one was ever used.
    base = {"name": "C", "trigger": "daily@09:00",
            "action": "chat"}
    for config in (
            {"message": "hi", "task": "different"},
            {"message": "hi", "check": {
                "kind": "url", "url": "https://example.com",
                "path": "notes.txt"}},
            {"message": "hi", "check": {
                "kind": "file", "path": "notes.txt",
                "source": "tasks"}},
            {"message": "hi", "check": {
                "kind": "internal", "source": "tasks",
                "url": "https://example.com"}},
            {"message": "hi", "check": {
                "kind": "url", "url": "https://example.com",
                "compare": "changed", "threshold": 5}}):
        r = client.post("/api/automations", headers=h,
                        json={**base, "config": config})
        assert r.status_code == 422, (config, r.text)
    assert client.get("/api/automations",
                      headers=h).json()["total"] == 0
    # The same message said both ways, and a clean check, save.
    r = client.post("/api/automations", headers=h, json={
        **base, "config": {"message": "hi", "task": "hi",
                           "timezone": "Asia/Kolkata",
                           "check": {"kind": "url",
                                     "url": "https://example.com"}}})
    assert r.status_code == 201, r.text


def test_invariants_still_hold(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h)
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    assert detail["enabled"] is False  # born off
    assert detail["next_run"].endswith("T03:30:00")  # 9am IST
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": "S", "body": "b"})
    draft_id = r.json()["id"]
    r = client.post(f"/api/email/drafts/{draft_id}/send",
                    headers=h, json={})
    assert r.status_code == 422, r.text  # never auto-sends
    # Undo of a delete restores the automation switched off.
    r = client.put(f"/api/automations/{auto_id}", headers=h,
                   json={**_AUTO, "enabled": True})
    assert r.status_code == 200, r.text
    r = client.delete(f"/api/automations/{auto_id}", headers=h)
    undo_id = r.json()["undo_journal_id"]
    r = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    assert detail["enabled"] is False
