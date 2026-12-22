"""P51B112-F features/calendar plain states + docs.

Probed first at base e97b911ed: calendar save errors echoed the
typed timezone / date / colour back and spoke field names
(recurrence.freq, recurrence.by_weekday, reminder_minutes,
integers); import notes echoed raw calendar-file codes
(FREQ=..., BYSETPOS); subscription sync stored the raw
exception text as the shown last_error. Docs re-based to
batches 1-111 / e97b911ed. Tabs/journeys live results are in
P51B112-F.md.
"""
import asyncio
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_JARGON = ("recurrence.", "reminder_minutes", "starts_at",
           "ends_at", "integer", "iCal", "VEVENT", "SUMMARY",
           "DTSTART", "EXDATE", "FREQ", "BYDAY", "BYSETPOS",
           "SECRETXYZ", "must be one of", "credentials",
           "Subscription", "HTTP", "JSON", "limit must",
           "Window is capped", "exceptions", "Datetime")


def _plain(message):
    assert message and message.endswith("."), message
    for word in _JARGON:
        assert word not in message, (word, message)
    return message


def test_calendar_validators_plain_no_echo():
    from backend.calendar_events import (
        CalendarError,
        normalise_event_payload,
        parse_ics,
        parse_instant,
        zone,
    )

    base = {"title": "Dentist",
            "starts_at": "2026-12-23T09:00:00Z"}
    bad_payloads = [
        {**base, "timezone": "Mars/SECRETXYZ"},
        {**base, "starts_at": "blahSECRETXYZ"},
        {**base, "color": "blurpleSECRETXYZ"},
        {**base, "recurrence": {"freq": "fortnightlySECRETXYZ"}},
        {**base, "recurrence": {"freq": "weekly",
                                "interval": "2"}},
        {**base, "recurrence": {"freq": "weekly", "interval": 0}},
        {**base, "recurrence": {"freq": "daily",
                                "by_weekday": [1]}},
        {**base, "recurrence": {"freq": "weekly",
                                "by_weekday": "mon"}},
        {**base, "recurrence": {"freq": "weekly",
                                "by_weekday": ["mon"]}},
        {**base, "recurrence": {"freq": "weekly",
                                "by_weekday": [9]}},
        {**base, "recurrence": {"freq": "weekly", "count": "3"}},
        {**base, "recurrence": {"freq": "weekly", "count": 0}},
        {**base, "recurrence": {"freq": "weekly",
                                "until": "blahSECRETXYZ"}},
        {**base, "recurrence": {"freq": "weekly",
                                "until": "2026-01-01"}},
        {**base, "recurrence": {"freq": "weekly", "exdates": [
            "2026-12-30T09:00:00Z"] * 10000}},
        {**base, "recurrence": {"freq": "weekly",
                                "exdates": ["blahSECRETXYZ"]}},
        {**base, "reminder_minutes": 30},
        {**base, "reminder_minutes": ["30"]},
        {**base, "reminder_minutes": [-5]},
        {**base, "reminder_minutes": list(range(20))},
        {**base, "title": "  "},
        {**base, "title": "x" * 201},
        {**base, "ends_at": "2026-12-23T08:00:00Z"},
        {**base, "recurrence": "every SECRETXYZ"},
    ]
    for payload in bad_payloads:
        try:
            normalise_event_payload(payload)
        except CalendarError as exc:
            _plain(str(exc))
        else:  # pragma: no cover - a bad shape saved
            raise AssertionError(payload)

    for fn in (lambda: zone("Mars/SECRETXYZ"),
               lambda: parse_instant(None),
               lambda: parse_ics("hello SECRETXYZ")):
        try:
            fn()
        except CalendarError as exc:
            _plain(str(exc))
        else:  # pragma: no cover
            raise AssertionError(fn)

    # Import notes are plain words, never raw file codes/echoes.
    parsed = parse_ics(
        "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:1\r\n"
        "SUMMARY:X\r\nDTSTART:20261223T090000Z\r\n"
        "RRULE:FREQ=SECRETXYZ;BYSETPOS=1\r\n"
        "END:VEVENT\r\nEND:VCALENDAR")
    assert parsed["unsupported"], parsed
    for note in parsed["unsupported"]:
        for word in _JARGON:
            assert word not in note, (word, note)

    # Real shapes still pass.
    assert normalise_event_payload(dict(base))["title"] == "Dentist"
    good = parse_ics(
        "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:1\r\n"
        "SUMMARY:X\r\nDTSTART:20261223T090000Z\r\n"
        "END:VEVENT\r\nEND:VCALENDAR")
    assert len(good["events"]) == 1 and good["skipped"] == 0


def test_calendar_api_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p51b112f.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "up"))
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    reset_engine_for_testing()
    app = create_app()

    async def _create():
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())
    client = TestClient(app, raise_server_exceptions=False)
    creds = {"username": "p51b112f_user",
             "password": "StrongPass123!"}
    data = client.post("/api/auth/register", json=creds).json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    good = {"title": "Dentist",
            "starts_at": "2026-12-23T09:00:00Z"}

    for payload in (
            {**good, "timezone": "Mars/SECRETXYZ"},
            {**good, "recurrence": {"freq": "weekly",
                                    "interval": "2"}},
            {**good, "reminder_minutes": ["30"]}):
        r = client.post("/api/calendar/events", headers=headers,
                        json=payload)
        assert r.status_code == 422, r.text
        _plain(r.json()["detail"])

    missing = client.get("/api/calendar/events/nopeSECRETXYZ",
                         headers=headers)
    assert missing.status_code == 404, missing.text
    _plain(missing.json()["detail"])

    bad_window = client.get(
        "/api/calendar/events?start=2026-12-24T00:00:00Z"
        "&end=2026-12-23T00:00:00Z", headers=headers)
    assert bad_window.status_code == 422, bad_window.text
    _plain(bad_window.json()["detail"])

    bad_link = client.post(
        "/api/calendar/subscriptions", headers=headers,
        json={"url": "ftp://SECRETXYZ.example/feed.ics"})
    assert bad_link.status_code == 422, bad_link.text
    _plain(bad_link.json()["detail"])

    empty_import = client.post(
        "/api/calendar/import", headers=headers,
        json={"ics_text": ""})
    assert empty_import.status_code == 422, empty_import.text
    _plain(empty_import.json()["detail"])

    # A valid event still saves.
    made = client.post("/api/calendar/events", headers=headers,
                       json=good)
    assert made.status_code == 201, made.text


def test_docs_current_to_batch111():
    def read(rel):
        return (_ROOT / rel).read_text(encoding="utf-8")
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = read(rel)
        assert "e97b911ed" in text, rel
        assert "96ac47f66" in text, rel  # batch-110 seam, history
        assert "729" in text and "4 Partial" in text, rel
    assert "batches 1–111 merged" in read("README.md")
    assert "1,530" in read("README.md")
    assert "3,914 commits" in read("ARCHITECTURE.md")
    assert "450,245" in read("ARCHITECTURE.md")
    index = read("docs/README.md")
    assert "1,045 tracked" in index and "1,040 tracked" in index
    assert "| `docs/planning/` | 1,016 |" in index
    assert "929 → 934" in index
    assert "924 → 929" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|",
                                       links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links
    assert "e97b911ed" in links
    assert "batches 19–126" in links
    rows = json.loads(read(
        "docs/planning/FEATURE_TRACEABILITY.json"))
    assert Counter(r["observed_status"] for r in rows) == {
        "Implemented": 729, "Partially implemented": 4}
