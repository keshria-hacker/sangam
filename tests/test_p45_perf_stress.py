"""Phase 45 P45-PERF-STRESS: event-loop stalls + calendar full loads.

- The 15 s ops poll slept 100 ms in psutil.cpu_percent(interval=0.1)
  on the event loop (host_resources median 100.8 ms measured), so
  every other request — phone polls included — stalled with it.
  Only the first sample measures over an interval now; later polls
  use the non-blocking since-last-call form (~0.2 ms), and the route
  runs the snapshot in a thread regardless.
- An approved skill script ran via subprocess.run inside the async
  route: the whole app froze for the script's runtime, up to the
  60 s timeout (measured 0 event-loop ticks during a 0.5 s script,
  ~50 via to_thread). Same argv/cwd/capture/timeout, off the loop.
- Calendar listing loaded every event the owner ever made and
  expanded each (5,030 rows / ~130-260 ms on the fixture for 60
  occurrences); the every-minute reminder loop loaded every event
  of every account. Both now SQL-prefilter to an exact superset of
  what the Python logic can use (30 rows / ~7-16 ms, same output).
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


# --- ops strip: one measured sample, then non-blocking -------------

def test_cpu_percent_measured_once_then_non_blocking(monkeypatch):
    import backend.ops_resources as ops

    calls = []

    def fake_cpu_percent(interval=None):
        calls.append(interval)
        return 12.5

    monkeypatch.setitem(sys.modules, "psutil", SimpleNamespace(
        cpu_percent=fake_cpu_percent,
        virtual_memory=lambda: SimpleNamespace(
            total=8, available=4, percent=50.0)))
    monkeypatch.setattr(ops, "_cpu_primed", False)

    first = ops._cpu()
    second = ops._cpu()
    third = ops._cpu()
    # First sample is a real measurement over 100 ms; every later
    # poll averages since the previous call without sleeping.
    assert calls == [0.1, None, None]
    assert first["used_percent"] == 12.5
    assert second["used_percent"] == 12.5
    assert third["used_percent"] == 12.5


def test_ops_route_and_skill_run_stay_off_event_loop():
    ops_src = (ROOT / "mainfiles/backend/api_routes/ops_routes.py"
               ).read_text(encoding="utf-8")
    assert "await asyncio.to_thread(host_resources)" in ops_src
    assert "{**host_resources()" not in ops_src

    skill_src = (ROOT / "mainfiles/backend/api_routes/"
                 "skills_v2_routes.py").read_text(encoding="utf-8")
    assert "await asyncio.to_thread(\n            subprocess.run" \
        in skill_src
    assert "result = subprocess.run" not in skill_src
    # Same execution contract as before: captured output, 60 s cap.
    assert "capture_output=True, text=True, timeout=_RUN_TIMEOUT_S" \
        in skill_src
    assert "_RUN_TIMEOUT_S = 60" in skill_src


# --- calendar: SQL prefilter is an exact superset -------------------

def _calendar_db(tmp_path):
    import backend.calendar_events  # noqa: F401 — registers tables
    import backend.gotify  # noqa: F401
    import backend.models  # noqa: F401
    import backend.notify_channels  # noqa: F401
    import backend.security_guardrails  # noqa: F401 — audit table
    from backend.database import Base
    from sqlalchemy.ext.asyncio import (
        async_sessionmaker,
        create_async_engine,
    )

    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path}/cal.db")

    async def _create():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return engine, async_sessionmaker(engine)


def _event(eid, start, *, user="u1", hours=1, recurrence=None,
           reminders="[]", title=None):
    from backend.calendar_models import CalendarEvent

    return CalendarEvent(
        id=eid, user_id=user, title=title or eid, description="x" * 50,
        starts_at=start, ends_at=start + timedelta(hours=hours),
        recurrence_json=recurrence, reminder_minutes_json=reminders)


def test_list_occurrences_prefilter_boundaries(tmp_path):
    from backend.calendar_events import list_occurrences
    from sqlalchemy import event as sa_event

    engine, maker = _calendar_db(tmp_path)
    now = datetime(2026, 12, 17, 12, 0)  # naive UTC, house style
    statements: list[str] = []

    @sa_event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _capture(conn, cursor, statement, parameters, context, many):  # noqa: PLR0917 — SQLAlchemy event signature
        statements.append(statement)

    async def run():
        async with maker() as db:
            db.add_all([
                _event("past00000001", now - timedelta(days=30)),
                _event("future000001", now + timedelta(days=60)),
                _event("inwindow0001", now + timedelta(days=1)),
                # Starts before the window, ends inside: overlaps.
                _event("overlap00001", now - timedelta(hours=2),
                       hours=4),
                # Ends exactly at window start: no overlap.
                _event("endsat000001", now - timedelta(hours=1)),
                # Starts exactly at window end: no overlap.
                _event("startsat0001", now + timedelta(days=30)),
                # Old recurring series still occurring in window.
                _event("recurring001", now - timedelta(days=364),
                       recurrence='{"freq": "WEEKLY"}'),
                # Corrupt recurrence degrades to one-off (P9-STRESS):
                # in-window one shows, past one does not.
                _event("corruptin001", now + timedelta(days=2),
                       recurrence="{not json"),
                _event("corruptpast1", now - timedelta(days=2),
                       recurrence="{not json"),
                _event("otheruser001", now + timedelta(days=1),
                       user="u2"),
            ])
            await db.commit()
        async with maker() as db:
            return await list_occurrences(
                db, "u1", now.replace(tzinfo=UTC),
                (now + timedelta(days=30)).replace(tzinfo=UTC))

    occurrences = asyncio.run(run())
    ids = [o["event_id"] for o in occurrences]
    assert "inwindow0001" in ids
    assert "overlap00001" in ids
    assert "recurring001" in ids
    assert "corruptin001" in ids
    for absent in ("past00000001", "future000001", "endsat000001",
                   "startsat0001", "corruptpast1", "otheruser001"):
        assert absent not in ids
    # The prefilter really is in SQL, not a Python-side scan.
    selects = [s for s in statements
               if "FROM calendar_events" in s]
    assert selects and any("recurrence_json" in s
                           and "starts_at" in s for s in selects)
    asyncio.run(engine.dispose())


def test_fire_due_reminders_prefilter_and_exactly_once(tmp_path):
    from backend.calendar_events import fire_due_reminders

    engine, maker = _calendar_db(tmp_path)
    now = datetime(2026, 12, 17, 12, 0)

    async def run():
        async with maker() as db:
            db.add_all([
                # Due in 10 min, reminder 15 min before: fires.
                _event("due000000001", now + timedelta(minutes=10),
                       reminders="[15]"),
                # Long past with a reminder: never fires stale.
                _event("pastdue00001", now - timedelta(days=30),
                       reminders="[15]"),
                # Future, no reminders: not a candidate.
                _event("noremind0001", now + timedelta(minutes=10)),
                # Corrupt reminder JSON: loads, filtered, no crash.
                _event("corruptrem01", now + timedelta(minutes=10),
                       reminders="{nope"),
                # Another owner's due event fires for them only in
                # the unscoped (loop) call, not the scoped one.
                _event("otherdue0001", now + timedelta(minutes=10),
                       user="u2", reminders="[15]"),
            ])
            await db.commit()
        async with maker() as db:
            first = await fire_due_reminders(
                db, user_id="u1", now=now.replace(tzinfo=UTC))
            await db.commit()
            second = await fire_due_reminders(
                db, user_id="u1", now=now.replace(tzinfo=UTC))
            await db.commit()
            return first, second

    first, second = asyncio.run(run())
    assert first["fired"] == 1
    # Candidates checked: due + corrupt-reminder rows only — the
    # past, reminder-less and other-owner rows never load.
    assert first["checked_events"] == 2
    # Re-tick is a no-op (dedup key), exactly as before.
    assert second["fired"] == 0
    asyncio.run(engine.dispose())
