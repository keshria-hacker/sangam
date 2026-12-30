"""Phase 12 P12-CAPABILITY — daily-driver gaps outside office/automation/poster.

Gaps closed (failing-first):
1. Quick notes: search must find notes older than the 200-row list cap
   (filter before limit, in SQL); UI gains search, in-place edit, full
   body, delete confirm + undo.
2. Calendar: search events by title/place/notes across all time (not
   just the visible window), month "+N more" opens that day, duplicate
   an event from the editor.
3. Email: local search understands the syntax the placeholder promises
   (from:/subject:/unseen/seen/flagged/since:/before:); UI gains
   load-more past 50, unread-only, bulk mark read/unread.
4. Files: kind filter (documents/images/code/data) + multi-file upload.
5. Human coding: unsaved-changes guard, truncated-file save guard,
   Ctrl+S / Ctrl+Enter, Tab indents instead of leaving the editor.
No new routes (route count stays 1,300); no AI needed for any of it.
"""
from __future__ import annotations

import asyncio
import base64
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _client(tmp_path, monkeypatch):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.quick_notes  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p12cap.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="p12cap_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="p12cap_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


# --- 1. Quick notes search beyond the list cap ----------------------------

def test_quick_notes_search_finds_note_older_than_list_cap(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.quick_notes import QuickNote

        base = datetime(2026, 1, 1)
        async with AsyncSessionLocal() as db:
            db.add(QuickNote(user_id=uid, title="Old passport number",
                             body="needle-xyz", updated_at=base,
                             created_at=base))
            for i in range(205):
                stamp = base + timedelta(days=1, minutes=i)
                db.add(QuickNote(user_id=uid, title=f"Filler {i}", body="x",
                                 updated_at=stamp, created_at=stamp))
            await db.commit()

    asyncio.run(_seed())
    found = client.get("/api/quick-notes?q=needle-xyz", headers=h).json()["notes"]
    assert [n["title"] for n in found] == ["Old passport number"]
    # LIKE wildcards in the query are literal, not pattern magic.
    assert client.get("/api/quick-notes?q=%25", headers=h).json()["notes"] == []


# --- 2. Calendar search ----------------------------------------------------

def test_calendar_search_across_time_owner_scoped(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    now = datetime.now(UTC).replace(microsecond=0)

    def make(title, start, **kw):
        payload = {"title": title,
                   "starts_at": start.isoformat(),
                   "ends_at": (start + timedelta(hours=1)).isoformat(),
                   "timezone": "UTC", **kw}
        r = client.post("/api/calendar/events", headers=h, json=payload)
        assert r.status_code == 201, r.text
        return r.json()

    past = make("Dentist checkup", now - timedelta(days=200),
                location="Clinic")
    soon = make("Dentist follow-up", now + timedelta(days=10))
    later = make("Team lunch", now + timedelta(days=20),
                 description="book the dentist-adjacent cafe")
    make("Unrelated", now + timedelta(days=5))

    out = client.get("/api/calendar/events?q=dentist", headers=h).json()
    ids = [e["event_id"] for e in out["events"]]
    # Upcoming first (soonest first), then past; description matches too.
    assert ids == [soon["id"], later["id"], past["id"]]
    assert out["events"][0]["occurrence_start"].startswith(
        (now + timedelta(days=10)).strftime("%Y-%m-%d"))
    assert out["total"] == 3
    # Location search + case-insensitive.
    by_place = client.get("/api/calendar/events?q=CLINIC", headers=h).json()
    assert [e["event_id"] for e in by_place["events"]] == [past["id"]]
    # Wildcards are literal.
    assert client.get("/api/calendar/events?q=%25", headers=h).json()["total"] == 0
    # Over-long query is refused honestly, not silently truncated.
    assert client.get("/api/calendar/events?q=" + "x" * 201,
                      headers=h).status_code == 422
    # Plain window listing still works unchanged.
    window = client.get("/api/calendar/events", headers=h).json()
    assert "window" in window and window["events"]


# --- 3. Email local search syntax -------------------------------------------

def test_email_local_search_syntax(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.email_inbox import EmailAccount, EmailMessageRow

        async with AsyncSessionLocal() as db:
            acct = EmailAccount(user_id=uid, email_address="me@example.com",
                                imap_host="imap.example.com",
                                password_encrypted=b"")
            db.add(acct)
            await db.flush()
            rows = [
                {"uid": 1, "subject": "Invoice for December",
                     "sender": "billing@shop.example", "sender_name": "Shop",
                     "seen": False, "flagged": True,
                     "date_at": datetime(2026, 12, 1, 9, 0),
                     "body_text": "please pay"},
                {"uid": 2, "subject": "Weekly digest",
                     "sender": "news@site.example", "sender_name": "News",
                     "seen": True, "flagged": False,
                     "date_at": datetime(2026, 12, 5, 9, 0),
                     "body_text": "invoice of stories"},
                {"uid": 3, "subject": "Invoice reminder",
                     "sender": "billing@shop.example", "sender_name": "Shop",
                     "seen": True, "flagged": False,
                     "date_at": datetime(2026, 11, 1, 9, 0),
                     "body_text": "second notice"},
            ]
            for row in rows:
                db.add(EmailMessageRow(user_id=uid, account_id=acct.id,
                                       folder="INBOX", **row))
            await db.commit()

    asyncio.run(_seed())

    def subjects(q):
        out = client.get("/api/email/messages", headers=h,
                         params={"q": q}).json()
        return sorted(m["subject"] for m in out["messages"])

    assert subjects("from:billing") == ["Invoice for December",
                                        "Invoice reminder"]
    assert subjects("subject:invoice") == ["Invoice for December",
                                           "Invoice reminder"]
    assert subjects("unseen") == ["Invoice for December"]
    assert subjects("flagged") == ["Invoice for December"]
    assert subjects("from:billing unseen") == ["Invoice for December"]
    assert subjects("since:2026-12-01") == ["Invoice for December",
                                            "Weekly digest"]
    assert subjects("before:2026-12-01") == ["Invoice reminder"]
    # Bare words still search subject/body.
    assert subjects("invoice") == ["Invoice for December",
                                   "Invoice reminder", "Weekly digest"]
    # A malformed date is an honest 422, not an empty list.
    bad = client.get("/api/email/messages", headers=h,
                     params={"q": "since:tomorrow"})
    assert bad.status_code == 422


# --- 4. Files kind filter ----------------------------------------------------

def test_files_kind_filter(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)

    def upload(name, content, mime):
        r = client.post("/api/files", headers=h,
                        files={"file": (name, content, mime)})
        assert r.status_code == 200, r.text
        return r.json()

    upload("notes.txt", b"hello", "text/plain")
    upload("photo.png", PNG_1X1, "image/png")
    upload("script.py", b"print(1)\n", "text/x-python")
    upload("table.csv", b"a,b\n1,2\n", "text/csv")

    def names(kind):
        out = client.get("/api/files", headers=h,
                         params={"kind": kind}).json()
        return sorted(f["filename"] for f in out["files"])

    assert names("documents") == ["notes.txt"]
    assert names("images") == ["photo.png"]
    assert names("code") == ["script.py"]
    assert names("data") == ["table.csv"]
    assert len(client.get("/api/files", headers=h).json()["files"]) == 4
    assert client.get("/api/files", headers=h,
                      params={"kind": "videos"}).status_code == 422


# --- Frontend pins ------------------------------------------------------------

def _js(rel):
    return (_ROOT / "mainfiles/frontend/js" / rel).read_text(encoding="utf-8")


def test_frontend_daily_driver_surfaces():
    everyday = _js("features/home/everyday.js")
    assert "data-qn-search" in everyday          # notes search box
    assert 'data-act="edit"' in everyday         # edit a note in place
    assert "data-qn-undo" in everyday            # delete undo
    assert "showConfirmDialog" in everyday       # delete asks first
    assert "apiPatch" in everyday                # JSON PATCH (pin/edit)

    calendar = _js("features/calendar/calendar.js")
    assert "data-cal-search" in calendar         # event search
    assert "data-cal-more" in calendar           # "+N more" opens the day
    assert 'data-cal="duplicate"' in calendar    # duplicate event

    email = _js("features/email/email.js")
    assert 'data-email="load-more"' in email     # past the first 50
    assert "data-email-unread" in email          # unread-only filter
    assert "data-email-bulk" in email            # bulk mark read/unread
    assert "data-email-check" in email           # per-message checkbox

    files = _js("features/knowledge/files.js")
    assert "multiple" in files                   # multi-file upload
    assert "data-file-kind" in files             # kind filter

    code = _js("features/code-agent/code-agent.js")
    assert "Unsaved changes" in code             # dirty indicator
    assert "truncated" in code and "caHumanTruncated" in code
    assert "ctrlKey" in code and "metaKey" in code  # Ctrl/Cmd+S + Enter
    assert "'Tab'" in code                       # Tab indents
    assert "caWsEdit" in code                    # workspace file -> editor
