"""P8-CHAT-2: chat remainder + calendar/email/automations remainder."""
from __future__ import annotations

import asyncio
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

MOCK = "mock::smoke-test"


def _api_client(tmp_path, monkeypatch):
    import backend.models  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p8chat2.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    client.cookies.clear()  # bearer only; cookie would override identity
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _seed_chat(username, messages):
    from backend.database import AsyncSessionLocal
    from backend.models import Chat, Message, User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(
                select(User).where(User.username == username))
            chat = Chat(title="Seed", model=MOCK, owner_id=user.id)
            db.add(chat)
            await db.flush()
            ids = []
            for role, content in messages:
                msg = Message(chat_id=chat.id, role=role, content=content,
                              model=MOCK if role == "assistant" else None)
                db.add(msg)
                await db.flush()
                ids.append(msg.id)
            await db.commit()
            return chat.id, ids

    return asyncio.run(seed())


# ------------------------------------------------------------- pure units
def test_timezone_aware_schedule():
    from backend.automations import parse_schedule, validate_check_config

    now = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)  # Saturday
    # 09:00 in Kolkata = 03:30 UTC same day.
    assert parse_schedule("daily@09:00", now=now,
                          tz_name="Asia/Kolkata") == \
        datetime(2026, 12, 12, 3, 30, tzinfo=UTC)
    # Cron Monday 09:00 Kolkata.
    assert parse_schedule("0 9 * * 1", now=now,
                          tz_name="Asia/Kolkata") == \
        datetime(2026, 12, 14, 3, 30, tzinfo=UTC)
    # No timezone: unchanged UTC behaviour.
    assert parse_schedule("daily@09:00", now=now) == \
        datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
    # DST: 09:00 New York in July is 13:00 UTC, in January 14:00 UTC.
    assert parse_schedule("daily@09:00",
                          now=datetime(2026, 7, 1, 0, 0, tzinfo=UTC),
                          tz_name="America/New_York").hour == 13
    assert parse_schedule("daily@09:00",
                          now=datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
                          tz_name="America/New_York").hour == 14
    assert validate_check_config({"timezone": "Nope/Zone"})
    assert validate_check_config({"budget_usd_per_run": -1})
    assert validate_check_config({"max_model_runs_per_day": 0})
    assert validate_check_config({
        "timezone": "Asia/Kolkata", "budget_usd_per_run": 0.5,
        "max_model_runs_per_day": 3,
        "check": {"kind": "internal", "source": "email_unread"}}) is None
    assert validate_check_config({
        "check": {"kind": "internal", "source": "calendar_today"}}) is None


def test_email_search_criteria():
    from backend.email_inbox import EmailError, build_search_criteria

    assert build_search_criteria("from:ops@example.com unseen invoice") == \
        ["FROM", '"ops@example.com"', "UNSEEN", "TEXT", '"invoice"']
    assert build_search_criteria('subject:"server down" since:2026-12-01') == \
        ["SUBJECT", '"server down"', "SINCE", "01-Dec-2026"]
    # Injection attempt stays inside the quoted TEXT value.
    crit = build_search_criteria('x" OR ALL')
    assert crit[0] == "TEXT" and "OR ALL" in crit[1]
    for bad in ("", "since:12-01-2026", "from:"):
        try:
            build_search_criteria(bad)
            raise AssertionError(bad)
        except EmailError:
            pass


def test_gotify_priority_overrides_pure():
    from backend.gotify import GotifyChannel, validate_priority_overrides

    assert validate_priority_overrides({"run_failed": 9}) == {"run_failed": 9}
    for bad in ({"nope": 1}, {"run_failed": 11}, {"run_failed": True}, []):
        try:
            validate_priority_overrides(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    ch = GotifyChannel(user_id="u", server_url="https://x.example",
                       priority_overrides_json='{"run_failed": 10}')
    assert ch.priority_for("run_failed") == 10
    assert ch.priority_for("run_finished") == 5  # default unchanged


def test_overview_card_and_command_text():
    from types import SimpleNamespace

    from backend.chat_remainder import command_result_text, overview_card

    msg = SimpleNamespace(
        id="m1", role="assistant", content="hello   world", model=MOCK,
        feedback="up", citations_json="[{}, {}]", tool_calls_json="[]",
        artifacts_json="[{}]", media_json=None, created_at=None)
    card = overview_card(0, msg, {"favourite": True, "versions": [{}]})
    assert card["excerpt"] == "hello world" and card["favourite"]
    assert card["citations"] == 2 and card["versions"] == 1
    text = command_result_text("echo hi", {"returncode": 0,
                                           "stdout": "hi", "stderr": ""}, 0.1)
    assert "exit 0" in text and "hi" in text


# ------------------------------------------------------------- chat API
def test_overview_favourite_lock_rewrite_drafts_pair(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8c2_user")
    # Second account seeded directly (registration may close after first).
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User

    async def _seed_other():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username="p8c2_other", password_salt=salt,
                        password_hash=_hash_password("StrongPass123!", salt)))
            await db.commit()

    asyncio.run(_seed_other())
    other = _auth(client, "p8c2_other")
    # Signing in as the second account ends the first session; sign
    # back in so `headers` is live again.
    headers = _auth(client, "p8c2_user")
    chat_id, ids = _seed_chat("p8c2_user", [
        ("user", "Explain gravity"), ("assistant", "Gravity pulls things.")])

    ov = client.get(f"/api/chats/{chat_id}/overview", headers=headers)
    assert ov.status_code == 200, ov.text
    data = ov.json()
    assert len(data["cards"]) == 2 and data["locked"] is False
    assert client.get(f"/api/chats/{chat_id}/overview",
                      headers=other).status_code == 404

    fav = client.post(
        f"/api/chats/{chat_id}/messages/{ids[1]}/favourite",
        json={"favourite": True}, headers=headers)
    assert fav.status_code == 200 and fav.json()["favourite"] is True
    ov = client.get(f"/api/chats/{chat_id}/overview", headers=headers).json()
    assert ov["cards"][1]["favourite"] is True

    rw = client.post(f"/api/chats/{chat_id}/messages/{ids[1]}/rewrite",
                     json={"style": "shorter", "model": MOCK},
                     headers=headers)
    assert rw.status_code == 200, rw.text
    assert rw.json()["versions"], "previous text kept as a version"
    bad = client.post(f"/api/chats/{chat_id}/messages/{ids[1]}/rewrite",
                      json={"style": "angrier", "model": MOCK},
                      headers=headers)
    assert bad.status_code == 422

    drafts = client.post(f"/api/chats/{chat_id}/messages/{ids[1]}/drafts",
                         json={"count": 3, "model": MOCK}, headers=headers)
    assert drafts.status_code == 200, drafts.text
    assert len(drafts.json()["drafts"]) == 3
    assert drafts.json()["saved"] is False

    pair = client.post(f"/api/chats/{chat_id}/message-pair",
                       json={"user_content": "Q?", "assistant_content": "A."},
                       headers=headers)
    assert pair.status_code == 201, pair.text

    lock = client.post(f"/api/chats/{chat_id}/lock",
                       json={"locked": True}, headers=headers)
    assert lock.status_code == 200 and lock.json()["locked"] is True
    for method, path, body in (
            ("post", f"/api/chats/{chat_id}/message-pair",
             {"user_content": "x", "assistant_content": "y"}),
            ("patch", f"/api/chats/{chat_id}/messages/{ids[1]}",
             {"content": "edit"}),
            ("post", f"/api/chats/{chat_id}/messages/{ids[1]}/rewrite",
             {"style": "shorter", "model": MOCK}),
            ("post", f"/api/chats/{chat_id}/background-command",
             {"command": "echo hi"})):
        resp = getattr(client, method)(path, json=body, headers=headers)
        assert resp.status_code == 423, (path, resp.text)
    # Overview still readable; unlock restores writes.
    assert client.get(f"/api/chats/{chat_id}/overview",
                      headers=headers).json()["locked"] is True
    client.post(f"/api/chats/{chat_id}/lock", json={"locked": False},
                headers=headers)
    assert client.post(f"/api/chats/{chat_id}/message-pair",
                       json={"user_content": "x", "assistant_content": "y"},
                       headers=headers).status_code == 201


def test_background_command_tiers(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8c2_cmd")
    chat_id, _ids = _seed_chat("p8c2_cmd", [("user", "hi"),
                                            ("assistant", "hello")])
    blocked = client.post(f"/api/chats/{chat_id}/background-command",
                          json={"command": "rm -rf /"}, headers=headers)
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["detail"]["tier"] == "block"

    ask = client.post(f"/api/chats/{chat_id}/background-command",
                      json={"command": "rm -rf ./no-such-dir-p8c2"},
                      headers=headers)
    assert ask.status_code == 409, ask.text
    assert ask.json()["detail"]["tier"] == "ask"

    # Entered TestClient keeps one portal loop alive across requests,
    # like the real server loop the background task runs on.
    with client:
        ok = client.post(f"/api/chats/{chat_id}/background-command",
                         json={"command": "echo p8chat2-hello"},
                         headers=headers)
        assert ok.status_code == 202, ok.text
        job_id = ok.json()["job_id"]
        deadline = time.time() + 20
        status = None
        while time.time() < deadline:
            got = client.get(
                f"/api/chats/{chat_id}/background-command/{job_id}",
                headers=headers)
            status = got.json()
            if status["status"] != "running":
                break
            time.sleep(0.2)
    assert status["status"] == "done", status
    assert status["returncode"] == 0 and status["message_id"]
    ov = client.get(f"/api/chats/{chat_id}/overview",
                    headers=headers).json()
    assert any("p8chat2-hello" in c["excerpt"] or
               c["model"] == "command" for c in ov["cards"])


# ------------------------------------------------- automations / brief
def test_daily_brief_and_briefing_sections(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8c2_brief")
    # Seed a calendar event today + unread mail directly.
    from backend.calendar_events import CalendarEvent
    from backend.database import AsyncSessionLocal
    from backend.email_inbox import EmailAccount, EmailMessageRow
    from backend.models import User
    from sqlalchemy import select

    async def seed():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(
                User.username == "p8c2_brief"))
            now = datetime.now(UTC).replace(tzinfo=None)
            db.add(CalendarEvent(
                user_id=user.id, title="Dentist",
                starts_at=now.replace(hour=10, minute=0),
                ends_at=now.replace(hour=11, minute=0), timezone="UTC"))
            acct = EmailAccount(user_id=user.id,
                                email_address="me@example.com",
                                imap_host="imap.example.com")
            acct.set_password("app-pw")
            db.add(acct)
            await db.flush()
            db.add(EmailMessageRow(
                user_id=user.id, account_id=acct.id, folder="INBOX", uid=1,
                subject="Invoice due", sender="billing@example.com",
                seen=False, date_at=now))
            await db.commit()

    asyncio.run(seed())
    brief = client.get("/api/briefing/today?timezone=UTC", headers=headers)
    assert brief.status_code == 200, brief.text
    data = brief.json()
    assert any(e["title"] == "Dentist" for e in data["calendar"])
    assert data["email"]["unread"] == 1
    assert client.get("/api/briefing/today?timezone=Nope/Zone",
                      headers=headers).status_code == 422

    created = client.post("/api/automations", json={
        "name": "Morning brief", "trigger": "daily@09:00", "enabled": True,
        "action": "briefing",
        "config": {"include": ["calendar", "email", "tasks"],
                   "timezone": "Asia/Kolkata"}}, headers=headers)
    assert created.status_code == 201, created.text
    auto_id = created.json()["id"]
    run = client.post(f"/api/automations/{auto_id}/run", headers=headers)
    assert run.status_code == 200, run.text
    deliveries = client.get(f"/api/automations/{auto_id}/briefings",
                            headers=headers).json()
    content = deliveries["briefings"][0]["content"]
    assert "Unread email: 1" in content and "Invoice due" in content


def test_per_automation_budget_daily_cap(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8c2_budget")
    created = client.post("/api/automations", json={
        "name": "Capped", "trigger": "daily", "action": "agent", "enabled": True,
        "config": {"task": "Say hi", "model": MOCK,
                   "max_model_runs_per_day": 1}}, headers=headers)
    assert created.status_code == 201, created.text
    auto_id = created.json()["id"]

    from backend.database import AsyncSessionLocal
    from backend.models import AutomationRun, User
    from sqlalchemy import select

    async def seed_run():
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(
                User.username == "p8c2_budget"))
            db.add(AutomationRun(
                id="run-p8c2seed1", automation_id=auto_id, user_id=user.id,
                status="completed", model_invoked=True,
                created_at=datetime.now(UTC)))
            await db.commit()

    asyncio.run(seed_run())
    run = client.post(f"/api/automations/{auto_id}/run", headers=headers)
    assert run.status_code == 200, run.text
    assert run.json()["status"] == "budget_blocked", run.text
    assert "daily cap" in run.json()["detail"]


def test_automation_timezone_next_run(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8c2_tz")
    created = client.post("/api/automations", json={
        "name": "Kolkata nine", "trigger": "daily@09:00", "action": "chat",
        "config": {"message": "hi", "timezone": "Asia/Kolkata"}},
        headers=headers)
    assert created.status_code == 201, created.text
    auto = client.get(f"/api/automations/{created.json()['id']}",
                      headers=headers).json()
    assert auto["next_run"].endswith("03:30:00+00:00") or \
        "T03:30" in auto["next_run"], auto["next_run"]
    bad = client.post("/api/automations", json={
        "name": "Bad tz", "trigger": "daily", "action": "chat",
        "config": {"message": "hi", "timezone": "Nope/Zone"}},
        headers=headers)
    assert bad.status_code == 422


# ------------------------------------------------------------- email API
def _raw(subject, sender, body):
    return (f"Subject: {subject}\r\nFrom: {sender}\r\n"
            f"To: me@example.com\r\nContent-Type: text/plain\r\n\r\n"
            f"{body}\r\n").encode()


def test_email_reconcile_and_server_search(tmp_path, monkeypatch):
    from backend import email_inbox
    monkeypatch.setattr(
        email_inbox, "_resolver",
        lambda _host, port=None: [(2, 1, 6, "", ("93.184.216.34", port or 0))])
    state = {"uids": [1, 2]}

    def fake_fetch(_acct, _pw, limit):
        msgs = [{"folder": "INBOX", "uid": u, "seen": False,
                 "flagged": False,
                 "raw": _raw(f"Mail {u}", "a@example.com", "body")}
                for u in state["uids"]]
        return {"folders": ["INBOX"], "messages": msgs[:limit],
                "folder_uids": {"INBOX": list(state["uids"])}}

    monkeypatch.setattr(email_inbox, "_imap_fetch", fake_fetch)
    monkeypatch.setattr(email_inbox, "_imap_search",
                        lambda _a, _p, folder, _criteria, _limit: {
                            "matched": 1, "messages": [{
                                "folder": folder, "uid": 99, "seen": False,
                                "flagged": True,
                                "raw": _raw("Old invoice",
                                            "billing@example.com", "pay")}]})
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8c2_mail")
    acct = client.post("/api/email/accounts", json={
        "email_address": "me@example.com", "password": "app-pw-123",
        "imap_host": "imap.example.com", "imap_port": 993,
        "imap_security": "ssl"}, headers=headers)
    assert acct.status_code == 201, acct.text
    acct_id = acct.json()["id"]
    out = client.post(f"/api/email/accounts/{acct_id}/sync", json={},
                      headers=headers).json()
    assert out["created"] == 2 and out["removed"] == 0
    # Server deletes uid 2; next sync reconciles it away.
    state["uids"] = [1]
    out = client.post(f"/api/email/accounts/{acct_id}/sync", json={},
                      headers=headers).json()
    assert out["removed"] == 1, out
    msgs = client.get("/api/email/messages", headers=headers).json()
    assert [m["subject"] for m in msgs["messages"]] == ["Mail 1"]
    # Server search finds mail beyond the sync window and saves it.
    found = client.post(f"/api/email/accounts/{acct_id}/search",
                        json={"query": "from:billing@example.com"},
                        headers=headers)
    assert found.status_code == 200, found.text
    assert found.json()["matched"] == 1
    assert found.json()["messages"][0]["subject"] == "Old invoice"


def test_gotify_priority_override_api(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client, "p8c2_gotify")
    put = client.put("/api/notifications/gotify", json={
        "server_url": "https://gotify.example.com", "token": "tok-123456",
        "events": {"run_failed": True},
        "priority_overrides": {"run_failed": 10}}, headers=headers)
    assert put.status_code == 200, put.text
    assert put.json()["priority_overrides"] == {"run_failed": 10}
    bad = client.put("/api/notifications/gotify", json={
        "server_url": "https://gotify.example.com",
        "priority_overrides": {"run_failed": 99}}, headers=headers)
    assert bad.status_code == 422


def test_frontend_wiring():
    panels = (_ROOT / "mainfiles/frontend/js/features/chat/chat_panels.js"
              ).read_text(encoding="utf-8")
    for needle in ("openOverview", "openRewrite", "openBackgroundCommand",
                   "background-command", "Conversation overview"):
        assert needle in panels
    view = (_ROOT / "mainfiles/frontend/js/features/chat/message_view.js"
            ).read_text(encoding="utf-8")
    for needle in ("overview-btn", "rewrite-btn", "bg-command-btn"):
        assert needle in view
    chat = (_ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
    assert "Queued — this will send when the upload finishes" in chat
    auto = (_ROOT / "mainfiles/frontend/js/features/automations/ui.js"
            ).read_text(encoding="utf-8")
    for needle in ("timezone", "budget_usd_per_run", "email_unread",
                   "calendar_today", "Today on your calendar"):
        assert needle in auto
    mail = (_ROOT / "mainfiles/frontend/js/features/email/email.js").read_text(encoding="utf-8")
    assert "Search server" in mail
