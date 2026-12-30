"""Phase 46 P46-PERF-STRESS: reminder re-tick N+1, trigger fingerprints.

- A due calendar reminder stays due until its event ends, so a
  "1 day before" reminder was re-checked every minute for 24 h with
  two SELECTs per due reminder per tick (measured 401 SELECTs /
  ~330 ms per re-tick for 200 events, firing nothing). The tick now
  collects the due set, asks once (chunked) which dedup keys exist,
  and records only genuinely new ones: 2 SELECTs / ~15 ms re-tick,
  first tick 1,201 -> 1,002 statements, fired count exact even for
  duplicate offsets in one event's reminder list.
- The file event-trigger fingerprint walked/statted/hashed
  synchronously on the event loop every 30 s scheduler tick
  (measured 320-403 ms, 0 event-loop ticks, 5,000-file tree). Same
  walk and fingerprint, now via asyncio.to_thread (40-47 ticks).
- The email fingerprint was four queries and loaded the newest
  message's full row (body included) for three fields; now one
  aggregate plus a three-column row, identical fingerprint/payload
  (4 -> 2 statements). The calendar fingerprint likewise selects
  only the columns it reads instead of full rows with descriptions.
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _db(tmp_path, name="p46.db"):
    import backend.calendar_events  # noqa: F401 — registers tables
    import backend.email_inbox  # noqa: F401
    import backend.gotify  # noqa: F401
    import backend.models  # noqa: F401
    import backend.notify_channels  # noqa: F401
    import backend.security_guardrails  # noqa: F401 — audit table
    from backend.database import Base
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/{name}")

    async def _create():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    return engine, async_sessionmaker(engine)


def _event(eid, start, *, reminders="[1440]", title=None):
    from backend.calendar_models import CalendarEvent

    return CalendarEvent(
        id=eid, user_id="u1", title=title or eid, description="x" * 200,
        starts_at=start, ends_at=start + timedelta(hours=1),
        recurrence_json=None, reminder_minutes_json=reminders)


def test_reminder_retick_is_one_batched_dedup_query(tmp_path):
    from backend.calendar_events import fire_due_reminders
    from sqlalchemy import event as sa_event

    engine, maker = _db(tmp_path)
    now = datetime(2026, 12, 17, 12, 0)
    statements: list[str] = []

    @sa_event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _capture(conn, cursor, statement, parameters, context, many):  # noqa: PLR0917 — SQLAlchemy event signature
        statements.append(statement)

    async def run():
        async with maker() as db:
            # 600 due-tomorrow events (past the 500-key chunk) plus
            # one with a duplicated offset: one candidate, one fire.
            db.add_all([_event(f"ev{i:010d}", now + timedelta(days=1))
                        for i in range(600)])
            db.add(_event("dupoffset001", now + timedelta(days=1),
                          reminders="[1440, 1440]"))
            await db.commit()
        async with maker() as db:
            first = await fire_due_reminders(
                db, user_id="u1", now=now.replace(tzinfo=UTC))
            await db.commit()
        statements.clear()
        async with maker() as db:
            second = await fire_due_reminders(
                db, user_id="u1", now=now.replace(tzinfo=UTC))
            await db.commit()
        return first, second

    first, second = asyncio.run(run())
    assert first == {"fired": 601, "checked_events": 601}
    assert second == {"fired": 0, "checked_events": 601}
    selects = [s for s in statements
               if s.lstrip().upper().startswith("SELECT")]
    # Candidate events + two chunked dedup-key lookups (601 keys).
    # Before: 2 SELECTs per due reminder = 1,202 here.
    assert len(selects) == 3, selects
    asyncio.run(engine.dispose())


def test_record_notification_created_flag_exact(tmp_path):
    from backend.notifications import (
        record_notification,
        record_notification_with_created,
    )

    engine, maker = _db(tmp_path)

    async def run():
        async with maker() as db:
            note, created = await record_notification_with_created(
                db, user_id="u1", dedup_key="k1", kind="calendar_reminder",
                title="T", source_type="calendar", source_id="e1",
                deliver=False)
            await db.commit()
            again, created_again = await record_notification_with_created(
                db, user_id="u1", dedup_key="k1", kind="calendar_reminder",
                title="T", source_type="calendar", source_id="e1",
                deliver=False)
            plain = await record_notification(
                db, user_id="u1", dedup_key="k1", kind="calendar_reminder",
                title="T", source_type="calendar", source_id="e1",
                deliver=False)
            return note, created, again, created_again, plain

    note, created, again, created_again, plain = asyncio.run(run())
    assert created is True and created_again is False
    assert note.id == again.id == plain.id
    asyncio.run(engine.dispose())


def test_email_fingerprint_two_queries_same_result(tmp_path):
    from backend.email_inbox import EmailMessageRow
    from backend.workflows import event_trigger_fingerprint
    from sqlalchemy import event as sa_event

    engine, maker = _db(tmp_path)
    now = datetime(2026, 12, 17, 12, 0)
    statements: list[str] = []

    @sa_event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _capture(conn, cursor, statement, parameters, context, many):  # noqa: PLR0917 — SQLAlchemy event signature
        statements.append(statement)

    async def run():
        async with maker() as db:
            empty = await event_trigger_fingerprint("email", {}, db, "u1")
            db.add_all([
                EmailMessageRow(
                    id=f"m{i:010d}", user_id="u1", account_id="a1",
                    folder="INBOX", uid=str(i), subject=f"S{i}",
                    sender="a@b.c", seen=(i % 2 == 0),
                    body_text="y" * 5000,
                    created_at=now + timedelta(seconds=i))
                for i in range(50)])
            db.add(EmailMessageRow(
                id="other0000001", user_id="u2", account_id="a1",
                folder="INBOX", uid="x", subject="other",
                sender="z@b.c", seen=False, created_at=now))
            await db.commit()
        statements.clear()
        async with maker() as db:
            result = await event_trigger_fingerprint("email", {}, db, "u1")
        return empty, result

    (empty_fp, empty_payload), (fp, payload) = asyncio.run(run())
    assert empty_payload == {"unread": 0, "subject": "", "sender": ""}
    assert empty_fp.startswith("email:|0")
    assert payload == {"unread": 25, "subject": "S49", "sender": "a@b.c"}
    assert fp.startswith("email:2026-12-17T12:00:49|50|")
    selects = [s for s in statements
               if s.lstrip().upper().startswith("SELECT")]
    assert len(selects) == 2, selects
    # The newest-row query no longer drags the body along.
    assert all("body_text" not in s for s in selects)
    asyncio.run(engine.dispose())


def test_calendar_fingerprint_selects_only_read_columns(tmp_path):
    from backend.workflows import event_trigger_fingerprint
    from sqlalchemy import event as sa_event

    engine, maker = _db(tmp_path)
    today = datetime.now(UTC).replace(hour=10, minute=0, second=0,
                                      microsecond=0, tzinfo=None)
    statements: list[str] = []

    @sa_event.listens_for(engine.sync_engine, "before_cursor_execute")
    def _capture(conn, cursor, statement, parameters, context, many):  # noqa: PLR0917 — SQLAlchemy event signature
        statements.append(statement)

    async def run():
        async with maker() as db:
            db.add(_event("today0000001", today, reminders="[]"))
            await db.commit()
        statements.clear()
        async with maker() as db:
            return await event_trigger_fingerprint(
                "calendar", {}, db, "u1")

    fp, payload = asyncio.run(run())
    assert fp.startswith("calendar:v2:")
    assert payload["events"][0]["title"] == "today0000001"
    selects = [s for s in statements if "calendar_events" in s]
    assert selects and all("description" not in s for s in selects)
    asyncio.run(engine.dispose())


def test_file_fingerprint_off_event_loop_same_result(tmp_path, monkeypatch):
    import backend.workflows as wfmod

    watched = tmp_path / "watched"
    (watched / "sub").mkdir(parents=True)
    (watched / "a.txt").write_text("hello", encoding="utf-8")
    (watched / "sub" / "b.txt").write_text("world!", encoding="utf-8")
    monkeypatch.setattr(wfmod, "_workspace_path", lambda _raw: watched)

    src = (ROOT / "mainfiles/backend/workflows.py").read_text(
        encoding="utf-8")
    assert "await asyncio.to_thread(\n            _file_trigger_fingerprint" in src

    async def run():
        return await wfmod.event_trigger_fingerprint(
            "file", {"path": "watched"}, None, "u1")

    fp, payload = asyncio.run(run())
    assert fp.startswith("file:v2:")
    assert payload == {"files": ["a.txt", "sub/b.txt"]}
    # Identical to the synchronous helper it now delegates to.
    assert (fp, payload) == wfmod._file_trigger_fingerprint(
        watched, "watched")
    # Missing path keeps its honest fingerprint.
    monkeypatch.setattr(wfmod, "_workspace_path",
                        lambda _raw: tmp_path / "nope")
    fp2, payload2 = asyncio.run(run())
    assert fp2 == "file:missing" and payload2 == {"path": "watched"}
