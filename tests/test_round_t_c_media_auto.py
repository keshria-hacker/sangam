"""Round T lane C (media gallery paging + automation/life/email).

Defect reproduced in real Chromium (desktop + 390px, isolated
backend, 130 seeded gallery items) at base 6464caee6:

- The media gallery silently stopped at the newest 100 jobs:
  no count, no Load more, older items unreachable. Searching
  the oldest item found its name in history text but showed
  zero cards, so it could not be opened, downloaded, retried
  or deleted. /media-jobs ignored offset and reported no
  total; /media-history capped count and search at the newest
  500 per source. The multi-step studio list had the same
  silent cap (staged creations filtered client-side from the
  newest 100 media jobs).

Fix: /media-jobs pages with limit/offset, reports the exact
total, searches every job server-side (q: prompt/title words,
plain kind/status words, gallery code) and can page staged
creations only; /media-history filters in SQL with an exact
count and offset paging. The gallery and studio show an
honest "Showing X of Y" with Load more (50 at a time).

Verified working, no change: workflow templates and canvas
creations are born switched off, scheduled-runs switch words
are plain, calendar all-day + reminders, habit/money delete
Undo, email drafts with attachments stay unsent.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

from cryptography.fernet import Fernet  # noqa: E402

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

FE = ROOT / "mainfiles" / "frontend" / "js"

TOTAL = 530  # past both the old 100 gallery cap and 500 history cap


def _read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


def _client(tmp_path, monkeypatch):
    db_path = tmp_path / "rt-c-test.db"

    async def _create_all():
        import backend.models  # noqa: F401 — register tables
        from backend.config import settings
        from backend.database import (
            Base,
            get_engine,
            reset_engine_for_testing,
        )

        monkeypatch.setattr(
            settings, "DATABASE_URL",
            f"sqlite+aiosqlite:///{db_path}")
        reset_engine_for_testing()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    from backend.main import create_app
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    r = client.post("/api/auth/register", json={
        "username": "rt_c_user", "password": "StrongPass123!"})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    return client, headers, db_path


def _seed_gallery(db_path):
    con = sqlite3.connect(db_path)
    uid = con.execute(
        "select id from users where username='rt_c_user'"
    ).fetchone()[0]
    rows = []
    for i in range(TOTAL):
        prompt = "zebra-oldest-unique" if i == 0 else f"gallery item {i:03d}"
        payload = {"prompt": prompt}
        if i % 10 == 0:  # every tenth is a staged creation
            payload["pipeline"] = {"steps": ["draft"]}
        rows.append((
            f"mj-rtc{i:04d}", uid, "image", "succeeded",
            json.dumps(payload), json.dumps({"text": f"result {i}"}),
            None,
            # Same second for neighbours: pages must not repeat
            # or skip when created_at ties.
            f"2026-01-01 00:{i // 120:02d}:{(i // 2) % 60:02d}",
            f"2026-01-01 00:{i // 120:02d}:{(i // 2) % 60:02d}"))
    # Another owner's job must never leak into counts or search.
    rows.append((
        "mj-other1", "someone-else", "image", "succeeded",
        json.dumps({"prompt": "zebra-oldest-unique"}), "{}", None,
        "2026-01-02 00:00:00", "2026-01-02 00:00:00"))
    con.executemany(
        "insert into media_jobs (id,user_id,kind,status,input_json,"
        "result_json,error,created_at,updated_at)"
        " values (?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()


def test_gallery_pages_past_100_with_exact_total(tmp_path, monkeypatch):
    client, h, db_path = _client(tmp_path, monkeypatch)
    _seed_gallery(db_path)
    first = client.get("/api/media-jobs", headers=h,
                       params={"limit": 50, "offset": 0}).json()
    assert first["total"] == TOTAL
    assert len(first["jobs"]) == 50 and first["has_more"] is True
    seen = []
    offset = 0
    while True:
        page = client.get("/api/media-jobs", headers=h, params={
            "limit": 50, "offset": offset}).json()
        seen.extend(j["id"] for j in page["jobs"])
        offset += len(page["jobs"])
        if not page["has_more"]:
            break
    assert len(seen) == TOTAL
    assert len(set(seen)) == TOTAL  # no repeats across pages
    assert "mj-rtc0000" in seen  # the oldest is reachable
    assert "mj-other1" not in seen
    past_end = client.get("/api/media-jobs", headers=h, params={
        "limit": 50, "offset": TOTAL + 50}).json()
    assert past_end["jobs"] == [] and past_end["total"] == TOTAL
    assert past_end["has_more"] is False


def test_gallery_search_finds_oldest_as_actionable_card(
        tmp_path, monkeypatch):
    client, h, db_path = _client(tmp_path, monkeypatch)
    _seed_gallery(db_path)
    for query in ("zebra-oldest-unique", "mj-rtc0000",
                  "Generate image", "Done"):
        data = client.get("/api/media-jobs", headers=h,
                          params={"q": query, "limit": 5}).json()
        assert data["total"] >= 1, query
        if query in ("zebra-oldest-unique", "mj-rtc0000"):
            assert [j["id"] for j in data["jobs"]] == ["mj-rtc0000"]
    # Wildcards in the search are literal words, not patterns.
    data = client.get("/api/media-jobs", headers=h,
                      params={"q": "%"}).json()
    assert data["total"] == 0
    data = client.get("/api/media-jobs", headers=h,
                      params={"q": "gallery_item"}).json()
    assert data["total"] == 0
    # Too-long search is a plain refusal, not a crash.
    r = client.get("/api/media-jobs", headers=h,
                   params={"q": "x" * 201})
    assert r.status_code == 422
    assert "too long" in r.json()["detail"]


def test_staged_creations_page_server_side(tmp_path, monkeypatch):
    client, h, db_path = _client(tmp_path, monkeypatch)
    _seed_gallery(db_path)
    data = client.get("/api/media-jobs", headers=h, params={
        "staged_only": "true", "limit": 50, "offset": 50}).json()
    assert data["total"] == TOTAL // 10
    assert len(data["jobs"]) == 3
    assert all(j["input"].get("pipeline") for j in data["jobs"])


def test_media_history_exact_count_and_offset(tmp_path, monkeypatch):
    client, h, db_path = _client(tmp_path, monkeypatch)
    _seed_gallery(db_path)
    data = client.get("/api/media-history", headers=h,
                      params={"limit": 10, "offset": TOTAL - 5}).json()
    assert data["count"] == TOTAL  # was capped at 500
    assert len(data["items"]) == 5
    assert data["has_more"] is False
    found = client.get("/api/media-history", headers=h, params={
        "q": "zebra-oldest-unique"}).json()
    assert found["count"] == 1
    assert found["items"][0]["id"] == "mj-rtc0000"
    plain = client.get("/api/media-history", headers=h, params={
        "q": "Generate image", "limit": 5}).json()
    assert plain["count"] == TOTAL


def test_gallery_and_studio_frontend_page_honestly():
    media = _read("features/media/media.js")
    assert "data-mj-load-more" in media
    assert "Showing ${shown} of" in media
    assert "Showing all" in media
    assert "searchQ" in media  # search runs server-side
    assert "applyGalleryFilter" not in media  # no hiding loaded cards
    assert "GALLERY_PAGE = 50" in media
    studio = _read("features/media/studio.js")
    assert "staged_only=true" in studio
    assert "data-studio-load-more" in studio
    assert "Showing ${shown} of" in studio


def test_template_and_canvas_born_off(tmp_path, monkeypatch):
    client, h, _db = _client(tmp_path, monkeypatch)
    templates = client.get(
        "/api/workflows/templates", headers=h).json()["templates"]
    assert templates
    r = client.post(
        f"/api/workflows/templates/{templates[0]['id']}/instantiate",
        headers=h, json={})
    assert r.status_code == 201, r.text
    assert r.json()["enabled"] is False
    assert r.json()["trigger"] == "manual"
    workflows = _read("features/workflows/workflows.js")
    assert "trigger: 'manual', enabled: false" in workflows


def test_calendar_all_day_reminders_plain(tmp_path, monkeypatch):
    client, h, _db = _client(tmp_path, monkeypatch)
    r = client.post("/api/calendar/events", headers=h, json={
        "title": "RTC all day",
        "starts_at": "2026-12-28T00:00:00+05:30",
        "ends_at": "2026-12-29T00:00:00+05:30",
        "all_day": True, "timezone": "Asia/Kolkata",
        "reminder_minutes": [1440, 60]})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["all_day"] is True
    assert body["timezone"] == "Asia/Kolkata"
    assert sorted(body["reminder_minutes"]) == [60, 1440]
    bad = client.post("/api/calendar/events", headers=h, json={
        "title": "Bad reminder",
        "starts_at": "2026-12-28T10:00:00+05:30",
        "ends_at": "2026-12-28T11:00:00+05:30",
        "reminder_minutes": [-5]})
    assert bad.status_code == 422
    assert "reminder" in bad.json()["detail"].lower()


def test_habit_and_money_delete_undo(tmp_path, monkeypatch):
    client, h, _db = _client(tmp_path, monkeypatch)
    r = client.post("/api/everyday/habits", headers=h,
                    json={"title": "Morning walk"})
    assert r.status_code == 201, r.text
    habit_id = r.json()["habit"]["id"]
    deleted = client.delete(
        f"/api/everyday/habits/{habit_id}", headers=h).json()
    assert deleted.get("undo_journal_id")
    undone = client.post(
        f"/api/undo/{deleted['undo_journal_id']}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    habits = client.get("/api/everyday/habits", headers=h).json()
    assert any(x["title"] == "Morning walk" for x in habits["habits"])

    r = client.post("/api/life/entries", headers=h, json={
        "kind": "expense", "title": "Chai", "amount": 30})
    assert r.status_code == 201, r.text
    entry_id = r.json()["entry"]["id"]
    deleted = client.delete(
        f"/api/life/entries/{entry_id}", headers=h).json()
    assert deleted.get("undo_journal_id")
    undone = client.post(
        f"/api/undo/{deleted['undo_journal_id']}", headers=h, json={})
    assert undone.status_code == 200, undone.text
    entries = client.get("/api/life/entries", headers=h).json()
    rows = entries.get("entries", entries if isinstance(entries, list)
                       else [])
    assert any(x["title"] == "Chai" for x in rows)


def test_email_draft_attachment_never_auto_sends(tmp_path, monkeypatch):
    client, h, _db = _client(tmp_path, monkeypatch)
    r = client.post("/api/email/drafts", headers=h, json={
        "to": ["friend@example.com"], "subject": "RTC draft",
        "body": "hello",
        "attachments": [{"filename": "note.txt",
                         "content_type": "text/plain",
                         "content_b64": "aGVsbG8="}]})
    assert r.status_code == 201, r.text
    draft = r.json()
    assert draft["status"] == "draft"  # created, never sent
    assert draft["attachments"][0]["filename"] == "note.txt"
    assert draft["attachments"][0]["size"] == 5
    again = client.get(
        f"/api/email/drafts/{draft['id']}", headers=h).json()
    assert again["status"] == "draft"
    assert again["attachments"][0]["size"] == 5
