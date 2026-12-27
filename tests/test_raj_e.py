"""Round AJ lane E — life/email/calendar/automations.

Reproduce-first, fresh beyond RAI-E: misspelt query keys were
still ignored on the lane's remaining reads (lists, exports,
single items, run/briefing/attempt history, scheduled-runs,
undo history), so ``?limt=5`` silently returned the default
page and ``?frobnicate=`` widened nothing visibly; a DELETE
with an unknown query key (``?confirm=false`` misspelt or
refusal-shaped) still deleted; the undo actions ignored any
body keys and ran, consuming the one undo; run/attempt
history stopped at 50 rows and briefings at the page size
with no total, so older history was silently cut. Born-off,
IST 9am = 9am, off-means-off, email never auto-sends and
undo-restores-off still hold.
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


def _client(tmp_path, monkeypatch, name="raj_e.db"):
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


def _auth(client, username="raj_e_user"):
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


def _make_automation(client, h):
    r = client.post("/api/automations", headers=h, json={
        "name": "Morning", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "hi", "timezone": "Asia/Kolkata"}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_misspelt_query_keys_refuse_on_lane_reads(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h)
    r = client.post("/api/automation-integrations", headers=h, json={
        "type": "webhook_out", "name": "Hook",
        "target": "https://example.com/hook"})
    assert r.status_code == 201, r.text
    intg_id = r.json()["id"]
    r = client.post("/api/calendar/events", headers=h, json={
        "title": "Class", "timezone": "Asia/Kolkata",
        "starts_at": "2027-01-01T09:00:00+05:30",
        "ends_at": "2027-01-01T10:00:00+05:30"})
    assert r.status_code == 201, r.text
    event_id = r.json()["id"]
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": "S", "body": "b"})
    assert r.status_code == 201, r.text
    draft_id = r.json()["id"]

    for url in (
            "/api/life/export?frobnicate=1",
            "/api/calendar/export.ics?frobnicate=1",
            "/api/calendar/subscriptions?frobnicate=1",
            f"/api/calendar/events/{event_id}?frobnicate=1",
            "/api/email/accounts?frobnicate=1",
            f"/api/email/drafts/{draft_id}?frobnicate=1",
            "/api/automations?frobnicate=1",
            f"/api/automations/{auto_id}?frobnicate=1",
            f"/api/automations/{auto_id}/runs?limt=5",
            f"/api/automations/{auto_id}/briefings?limt=5",
            "/api/automation-integrations?frobnicate=1",
            f"/api/automation-integrations/{intg_id}?frobnicate=1",
            f"/api/automation-integrations/{intg_id}/attempts?limt=5",
            "/api/scheduled-runs?frobnicate=1",
            "/api/undo?limt=5"):
        r = client.get(url, headers=h)
        assert r.status_code == 422, (url, r.text)
        assert "not" in r.json()["detail"], (url, r.text)

    # The plain reads still work.
    for url in ("/api/life/export", "/api/calendar/export.ics",
                "/api/automations", f"/api/automations/{auto_id}",
                f"/api/automations/{auto_id}/runs",
                f"/api/automations/{auto_id}/briefings?limit=5",
                "/api/scheduled-runs", "/api/undo?limit=5"):
        r = client.get(url, headers=h)
        assert r.status_code == 200, (url, r.text)


def test_delete_with_unknown_query_key_deletes_nothing(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h)
    r = client.post("/api/automation-integrations", headers=h, json={
        "type": "webhook_out", "name": "Hook",
        "target": "https://example.com/hook"})
    intg_id = r.json()["id"]
    r = client.post("/api/life/entries", headers=h, json={
        "kind": "reminder", "title": "Keep me"})
    assert r.status_code == 201, r.text
    life_id = r.json()["entry"]["id"]
    r = client.post("/api/calendar/events", headers=h, json={
        "title": "Class", "timezone": "Asia/Kolkata",
        "starts_at": "2027-01-01T09:00:00+05:30",
        "ends_at": "2027-01-01T10:00:00+05:30",
        "recurrence": {"freq": "daily", "count": 3}})
    assert r.status_code == 201, r.text
    event_id = r.json()["id"]
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": "S", "body": "b"})
    draft_id = r.json()["id"]

    from backend.calendar_models import CalendarSubscription
    from backend.email_models import EmailAccount
    uid = _user_id()
    _seed([
        CalendarSubscription(
            id="subraj1", user_id=uid, name="Ext",
            url_encrypted=b"x", url_host="example.com",
            enabled=False),
        EmailAccount(
            id="acctraj1", user_id=uid,
            email_address="me@example.com",
            password_encrypted=b"x",
            imap_host="imap.example.com",
            smtp_host="smtp.example.com", enabled=False),
    ])

    for url in (f"/api/life/entries/{life_id}?confirm=false",
                f"/api/calendar/events/{event_id}?confirm=false",
                "/api/calendar/subscriptions/subraj1?confirm=false",
                "/api/email/accounts/acctraj1?confirm=false",
                f"/api/email/drafts/{draft_id}?confirm=false",
                f"/api/automations/{auto_id}?confirm=false",
                f"/api/automation-integrations/{intg_id}?confirm=false",
                f"/api/calendar/events/{event_id}/exceptions"
                "?occurrence_start=2027-01-02T03:30:00Z"
                "&frobnicate=1"):
        r = client.delete(url, headers=h)
        assert r.status_code == 422, (url, r.text)

    # Nothing was deleted.
    assert client.get("/api/life/entries", headers=h).json()[
        "total"] == 1
    assert client.get(f"/api/calendar/events/{event_id}",
                      headers=h).status_code == 200
    assert len(client.get("/api/calendar/subscriptions",
                          headers=h).json()["subscriptions"]) == 1
    assert len(client.get("/api/email/accounts", headers=h).json()[
        "accounts"]) == 1
    assert len(client.get("/api/email/drafts", headers=h).json()[
        "drafts"]) == 1
    assert client.get(f"/api/automations/{auto_id}",
                      headers=h).status_code == 200
    assert client.get(f"/api/automation-integrations/{intg_id}",
                      headers=h).status_code == 200


def test_undo_unknown_keys_do_not_consume_the_undo(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h)
    # Switch it on, delete it, then a junk-key undo must refuse
    # and leave the one undo unconsumed.
    r = client.put(f"/api/automations/{auto_id}", headers=h, json={
        "name": "Morning", "trigger": "daily@09:00",
        "action": "chat", "enabled": True,
        "config": {"message": "hi", "timezone": "Asia/Kolkata"}})
    assert r.status_code == 200, r.text
    r = client.delete(f"/api/automations/{auto_id}", headers=h)
    assert r.status_code == 200, r.text
    undo_id = r.json()["undo_journal_id"]
    for url in (f"/api/undo/{undo_id}", "/api/undo/last"):
        r = client.post(url, headers=h, json={"frobnicate": 1})
        assert r.status_code == 422, (url, r.text)
    assert client.get(f"/api/automations/{auto_id}",
                      headers=h).status_code == 404
    # The plain undo still works and restores it switched off.
    r = client.post(f"/api/undo/{undo_id}", headers=h, json={})
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    assert detail["enabled"] is False


def test_history_lists_state_their_total(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h)
    r = client.post("/api/automation-integrations", headers=h, json={
        "type": "webhook_out", "name": "Hook",
        "target": "https://example.com/hook"})
    intg_id = r.json()["id"]
    uid = _user_id()

    from backend.automation_integration_models import (
        IntegrationPostAttempt)
    from backend.models import AutomationRun, BriefingDelivery
    _seed(
        [AutomationRun(id=f"run{i:03d}", automation_id=auto_id,
                       user_id=uid, status="done")
         for i in range(51)]
        + [IntegrationPostAttempt(
            id=f"att{i:03d}", integration_id=intg_id,
            user_id=uid, status="failed") for i in range(51)]
        + [BriefingDelivery(
            id=f"brf{i:03d}", automation_id=auto_id,
            user_id=uid, title=f"B{i}", content="x")
           for i in range(3)])

    runs = client.get(f"/api/automations/{auto_id}/runs",
                      headers=h).json()
    assert len(runs["runs"]) == 50
    assert runs["total"] == 51 and runs["has_more"] is True
    attempts = client.get(
        f"/api/automation-integrations/{intg_id}/attempts",
        headers=h).json()
    assert len(attempts["attempts"]) == 50
    assert attempts["total"] == 51 and attempts["has_more"] is True
    briefings = client.get(
        f"/api/automations/{auto_id}/briefings?limit=2",
        headers=h).json()
    assert len(briefings["briefings"]) == 2
    assert briefings["total"] == 3 and briefings["has_more"] is True


def test_invariants_still_hold(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    auto_id = _make_automation(client, h)
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    # Born off; 9am IST is 03:30 UTC, never 9am UTC.
    assert detail["enabled"] is False
    assert detail["next_run"].endswith("T03:30:00")
    # Off means off: run-now refuses while switched off.
    r = client.post(f"/api/automations/{auto_id}/run",
                    headers=h, json={})
    assert r.status_code == 409, r.text
    # Email never auto-sends: no confirm, no send.
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["a@example.com"], "subject": "S", "body": "b"})
    draft_id = r.json()["id"]
    r = client.post(f"/api/email/drafts/{draft_id}/send",
                    headers=h, json={})
    assert r.status_code == 422, r.text
    assert client.get("/api/email/drafts", headers=h).json()[
        "drafts"][0]["status"] == "draft"
