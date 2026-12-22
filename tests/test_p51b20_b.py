"""P51 batch20 agent B: deeper customer journeys.

Probed calendar, diagram brands, everyday split/dates/colour,
life reminders/convert and Analyze datasets end to end on a
fresh account. Defects fixed:

- Plain-words dates/times were refused with ISO jargon on
  calendar events ("21 Dec 2026 9am", "21/12/2026",
  "21 disambar 2026"), life reminders and the everyday date
  tool (whose 10-char field cap refused them before parsing),
  while documents/Analyze/sheet read the same words.
  Impossible dates/times still refuse — nothing invented.
- Calendar timezone "IST"/"India"/"Kolkata", colour "red"/
  "#f00" and repeat "every Monday" were refused; stored
  canonical (Asia/Kolkata, #ff0000, weekly by_weekday).
- A spaces-only diagram brand name saved (200) and a junk
  accent was substituted into the diagram verbatim; blank
  names refuse plainly, accents normalise or refuse plainly.
- Bill split treated "Asha"/"asha" as two people (a transfer
  from asha to Asha) and refused a payer typed in another
  case. One person, any case.
- Everyday colour refused colour words; life convert refused
  full unit names ("mile", "kilometre", "pound", "celsius")
  with an abbreviation dump (and an 8-char field cap).
- A spaces-only Analyze dataset name saved as "".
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


def test_natural_dates_units_colours_plainly():
    from backend.calendar_events import (
        CalendarError, parse_instant, validate_recurrence)
    from backend.colours import normalise_colour
    from backend.everyday import colour_tool, date_tool, split_expenses
    from backend.life_data import convert_unit

    # Natural calendar instants; naive = wall time in the zone.
    assert parse_instant("21 Dec 2026 9am", "Asia/Kolkata") == \
        datetime(2026, 12, 21, 3, 30, tzinfo=UTC)
    assert parse_instant("21/12/2026 9:00 am", "IST") == \
        datetime(2026, 12, 21, 3, 30, tzinfo=UTC)
    assert parse_instant("December 21, 2026 at 9 pm") == \
        datetime(2026, 12, 21, 21, 0, tzinfo=UTC)
    assert parse_instant("21 disambar 2026") == \
        datetime(2026, 12, 21, tzinfo=UTC)
    assert parse_instant("21 दिसंबर 2026 9am") == \
        datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
    assert parse_instant("2026-12-21T09:00:00Z") == \
        datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
    for bad in ("31 Feb 2026", "21 Dec 2026 13pm",
                "21 Dec 2026 25:00", "banana", "21/13/2026"):
        try:
            parse_instant(bad)
        except CalendarError as exc:
            assert "ISO" not in str(exc), bad
        else:
            raise AssertionError(bad)
    assert validate_recurrence("every Monday") == {
        "freq": "weekly", "interval": 1, "by_weekday": [0]}
    assert validate_recurrence("every 2 weeks") == {
        "freq": "weekly", "interval": 2}
    assert validate_recurrence("har roz") == {
        "freq": "daily", "interval": 1}
    assert validate_recurrence({"freq": "weekly"}) == {
        "freq": "weekly", "interval": 1}

    # Colour words everywhere, junk never guessed.
    assert normalise_colour("red") == "#ff0000"
    assert normalise_colour("sky-blue") == "#87ceeb"
    assert normalise_colour("#f00") == "#ff0000"
    assert normalise_colour("banana") is None
    assert colour_tool("red", "white")["hex"] == "#ff0000"

    # Everyday dates in plain words.
    out = date_tool("between", "20/12/2026", "25 Dec 2026")
    assert out["days"] == 5
    out = date_tool("add", "20 disambar 2026", days=5)
    assert out["result"] == "2026-12-25"

    # Split: one person in any case, exact settle-up.
    out = split_expenses(
        ["Asha", "asha", "Ravi"],
        [{"payer": "ASHA", "amount": 100,
          "among": ["asha", "RAVI"]}])
    assert [b["person"] for b in out["balances"]] == ["Asha", "Ravi"]
    assert out["transfers"] == [
        {"from": "Ravi", "to": "Asha", "amount": 50.0}]

    # Full unit names; unknown units refused plainly with
    # no echo of the typed unit (P51B114-A).
    assert abs(convert_unit(1, "mile", "kilometre")
               - 1.609344) < 1e-9
    assert convert_unit(100, "celsius", "fahrenheit") == 212
    assert abs(convert_unit(1, "kilogram", "pounds")
               - 2.2046226) < 1e-6
    try:
        convert_unit(1, "blork", "km")
    except ValueError as exc:
        assert "blork" not in str(exc) and "known:" not in str(exc)
    else:
        raise AssertionError("blork")


def test_customer_journey_deeper_plain_states(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import (
        Base, _register_models, get_engine,
        reset_engine_for_testing)
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(
        settings, "DATABASE_URL",
        f"sqlite+aiosqlite:///{tmp_path / 'p51b20b.db'}")
    reset_engine_for_testing()

    async def _mk():
        _register_models()
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_mk())
    client = TestClient(create_app(), raise_server_exceptions=False)
    created = client.post("/api/auth/register", json={
        "username": "journey20b", "password": "StrongPass123!"})
    assert created.status_code in (200, 201), created.text
    login = client.post("/api/auth/login", json={
        "username": "journey20b", "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    headers = {"Authorization": f"Bearer {data['access_token']}",
               "X-CSRF-Token": data["csrf_token"]}
    client.cookies.clear()

    # Calendar: natural date/time, IST, colour word, plain
    # repeat — stored canonical, shown back plainly.
    event = client.post("/api/calendar/events", headers=headers, json={
        "title": "  Dentist  ", "starts_at": "21 Dec 2026 9am",
        "ends_at": "21/12/2026 10am", "timezone": "IST",
        "color": "red", "recurrence": "every Monday"})
    assert event.status_code == 201, event.text
    body = event.json()
    assert body["title"] == "Dentist"
    assert body["starts_at"] == "2026-12-21T03:30:00Z"
    assert body["timezone"] == "Asia/Kolkata"
    assert body["color"] == "#ff0000"
    assert body["recurrence"]["by_weekday"] == [0]
    blank = client.post("/api/calendar/events", headers=headers, json={
        "title": "  ", "starts_at": "21 Dec 2026 9am"})
    assert blank.status_code == 422
    assert "Enter an event title" in blank.text
    bad_date = client.post("/api/calendar/events", headers=headers,
                           json={"title": "X",
                                 "starts_at": "31 Feb 2026"})
    assert bad_date.status_code == 422
    assert "ISO" not in bad_date.text
    assert "21 Dec 2026" in bad_date.text

    # Diagram brand: blank name refused, padded trimmed,
    # colour-word accent stored as hex, junk accent refused
    # on create and on apply (never substituted verbatim).
    brand_blank = client.post("/api/diagrams/brands",
                              headers=headers, json={"name": "   "})
    assert brand_blank.status_code == 422, brand_blank.text
    assert "Enter a brand name" in brand_blank.text
    brand = client.post("/api/diagrams/brands", headers=headers,
                        json={"name": "  My Brand  ",
                              "accent": "sky blue"})
    assert brand.status_code == 200, brand.text
    assert brand.json()["name"] == "My Brand"
    assert brand.json()["accent"] == "#87ceeb"
    junk = client.post("/api/diagrams/brands/apply",
                       headers=headers, json={
                           "template": "x __ACCENT__",
                           "accent": "banana;evil"})
    assert junk.status_code == 422
    assert "not a colour" in junk.text

    # Everyday: split case-identity, plain dates, colour word.
    split = client.post("/api/everyday/split", headers=headers, json={
        "people": ["Asha", "asha", "Ravi"],
        "expenses": [{"payer": "asha", "amount": 300}]})
    assert split.status_code == 200, split.text
    assert len(split.json()["balances"]) == 2
    dates = client.post("/api/everyday/dates", headers=headers, json={
        "action": "between", "start": "20 December 2026",
        "end": "25/12/2026"})
    assert dates.status_code == 200, dates.text
    assert dates.json()["days"] == 5
    colour = client.post("/api/everyday/colour", headers=headers,
                         json={"colour": "red",
                               "background": "white"})
    assert colour.status_code == 200, colour.text
    assert colour.json()["hex"] == "#ff0000"

    # Life: reminder due in plain words, convert full names.
    reminder = client.post("/api/life/entries", headers=headers, json={
        "kind": "reminder", "title": "Call home",
        "due_at": "21 Dec 2026 9am"})
    assert reminder.status_code == 201, reminder.text
    assert reminder.json()["entry"]["due_at"] == \
        "2026-12-21T09:00:00Z"
    convert = client.post("/api/life/convert", headers=headers, json={
        "value": 1, "from_unit": "mile", "to_unit": "kilometre"})
    assert convert.status_code == 200, convert.text
    assert abs(convert.json()["result"] - 1.609344) < 1e-9
    unknown = client.post("/api/life/convert", headers=headers, json={
        "value": 1, "from_unit": "blork", "to_unit": "km"})
    assert unknown.status_code == 422
    assert "known:" not in unknown.text

    # Analyze: blank dataset name refused, padded trimmed,
    # Indian-format amounts still read as numbers.
    dataset_blank = client.post(
        "/api/data-analysis/datasets", headers=headers, json={
            "name": "  ", "csv_text": "a,b\n1,2"})
    assert dataset_blank.status_code == 422, dataset_blank.text
    assert "Enter a dataset name" in dataset_blank.text
    dataset = client.post(
        "/api/data-analysis/datasets", headers=headers, json={
            "name": "  Sales  ",
            "csv_text": "month,amount\nJan,\"1,00,000\"\n"
                        "Feb,\"2,00,000\""})
    assert dataset.status_code == 201, dataset.text
    assert dataset.json()["name"] == "Sales"
    kinds = {c["name"]: c["kind"]
             for c in dataset.json()["columns"]}
    assert kinds["amount"] == "numeric"
