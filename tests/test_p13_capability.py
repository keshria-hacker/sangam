"""Phase 13 P13-CAPABILITY — daily-driver gaps outside office/automation.

Gaps closed (failing-first), all usable with no AI / no provider:
1. Files: sort by newest/oldest/name/largest/smallest (was newest only,
   recorded Phase 12 leftover), composing with kind/search/paging.
2. Research jobs: search past jobs by question and delete a job (with
   its ledger row) — recorded Phase 12 leftover; owner-scoped.
3. Email: copy a draft ("use this again") — the copy is a fresh draft,
   never sent, reply threading dropped so it cannot thread by accident.
4. Calendar search: a recurring series shows its NEXT occurrence (or
   its last, when finished), not the long-past series start.
5. Memory: edit a memory in place from Settings (PUT existed with no
   UI); the edit path now runs the same defense scan as create —
   secret-shaped text is refused, PII is stored redacted, blank refused.
New routes: +2 (DELETE research job, POST draft duplicate) -> 1,302.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _client(tmp_path, monkeypatch):
    import backend.calendar_events  # noqa: F401
    import backend.email_inbox  # noqa: F401
    import backend.models  # noqa: F401
    import backend.research.deep_research  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p13cap.db")
    reset_engine_for_testing()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return TestClient(create_app())


def _auth(client, username="p13cap_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _second_auth(client, username):
    """Second account: single-user design 403s a second register, so
    seed directly + log in (test_data_analysis.py pattern). Returns
    (reader_client, headers) — the reader carries its own cookies."""
    import secrets

    from backend.auth import _hash_password
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from fastapi.testclient import TestClient

    creds = {"username": username, "password": "StrongPass123!"}

    async def seed():
        salt = secrets.token_hex(16)
        async with AsyncSessionLocal() as db:
            db.add(User(username=username, password_salt=salt,
                        password_hash=_hash_password(creds["password"], salt)))
            await db.commit()

    asyncio.run(seed())
    reader = TestClient(client.app)
    login = reader.post("/api/auth/login", json=creds)
    assert login.status_code == 200, login.text
    data = login.json()
    return reader, {"Authorization": f"Bearer {data['access_token']}",
                    "X-CSRF-Token": data["csrf_token"]}


async def _user_id(username="p13cap_user"):
    from backend.database import AsyncSessionLocal
    from backend.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        return await db.scalar(select(User.id).where(User.username == username))


# --- 1. Files sort -----------------------------------------------------------

def test_files_sort_orders(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    uid = asyncio.run(_user_id())

    async def _seed():
        from backend.database import AsyncSessionLocal
        from backend.models import UploadedFile

        base = datetime(2026, 1, 1, 9, 0)
        rows = [
            ("bravo.txt", 300, base + timedelta(days=2)),
            ("alpha.txt", 100, base),
            ("charlie.txt", 200, base + timedelta(days=1)),
        ]
        async with AsyncSessionLocal() as db:
            for name, size, stamp in rows:
                db.add(UploadedFile(
                    owner_id=uid, filename=name, extension="txt",
                    size_bytes=size, stored_path="", extracted_text="x",
                    created_at=stamp))
            await db.commit()

    asyncio.run(_seed())

    def names(**params):
        out = client.get("/api/files", headers=h, params=params)
        assert out.status_code == 200, out.text
        return [f["filename"] for f in out.json()["files"]]

    assert names() == ["bravo.txt", "charlie.txt", "alpha.txt"]  # newest
    assert names(sort="newest") == ["bravo.txt", "charlie.txt", "alpha.txt"]
    assert names(sort="oldest") == ["alpha.txt", "charlie.txt", "bravo.txt"]
    assert names(sort="name") == ["alpha.txt", "bravo.txt", "charlie.txt"]
    assert names(sort="largest") == ["bravo.txt", "charlie.txt", "alpha.txt"]
    assert names(sort="smallest") == ["alpha.txt", "charlie.txt", "bravo.txt"]
    # Sort composes with kind + offset paging.
    assert names(sort="name", kind="documents", offset=1) == [
        "bravo.txt", "charlie.txt"]
    # Unknown sort and cursor+non-newest sort are honest 422s.
    assert client.get("/api/files", headers=h,
                      params={"sort": "random"}).status_code == 422
    assert client.get("/api/files", headers=h, params={
        "sort": "name", "cursor_created_at": "2026-01-01T00:00:00",
        "cursor_id": "abc"}).status_code == 422


# --- 2. Research job search + delete -----------------------------------------

def test_research_jobs_search_and_delete(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    other_client, other = _second_auth(client, "p13cap_other")

    def make(question):
        r = client.post("/api/research/jobs", headers=h,
                        json={"question": question})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    solar = make("How do solar panels work in winter?")
    make("Best monsoon travel in Kerala")
    make("Solar water heater costs")

    def questions(**params):
        out = client.get("/api/research/jobs", headers=h, params=params)
        assert out.status_code == 200, out.text
        return sorted(j["question"] for j in out.json()["jobs"])

    assert questions(q="solar") == [
        "How do solar panels work in winter?", "Solar water heater costs"]
    assert questions(q="SOLAR") == questions(q="solar")  # case-insensitive
    assert questions(q="%") == []  # wildcards are literal
    assert len(questions()) == 3
    assert client.get("/api/research/jobs", headers=h,
                      params={"q": "x" * 201}).status_code == 422

    # Another account cannot delete (or see) the job.
    assert other_client.delete(f"/api/research/jobs/{solar}",
                               headers=other).status_code == 404
    assert client.delete(f"/api/research/jobs/{solar}",
                         headers=h).status_code == 200
    assert client.get(f"/api/research/jobs/{solar}",
                      headers=h).status_code == 404
    assert questions(q="solar") == ["Solar water heater costs"]
    # Deleting again is a plain 404, not a crash.
    assert client.delete(f"/api/research/jobs/{solar}",
                         headers=h).status_code == 404


# --- 3. Email draft copy ------------------------------------------------------

def test_email_draft_duplicate_never_sends(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    other_client, other = _second_auth(client, "p13cap_other2")

    made = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "cc": [],
        "subject": "Monthly update", "body": "Hello again"})
    assert made.status_code == 201, made.text
    draft = made.json()

    copied = client.post(f"/api/email/drafts/{draft['id']}/duplicate",
                         headers=h)
    assert copied.status_code == 201, copied.text
    copy = copied.json()
    assert copy["id"] != draft["id"]
    # Round R-C: the copy is named, so the two rows are tellable apart.
    assert copy["subject"] == "Copy of Monthly update"
    assert copy["body"] == "Hello again"
    assert copy["to"] == ["friend@example.com"]
    assert copy["status"] == "draft"  # a copy is never sent
    # Both drafts listed; original untouched.
    listed = client.get("/api/email/drafts", headers=h).json()["drafts"]
    assert {d["id"] for d in listed} == {draft["id"], copy["id"]}
    # Another account cannot copy it.
    assert other_client.post(f"/api/email/drafts/{draft['id']}/duplicate",
                             headers=other).status_code == 404


# --- 4. Calendar search next occurrence ---------------------------------------

def test_calendar_search_recurring_shows_next_occurrence(tmp_path, monkeypatch):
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

    # Weekly series that started 30 days ago: next is within 7 days.
    make("Yoga class", now - timedelta(days=30),
         recurrence={"freq": "weekly", "interval": 1})
    # Finished series: 3 daily occurrences, all in the past.
    make("Yoga retreat", now - timedelta(days=10),
         recurrence={"freq": "daily", "interval": 1, "count": 3})

    out = client.get("/api/calendar/events?q=yoga", headers=h).json()
    by_title = {e["title"]: e for e in out["events"]}
    yoga = by_title["Yoga class"]
    assert yoga["recurring"] is True
    nxt = datetime.fromisoformat(yoga["occurrence_start"])
    assert now - timedelta(hours=1) <= nxt <= now + timedelta(days=7)
    # Upcoming (next occurrence) sorts before the finished series.
    assert out["events"][0]["title"] == "Yoga class"
    retreat = by_title["Yoga retreat"]
    last = datetime.fromisoformat(retreat["occurrence_start"])
    # Last occurrence, not the series start (10 days ago -> 8 days ago).
    assert last.date() == (now - timedelta(days=8)).date()


# --- 5. Memory edit defense ---------------------------------------------------

def test_memory_edit_defense_scan(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    h = _auth(client)
    made = client.post("/api/memory", headers=h,
                       json={"content": "I live in Pune", "scope": "personal"})
    assert made.status_code == 201, made.text
    mid = made.json()["id"]

    ok = client.put(f"/api/memory/{mid}", headers=h,
                    json={"content": "I live in Nashik now"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["content"] == "I live in Nashik now"

    # Blank edit refused honestly (was silently keeping the old text).
    assert client.put(f"/api/memory/{mid}", headers=h,
                      json={"content": "   "}).status_code == 422
    # Secret-shaped edit refused, same as create.
    blocked = client.put(f"/api/memory/{mid}", headers=h, json={
        "content": "key sk_" "live_abcdefghijklmnopqrst"})
    assert blocked.status_code == 422, blocked.text
    # PII edit stored redacted, same as create.
    redacted = client.put(f"/api/memory/{mid}", headers=h, json={
        "content": "call +91 98765 43210"})
    assert redacted.status_code == 200, redacted.text
    assert "98765" not in redacted.json()["content"]


# --- Frontend pins -------------------------------------------------------------

def _js(rel):
    return (_ROOT / "mainfiles/frontend/js" / rel).read_text(encoding="utf-8")


def test_frontend_p13_capability_surfaces():
    files = _js("features/knowledge/files.js")
    assert "data-file-sort" in files            # sort select
    assert "'sort'" in files or '"sort"' in files or "params.set('sort'" in files

    research = _js("features/knowledge/research.js")
    assert "data-jobs-search" in research       # search past jobs
    assert "data-jobs-delete" in research       # delete a job
    assert "showConfirmDialog" in research      # delete asks first

    email = _js("features/email/email.js")
    assert "data-draft-duplicate" in email      # copy a draft
    assert "/duplicate" in email

    calendar = _js("features/calendar/calendar.js")
    assert "next time" in calendar              # recurring search wording
    assert "series start shown" not in calendar

    memory = _js("features/settings/memory-ui.js")
    assert "data-mem-edit" in memory            # edit in place
    assert "apiPut" in memory
