"""Round AK lane E — life/email/calendar/automations.

Reproduce-first, fresh beyond RAJ-E: RAJ-E refused unknown
query keys on reads/deletes and unknown body keys on undo,
but a mutating POST/PUT/PATCH still ignored an unknown query
key, so ``?confirm=false`` still created, switched on, sent
(email, with a confirming body), ran, acknowledged, queued
and undid; the remaining telling/night reads ignored
misspelt keys; no-body notification/telling/night actions
ignored junk body keys and ran; telling/night body models
accepted misspelt keys (``importnce`` acknowledged
everything, ``run_aftr`` queued for tonight); notification,
undo and night-queue lists cut silently with no total and
``limit=0`` silently became the default page. Born-off,
IST 9am = 9am, never-auto-send and undo-restores-off hold.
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


def _client(tmp_path, monkeypatch, name="rak_e.db"):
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


def _auth(client, username="rak_e_user"):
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


def test_mutator_unknown_query_key_acts_on_nothing(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h)
    r = client.post("/api/life/entries", headers=h, json={
        "kind": "reminder", "title": "Keep"})
    life_id = r.json()["entry"]["id"]
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": "S", "body": "b"})
    draft_id = r.json()["id"]

    cases = [
        ("post", "/api/life/entries?confirm=false",
         {"kind": "reminder", "title": "Nope"}),
        ("patch", f"/api/life/entries/{life_id}?confirm=false",
         {"title": "Changed"}),
        ("post", "/api/life/calculate?confirm=false",
         {"expression": "1+1"}),
        ("post", "/api/life/reminders/notify-due?confirm=false", {}),
        ("post", "/api/email/drafts?confirm=false",
         {"to": ["a@example.com"], "subject": "X", "body": "y"}),
        ("put", f"/api/email/drafts/{draft_id}?confirm=false",
         {"to": ["a@example.com"], "subject": "Changed",
          "body": "b"}),
        ("post", f"/api/email/drafts/{draft_id}/duplicate"
                 "?confirm=false", {}),
        ("post", f"/api/email/drafts/{draft_id}/send?confirm=false",
         {"confirm": True}),
        ("post", "/api/calendar/events?confirm=false", {
            "title": "Class", "timezone": "Asia/Kolkata",
            "starts_at": "2027-01-01T09:00:00+05:30",
            "ends_at": "2027-01-01T10:00:00+05:30"}),
        ("post", "/api/calendar/reminders/run?confirm=false", {}),
        ("post", "/api/automations?confirm=false", _AUTO),
        ("put", f"/api/automations/{auto_id}?confirm=false",
         {**_AUTO, "enabled": True}),
        ("post", f"/api/automations/{auto_id}/run?confirm=false", {}),
        ("put", "/api/scheduled-runs?confirm=false",
         {"enabled": True}),
        ("post", "/api/automation-integrations?confirm=false", {
            "type": "webhook_out", "name": "Hook",
            "target": "https://example.com/hook"}),
        ("post", "/api/notifications/reconcile?confirm=false", {}),
        ("post", "/api/telling/collect?confirm=false", {}),
        ("post", "/api/telling/ack-all?confirm=false", {}),
        ("post", "/api/night/queue?confirm=false",
         {"kind": "briefing", "title": "Tonight"}),
        ("post", "/api/night/run-due?confirm=false", {}),
    ]
    for method, url, body in cases:
        r = getattr(client, method)(url, headers=h, json=body)
        assert r.status_code == 422, (method, url, r.text)

    # Nothing acted: one life entry unchanged, one draft still
    # a draft with its first subject, no event, one automation
    # still born off, scheduler still off, no integration,
    # nothing queued for tonight.
    life = client.get("/api/life/entries", headers=h).json()
    assert life["total"] == 1
    assert life["entries"][0]["title"] == "Keep"
    drafts = client.get("/api/email/drafts", headers=h).json()
    assert drafts["total"] == 1
    assert drafts["drafts"][0]["subject"] == "S"
    assert drafts["drafts"][0]["status"] == "draft"
    assert client.get("/api/calendar/events",
                      headers=h).json()["total"] == 0
    autos = client.get("/api/automations", headers=h).json()
    assert len(autos["automations"]) == 1
    assert autos["automations"][0]["enabled"] is False
    assert client.get("/api/scheduled-runs",
                      headers=h).json()["enabled"] is False
    assert client.get("/api/automation-integrations",
                      headers=h).json()["integrations"] == []
    assert client.get("/api/night/queue",
                      headers=h).json()["items"] == []


def test_undo_unknown_query_does_not_consume_the_undo(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h)
    r = client.put(f"/api/automations/{auto_id}", headers=h,
                   json={**_AUTO, "enabled": True})
    assert r.status_code == 200, r.text
    r = client.delete(f"/api/automations/{auto_id}", headers=h)
    undo_id = r.json()["undo_journal_id"]
    for url in (f"/api/undo/{undo_id}?confirm=false",
                "/api/undo/last?confirm=false"):
        r = client.post(url, headers=h, json={})
        assert r.status_code == 422, (url, r.text)
    assert client.get(f"/api/automations/{auto_id}",
                      headers=h).status_code == 404
    r = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    assert detail["enabled"] is False  # restored switched off


def test_telling_night_reads_refuse_misspelt_keys(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    for url in ("/api/telling?frobnicate=1",
                "/api/telling/what-needs-me?frobnicate=1",
                "/api/telling/settings?frobnicate=1",
                "/api/night/queue?limt=5",
                "/api/night/report?frobnicate=1",
                "/api/night/settings?frobnicate=1",
                "/api/night/suggestions?limt=5"):
        r = client.get(url, headers=h)
        assert r.status_code == 422, (url, r.text)
    for url in ("/api/telling", "/api/telling/settings",
                "/api/night/queue?limit=5", "/api/night/report",
                "/api/night/settings", "/api/night/suggestions"):
        r = client.get(url, headers=h)
        assert r.status_code == 200, (url, r.text)


def test_no_body_and_misspelt_body_keys_refuse(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = _user_id()
    from backend.models import Notification
    from backend.telling_models import TellingEvent
    _seed([
        Notification(id="noterak1", user_id=uid,
                     dedup_key="rak-note-1", kind="automation_done",
                     title="Done", body="x",
                     source_type="automation", source_id="a1"),
        TellingEvent(id="tellrak1", user_id=uid, source="reminder",
                     importance="needs-you", title="Pay rent",
                     dedupe_key=f"{uid}:rak-1"),
    ])

    cases = [
        ("post", "/api/notifications/noterak1/read",
         {"frobnicate": 1}),
        ("post", "/api/notifications/reconcile", {"frobnicate": 1}),
        ("post", "/api/telling/collect", {"frobnicate": 1}),
        ("post", "/api/telling/tellrak1/ack", {"frobnicate": 1}),
        # Misspelt importance used to acknowledge everything.
        ("post", "/api/telling/ack-all", {"importnce": "info"}),
        ("post", "/api/telling/spoken",
         {"event_ids": [], "frobnicate": 1}),
        ("put", "/api/telling/settings",
         {"settings": {}, "frobnicate": 1}),
        # Misspelt run_after queued for tonight instead.
        ("post", "/api/night/queue",
         {"kind": "briefing", "title": "Later",
          "run_aftr": "2999-01-01T00:00:00"}),
        ("post", "/api/night/run-due", {"forc": True}),
        ("put", "/api/night/settings",
         {"settings": {}, "frobnicate": 1}),
    ]
    for method, url, body in cases:
        r = getattr(client, method)(url, headers=h, json=body)
        assert r.status_code == 422, (method, url, r.text)

    notes = client.get("/api/notifications", headers=h).json()
    assert notes["notifications"][0]["read"] is False
    # The needs-you telling was not acknowledged by any junk
    # case: an info-only ack-all touches nothing, then the
    # plain single ack still works.
    r = client.post("/api/telling/ack-all", headers=h,
                    json={"importance": "info"})
    assert r.status_code == 200, r.text
    assert r.json()["acknowledged"] == 0
    r = client.post("/api/telling/tellrak1/ack", headers=h,
                    json={})
    assert r.status_code == 200, r.text
    assert client.get("/api/night/queue",
                      headers=h).json()["items"] == []

    # A junk-key cancel leaves the queued item queued.
    r = client.post("/api/night/queue", headers=h,
                    json={"kind": "briefing", "title": "Tonight"})
    assert r.status_code == 200, r.text
    item_id = r.json()["item"]["id"]
    r = client.post(f"/api/night/queue/{item_id}/cancel",
                    headers=h, json={"frobnicate": 1})
    assert r.status_code == 422, r.text
    items = client.get("/api/night/queue", headers=h).json()["items"]
    assert items[0]["status"] == "queued"
    r = client.post(f"/api/night/queue/{item_id}/cancel",
                    headers=h, json={})
    assert r.status_code == 200, r.text


def test_lists_state_totals_and_limits_refuse_plainly(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = _user_id()
    from backend.models import Notification
    from backend.night_models import NightItem
    _seed(
        [Notification(id=f"noterak{i}", user_id=uid,
                      dedup_key=f"rak-note-{i}",
                      kind="automation_done", title=f"N{i}",
                      body="x", source_type="automation",
                      source_id="a1") for i in range(3)]
        + [NightItem(id=f"nightrak{i}", user_id=uid,
                     kind="briefing", title=f"T{i}",
                     night_date="2027-01-01", status="queued")
           for i in range(2)])

    notes = client.get("/api/notifications?limit=2",
                       headers=h).json()
    assert len(notes["notifications"]) == 2
    assert notes["total"] == 3 and notes["has_more"] is True
    queue = client.get("/api/night/queue?limit=1",
                       headers=h).json()
    assert len(queue["items"]) == 1
    assert queue["total"] == 2 and queue["has_more"] is True

    # Undo history: two deletes, page of one states its total.
    for _ in range(2):
        auto_id = _make_automation(client, h)
        r = client.delete(f"/api/automations/{auto_id}", headers=h)
        assert r.status_code == 200, r.text
    undo = client.get("/api/undo?limit=1", headers=h).json()
    assert len(undo["entries"]) == 1
    assert undo["total"] >= 2 and undo["has_more"] is True

    # Unbounded lane lists state their exact total too.
    autos = client.get("/api/automations", headers=h).json()
    assert autos["total"] == len(autos["automations"])
    assert autos["has_more"] is False
    intgs = client.get("/api/automation-integrations",
                       headers=h).json()
    assert intgs["total"] == 0 and intgs["has_more"] is False
    accounts = client.get("/api/email/accounts", headers=h).json()
    assert accounts["total"] == 0 and accounts["has_more"] is False
    subs = client.get("/api/calendar/subscriptions",
                      headers=h).json()
    assert subs["total"] == 0 and subs["has_more"] is False

    window = client.get("/api/calendar/events", headers=h).json()
    assert window["total"] == 0 and window["has_more"] is False
    for url in ("/api/calendar/events?limit=0",
                "/api/calendar/events?offset=-1",
                "/api/notifications?limit=0",
                "/api/notifications?limit=-1",
                "/api/undo?limit=0",
                "/api/night/queue?limit=0",
                "/api/night/suggestions?limit=0",
                "/api/night/suggestions?lookback_days=0"):
        r = client.get(url, headers=h)
        assert r.status_code == 422, (url, r.text)
        # RAQ-E re-pin: RAM judge gave the negative calendar
        # page its own plain wording.
        assert ("at least 1" in r.json()["detail"]
                or "between 1 and 50" in r.json()["detail"]
                or "does not exist" in r.json()["detail"]), (url, r.text)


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
    assert client.get("/api/email/drafts", headers=h).json()[
        "drafts"][0]["status"] == "draft"
