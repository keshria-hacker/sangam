"""Round AC lane E — life/email/calendar/automations/knowledge.

Fresh hunt found the same silent-change family the earlier lanes
closed elsewhere, still open on these journeys: a life-data import
silently cut long titles/notes/categories and stringified
wrong-shape values (a list due date 500'd the whole import), a
naive life due time ("28 Jan 2027 9:00 am" in India) was stored as
9am UTC so the reminder fired/showed at 2:30pm IST, an automation
end date in Asia/Kolkata ran until 5:29am IST the next morning
(end of day was UTC), watched-folder/calendar-link/email-account
names, labels and passwords were stringified or silently cut, and
an email search limit of 0 or 1.9 silently became 100 or 1.
"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch, name="rac_e.db"):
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


def _auth(client, username="rac_e_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}, data


def test_life_import_never_cuts_stringifies_or_500s(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    r = client.post("/api/life/import", headers=h, json={
        "format": "sangam-life-data", "version": 1, "entries": [
            {"kind": "reminder", "title": "t" * 201},
            {"kind": "reminder", "title": "ok note", "note": "n" * 2001},
            {"kind": "reminder", "title": "ok cat", "category": "c" * 61},
            {"kind": "reminder", "title": ["Call bank"]},
            {"kind": "reminder", "title": "ok", "note": ["secret"]},
            {"kind": "expense", "title": "Tea", "amount": 10,
             "currency": "RUPEES-EXTRA-LONG"},
            {"kind": "reminder", "title": "bad due", "due_at": ["2027-01-28"]},
            {"kind": "reminder", "title": "bad created",
             "created_at": {"day": 1}},
            {"kind": "reminder", "title": "Call school", "done": False},
        ]})
    assert r.status_code == 201, r.text
    assert r.json() == {"imported": 1, "skipped_duplicates": 0,
                        "skipped_invalid": 8}
    rows = client.get("/api/life/entries", headers=h).json()["entries"]
    assert [row["title"] for row in rows] == ["Call school"]


def test_life_naive_due_time_is_local_wall_time(tmp_path, monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Kolkata")
    time.tzset()
    try:
        client = _client(tmp_path, monkeypatch)
        h, _ = _auth(client)
        for due in ("28 Jan 2027 9:00 am", "2027-01-28T09:00:00"):
            r = client.post("/api/life/entries", headers=h, json={
                "kind": "reminder", "title": f"Due {due}",
                "due_at": due})
            assert r.status_code == 201, r.text
            # 9am in India is 03:30 UTC, never 09:00 UTC (2:30pm IST).
            assert r.json()["entry"]["due_at"] == \
                "2027-01-28T03:30:00Z", due
        # An explicit offset still means exactly that instant.
        r = client.post("/api/life/entries", headers=h, json={
            "kind": "reminder", "title": "Offset",
            "due_at": "2027-01-28T09:00:00+05:30"})
        assert r.json()["entry"]["due_at"] == "2027-01-28T03:30:00Z"
    finally:
        monkeypatch.delenv("TZ", raising=False)
        time.tzset()


def test_automation_end_date_ends_in_its_timezone(tmp_path, monkeypatch):
    from backend.automations import parse_expires_at

    # Plain date = end of that day where the automation lives.
    assert parse_expires_at("2027-01-31", "Asia/Kolkata").isoformat() == \
        "2027-01-31T18:29:59+00:00"
    assert parse_expires_at("2027-01-31", "America/New_York").isoformat() == \
        "2027-02-01T04:59:59+00:00"
    # No timezone keeps the old UTC end of day.
    assert parse_expires_at("2027-01-31").isoformat() == \
        "2027-01-31T23:59:59+00:00"

    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    r = client.post("/api/automations", headers=h, json={
        "name": "IST ends", "trigger": "daily@09:00", "action": "chat",
        "config": {"message": "hi", "timezone": "Asia/Kolkata"},
        "expires_at": "2027-01-31"})
    assert r.status_code == 201, r.text
    got = client.get(f"/api/automations/{r.json()['id']}",
                     headers=h).json()
    assert got["expires_at"].startswith("2027-01-31T18:29:59"), got
    assert got["enabled"] is False  # born off, as always


def test_watched_folder_name_and_token_never_stringified(
        tmp_path, monkeypatch):
    from backend.config import settings

    workspace = tmp_path / "workspace"
    (workspace / "notes").mkdir(parents=True)
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    for payload in ({"path": str(workspace / "notes"), "name": ["Notes"]},
                    {"path": str(workspace / "notes"), "name": "n" * 201},
                    {"path": str(workspace / "notes"), "kind": ["folder"]}):
        r = client.post("/api/knowledge/watched-folders", headers=h,
                        json=payload)
        assert r.status_code == 422, (str(payload)[:60], r.text)
    assert client.get("/api/knowledge/watched-folders",
                      headers=h).json()["sources"] == []

    r = client.post("/api/knowledge/watched-folders", headers=h, json={
        "path": str(workspace / "notes"), "name": "Notes"})
    assert r.status_code == 200, r.text
    source_id = r.json()["source"]["id"]
    for patch in ({"name": ["Renamed"]}, {"name": "n" * 201},
                  {"name": "   "}):
        r = client.patch(f"/api/knowledge/watched-folders/{source_id}",
                         headers=h, json=patch)
        assert r.status_code == 422, (patch, r.text)
    sources = client.get("/api/knowledge/watched-folders",
                         headers=h).json()["sources"]
    assert sources[0]["name"] == "Notes"


def test_calendar_link_name_never_cut_or_stringified(tmp_path, monkeypatch):
    import backend.api_routes.calendar_routes as cal_routes

    async def _no_sync(db, sub):
        return {"ok": True}

    monkeypatch.setattr(cal_routes, "sync_subscription", _no_sync)
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    for payload in (
            {"url": "https://example.com/cal.ics", "name": ["Holidays"]},
            {"url": "https://example.com/cal.ics", "name": "n" * 121},
            {"url": ["https://example.com/cal.ics"]},
            {"url": "https://example.com/" + "a" * 2000}):
        r = client.post("/api/calendar/subscriptions", headers=h,
                        json=payload)
        assert r.status_code == 422, (str(payload)[:60], r.text)
    assert client.get("/api/calendar/subscriptions",
                      headers=h).json()["subscriptions"] == []
    # Wrong-shape .ics text refuses plainly, never stringified.
    r = client.post("/api/calendar/import", headers=h,
                    json={"ics_text": ["BEGIN:VCALENDAR"]})
    assert r.status_code == 422, r.text


def test_email_account_fields_and_search_never_silently_changed(
        tmp_path, monkeypatch):
    import backend.email_inbox as inbox

    monkeypatch.setattr(
        inbox, "validate_mail_host",
        lambda host, port, allowed, label: (host, port))
    client = _client(tmp_path, monkeypatch)
    h, _ = _auth(client)
    base = {"email_address": "me@example.com", "password": "app-pass",
            "imap_host": "imap.example.com", "enabled": False}
    for patch in ({"password": ["app-pass"]},
                  {"label": ["Home"]}, {"label": "l" * 121},
                  {"username": "u" * 321},
                  {"from_name": ["Me"]}, {"from_name": "f" * 121}):
        r = client.post("/api/email/accounts", headers=h,
                        json={**base, **patch})
        assert r.status_code == 422, (str(patch)[:50], r.text)
    assert client.get("/api/email/accounts",
                      headers=h).json()["accounts"] == []

    r = client.post("/api/email/accounts", headers=h, json=base)
    assert r.status_code == 201, r.text
    acct_id = r.json()["id"]
    # Update: a list password must not replace the real one.
    r = client.put(f"/api/email/accounts/{acct_id}", headers=h, json={
        "email_address": "me@example.com",
        "imap_host": "imap.example.com", "password": ["new-pass"]})
    assert r.status_code == 422, r.text
    # Search/sync wrong shapes refuse before any mailbox work;
    # the account is off, so enable it in the DB to reach them.
    async def _enable():
        from backend.database import AsyncSessionLocal
        from backend.email_inbox import EmailAccount

        async with AsyncSessionLocal() as db:
            acct = await db.get(EmailAccount, acct_id)
            acct.enabled = True
            await db.commit()

    asyncio.run(_enable())
    import backend.api_routes.email_routes as email_routes

    async def _no_search(db, acct, query, folder="INBOX", limit=100):
        return {"ok": True, "query": query, "folder": folder,
                "limit": limit}

    monkeypatch.setattr(email_routes, "search_account", _no_search)
    for payload in ({"query": ["rent"]}, {"folder": ["INBOX"]},
                    {"query": "q" * 501}, {"limit": 0},
                    {"limit": 1.9}, {"limit": True}):
        r = client.post(f"/api/email/accounts/{acct_id}/search",
                        headers=h, json=payload)
        assert r.status_code == 422, (str(payload)[:50], r.text)
