"""Round AI lane E — life/email/calendar/automations/knowledge.

Reproduce-first, fresh beyond RAH-E: an email account switched
off could still be tested (login with its password) and still
send a confirmed draft, while sync/search already refused it;
sync/search dropped unknown keys (a misspelt ``queryy``
searched everything, ``limt`` fetched the default page); a
calendar subscription saved switched off still fetched on
manual sync, and no-body action endpoints (subscription sync,
calendar reminders, life notify-due) ignored any keys sent,
including a refusal; misspelt query keys were ignored, so
``?timezome=Asia/Kolkata`` gave a UTC briefing day and
``?accountt=`` widened mail to every account; a watched
folder created with ``enabled: false`` was born on and synced
at once, its create/patch dropped unknown keys (``enabeld:
false`` answered 200 and stayed on); knowledge crawl/extract/
ingest/enrich/grounded dropped unknown keys (``save: false``
still saved the page, ``savee: true`` fetched and saved
nothing) and crawl caps/keywords were silently cut/coerced;
automation config keys belonging to another action (a backup
destination on a chat automation, a model/budget on a
deterministic action) were kept but never read; an integration
test and notebook writes dropped unknown keys. Born-off, IST
truth, never-auto-send and undo-off still hold.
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


def _client(tmp_path, monkeypatch, name="rai_e.db"):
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


def _auth(client, username="rai_e_user"):
    resp = client.post("/api/auth/register", json={
        "username": username, "password": "StrongPass123!"})
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_email_account(enabled):
    from sqlalchemy import select

    from backend.database import AsyncSessionLocal
    from backend.email_models import EmailAccount
    from backend.models import User

    async def _seed():
        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User))).scalars().first()
            acct = EmailAccount(
                user_id=user.id, email_address="me@example.com",
                password_encrypted=b"x", imap_host="imap.example.com",
                smtp_host="smtp.example.com", enabled=enabled)
            db.add(acct)
            await db.commit()
            return acct.id

    return asyncio.run(_seed())


def test_email_off_account_never_tests_or_sends(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    acct_id = _seed_email_account(enabled=False)

    import backend.api_routes.email_routes as email_routes
    calls = []

    async def fake_test(acct):
        calls.append("test")
        return {"ok": True, "folders": []}

    async def fake_send(db, acct, draft):
        calls.append("send")
        return {"ok": True, "status": "sent"}

    async def fake_sync(db, acct, limit=100):
        calls.append("sync")
        return {"ok": True, "fetched": 0}

    async def fake_search(db, acct, query, folder="INBOX", limit=100):
        calls.append("search")
        return {"messages": [], "total": 0}

    monkeypatch.setattr(email_routes, "test_account", fake_test)
    monkeypatch.setattr(email_routes, "send_draft", fake_send)
    monkeypatch.setattr(email_routes, "sync_account", fake_sync)
    monkeypatch.setattr(email_routes, "search_account", fake_search)

    # Off means off: no login test, no send, even confirmed.
    r = client.post(f"/api/email/accounts/{acct_id}/test",
                    headers=h, json={})
    assert r.status_code == 422, r.text
    assert "switched off" in r.json()["detail"]
    r = client.post("/api/email/drafts", headers=h, json={
        "account_id": acct_id, "to": ["a@example.com"],
        "subject": "Hi", "body": "x"})
    assert r.status_code == 201, r.text
    did = r.json()["id"]
    r = client.post(f"/api/email/drafts/{did}/send", headers=h,
                    json={"confirm": True})
    assert r.status_code == 422, r.text
    assert "switched off" in r.json()["detail"]
    drafts = client.get("/api/email/drafts", headers=h).json()
    assert drafts["drafts"][0]["status"] == "draft"
    assert calls == []

    # Unknown keys on test/sync/search refuse before any effect:
    # a misspelt query used to widen the search to all mail.
    for url, payload in (
            (f"/api/email/accounts/{acct_id}/test",
             {"dry_run": True}),
            (f"/api/email/accounts/{acct_id}/sync", {"limt": 5}),
            (f"/api/email/accounts/{acct_id}/search",
             {"queryy": "rent"}),
            (f"/api/email/accounts/{acct_id}/search",
             {"query": "rent", "folderr": "Sent"})):
        r = client.post(url, headers=h, json=payload)
        assert r.status_code == 422, (url, r.text)
        assert "not" in r.json()["detail"], (url, r.text)
    assert calls == []


def test_calendar_life_briefing_misspelt_keys_refuse(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # Saved switched off: manual sync must not fetch it anyway.
    r = client.post("/api/calendar/subscriptions", headers=h, json={
        "url": "https://example.com/cal.ics", "name": "Ext",
        "enabled": False})
    assert r.status_code == 201, r.text
    sub_id = r.json()["id"]
    assert r.json()["enabled"] is False
    r = client.post(f"/api/calendar/subscriptions/{sub_id}/sync",
                    headers=h, json={})
    assert r.status_code == 422, r.text
    assert "switched off" in r.json()["detail"]
    # No-body actions refuse keys they do not understand,
    # including a refusal-shaped one, instead of running.
    for url, payload in (
            (f"/api/calendar/subscriptions/{sub_id}/sync",
             {"frobnicate": 1}),
            ("/api/calendar/reminders/run", {"confirm": False}),
            ("/api/life/reminders/notify-due", {"frobnicate": 1})):
        r = client.post(url, headers=h, json=payload)
        assert r.status_code == 422, (url, r.text)
        assert "not" in r.json()["detail"], (url, r.text)
    # The plain calls still work.
    r = client.post("/api/calendar/reminders/run", headers=h, json={})
    assert r.status_code == 200, r.text
    r = client.post("/api/life/reminders/notify-due", headers=h,
                    json={})
    assert r.status_code == 200, r.text

    # Misspelt query keys refuse instead of silently widening
    # or falling back to UTC; the IST spellings still work.
    for url in ("/api/briefing/today?timezome=Asia/Kolkata",
                "/api/life/summary?tz_offset_minute=330",
                "/api/calendar/events?strat=2027-01-01T00:00:00Z",
                "/api/email/messages?accountt=some-account",
                "/api/email/drafts?qq=rent",
                "/api/life/entries?kindd=reminder"):
        r = client.get(url, headers=h)
        assert r.status_code == 422, (url, r.text)
    r = client.get("/api/briefing/today?timezone=IST", headers=h)
    assert r.status_code == 200, r.text
    r = client.get("/api/life/summary?tz_offset_minutes=330",
                   headers=h)
    assert r.status_code == 200, r.text


def test_knowledge_watched_and_fetch_keys_refuse(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    from backend.config import settings
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", workspace)
    folder = workspace / "notes"
    folder.mkdir()
    (folder / "a.txt").write_text("alpha quokka", encoding="utf-8")

    # enabled:false is honoured: born off, nothing synced yet.
    r = client.post("/api/knowledge/watched-folders", headers=h,
                    json={"path": str(folder), "name": "Notes",
                          "enabled": False})
    assert r.status_code == 200, r.text
    source = r.json()["source"]
    assert source["enabled"] is False, r.text
    assert r.json()["sync"]["added"] == 0, r.text
    sid = source["id"]
    detail = client.get(f"/api/knowledge/watched-folders/{sid}",
                        headers=h).json()
    assert detail["files"] == []
    # Misspelt/wrong-shape switch refuses; nothing else created.
    other = workspace / "other"
    other.mkdir()
    for payload in ({"path": str(other), "enabeld": False},
                    {"path": str(other), "enabled": "false"},
                    {"path": str(other), "frobnicate": 1}):
        r = client.post("/api/knowledge/watched-folders", headers=h,
                        json=payload)
        assert r.status_code == 422, r.text
    sources = client.get("/api/knowledge/watched-folders",
                         headers=h).json()["sources"]
    assert len(sources) == 1
    # Patch: a misspelt off-switch refuses and changes nothing;
    # the real switch still works both ways.
    r = client.patch(f"/api/knowledge/watched-folders/{sid}",
                     headers=h, json={"enabled": True})
    assert r.status_code == 200, r.text
    r = client.patch(f"/api/knowledge/watched-folders/{sid}",
                     headers=h, json={"enabeld": False})
    assert r.status_code == 422, r.text
    detail = client.get(f"/api/knowledge/watched-folders/{sid}",
                        headers=h).json()
    assert detail["source"]["enabled"] is True
    r = client.patch(f"/api/knowledge/watched-folders/{sid}",
                     headers=h, json={"enabled": False})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/knowledge/watched-folders/{sid}/sync",
                    headers=h, json={})
    assert r.status_code == 409, r.text
    # Sync/check refuse keys they do not understand.
    for action in ("sync", "check"):
        r = client.post(
            f"/api/knowledge/watched-folders/{sid}/{action}",
            headers=h, json={"frobnicate": 1})
        assert r.status_code == 422, (action, r.text)

    # Fetch-shaped routes refuse unknown keys before fetching:
    # save:false must not save, savee:true must not fetch.
    import backend.ingest_url as ingest_mod
    import backend.web_extract as extract_mod
    fetched = []

    async def fake_get_capped(url, **kwargs):
        fetched.append(url)
        return 200, {"content-type": "text/plain"}, b"hello page"

    async def fake_extract(url):
        fetched.append(url)
        return {"url": url, "title": "T", "markdown": "hello",
                "truncated": False}

    monkeypatch.setattr(ingest_mod, "get_capped", fake_get_capped)
    monkeypatch.setattr(extract_mod, "extract_url", fake_extract)
    for url, payload in (
            ("/api/knowledge/ingest-url",
             {"url": "https://example.com/a", "save": False}),
            ("/api/knowledge/extract",
             {"url": "https://example.com/b", "savee": True}),
            ("/api/knowledge/graph/enrich",
             {"node_id": "x", "enricher": "y", "frobnicate": 1}),
            ("/api/knowledge/grounded-answer",
             {"question": "what?", "frobnicate": 1})):
        r = client.post(url, headers=h, json=payload)
        assert r.status_code == 422, (url, r.text)
    assert fetched == []

    # Crawl caps/keywords: wrong shapes refuse plainly instead
    # of being coerced or silently cut; unknown keys too.
    for payload in (
            {"seed_url": "https://example.com", "approved": True,
             "max_page": 1},
            {"seed_url": "https://example.com", "approved": True,
             "max_pages": 1.9},
            {"seed_url": "https://example.com", "approved": True,
             "max_depth": True},
            {"seed_url": "https://example.com", "approved": True,
             "keywords": [{"word": "rent"}]},
            {"seed_url": "https://example.com", "approved": True,
             "keywords": ["x" * 101]}):
        r = client.post("/api/knowledge/crawl", headers=h,
                        json=payload)
        assert r.status_code == 422, r.text
        assert "not" in r.json()["detail"] or \
            "whole" in r.json()["detail"] or \
            "keywords" in r.json()["detail"], r.text


def test_automation_config_and_notebook_keys_refuse(
        tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    # Config keys for another action are kept-but-never-read
    # today; refuse plainly so nothing is believed saved.
    for payload in (
            {"name": "A", "trigger": "daily@09:00",
             "action": "chat",
             "config": {"message": "hi", "timezone": "IST",
                        "destination": "/tmp/backups"}},
            {"name": "A", "trigger": "daily@09:00",
             "action": "chat",
             "config": {"message": "hi", "model": "some-model",
                        "budget_usd_per_run": 1}},
            {"name": "A", "trigger": "daily@09:00",
             "action": "briefing",
             "config": {"include": ["weather"],
                        "message": "hi"}},
            {"name": "A", "trigger": "daily@09:00",
             "action": "dependency-brief",
             "config": {"manifest": "flask==3.0",
                        "releases": "flask"}},
            {"name": "A", "trigger": "daily@09:00",
             "action": "dependency-brief",
             "config": {"manifest": ["flask==3.0"]}}):
        r = client.post("/api/automations", headers=h, json=payload)
        assert r.status_code == 422, r.text
    assert client.get("/api/automations", headers=h).json()[
        "automations"] == []
    # A plain IST chat automation is still born off at 9am IST.
    r = client.post("/api/automations", headers=h, json={
        "name": "Morning", "trigger": "daily@09:00",
        "action": "chat",
        "config": {"message": "hi", "timezone": "IST"}})
    assert r.status_code == 201, r.text
    auto_id = r.json()["id"]
    detail = client.get(f"/api/automations/{auto_id}",
                        headers=h).json()
    assert detail["enabled"] is False
    assert detail["next_run"].endswith("T03:30:00")

    # Integration test refuses unknown keys before posting;
    # the connection itself is born off.
    r = client.post("/api/automation-integrations", headers=h,
                    json={"type": "webhook_out", "name": "Hook",
                          "target": "https://example.com/hook"})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    intg_id = r.json()["id"]
    r = client.post(f"/api/automation-integrations/{intg_id}/test",
                    headers=h, json={"confirm": False})
    assert r.status_code == 422, r.text

    # Notebook writes refuse unknown/misspelt keys.
    r = client.post("/api/notebooks", headers=h,
                    json={"name": "N", "frobnicate": 1})
    assert r.status_code == 422, r.text
    r = client.post("/api/notebooks", headers=h, json={"name": "N"})
    assert r.status_code == 201, r.text
    nb_id = r.json()["id"]
    r = client.put(f"/api/notebooks/{nb_id}", headers=h,
                   json={"nmae": "Renamed"})
    assert r.status_code == 422, r.text
    r = client.post(f"/api/notebooks/{nb_id}/notes", headers=h,
                    json={"title": "T", "content": "x",
                          "frobnicate": 1})
    assert r.status_code == 422, r.text
    r = client.post(f"/api/notebooks/{nb_id}/notes", headers=h,
                    json={"title": "T", "content": "x"})
    assert r.status_code == 201, r.text
    note_id = r.json()["id"]
    r = client.put(f"/api/notebooks/{nb_id}/notes/{note_id}",
                   headers=h, json={"contnet": "y"})
    assert r.status_code == 422, r.text
