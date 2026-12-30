"""P3-69 tests: #90 locally-uncensored mechanisms (Phase D).

Built pieces under test:
- D-P3-69-1 hunk-by-hunk review: hunks computed from the P4-E1 pre-run
  snapshot vs the current file; rejecting one hunk reverts only that
  hunk; a hunk changed since review is stale (409), never spliced.
- D-P3-69-2 scheduled watchers: cron triggers compute their real next
  fire time (before: any 5-field expression meant now+1h) and invalid
  fields are rejected.

Non-vacuity: the reject test builds a file with two separated changes,
rejects the first hunk, and asserts the second change survives byte
for byte — a whole-file restore in hunk clothing fails it. The cron
tests pin exact datetimes a now+1h implementation cannot produce.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.automations import parse_schedule, validate_automation  # noqa: E402
from backend.hunk_review import compute_hunks, reject_hunk_text  # noqa: E402

OLD = "\n".join(f"line {i}" for i in range(1, 31)) + "\n"
NEW = OLD.replace("line 3\n", "line three changed\n").replace(
    "line 27\n", "line twenty-seven changed\n")


# ---------------------------------------------------------------------------
# D-P3-69-2: cron next-run computation
# ---------------------------------------------------------------------------

def test_cron_weekly_monday_9am():
    # 2026-12-11 is a Friday; next Monday 09:00 UTC is 2026-12-14.
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    assert parse_schedule("0 9 * * 1", now=now) == datetime(
        2026, 12, 14, 9, 0, tzinfo=UTC)


def test_cron_same_day_later_and_exact_minute_rolls_forward():
    now = datetime(2026, 12, 11, 8, 59, 30, tzinfo=UTC)
    assert parse_schedule("0 9 * * *", now=now) == datetime(
        2026, 12, 11, 9, 0, tzinfo=UTC)
    # Exactly at the fire minute: the NEXT fire is tomorrow, not now.
    now = datetime(2026, 12, 11, 9, 0, 0, tzinfo=UTC)
    assert parse_schedule("0 9 * * *", now=now) == datetime(
        2026, 12, 12, 9, 0, tzinfo=UTC)


def test_cron_steps_lists_ranges():
    now = datetime(2026, 12, 11, 12, 7, tzinfo=UTC)
    assert parse_schedule("*/15 * * * *", now=now) == datetime(
        2026, 12, 11, 12, 15, tzinfo=UTC)
    assert parse_schedule("0 9,17 * * *", now=now) == datetime(
        2026, 12, 11, 17, 0, tzinfo=UTC)
    # Weekday range: Friday 12:07, Mon-Fri 09:00 → Monday.
    assert parse_schedule("0 9 * * 1-5", now=now) == datetime(
        2026, 12, 14, 9, 0, tzinfo=UTC)


def test_cron_dom_dow_or_semantics():
    # Both restricted → either matches: the 15th OR Monday, at 09:00.
    # From Fri 2026-12-11 12:00 the next is Monday 14th (before 15th).
    now = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    assert parse_schedule("0 9 15 * 1", now=now) == datetime(
        2026, 12, 14, 9, 0, tzinfo=UTC)
    # From Tue 2026-12-15 10:00 the next Monday (21st) beats Jan 15.
    now = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
    assert parse_schedule("0 9 15 * 1", now=now) == datetime(
        2026, 12, 21, 9, 0, tzinfo=UTC)


def test_cron_leap_day_and_impossible_date():
    now = datetime(2027, 3, 1, tzinfo=UTC)
    assert parse_schedule("0 0 29 2 *", now=now) == datetime(
        2028, 2, 29, 0, 0, tzinfo=UTC)
    # Feb 30 never fires: None, not a fabricated time.
    assert parse_schedule("0 0 30 2 *", now=now) is None


def test_cron_validation_rejects_out_of_range():
    assert validate_automation("0 9 * * 1", "agent") is None
    assert validate_automation("99 99 99 99 99", "agent") is not None
    assert validate_automation("0 24 * * *", "agent") is not None
    assert validate_automation("*/0 * * * *", "agent") is not None
    assert validate_automation("0 9 * * mon", "agent") is not None
    assert validate_automation("hourly", "agent") is None
    assert parse_schedule("not a schedule") is None


# ---------------------------------------------------------------------------
# D-P3-69-1: hunk computation + reject splice (pure)
# ---------------------------------------------------------------------------

def test_compute_hunks_two_separated_changes():
    hunks = compute_hunks(OLD, NEW, "notes.txt")
    assert len(hunks) == 2
    assert hunks[0]["id"] != hunks[1]["id"]
    first_adds = [ln["text"] for ln in hunks[0]["lines"] if ln["type"] == "add"]
    assert first_adds == ["line three changed"]
    # Ids are content-based: same inputs, same ids (stable across loads).
    assert [h["id"] for h in compute_hunks(OLD, NEW, "notes.txt")] == \
        [h["id"] for h in hunks]


def test_reject_one_hunk_keeps_the_other():
    hunks = compute_hunks(OLD, NEW, "notes.txt")
    out = reject_hunk_text(OLD, NEW, "notes.txt", hunks[0]["id"])
    assert out is not None
    assert "line three changed" not in out
    assert "line 3\n" in out
    # The second change survives byte for byte.
    assert "line twenty-seven changed\n" in out
    assert out == OLD.replace("line 27\n", "line twenty-seven changed\n")


def test_reject_stale_hunk_refused():
    hunks = compute_hunks(OLD, NEW, "notes.txt")
    # The file changed again inside the first hunk since review.
    drifted = NEW.replace("line three changed", "line three changed again")
    assert reject_hunk_text(OLD, drifted, "notes.txt", hunks[0]["id"]) is None
    # An unrelated edit elsewhere does NOT stale the second hunk.
    shifted = "brand new first line\n" + NEW
    out = reject_hunk_text(OLD, shifted, "notes.txt", hunks[1]["id"])
    assert out is not None
    assert "line twenty-seven changed" not in out
    assert "line three changed\n" in out


def test_reject_created_file_hunk_leaves_empty():
    hunks = compute_hunks("", "hello\nworld\n", "new.txt")
    assert len(hunks) == 1
    assert reject_hunk_text("", "hello\nworld\n", "new.txt",
                            hunks[0]["id"]) == ""


# ---------------------------------------------------------------------------
# D-P3-69-1: endpoint round-trip (GET hunks, accept, reject, stale 409)
# ---------------------------------------------------------------------------

def _setup_db(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p369.db'}")
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path / "ws")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())


def test_hunk_review_endpoint(tmp_path, monkeypatch):
    from backend.database import AsyncSessionLocal
    from backend.main import create_app
    from backend.run_file_snapshots import snapshot_before_edit
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    _setup_db(tmp_path, monkeypatch)
    client = TestClient(create_app())
    creds = {"username": "p369_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}

    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    (ws / "notes.txt").write_text(OLD, encoding="utf-8")

    async def _seed():
        from backend.models import User

        async with AsyncSessionLocal() as db:
            user_id = ((await db.execute(
                select(User).where(User.username == "p369_user")))
                .scalars().first().id)
            await snapshot_before_edit(
                db, run_id="run-p369-seed", user_id=user_id, path="notes.txt")
            return user_id

    asyncio.run(_seed())
    r = client.post("/api/runs", headers=headers, json={
        "kind": "code-agent", "title": "P3-69 task", "status": "done"})
    assert r.status_code == 201, r.text
    run_id = r.json()["id"]

    async def _repoint():
        from backend.run_file_snapshots import RunFileSnapshot

        async with AsyncSessionLocal() as db:
            rows = ((await db.execute(select(RunFileSnapshot).where(
                RunFileSnapshot.run_id == "run-p369-seed")))
                .scalars().all())
            for row in rows:
                row.run_id = run_id
            await db.commit()

    asyncio.run(_repoint())
    # The run's edits land after the snapshot.
    (ws / "notes.txt").write_text(NEW, encoding="utf-8")

    got = client.get(f"/api/runs/{run_id}", headers=headers).json()
    files = got["hunk_review"]
    assert len(files) == 1 and files[0]["path"] == "notes.txt"
    hunks = files[0]["hunks"]
    assert len(hunks) == 2
    assert hunks[0]["decision"] is None

    # Accept the second hunk: file untouched, decision recorded.
    r = client.post(f"/api/runs/{run_id}/restore", headers=headers, json={
        "scope": "hunk_accept", "path": "notes.txt",
        "hunk_id": hunks[1]["id"]})
    assert r.status_code == 200, r.text
    assert (ws / "notes.txt").read_text(encoding="utf-8") == NEW
    got = client.get(f"/api/runs/{run_id}", headers=headers).json()
    assert got["hunk_review"][0]["hunks"][1]["decision"] == "accepted"

    # Reject the first hunk: only it reverts.
    r = client.post(f"/api/runs/{run_id}/restore", headers=headers, json={
        "scope": "hunk_reject", "path": "notes.txt",
        "hunk_id": hunks[0]["id"]})
    assert r.status_code == 200, r.text
    expected = OLD.replace("line 27\n", "line twenty-seven changed\n")
    assert (ws / "notes.txt").read_text(encoding="utf-8") == expected
    got = client.get(f"/api/runs/{run_id}", headers=headers).json()
    remaining = got["hunk_review"][0]["hunks"]
    assert len(remaining) == 1
    assert remaining[0]["decision"] == "accepted"
    assert any(s.get("kind") == "hunk_review" for s in got["steps"])

    # Rejecting the same (now gone) hunk again is stale: 409, no write.
    r = client.post(f"/api/runs/{run_id}/restore", headers=headers, json={
        "scope": "hunk_reject", "path": "notes.txt",
        "hunk_id": hunks[0]["id"]})
    assert r.status_code == 409, r.text
    assert (ws / "notes.txt").read_text(encoding="utf-8") == expected

    # Guards: missing hunk_id is 422; unknown path is 422.
    r = client.post(f"/api/runs/{run_id}/restore", headers=headers, json={
        "scope": "hunk_reject", "path": "notes.txt"})
    assert r.status_code == 422
    r = client.post(f"/api/runs/{run_id}/restore", headers=headers, json={
        "scope": "hunk_reject", "path": "nope.txt", "hunk_id": "x-0"})
    assert r.status_code == 422
