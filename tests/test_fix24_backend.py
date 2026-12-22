"""FIX24 hunt — backend/content correctness defects.

Probes: document export round-trips (checkbox state, snake_case,
parenthesised links, footnote-token collisions, empty table
cells), data-analysis ops/expressions, everyday format/money/date
tools, spreadsheet CSV export, and iCal import. 6 defect groups
fixed:

1. Dates: age borrow gave negative days (Jan 31 -> Mar 1 was
   0y 1m -2d), a span ending 9999-12-31 overflowed the
   working-day loop, and "2026-12-14garbage" was truncated and
   accepted. Fractional/bool day counts truncated silently.
2. Format tools: JSON validate blessed NaN/Infinity and tidy
   emitted them back as invalid JSON, 1e999 became Infinity,
   repeated keys silently dropped a value, Excel's CSV BOM
   became part of the first heading, XML tidy dropped
   processing instructions. Money: sub-paise amounts rounded
   to 0.00 while saying ok, bool/fractional inputs truncated,
   a foreign-currency amount displayed paise-rounded to 0.0.
3. Data analysis: BOM column names, all-empty rows vanishing,
   "007"/20-digit IDs typed numeric and collapsed, "1_000"
   parsed as a number, rupee amounts never normalising,
   normalize_numbers mutating the caller's dataset, fill
   constants of the wrong type stored verbatim (NaN crashed
   statistics), expression min(a)/abs(a,2) bare TypeErrors,
   dead-side division in and/or, huge literals escaping.
4. Document export: snake_case and "2 * 3 * 4" mangled by
   emphasis stripping, checkbox done/open state lost in every
   format but Markdown, literal "[[FN1]]" text becoming a
   phantom footnote, rich-path link hrefs truncated at
   parenthesised URLs, empty first/last table cells shifting
   rows.
5. Spreadsheet CSV export guarded every negative amount as
   "'-500" text Excel sums skip (FIX23's XLSX defect, in CSV).
6. iCal import: unescape corrupted literal backslash sequences
   (C:\\new), STATUS:CANCELLED events imported as live,
   RDATE/RECURRENCE-ID silently dropped, Windows timezone
   names ("India Standard Time") skipped every event, and
   reminder minutes truncated bool/float/str inputs.

Synthetic data only; no network, no provider.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


# ---------------------------------------------------------- 1. dates

def test_age_never_negative_days_and_year_9999_span():
    from backend.everyday import EverydayError, date_tool

    got = date_tool("between", "2026-01-31", "2026-03-01")
    assert got["age"] == {"years": 0, "months": 1, "days": 1}
    # The pinned P18 case is unchanged.
    got = date_tool("between", "2000-06-15", "2026-06-14")
    assert got["age"] == {"years": 25, "months": 11, "days": 30}
    # A span ending at the last representable day must not
    # overflow the working-day loop.
    got = date_tool("between", "9999-12-01", "9999-12-31")
    assert got["days"] == 30 and got["working_days"] == 23
    with pytest.raises(EverydayError, match="was not understood"):
        date_tool("add", "2026-12-14garbage", days=1)
    # A full ISO datetime still names a clear day.
    assert date_tool("add", "2026-12-14T10:00:00",
                     days=1)["result"] == "2026-12-15"
    for bad in (1.9, True, float("nan")):
        with pytest.raises(EverydayError, match="whole number"):
            date_tool("add", "2026-12-14", days=bad)


# ---------------------------------------------- 2. format + money

def test_json_tool_rejects_non_json_values_and_repeated_keys():
    from backend.everyday import format_data

    for text in ('{"a": NaN}', '{"a": Infinity}',
                 '{"a": -Infinity}', '{"a": 1e999}'):
        out = format_data("json", "validate", text)
        assert out["ok"] is False, text
        out = format_data("json", "pretty", text)
        assert out["ok"] is False, text
    out = format_data("json", "pretty", '{"a": 1, "a": 2}')
    assert out["ok"] is False and "repeats the key" in out["error"]
    ok = format_data("json", "pretty", '{"a": 1, "b": [true, null]}')
    assert ok["ok"] and '"a": 1' in ok["output"]


def test_csv_bom_heading_and_xml_processing_instruction():
    from backend.everyday import format_data

    out = format_data("csv", "to_json", "\ufeffname,age\nAsha,30")
    assert out["ok"] and '"name": "Asha"' in out["output"]
    assert "\ufeff" not in out["output"]
    out = format_data("xml", "pretty",
                      "<a><?pi keep me?><b>1</b></a>")
    assert out["ok"] and "<?pi keep me?>" in out["output"]


def test_money_sub_paise_bool_and_fractional_months_refused():
    from backend.everyday import EverydayError, money_tool

    with pytest.raises(EverydayError, match="one paisa"):
        money_tool("gst_add", 0.001, 18)
    with pytest.raises(EverydayError):
        money_tool("gst_add", True, 18)
    with pytest.raises(EverydayError, match="whole number"):
        money_tool("loan", 1000, 10, 12.9)
    # A foreign amount is shown as entered, not rounded to 0.0
    # beside a non-zero converted total.
    out = money_tool("currency", 0.001, 0, 12, 83.5)
    assert out["amount"] == 0.001 and out["total"] == 0.08
    # Normal money maths is unchanged.
    assert money_tool("gst_add", 100, 18)["total"] == 118.0


# --------------------------------------------------- 3. data tools

def test_parse_csv_bom_empty_rows_and_id_columns():
    from backend.data_analysis import parse_csv, to_csv

    ds = parse_csv("\ufeffid,amt\n007,10\n008,20\n,")
    assert ds.column_names == ["id", "amt"]
    # Leading-zero codes stay text; the all-empty row is a real
    # record, not a blank line.
    assert ds.rows[0]["id"] == "007"
    assert ds.rows[-1] == {"id": None, "amt": None}
    assert "007" in to_csv(ds)
    ds = parse_csv("id\n12345678901234567890\n12345678901234567891")
    assert ds.columns[0].kind == "text"
    assert ds.rows[0]["id"] != ds.rows[1]["id"]
    # Python-literal underscores are not CSV numbers.
    ds = parse_csv("amt\n1_000\n2")
    assert ds.columns[0].kind == "text"


def test_normalize_rupee_and_no_caller_mutation():
    from backend.data_analysis import apply_ops, parse_csv

    # Rupee amounts are unambiguous numbers at parse time now.
    ds = parse_csv("amt,note\n₹5,x\n₹7,y")
    assert ds.rows[0]["amt"] == 5.0
    assert ds.columns[0].kind == "numeric"
    # '%' stays text until the explicit op (its /100 choice must
    # not be silent), so this is the re-typing path: the result
    # is numeric and the caller's dataset is untouched.
    ds = parse_csv("amt,note\n50%,x\n70%,y")
    assert ds.columns[0].kind == "text"
    out, _ = apply_ops(ds, [{"op": "normalize_numbers"}])
    assert out.rows[0]["amt"] == 0.5
    assert out.columns[0].kind == "numeric"
    assert ds.columns[0].kind == "text"
    assert ds.rows[0]["amt"] == "50%"


def test_fill_constant_type_checked_and_kind_matched():
    from backend.data_analysis import (DataAnalysisError, apply_ops,
                                       parse_csv)

    ds = parse_csv("a,b\n1,x\n,y")
    for bad in (True, float("nan"), float("inf"), ["x"],
                {"x": 1}, "text"):
        with pytest.raises(DataAnalysisError):
            apply_ops(ds, [{"op": "fill_missing", "column": "a",
                            "method": "constant", "value": bad}])
    out, _ = apply_ops(ds, [{"op": "fill_missing", "column": "a",
                             "method": "constant", "value": "9.5"}])
    assert out.rows[1]["a"] == 9.5
    ds = parse_csv("name,age\nAsha,30\n,25")
    out, _ = apply_ops(ds, [{"op": "fill_missing",
                             "column": "name",
                             "method": "constant", "value": 0}])
    assert out.rows[1]["name"] == "0"


def test_expression_arity_short_circuit_and_huge_literals():
    from backend.data_analysis import (DataAnalysisError,
                                       evaluate_expression)

    for expr in ("min(a)", "max(a)", "abs(a, 2)", "round(a, 2)",
                 "9" * 5000, "1" + "0" * 400, "abs(-1e308)"):
        with pytest.raises(DataAnalysisError):
            evaluate_expression(expr, {"a": 2.0}, {"a"})
    # Dead sides of and/or are not evaluated.
    assert evaluate_expression("0 and 1/0", {"a": 0.0}, {"a"}) == 0.0
    assert evaluate_expression("1 or 1/0", {"a": 0.0}, {"a"}) == 1.0
    assert evaluate_expression("min(a, 3) + abs(-1)",
                               {"a": 2.0}, {"a"}) == 3.0


# ---------------------------------------------- 4. document export

def test_export_keeps_snake_case_multiplication_and_checkboxes():
    from backend.document_export import export_document

    content = ("Use my_file_name here. 2 * 3 * 4 = 24. "
               "**bold** and _ital_.")
    txt = export_document("T", content, "document", "txt")
    assert txt.data.decode() == (
        "Use my_file_name here. 2 * 3 * 4 = 24. bold and ital.")
    html = export_document("T", content, "document",
                           "html").data.decode()
    assert "my_file_name" in html and "2 * 3 * 4" in html
    assert "<strong>bold</strong>" in html
    assert "<em>ital</em>" in html

    tasks = "- [x] done task\n- [ ] open task"
    txt = export_document("T", tasks, "document", "txt")
    assert txt.data.decode() == "[x] done task\n[ ] open task"
    from backend.slide_deck import deck_to_markdown, markdown_to_deck
    deck_md = deck_to_markdown(markdown_to_deck("# S\n" + tasks))
    assert "- [x] done task" in deck_md
    assert "- [ ] open task" in deck_md


def test_export_footnote_token_collision_and_link_parens():
    from backend.document_export import export_document

    literal = "Literal [[FN1]] token here."
    html = export_document("T", literal, "document",
                           "html").data.decode()
    assert "[[FN1]]" in html and "<sup>" not in html
    mixed = "Real[^a] and literal [[FN1]].\n\n[^a]: Note."
    txt = export_document("T", mixed, "document", "txt")
    assert txt.data.decode() == (
        "Real[1] and literal [[FN1]].\n\nNotes\n1. Note.")
    link = "See [site](https://example.com/a_(b)) end"
    html = export_document("T", link, "document",
                           "html").data.decode()
    assert 'href="https://example.com/a_(b)"' in html
    assert ") end" not in html


def test_export_empty_table_cells_keep_their_column():
    from backend.document_export import _blocks

    blocks = _blocks("| a | b |\n|---|---|\n|| hi |\n| yo ||")
    assert blocks == [("table", [["a", "b"], ["", "hi"],
                                  ["yo", ""]])]


# ------------------------------------------- 5. spreadsheet CSV

def test_spreadsheet_csv_negative_amounts_are_numbers():
    from backend.spreadsheet import (export_csv, import_csv,
                                     normalize_workbook)

    wb = import_csv(b"name,amount\nAsha,-500\nRavi,300\n")
    assert export_csv(wb) == \
        b"name,amount\r\nAsha,-500\r\nRavi,300\r\n"
    wb = normalize_workbook({"sangam_sheet": 1, "sheets": [{
        "name": "S", "cells": {
            "A1": {"v": "-007"},            # text code: guarded
            "A2": {"v": "=-250*2"},          # numeric: plain
            "B1": {"v": "-2+2"},             # formula shape
            "B2": {"v": "@handle"},
            "B3": {"v": "-0.05", "fmt": "percent"},
            "B4": {"v": '="=2+2"', "fmt": "percent"},
        }}]})
    out = export_csv(wb).decode()
    assert "'-007" in out and "-500" in out
    assert "'-2+2" in out and "'@handle" in out
    assert "-5.00%" in out and "'-5.00%" not in out
    assert "'=2+2" in out  # text under a numeric format: guarded


# ---------------------------------------------------- 6. iCal

def test_ics_unescape_round_trip_literal_backslashes():
    from backend.calendar_events import _escape_ics, _unescape_ics

    for text in (r"C:\new folder", r"a\,b", r"a\;b", "a\\b",
                 "line1\nline2", "a,b;c"):
        assert _unescape_ics(_escape_ics(text)) == text


def test_ics_cancelled_windows_zone_and_unsupported_parts():
    from backend.calendar_events import parse_ics

    ics = (
        "BEGIN:VCALENDAR\r\n"
        "BEGIN:VEVENT\r\nUID:1\r\nSUMMARY:Cancelled meet\r\n"
        "DTSTART:20261220T100000Z\r\nSTATUS:CANCELLED\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:2\r\nSUMMARY:Series\r\n"
        "DTSTART;TZID=India Standard Time:20261220T100000\r\n"
        "DTEND;TZID=India Standard Time:20261220T110000\r\n"
        "RRULE:FREQ=WEEKLY;COUNT=4\r\n"
        "RDATE:20270110T100000Z\r\n"
        "RECURRENCE-ID:20261227T100000Z\r\n"
        "END:VEVENT\r\nEND:VCALENDAR\r\n")
    parsed = parse_ics(ics)
    assert [e["title"] for e in parsed["events"]] == ["Series"]
    event = parsed["events"][0]
    assert event["timezone"] == "Asia/Kolkata"
    assert event["starts_at"] == "2026-12-20T04:30:00Z"
    assert parsed["skipped"] == 1
    # P51B112-F: import notes are plain words, never raw codes.
    assert parsed["unsupported"] == [
        "a cancelled event",
        "a change to one date of a repeating event",
        "extra dates for a repeating event",
    ]
    assert not any(code in note for note in parsed["unsupported"]
                   for code in ("STATUS", "RDATE", "RECURRENCE-ID"))


def test_reminder_minutes_must_be_real_integers():
    from backend.calendar_events import (CalendarError,
                                         validate_reminders)

    for bad in ([True], [1.9], ["30"]):
        with pytest.raises(CalendarError):
            validate_reminders(bad)
    assert validate_reminders([30, 10, 30]) == [10, 30]
