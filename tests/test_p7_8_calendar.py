"""P7-8: calendar core — events, recurrence, reminders, iCal, tools."""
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


def _api_client(tmp_path, monkeypatch):
    import backend.calendar_events  # noqa: F401 — registers tables
    import backend.gotify  # noqa: F401
    import backend.models  # noqa: F401
    import backend.notify_channels  # noqa: F401
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/cal.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client, username="p78_user"):
    creds = {"username": username, "password": "StrongPass123!"}
    resp = client.post("/api/auth/register", json=creds)
    data = resp.json() if resp.status_code == 201 else \
        client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


ICS = """BEGIN:VCALENDAR\r
VERSION:2.0\r
BEGIN:VEVENT\r
UID:evt-1@example.test\r
SUMMARY:Team standup\\, daily\r
DTSTART;TZID=Asia/Kolkata:20261214T090000\r
DTEND;TZID=Asia/Kolkata:20261214T093000\r
RRULE:FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4\r
EXDATE;TZID=Asia/Kolkata:20261216T090000\r
BEGIN:VALARM\r
TRIGGER:-PT15M\r
END:VALARM\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:evt-2@example.test\r
SUMMARY:Holiday\r
DTSTART;VALUE=DATE:20261225\r
DTEND;VALUE=DATE:20261226\r
END:VEVENT\r
BEGIN:VEVENT\r
SUMMARY:No start, skipped\r
END:VEVENT\r
END:VCALENDAR\r
"""


def test_recurrence_expansion_timezone_and_exceptions():
    from backend.calendar_events import CalendarEvent, expand_event

    def ev(**kw):
        base = {"user_id": "u", "title": "T", "timezone": "Asia/Kolkata",
                    "starts_at": datetime(2026, 12, 14, 3, 30),  # 09:00 IST
                    "ends_at": datetime(2026, 12, 14, 4, 0)}
        base.update(kw)
        return CalendarEvent(**base)

    import json
    weekly = ev(recurrence_json=json.dumps(
        {"freq": "weekly", "interval": 1, "by_weekday": [0, 2], "count": 4,
         "exdates": ["2026-12-16T03:30:00Z"]}))
    occ = expand_event(weekly, datetime(2026, 12, 1, tzinfo=UTC),
                       datetime(2027, 1, 31, tzinfo=UTC))
    # Mon 14, Wed 16 (excepted), Mon 21, Wed 23 — count is pre-exdate.
    assert [o["occurrence_start"] for o in occ] == [
        "2026-12-14T03:30:00Z", "2026-12-21T03:30:00Z",
        "2026-12-23T03:30:00Z"]

    # Monthly on the 31st skips February instead of clamping.
    monthly = ev(starts_at=datetime(2027, 1, 31, 3, 30),
                 ends_at=datetime(2027, 1, 31, 4, 30),
                 recurrence_json=json.dumps({"freq": "monthly", "count": 3}))
    occ = expand_event(monthly, datetime(2027, 1, 1, tzinfo=UTC),
                       datetime(2027, 12, 31, tzinfo=UTC))
    assert [o["occurrence_start"][:10] for o in occ] == [
        "2027-01-31", "2027-03-31", "2027-05-31"]

    # Daily across a DST jump stays at local wall time (America/New_York
    # springs forward 2027-03-14): 09:00 local = 14:00Z then 13:00Z.
    dst = ev(timezone="America/New_York",
             starts_at=datetime(2027, 3, 13, 14, 0),
             ends_at=datetime(2027, 3, 13, 15, 0),
             recurrence_json=json.dumps({"freq": "daily", "count": 3}))
    occ = expand_event(dst, datetime(2027, 3, 1, tzinfo=UTC),
                       datetime(2027, 4, 1, tzinfo=UTC))
    assert [o["occurrence_start"] for o in occ] == [
        "2027-03-13T14:00:00Z", "2027-03-14T13:00:00Z",
        "2027-03-15T13:00:00Z"]

    # Yearly Feb 29 skips non-leap years; until is inclusive.
    leap = ev(starts_at=datetime(2028, 2, 29, 3, 30),
              ends_at=datetime(2028, 2, 29, 4, 30),
              recurrence_json=json.dumps(
                  {"freq": "yearly", "until": "2032-02-29"}))
    occ = expand_event(leap, datetime(2028, 1, 1, tzinfo=UTC),
                       datetime(2033, 1, 1, tzinfo=UTC))
    assert [o["occurrence_start"][:10] for o in occ] == [
        "2028-02-29", "2032-02-29"]


def test_ics_parse_and_export_roundtrip():
    from backend.calendar_events import CalendarEvent, export_ics, parse_ics

    parsed = parse_ics(ICS)
    assert parsed["skipped"] == 1
    assert len(parsed["events"]) == 2
    first = parsed["events"][0]
    assert first["title"] == "Team standup, daily"
    assert first["starts_at"] == "2026-12-14T03:30:00Z"
    assert first["timezone"] == "Asia/Kolkata"
    assert first["recurrence"]["by_weekday"] == [0, 2]
    assert first["recurrence"]["exdates"] == ["2026-12-16T03:30:00Z"]
    assert first["reminder_minutes"] == [15]
    assert parsed["events"][1]["all_day"] is True

    import json
    ev = CalendarEvent(
        id="abc123", user_id="u", title="Team standup, daily",
        timezone="Asia/Kolkata",
        starts_at=datetime(2026, 12, 14, 3, 30),
        ends_at=datetime(2026, 12, 14, 4, 0),
        recurrence_json=json.dumps(first["recurrence"]),
        reminder_minutes_json="[15]", external_uid="evt-1@example.test")
    text = export_ics([ev])
    assert "DTSTART;TZID=Asia/Kolkata:20261214T090000" in text
    assert "RRULE:FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4" in text
    assert "TRIGGER:-PT15M" in text
    again = parse_ics(text)
    assert again["events"][0]["starts_at"] == first["starts_at"]
    assert again["events"][0]["recurrence"] == first["recurrence"]


def test_calendar_api_crud_owner_scope_and_reminders(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    # Second account seeded directly (register is single-account).
    async def _seed_other():
        from backend.auth import _hash_password
        from backend.database import AsyncSessionLocal
        from backend.models import User
        async with AsyncSessionLocal() as db:
            db.add(User(username="p78_other", password_salt="00",
                        password_hash=_hash_password("StrongPass123!", "00")))
            await db.commit()
    asyncio.run(_seed_other())
    from fastapi.testclient import TestClient
    other_client = TestClient(client.app)
    login = other_client.post("/api/auth/login", json={
        "username": "p78_other", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    other = {"Authorization": f"Bearer {data['access_token']}",
             "X-CSRF-Token": data["csrf_token"]}

    soon = datetime.now(UTC) + timedelta(minutes=10)
    resp = client.post("/api/calendar/events", headers=headers, json={
        "title": "Dentist", "starts_at": soon.isoformat(),
        "ends_at": (soon + timedelta(hours=1)).isoformat(),
        "timezone": "Asia/Kolkata", "location": "Clinic",
        "reminder_minutes": [15]})
    assert resp.status_code == 201, resp.text
    event = resp.json()
    assert event["timezone"] == "Asia/Kolkata"

    # Validation is honest.
    bad = client.post("/api/calendar/events", headers=headers, json={
        "title": "Bad", "starts_at": soon.isoformat(),
        "ends_at": soon.isoformat()})
    assert bad.status_code == 422
    bad_tz = client.post("/api/calendar/events", headers=headers, json={
        "title": "Bad tz", "starts_at": soon.isoformat(),
        "timezone": "Mars/Olympus"})
    assert bad_tz.status_code == 422

    window = {"start": (soon - timedelta(days=1)).isoformat(),
              "end": (soon + timedelta(days=1)).isoformat()}
    listed = client.get("/api/calendar/events", headers=headers,
                        params=window).json()["events"]
    assert [e["title"] for e in listed] == ["Dentist"]
    # Owner scope: the other account sees nothing and gets 404s.
    assert other_client.get("/api/calendar/events", headers=other,
                            params=window).json()["events"] == []
    assert other_client.get(f"/api/calendar/events/{event['id']}",
                            headers=other).status_code == 404
    assert other_client.delete(f"/api/calendar/events/{event['id']}",
                               headers=other).status_code == 404

    # Reminder due (starts in 10m, offset 15m): fires once, deduped.
    fired = client.post("/api/calendar/reminders/run", headers=headers).json()
    assert fired["fired"] == 1
    fired = client.post("/api/calendar/reminders/run", headers=headers).json()
    assert fired["fired"] == 0
    notes = client.get("/api/notifications", headers=headers).json()["notifications"]
    assert len(notes) == 1
    assert notes[0]["kind"] == "calendar_reminder"
    assert "Dentist" in notes[0]["title"]

    # Update + delete.
    updated = client.put(f"/api/calendar/events/{event['id']}",
                         headers=headers, json={"title": "Dentist (moved)"})
    assert updated.status_code == 200
    assert updated.json()["title"] == "Dentist (moved)"
    assert client.delete(f"/api/calendar/events/{event['id']}",
                         headers=headers).status_code == 200
    assert client.get(f"/api/calendar/events/{event['id']}",
                      headers=headers).status_code == 404


def test_calendar_import_export_and_exception_api(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    resp = client.post("/api/calendar/import", headers=headers,
                       json={"ics_text": ICS})
    assert resp.status_code == 200, resp.text
    assert resp.json()["imported"] == 2
    assert resp.json()["skipped"] == 1
    # Re-import dedupes by UID (updates, never duplicates).
    resp = client.post("/api/calendar/import", headers=headers,
                       json={"ics_text": ICS})
    assert resp.json() == {"ok": True, "imported": 0, "updated": 2,
                           "skipped": 1, "unsupported": []}

    listed = client.get("/api/calendar/events", headers=headers, params={
        "start": "2026-12-01T00:00:00Z", "end": "2027-01-31T00:00:00Z",
    }).json()["events"]
    standups = [e for e in listed if e["title"].startswith("Team standup")]
    assert len(standups) == 3  # 4 counted, 1 excepted in the feed

    exported = client.get("/api/calendar/export.ics", headers=headers)
    assert exported.status_code == 200
    assert "text/calendar" in exported.headers["content-type"]
    assert "UID:evt-1@example.test" in exported.text
    assert "SUMMARY:Holiday" in exported.text

    # Skip another occurrence through the API.
    event_id = standups[0]["event_id"]
    resp = client.post(f"/api/calendar/events/{event_id}/exceptions",
                       headers=headers,
                       json={"occurrence_start": standups[0]["occurrence_start"]})
    assert resp.status_code == 200
    listed = client.get("/api/calendar/events", headers=headers, params={
        "start": "2026-12-01T00:00:00Z", "end": "2027-01-31T00:00:00Z",
    }).json()["events"]
    assert len([e for e in listed if e["title"].startswith("Team")]) == 2


def test_subscription_sync_ssrf_and_secret_url(tmp_path, monkeypatch):
    from backend.calendar_events import (
        CalendarSubscription,
        encrypt_subscription_url,
        sync_subscription,
    )
    from backend.database import AsyncSessionLocal

    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    # Private/loopback subscription hosts are refused at sync (SSRF
    # guard) and the failure is recorded honestly, not hidden.
    resp = client.post("/api/calendar/subscriptions", headers=headers, json={
        "url": "webcal://127.0.0.1:9/secret-token/feed.ics", "name": "Local"})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["sync"]["ok"] is False
    assert "secret-token" not in resp.text  # URL never echoed back
    assert body["url_host"] == "127.0.0.1"
    subs = client.get("/api/calendar/subscriptions", headers=headers).json()
    assert "secret-token" not in str(subs)

    # Sync mechanics with an injected fetch: upsert + stale removal.
    async def run():
        async with AsyncSessionLocal() as db:
            from backend.models import User
            from sqlalchemy import select
            user = (await db.execute(select(User).where(
                User.username == "p78_user"))).scalars().first()
            sub = CalendarSubscription(
                user_id=user.id, name="Feed",
                url_encrypted=encrypt_subscription_url(
                    "https://example.com/feed.ics"),
                url_host="example.com")
            db.add(sub)
            await db.commit()
            await db.refresh(sub)

            async def fetch(url):
                return ICS
            # example.com resolves publicly; validate_url may need DNS —
            # stub it out for the mechanics test.
            import backend.ingest_url as ingest
            original = ingest.validate_url_async

            async def _validate(_url):
                return "example.com"
            ingest.validate_url_async = _validate
            try:
                first = await sync_subscription(db, sub, fetch=fetch)
                assert first["ok"] and first["imported"] == 2, first

                async def fetch_smaller(url):
                    return ICS.replace("evt-2@example.test", "evt-2@example.test") \
                        .split("BEGIN:VEVENT\r\nUID:evt-2")[0] + "END:VCALENDAR\r\n"
                second = await sync_subscription(db, sub, fetch=fetch_smaller)
                assert second["ok"] and second["removed"] == 1, second
            finally:
                ingest.validate_url_async = original
    asyncio.run(run())


def test_calendar_tools_and_approval_tier(tmp_path, monkeypatch):
    from backend.auth import tool_owner_id
    from backend.permission_policy import DEFAULT_APPROVAL_TOOLS, PERMISSION_MATRIX
    from backend.tools.builtin import (
        calendar_create_event_handler,
        calendar_delete_event_handler,
        calendar_list_events_handler,
        calendar_update_event_handler,
    )

    assert PERMISSION_MATRIX["calendar_list_events"] == "allow"
    for name in ("calendar_create_event", "calendar_update_event",
                 "calendar_delete_event"):
        assert PERMISSION_MATRIX[name] == "ask"
        assert name in DEFAULT_APPROVAL_TOOLS

    client = _api_client(tmp_path, monkeypatch)
    _auth(client)
    if True:  # read the account id from the DB
        async def _uid():
            from backend.database import AsyncSessionLocal
            from backend.models import User
            from sqlalchemy import select
            async with AsyncSessionLocal() as db:
                return (await db.execute(select(User).where(
                    User.username == "p78_user"))).scalars().first().id
        user_id = asyncio.run(_uid())

    async def run():
        token = tool_owner_id.set(user_id)
        try:
            created = await calendar_create_event_handler(
                title="Tool event", starts_at="2026-12-20T09:00:00",
                timezone="Asia/Kolkata", reminder_minutes=[15])
            assert created["ok"], created
            event_id = created["event"]["id"]
            assert created["event"]["starts_at"] == "2026-12-20T03:30:00Z"
            listed = await calendar_list_events_handler(
                start="2026-12-20T00:00:00Z", end="2026-12-21T00:00:00Z")
            assert listed["count"] == 1
            updated = await calendar_update_event_handler(
                event_id=event_id, title="Tool event v2")
            assert updated["event"]["title"] == "Tool event v2"
            deleted = await calendar_delete_event_handler(event_id=event_id)
            assert deleted["ok"]
        finally:
            tool_owner_id.reset(token)
        # No owner -> honest error, never a guessed account.
        assert "error" in await calendar_list_events_handler()
    asyncio.run(run())
