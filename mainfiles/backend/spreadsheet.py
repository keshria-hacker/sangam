"""spreadsheet.py — P10-SHEET + P11/P12-OFFICE: grid, formulas, charts.

A sheet artifact's content is either legacy CSV text (Phase 9) or a JSON
workbook: {"sangam_sheet": 1, "active": 0, "sheets": [{"name", "cells":
{"A1": {"v": raw, "fmt": optional, "link": optional safe URL,
"note": optional cell comment}}, "col_widths": {"A": px},
"hidden": true when the sheet was hidden in the file it came from
(P23-OFFICE: links, notes and hidden sheets survive import/export),
"merges": ["A1:C1", ...], "hidden_rows": [4, ...], "hidden_cols":
[4, ...], "validations": [{"range", "kind": list|whole|decimal|
date|time|text_length|custom, "operator", "values": [...],
"allow_blank", "prompt"/"error" (+titles), "source": "range" for a
list that reads its choices from cells, "name" for a list that
reads them from a defined name (P33-OFFICE)}], "conditional": [{"range",
"kind": cell_is|text|formula|duplicate|unique|colour_scale|
data_bar|icon_set|top10|average, "operator", "values": [...],
"fill"/"font": "#rrggbb", "bold", "italic", plus per kind:
colour_scale "stops" [{type, value?, colour}], data_bar "colour"
(+ "negative_colour", "min"/"max" bounds), icon_set "icon_set"
name + "thresholds", top10 "rank" (+ "percent"/"bottom"),
average "above" (+ "equal"/"std_dev")}]
(P24-OFFICE: merged cells, hidden rows/columns, data validation
and conditional formatting survive XLSX/ODS import and export;
P25-OFFICE: colour scales, data bars, icon sets, top-10 and
above/below-average rules too; P26-OFFICE: simple highlight
rules can be authored/edited/deleted in the grid and theme
colours resolve on XLSX import; P27-OFFICE: formula and icon-set
highlight rules and every checking rule can be authored too,
"allow_blank": false is stored explicitly and blocks clearing,
and indexed colours resolve on XLSX import; P28-OFFICE:
choice lists may read another sheet ("'My Lists'!$A$1:$A$4"),
bounds may be expressions ("$B$1", "TODAY()"), newer icon sets
(3Stars/3Triangles/5Boxes) author and travel in XLSX as the x14
extension, checking rules may warn instead of stop
("error_style": "warning"|"information") and highlight rules
may stop lower rules ("stop_if_true"); P29-OFFICE: colour-scale
stops and data-bar bounds are authorable in plain words (lowest/
highest, number, percent, percentile, formula), data bars carry
"axis_position"/"axis_colour"/"gradient" (fading) and travel in
XLSX as Excel's x14 extension; the layout/rule keys are
absent when empty, so older workbooks stay byte-identical),
plus workbook-level "tables": [{"name", "sheet", "ref", "columns",
optional "totals"/"no_header"}] (P51B104-F: Excel tables and
structured references Sales[Qty]/Sales[@Qty] evaluate and
survive XLSX; ODS carries a database range + plain ranges,
as LibreOffice writes them), plus workbook-level "names": [{"name", "ref", optional "sheet"
for a sheet-local name, optional "hidden"}] (P32-OFFICE: defined
names survive XLSX/ODS import and export and evaluate in
formulas; "ref" is the expression text without "=", a range, a
constant, a formula or a LAMBDA; P33-OFFICE: names are
authorable in the grid, a name may feed a checking-rule list
or a chart, and LAMBDA evaluates — immediately called, bound
by LET, or stored as a defined name and called by that name;
P34-OFFICE: MAP/REDUCE/SCAN/BYROW/BYCOL/MAKEARRAY evaluate
in both engines, and an imported chart whose cells exactly
match one defined name re-links to that name),
"rows", "cols", "freeze_rows", "freeze_cols",
"filter": [{"col", "text"}, ...] | None (every condition must match;
the P12 single {"col", "text"} dict still reads), "print_areas":
["A1:C9", ...] with "print_area" kept as the derived first area for
older readers (a lone P12 print_area still reads), "charts": [{"id",
"kind": "bar|line|pie", "title", "range": "A1:B6", optional "name" (P33-OFFICE: a defined
name the chart reads live; "range" stays as its last-known
cells for older readers and if the name is deleted), "multi": true
(bar/line only), "cols": [2, 4] picked series columns (P13)}]}]}.
Raw cell text starting with "=" is a formula. Charts read their range
live, so editing the numbers redraws the chart in the app, the PDF and
the Excel export. A chart without "multi" keeps the pre-P12 meaning
(labels in the first column, numbers in the last); a multi bar/line
chart compares every number column after the labels as its own series;
"cols" picks exactly which columns compare (non-contiguous allowed,
labels stay the range's first column). Pie is always single-series.
The saved filter hides rows in the grid and in print (never in data
exports); the print areas limit print/PDF, each area its own table.

Formulas are parsed by a small hand-written tokenizer + recursive-descent
parser and evaluated against the workbook — arbitrary code is never run
(no dynamic evaluation anywhere in this module). The browser grid mirrors
this engine in frontend/js/features/create/spreadsheet_core.js; a shared
test keeps the two in agreement on common cases.

Provider-free and local: CSV/XLSX import+export use the stdlib csv module
and openpyxl (already a requirement). XLSX export keeps real formulas,
formats, column widths and every sheet; CSV export writes computed
values for the first sheet (formulas cannot live in CSV).
"""
from __future__ import annotations

import contextlib
import copy
import csv
import io
import json
import math
import random
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache

from .xml_safety import parse_xml_no_entities

FORMATS = ("general", "number", "currency", "percent", "date")
MAX_SHEETS = 20
MAX_CELLS_PER_SHEET = 20_000
MAX_ROWS = 5_000
MAX_COLS = 200
MAX_FORMULA_CHARS = 1_000
MAX_RANGE_CELLS = 10_000
# P10-STRESS abuse caps: a cell's text (Excel's own limit), a computed
# string (concat-doubling chains), and a computed integer's size
# (power towers) are all bounded; past the cap the cell shows #VALUE!
# instead of hanging the export/editor or eating memory.
MAX_CELL_CHARS = 32_767
MAX_RESULT_CHARS = 100_000
MAX_INT_BITS = 4_096
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED = 50 * 1024 * 1024
DEFAULT_ROWS = 50
DEFAULT_COLS = 12
DEFAULT_COL_WIDTH = 120
CHART_KINDS = ("bar", "line", "pie")
MAX_CHARTS_PER_SHEET = 12
MAX_CHART_POINTS = 100
MAX_CHART_SERIES = 8
MAX_FILTER_CHARS = 80
MAX_FILTER_CONDITIONS = 8
MAX_PRINT_AREAS = 8
MAX_FREEZE = 50
MAX_LINK_CHARS = 2_000
MAX_NOTE_CHARS = 2_000
# P24-OFFICE layout/rule caps: an imported file can declare a merge
# or rule per cell, so each list is bounded like charts are; extras
# past the cap drop (the data itself always imports).
MAX_DEFINED_NAMES = 500
MAX_TABLES = 100
MAX_MERGES_PER_SHEET = 200
MAX_VALIDATIONS_PER_SHEET = 100
MAX_CONDITIONAL_PER_SHEET = 100
MAX_RULE_VALUES = 100
MAX_RULE_VALUE_CHARS = 500
RULE_OPERATORS = ("equal", "not_equal", "greater_than",
                  "greater_than_or_equal", "less_than",
                  "less_than_or_equal", "between", "not_between")
VALIDATION_KINDS = ("list", "whole", "decimal", "date", "time",
                    "text_length", "custom")
CONDITIONAL_KINDS = ("cell_is", "text", "formula", "duplicate",
                     "unique", "colour_scale", "data_bar",
                     "icon_set", "top10", "average")
# P25-OFFICE: a rule bound ("cfvo" in Excel's spelling) — the
# lowest/highest value, a number, a percent of the span, a
# percentile, or a formula.
CFVO_TYPES = ("min", "max", "num", "percent", "percentile",
              "formula")
TEXT_OPERATORS = ("contains", "not_contains", "begins_with",
                  "ends_with")
# P11-STRESS: rectangle exports (CSV/HTML/PDF/Word/text) write every
# cell in the used rectangle, so one filled cell in the far corner
# (GR5000) would amplify a tiny workbook into a million-cell file.
# Past this many rectangle cells the export refuses honestly; XLSX
# stays sparse-native and is not capped by this.
MAX_EXPORT_GRID_CELLS = 250_000
_XML_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def xml_safe(text: object) -> str:
    """Text with XML-illegal control characters removed (Word/Excel/
    PowerPoint reject whole files over one NUL byte; the characters
    are invisible in the editor, so dropping them loses nothing)."""
    return _XML_ILLEGAL_RE.sub("", str(text))

_REF_RE = re.compile(r"^(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7})$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# P51B9-B: an Indian sheet writes 15/08/2026 / 15-08-2026
# (day first, this user's locale — Analyze already reads them
# day-first), but YEAR/DATEVALUE over such a cell was #VALUE!
# while the ISO twin worked. Only real calendar dates count;
# a value that cannot be day-first is never guessed.
_INDIAN_DATE_RE = re.compile(
    r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$")
# P51B10-B: month-name dates — "15-Aug-2026" / "15 Aug 2026" /
# "Aug 15, 2026" / "15 अगस्त 2026" — were #VALUE! in YEAR/
# DATEVALUE while Analyze and documents already read the Hindi
# form and Excel reads the English ones. The month is named,
# so there is nothing to guess; impossible dates still refuse.
_MONTH_NAME_NUMBERS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3,
    "march": 3, "apr": 4, "april": 4, "may": 5, "jun": 6,
    "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12,
    "december": 12,
    "जनवरी": 1, "फ़रवरी": 2, "फरवरी": 2, "मार्च": 3,
    "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8,
    "सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10, "अक्तूबर": 10,
    "नवंबर": 11, "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12,
    # P51B13-B: Hinglish month spellings ("15 janvari 2026")
    # were #VALUE! in YEAR/DATEVALUE while the Devanagari and
    # English twins worked.
    "janvari": 1, "farvari": 2, "maarch": 3, "aprail": 4,
    "mai": 5, "julai": 7, "agast": 8, "sitambar": 9,
    "sitamber": 9, "aktubar": 10, "navambar": 11,
    "disambar": 12}
# P51B11-B: ordinal/comma forms ("15th Aug 2026",
# "Aug 15th, 2026", "15 August, 2026", "15 अगस्त, 2026")
# were #VALUE! in YEAR/DATEVALUE.
_MONTH_NAME_DATE_RE = re.compile(
    # P51B17-B: "15/Aug/2026" / "15/agast/2026" were
    # #VALUE! in YEAR/DATEVALUE while the dash twins worked.
    r"^(?:(\d{1,2})(?:st|nd|rd|th)?[\s\-/]([^\s\-/,]+),?[\s\-/](\d{4})"
    # P51B18-B: month-first dash ("Aug-15-2026") likewise.
    r"|([^\s\-/]+)[\s/\-]+(\d{1,2})(?:st|nd|rd|th)?,?[\s/\-]+(\d{4}))$",
    re.IGNORECASE)


def _indian_date(text: str) -> date | None:
    folded = text.strip().translate(
        {0x0966 + i: str(i) for i in range(10)})
    # P51B18-B: ISO dot order ("2026.08.15") was #VALUE!
    # while "2026-08-15"/"2026/08/15" worked.
    iso_dot = re.match(r"^(\d{4})\.(\d{1,2})\.(\d{1,2})$", folded)
    if iso_dot:
        try:
            return date(int(iso_dot.group(1)),
                        int(iso_dot.group(2)),
                        int(iso_dot.group(3)))
        except ValueError:
            return None
    match = _INDIAN_DATE_RE.match(folded)
    if match:
        try:
            return date(int(match.group(3)), int(match.group(2)),
                        int(match.group(1)))
        except ValueError:
            return None
    named = _MONTH_NAME_DATE_RE.match(folded)
    if named:
        if named.group(1):
            day, month_word, year = (named.group(1),
                                     named.group(2),
                                     named.group(3))
        else:
            month_word, day, year = (named.group(4),
                                     named.group(5),
                                     named.group(6))
        month = _MONTH_NAME_NUMBERS.get(month_word.lower())
        if month:
            try:
                return date(int(year), month, int(day))
            except ValueError:
                return None
    # P51B16-B: the day said in words ("pandrah agast 2026",
    # "पंद्रह अगस्त 2026", "fifteen August 2026") was
    # #VALUE! in YEAR/DATEVALUE while the digit twins
    # worked. The word-number reader is Analyze's, so both
    # surfaces agree; impossible word-days still refuse.
    # Both shapes are tried: "August fifteen 2026" also
    # matches the day-first shape with the month as the
    # would-be day word, which then fails to read.
    from .data_analysis import _word_number  # noqa: PLC0415

    word_day = None
    for shape in (r"(.+?)[\s\-]+([^\s\-,]+),?[\s\-]+(\d{4})",
                  r"([^\s\-]+)\s+(.+?),?\s+(\d{4})"):
        candidate = re.fullmatch(shape, folded, re.IGNORECASE)
        if candidate:
            if shape.startswith("(.+?)"):
                parts = (candidate.group(1), candidate.group(2),
                         candidate.group(3))
            else:
                parts = (candidate.group(2), candidate.group(1),
                         candidate.group(3))
            if _word_number(parts[0].strip()) is not None:
                word_day = parts
                break
    if word_day:
        day_text, month_word, year = word_day
        month = _MONTH_NAME_NUMBERS.get(
            month_word.lower().rstrip("."))
        if month:
            day_value = _word_number(day_text.strip())
            if day_value is not None and 1 <= day_value <= 31:
                try:
                    return date(int(year), month, int(day_value))
                except ValueError:
                    return None
    return None
_DATETIME_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}(?::\d{2})?)$")


def _datetime_text(value: datetime) -> str:
    """A date-time cell as Sangam text; midnight stays a plain date."""
    if value.time() == datetime.min.time():
        return value.date().isoformat()
    stamp = value.strftime("%Y-%m-%d %H:%M")
    if value.second or value.microsecond:
        stamp += value.strftime(":%S")
    return stamp


def _parse_datetime_text(text: str) -> datetime | None:
    match = _DATETIME_RE.match(text.strip())
    if not match:
        return None
    try:
        return datetime.fromisoformat(
            f"{match.group(1)}T{match.group(2)}")
    except ValueError:
        return None
_NUM_RE = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


class SpreadsheetError(ValueError):
    """Caller-actionable spreadsheet failure (routes map to 422)."""


class _CellError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class _Missing:
    """An omitted argument, ``SUM(1,,3)`` (P38-OFFICE).

    Excel passes a missing argument through as a value
    that reads 0 as a number, FALSE as a boolean and ""
    as text, and aggregates count it (AVERAGE(1,,3) is
    4/3, verified in LibreOffice 24.2.7.2). A cell whose
    formula returns it shows 0. It is not an empty cell
    (those aggregates skip) and not an omitted LAMBDA
    parameter (ISOMITTED's _OMITTED, which errors)."""


_MISSING = _Missing()


# --------------------------------------------------------------------- refs
def col_to_letters(col: int) -> str:
    out = ""
    while col > 0:
        col, rem = divmod(col - 1, 26)
        out = chr(65 + rem) + out
    return out


def letters_to_col(letters: str) -> int:
    n = 0
    for ch in letters.upper():
        n = n * 26 + (ord(ch) - 64)
    return n


def parse_ref(ref: str) -> tuple[int, int]:
    """'B3' -> (row, col), both 1-based."""
    # P51B122-F: a wrong-type cell name crashed raw
    # (AttributeError); it is the same plain refusal, no echo.
    m = _REF_RE.match(ref.strip()) if isinstance(ref, str) else None
    if not m:
        raise SpreadsheetError(
            "That cell name could not be read. "
            "Use a cell name like B3.")
    return int(m.group(4)), letters_to_col(m.group(2))


def make_ref(row: int, col: int) -> str:
    return f"{col_to_letters(col)}{row}"


# -------------------------------------------------------------------- model
def _empty_sheet(name: str = "Sheet1") -> dict:
    return {"name": name, "cells": {}, "col_widths": {},
            "rows": DEFAULT_ROWS, "cols": DEFAULT_COLS,
            "freeze_rows": 0, "freeze_cols": 0, "charts": [],
            "filter": None, "print_areas": [], "print_area": None}


_SAFE_LINK_RE = re.compile(r"^(https?://|mailto:)[^\s\"<>]+$",
                           re.IGNORECASE)


def _clean_link(raw: object) -> str | None:
    """A cell link Sangam will carry: web/mail only, bounded.

    A script or file link from an imported file is dropped, never
    stored — the cell text itself always survives (P23-OFFICE)."""
    text = raw.strip() if isinstance(raw, str) else ""
    if len(text) > MAX_LINK_CHARS or not _SAFE_LINK_RE.match(text):
        return None
    return text


def _clean_note(raw: object) -> str | None:
    text = raw.strip() if isinstance(raw, str) else ""
    return text[:MAX_NOTE_CHARS] or None


def _clean_range(text: object) -> str | None:
    """'b6:a1' -> 'A1:B6'; None when not a range inside the sheet."""
    start, sep, end = str(text or "").strip().partition(":")
    try:
        r1, c1 = parse_ref(start)
        r2, c2 = parse_ref(end) if sep else (r1, c1)
    except SpreadsheetError:
        return None
    if not (min(r1, r2) >= 1 and max(r1, r2) <= MAX_ROWS
            and min(c1, c2) >= 1 and max(c1, c2) <= MAX_COLS):
        return None
    return (f"{make_ref(min(r1, r2), min(c1, c2))}:"
            f"{make_ref(max(r1, r2), max(c1, c2))}")


def _parse_list_source(text: object) -> tuple[str | None, str | None]:
    """A choice-list source -> (sheet name or None, cleaned range).

    Accepts every spelling files carry: ``D1:D3`` (this sheet),
    ``Lists!$A$1:$A$3``, ``'My Lists'!A1:A3`` and the mangled
    ``My Lists!$A$1:My Lists!$A$3`` older ODS exports produced
    (P28-OFFICE). The range is None when it cannot be read."""
    rest = str(text or "").strip()
    sheet: str | None = None
    quoted = re.match(r"^'((?:[^']|'')+)'!(.*)$", rest, re.DOTALL)
    if quoted:
        sheet = quoted.group(1).replace("''", "'")
        rest = quoted.group(2)
    elif "!" in rest:
        sheet, rest = rest.split("!", 1)
        sheet = sheet.strip() or None
    start, sep, end = rest.partition(":")
    if sep and "!" in end:  # second end repeats the sheet name
        end = end.rsplit("!", 1)[-1]
    cleaned = _clean_range(
        (start + (f":{end}" if sep else "")).replace("$", ""))
    return sheet, cleaned


def _quote_sheet_name(name: str) -> str:
    """A sheet name as Excel spells it in a reference."""
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) \
            and not _REF_RE.match(name):
        return name
    return "'" + name.replace("'", "''") + "'"


def _canonical_list_source(text: object) -> str | None:
    """The stored spelling of a choice-list source, or None when
    unreadable. Same-sheet sources stay plain (``D1:D3``);
    cross-sheet sources are absolute (``'My Lists'!$A$1:$A$4``),
    exactly as Excel writes them."""
    sheet, cleaned = _parse_list_source(text)
    if cleaned is None:
        return None
    if sheet is None:
        return cleaned
    start, _, end = cleaned.partition(":")
    r1, c1 = parse_ref(start)
    r2, c2 = parse_ref(end or start)
    return (f"{_quote_sheet_name(sheet)}!"
            f"${col_to_letters(c1)}${r1}:${col_to_letters(c2)}${r2}")


def _parse_name_source(text: object) -> tuple[str | None, str] | None:
    """A defined-name source -> (sheet or None, name), or None.

    Accepts ``Cities``, ``Lists!Cities`` and ``'My Lists'!Cities``
    (P33-OFFICE: a checking-rule list or a chart reading a named
    range, the classic Excel pattern). A cell reference is not a
    name, so ``Lists!A1`` stays a range source, never this."""
    rest = str(text or "").strip()
    sheet: str | None = None
    quoted = re.match(r"^'((?:[^']|'')+)'!(.*)$", rest, re.DOTALL)
    if quoted:
        sheet = quoted.group(1).replace("''", "'")
        rest = quoted.group(2).strip()
    elif "!" in rest:
        sheet, rest = rest.split("!", 1)
        sheet, rest = sheet.strip() or None, rest.strip()
        if sheet is None:
            return None
    name = _valid_defined_name(rest)
    return (sheet, name) if name is not None else None


def _canonical_name_source(text: object) -> str | None:
    """The stored spelling of a name source, or None."""
    parsed = _parse_name_source(text)
    if parsed is None:
        return None
    sheet, name = parsed
    return f"{_quote_sheet_name(sheet)}!{name}" if sheet else name


def _dotted_name_source(dotted: str, sheet_names: list[str],
                        entries: list[dict]) -> str | None:
    """An ODS dotted name -> the Sangam source it means (P35).

    ODS spells a sheet-local name ``Sheet.Name``, which is
    also how a workbook name containing a dot (``My.Name``)
    is written — the two read the same in the file. Against
    the workbook's own sheets and names they separate: the
    longest prefix that is a real sheet holding the rest as
    a local name wins; otherwise the whole dotted text as a
    workbook name. When both readings exist (a sheet ``My``
    with a local ``Name`` and a workbook ``My.Name``) the
    sheet-local reading is kept, as before — the file itself
    cannot tell them apart. None when neither reading names
    anything, so the caller keeps what it had.
    """
    sheets = {name.lower(): name for name in sheet_names}
    parts = dotted.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        sheet = sheets.get(".".join(parts[:cut]).lower())
        if sheet is None:
            continue
        rest = ".".join(parts[cut:])
        for entry in entries:
            if str(entry.get("sheet") or "").lower() \
                    == sheet.lower() \
                    and entry["name"].lower() == rest.lower():
                return (f"{_quote_sheet_name(sheet)}!"
                        f"{entry['name']}")
    for entry in entries:
        if not entry.get("sheet") \
                and entry["name"].lower() == dotted.lower():
            return entry["name"]
    return None


def _clean_charts(raw: object) -> list[dict]:  # noqa: PLR0912 — one branch per malformed shape
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise SpreadsheetError("A sheet in this workbook could not be read.")
    charts, seen = [], set()
    for i, item in enumerate(raw[:MAX_CHARTS_PER_SHEET]):
        if not isinstance(item, dict) or item.get("kind") not in CHART_KINDS:
            raise SpreadsheetError(
                "A chart must be a bar, line or pie chart.")
        rng = _clean_range(item.get("range"))
        if rng is None:
            raise SpreadsheetError("A chart points at cells outside the sheet.")
        cid = re.sub(r"[^A-Za-z0-9_-]", "", str(item.get("id") or ""))[:40] \
            or f"chart{i + 1}"
        while cid in seen:
            cid = f"{cid}x"
        seen.add(cid)
        chart = {"id": cid, "kind": item["kind"],
                 "title": str(item.get("title") or "")[:80],
                 "range": rng}
        # P33-OFFICE: a chart may read a defined name live; the
        # stored range stays as its last-known cells. A name
        # spelling that is not a name drops, the chart stays.
        name_source = _canonical_name_source(item.get("name"))
        if name_source:
            chart["name"] = name_source
        # A chart whose cells live on another sheet (imported
        # cross-sheet chart, or a name chart after export)
        # keeps its source sheet, so it plots those cells and
        # not the same address on its own sheet.
        source_sheet = item.get("sheet")
        if isinstance(source_sheet, str) and source_sheet.strip():
            chart["sheet"] = source_sheet.strip()[:64]
        # Multi-series is opt-in (P12) and bar/line only: a pie of
        # several columns would be a lie, so the flag is dropped.
        # "cols" (P13) picks exactly which columns compare — they need
        # not be neighbours; labels stay the range's first column.
        # Junk/duplicate/label/out-of-range picks are dropped, order
        # is kept, and picking columns implies multi when >1.
        if item["kind"] != "pie":
            start, _, end = rng.partition(":")
            label_col, last_col = parse_ref(start)[1], parse_ref(end)[1]
            picked: list[int] = []
            raw_cols = item.get("cols")
            if isinstance(raw_cols, list):
                for col in raw_cols:
                    if isinstance(col, int) and not isinstance(col, bool) \
                            and label_col < col <= last_col \
                            and col not in picked:
                        picked.append(col)
            picked = picked[:MAX_CHART_SERIES]
            if picked:
                chart["cols"] = picked
            if item.get("multi") is True or len(picked) > 1:
                chart["multi"] = True
        charts.append(chart)
    if len(raw) > MAX_CHARTS_PER_SHEET:
        raise SpreadsheetError(
            f"A sheet can hold at most {MAX_CHARTS_PER_SHEET} charts.")
    return charts


def _clean_filter(raw: object) -> list[dict] | None:
    """Saved row filter: a list of {"col", "text"} conditions, every
    one must match (P13). A P12 single dict reads as a one-item list.
    Malformed extras are dropped rather than sinking the whole
    workbook (the data matters more); one condition per column, the
    last one given wins."""
    items = raw if isinstance(raw, list) else [raw]
    by_col: dict[int, dict] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        col = item.get("col")
        text = str(item.get("text") or "").strip()
        if isinstance(col, bool) or not isinstance(col, int) \
                or not 1 <= col <= MAX_COLS or not text:
            continue
        by_col.pop(col, None)  # last wins, in last-given position
        by_col[col] = {"col": col, "text": text[:MAX_FILTER_CHARS]}
    conditions = list(by_col.values())[:MAX_FILTER_CONDITIONS]
    return conditions or None


def _clean_print_areas(raw: object) -> list[str]:
    """Print areas (P13): a list of ranges, deduped, junk dropped.
    Accepts the list, or a lone P12 "print_area" string."""
    items = raw if isinstance(raw, list) else [raw]
    areas: list[str] = []
    seen: set[str] = set()
    for item in items:
        cleaned = _clean_range(item)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            areas.append(cleaned)
            # P25-PERF: only the first MAX_PRINT_AREAS distinct areas
            # are kept, so scanning further cannot change the result
            # (20,000 distinct areas took 2.66 s CPU list-scanning).
            if len(areas) >= MAX_PRINT_AREAS:
                break
    return areas


@lru_cache(maxsize=4096)
def _range_bounds(area: str) -> tuple[int, int, int, int]:
    start, _, end = area.partition(":")
    r1, c1 = parse_ref(start)
    r2, c2 = parse_ref(end or start)
    return r1, c1, r2, c2


def _clean_merges(raw: object) -> list[str]:
    """Merged ranges (P24-OFFICE): real rectangles only, first one
    wins on overlap (Excel/ODS never overlap; a hand-edited workbook
    must not make the grid render two owners for one cell)."""
    if not isinstance(raw, list):
        return []
    merges: list[str] = []
    taken: list[tuple[int, int, int, int]] = []
    for item in raw[:MAX_MERGES_PER_SHEET * 2]:
        cleaned = _clean_range(item)
        if cleaned is None:
            continue
        r1, c1, r2, c2 = _range_bounds(cleaned)
        if r1 == r2 and c1 == c2:
            continue  # a single cell is not a merge
        if any(r1 <= tr2 and tr1 <= r2 and c1 <= tc2 and tc1 <= c2
               for tr1, tc1, tr2, tc2 in taken):
            continue
        taken.append((r1, c1, r2, c2))
        merges.append(cleaned)
        if len(merges) >= MAX_MERGES_PER_SHEET:
            break
    return sorted(merges, key=lambda area: _range_bounds(area)[:2])


def _clean_hidden(raw: object, cap: int) -> list[int]:
    """Hidden row/column numbers: sorted, deduped, inside the sheet."""
    if not isinstance(raw, list):
        return []
    found = {n for n in raw[:cap * 2]
             if isinstance(n, int) and not isinstance(n, bool)
             and 1 <= n <= cap}
    return sorted(found)


def _clean_rule_values(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(value)[:MAX_RULE_VALUE_CHARS] for value in
            raw[:MAX_RULE_VALUES]
            if value is not None and str(value) != ""]


def _clean_validations(raw: object) -> list[dict]:
    """Data-validation rules (P24-OFFICE). Malformed rules drop
    rather than sinking the workbook — the data matters more."""
    if not isinstance(raw, list):
        return []
    rules = []
    for item in raw[:MAX_VALIDATIONS_PER_SHEET]:
        if not isinstance(item, dict) \
                or item.get("kind") not in VALIDATION_KINDS:
            continue
        rng = _clean_range(item.get("range"))
        values = _clean_rule_values(item.get("values"))
        # A typed rule may carry no bounds ("any whole number");
        # list/custom rules are meaningless without values.
        if rng is None or (not values
                           and item["kind"] in ("list", "custom")):
            continue
        rule: dict = {"range": rng, "kind": item["kind"],
                      "values": values}
        if item.get("operator") in RULE_OPERATORS:
            rule["operator"] = item["operator"]
        if item.get("source") in ("range", "name") \
                and item["kind"] == "list":
            rule["source"] = item["source"]
            # One stored spelling (P28-OFFICE): quoted sheet name,
            # absolute range; a name source stores the name as
            # written (P33-OFFICE). An unreadable source keeps its
            # text rather than losing the rule.
            canonical = (_canonical_list_source(values[0])
                         if item["source"] == "range"
                         else _canonical_name_source(values[0])) \
                if values else None
            if canonical:
                rule["values"] = [canonical]
        # Warn-but-allow / just-tell styles (P28-OFFICE); absent
        # means the usual stop, as older workbooks expect.
        if item.get("error_style") in ("warning", "information"):
            rule["error_style"] = item["error_style"]
        # Explicit false is stored too (P27-OFFICE): absent means
        # "never said" (empty passes, as older workbooks expect),
        # false means the cell cannot be left empty.
        if isinstance(item.get("allow_blank"), bool):
            rule["allow_blank"] = item["allow_blank"]
        for key, cap in (("prompt_title", 100), ("prompt", 500),
                         ("error_title", 100), ("error", 500)):
            text = str(item.get(key) or "").strip()
            if text:
                rule[key] = text[:cap]
        rules.append(rule)
    return rules


def _clean_colour(raw: object) -> str | None:
    text = str(raw or "").strip().lower()
    return text if re.fullmatch(r"#[0-9a-f]{6}", text) else None


def _clean_cfvo(raw: object, colour: bool = False) -> dict | None:
    """One rule bound (P25-OFFICE): {type, value?, colour?}."""
    if not isinstance(raw, dict) or raw.get("type") not in CFVO_TYPES:
        return None
    bound: dict = {"type": raw["type"]}
    if raw["type"] in ("num", "percent", "percentile", "formula"):
        value = str(raw.get("value") or "").strip()
        if not value or len(value) > MAX_RULE_VALUE_CHARS:
            return None
        if raw["type"] != "formula" and _agg_number(value) is None:
            return None
        bound["value"] = value
    if colour:
        cleaned = _clean_colour(raw.get("colour"))
        if cleaned is None:
            return None
        bound["colour"] = cleaned
    if raw.get("gte") is False:
        bound["gte"] = False
    return bound


def _clean_conditional(raw: object) -> list[dict]:  # noqa: PLR0912,PLR0915 — one branch per rule kind
    """Conditional-formatting rules (P24/P25-OFFICE): every kind
    Sangam can evaluate live and write back. Malformed rules drop
    rather than sinking the workbook — the data matters more."""
    if not isinstance(raw, list):
        return []
    rules = []
    for item in raw[:MAX_CONDITIONAL_PER_SHEET]:
        if not isinstance(item, dict) \
                or item.get("kind") not in CONDITIONAL_KINDS:
            continue
        rng = _clean_range(item.get("range"))
        values = _clean_rule_values(item.get("values"))
        kind = item["kind"]
        if rng is None or (kind in ("cell_is", "text", "formula")
                           and not values):
            continue
        rule: dict = {"range": rng, "kind": kind, "values": values}
        if kind == "colour_scale":
            stops_in = item.get("stops")
            stops = [_clean_cfvo(stop, colour=True)
                     for stop in stops_in] \
                if isinstance(stops_in, list) else []
            if not 2 <= len(stops) <= 3 or None in stops:
                continue
            rule["stops"] = stops
        elif kind == "data_bar":
            colour = _clean_colour(item.get("colour"))
            if colour is None:
                continue
            rule["colour"] = colour
            negative = _clean_colour(item.get("negative_colour"))
            if negative:
                rule["negative_colour"] = negative
            rule["min"] = _clean_cfvo(item.get("min")) \
                or {"type": "min"}
            rule["max"] = _clean_cfvo(item.get("max")) \
                or {"type": "max"}
            if item.get("show_value") is False:
                rule["show_value"] = False
            for key in ("min_length", "max_length"):
                length = item.get(key)
                if isinstance(length, int) \
                        and not isinstance(length, bool) \
                        and 0 <= length <= 100:
                    rule[key] = length
            if item.get("axis_position") in ("middle", "automatic"):
                rule["axis_position"] = item["axis_position"]
            axis_colour = _clean_colour(item.get("axis_colour"))
            if axis_colour and axis_colour != "#000000":
                rule["axis_colour"] = axis_colour
            # A fading (gradient) bar (P29-OFFICE); absent means
            # the solid bar Sangam has always drawn.
            if item.get("gradient") is True:
                rule["gradient"] = True
        elif kind == "icon_set":
            name = str(item.get("icon_set") or "")
            thresholds_in = item.get("thresholds")
            thresholds = [_clean_cfvo(t) for t in thresholds_in] \
                if isinstance(thresholds_in, list) else []
            if not re.fullmatch(r"[A-Za-z0-9]{1,40}", name) \
                    or not 2 <= len(thresholds) <= 5 \
                    or None in thresholds:
                continue
            rule["icon_set"] = name
            rule["thresholds"] = thresholds
            if item.get("reverse") is True:
                rule["reverse"] = True
            if item.get("show_value") is False:
                rule["show_value"] = False
        elif kind == "top10":
            rank = item.get("rank")
            if not isinstance(rank, int) \
                    or isinstance(rank, bool) or rank < 1:
                continue
            rule["rank"] = min(rank, 1000)
            if item.get("percent") is True:
                rule["percent"] = True
            if item.get("bottom") is True:
                rule["bottom"] = True
        elif kind == "average":
            if not isinstance(item.get("above"), bool):
                continue
            rule["above"] = item["above"]
            if item.get("equal") is True:
                rule["equal"] = True
            std_dev = item.get("std_dev")
            if isinstance(std_dev, int) \
                    and not isinstance(std_dev, bool) \
                    and 1 <= std_dev <= 3:
                rule["std_dev"] = std_dev
        else:
            operators = TEXT_OPERATORS if kind == "text" \
                else RULE_OPERATORS
            if item.get("operator") in operators:
                rule["operator"] = item["operator"]
        # Stop-if-true (P28-OFFICE): a matching rule ends the
        # checking for that cell; lower rules never apply there.
        if item.get("stop_if_true") is True:
            rule["stop_if_true"] = True
        if kind in ("cell_is", "text", "formula", "duplicate",
                    "unique", "top10", "average"):
            for key in ("fill", "font"):
                colour = _clean_colour(item.get(key))
                if colour:
                    rule[key] = colour
            if item.get("bold") is True:
                rule["bold"] = True
            if item.get("italic") is True:
                rule["italic"] = True
        rules.append(rule)
    return rules

def merge_at(sheet: dict, row: int, col: int) -> str | None:
    """The merged range covering a cell, or None (first merge wins)."""
    for area in sheet.get("merges") or []:
        r1, c1, r2, c2 = _range_bounds(area)
        if r1 <= row <= r2 and c1 <= col <= c2:
            return area
    return None


def merge_map(sheet: dict, r1: int, c1: int, r2: int,
              c2: int) -> dict[tuple[int, int], str]:
    """(row, col) -> merged range for every covered cell in a grid.

    P25-PERF: hot callers (fill, PDF export) asked merge_at per cell,
    re-scanning up to 200 merges per query — 50,000 queries took
    25.7 s CPU. Building the clipped map once is O(grid + merges);
    first merge wins, exactly as merge_at. Callers bound the grid
    (fill <= MAX_CELLS_PER_SHEET, export <= MAX_EXPORT_GRID_CELLS).
    """
    covered: dict[tuple[int, int], str] = {}
    for area in sheet.get("merges") or []:
        mr1, mc1, mr2, mc2 = _range_bounds(area)
        for row in range(max(r1, mr1), min(r2, mr2) + 1):
            for col in range(max(c1, mc1), min(c2, mc2) + 1):
                covered.setdefault((row, col), area)
    return covered


def _clean_freeze(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, min(MAX_FREEZE, value))


def _clean_sheet_name(name: object, fallback: str) -> str:
    text = re.sub(r"[\[\]:*?/\\]", " ",
                  name if isinstance(name, str) else "").strip()[:31]
    return text or fallback


# P32-OFFICE: a defined name (TaxRate, Prices) — a letter, _ or \
# first, then letters/digits/_/. (unicode letters included, as
# Excel allows). It must not read as a cell reference (A1, R1C1),
# a boolean, a function Sangam knows, or one of Excel's built-in
# _xlnm.* names (print area/titles ride their own keys already).
# Combining marks (Devanagari vowel signs and friends) are
# part of a name but not \w in Python re, so they are
# listed by block.
_NAME_RE = re.compile(r"(?:[^\W\d_]|[\\_])(?:[\w.]|[\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0fff\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f])*\Z")
_R1C1_NAME_RE = re.compile(r"[Rr](?:\d+[Cc]\d*|[Cc]\d+)?\Z|[Cc]\Z")


def _valid_defined_name(name: object,
                        existing: bool = False) -> str | None:
    text = str(name or "").strip()
    # A name a workbook already carries with an everyday
    # function's spelling (Fact the LAMBDA, P36-OFFICE)
    # predates that function here and is kept — and wins
    # at call time. Authoring a new one is still refused.
    function_word = text.upper() in KNOWN_FUNCTIONS and not (
        existing and text.upper() in _EVERYDAY_FUNCTIONS)
    if not text or len(text) > 255 or text.endswith(".") \
            or not _NAME_RE.match(text) \
            or _REF_RE.match(text) or _R1C1_NAME_RE.match(text) \
            or text.upper() in ("TRUE", "FALSE") \
            or function_word \
            or text.lower().startswith(("_xlnm.", "_xlfn.")):
        return None
    return text


def _clean_names(raw: object, sheet_names: list[str]) -> list[dict]:
    """Defined names a workbook carries (P32-OFFICE), bounded and
    deduped per scope; a sheet-local name whose sheet is gone
    drops with its sheet, like a rule on a deleted sheet would.
    The expression is kept as written (a broken #REF! name stays
    a name and reads #REF!, as in Excel)."""
    if not isinstance(raw, list):
        return []
    canonical = {name.lower(): name for name in sheet_names}
    names, seen = [], set()
    for entry in raw[:MAX_DEFINED_NAMES * 2]:
        if len(names) >= MAX_DEFINED_NAMES \
                or not isinstance(entry, dict):
            continue
        name = _valid_defined_name(entry.get("name"),
                                   existing=True)
        ref = str(entry.get("ref") or "").strip()
        if ref.startswith("="):
            ref = ref[1:].strip()
        if name is None or not ref or len(ref) > MAX_FORMULA_CHARS:
            continue
        sheet = entry.get("sheet")
        if sheet is not None:
            sheet = canonical.get(str(sheet).strip().lower())
            if sheet is None:
                continue
        key = ((sheet or "").lower(), name.lower())
        if key in seen:
            continue
        seen.add(key)
        cleaned = {"name": name, "ref": ref}
        if sheet:
            cleaned["sheet"] = sheet
        if entry.get("hidden") is True:
            cleaned["hidden"] = True
        names.append(cleaned)
    return names



def _clean_tables(raw: object, sheets: list[dict]) -> list[dict]:
    """Excel tables (P51B104-F), bounded, deduped by name
    (workbook-scoped, case-insensitive, as in Excel). A table
    whose sheet is gone, name unwritable in a formula, or ref
    not a rectangle in the sheet drops; column names default
    to the header row (Column1.. when blank, Excel's fill)."""
    if not isinstance(raw, list):
        return []
    canonical = {sh["name"].lower(): sh for sh in sheets}
    tables, seen = [], set()
    for entry in raw[:MAX_TABLES * 2]:
        if len(tables) >= MAX_TABLES or not isinstance(entry, dict):
            continue
        name = _valid_defined_name(entry.get("name"), existing=True)
        sheet = canonical.get(str(entry.get("sheet") or "").strip().lower())
        ref = _clean_range(str(entry.get("ref") or "").replace("$", "").strip())
        if name is None or sheet is None or not ref or name.lower() in seen:
            continue
        r1, c1, r2, c2 = _range_bounds(ref)
        if r2 > MAX_ROWS or c2 > MAX_COLS:
            continue
        columns_in = entry.get("columns")
        columns = []
        for offset in range(c2 - c1 + 1):
            given = columns_in[offset] if isinstance(columns_in, list) and offset < len(columns_in) else None
            text = str(given or "").strip()[:255]
            if not text and not entry.get("no_header"):
                cell = sheet["cells"].get(make_ref(r1, c1 + offset)) or {}
                text = str(cell.get("v") or "").strip()[:255]
                if text.startswith("="):
                    text = ""
            columns.append(text or f"Column{offset + 1}")
        seen.add(name.lower())
        cleaned = {"name": name, "sheet": sheet["name"], "ref": ref, "columns": columns}
        if entry.get("totals") is True:
            cleaned["totals"] = True
        if entry.get("no_header") is True:
            cleaned["no_header"] = True
        tables.append(cleaned)
    return tables


def _table_spec_parts(spec: str) -> list[str]:
    parts, depth, start = [], 0, 0
    for i, char in enumerate(spec):
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(spec[start:i])
            start = i + 1
    parts.append(spec[start:])
    return [part.strip() for part in parts]


def _unescape_column(text: str) -> str:
    # Excel escapes [#@',: in a header with a leading quote:
    # Item '[#'] is the header "Item [#]".
    return re.sub(r"'([\[\]#@',:])", r"\1", text.strip())


def _parse_table_spec(spec: str):  # noqa: PLR0911 — one return per spec shape
    """(row_spec, column, column_end) or None. row_spec is
    all/data/headers/totals/thisrow (data default); columns
    are header names or None for every column. Excel shapes:
    [Qty], [@Qty], [@[Unit Price]], [#Totals],
    [[#Data],[Qty]], [[Qty]:[Unit Price]], [@]."""
    spec = spec.strip()
    if not spec:
        return None
    parts = _table_spec_parts(spec)
    if len(parts) > 2 or any(not part for part in parts):
        return None
    row_spec, column, column_end = None, None, None
    def column_part(part):
        nonlocal column, column_end
        match = re.fullmatch(r"\[(.*)\]\s*:\s*\[(.*)\]", part, re.DOTALL)
        if match:
            column, column_end = _unescape_column(match.group(1)), _unescape_column(match.group(2))
            return bool(column and column_end)
        match = re.fullmatch(r"\[(.*)\]", part, re.DOTALL)
        if match:
            column = _unescape_column(match.group(1))
            return bool(column)
        if "[" in part or "]" in part:
            return False
        column = _unescape_column(part)
        return bool(column)
    for part in parts:
        inner = part[1:-1].strip() if part.startswith("[") and part.endswith("]") and len(parts) == 2 else None
        lowered = " ".join((inner if inner is not None else part).lower().split())
        if lowered in ("#all", "#data", "#headers", "#totals", "#this row"):
            if row_spec is not None:
                return None
            row_spec = {"#all": "all", "#data": "data", "#headers": "headers", "#totals": "totals", "#this row": "thisrow"}[lowered]
        elif lowered == "@":
            if row_spec is not None:
                return None
            row_spec = "thisrow"
        elif part.startswith("@"):
            if row_spec is not None or len(parts) != 1:
                return None
            row_spec = "thisrow"
            rest = part[1:].strip()
            if rest and not column_part(rest if rest.startswith("[") else f"[{rest}]"):
                return None
        elif not column_part(part):
            return None
    return row_spec or "data", column, column_end


_SURROGATE_RE = re.compile(r"[\ud800-\udfff]")
_DAMAGED = ("This spreadsheet holds damaged characters "
            "and could not be read.")


def _refuse_damaged(workbook: dict) -> dict:
    """P51B122-F: a lone surrogate kept anywhere in the cleaned
    workbook (cell, note, link, sheet name, chart title, rule
    value) saved with success, then CSV/XLSX/ODS export crashed
    raw (UnicodeEncodeError). Refuse the damaged workbook plainly
    at the one gate every save/evaluate/export passes, no echo.
    Fields the cleaners already drop stay dropped, not refused."""
    stack: list = [workbook]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if _SURROGATE_RE.search(item):
                raise SpreadsheetError(_DAMAGED)
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return workbook


def _cell_text(value: object) -> str:
    """P51B122-F: a damaged cell shape (a dict/list value, a
    non-finite number from JSON NaN/Infinity) was stringified
    into the cell as a Python repr ("{'x': 1}", "inf") with
    success — and the JS grid read it differently again. Text,
    a finite number and TRUE/FALSE are the cell shapes that
    exist; anything else is refused plainly, no echo."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        try:
            return str(value)
        except ValueError:  # past Python's int-to-text digit cap
            raise SpreadsheetError(
                f"A cell in this sheet holds more than "
                f"{MAX_CELL_CHARS:,} characters.") from None
    if isinstance(value, float) and math.isfinite(value):
        return str(value)
    raise SpreadsheetError("A cell in this sheet could not be read.")


def normalize_workbook(data: object) -> dict:  # noqa: PLR0912,PLR0915 — one branch per malformed shape; validation reads top-down
    if not isinstance(data, dict) or data.get("sangam_sheet") != 1:
        raise SpreadsheetError("That workbook could not be read.")
    sheets_in = data.get("sheets")
    if not isinstance(sheets_in, list) or not sheets_in:
        raise SpreadsheetError("A spreadsheet needs at least one sheet.")
    if len(sheets_in) > MAX_SHEETS:
        raise SpreadsheetError(f"A spreadsheet can have at most {MAX_SHEETS} sheets.")
    sheets, seen = [], set()
    for i, raw in enumerate(sheets_in):
        if not isinstance(raw, dict):
            raise SpreadsheetError("A sheet in this workbook could not be read.")
        name = _clean_sheet_name(raw.get("name"), f"Sheet{i + 1}")
        base, suffix = name, i + 1
        while name.lower() in seen:
            # P13-STRESS: shorten the base so the suffix survives the
            # 31-char cap — appending to a full-length name truncated
            # back to the same name and looped forever.
            tail = f" {suffix}"
            name = _clean_sheet_name(
                f"{base[:31 - len(tail)]}{tail}", f"Sheet{i + 1}")
            suffix += 1
        seen.add(name.lower())
        cells_in = raw.get("cells") or {}
        if not isinstance(cells_in, dict) or len(cells_in) > MAX_CELLS_PER_SHEET:
            raise SpreadsheetError("This sheet has too many filled cells.")
        cells: dict[str, dict] = {}
        max_row = max_col = 0
        for ref, cell in cells_in.items():
            row, col = parse_ref(str(ref))
            if row < 1 or row > MAX_ROWS or col > MAX_COLS:
                raise SpreadsheetError(f"Cell {ref} is outside the sheet.")
            if isinstance(cell, dict):
                value, fmt = cell.get("v", ""), cell.get("fmt")
                link = _clean_link(cell.get("link"))
                note = _clean_note(cell.get("note"))
            else:
                value, fmt, link, note = cell, None, None, None
            value = _cell_text(value)
            if len(value) > MAX_FORMULA_CHARS and value.startswith("="):
                raise SpreadsheetError("A formula in this sheet is too long.")
            if len(value) > MAX_CELL_CHARS:
                raise SpreadsheetError(
                    f"A cell in this sheet holds more than "
                    f"{MAX_CELL_CHARS:,} characters.")
            if value == "" and not fmt and not link and not note:
                continue
            entry: dict = {"v": value}
            if fmt in FORMATS and fmt != "general":
                entry["fmt"] = fmt
            if link:
                entry["link"] = link
            if note:
                entry["note"] = note
            cells[make_ref(row, col)] = entry
            max_row, max_col = max(max_row, row), max(max_col, col)
        widths_in = raw.get("col_widths") or {}
        if not isinstance(widths_in, dict):
            raise SpreadsheetError("A sheet in this workbook could not be read.")
        widths = {}
        # P13-STRESS: a sheet has at most MAX_COLS columns, so scan a
        # bounded prefix of a flooded widths dict; int(inf) raises
        # OverflowError, which must degrade like other bad widths.
        for letters, px in list(widths_in.items())[:1000]:
            if re.fullmatch(r"[A-Za-z]{1,3}", str(letters)) \
                    and letters_to_col(str(letters)) <= MAX_COLS:
                with contextlib.suppress(TypeError, ValueError,
                                         OverflowError):
                    widths[str(letters).upper()] = max(48, min(480, int(px)))
        rows = raw.get("rows") if isinstance(raw.get("rows"), int) \
            and not isinstance(raw.get("rows"), bool) else DEFAULT_ROWS
        cols = raw.get("cols") if isinstance(raw.get("cols"), int) \
            and not isinstance(raw.get("cols"), bool) else DEFAULT_COLS
        # print_areas wins when present; a lone P12 print_area reads
        # as one area. print_area is re-derived as the first area so
        # older readers keep working and the two can never drift.
        print_areas = _clean_print_areas(
            raw.get("print_areas") if isinstance(raw.get("print_areas"), list)
            else raw.get("print_area"))
        # P24-OFFICE layout/rules: present only when non-empty, so a
        # workbook without them serialises exactly as before. A merge
        # reaching past the filled cells still sizes the grid.
        merges = _clean_merges(raw.get("merges"))
        for area in merges:
            _r1, _c1, r2, c2 = _range_bounds(area)
            max_row, max_col = max(max_row, r2), max(max_col, c2)
        layout = {}
        if merges:
            layout["merges"] = merges
        hidden_rows = _clean_hidden(raw.get("hidden_rows"), MAX_ROWS)
        if hidden_rows:
            layout["hidden_rows"] = hidden_rows
        hidden_cols = _clean_hidden(raw.get("hidden_cols"), MAX_COLS)
        if hidden_cols:
            layout["hidden_cols"] = hidden_cols
        validations = _clean_validations(raw.get("validations"))
        if validations:
            layout["validations"] = validations
        conditional = _clean_conditional(raw.get("conditional"))
        if conditional:
            layout["conditional"] = conditional
        sheets.append({
            "name": name, "cells": cells, "col_widths": widths,
            "rows": max(DEFAULT_ROWS, min(MAX_ROWS, rows, ), max_row),
            "cols": max(DEFAULT_COLS, min(MAX_COLS, cols), max_col),
            "freeze_rows": _clean_freeze(raw.get("freeze_rows")),
            "freeze_cols": _clean_freeze(raw.get("freeze_cols")),
            "charts": _clean_charts(raw.get("charts")),
            "filter": _clean_filter(raw.get("filter")),
            "print_areas": print_areas,
            "print_area": print_areas[0] if print_areas else None,
            **({"hidden": True} if raw.get("hidden") is True else {}),
            **layout,
        })
    active = data.get("active") if isinstance(data.get("active"), int) \
        and not isinstance(data.get("active"), bool) else 0
    # P32-OFFICE: defined names, present only when non-empty so
    # older workbooks serialise exactly as before.
    names = _clean_names(data.get("names"),
                         [sheet["name"] for sheet in sheets])
    tables = _clean_tables(data.get("tables"), sheets)
    return _refuse_damaged(
        {"sangam_sheet": 1,
         "active": max(0, min(active, len(sheets) - 1)),
         "sheets": sheets,
         **({"names": names} if names else {}),
         **({"tables": tables} if tables else {})})


def serialize_workbook(wb: dict) -> str:
    return json.dumps(normalize_workbook(wb), ensure_ascii=False,
                      separators=(",", ":"))


def is_workbook_content(content: str) -> bool:
    if not isinstance(content, str):
        return False
    text = content.lstrip()
    return text.startswith("{") and '"sangam_sheet"' in text[:200]


def parse_workbook(content: str) -> dict:
    """Workbook JSON, or legacy CSV text, or empty -> a fresh workbook."""
    if content is None:
        text = ""
    elif isinstance(content, str):
        text = content
    else:
        raise SpreadsheetError("That workbook could not be read.")
    if is_workbook_content(text):
        try:
            return normalize_workbook(json.loads(text))
        except (json.JSONDecodeError, RecursionError) as exc:
            raise SpreadsheetError("This spreadsheet file is damaged.") from exc
    if not text.strip():
        return normalize_workbook({"sangam_sheet": 1, "sheets": [_empty_sheet()]})
    return import_csv(text.encode("utf-8"), "Sheet1")


# --------------------------------------------------------------- tokenising
# P32-OFFICE: identifiers and unquoted sheet names may carry
# unicode letters (a defined name or sheet in any language), and
# a reference must not be the head of a longer name -- Q1Sales is
# a defined name, not Q1 plus junk. (TAX2024 is a cell.)
_TOKEN_RE = re.compile(r"""
    \s*(?:
      (?P<tableref>(?:[^\W\d_]|_)(?:[\w.]|[\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0fff\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f])*\[(?:'[\[\]\#@',:]|[^\[\]]|\[(?:'[\[\]\#@',:]|[^\]])*\])*\]|\[@(?:'[\[\]\#@',:]|[^\[\]]|\[(?:'[\[\]\#@',:]|[^\]])*\])*\]|\[\[\#(?:'[\[\]\#@',:]|[^\[\]]|\[(?:'[\[\]\#@',:]|[^\]])*\])*\])
    | (?P<string>"(?:[^"]|"")*")
    | (?P<sheet>'(?:[^']|'')+'!|(?:[^\W\d_]|_)(?:[\w.]|[\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0fff\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f])*!)
    | (?P<colref>\$[A-Za-z]{1,3}(?![\w.$]))
    | (?P<rowref>\$\d{1,7}(?![\w.]))
    | (?P<number>\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)
    | (?P<ref>\$?[A-Za-z]{1,3}\$?\d{1,7}(?![\w.\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0fff\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]))
    | (?P<ident>(?:[^\W\d_]|_)(?:[\w.]|[\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0fff\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f])*)
    | (?P<op><=|>=|<>|[-+*/^&%(),:<>=\#!\[\]?{};|@~])
    )""", re.VERBOSE)


def _tokenize(formula: str) -> list[tuple[str, str]]:
    tokens, pos = [], 0
    while pos < len(formula):
        if formula[pos].isspace():
            # P51B94-F: a space between two references is
            # Excel's intersection operator (SUM(A1:B2 B1:B2)
            # = 30, disjoint #NULL!, LibreOffice-verified via
            # XLSX; ODS spells it !). It was dropped, so the
            # formula read #VALUE! and XLSX export even fused
            # the refs (A1:B2B1:B2). Only ref-ending ->
            # ref-starting spaces become an operator; every
            # other space stays insignificant (SUM (A1),
            # A1 + B1), so no working formula changes.
            start = pos
            while pos < len(formula) and formula[pos].isspace():
                pos += 1
            nxt = _TOKEN_RE.match(formula, pos) \
                if pos < len(formula) else None
            prev = tokens[-1] if tokens else None
            if prev and nxt:
                nkind = nxt.lastgroup or "op"
                ntext = nxt.group(nkind)
                ends = prev[0] in ("ref", "ident", "colref",
                                   "rowref", "number",
                                   "tableref") or \
                    prev in (("op", ")"), ("op", "}"),
                             # P51B103-F: A1# A2:A3 — a spill
                             # reference ends a reference too.
                             ("op", "#"))
                starts = nkind in ("ref", "sheet", "ident",
                                   "colref", "rowref",
                                   "number", "tableref") or (
                    (nkind, ntext) == ("op", "(")
                    and prev[0] in ("ref",) or
                    (nkind, ntext) == ("op", "(")
                    and prev in (("op", ")"), ("op", "}")))
                if ends and starts:
                    tokens.append(("op", " "))
            continue
        m = _TOKEN_RE.match(formula, pos)
        if not m or m.end() == pos:
            raise _CellError("#VALUE!")
        kind = m.lastgroup or "op"
        tokens.append((kind, m.group(kind)))
        pos = m.end()
    tokens.append(("end", ""))
    return tokens


# ------------------------------------------------------------------- parser
# AST nodes are tuples: (kind, ...) — num/str/bool/ref/range/call/unary/bin.
class _Parser:
    # Deterministic nesting cap (P31 seam): relying on RecursionError
    # made the limit depend on the host stack — 900 unary minuses
    # evaluated on one machine and errored on another. Excel caps
    # nesting at 64; 128 leaves real formulas ample room.
    MAX_DEPTH = 128

    def __init__(self, tokens):
        self.tokens, self.i, self.depth = tokens, 0, 0

    def _enter(self):
        self.depth += 1
        if self.depth > self.MAX_DEPTH:
            raise _CellError("#VALUE!")

    def _leave(self):
        self.depth -= 1

    def peek(self):
        return self.tokens[self.i]

    def next(self):
        tok = self.tokens[self.i]
        self.i += 1
        return tok

    def expect(self, value):
        if self.next() != ("op", value):
            raise _CellError("#VALUE!")

    def parse(self):
        node = self.comparison()
        if self.peek()[0] != "end":
            raise _CellError("#VALUE!")
        return node

    def comparison(self):
        node = self.concat()
        while self.peek() in [("op", o) for o in ("=", "<>", "<", "<=", ">", ">=")]:
            op = self.next()[1]
            node = ("bin", op, node, self.concat())
        return node

    def concat(self):
        node = self.additive()
        while self.peek() == ("op", "&"):
            self.next()
            node = ("bin", "&", node, self.additive())
        return node

    def additive(self):
        node = self.multiplicative()
        while self.peek() in [("op", "+"), ("op", "-")]:
            op = self.next()[1]
            node = ("bin", op, node, self.multiplicative())
        return node

    def multiplicative(self):
        node = self.power()
        while self.peek() in [("op", "*"), ("op", "/")]:
            op = self.next()[1]
            node = ("bin", op, node, self.power())
        return node

    def power(self):
        # P51B85-F: ^ is left-associative in Excel/Sheets —
        # 2^3^2 is (2^3)^2 = 64, not 2^(3^2) = 512. Unary
        # still binds tighter (-2^2 = 4, 2^-2 = 0.25).
        node = self.unary()
        while self.peek() == ("op", "^"):
            self.next()
            node = ("bin", "^", node, self.unary())
        return node

    def unary(self):
        if self.peek() in [("op", "-"), ("op", "+")]:
            op = self.next()[1]
            self._enter()
            try:
                return ("unary", op, self.unary())
            finally:
                self._leave()
        if self.peek() == ("op", "@"):
            # P51B102-F implicit intersection: @A1:A3 picks
            # the cell on the formula's row (Excel's @, the
            # operator form of legacy SINGLE(); it read
            # #VALUE! everywhere before). The operand is
            # one primary plus its reference operators
            # (range/intersection/spill), never arithmetic
            # or %: @A1:A3+1 and @A1:A3% apply +1/% to the
            # picked cell, and @@ is a harmless repeat.
            self.next()
            self._enter()
            try:
                node = ("implicit", self._implicit_operand())
            finally:
                self._leave()
            while self.peek() == ("op", "%"):
                self.next()
                node = ("unary", "%", node)
            return node
        node = self._reference_operators(self.primary())
        while self.peek() == ("op", "%"):
            self.next()
            node = ("unary", "%", node)
        return node

    def _reference_operators(self, node):
        # Calling a result, LAMBDA(x,x*2)(21) (P32-OFFICE):
        # lambda values are not evaluated yet, but the formula
        # parses and reads #NAME? instead of degrading to text
        # on export.
        while self.peek() == ("op", "(") \
                and node[0] in ("call", "name"):
            self.next()
            args = self._arg_list()
            self.expect(")")
            node = ("apply", node, args)
        # P51B94-F intersection binds tightest (Excel
        # reference operators : space , before unary/%):
        # A1:B2 B1:B2, chained A B C left-associative.
        # P51B103-F: the colon operator chains off any
        # reference primary too — A1#:A3 is the rectangle
        # from the spill to A3 (it read #VALUE!), as are
        # INDEX(A1:A3,1):A3 and (A1):A3.
        while self.peek() in (("op", " "), ("op", ":"),
                              ("op", "~")):
            op = self.next()[1]
            self._enter()
            try:
                right = self.primary()
                if op == "~":
                    # P51B105-F: typing LibreOffice's union
                    # spelling SUM(A1~B2) read #VALUE!; only
                    # import canonicalised it. ~ is a
                    # reference operator here, same union
                    # node as Excel's (A1,B2); a ~ inside a
                    # string literal never reaches the parser.
                    right = self._reference_operators(right)
            finally:
                self._leave()
            if op == "~":
                parts = list(node[1]) if node[0] == "union" \
                    else [node]
                parts.extend(right[1]
                             if right[0] == "union"
                             else [right])
                node = ("union", parts)
            else:
                node = ("isect" if op == " " else "rangeof",
                        node, right)
        return node

    def _implicit_operand(self):
        if self.peek() == ("op", "@"):
            self.next()
            self._enter()
            try:
                return ("implicit", self._implicit_operand())
            finally:
                self._leave()
        return self._reference_operators(self.primary())

    def _whole_kind(self, kind, value):
        """True=whole column, False=whole row, None=not one
        (P51B93-F): A:A / $A:$B / 1:1 / $1:$2 were #VALUE!
        although imported Excel/LibreOffice sheets use them
        everywhere (LO-verified SUM(A:A)=3, SUM(1:1) row)."""
        if self.i >= len(self.tokens) \
                or self.peek() != ("op", ":"):
            return None
        if kind == "colref" or (kind == "ident"
                and re.fullmatch(r"[A-Za-z]{1,3}", value)):
            return True
        if kind == "rowref" or (kind == "number"
                and value.isdigit()):
            return False
        return None

    def _whole_range(self, sheet, first, is_col):
        self.expect(":")
        kind, value = self.next()
        if is_col:
            if kind not in ("ident", "colref") or not re.fullmatch(
                    r"\$?[A-Za-z]{1,3}", value):
                raise _CellError("#REF!")
            cols = [letters_to_col(t.strip("$"))
                    for t in (first, value)]
            if not all(1 <= c <= MAX_COLS for c in cols):
                raise _CellError("#REF!")
            return ("range", sheet, f"{col_to_letters(cols[0])}1",
                    f"{col_to_letters(cols[1])}{MAX_ROWS}")
        if kind not in ("number", "rowref") or not re.fullmatch(
                r"\$?\d+", value):
            raise _CellError("#REF!")
        rows = [int(t.strip("$")) for t in (first, value)]
        if not all(1 <= r <= MAX_ROWS for r in rows):
            raise _CellError("#REF!")
        return ("range", sheet, f"A{rows[0]}",
                f"{col_to_letters(MAX_COLS)}{rows[1]}")

    def _range3d_tail(self, first, second):
        """The rectangle after Jan:Mar! (P51B105-F): a cell
        range A1:B2, a whole column A:A / $A:$B or a whole
        row 1:1 / $1:$2. Whole-column/row 3D read #REF!
        before (LibreOffice 24.2 reads #NAME? there and
        mangles the sheet name; Excel calculates it, and
        Excel's spelling is what XLSX carries)."""
        kind, value = self.next()
        if kind == "ref":
            end = value
            if self.peek() == ("op", ":"):
                self.next()
                k2, end = self.next()
                if k2 != "ref":
                    raise _CellError("#REF!")
            return ("range3d", first, second, value, end)
        if kind in ("ident", "colref") and re.fullmatch(
                r"\$?[A-Za-z]{1,3}", value) \
                and self.peek() == ("op", ":"):
            self.next()
            k2, v2 = self.next()
            if k2 not in ("ident", "colref") or not re.fullmatch(
                    r"\$?[A-Za-z]{1,3}", v2):
                raise _CellError("#REF!")
            cols = [letters_to_col(t.strip("$"))
                    for t in (value, v2)]
            if not all(1 <= c <= MAX_COLS for c in cols):
                raise _CellError("#REF!")
            return ("range3d", first, second,
                    f"{col_to_letters(cols[0])}1",
                    f"{col_to_letters(cols[1])}{MAX_ROWS}")
        if kind in ("number", "rowref") and re.fullmatch(
                r"\$?\d+", value) \
                and self.peek() == ("op", ":"):
            self.next()
            k2, v2 = self.next()
            if k2 not in ("number", "rowref") \
                    or not re.fullmatch(r"\$?\d+", v2):
                raise _CellError("#REF!")
            rows = [int(t.strip("$")) for t in (value, v2)]
            if not all(1 <= r <= MAX_ROWS for r in rows):
                raise _CellError("#REF!")
            return ("range3d", first, second, f"A{rows[0]}",
                    f"{col_to_letters(MAX_COLS)}{rows[1]}")
        raise _CellError("#REF!")

    def primary(self):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per primary form in the grammar
        kind, value = self.next()
        if kind == "tableref":
            # P51B104-F structured reference Sales[Qty] /
            # Sales[@[Unit Price]] / unqualified [@Qty]; it
            # read #VALUE! everywhere before.
            if value.startswith("["):
                return ("table", None, value[1:-1])
            name, _, spec = value.partition("[")
            return ("table", name, spec[:-1])
        if kind in ("colref", "rowref"):
            return self._whole_range(None, value, kind == "colref")
        if kind == "number":
            if self._whole_kind(kind, value) is False:
                return self._whole_range(None, value, False)
            return ("num", float(value) if any(c in value for c in ".eE") else int(value))
        if kind == "string":
            return ("str", value[1:-1].replace('""', '"'))
        if kind == "op" and value == "(":
            self._enter()
            try:
                node = self.comparison()
                if self.peek() == ("op", ","):
                    # P51B94-F union: SUM((A1,B2)) = 21
                    # (LibreOffice-verified; ODS spells ~).
                    # A comma inside plain parens was
                    # #VALUE! before, so nothing regresses.
                    parts = [node]
                    while self.peek() == ("op", ","):
                        self.next()
                        parts.append(self.comparison())
                    node = ("union", parts)
            finally:
                self._leave()
            self.expect(")")
            return node
        if kind == "op" and value == "#":
            # An error literal (P43-OFFICE): Excel
            # writes #VALUE!/#N/A/… into formulas, and
            # ERROR.TYPE/ISERR read them. A literal
            # #REF! left by a delete is the same node;
            # anything unrecognised stays #REF!.
            text = "#"
            while self.peek()[0] in ("ident", "number",
                                     "sheet") \
                    or self.peek() in (("op", "/"),
                                       ("op", "!"),
                                       ("op", "?")):
                text += self.next()[1]
                if text.endswith(("!", "?")):
                    break
            code = text.upper()
            if code in ("#NULL!", "#DIV/0!", "#VALUE!",
                        "#REF!", "#NAME?", "#NUM!",
                        "#N/A", "#GETTING_DATA"):
                return ("error", code)
            raise _CellError("#REF!")
        if kind == "op" and value == "[":
            # An optional LAMBDA parameter, [y] (P33-OFFICE):
            # [name] followed by , or ) — an external reference
            # [Book.xlsx]Sheet!A1 is followed by a sheet instead.
            ahead = self.tokens[self.i:self.i + 3]
            if len(ahead) == 3 and ahead[0][0] == "ident" \
                    and ahead[1] == ("op", "]") \
                    and ahead[2] in (("op", ","), ("op", ")")):
                self.next()
                self.next()
                return ("optional", ahead[0][1])
            # An external-workbook reference ([Book.xlsx]Sheet!A1,
            # P31-OFFICE): Sangam never opens another file from a
            # formula, so it reads as the honest #REF!.
            while self.peek() not in (("op", "]"), ("end", "")):
                self.next()
            if self.peek() == ("op", "]"):
                self.next()
            if self.peek()[0] == "sheet":
                self.next()
            if self.peek()[0] == "ref":
                self.next()
                if self.peek() == ("op", ":"):
                    self.next()
                    if self.peek()[0] in ("sheet", "ref"):
                        self.next()
                    if self.peek()[0] == "ref":
                        self.next()
            raise _CellError("#REF!")
        if kind == "op" and value == "{":
            # P51B92-F: an array constant {1,2;3,4} — commas
            # split columns, semicolons rows, elements are
            # constants only (number/text/logical/error, a
            # signed number), as Excel/LibreOffice write them.
            # It was #VALUE! everywhere (SUM({1,2}) included).
            self._enter()
            try:
                rows = [[self._array_element()]]
                while self.peek() in (("op", ","), ("op", ";")):
                    sep = self.next()[1]
                    if sep == ";":
                        rows.append([])
                    rows[-1].append(self._array_element())
                self.expect("}")
            finally:
                self._leave()
            if len({len(row) for row in rows}) != 1:
                raise _CellError("#VALUE!")  # ragged, as LO Err:539
            return ("array", tuple(tuple(row) for row in rows))
        sheet = None
        if kind == "sheet":
            sheet = value[:-1]
            if sheet.startswith("'"):
                sheet = sheet[1:-1].replace("''", "'")
            if ":" in sheet:
                # P51B96-F 3D reference, Excel's quoted span
                # 'My Sheet:Other Sheet'!A1:B2 (sheet names
                # themselves never contain ':'). It read
                # #REF! before; LibreOffice calculates the
                # unquoted Jan:Mar!A1 form (1101 verified).
                first, _, second = sheet.partition(":")
                if not first or not second:
                    raise _CellError("#REF!")
                return self._range3d_tail(first, second)
            kind, value = self.next()
            if kind == "op" and value == "#":
                # Data!#REF! — a defined name whose cells were
                # deleted (P32-OFFICE) reads #REF!, as in Excel.
                while self.peek()[0] == "ident":
                    self.next()
                if self.peek() == ("op", "!"):
                    self.next()
                raise _CellError("#REF!")
        if sheet is None and kind == "ident":
            # P51B96-F: Jan:Mar!A1:B2 (LibreOffice-verified
            # SUM 1101/1170, COUNT 9, reversed Mar:Jan same).
            # Jan is three letters, so the whole-column
            # check below claimed it and read #REF!.
            ahead = self.tokens[self.i:self.i + 3]
            if len(ahead) == 3 and ahead[0] == ("op", ":") \
                    and ahead[1][0] == "sheet" \
                    and ahead[2][0] in ("ref", "ident",
                                        "colref", "number",
                                        "rowref"):
                self.next()
                second = self.next()[1][:-1]
                if second.startswith("'"):
                    second = second[1:-1].replace("''", "'")
                return self._range3d_tail(value, second)
        whole = self._whole_kind(kind, value)
        if whole is not None:
            return self._whole_range(sheet, value, whole)
        if kind == "ref":
            if self.peek() == ("op", "("):  # e.g. LOG10( — a function, not a ref
                return self.call(value, sheet)
            if self.peek() == ("op", ":"):
                # P51B96-F: Jan:Mar!A1 — this ref-shaped
                # token is the first sheet name (Q1:Q2!A1),
                # not a cell, when a sheet token follows.
                ahead = self.tokens[self.i:self.i + 3]
                if sheet is None and len(ahead) == 3 \
                        and ahead[0] == ("op", ":") \
                        and ahead[1][0] == "sheet" \
                        and ahead[2][0] in ("ref", "ident",
                                            "colref",
                                            "number",
                                            "rowref"):
                    self.next()
                    second = self.next()[1][:-1]
                    if second.startswith("'"):
                        second = second[1:-1].replace("''", "'")
                    return self._range3d_tail(value, second)
                self.next()
                k2, v2 = self.next()
                sheet2 = None
                if k2 == "sheet":
                    sheet2 = v2[:-1]
                    if sheet2.startswith("'"):
                        sheet2 = sheet2[1:-1].replace("''", "'")
                    k2, v2 = self.next()
                if k2 != "ref":
                    raise _CellError("#REF!")
                if sheet2 is not None and (
                        sheet is None
                        or sheet2.lower() != sheet.lower()):
                    # P51B96-F: Jan!A1:Mar!B2, the form ODS
                    # import produces ([$Jan.A1:Mar.B2],
                    # LibreOffice 1170). The second sheet
                    # was silently dropped, reading only
                    # Jan's A1:B2. Same-sheet repeats stay
                    # an ordinary range below.
                    return ("range3d", sheet, sheet2, value, v2)
                return ("range", sheet, value, v2)
            if self.peek() == ("op", "#"):
                # A spill reference (AA1#, P31-OFFICE): the whole
                # array that cell's formula produces.
                self.next()
                return ("spill", sheet, value)
            return ("ref", sheet, value)
        if kind == "ident":
            upper = value.upper()
            if upper in ("TRUE", "FALSE"):
                if self.peek() == ("op", "("):
                    # ODS spells booleans TRUE()/FALSE() (P30).
                    self.next()
                    self.expect(")")
                return ("bool", upper == "TRUE")
            if self.peek() == ("op", "("):
                return self.call(value, sheet)
            # A bare name (P32-OFFICE): a LET variable or a defined
            # name, resolved by the evaluator; an unknown name is
            # #NAME? there, where the workbook is known.
            return ("name", sheet, value)
        raise _CellError("#VALUE!")

    def _array_element(self):
        sign = 1
        while self.peek() in (("op", "-"), ("op", "+")):
            if self.next()[1] == "-":
                sign = -sign
        kind, value = self.next()
        if kind == "number":
            number = float(value) if any(
                c in value for c in ".eE") else int(value)
            return sign * number
        if sign < 0:
            raise _CellError("#VALUE!")
        if kind == "string":
            return value[1:-1].replace('""', '"')
        if kind == "ident" and value.upper() in ("TRUE", "FALSE"):
            return value.upper() == "TRUE"
        if kind == "op" and value == "#":
            text = "#"
            while self.peek()[0] in ("ident", "number", "sheet") \
                    or self.peek() in (("op", "/"), ("op", "!"),
                                       ("op", "?")):
                text += self.next()[1]
                if text.endswith(("!", "?")):
                    break
            code = text.upper()
            if code in ("#NULL!", "#DIV/0!", "#VALUE!", "#REF!",
                        "#NAME?", "#NUM!", "#N/A", "#GETTING_DATA"):
                return _CellError(code)
        raise _CellError("#VALUE!")

    def _arg_list(self):
        """Arguments after '(', up to but not consuming ')'.

        An omitted argument — ``F(1,,3)``, ``F(1,)``,
        ``F(,3)`` (P38-OFFICE) — is a ("missing",) node,
        counted in the arity like any other argument, so
        IF(TRUE,1,,) is still too many arguments. A bare
        ``F()`` stays zero arguments."""
        args = []
        self._enter()
        try:
            if self.peek() == ("op", ")"):
                return args
            while True:
                if self.peek() in (("op", ","), ("op", ")")):
                    args.append(("missing",))
                else:
                    args.append(self.comparison())
                if self.peek() != ("op", ","):
                    return args
                self.next()
        finally:
            self._leave()

    def call(self, name, sheet):
        # A sheet-qualified call (Data!LocalFn(3), P33-OFFICE)
        # reads that sheet's local defined name; an ordinary
        # function spelled that way is #NAME? in the evaluator,
        # where the workbook is known.
        self.expect("(")
        args = self._arg_list()
        self.expect(")")
        # P30-OFFICE: Excel stores newer functions with an
        # _xlfn. prefix and LibreOffice ODS with COM.MICROSOFT.;
        # both spell the same function Sangam evaluates.
        upper = name.upper()
        for prefix in ("_XLFN._XLWS.", "_XLFN.", "COM.MICROSOFT."):
            if upper.startswith(prefix):
                upper = upper[len(prefix):]
                break
        if upper == "ANCHORARRAY" and sheet is None \
                and len(args) == 1 and args[0][0] == "ref":
            # P51B103-F: Excel stores the spill operator
            # A1# in XLSX as _xlfn.ANCHORARRAY(A1); it read
            # #NAME? here, so every Excel spill reference
            # broke on import. Same node as A1#.
            return ("spill", args[0][1], args[0][2])
        return ("call", upper, args, sheet)


@lru_cache(maxsize=4096)
def _parse_formula(formula: str):
    # Cached (P32-OFFICE): spill-anchor scanning parses every
    # formula once, and evaluation then reuses the same tree.
    # Trees are never mutated. Errors are not cached.
    try:
        return _Parser(_tokenize(formula[1:])).parse()
    except RecursionError:
        raise _CellError("#VALUE!") from None  # nested past any real formula

def _name_ref_formula(ref: str) -> str:
    """A defined name's expression as a formula
    (P51B105-F): Excel stores a union name
    unparenthesised (``Jan!$A$1,Jan!$B$2``; LibreOffice
    SUM(Prices2) is 5, verified), which read #VALUE!
    here because a top-level comma is not a formula. A
    comma at depth zero outside strings/quoted sheets
    is the union operator, so parenthesise exactly that
    shape; commas inside calls/array constants are
    untouched. Export validation uses the same text, so
    the name is no longer dropped from XLSX/ODS."""
    depth, in_string, in_quote = 0, False, False
    i = 0
    while i < len(ref):
        char = ref[i]
        if in_string:
            if char == '"':
                if ref[i + 1:i + 2] == '"':
                    i += 1
                else:
                    in_string = False
        elif in_quote:
            if char == "'":
                if ref[i + 1:i + 2] == "'":
                    i += 1
                else:
                    in_quote = False
        elif char == '"':
            in_string = True
        elif char == "'":
            in_quote = True
        elif char in "({[":
            depth += 1
        elif char in ")}]":
            depth -= 1
        elif char == "," and depth == 0:
            return "=(" + ref + ")"
        i += 1
    return "=" + ref



# ---------------------------------------------------------------- evaluator
def _literal(raw: str):  # noqa: PLR0911 — one return per accepted shape
    text = raw.strip()
    if text == "":
        return None
    if _NUM_RE.match(text):
        # A leading zero marks a code, not a quantity (00123, -007,
        # 00.50): it stays text exactly as written instead of being
        # renumbered to 123 in the grid and every export. Formulas
        # still read it as a number (_to_number / aggregates), so
        # totals over such cells do not change (P23-OFFICE).
        if re.match(r"^[+-]?0\d", text):
            return raw
        if any(c in text for c in ".eE"):
            number = float(text)
            return number if math.isfinite(number) else raw
        # A digit string longer than any real quantity stays text, so
        # int conversion limits and giant-int arithmetic never bite.
        return int(text) if len(text.lstrip("+-")) <= 1_000 else raw
    if text.upper() in ("TRUE", "FALSE"):
        return text.upper() == "TRUE"
    if _DATE_RE.match(text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            return raw
    return raw


# P51B8-B: a shop sheet writes "1,00,000" / "₹1,000" / "1 lakh" /
# "10%" — Analyze reads those as numbers, but the sheet silently
# SUMmed them to 0 and "=A1*1000" over "10%" was #VALUE!. The cell
# keeps its written text in the grid (like leading-zero codes);
# formulas read the unambiguous Indian number. Percent is /100,
# as in Excel. Devanagari digits fold to ASCII first.
# P51B9-B: Hindi-script cells ("500 रुपये", "1 लाख", "रु. 500")
# were #VALUE! in formulas while the Hinglish twins counted.
_INDIAN_NUMBER_RE = re.compile(
    # P51B11-B: rupee word first ("रुपया 500") and the
    # रूपये/रूपए spelling were #VALUE!.
    # P51B12-B: roman "rupaye 500" was #VALUE! (Analyze too).
    # P51B90-B: "rupees 500" was #VALUE! (Analyze too).
    r"^(rs\.?|inr|rupees?|रु\.?|रुपये|रुपए|रुपया|रूपये|रूपए|"
    r"rupaye|rupaya|rupaiya|rupya|rupay|[$€£¥₹])?\s*"
    # P51B79-B: ".5 lakh" was #VALUE! (documents read
    # "5 lakh"); a leading-dot amount is the amount.
    r"([-+]?(?:[0-9][0-9,]*(?:\.[0-9]*)?|\.[0-9]+)"
    r"(?:[eE][-+]?[0-9]+)?)"
    # P51B14-B: "1.5 hazaar" was #VALUE! while "1.5 lakh"
    # counted (Analyze/documents likewise).
    # P51B15-B: "Rs 2 thousand" / "₹2 thousand rupees" were
    # #VALUE! (Analyze/documents truncated them) while
    # "2 thousand rupees" counted.
    # P51B16-B: "500 INR" / "1.5 lakh INR" / "500/- rupaye"
    # were #VALUE! while documents read the INR form and
    # "500/-" counted; "₹10k" / "10k rupees" were #VALUE!
    # and documents truncated "₹10k" to "₹10". k counts
    # only with a currency prefix or rupee tail; a bare
    # "10k" cell stays text.
    r"\s*(%|/-(?:\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए))?"
    # P51B76-B: arab..shankh cells were #VALUE! (Analyze too).
    r"|(?:lakh|lac|crore|arab|kharab|neel|padma|shankh|million|billion|trillion|hazaar|hazar|thousand|hundred|लाख|करोड़|अरब|खरब|नील|पद्म|शंख|हजार|हज़ार)"
    r"(?:\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए))?(?:\s*/-)?"
    r"|k(?:\s+(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए))?(?:\s*/-)?"
    # P51B10-B: bank "500 Dr" / "1,000 Cr" cells were #VALUE!
    # (Analyze reads them now); Dr is the negative balance
    # sign, Cr positive — never a crore multiplier.
    # P51B12-B: "500 rupaye" / "500 dollars" were #VALUE!.
    # P51B90-B: "500 rupees/-" / "500 rs/-" were #VALUE!.
    r"|(?:rupees?|rupaye|rupaya|rupaiya|rupya|rupay|dollars?|euros?|pounds?)"
    r"(?:\s*/-)?|(?:rs\.?|inr|रुपये|रुपए|रुपया|रूपये|रूपए|रु\.?|₹)"
    r"(?:\s*/-)?|dr\.?|cr\.?)?$",
    re.IGNORECASE)
_INDIAN_MULTIPLIERS = {"lakh": 100_000, "lac": 100_000,
                       "crore": 10_000_000, "लाख": 100_000,
                       "करोड़": 10_000_000, "arab": 10**9,
                       "अरब": 10**9, "kharab": 10**11,
                       "खरब": 10**11, "neel": 10**13,
                       "नील": 10**13, "padma": 10**15,
                       "पद्म": 10**15, "shankh": 10**17,
                       "शंख": 10**17, "million": 10**6,
                       "billion": 10**9, "trillion": 10**12,
                       "हजार": 1_000,
                       "हज़ार": 1_000, "hazaar": 1_000,
                       "hazar": 1_000, "thousand": 1_000,
                       "hundred": 100}


def _indian_number(text: str) -> float | None:
    folded = text.strip().translate(
        {0x0966 + i: str(i) for i in range(10)})
    negative = folded.startswith("(") and folded.endswith(")")
    if negative:
        folded = folded[1:-1].strip()
    sign = 1.0
    # P51B85-F: "" in "+-" is True, so an empty/"()" cell
    # crashed evaluate_workbook with IndexError (templates).
    if folded[:1] and folded[:1] in "+-":
        sign = -1.0 if folded[0] == "-" else 1.0
        folded = folded[1:].strip()
    # P51B10-B: Hindi fraction cells ("डेढ़ लाख", "पौने दो लाख",
    # "dedh lakh") were #VALUE! while "1.5 लाख" counted; the
    # fraction reader is Analyze's, so both surfaces agree.
    from .data_analysis import (  # noqa: PLC0415
        _fraction_amount, _ka_fraction_amount,
        _paise_amount, _percent_amount, _word_amount)
    # P51B13-B: invoice only/मात्र ("500 rupees only",
    # "Rupees Five Hundred Only") and percent in words
    # ("10 percent" / "das pratishat" = 0.1, as "10%" reads)
    # were #VALUE! while Analyze/documents read the amount.
    folded = re.sub(r"\s+(?:only|matra|मात्र)$", "", folded,
                    flags=re.IGNORECASE)
    fraction = _percent_amount(folded)
    if fraction is None:
        fraction = _fraction_amount(folded)
    if fraction is None:
        # P51B80-B: "1 lakh ka pauna" / "aadha of 100" cells.
        fraction = _ka_fraction_amount(folded)
    if fraction is None:
        # P51B11-B: word-number cells ("पाँच लाख",
        # "paanch lakh", "डेढ़ सौ") likewise.
        fraction = _word_amount(folded)
    if fraction is None:
        # P51B12-B: paise cells ("500 paise" = 5 rupees).
        fraction = _paise_amount(folded)
    if fraction is None:
        rupees_first = re.match(
            r"^(?:rupees?|rupaye|rupaya|rupaiya|रुपये|रुपए|रूपये)\s+(.+)$",
            folded, re.IGNORECASE)
        if rupees_first:
            fraction = _word_amount(rupees_first.group(1))
    if fraction is not None:
        value = fraction * sign
        if negative:
            value = -abs(value)
        return value if math.isfinite(value) else None
    match = _INDIAN_NUMBER_RE.match(folded)
    if match is None:
        return None
    try:
        value = float(match.group(2).replace(",", "")) * sign
    except ValueError:
        return None
    suffix = (match.group(3) or "").lower()
    if suffix == "%":
        value /= 100
    elif suffix == "k" or suffix.startswith("k "):  # not kharab
        # P51B16-B: "₹10k" / "10k rupees" is 10000; a bare
        # "10k" has no currency context and stays text.
        if not match.group(1) and suffix == "k":
            return None
        value *= 1_000
    else:
        for word, mult in _INDIAN_MULTIPLIERS.items():
            if suffix.startswith(word):
                value *= mult
                break
    if suffix in ("dr", "dr."):
        value = -abs(value)
    elif suffix in ("cr", "cr."):
        value = abs(value)
    if negative:
        value = -abs(value)
    return value if math.isfinite(value) else None


def _to_number(value):  # noqa: PLR0911 — one return per accepted shape
    if isinstance(value, _CellError):
        # An error element from a tolerant array
        # evaluation (P43-OFFICE) stays an error.
        raise value
    if value is _MISSING:
        return 0
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return value
    if value is None:
        return 0
    if isinstance(value, str) and _NUM_RE.match(value.strip()):
        text = value.strip()
        if any(c in text for c in ".eE"):
            number = float(text)
            if not math.isfinite(number):
                raise _CellError("#VALUE!")
            return number
        if len(text.lstrip("+-")) > 1_000:
            raise _CellError("#VALUE!")
        return int(text)
    if isinstance(value, str):
        indian = _indian_number(value)
        if indian is not None:
            return indian
    raise _CellError("#VALUE!")


def _agg_number(value):
    """The number an aggregate (SUM/COUNT/…) sees in a cell, or None.

    Numeric text counts — a leading-zero code is text in the grid
    (P23-OFFICE) but a total over it must not silently drop it.
    Plain words, booleans and dates never count."""
    if value is _MISSING:
        # An omitted argument counts as 0 in aggregates
        # (COUNT(1,,3) is 3), unlike an empty cell.
        return 0
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str) and _NUM_RE.match(value.strip()):
        try:
            return _to_number(value)
        except _CellError:
            return None
    if isinstance(value, str):
        # P51B8-B: Indian money/percent/lakh text counts in a
        # total instead of silently dropping to 0.
        return _indian_number(value)
    return None


def _direct_number(value, strict: bool = True):
    """P51B86-F: a value typed directly into an aggregate's
    argument list, Excel semantics — SUM(TRUE,1) is 2,
    SUM("x",1) is #VALUE!, COUNT("x",1) is 1 (COUNT is the
    non-strict caller), a direct date is its serial. The
    same values arriving through a cell/range stay ignored
    by _agg_number, as Excel ignores them there."""
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (date, datetime)):
        return _a_number(value)
    try:
        return _to_number(value)
    except _CellError:
        if strict:
            raise
        return None


def _a_number(value):  # noqa: PLR0911 — one return per accepted shape
    """The number an A-variant (AVERAGEA/MAXA/STDEVA/…)
    sees (P38-OFFICE), verified in LibreOffice 24.2.7.2:
    text — numeric text included — counts 0, TRUE 1,
    FALSE 0, a date its Excel serial, "" 0; only a truly
    empty cell is skipped (None)."""
    if value is None:
        return None
    if value is _MISSING:
        return 0
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, datetime):
        return ((value.date() - _SERIAL_EPOCH).days
                + (value.hour * 3600 + value.minute * 60
                   + value.second) / 86400)
    if isinstance(value, date):
        return (value - _SERIAL_EPOCH).days
    if isinstance(value, str):
        return 0
    return None


def _to_text(value) -> str:
    if isinstance(value, _CellError):
        raise value
    if isinstance(value, _Lambda):
        raise _CellError("#CALC!")
    if value is _OMITTED:
        raise _CellError("#VALUE!")
    if value is _MISSING or value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _to_bool(value) -> bool:
    if isinstance(value, _CellError):
        raise value
    if value is _MISSING:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str) and value.strip().upper() in ("TRUE", "FALSE"):
        return value.strip().upper() == "TRUE"
    raise _CellError("#VALUE!")


def _guard(value):
    """Bound a computed value (P10-STRESS): finite numbers, bounded
    integers, bounded strings — anything past is a #VALUE! cell."""
    if value is _MISSING:
        return value
    if isinstance(value, bool) or value is None or isinstance(value, date):
        return value
    if isinstance(value, int) and value.bit_length() > MAX_INT_BITS:
        raise _CellError("#VALUE!")
    if isinstance(value, float) and not math.isfinite(value):
        raise _CellError("#VALUE!")
    if isinstance(value, str) and len(value) > MAX_RESULT_CHARS:
        raise _CellError("#VALUE!")
    return value


# P47-OFFICE: Bessel functions of integer order.
# Series for moderate x, Hankel asymptotic expansion
# for x >= 15 with order <= x/2; both engines take
# identical steps so Python/JS parity holds. The
# values are the accurate ones — LibreOffice/Excel
# BESSELK is off by about 1e-8 relative (verified
# against the series definition). Overflow and an
# order/argument pair past the iteration cap are an
# honest #NUM!, never a hang or a faked value.
_EULER_GAMMA = 0.5772156649015329
_BESSEL_CAP = 200_000


def _bessel_series_ji(kind, x, n):
    """J_n(x) or I_n(x) by the power series, x >= 0."""
    if x == 0:
        return 1.0 if n == 0 else 0.0
    try:
        term = math.exp(n * math.log(x / 2)
                        - math.lgamma(n + 1))
    except OverflowError:
        raise _CellError("#NUM!") from None
    total = term
    quarter = (x / 2) * (x / 2)
    k = 0
    while k < _BESSEL_CAP:
        k += 1
        term *= (-quarter if kind == "J" else quarter) \
            / (k * (k + n))
        total += term
        if k > x and abs(term) <= 1e-17 * max(1.0,
                                              abs(total)):
            return total
    raise _CellError("#NUM!")


def _bessel_asymptotic(kind, x, n):
    """Hankel expansion, x >= 15 and n <= x/2."""
    # t_k = a_k / x^k with a_0 = 1 and
    # a_k = a_{k-1} (4n^2 - (2k-1)^2) / (8k); terms
    # are added only while they shrink.
    terms = [1.0]
    term = 1.0
    for k in range(1, 201):
        nxt = term * (4 * n * n - (2 * k - 1) ** 2) \
            / (8 * k * x)
        if abs(nxt) >= abs(term):
            break
        terms.append(nxt)
        term = nxt
        if abs(term) < 1e-18:
            break
    if kind == "I":
        total = sum(t if k % 2 == 0 else -t
                    for k, t in enumerate(terms))
        try:
            return math.exp(x) / math.sqrt(
                2 * math.pi * x) * total
        except OverflowError:
            raise _CellError("#NUM!") from None
    if kind == "K":
        return math.sqrt(math.pi / (2 * x)) \
            * math.exp(-x) * sum(terms)
    even = sum(t if (k // 2) % 2 == 0 else -t
               for k, t in enumerate(terms) if k % 2 == 0)
    odd = sum(t if (k // 2) % 2 == 0 else -t
              for k, t in enumerate(terms) if k % 2 == 1)
    angle = x - (n / 2 + 0.25) * math.pi
    scale = math.sqrt(2 / (math.pi * x))
    if kind == "J":
        return scale * (even * math.cos(angle)
                        - odd * math.sin(angle))
    return scale * (even * math.sin(angle)
                    + odd * math.cos(angle))


def _bessel_series_ky(kind, x, n):
    """Y_n(x) or K_n(x) by the logarithmic series, x > 0."""
    if n > 100_000:
        raise _CellError("#NUM!")
    log_half = math.log(x / 2)
    quarter = (x / 2) * (x / 2)
    first = 0.0
    if n > 0:
        # (1/pi or 1/2) (x/2)^-n sum_{k<n} (n-k-1)!/k!
        # q^k, q = +x^2/4 for Y and -x^2/4 for K,
        # normalised by (n-1)! so nothing overflows
        # before the exponential factor is applied.
        q = quarter if kind == "Y" else -quarter
        u = 1.0
        total_u = 1.0
        for k in range(1, n):
            u *= q / (k * (n - k))
            total_u += u
        try:
            magnitude = math.exp(math.lgamma(n)
                                 - n * log_half)
        except OverflowError:
            raise _CellError("#NUM!") from None
        first = magnitude * total_u / (
            math.pi if kind == "Y" else 2)
        if kind == "Y":
            first = -first
    # Psi series: sum (psi(k+1) + psi(n+k+1)) q^k /
    # (k! (n+k)!), q = -x^2/4 for Y and +x^2/4 for K,
    # normalised by 1/n! the same way.
    q = -quarter if kind == "Y" else quarter
    harmonic_k = 0.0
    harmonic_nk = sum(1.0 / i for i in range(1, n + 1))
    term = 1.0
    total = 0.0
    k = 0
    while k < _BESSEL_CAP:
        piece = (harmonic_k + harmonic_nk
                 - 2 * _EULER_GAMMA) * term
        total += piece
        k += 1
        harmonic_k += 1.0 / k
        harmonic_nk += 1.0 / (n + k)
        term *= q / (k * (n + k))
        if k > x and abs(piece) <= 1e-17 * max(
                1.0, abs(total)):
            break
    else:
        raise _CellError("#NUM!")
    try:
        factor = math.exp(n * log_half
                          - math.lgamma(n + 1))
    except OverflowError:
        raise _CellError("#NUM!") from None
    if kind == "Y":
        return first + (2 / math.pi) * log_half \
            * _bessel_series_ji("J", x, n) \
            - factor * total / math.pi
    sign = -1 if n % 2 else 1
    return first - sign * log_half \
        * _bessel_series_ji("I", x, n) \
        + sign * factor * total / 2


def _bessel(kind, x, n):
    if kind in ("J", "I"):
        ax = abs(x)
        if ax >= 15 and n <= ax / 2:
            result = _bessel_asymptotic(kind, ax, n)
        else:
            result = _bessel_series_ji(kind, ax, n)
        if x < 0 and n % 2 == 1:
            result = -result
    elif x >= 15 and n <= x / 2:
        result = _bessel_asymptotic(kind, x, n)
    else:
        result = _bessel_series_ky(kind, x, n)
    if not math.isfinite(result):
        raise _CellError("#NUM!")
    return result


# P45-OFFICE: engineering conversions. Base values are
# two's complement at a fixed width (binary 10 bits,
# octal 30, hex 40), so a full-width value with its
# top bit set is negative and a negative answer is
# always 10 characters.
_BASE_WIDTHS = {"BIN": (2, 10), "OCT": (8, 30),
                "HEX": (16, 40)}
_BASE_CONVERSIONS = {
    "BIN2DEC": ("BIN", "DEC"), "BIN2HEX": ("BIN", "HEX"),
    "BIN2OCT": ("BIN", "OCT"), "DEC2BIN": ("DEC", "BIN"),
    "DEC2HEX": ("DEC", "HEX"), "DEC2OCT": ("DEC", "OCT"),
    "HEX2BIN": ("HEX", "BIN"), "HEX2DEC": ("HEX", "DEC"),
    "HEX2OCT": ("HEX", "OCT"), "OCT2BIN": ("OCT", "BIN"),
    "OCT2DEC": ("OCT", "DEC"), "OCT2HEX": ("OCT", "HEX"),
}

# CONVERT units: name -> (group, factor to the group
# base, prefix power or None). A metric prefix scales
# by its multiplier to the power (km2 is a square
# kilometre, km3 a cubic one); None refuses prefixes.
# Factors are the exact definitions; LibreOffice
# 24.2.7.2 carries slightly stale constants for a
# few units (lbm, slug, atm, psi, BTU, eV, ly/pc
# neighbours) and wrong ones for flb (the
# foot-poundal) and MTON — Excel/exact wins, the
# deviations are recorded in the P45 record. pond
# and acre are LibreOffice spellings Excel does not
# document; they calculate here and in LibreOffice.
_CONVERT_UNITS = {
    # mass, base gram
    "g": ("mass", 1, 1), "sg": ("mass", 14593.902937206362, None),
    "lbm": ("mass", 453.59237, None),
    "u": ("mass", 1.66053906660e-24, 1),
    "ozm": ("mass", 28.349523125, None),
    "grain": ("mass", 0.06479891, None),
    "cwt": ("mass", 45359.237, None),
    "shweight": ("mass", 45359.237, None),
    "uk_cwt": ("mass", 50802.34544, None),
    "lcwt": ("mass", 50802.34544, None),
    "hweight": ("mass", 50802.34544, None),
    "stone": ("mass", 6350.29318, None),
    "ton": ("mass", 907184.74, None),
    "uk_ton": ("mass", 1016046.9088, None),
    "LTON": ("mass", 1016046.9088, None),
    "brton": ("mass", 1016046.9088, None),
    # distance, base metre
    "m": ("distance", 1, 1), "mi": ("distance", 1609.344, None),
    "Nmi": ("distance", 1852, None),
    "in": ("distance", 0.0254, None),
    "ft": ("distance", 0.3048, None),
    "yd": ("distance", 0.9144, None),
    "ang": ("distance", 1e-10, 1),
    "ell": ("distance", 1.143, None),
    "ly": ("distance", 9.460528e15, 1),
    "parsec": ("distance", 3.08567785708313e16, 1),
    "pc": ("distance", 3.08567785708313e16, 1),
    "Picapt": ("distance", 0.000352777777777778, None),
    "Pica": ("distance", 0.000352777777777778, None),
    "pica": ("distance", 0.00423333333333333, None),
    "survey_mi": ("distance", 1609.34721869444, None),
    # time, base second
    "yr": ("time", 31557600, None),
    "day": ("time", 86400, None), "d": ("time", 86400, None),
    "hr": ("time", 3600, None),
    "mn": ("time", 60, None), "min": ("time", 60, None),
    "sec": ("time", 1, 1), "s": ("time", 1, 1),
    # pressure, base pascal
    "Pa": ("pressure", 1, 1), "p": ("pressure", 1, 1),
    "atm": ("pressure", 101325, 1),
    "at": ("pressure", 101325, 1),
    "mmHg": ("pressure", 133.322387415, 1),
    "psi": ("pressure", 6894.757293168361, None),
    "Torr": ("pressure", 133.32236842105263, None),
    # force, base newton
    "N": ("force", 1, 1), "dyn": ("force", 1e-5, 1),
    "dy": ("force", 1e-5, 1),
    "lbf": ("force", 4.4482216152605, None),
    "pond": ("force", 0.00980665, 1),
    # energy, base joule
    "J": ("energy", 1, 1), "e": ("energy", 1e-7, 1),
    "c": ("energy", 4.184, 1), "cal": ("energy", 4.1868, 1),
    "eV": ("energy", 1.602176634e-19, 1),
    "ev": ("energy", 1.602176634e-19, 1),
    "HPh": ("energy", 2684519.537696173, None),
    "hh": ("energy", 2684519.537696173, None),
    "Wh": ("energy", 3600, 1), "wh": ("energy", 3600, 1),
    "flb": ("energy", 1.3558179483314003, None),
    "BTU": ("energy", 1055.05585262, None),
    "btu": ("energy", 1055.05585262, None),
    # power, base watt
    "HP": ("power", 745.6998715822702, None),
    "h": ("power", 745.6998715822702, None),
    "PS": ("power", 735.49875, None),
    "W": ("power", 1, 1), "w": ("power", 1, 1),
    # magnetism, base tesla
    "T": ("magnetism", 1, 1), "ga": ("magnetism", 0.0001, 1),
    # temperature is affine; factor is unused except
    # for a prefixed kelvin (kK verified).
    "C": ("temperature", 1, None),
    "cel": ("temperature", 1, None),
    "F": ("temperature", 1, None),
    "fah": ("temperature", 1, None),
    "K": ("temperature", 1, 1),
    "kel": ("temperature", 1, 1),
    "Rank": ("temperature", 1, None),
    "Reau": ("temperature", 1, None),
    # volume, base litre
    "tsp": ("volume", 0.00492892159375, None),
    "tspm": ("volume", 0.005, None),
    "tbs": ("volume", 0.01478676478125, None),
    "oz": ("volume", 0.0295735295625, None),
    "cup": ("volume", 0.2365882365, None),
    "pt": ("volume", 0.473176473, None),
    "us_pt": ("volume", 0.473176473, None),
    "uk_pt": ("volume", 0.56826125, None),
    "qt": ("volume", 0.946352946, None),
    "uk_qt": ("volume", 1.1365225, None),
    "gal": ("volume", 3.785411784, None),
    "uk_gal": ("volume", 4.54609, None),
    "l": ("volume", 1, 1), "L": ("volume", 1, 1),
    "lt": ("volume", 1, 1),
    "ang3": ("volume", 1e-27, 3),
    "ang^3": ("volume", 1e-27, 3),
    "barrel": ("volume", 158.987294928, None),
    "bushel": ("volume", 35.23907016688, None),
    "ft3": ("volume", 28.316846592, None),
    "ft^3": ("volume", 28.316846592, None),
    "in3": ("volume", 0.016387064, None),
    "in^3": ("volume", 0.016387064, None),
    "ly3": ("volume", 8.467322986064371e50, None),
    "ly^3": ("volume", 8.467322986064371e50, None),
    "m3": ("volume", 1000, 3), "m^3": ("volume", 1000, 3),
    "mi3": ("volume", 4168181825440.58, None),
    "mi^3": ("volume", 4168181825440.58, None),
    "yd3": ("volume", 764.554857984, None),
    "yd^3": ("volume", 764.554857984, None),
    "Nmi3": ("volume", 6352182208000, None),
    "Nmi^3": ("volume", 6352182208000, None),
    "Picapt3": ("volume", 4.3903956618655686e-08, None),
    "Picapt^3": ("volume", 4.3903956618655686e-08, None),
    "Pica3": ("volume", 4.3903956618655686e-08, None),
    "Pica^3": ("volume", 4.3903956618655686e-08, None),
    "GRT": ("volume", 2831.6846592, None),
    "regton": ("volume", 2831.6846592, None),
    "MTON": ("volume", 1132.67386368, None),
    # area, base square metre
    "uk_acre": ("area", 4046.8564224, None),
    "us_acre": ("area", 4046.87260987425, None),
    "acre": ("area", 4046.8564224, None),
    "ang2": ("area", 1e-20, 2), "ang^2": ("area", 1e-20, 2),
    "ar": ("area", 100, 1),
    "ft2": ("area", 0.09290304, None),
    "ft^2": ("area", 0.09290304, None),
    "ha": ("area", 10000, None),
    "in2": ("area", 0.00064516, None),
    "in^2": ("area", 0.00064516, None),
    "ly2": ("area", 8.9501590038784e31, None),
    "ly^2": ("area", 8.9501590038784e31, None),
    "m2": ("area", 1, 2), "m^2": ("area", 1, 2),
    "Morgen": ("area", 2500, None),
    "mi2": ("area", 2589988.110336, None),
    "mi^2": ("area", 2589988.110336, None),
    "Nmi2": ("area", 3429904, None),
    "Nmi^2": ("area", 3429904, None),
    "Picapt2": ("area", 1.2445216049382715e-07, None),
    "Picapt^2": ("area", 1.2445216049382715e-07, None),
    "Pica2": ("area", 1.2445216049382715e-07, None),
    "Pica^2": ("area", 1.2445216049382715e-07, None),
    "yd2": ("area", 0.83612736, None),
    "yd^2": ("area", 0.83612736, None),
    # information, base bit
    "bit": ("information", 1, 1),
    "byte": ("information", 8, 1),
    # speed, base metre per second
    "admkn": ("speed", 0.5144444, None),
    "kn": ("speed", 0.5144444444444445, None),
    "m/h": ("speed", 1 / 3600, 1),
    "m/hr": ("speed", 1 / 3600, 1),
    "m/s": ("speed", 1, 1), "m/sec": ("speed", 1, 1),
    "mph": ("speed", 0.44704, None),
}
_CONVERT_PREFIXES = {
    "Y": 1e24, "Z": 1e21, "E": 1e18, "P": 1e15,
    "T": 1e12, "G": 1e9, "M": 1e6, "k": 1e3, "h": 1e2,
    "da": 1e1, "e": 1e1, "d": 1e-1, "c": 1e-2,
    "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12,
    "f": 1e-15, "a": 1e-18, "z": 1e-21, "y": 1e-24,
}
_CONVERT_BINARY_PREFIXES = {
    "Yi": 2 ** 80, "Zi": 2 ** 70, "Ei": 2 ** 60,
    "Pi": 2 ** 50, "Ti": 2 ** 40, "Gi": 2 ** 30,
    "Mi": 2 ** 20, "ki": 2 ** 10,
}


def _convert_unit(text):
    """(group, factor, base name) for a CONVERT unit,
    prefixes included; unknown is #N/A (Excel;
    LibreOffice Err:502, verified). Exact spellings
    win first, so "min" is a minute, "c" a calorie
    and "h" horsepower, while "ms"/"cm"/"hm" read
    their prefixes."""
    if text in _CONVERT_UNITS:
        group, factor, _power = _CONVERT_UNITS[text]
        return group, factor, text
    for prefixes, binary in (
            (_CONVERT_BINARY_PREFIXES, True),
            (_CONVERT_PREFIXES, False)):
        for prefix in sorted(prefixes, key=len,
                             reverse=True):
            if not text.startswith(prefix):
                continue
            rest = text[len(prefix):]
            if rest not in _CONVERT_UNITS:
                continue
            group, factor, power = _CONVERT_UNITS[rest]
            if power is None:
                continue
            if binary and group != "information":
                continue
            return group, factor * prefixes[prefix] ** power, \
                rest
    raise _CellError("#N/A")


def _convert_temperature(number, from_unit, to_unit):
    """Temperature through Celsius; only the kelvin
    takes a prefix (kK, verified)."""
    _group, from_factor, from_base = from_unit
    _group, to_factor, to_base = to_unit
    if from_base in ("C", "cel"):
        celsius = number
    elif from_base in ("F", "fah"):
        celsius = (number - 32) * 5 / 9
    elif from_base in ("K", "kel"):
        celsius = number * from_factor - 273.15
    elif from_base == "Rank":
        celsius = number * 5 / 9 - 273.15
    else:  # Reau
        celsius = number * 1.25
    if to_base in ("C", "cel"):
        return celsius
    if to_base in ("F", "fah"):
        return celsius * 9 / 5 + 32
    if to_base in ("K", "kel"):
        return (celsius + 273.15) / to_factor
    if to_base == "Rank":
        return (celsius + 273.15) * 9 / 5
    return celsius / 1.25


# Complex numbers ride as text ("3+4i", "3+4j"), the
# Excel way. Parsing is strict: no spaces, suffix i
# or j only, scientific notation in either part.
_COMPLEX_NUM = r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"
_COMPLEX_RE = re.compile(
    rf"^(?P<real>[+-]?{_COMPLEX_NUM})?"
    rf"(?P<imag>[+-](?:{_COMPLEX_NUM})?[ij])?$")
_COMPLEX_IMAG_RE = re.compile(
    rf"^(?P<coeff>[+-]?(?:{_COMPLEX_NUM})?)(?P<suffix>[ij])$")


def _parse_complex(value):
    """(real, imag, suffix or None) for an IM*
    argument; anything else is #NUM! (Excel;
    LibreOffice Err:502, verified)."""
    if value is None or value is _MISSING:
        return 0.0, 0.0, None
    if isinstance(value, bool):
        return (1.0 if value else 0.0), 0.0, None
    if isinstance(value, (int, float)):
        return float(value), 0.0, None
    if not isinstance(value, str) or not value:
        raise _CellError("#NUM!")
    match = _COMPLEX_IMAG_RE.match(value)
    if match:
        coeff = match.group("coeff")
        imag = 1.0 if coeff in ("", "+") else \
            -1.0 if coeff == "-" else float(coeff)
        return 0.0, imag, match.group("suffix")
    match = _COMPLEX_RE.match(value)
    if not match or (match.group("real") is None
                     and match.group("imag") is None):
        raise _CellError("#NUM!")
    real = float(match.group("real")) \
        if match.group("real") else 0.0
    imag_text = match.group("imag")
    if not imag_text:
        return real, 0.0, None
    coeff = imag_text[:-1]
    imag = 1.0 if coeff == "+" else \
        -1.0 if coeff == "-" else float(coeff)
    return real, imag, imag_text[-1]


def _complex_number_text(value):
    """15 significant digits, plain between 1e-4 and
    1e15 and scientific outside — the COMPLEX
    spelling verified against LibreOffice. Built
    from the .14e form so the JS mirror, built from
    toExponential(14), answers character for
    character alike."""
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    mantissa, exponent = format(abs(value), ".14e") \
        .split("e")
    exponent = int(exponent)
    digits = mantissa.replace(".", "").rstrip("0") or "0"
    if -4 <= exponent < 15:
        if exponent >= len(digits) - 1:
            plain = digits + "0" * (
                exponent - len(digits) + 1)
        elif exponent >= 0:
            plain = digits[:exponent + 1] + "." \
                + digits[exponent + 1:]
        else:
            plain = "0." + "0" * (-exponent - 1) + digits
        return sign + plain
    head = digits[0] + ("." + digits[1:]
                        if len(digits) > 1 else "")
    return (f"{sign}{head}e"
            f"{'+' if exponent >= 0 else '-'}"
            f"{abs(exponent):02d}")


def _complex_text(real, imag, suffix):
    if imag == 0:
        return _complex_number_text(real)
    if real == 0:
        if imag == 1:
            return suffix
        if imag == -1:
            return "-" + suffix
        return _complex_number_text(imag) + suffix
    coeff = "" if abs(imag) == 1 else \
        _complex_number_text(abs(imag))
    return (_complex_number_text(real)
            + ("+" if imag > 0 else "-") + coeff + suffix)


def _complex_result(real, imag, suffix):
    if not (math.isfinite(real) and math.isfinite(imag)):
        raise _CellError("#NUM!")
    return _complex_text(real, imag, suffix)


def _complex_divide(a, b, c, d):
    if c == 0 and d == 0:
        raise _CellError("#NUM!")
    scale = c * c + d * d
    return (a * c + b * d) / scale, (b * c - a * d) / scale


def _sinh(value):
    try:
        return math.sinh(value)
    except OverflowError:
        return math.inf if value > 0 else -math.inf


def _cosh(value):
    try:
        return math.cosh(value)
    except OverflowError:
        return math.inf



# P30-OFFICE: daily-driver formula parity. Excel/LibreOffice
# wildcard patterns (* any run, ? one character, ~ escapes the
# next character) drive SEARCH, COUNTIF-style criteria and exact
# MATCH/VLOOKUP text lookups; criteria text may carry a comparison
# (">=100", "<>apple", "a*").
def _wildcard_regex(pattern: str) -> str:
    out, i = [], 0
    while i < len(pattern):
        char = pattern[i]
        if char == "~" and i + 1 < len(pattern) \
                and pattern[i + 1] in "*?~":
            out.append(re.escape(pattern[i + 1]))
            i += 2
        elif char == "*":
            out.append(".*")
            i += 1
        elif char == "?":
            out.append(".")
            i += 1
        else:
            out.append(re.escape(char))
            i += 1
    return "".join(out)


def _wildcard_match(pattern: str, text: str) -> bool:
    return re.fullmatch(_wildcard_regex(pattern), text,
                        re.IGNORECASE | re.DOTALL) is not None

# P37-OFFICE: the REGEX* family runs on a small Pike-VM
# engine written here (mirrored line for line in
# spreadsheet_core.js), never on Python's backtracking re:
# a user's pattern is untrusted input, and a backtracking
# engine can be hung by one cell (ReDoS). The VM simulates
# every thread at once, so a search costs O(text x program)
# with a hard step budget past which the cell reads
# #VALUE! — bounded, never a hang. Supported syntax:
# literals, ., character classes, ^ $ \b \B \A \z,
# \d \D \w \W \s \S (ASCII, as Excel's classes read on
# ordinary text), groups (capturing and (?:...)),
# alternation, greedy/lazy quantifiers * + ? {m,n},
# \n \r \t \f \v \0 \xHH \uHHHH and escaped punctuation,
# and a leading (?i) / (?s). Backreferences, lookaround,
# named/atomic/possessive groups and \p{...} are refused
# #VALUE! rather than guessed — the honest bounded subset,
# recorded in docs/planning/phase37/P37-OFFICE.md.
_REGEX_MAX_PATTERN = 1_000
_REGEX_MAX_TEXT = 32_767
_REGEX_MAX_PROGRAM = 4_000
_REGEX_MAX_REPEAT = 10_000
_REGEX_STEP_BUDGET = 3_000_000
_REGEX_WORD = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789_")


def _regex_fold(char: str) -> str:
    lowered = char.lower()
    return lowered if len(lowered) == 1 else char


class _RegexParser:
    def __init__(self, pattern: str):
        self.pattern = pattern
        self.i = 0
        self.groups = 0
        self.ignore_case = False
        self.dotall = False
        match = re.match(r"\(\?([is]+)\)", pattern)
        if match:
            self.ignore_case = "i" in match.group(1)
            self.dotall = "s" in match.group(1)
            self.i = match.end()

    def _peek(self) -> str:
        return self.pattern[self.i] \
            if self.i < len(self.pattern) else ""

    def _fail(self):
        raise _CellError("#VALUE!")

    def parse(self):
        node = self._alt()
        if self.i != len(self.pattern):
            self._fail()
        return node

    def _alt(self):
        branches = [self._concat()]
        while self._peek() == "|":
            self.i += 1
            branches.append(self._concat())
        return branches[0] if len(branches) == 1 \
            else ("alt", branches)

    def _concat(self):
        items = []
        while self.i < len(self.pattern) \
                and self._peek() not in "|)":
            items.append(self._repeat())
        if not items:
            return ("empty",)
        return items[0] if len(items) == 1 \
            else ("concat", items)

    def _repeat(self):
        atom = self._atom()
        char = self._peek()
        if not char or char not in "*+?{":
            return atom
        if char == "{":
            match = re.match(r"\{(\d+)(?:,(\d*))?\}",
                             self.pattern[self.i:])
            if not match:
                return atom  # a literal brace, as in Excel
            low = int(match.group(1))
            if match.group(2) is None:
                high = low
            elif match.group(2) == "":
                high = None
            else:
                high = int(match.group(2))
            self.i += match.end()
        else:
            self.i += 1
            low, high = {"*": (0, None), "+": (1, None),
                         "?": (0, 1)}[char]
        if atom[0] == "assert":
            self._fail()
        if low > _REGEX_MAX_REPEAT or (
                high is not None
                and (high > _REGEX_MAX_REPEAT or high < low)):
            self._fail()
        greedy = True
        if self._peek() == "?":
            greedy = False
            self.i += 1
        return ("repeat", atom, low, high, greedy)

    def _atom(self):  # noqa: PLR0911 — one return per atom shape
        char = self.pattern[self.i]
        self.i += 1
        if char == "(":
            if self._peek() == "?":
                if self.pattern[self.i:self.i + 2] != "?:":
                    self._fail()
                self.i += 2
                index = None
            else:
                self.groups += 1
                index = self.groups
            node = self._alt()
            if self._peek() != ")":
                self._fail()
            self.i += 1
            return ("group", index, node)
        if char == "[":
            return self._class()
        if char == ".":
            return ("any",)
        if char == "^":
            return ("assert", "bol")
        if char == "$":
            return ("assert", "eol")
        if char == "\\":
            return self._escape(in_class=False)
        if char in "*+?":
            self._fail()
        return ("char", char)

    def _escape(self, in_class: bool):  # noqa: PLR0911 — one return per escape
        if self.i >= len(self.pattern):
            self._fail()
        char = self.pattern[self.i]
        self.i += 1
        if char in "dDwWsS":
            kind = {"d": "digit", "w": "word",
                    "s": "space"}[char.lower()]
            return ("shorthand", kind, char.isupper())
        if not in_class and char in "bBAz":
            return ("assert", {"b": "wb", "B": "nwb",
                               "A": "bol", "z": "eol"}[char])
        simple = {"n": "\n", "r": "\r", "t": "\t",
                  "f": "\f", "v": "\v"}
        if in_class and char == "b":
            return ("char", "\b")
        if char in simple:
            return ("char", simple[char])
        if char == "0" and not self._peek().isdigit():
            return ("char", "\0")
        if char in "xu":
            width = 2 if char == "x" else 4
            digits = self.pattern[self.i:self.i + width]
            if len(digits) != width or not all(
                    c in "0123456789abcdefABCDEF"
                    for c in digits):
                self._fail()
            self.i += width
            return ("char", chr(int(digits, 16)))
        if char.isalnum():
            # Backreferences, \p{...}, \k<...> and friends:
            # refused, never guessed.
            self._fail()
        return ("char", char)

    def _class(self):  # noqa: PLR0912 — one branch per class shape
        negate = False
        if self._peek() == "^":
            negate = True
            self.i += 1
        items = []
        first = True
        while True:
            if self.i >= len(self.pattern):
                self._fail()
            if self._peek() == "]" and not first:
                self.i += 1
                break
            first = False
            if self._peek() == "\\":
                self.i += 1
                piece = self._escape(in_class=True)
            else:
                piece = ("char", self.pattern[self.i])
                self.i += 1
            if piece[0] == "shorthand":
                items.append(piece)
                continue
            low = piece[1]
            if self._peek() == "-" \
                    and self.i + 1 < len(self.pattern) \
                    and self.pattern[self.i + 1] != "]":
                self.i += 1
                if self._peek() == "\\":
                    self.i += 1
                    high_piece = self._escape(in_class=True)
                    if high_piece[0] != "char":
                        self._fail()
                    high = high_piece[1]
                else:
                    high = self.pattern[self.i]
                    self.i += 1
                if ord(high) < ord(low):
                    self._fail()
                items.append(("range", low, high))
            else:
                items.append(("range", low, low))
        if not items:
            self._fail()
        return ("class", negate, items)


def _regex_compile(pattern: str, ignore_case: bool):  # noqa: PLR0915 — parser-to-program in one pass
    """(program, groups, ignore_case, dotall) or #VALUE!."""
    if len(pattern) > _REGEX_MAX_PATTERN:
        raise _CellError("#VALUE!")
    parser = _RegexParser(pattern)
    tree = parser.parse()
    program: list[list] = []

    def emit(op, arg=None, arg2=None) -> int:
        program.append([op, arg, arg2])
        if len(program) > _REGEX_MAX_PROGRAM:
            raise _CellError("#VALUE!")
        return len(program) - 1

    def compile_node(node):  # noqa: PLR0912 — one branch per node kind
        kind = node[0]
        if kind == "empty":
            return
        if kind == "char":
            emit("char", node[1])
        elif kind == "any":
            emit("any")
        elif kind == "shorthand":
            emit("class", False, [node])
        elif kind == "class":
            emit("class", node[1], node[2])
        elif kind == "assert":
            emit("assert", node[1])
        elif kind == "group":
            if node[1] is None:
                compile_node(node[2])
            else:
                emit("save", 2 * node[1])
                compile_node(node[2])
                emit("save", 2 * node[1] + 1)
        elif kind == "concat":
            for item in node[1]:
                compile_node(item)
        elif kind == "alt":
            jumps = []
            for branch in node[1][:-1]:
                split = emit("split")
                program[split][1] = len(program)
                compile_node(branch)
                jumps.append(emit("jmp"))
                program[split][2] = len(program)
            compile_node(node[1][-1])
            for jump in jumps:
                program[jump][1] = len(program)
        elif kind == "repeat":
            _kind, inner, low, high, greedy = node
            for _ in range(low):
                compile_node(inner)
            if high is None:
                split = emit("split")
                body = len(program)
                compile_node(inner)
                emit("jmp", split)
                after = len(program)
                program[split][1] = body if greedy else after
                program[split][2] = after if greedy else body
            else:
                splits = []
                for _ in range(high - low):
                    splits.append(emit("split"))
                    program[splits[-1]][1] = len(program)
                    compile_node(inner)
                after = len(program)
                for split in splits:
                    body = program[split][1]
                    program[split][1] = body if greedy else after
                    program[split][2] = after if greedy else body

    emit("save", 0)
    compile_node(tree)
    emit("save", 1)
    emit("match")
    return (program, parser.groups,
            ignore_case or parser.ignore_case, parser.dotall)


def _regex_class_match(items, negate: bool, char: str,
                       ignore_case: bool) -> bool:
    variants = [char]
    if ignore_case:
        for variant in (char.lower(), char.upper()):
            if len(variant) == 1 and variant not in variants:
                variants.append(variant)
    matched = False
    for variant in variants:
        for item in items:
            if item[0] == "range":
                if item[1] <= variant <= item[2]:
                    matched = True
            elif item[1] == "digit":
                matched = matched or (
                    variant.isascii() and variant.isdigit()
                ) != item[2]
            elif item[1] == "word":
                matched = matched or (
                    variant in _REGEX_WORD) != item[2]
            else:
                matched = matched or (
                    variant in " \t\n\r\f\v") != item[2]
    return matched != negate


def _regex_search(compiled, text: str, start: int,  # noqa: PLR0915 — the VM loop in one place
                  budget: list):
    """Leftmost-first match at or after ``start`` as
    (begin, end, slots), or None. Pike VM: every thread
    steps together, so no pattern can backtrack-hang."""
    program, groups, ignore_case, dotall = compiled
    chars = list(text)
    total = len(chars)

    def add_thread(threads, visited, pc, pos, slots):
        stack = [(pc, slots)]
        while stack:
            budget[0] += 1
            if budget[0] > _REGEX_STEP_BUDGET:
                raise _CellError("#VALUE!")
            pc, slots = stack.pop()
            if pc in visited:
                continue
            visited.add(pc)
            op, arg, arg2 = program[pc]
            if op == "jmp":
                stack.append((arg, slots))
            elif op == "split":
                stack.append((arg2, slots))
                stack.append((arg, slots))
            elif op == "save":
                copied = list(slots)
                copied[arg] = pos
                stack.append((pc + 1, copied))
            elif op == "assert":
                before = pos > 0 and chars[pos - 1] \
                    in _REGEX_WORD
                after = pos < total and chars[pos] \
                    in _REGEX_WORD
                holds = {"bol": pos == 0,
                         "eol": pos == total,
                         "wb": before != after,
                         "nwb": before == after}[arg]
                if holds:
                    stack.append((pc + 1, slots))
            else:
                threads.append((pc, slots))

    def consumes(pc, char) -> bool:
        op, arg, arg2 = program[pc]
        if op == "char":
            if ignore_case:
                return _regex_fold(arg) == _regex_fold(char)
            return arg == char
        if op == "any":
            return dotall or char != "\n"
        if op == "class":
            return _regex_class_match(
                arg2, arg, char, ignore_case)
        return False

    threads: list = []
    visited: set = set()
    matched = None
    empty_slots = [None] * (2 * (groups + 1))
    for pos in range(start, total + 1):
        if matched is None:
            add_thread(threads, visited, 0, pos,
                       list(empty_slots))
        if not threads:
            break
        following: list = []
        following_visited: set = set()
        for pc, slots in threads:
            if program[pc][0] == "match":
                matched = slots
                break  # lower-priority threads are cut
            if pos < total and consumes(pc, chars[pos]):
                add_thread(following, following_visited,
                           pc + 1, pos + 1, slots)
        threads, visited = following, following_visited
        if not threads and matched is not None:
            break
    if matched is None:
        return None
    return matched[0], matched[1], matched


def _regex_matches(compiled, text: str) -> list:
    if len(text) > _REGEX_MAX_TEXT:
        raise _CellError("#VALUE!")
    budget = [0]
    found = []
    pos = 0
    while pos <= len(text):
        hit = _regex_search(compiled, text, pos, budget)
        if hit is None:
            break
        found.append(hit)
        if len(found) > MAX_RANGE_CELLS:
            raise _CellError("#VALUE!")
        pos = hit[1] + 1 if hit[1] == hit[0] else hit[1]
    return found


def _criteria_operand(text: str):
    """The value a criteria string compares against: a number,
    a date, a boolean, or the text itself."""
    stripped = text.strip()
    if _NUM_RE.match(stripped):
        return _to_number(stripped)
    if _DATE_RE.match(stripped):
        with contextlib.suppress(ValueError):
            return date.fromisoformat(stripped)
    if stripped.upper() in ("TRUE", "FALSE"):
        return stripped.upper() == "TRUE"
    return text


def _criteria_match(value, criteria) -> bool:  # noqa: PLR0911 — one return per criteria shape
    """One COUNTIF/SUMIF-style test, Excel semantics: a bare
    criteria is equality (wildcards for text), a leading
    comparison compares, "" / "=" mean empty, "<>" non-empty."""
    if isinstance(value, _CellError):
        # P51B88-F: an error cell in the criteria range does
        # not propagate (verified in LibreOffice: COUNTIF
        # ">0" over 5/#DIV/0!/10 is 2). It matches only its
        # own error-code criteria ("#DIV/0!" counts it, as in
        # Excel), "<>" (non-empty) and "<>operand" (an error
        # is not equal to 5 — COUNTIF "<>5" over 5/error/10
        # is 2, verified in LibreOffice; a wildcard operand
        # still cannot match an error). Ordering comparisons
        # do not count it.
        if isinstance(criteria, str):
            text = criteria
            op = "="
            for prefix in (">=", "<=", "<>", ">", "<", "="):
                if text.startswith(prefix):
                    op, text = prefix, text[len(prefix):]
                    break
            if text == "" and op in ("=", "<>"):
                return op == "<>"
            if text.upper() == value.code:
                return op == "="
            if op == "<>":
                return "*" not in text and "?" not in text
        return False
    if isinstance(criteria, str):
        text = criteria
        op = "="
        for prefix in (">=", "<=", "<>", ">", "<", "="):
            if text.startswith(prefix):
                op, text = prefix, text[len(prefix):]
                break
        if text == "" and op in ("=", "<>"):
            empty = value is None or value == ""
            return empty if op == "=" else not empty
        operand = _criteria_operand(text)
    else:
        op, operand = "=", criteria
    if value is None or value == "":
        # A blank is only "not equal to" a real operand, as in
        # Excel; it never satisfies an ordering comparison here
        # (COUNTIF(range,">0") does not count blanks).
        return op == "<>"
    if op in ("=", "<>") and isinstance(operand, str) \
            and isinstance(value, str):
        matched = _wildcard_match(operand, value)
        return matched if op == "=" else not matched
    if isinstance(operand, (int, float)) \
            and not isinstance(operand, bool):
        number = _agg_number(value)
        if number is not None:
            return _Evaluator.compare(op, number, operand)
        if op in ("=", "<>"):
            return op == "<>"
    if isinstance(operand, date) and isinstance(value, date):
        return _Evaluator.compare(op, value, operand)
    return _Evaluator.compare(op, value, operand)


def _lookup_equal(left, right, wildcards: bool = False) -> bool:
    """Exact-match lookup equality: text ignores case (and may
    carry wildcards), a number matches numeric text, dates and
    booleans match their own kind."""
    if isinstance(left, _CellError) or isinstance(right, _CellError):
        # P51B88-F: exact lookups skip error cells in the
        # lookup line (MATCH/VLOOKUP/XLOOKUP find a later
        # match, verified in LibreOffice); an error lookup
        # value itself still propagates via scalar().
        return False
    if isinstance(left, str) and isinstance(right, str):
        if wildcards:
            return _wildcard_match(left, right)
        return left.lower() == right.lower()
    left_num, right_num = _agg_number(left), _agg_number(right)
    if left_num is not None and right_num is not None:
        return left_num == right_num
    if isinstance(left, date) and isinstance(right, date):
        return left == right
    if isinstance(left, bool) and isinstance(right, bool):
        return left == right
    return False


def _round_half_away(value, digits: int):
    """Excel ROUND: halves go away from zero (2.5 -> 3), read
    through the decimal spelling so 2.675 rounds to 2.68."""
    from decimal import ROUND_HALF_UP  # noqa: PLC0415 — local

    number = _to_number(value)
    if not isinstance(number, float) or number.is_integer():
        quantum = Decimal(1).scaleb(-digits)
        return float(Decimal(number).quantize(
            quantum, rounding=ROUND_HALF_UP))
    quantum = Decimal(1).scaleb(-digits)
    try:
        return float(Decimal(repr(number)).quantize(
            quantum, rounding=ROUND_HALF_UP))
    except Exception:  # noqa: BLE001 — huge digits: fall back
        factor = 10.0 ** digits
        return math.copysign(math.floor(abs(number) * factor + 0.5),
                             number) / factor


def _add_months(day: date, months: int) -> date:
    total = (day.year * 12 + day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    if not 1 <= year <= 9999:
        raise _CellError("#NUM!")
    # Clamp to the target month's last day (31 Jan + 1 month is
    # the end of February, as EDATE/EOMONTH do).
    if month == 12:
        next_first = date(year + 1, 1, 1) if year < 9999 else None
    else:
        next_first = date(year, month + 1, 1)
    last = (next_first - timedelta(days=1)).day \
        if next_first else 31
    return date(year, month, min(day.day, last))


def _as_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _DATE_RE.match(value.strip()):
        with contextlib.suppress(ValueError):
            return date.fromisoformat(value.strip())
    if isinstance(value, str):
        parsed = _indian_date(value)
        if parsed is not None:
            return parsed
    raise _CellError("#VALUE!")


class _Array(list):
    """A flat list of cell values that remembers its shape
    (P31-OFFICE): ranges, OFFSET/INDIRECT results and the
    dynamic-array family (SORT/UNIQUE/FILTER/…) compose inside
    SUM/INDEX/TEXTJOIN with their rows and columns intact. A bare
    multi-cell array in one cell stays an honest #VALUE! — the
    grid has no visual spill yet, and AA1# reads the whole array
    where a formula asks for it."""

    __slots__ = ("rows", "cols", "const", "multi")

    def __init__(self, values, rows: int, cols: int,
                 const: bool = False, multi: bool = False):
        super().__init__(values)
        self.rows, self.cols = rows, cols
        # P51B92-F: an array constant's logicals count in
        # aggregates (SUM({1,TRUE}) is 2, LO-verified) where
        # a range's are ignored; its text is still ignored.
        self.const = const
        # P51B105-F: a union / 3D reference flattened for a
        # reference-consuming aggregate. It is not a value
        # array: bare, arithmetic and spill uses read
        # #VALUE! (LibreOffice-verified), never a spill.
        self.multi = multi

    def grid(self) -> list[list]:
        return [list(self[r * self.cols:(r + 1) * self.cols])
                for r in range(self.rows)]


class _Lambda:
    """A LAMBDA value (P33-OFFICE): parameters, body, and the
    LET/LAMBDA variables and sheet it was written in. It is
    only ever called — a cell holding one uncalled reads
    #CALC!, as in Excel. Bounded: call depth and total calls
    per evaluation are capped in the evaluator, so a recursive
    lambda cannot hang the grid or an export."""

    __slots__ = ("params", "body", "env", "sheet_idx")

    def __init__(self, params, body, env, sheet_idx):
        self.params = params  # [(lower name, optional), ...]
        self.body = body
        self.env = env
        self.sheet_idx = sheet_idx


class _Omitted:
    """An optional LAMBDA parameter the caller left out;
    ISOMITTED reads it, any other use is #VALUE!."""


_OMITTED = _Omitted()
MAX_LAMBDA_DEPTH = 64
MAX_LAMBDA_CALLS = 200_000


def _array_from_grid(grid: list[list]) -> _Array:
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    if rows * cols > MAX_RANGE_CELLS:
        raise _CellError("#VALUE!")
    return _Array([v for row in grid for v in row], rows, cols)


# P31-OFFICE TEXT(value, format): the format codes ordinary
# report sheets use — grouped/percent/currency numbers with
# sections, quoted literals, fractions, scientific, and
# date/time codes. English month/day names (language work is
# held); anything outside the subset passes through as literal
# text rather than pretending to be a code Sangam knows.
_MONTHS = ("January", "February", "March", "April", "May",
           "June", "July", "August", "September", "October",
           "November", "December")
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday",
             "Friday", "Saturday", "Sunday")
_SERIAL_EPOCH = date(1899, 12, 30)


def _format_sections(fmt: str) -> list[str]:
    sections, current, quoted = [], [], False
    for char in fmt:
        if char == '"':
            quoted = not quoted
            current.append(char)
        elif char == ";" and not quoted:
            sections.append("".join(current))
            current = []
        else:
            current.append(char)
    sections.append("".join(current))
    return sections


def _unquoted(fmt: str) -> str:
    return re.sub(r'"[^"]*"', "", fmt)


def _is_date_format(fmt: str) -> bool:
    text = _unquoted(fmt).lower()
    text = re.sub(r"\[[^\]]*\]", "", text)
    if re.search(r"am/pm|a/p", text):
        return True
    if re.search(r"[yd]", text):
        return True
    if "mmm" in text:
        return True
    # h/s only count beside a colon (a time), so a literal
    # word in a number format does not flip it to a date.
    return bool(re.search(r"[hs]\s*:|:\s*[ms]", text))


def _serial_moment(value) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    number = _to_number(value)
    if number < 0:
        raise _CellError("#VALUE!")
    try:
        return datetime(1899, 12, 30) + timedelta(days=number)
    except OverflowError:
        raise _CellError("#VALUE!") from None


def _text_date_format(value, fmt: str) -> str:  # noqa: PLR0912,PLR0915 — one branch per date/time code
    moment = _serial_moment(value)
    serial = (moment.date() - _SERIAL_EPOCH).days \
        + (moment.hour * 3600 + moment.minute * 60
           + moment.second) / 86400
    out, i = [], 0
    lower = fmt.lower()
    # An m is minutes when it follows an hour or precedes
    # seconds; otherwise it is the month (Excel's rule).
    minute_at = set()
    for match in re.finditer(
            r"h+\]?\s*:\s*(m+)|(?<![a-z])(m+)\s*:\s*s+", lower):
        group = 1 if match.group(1) else 2
        minute_at.update(range(match.start(group),
                               match.end(group)))
    ampm = "am/pm" in lower or "a/p" in lower
    while i < len(fmt):
        char = fmt[i]
        if char == '"':
            end = fmt.find('"', i + 1)
            if end < 0:
                out.append(fmt[i + 1:])
                break
            out.append(fmt[i + 1:end])
            i = end + 1
            continue
        if char == "\\" and i + 1 < len(fmt):
            out.append(fmt[i + 1])
            i += 2
            continue
        if char == "[":
            end = fmt.find("]", i)
            inside = fmt[i + 1:end].lower() if end > i else ""
            if inside in ("h", "m", "s"):
                total = {"h": serial * 24, "m": serial * 1440,
                         "s": serial * 86400}[inside]
                out.append(str(int(total)))
            i = end + 1 if end > i else i + 1
            continue
        if lower.startswith("am/pm", i):
            out.append("AM" if moment.hour < 12 else "PM")
            i += 5
            continue
        if lower.startswith("a/p", i):
            out.append("A" if moment.hour < 12 else "P")
            i += 3
            continue
        run = re.match(r"([a-z])\1*", lower[i:])
        if run and char.isalpha():
            code, count = run.group(1), len(run.group(0))
            hour = moment.hour % 12 or 12 if ampm else moment.hour
            if code == "y":
                out.append(f"{moment.year:04d}" if count >= 4
                           else f"{moment.year % 100:02d}")
            elif code == "d":
                if count >= 4:
                    out.append(_WEEKDAYS[moment.weekday()])
                elif count == 3:
                    out.append(_WEEKDAYS[moment.weekday()][:3])
                elif count == 2:
                    out.append(f"{moment.day:02d}")
                else:
                    out.append(str(moment.day))
            elif code == "m" and i not in minute_at:
                if count >= 4:
                    out.append(_MONTHS[moment.month - 1])
                elif count == 3:
                    out.append(_MONTHS[moment.month - 1][:3])
                elif count == 2:
                    out.append(f"{moment.month:02d}")
                else:
                    out.append(str(moment.month))
            elif code == "m":
                out.append(f"{moment.minute:02d}" if count >= 2
                           else str(moment.minute))
            elif code == "h":
                out.append(f"{hour:02d}" if count >= 2
                           else str(hour))
            elif code == "s":
                out.append(f"{moment.second:02d}" if count >= 2
                           else str(moment.second))
            else:
                out.append(fmt[i:i + count])
            i += count
            continue
        out.append(char)
        i += 1
    return "".join(out)


def _group_digits(int_part: str, indian: bool) -> str:
    if indian:
        return _indian_group(int_part)
    parts = []
    while len(int_part) > 3:
        parts.insert(0, int_part[-3:])
        int_part = int_part[:-3]
    parts.insert(0, int_part)
    return ",".join(parts)


def _text_number_format(value: float, fmt: str) -> str:  # noqa: PLR0912,PLR0915 — one branch per format-code family
    # Pull literals out first so code scanning never sees them:
    # quoted text, \x escapes, _x (a space), *x (fill, dropped),
    # [Red] colours (dropped), [$₹-hi-IN] currency symbols.
    literals: dict[int, str] = {}
    cleaned, i = [], 0
    while i < len(fmt):
        char = fmt[i]
        if char == '"':
            end = fmt.find('"', i + 1)
            text = fmt[i + 1:end] if end > i else fmt[i + 1:]
            literals[len(cleaned)] = text
            cleaned.append("\x00")
            i = end + 1 if end > i else len(fmt)
        elif char == "\\" and i + 1 < len(fmt):
            literals[len(cleaned)] = fmt[i + 1]
            cleaned.append("\x00")
            i += 2
        elif char in "_*" and i + 1 < len(fmt):
            literals[len(cleaned)] = " " if char == "_" else ""
            cleaned.append("\x00")
            i += 2
        elif char == "[":
            end = fmt.find("]", i)
            inside = fmt[i + 1:end] if end > i else ""
            symbol = re.match(r"\$([^-]+)-", inside)
            literals[len(cleaned)] = symbol.group(1) \
                if symbol else ""
            cleaned.append("\x00")
            i = end + 1 if end > i else len(fmt)
        else:
            cleaned.append(char)
            i += 1
    pattern = "".join(cleaned)
    number = abs(value)
    if "%" in pattern:
        number *= 100
    if "‰" in pattern:
        number *= 1000
    fraction = re.search(r"([#0?]*)\s*(\?+)/(\?+)", pattern)
    scientific = re.search(r"([#0][#0,]*)(?:\.([#0?]+))?[eE]"
                           r"([+-])(0+)", pattern)
    if fraction:
        whole = int(number)
        rest = number - whole
        max_den = 10 ** len(fraction.group(3)) - 1
        best = min(
            ((abs(rest - n / d), n, d)
             for d in range(1, max_den + 1)
             for n in {round(rest * d)}),
            default=(0, 0, 1))
        _, num, den = best
        if num == den:
            whole, num = whole + 1, 0
        if fraction.group(1):
            if num and whole == 0 and "0" not in fraction.group(1):
                body = f" {num}/{den}"
            else:
                body = f"{whole} {num}/{den}" if num \
                    else f"{whole}"
            body = body.rjust(len(fraction.group(1))
                              + len(fraction.group(2)) * 2 + 1)
        else:
            body = f"{whole * den + num}/{den}"
        start, end = fraction.span()
    elif scientific:
        decimals = len(scientific.group(2) or "")
        mantissa = number
        exponent = 0
        if mantissa:
            exponent = math.floor(math.log10(mantissa))
            mantissa /= 10 ** exponent
        rounded = _round_half_away(mantissa, decimals)
        if rounded >= 10:
            rounded /= 10
            exponent += 1
        sign = "+" if exponent >= 0 else "-"
        if scientific.group(3) == "-" and exponent >= 0:
            sign = ""
        body = (f"{rounded:.{decimals}f}E{sign}"
                f"{abs(exponent):0{len(scientific.group(4))}d}")
        start, end = scientific.span()
    else:
        core = re.search(r"[#0?][#0?,]*(?:\.[#0?]*)?", pattern)
        if not core:
            body, start, end = "", 0, 0
        else:
            text = core.group(0)
            int_part, _, frac_part = text.partition(".")
            scaling = len(int_part) - len(int_part.rstrip(","))
            # A trailing comma after the decimals scales too.
            tail = pattern[core.end():]
            scaling += len(tail) - len(tail.lstrip(","))
            number /= 1000 ** scaling
            grouping = "," in int_part.rstrip(",")
            indian = bool(re.search(r"#,##,##0|##,##0", int_part))
            min_digits = int_part.count("0")
            decimals = len(frac_part)
            rounded = _round_half_away(number, decimals)
            digits = f"{rounded:.{decimals}f}"
            whole, _, frac = digits.partition(".")
            whole = whole.rjust(min_digits, "0")
            if grouping and len(whole) > 3:
                whole = _group_digits(whole, indian)
            # # decimals drop trailing zeros; ? pads with spaces.
            while frac and frac.endswith("0") \
                    and frac_part[len(frac) - 1] == "#":
                frac = frac[:-1]
            frac = "".join(
                " " if char == "0"
                and frac_part[pos] == "?" else char
                for pos, char in enumerate(frac))
            body = whole + (f".{frac}" if frac else "")
            start, end = core.span()
            end += scaling - (len(int_part)
                              - len(int_part.rstrip(",")))
    prefix = "".join(
        literals.get(pos, char) if char == "\x00" else char
        for pos, char in enumerate(pattern[:start]))
    suffix = "".join(
        literals.get(pos, char) if char == "\x00" else char
        for pos, char in enumerate(pattern[end:], start))
    suffix = suffix.lstrip(",") if not fraction \
        and not scientific else suffix
    return _guard(prefix + body + suffix)


def _text_format(value, fmt: str) -> str:  # noqa: PLR0912,PLR0911 — one branch per section shape
    sections = _format_sections(fmt)
    if len(sections) > 4:
        raise _CellError("#VALUE!")
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str) or value is None:
        text = "" if value is None else value
        if len(sections) == 4:
            return _guard(sections[3].replace("@", text)
                          .replace('"', ""))
        return text
    if isinstance(value, (date, datetime)):
        if _is_date_format(sections[0]):
            return _guard(_text_date_format(value, sections[0]))
        moment = _serial_moment(value)
        number = (moment.date() - _SERIAL_EPOCH).days \
            + (moment.hour * 3600 + moment.minute * 60
               + moment.second) / 86400
    else:
        number = float(_to_number(value))
    if sections[0].strip().lower() == "general":
        return _to_text(number if not float(number).is_integer()
                        else int(number))
    # Condition sections ([>=100]…) pick the first match;
    # otherwise sign sections: 1 = all, 2 = pos/zero + neg,
    # 3-4 = pos + neg + zero (+ text, handled above).
    chosen, negative = None, number < 0
    for section in sections:
        condition = re.match(
            r"\s*\[(>=|<=|<>|>|<|=)(-?[\d.]+)\]", section)
        if condition:
            operand = float(condition.group(2))
            matched = {"=": number == operand,
                       "<>": number != operand,
                       ">": number > operand,
                       "<": number < operand,
                       ">=": number >= operand,
                       "<=": number <= operand}[condition.group(1)]
            if matched:
                chosen = section[condition.end():]
                negative = False
                break
    if chosen is None:
        if len(sections) == 1:
            chosen = sections[0]
        elif number > 0 or (number == 0 and len(sections) == 2):
            chosen, negative = sections[0], False
        elif number < 0:
            chosen, negative = sections[1], False
        else:
            chosen, negative = sections[2], False
    if _is_date_format(chosen):
        return _guard(_text_date_format(number, chosen))
    rendered = _text_number_format(number, chosen)
    return f"-{rendered}" if negative else rendered


class _Evaluator:
    def __init__(self, wb: dict):
        self.wb = wb
        self.by_name = {s["name"].lower(): i for i, s in enumerate(wb["sheets"])}
        self.cache: dict[tuple[int, str], object] = {}
        self.visiting: set[tuple[int, str]] = set()
        # P27-OFFICE: the cell a formula is being read for, so
        # ROW()/COLUMN() with no argument mean that cell (in a
        # highlight/checking rule, the cell being checked).
        self.current: tuple[int, int] | None = None
        # P20-PERF: range results, single-range aggregates, and
        # single-line (one column / one row) prefix aggregates.
        # Without these, total work is formula-cells x range-size:
        # 1,000 cells of =SUM(A1:A5000) cost 15.2 s CPU and a
        # running-total column =SUM(A1:A{r}) is the same quadratic,
        # both well inside the sheet caps. All three caches live on
        # the evaluator (one evaluate_workbook call), so no value
        # can outlive the workbook it was computed from. Cached
        # range lists are never mutated by callers (flat/scalar/
        # aggregates only read them).
        self._range_cache: dict[tuple, list] = {}
        self._agg_cache: dict[tuple, object] = {}
        self._prefix_cache: dict[tuple, dict] = {}
        # P32-OFFICE defined names: (scope sheet index or None,
        # lower name) -> entry. Cleaned here too, so a workbook
        # handed straight to a rule check resolves the same names
        # normalize_workbook would keep.
        self._names: dict[tuple, dict] = {}
        for entry in _clean_names(
                wb.get("names"),
                [s["name"] for s in wb["sheets"]]):
            scope = self.by_name[entry["sheet"].lower()] \
                if entry.get("sheet") else None
            self._names[(scope, entry["name"].lower())] = entry
        self._visiting_names: set[tuple] = set()
        # P51B104-F Excel tables by lower name.
        self._tables = {t["name"].lower(): t for t in _clean_tables(
            wb.get("tables"), wb["sheets"])}
        # LET variables (P32-OFFICE): a stack of lower-name ->
        # value frames; inner frames shadow outer ones and any
        # defined name of the same spelling.
        self._let_env: list[dict] = []
        # LAMBDA bounds (P33-OFFICE): recursion depth and total
        # calls in this evaluation, so Fact(10000) or a
        # self-calling lambda ends as #CALC!, never a hang.
        self._lambda_depth = 0
        self._lambda_calls = 0
        # P32-OFFICE visual spill: per sheet, the overlay values
        # a successful spill writes into empty cells, which
        # anchor each came from, and each anchor's outcome
        # ("done" with its array, or "blocked"). Built lazily at
        # the outermost entry (visiting empty) so circular
        # detection is never poisoned by a half-built map.
        self._spill_overlay: list[dict] = [
            {} for _ in wb["sheets"]]
        self._spill_anchor_of: list[dict] = [
            {} for _ in wb["sheets"]]
        self._spill_state: list[dict] = [{} for _ in wb["sheets"]]
        self._spill_candidates: list[list | None] = [
            None for _ in wb["sheets"]]
        self._spills_ready = False
        # P43-OFFICE: AGGREGATE's ignore-errors options
        # evaluate their array argument tolerantly —
        # an error element rides in the array as its
        # _CellError instead of aborting the whole
        # expression, so AGGREGATE(15,6,ROW(A1:A9)/
        # (A1:A9="x"),1) can skip the #DIV/0! elements
        # exactly as Excel does. Only AGGREGATE sets
        # this, and only around its own argument.
        self._tolerant = 0
        # P47-PERF: this evaluation's own parse cache.
        # The spill scan parses every formula once and
        # evaluation reuses the same tree; the global
        # LRU (4,096) thrashes to 0 hits when a sheet
        # holds more distinct formulas than that
        # (measured: 5,999 formulas, 11,998 misses),
        # so every formula was parsed twice. This
        # cache is bounded by the workbook and freed
        # with the evaluator — no global growth.
        self._parse_cache: dict[str, object] = {}
        # P43-OFFICE: (sheet, ref) -> does the cell's
        # formula contain a SUBTOTAL/AGGREGATE call
        # (the nested-subtotal test, parsed once).
        self._nested_cache: dict[tuple, bool] = {}

    # ---- P32-OFFICE defined names + LET ----
    def _name_entry(self, sheet, name: str, sheet_idx: int):
        """(scope, entry) for a name as written, or (None, None).
        Sheet-qualified reads that sheet's local name (a global
        of the same spelling still reads, as Excel allows);
        unqualified reads the current sheet's local name first,
        then the workbook name."""
        lower = name.lower()
        if sheet is not None:
            idx = self.by_name.get(sheet.lower())
            if idx is None:
                raise _CellError("#REF!")
            entry = self._names.get((idx, lower))
            if entry is not None:
                return idx, entry
            entry = self._names.get((None, lower))
            return (None, entry) if entry is not None \
                else (None, None)
        entry = self._names.get((sheet_idx, lower))
        if entry is not None:
            return sheet_idx, entry
        entry = self._names.get((None, lower))
        return (None, entry) if entry is not None else (None, None)

    def _parse_name_ref(self, ref: str):
        return self._parse(_name_ref_formula(ref))

    def _name_value(self, sheet, name: str, sheet_idx: int):
        if sheet is None:
            # Excel stores LET/LAMBDA variables as _xlpm.x;
            # Sangam writes x. Both spell the same variable.
            key = name.lower()
            if key.startswith("_xlpm."):
                key = key[len("_xlpm."):]
            for frame in reversed(self._let_env):
                if key in frame:
                    return frame[key]
        scope, entry = self._name_entry(sheet, name, sheet_idx)
        if entry is None:
            raise _CellError("#NAME?")
        key = (scope, name.lower())
        if key in self._visiting_names:
            raise _CellError("#CIRC!")
        # The name's expression reads in its own scope: a local
        # name on its sheet, a global name on the caller's sheet
        # (its references are normally sheet-qualified anyway).
        # LET variables do not leak into it.
        context = scope if scope is not None else sheet_idx
        self._visiting_names.add(key)
        outer_env, self._let_env = self._let_env, []
        try:
            return self.node(
                self._parse_name_ref(entry["ref"]), context)
        finally:
            self._let_env = outer_env
            self._visiting_names.discard(key)

    def _let_call(self, args, sheet_idx):
        """LET(name, value, ..., calculation) (P32-OFFICE):
        later values may use earlier names; the calculation may
        return an array, which then spills like any other."""
        if len(args) < 3 or len(args) % 2 == 0:
            raise _CellError("#VALUE!")
        frame: dict = {}
        self._let_env.append(frame)
        try:
            for i in range(0, len(args) - 1, 2):
                name_node = args[i]
                if name_node[0] != "name" or name_node[1] is not None \
                        or not _NAME_RE.match(name_node[2]) \
                        or name_node[2].endswith(".") \
                        or name_node[2].upper() in ("TRUE", "FALSE"):
                    raise _CellError("#NAME?")
                bound = name_node[2].lower()
                if bound.startswith("_xlpm."):
                    bound = bound[len("_xlpm."):]
                frame[bound] = self.node(args[i + 1], sheet_idx)
            return self.node(args[-1], sheet_idx)
        finally:
            self._let_env.pop()

    # ---- P33-OFFICE LAMBDA ----
    def _lambda_call(self, args, sheet_idx):
        """LAMBDA(param, ..., [optional], calculation): a value
        that is only ever called. Parameters follow LET's name
        rules; required parameters cannot follow optional ones,
        and a name cannot repeat."""
        if not args:
            raise _CellError("#VALUE!")
        params: list[tuple[str, bool]] = []
        seen_optional = False
        for node in args[:-1]:
            optional = node[0] == "optional"
            name = node[1] if optional else (
                node[2] if node[0] == "name"
                and node[1] is None else None)
            if name is None:
                raise _CellError("#VALUE!")
            if name.lower().startswith("_xlpm."):
                name = name[len("_xlpm."):]
            if not _NAME_RE.match(name) or name.endswith(".") \
                    or name.upper() in ("TRUE", "FALSE"):
                raise _CellError("#NAME?")
            if optional:
                seen_optional = True
            elif seen_optional:
                raise _CellError("#VALUE!")
            if name.lower() in {p for p, _o in params}:
                raise _CellError("#VALUE!")
            params.append((name.lower(), optional))
        # Capture copies: a later LET binding of the same name
        # must not rewrite what this lambda already closed over.
        env = [dict(frame) for frame in self._let_env]
        return _Lambda(params, args[-1], env, sheet_idx)

    def _apply_lambda(self, fn, arg_nodes, sheet_idx):
        """Call a lambda value with unevaluated argument nodes
        (evaluated here, in the caller's sheet and variables)."""
        if len(arg_nodes) > len(fn.params):
            raise _CellError("#VALUE!")
        # An omitted argument in the call, F(1,,3), leaves
        # that parameter omitted (P38-OFFICE): ISOMITTED
        # reads it, any other use is #VALUE!, exactly as
        # for a trailing optional parameter left out.
        values = [_OMITTED if node[0] == "missing"
                  else self.node(node, sheet_idx)
                  for node in arg_nodes]
        return self._apply_lambda_values(fn, values)

    def _apply_lambda_values(self, fn, values):
        """Call a lambda with already-read values (P34-OFFICE:
        the MAP/REDUCE/BYROW family feeds it cell values, rows
        and running totals, not formula nodes). Same arity,
        optional-parameter and depth/call bounds as a direct
        call, so a helper can never hang the grid either."""
        if len(values) > len(fn.params):
            raise _CellError("#VALUE!")
        frame: dict = {}
        for i, (name, optional) in enumerate(fn.params):
            if i < len(values):
                frame[name] = values[i]
            elif optional:
                frame[name] = _OMITTED
            else:
                raise _CellError("#VALUE!")
        self._lambda_calls += 1
        if self._lambda_calls > MAX_LAMBDA_CALLS \
                or self._lambda_depth >= MAX_LAMBDA_DEPTH:
            raise _CellError("#CALC!")
        outer_env, self._let_env = self._let_env, [*fn.env, frame]
        self._lambda_depth += 1
        try:
            return self.node(fn.body, fn.sheet_idx)
        finally:
            self._lambda_depth -= 1
            self._let_env = outer_env

    # ---- P34-OFFICE LAMBDA helper family ----
    def _helper_lambda(self, node, sheet_idx):
        """The last argument of MAP/REDUCE/BYROW/...: a LAMBDA
        written there, a LET-bound lambda, or a defined name
        holding one (sheet-qualified included). Anything else
        is #CALC!, as calling a non-lambda is; an unknown name
        stays #NAME? from the name read itself."""
        # P50-OFFICE: an eta-reduced name (SUM, ...)
        # reads as a lambda here too, as in Excel.
        value, _eta = self._aggregator(
            node, sheet_idx, error="#CALC!")
        return value

    @staticmethod
    def _helper_scalar(value):
        """One helper result cell: a lambda nobody called, an
        omitted parameter, or a whole array where one value
        belongs is #CALC! (Excel reads MAP/BYROW that way);
        a one-cell array unwraps to its value."""
        if isinstance(value, _Lambda) or value is _OMITTED:
            raise _CellError("#CALC!")
        if value is _MISSING:
            return 0
        if isinstance(value, list):
            if len(value) == 1:
                return _Evaluator._helper_scalar(value[0])
            raise _CellError("#CALC!")
        return _guard(value)

    def _helper_grid(self, node, sheet_idx):
        grid = self._grid(node, sheet_idx)
        if not grid or not grid[0] \
                or len(grid) * len(grid[0]) > MAX_RANGE_CELLS:
            raise _CellError("#VALUE!")
        for row in grid:
            for value in row:
                if isinstance(value, _Lambda) \
                        or value is _OMITTED:
                    raise _CellError("#CALC!")
        return grid

    def _lambda_helper_call(self, name, args, sheet_idx):  # noqa: PLR0911,PLR0912 — one branch per helper
        """MAP / REDUCE / SCAN / BYROW / BYCOL / MAKEARRAY
        (P34-OFFICE), Excel semantics, bounded like every
        array here: at most MAX_RANGE_CELLS result cells and
        the shared lambda depth/call caps. Arrays are read
        row by row; an error cell inside an array argument
        stops the helper with that error, as SUM over the
        same range does."""
        if name == "MAP":
            if len(args) < 2:
                raise _CellError("#VALUE!")
            grids = [self._helper_grid(arg, sheet_idx)
                     for arg in args[:-1]]
            rows, cols = len(grids[0]), len(grids[0][0])
            if any(len(g) != rows or len(g[0]) != cols
                   for g in grids[1:]):
                # Excel: MAP arrays must share one shape.
                raise _CellError("#VALUE!")
            fn = self._helper_lambda(args[-1], sheet_idx)
            return _array_from_grid([
                [self._helper_scalar(self._apply_lambda_values(
                    fn, [g[r][c] for g in grids]))
                 for c in range(cols)]
                for r in range(rows)])
        if name in ("BYROW", "BYCOL"):
            if len(args) != 2:
                raise _CellError("#VALUE!")
            grid = self._helper_grid(args[0], sheet_idx)
            fn = self._helper_lambda(args[1], sheet_idx)
            if name == "BYROW":
                return _array_from_grid([
                    [self._helper_scalar(
                        self._apply_lambda_values(
                            fn, [_Array(row, 1, len(row))]))]
                    for row in grid])
            return _array_from_grid([[
                self._helper_scalar(self._apply_lambda_values(
                    fn, [_Array([grid[r][c]
                                 for r in range(len(grid))],
                                len(grid), 1)]))
                for c in range(len(grid[0]))]])
        if name in ("REDUCE", "SCAN"):
            if len(args) != 3:
                raise _CellError("#VALUE!")
            total = self.node(args[0], sheet_idx)
            if isinstance(total, _Lambda) or total is _OMITTED:
                raise _CellError("#CALC!")
            grid = self._helper_grid(args[1], sheet_idx)
            fn = self._helper_lambda(args[2], sheet_idx)
            steps = []
            for row in grid:
                step_row = []
                for value in row:
                    total = self._apply_lambda_values(
                        fn, [total, value])
                    if name == "SCAN":
                        total = self._helper_scalar(total)
                        step_row.append(total)
                steps.append(step_row)
            if name == "SCAN":
                return _array_from_grid(steps)
            if isinstance(total, _Lambda) or total is _OMITTED:
                raise _CellError("#CALC!")
            if isinstance(total, list) and any(
                    isinstance(v, _Lambda) or v is _OMITTED
                    for v in total):
                raise _CellError("#CALC!")
            return total
        # MAKEARRAY(rows, cols, lambda(row, col)), 1-based.
        if len(args) != 3:
            raise _CellError("#VALUE!")
        rows = int(_to_number(self.scalar(args[0], sheet_idx)))
        cols = int(_to_number(self.scalar(args[1], sheet_idx)))
        if rows < 1 or cols < 1 \
                or rows * cols > MAX_RANGE_CELLS:
            raise _CellError("#VALUE!")
        fn = self._helper_lambda(args[2], sheet_idx)
        return _array_from_grid([
            [self._helper_scalar(self._apply_lambda_values(
                fn, [r + 1, c + 1]))
             for c in range(cols)]
            for r in range(rows)])

    def _call_defined_name(self, sheet, name: str, args,
                           sheet_idx):
        """DoubleIt(21): a LET variable or defined name holding
        a LAMBDA, called by name. Anything else is #NAME?, as
        Excel reads a call it does not know. Recursion through
        a defined name (Fact) works because the name is read
        afresh for every call; depth/calls stay bounded."""
        if sheet is None:
            key = name.lower()
            if key.startswith("_xlpm."):
                key = key[len("_xlpm."):]
            for frame in reversed(self._let_env):
                if key in frame:
                    value = frame[key]
                    if isinstance(value, _Lambda):
                        return self._apply_lambda(
                            value, args, sheet_idx)
                    raise _CellError("#NAME?")
        _scope, entry = self._name_entry(sheet, name, sheet_idx)
        if entry is None:
            raise _CellError("#NAME?")
        value = self._name_value(sheet, name, sheet_idx)
        if not isinstance(value, _Lambda):
            raise _CellError("#NAME?")
        return self._apply_lambda(value, args, sheet_idx)

    def _parse(self, raw: str):
        """Parse through this evaluation's cache
        (P47-PERF); errors are not cached, as with
        the global cache."""
        node = self._parse_cache.get(raw)
        if node is None:
            node = _parse_formula(raw)
            self._parse_cache[raw] = node
        return node

    # ---- P32-OFFICE visual spill ----
    def _could_spill(self, node) -> bool:  # noqa: PLR0911 — one return per node kind
        """Could this formula's value be a multi-cell array?
        A syntactic over-approximation, so sheets without array
        formulas never pay for spill scanning."""
        kind = node[0]
        if kind in ("range", "range3d", "spill", "name",
                    "apply", "array", "isect", "union",
                    "rangeof", "table"):
            return True
        if kind == "unary":
            return self._could_spill(node[2])
        if kind == "bin":
            return self._could_spill(node[2]) \
                or self._could_spill(node[3])
        if kind == "call":
            name, args = node[1], node[2]
            if name in ("SORT", "SORTBY", "UNIQUE", "FILTER",
                        "SEQUENCE", "TRANSPOSE", "TAKE", "DROP",
                        "HSTACK", "VSTACK", "TOCOL", "TOROW",
                        "OFFSET", "INDIRECT", "INDEX",
                        # P34-OFFICE helpers spill their array
                        # (REDUCE may return an array total).
                        "MAP", "REDUCE", "SCAN", "BYROW",
                        "BYCOL", "MAKEARRAY",
                        # P36-OFFICE array shapers spill too.
                        "CHOOSECOLS", "CHOOSEROWS",
                        "WRAPROWS", "WRAPCOLS",
                        # P37-OFFICE array results spill too.
                        "MODE.MULT", "TEXTSPLIT",
                        "REGEXEXTRACT",
                        # P40-OFFICE regression arrays
                        # spill too.
                        "TREND", "GROWTH", "LINEST",
                        "LOGEST",
                        # P43-OFFICE: ROW/COLUMN of a
                        # range spills its numbers.
                        "ROW", "COLUMN",
                        # P44-OFFICE: matrix results
                        # spill their array.
                        "MMULT", "MINVERSE", "MUNIT",
                        # P47-OFFICE: FREQUENCY and
                        # EXPAND spill their array.
                        "FREQUENCY", "EXPAND",
                        # P50-OFFICE: aggregation
                        # results spill their array.
                        "GROUPBY", "PIVOTBY",
                        "TRIMRANGE"):
                return True
            if name == "LET" and args:
                return self._could_spill(args[-1])
            if name not in KNOWN_FUNCTIONS:
                # A defined-name LAMBDA call (P33-OFFICE) may
                # return an array that spills.
                return True
            if name in ("IF", "IFERROR", "IFNA") and len(args) >= 2:
                return any(self._could_spill(arg)
                           for arg in args[1:])
            if name in ("IFS", "SWITCH", "CHOOSE"):
                return any(self._could_spill(arg)
                           for arg in args[1:])
            return False
        return False

    def _ensure_spills(self):
        """Build every sheet's spill overlay once, at an
        outermost entry. Only formulas that could return an
        array are evaluated as anchors; the rest of the sheet
        is untouched, so ordinary workbooks pay one parse per
        formula (cached) and nothing more."""
        if self._spills_ready or self.visiting:
            return
        self._spills_ready = True
        for idx, sheet in enumerate(self.wb["sheets"]):
            candidates = []
            for ref, cell in sheet["cells"].items():
                raw = cell.get("v", "")
                if not raw.startswith("="):
                    continue
                try:
                    node = self._parse(raw)
                except _CellError:
                    continue
                if self._could_spill(node):
                    row, col = parse_ref(ref)
                    candidates.append((row, col, ref))
            candidates.sort()
            self._spill_candidates[idx] = candidates
            for _row, _col, ref in candidates:
                self._spill_anchor(idx, ref)

    def _spill_anchor(self, idx: int, ref: str):  # noqa: PLR0911 — one return per anchor shape
        """An anchor's outcome: its _Array when the spill lands,
        None when the formula is scalar/error, or the string
        "#SPILL!" when something blocks the spill area."""
        state = self._spill_state[idx]
        if ref in state:
            return state[ref]
        state[ref] = None  # re-entry while processing: no spill yet
        sheet = self.wb["sheets"][idx]
        cell = sheet["cells"].get(ref)
        raw = cell.get("v", "") if cell else ""
        if not raw.startswith("="):
            return None
        row, col = parse_ref(ref)
        key = (idx, ref)
        if key in self.visiting:
            return None
        self.visiting.add(key)
        outer = self.current
        self.current = (row, col)
        # P51B103-F: an array result's error elements spill
        # as errors (SEQUENCE(3)/0, a range holding an
        # error cell); strict evaluation raised the first
        # one and the whole spill vanished.
        self._tolerant += 1
        try:
            value = _guard(self.node(self._parse(raw), idx))
        except (_CellError, RecursionError):
            return None
        finally:
            self._tolerant -= 1
            self.visiting.discard(key)
            self.current = outer
        if isinstance(value, list) and not isinstance(value, _Array):
            value = _Array(value, len(value), 1)
        if isinstance(value, _Lambda):
            return None  # uncalled lambda: #CALC! in the cell
        if isinstance(value, _Array) and value.multi:
            # P51B105-F: a union/3D reference never spills;
            # the anchor cell itself reads #VALUE!.
            return None
        if not isinstance(value, _Array) \
                or value.rows * value.cols <= 1:
            return None
        if any(isinstance(v, _Lambda) or v is _OMITTED
               for v in value):
            state[ref] = "#CALC!"
            return state[ref]
        return self._land_spill(idx, ref, row, col, value)

    def _land_spill(self, idx: int, ref: str, row: int, col: int,
                    value):
        """Record an anchor's array: overlay when it lands,
        "#SPILL!" when blocked. Returns the recorded outcome."""
        state = self._spill_state[idx]
        r2, c2 = row + value.rows - 1, col + value.cols - 1
        if r2 > MAX_ROWS or c2 > MAX_COLS \
                or self._spill_blocked(idx, row, col, r2, c2):
            state[ref] = "#SPILL!"
            return state[ref]
        state[ref] = value
        overlay = self._spill_overlay[idx]
        for dr in range(value.rows):
            for dc in range(value.cols):
                if dr == 0 and dc == 0:
                    continue
                target = make_ref(row + dr, col + dc)
                overlay[target] = value[dr * value.cols + dc]
                self._spill_anchor_of[idx][target] = ref
        return value

    def _spill_blocked(self, idx: int, r1: int, c1: int,
                       r2: int, c2: int) -> bool:
        """Excel's obstruction rule: any filled cell, merged
        cell, or earlier successful spill inside the area
        blocks the whole spill (#SPILL!), never a partial one."""
        sheet = self.wb["sheets"][idx]
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                if (r, c) == (r1, c1):
                    continue
                cell = sheet["cells"].get(make_ref(r, c))
                if cell and cell.get("v"):
                    return True
        for area in sheet.get("merges") or []:
            mr1, mc1, mr2, mc2 = _range_bounds(area)
            if mr1 <= r2 and mr2 >= r1 and mc1 <= c2 and mc2 >= c1:
                return True
        # An earlier anchor (reading order) whose spill already
        # landed in this area wins; this one is blocked.
        for row, col, ref in self._spill_candidates[idx] or []:
            if (row, col) >= (r1, c1):
                break
            if row > r2 or col > c2:
                continue
            landed = self._spill_anchor(idx, ref)
            if isinstance(landed, _Array) \
                    and row + landed.rows - 1 >= r1 \
                    and col + landed.cols - 1 >= c1:
                return True
        return False

    def spill_overlay(self, idx: int) -> dict:
        """{ref: (value, anchor ref)} for one sheet's spill."""
        self._ensure_spills()
        return {ref: (value, self._spill_anchor_of[idx][ref])
                for ref, value in self._spill_overlay[idx].items()}

    def cell_value(self, sheet_idx: int, ref: str):  # noqa: PLR0912,PLR0915 — cache, spill, circular and literal paths in one read
        row, col = parse_ref(ref)
        if row < 1 or row > MAX_ROWS or col > MAX_COLS:
            raise _CellError("#REF!")
        if not self.visiting:
            self._ensure_spills()
        key = (sheet_idx, make_ref(row, col))
        if key in self.cache:
            value = self.cache[key]
            if isinstance(value, _CellError):
                raise value
            return value
        if key in self.visiting:
            raise _CellError("#CIRC!")
        cell = self.wb["sheets"][sheet_idx]["cells"].get(key[1])
        if cell is None or not cell.get("v"):
            # An empty cell inside a spill reads the spilled
            # value (P32-OFFICE), as in Excel. During the spill
            # build a covering anchor may not have run yet, so
            # run the candidates that could cover this cell.
            overlay = self._spill_overlay[sheet_idx]
            if key[1] not in overlay:
                for cand_row, cand_col, cand_ref in \
                        self._spill_candidates[sheet_idx] or []:
                    if cand_row > row or cand_col > col:
                        continue
                    if cand_ref not in self._spill_state[sheet_idx]:
                        self._spill_anchor(sheet_idx, cand_ref)
                    if key[1] in overlay:
                        break
            if key[1] in overlay:
                return overlay[key[1]]
            if cell is None:
                return None
        raw = cell.get("v", "")
        if not raw.startswith("="):
            value = _literal(raw)
            self.cache[key] = value
            return value
        # A spill anchor reads its top-left value, or #SPILL!
        # when the spill is blocked (P32-OFFICE).
        anchor = self._spill_state[sheet_idx].get(key[1])
        if anchor in ("#SPILL!", "#CALC!"):
            exc = _CellError(anchor)
            self.cache[key] = exc
            raise exc
        if isinstance(anchor, _Array):
            if isinstance(anchor[0], _CellError):
                self.cache[key] = anchor[0]
                raise anchor[0]
            self.cache[key] = anchor[0]
            return anchor[0]
        self.visiting.add(key)
        outer = self.current
        self.current = (row, col)
        try:
            value = _guard(self.node(self._parse(raw), sheet_idx))
            if isinstance(value, _Lambda) or value is _OMITTED:
                # A lambda nobody called (P33-OFFICE): Excel
                # shows #CALC!, never a made-up value.
                raise _CellError("#CALC!")  # noqa: TRY301
            if value is _MISSING:
                value = 0
            if isinstance(value, _CellError):
                raise value
            if isinstance(value, list):
                if isinstance(value, _Array) and value.multi:
                    # P51B105-F: bare union/3D/name-to-union
                    # is #VALUE!, as LibreOffice, even when
                    # it holds one cell.
                    raise _CellError("#VALUE!")  # noqa: TRY301
                if len(value) == 1:
                    value = 0 if value[0] is _MISSING else value[0]
                else:
                    # An array the anchor pass did not land (its
                    # inputs were spill cells that landed after
                    # it ran): decide the spill now, same rule.
                    shaped = value if isinstance(value, _Array) \
                        else _Array(value, len(value), 1)
                    landed = self._land_spill(
                        sheet_idx, key[1], row, col, shaped)
                    if landed == "#SPILL!":
                        raise _CellError("#SPILL!")  # noqa: TRY301
                    value = shaped[0]
            if isinstance(value, _CellError):
                raise value
        except _CellError as exc:
            self.cache[key] = exc
            raise
        except RecursionError:
            # A reference chain longer than the interpreter stack is an
            # honest error value, never a crashed export.
            exc = _CellError("#VALUE!")
            self.cache[key] = exc
            raise exc from None
        finally:
            self.visiting.discard(key)
            self.current = outer
        self.cache[key] = value
        return value

    def node_at(self, node, sheet_idx: int, row: int, col: int):
        """Evaluate a rule formula for one checked cell."""
        if not self.visiting:
            self._ensure_spills()
        outer = self.current
        self.current = (row, col)
        try:
            return self.node(node, sheet_idx)
        finally:
            self.current = outer

    def sheet_index(self, name, current: int) -> int:
        if name is None:
            return current
        idx = self.by_name.get(name.lower())
        if idx is None:
            raise _CellError("#REF!")
        return idx

    def _range_bounds(self, node, sheet_idx: int):
        idx = self.sheet_index(node[1], sheet_idx)
        r1, c1 = parse_ref(node[2])
        r2, c2 = parse_ref(node[3])
        r1, r2 = sorted((r1, r2))
        c1, c2 = sorted((c1, c2))
        if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS:
            raise _CellError("#VALUE!")
        return idx, r1, c1, r2, c2

    def _line_prefix(self, idx: int, fixed: int, start: int,
                     end: int, is_col: bool) -> tuple[dict, int]:
        """Prefix aggregates over one column/row from ``start``.

        Built lazily and only extended as far as some query asked,
        evaluating cells in the same order a plain range walk would
        (so error/circular semantics and float summation order are
        identical: prefix[k] is the left-to-right partial result,
        never a subtraction). The first error cell on the line is
        recorded; queries covering it re-raise that error, queries
        ending before it answer from the prefix. A circular error
        here is a genuine dependency cycle (the querying formula
        depends on every cell in its range), so replaying it for a
        later query over the same line is exact.
        """
        key = (idx, is_col, fixed, start)
        state = self._prefix_cache.get(key)
        if state is None:
            state = {"built_to": start - 1, "sums": [], "counts": [],
                     "nonempties": [], "mins": [], "maxs": [],
                     "error": None}
            self._prefix_cache[key] = state
        error = state["error"]
        if error is not None and end >= error[0]:
            raise error[1]
        while state["built_to"] < end and state["error"] is None:
            pos = state["built_to"] + 1
            ref = make_ref(pos, fixed) if is_col else make_ref(fixed, pos)
            try:
                value = self.cell_value(idx, ref)
            except _CellError as exc:
                state["error"] = (pos, exc)
                break
            number = _agg_number(value)
            prev_sum = state["sums"][-1] if state["sums"] else 0
            prev_count = state["counts"][-1] if state["counts"] else 0
            prev_nonempty = state["nonempties"][-1] \
                if state["nonempties"] else 0
            prev_min = state["mins"][-1] if state["mins"] else None
            prev_max = state["maxs"][-1] if state["maxs"] else None
            state["sums"].append(
                prev_sum + number if number is not None else prev_sum)
            state["counts"].append(
                prev_count + (1 if number is not None else 0))
            # P51B87-F: a formula cell returning "" is a
            # value COUNTA counts (COUNTBLANK counts it
            # too — Excel's known quirk); only a truly
            # blank cell (None) is not counted.
            state["nonempties"].append(
                prev_nonempty + (1 if value is not None else 0))
            state["mins"].append(
                number if number is not None
                and (prev_min is None or number < prev_min) else prev_min)
            state["maxs"].append(
                number if number is not None
                and (prev_max is None or number > prev_max) else prev_max)
            state["built_to"] = pos
        error = state["error"]
        if error is not None and end >= error[0]:
            raise error[1]
        return state, end - start

    def _range_aggregate(self, name: str, node, sheet_idx: int):  # noqa: PLR0911, PLR0912 — one branch per aggregate
        """SUM/AVERAGE/MIN/MAX/COUNT/COUNTA/AND/OR/CONCAT over one
        range argument, with exact plain-walk semantics."""
        idx, r1, c1, r2, c2 = self._ref_bounds(node, sheet_idx) \
            if node[0] in ("table", "name") else \
            self._range_bounds(node, sheet_idx)
        if name in ("COUNT", "COUNTA"):
            # P51B87-F: COUNT ignores error cells in a
            # reference and COUNTA counts them (verified
            # for SUBTOTAL in P43, plain COUNT/COUNTA
            # propagated instead). Walk tolerantly; the
            # other aggregates keep propagating.
            key = (name, idx, r1, c1, r2, c2)
            if key in self._agg_cache:
                return self._agg_cache[key]
            total = 0
            for row in range(r1, r2 + 1):
                for col in range(c1, c2 + 1):
                    try:
                        value = self.cell_value(
                            idx, make_ref(row, col))
                    except _CellError:
                        total += name == "COUNTA"
                        continue
                    if name == "COUNTA":
                        total += value is not None
                    elif _agg_number(value) is not None:
                        total += 1
            self._agg_cache[key] = total
            return total
        if name in ("SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA") \
                and (c1 == c2 or r1 == r2):
            if c1 == c2:
                state, i = self._line_prefix(idx, c1, r1, r2, True)
            else:
                state, i = self._line_prefix(idx, r1, c1, c2, False)
            if name == "SUM":
                return _guard(state["sums"][i])
            if name == "COUNT":
                return state["counts"][i]
            if name == "COUNTA":
                return state["nonempties"][i]
            if not state["counts"][i]:
                raise _CellError(
                    "#DIV/0!" if name == "AVERAGE" else "#VALUE!")
            if name == "AVERAGE":
                return _guard(state["sums"][i] / state["counts"][i])
            return state["mins"][i] if name == "MIN" else state["maxs"][i]
        key = (name, idx, r1, c1, r2, c2)
        if key in self._agg_cache:
            cached = self._agg_cache[key]
            if isinstance(cached, _CellError):
                raise cached
            return cached
        try:
            values = self.node(node, sheet_idx)
            if name == "COUNTA":
                result = sum(1 for v in values if v is not None)
            elif name in ("AND", "OR"):
                # P51B88-F: text/empty cells in the range
                # are ignored, not #VALUE!.
                vals = [v if isinstance(v, bool) else True
                        if isinstance(v, date) else v != 0
                        for v in values
                        if v is not None
                        and not isinstance(v, str)]
                if not vals:
                    raise _CellError("#VALUE!")  # noqa: TRY301 — cached below
                result = all(vals) if name == "AND" else any(vals)
            elif name == "CONCAT":
                result = _guard("".join(_to_text(v) for v in values))
            else:
                nums = [n for v in values
                        if (n := _agg_number(v)) is not None]
                if name == "SUM":
                    result = _guard(sum(nums))
                elif name == "COUNT":
                    result = len(nums)
                elif not nums:
                    raise _CellError(  # noqa: TRY301 — cached below
                        "#DIV/0!" if name == "AVERAGE" else "#VALUE!")
                elif name == "AVERAGE":
                    result = _guard(sum(nums) / len(nums))
                else:
                    result = min(nums) if name == "MIN" else max(nums)
        except _CellError as exc:
            self._agg_cache[key] = exc
            raise
        self._agg_cache[key] = result
        return result

    def _spill_array(self, idx: int, row: int, col: int):
        """The array a spill reference A1# reads (P51B103-F).

        Excel's rule: A1# is a reference to the spill range
        of a dynamic-array formula. A plain value, an empty
        or ghost cell, a scalar formula, an erroring anchor
        and a blocked spill all have no spill range, so the
        reader reads #REF! — before, a scalar formula read
        its value, an error anchor propagated its error and
        a blocked anchor read #SPILL! here, and a reader
        placed before its blocked anchor even spilled the
        array the anchor could not land. A one-cell array
        result (SEQUENCE(1), {5}) is still a spill."""
        if row < 1 or row > MAX_ROWS or col > MAX_COLS:
            raise _CellError("#REF!")
        ref = make_ref(row, col)
        key = (idx, ref)
        if key in self.visiting:
            raise _CellError("#CIRC!")
        cell = self.wb["sheets"][idx]["cells"].get(ref)
        raw = cell.get("v", "") if cell else ""
        if not raw.startswith("="):
            raise _CellError("#REF!")
        # Decide the anchor first, wherever the reader sits:
        # a blocked anchor has no spill range to read.
        landed = self._spill_anchor(idx, ref)
        if landed in ("#SPILL!", "#CALC!"):
            raise _CellError("#REF!")
        if isinstance(landed, _Array):
            # Reference semantics, not array-constant ones:
            # COUNT(A1#) ignores a spilled error/logical as
            # COUNT(A1:A3) does, even when the anchor was
            # ={1;#DIV/0!;3}.
            return _Array(landed, landed.rows, landed.cols)
        self.visiting.add(key)
        outer = self.current
        self.current = (row, col)
        self._tolerant += 1
        try:
            value = self.node(self._parse(raw), idx)
        except _CellError as exc:
            if exc.code == "#CIRC!":
                raise
            raise _CellError("#REF!") from None
        finally:
            self._tolerant -= 1
            self.visiting.discard(key)
            self.current = outer
        if isinstance(value, _Array) and value.multi:
            # P51B105-F: a union/3D anchor has no spill
            # range, so its A1# reader reads #REF!.
            raise _CellError("#REF!")
        if isinstance(value, _Array):
            return _Array(value, value.rows, value.cols)
        if isinstance(value, list):
            return _Array(value, len(value), 1)
        raise _CellError("#REF!")

    def _spill_bounds(self, node, sheet_idx: int):
        """(sheet, r1, c1, r2, c2) of a spill reference: the
        anchor footprint, so ROW/COLUMN/ISREF/AREAS/CELL/
        OFFSET/INDEX of A1# point at its cells (P51B103-F;
        every one read #VALUE!/FALSE before)."""
        idx = self.sheet_index(node[1], sheet_idx)
        row, col = parse_ref(node[2])
        value = self._spill_array(idx, row, col)
        return (idx, row, col, row + value.rows - 1,
                col + value.cols - 1)

    def _table_entry(self, name, sheet_idx):
        if name is not None:
            entry = self._tables.get(name.lower())
            if entry is None:
                raise _CellError("#REF!")
            return entry
        # Unqualified [@Qty]: the table on this sheet whose
        # data rows hold the formula cell (Excel's calculated
        # column); nowhere else is #VALUE!.
        if self.current is not None:
            row, col = self.current
            for entry in self._tables.values():
                if self.by_name[entry["sheet"].lower()] != sheet_idx:
                    continue
                r1, c1, r2, c2 = _range_bounds(entry["ref"])
                data_r1 = r1 + (0 if entry.get("no_header") else 1)
                data_r2 = r2 - (1 if entry.get("totals") else 0)
                if data_r1 <= row <= data_r2 and c1 <= col <= c2:
                    return entry
        raise _CellError("#VALUE!")

    def _table_bounds(self, name, spec, sheet_idx):
        """(sheet, r1, c1, r2, c2) a structured reference
        points at (P51B104-F). spec None is the bare table
        name: Excel's data body (LibreOffice reads the whole
        table there — verified SUM/ROWS with a totals row —
        Excel wins, as the file format is Excel's). Unknown
        table/column, a totals/headers row the table does
        not have, and an empty data body are #REF!; @ this
        row outside the data rows is #VALUE!."""
        entry = self._table_entry(name, sheet_idx)
        idx = self.by_name[entry["sheet"].lower()]
        r1, c1, r2, c2 = _range_bounds(entry["ref"])
        header = 0 if entry.get("no_header") else 1
        totals = 1 if entry.get("totals") else 0
        if spec is None:
            row_spec, column, column_end = "data", None, None
        else:
            parsed = _parse_table_spec(spec)
            if parsed is None:
                raise _CellError("#REF!")
            row_spec, column, column_end = parsed
        if row_spec == "all":
            rows = (r1, r2)
        elif row_spec == "headers":
            if not header:
                raise _CellError("#REF!")
            rows = (r1, r1)
        elif row_spec == "totals":
            if not totals:
                raise _CellError("#REF!")
            rows = (r2, r2)
        elif row_spec == "thisrow":
            if self.current is None or not (
                    r1 + header <= self.current[0] <= r2 - totals):
                raise _CellError("#VALUE!")
            rows = (self.current[0], self.current[0])
        else:
            rows = (r1 + header, r2 - totals)
        if rows[0] > rows[1]:
            raise _CellError("#REF!")
        if column is None:
            cols = (c1, c2)
        else:
            lowered = [name_.lower() for name_ in entry["columns"]]
            def find(text):
                if text.lower() not in lowered:
                    raise _CellError("#REF!")
                return c1 + lowered.index(text.lower())
            first = find(column)
            last = find(column_end) if column_end else first
            cols = (min(first, last), max(first, last))
        if (rows[1] - rows[0] + 1) * (cols[1] - cols[0] + 1) > MAX_RANGE_CELLS:
            raise _CellError("#VALUE!")
        return idx, rows[0], cols[0], rows[1], cols[1]

    def _is_table_name(self, node, sheet_idx):
        return node[0] == "name" and node[1] is None and not any(
            node[2].lower() in frame for frame in self._let_env) and \
            node[2].lower() in self._tables and \
            self._name_entry(None, node[2], sheet_idx)[1] is None

    def node(self, node, sheet_idx: int):  # noqa: PLR0911,PLR0912,PLR0915 — one return per node kind
        kind = node[0]
        if kind == "error":
            raise _CellError(node[1])
        if kind in ("num", "str", "bool"):
            return _guard(node[1])
        if kind == "ref":
            return self.cell_value(self.sheet_index(node[1], sheet_idx), node[2])
        if kind == "table":
            idx, r1, c1, r2, c2 = self._table_bounds(
                node[1], node[2], sheet_idx)
            return self.node(
                ("range", self.wb["sheets"][idx]["name"],
                 make_ref(r1, c1), make_ref(r2, c2)), sheet_idx)
        if kind == "name":
            if self._is_table_name(node, sheet_idx):
                idx, r1, c1, r2, c2 = self._table_bounds(
                    node[2], None, sheet_idx)
                return self.node(
                    ("range", self.wb["sheets"][idx]["name"],
                     make_ref(r1, c1), make_ref(r2, c2)), sheet_idx)
            # LET variable or defined name (P32-OFFICE).
            return self._name_value(node[1], node[2], sheet_idx)
        if kind == "array":
            rows = node[1]
            return _Array([_guard(v) if not isinstance(
                v, _CellError) else v
                for row in rows for v in row],
                len(rows), len(rows[0]), const=True)
        if kind == "implicit":
            # P51B102-F: @operand never spills; it picks
            # one value (see _implicit_value).
            return self._implicit_value(node[1], sheet_idx)
        if kind == "isect":
            # P51B94-F: the overlap rectangle, read exactly
            # like that range (cache/tolerant included).
            idx, r1, c1, r2, c2 = self._ref_bounds(node, sheet_idx)
            return self.node(
                ("range", self.wb["sheets"][idx]["name"],
                 make_ref(r1, c1), make_ref(r2, c2)), sheet_idx)
        if kind == "union":
            # P51B94-F: every part's cells, in order
            # (duplicates count, as Excel/LO SUM does).
            values = []
            for part in node[1]:
                got = self.node(part, sheet_idx)
                if isinstance(got, _Array):
                    values.extend(got)
                else:
                    values.append(got)
            # P51B105-F: multi=True — a reference for
            # aggregates, not a spilling value array.
            return _Array(values, len(values), 1, multi=True)
        if kind == "range3d":
            # P51B96-F: every sheet from the first to the
            # second inclusive (either order, as
            # LibreOffice), each sheet's rectangle in
            # row order, flattened like a union.
            # P51B105-F: multi=True, so a bare
            # =Jan:Mar!A1 reads #VALUE! (LibreOffice)
            # instead of spilling 1/100/1000, and union/3D
            # arithmetic reads #VALUE! instead of
            # flattening; aggregates still walk all of
            # it. A one-sheet span Jan:Jan!A1:B2 is just
            # that range (LibreOffice: =Jan:Jan!A1 is 1).
            # Unknown sheet is #REF!.
            lo = self.sheet_index(node[1], sheet_idx)
            hi = self.sheet_index(node[2], sheet_idx)
            lo, hi = sorted((lo, hi))
            r1, c1 = parse_ref(node[3])
            r2, c2 = parse_ref(node[4])
            r1, r2 = sorted((r1, r2))
            c1, c2 = sorted((c1, c2))
            if lo == hi:
                return self.node(
                    ("range", self.wb["sheets"][lo]["name"],
                     make_ref(r1, c1), make_ref(r2, c2)),
                    sheet_idx)
            if (hi - lo + 1) * (r2 - r1 + 1) \
                    * (c2 - c1 + 1) > MAX_RANGE_CELLS:
                raise _CellError("#VALUE!")
            values = []
            for idx in range(lo, hi + 1):
                for r in range(r1, r2 + 1):
                    for c in range(c1, c2 + 1):
                        if self._tolerant:
                            values.append(self._cell_or_error(
                                idx, make_ref(r, c)))
                        else:
                            values.append(self.cell_value(
                                idx, make_ref(r, c)))
            return _Array(values, len(values), 1, multi=True)
        if kind == "range":
            idx, r1, c1, r2, c2 = self._range_bounds(node, sheet_idx)
            if self._tolerant:
                # P43-OFFICE tolerant array evaluation:
                # error cells ride as their _CellError,
                # never cached (the same range read
                # strictly must still raise).
                def tolerant_cell(r, c):
                    try:
                        return self.cell_value(
                            idx, make_ref(r, c))
                    except _CellError as exc:
                        return exc

                return _Array(
                    [tolerant_cell(r, c)
                     for r in range(r1, r2 + 1)
                     for c in range(c1, c2 + 1)],
                    r2 - r1 + 1, c2 - c1 + 1)
            key = (idx, r1, c1, r2, c2)
            cached = self._range_cache.get(key)
            if cached is not None:
                return cached
            # Only successes are cached: a range that raised (error
            # or circular cell inside) re-raises from the per-cell
            # cache on the next walk, so no context-dependent error
            # is ever replayed. A success also proves no cell in the
            # range was mid-evaluation (visiting), so the values are
            # final for this workbook.
            values = _Array(
                [self.cell_value(idx, make_ref(r, c))
                 for r in range(r1, r2 + 1)
                 for c in range(c1, c2 + 1)],
                r2 - r1 + 1, c2 - c1 + 1)
            self._range_cache[key] = values
            return values
        if kind == "spill":
            # AA1# (P31-OFFICE, P51B103-F): the spill range
            # of AA1's dynamic-array formula; no spill range
            # (value/scalar/error/blocked) reads #REF!.
            idx = self.sheet_index(node[1], sheet_idx)
            row, col = parse_ref(node[2])
            return self._spill_array(idx, row, col)
        if kind == "rangeof":
            # P51B103-F: A1#:A3, the rectangle spanning both
            # reference operands, read like that range.
            idx, r1, c1, r2, c2 = self._ref_bounds(
                node, sheet_idx)
            return self.node(
                ("range", self.wb["sheets"][idx]["name"],
                 make_ref(r1, c1), make_ref(r2, c2)), sheet_idx)
        if kind == "unary":
            raw = self.node(node[2], sheet_idx)
            if isinstance(raw, _Array) and raw.multi:
                # P51B105-F: -(A1,B2) / SUM(-(A1,B2)) is
                # #VALUE! in LibreOffice, not flattened.
                raise _CellError("#VALUE!")
            if isinstance(raw, list):
                def unary_value(v):
                    try:
                        return _guard(
                            -_to_number(v) if node[1] == "-"
                            else _to_number(v) / 100
                            if node[1] == "%"
                            else _to_number(v))
                    except _CellError as exc:
                        if self._tolerant:
                            return exc
                        raise

                values = [unary_value(v) for v in raw]
                if isinstance(raw, _Array):
                    return _Array(values, raw.rows, raw.cols)
                return values
            value = _to_number(raw)
            return _guard(-value if node[1] == "-"
                          else value / 100 if node[1] == "%" else value)
        if kind == "apply":
            fn = self.node(node[1], sheet_idx)
            if not isinstance(fn, _Lambda):
                raise _CellError("#CALC!")
            return self._apply_lambda(fn, node[2], sheet_idx)
        if kind == "optional":
            raise _CellError("#VALUE!")
        if kind == "missing":
            return _MISSING
        if kind == "bin":
            return self.binary(node[1], node[2], node[3], sheet_idx)
        if kind == "call":
            return self.call(node[1], node[2], sheet_idx,
                             node[3] if len(node) > 3 else None)
        raise _CellError("#VALUE!")

    def scalar(self, node, sheet_idx: int):
        value = self.node(node, sheet_idx)
        if isinstance(value, _CellError):
            raise value
        if isinstance(value, _Lambda):
            raise _CellError("#CALC!")
        if value is _OMITTED:
            raise _CellError("#VALUE!")
        if isinstance(value, list):
            if isinstance(value, _Array) and value.multi:
                raise _CellError("#VALUE!")
            if len(value) == 1:
                return value[0]
            raise _CellError("#VALUE!")
        return value

    def binary(self, op, left_node, right_node, sheet_idx):
        left = self.node(left_node, sheet_idx)
        right = self.node(right_node, sheet_idx)
        if (isinstance(left, _Array) and left.multi) or \
                (isinstance(right, _Array) and right.multi):
            # P51B105-F: union/3D arithmetic and concat
            # ((A1,B2)+1, SUM((A1,B2)+1)) read #VALUE! in
            # LibreOffice; they flattened/spilled here.
            raise _CellError("#VALUE!")
        if isinstance(left, list) or isinstance(right, list):
            # Array arithmetic (P31-OFFICE): B1:B4>50 is the
            # mask FILTER asks for. Shapes broadcast (a row
            # against a column, a scalar against either);
            # mismatched shapes are #VALUE!, area is bounded
            # by the range cap on each side.
            def shape(value):
                if isinstance(value, _Array):
                    return value.rows, value.cols, value.grid()
                if isinstance(value, list):
                    return 1, len(value), [list(value)]
                return 1, 1, [[value]]

            l_rows, l_cols, l_grid = shape(left)
            r_rows, r_cols, r_grid = shape(right)
            if l_rows == 1 and l_cols == 1 \
                    and r_rows == 1 and r_cols == 1:
                return self._binary_values(
                    op, l_grid[0][0], r_grid[0][0])
            rows, cols = max(l_rows, r_rows), max(l_cols, r_cols)
            if (l_rows not in (1, rows) or r_rows not in (1, rows)
                    or l_cols not in (1, cols)
                    or r_cols not in (1, cols)
                    or rows * cols > MAX_RANGE_CELLS):
                raise _CellError("#VALUE!")

            def element(r, c):
                try:
                    return self._binary_values(
                        op,
                        l_grid[min(r, l_rows - 1)]
                        [min(c, l_cols - 1)],
                        r_grid[min(r, r_rows - 1)]
                        [min(c, r_cols - 1)])
                except _CellError as exc:
                    # P43-OFFICE: inside AGGREGATE's
                    # ignore-errors evaluation an error
                    # element stays an element.
                    if self._tolerant:
                        return exc
                    raise

            return _Array(
                [element(r, c)
                 for r in range(rows) for c in range(cols)],
                rows, cols)
        return self._binary_values(op, left, right)

    def _binary_values(self, op, left, right):  # noqa: PLR0912,PLR0911 — one branch per operator
        if isinstance(left, _CellError):
            raise left
        if isinstance(right, _CellError):
            raise right
        if op == "&":
            return _guard(_to_text(left) + _to_text(right))
        if op in ("=", "<>", "<", "<=", ">", ">="):
            return self.compare(op, left, right)
        # SWARM-E: an Indian date cell ("15/08/2026", "15 Aug
        # 2026") read fine in YEAR/TEXT but "=A2-A1" (days
        # between) and "=A1+7" (next week) were #VALUE!, while
        # the ISO twin counted. Date text the sheet already
        # understands is a date in arithmetic too; impossible
        # dates still refuse (_indian_date returns None).
        if op in ("+", "-"):
            if isinstance(left, str) and not isinstance(right, str):
                parsed = _indian_date(left)
                if parsed is not None:
                    left = parsed
            if isinstance(right, str) and not isinstance(left, str):
                parsed = _indian_date(right)
                if parsed is not None:
                    right = parsed
            if isinstance(left, str) and isinstance(right, str) \
                    and op == "-":
                parsed_left = _indian_date(left)
                parsed_right = _indian_date(right)
                if parsed_left is not None \
                        and parsed_right is not None:
                    left, right = parsed_left, parsed_right
        if isinstance(left, date) and op in ("+", "-") and not isinstance(right, date):
            days = _to_number(right)
            try:
                return left + timedelta(days=days) if op == "+" \
                    else left - timedelta(days=days)
            except OverflowError:
                raise _CellError("#VALUE!") from None
        if isinstance(right, date) and op == "+" and not isinstance(left, date):
            try:
                return right + timedelta(days=_to_number(left))
            except OverflowError:
                raise _CellError("#VALUE!") from None
        if isinstance(left, date) and isinstance(right, date) and op == "-":
            return (left - right).days
        a, b = _to_number(left), _to_number(right)
        if op == "+":
            return _guard(a + b)
        if op == "-":
            return _guard(a - b)
        if op == "*":
            return _guard(a * b)
        if op == "/":
            if b == 0:
                raise _CellError("#DIV/0!")
            return _guard(a / b)
        if op == "^":
            # Estimate the result size first: 9^9^9 as integers would
            # otherwise compute a number with hundreds of millions of
            # digits and hang the process.
            if isinstance(a, int) and isinstance(b, int) and b > 0 \
                    and abs(a) > 1 and b * abs(a).bit_length() > MAX_INT_BITS:
                raise _CellError("#VALUE!")
            try:
                result = a ** b
            except (OverflowError, ZeroDivisionError):
                raise _CellError("#VALUE!") from None
            if isinstance(result, complex):
                # P51B86-F: (-2)^2% / (-8)^(1/3) is #NUM!
                # in Excel, not #VALUE!.
                raise _CellError("#NUM!")
            return _guard(result)
        raise _CellError("#VALUE!")

    @staticmethod
    def compare(op, left, right) -> bool:
        # An empty cell compares as "" against text and 0 against
        # numbers, like Excel — so =IF(B2="","",…) works on blanks.
        # An omitted argument compares the same way.
        if left is _MISSING:
            left = None
        if right is _MISSING:
            right = None
        # P51B85-F: Excel type order — number (a date is its
        # serial) < text < FALSE < TRUE; equality only within
        # one type, so 1=TRUE and "TRUE"=TRUE are FALSE and
        # "a"<FALSE is TRUE, never a coerced #VALUE!. A blank
        # adopts the other side's type (blank = 0, = "" and
        # = FALSE are all TRUE in Excel).
        if left is None:
            left = "" if isinstance(right, str) else (
                False if isinstance(right, bool) else 0)
        if right is None:
            right = "" if isinstance(left, str) else (
                False if isinstance(left, bool) else 0)

        def key(v):
            if isinstance(v, bool):
                return (2, 1 if v else 0)
            if isinstance(v, str):
                return (1, v.lower())
            if isinstance(v, datetime):
                return (0, (v.date() - _SERIAL_EPOCH).days
                        + (v.hour * 3600 + v.minute * 60
                           + v.second) / 86400)
            if isinstance(v, date):
                return (0, (v - _SERIAL_EPOCH).days)
            return (0, _to_number(v))

        (rank_a, a), (rank_b, b) = key(left), key(right)
        if rank_a != rank_b:
            a, b = rank_a, rank_b
        return {"=": a == b, "<>": a != b, "<": a < b, "<=": a <= b,
                ">": a > b, ">=": a >= b}[op]

    def _cell_or_error(self, idx, ref):
        try:
            return self.cell_value(idx, ref)
        except _CellError as exc:
            return exc

    def _grid(self, node, sheet_idx, tolerant: bool = False):
        """A range/ref argument as rows of values (P30-OFFICE
        lookup and criteria functions need the shape, not just
        the flattened walk). P51B88-F tolerant: error cells in
        a reference ride as _CellError elements so criteria /
        lookup functions can skip or match them instead of
        propagating the first one; a direct error expression
        still propagates."""
        if node[0] == "range":
            idx, r1, c1, r2, c2 = self._range_bounds(node, sheet_idx)
            if tolerant:
                return [[self._cell_or_error(idx, make_ref(r, c))
                         for c in range(c1, c2 + 1)]
                        for r in range(r1, r2 + 1)]
            return [[self.cell_value(idx, make_ref(r, c))
                     for c in range(c1, c2 + 1)]
                    for r in range(r1, r2 + 1)]
        if node[0] == "ref":
            if tolerant:
                idx = self.sheet_index(node[1], sheet_idx)
                return [[self._cell_or_error(idx, node[2])]]
            return [[self.node(node, sheet_idx)]]
        if tolerant and node[0] in ("name", "spill", "table"):
            self._tolerant += 1
            try:
                value = self.node(node, sheet_idx)
            except _CellError as exc:
                return [[exc]]
            finally:
                self._tolerant -= 1
        else:
            value = self.node(node, sheet_idx)
        if isinstance(value, _Array):
            return value.grid()
        if isinstance(value, list):
            return [value]
        return [[value]]

    def _grid_sized(self, node, sheet_idx, rows: int, cols: int,
                    tolerant: bool = False):
        """SUMIF/AVERAGEIF sum range: Excel reads it at the
        criteria range's size from its top-left corner, even
        when the written range is smaller."""
        if node[0] in ("range", "ref", "table") or \
                self._is_table_name(node, sheet_idx):
            if node[0] == "range":
                idx, r1, c1, _r2, _c2 = self._range_bounds(
                    node, sheet_idx)
            elif node[0] == "table" or node[0] == "name":
                idx, r1, c1, _r2, _c2 = self._ref_bounds(
                    node, sheet_idx)
            else:
                idx = self.sheet_index(node[1], sheet_idx)
                r1, c1 = parse_ref(node[2])
            if rows * cols > MAX_RANGE_CELLS:
                raise _CellError("#VALUE!")
            if tolerant:
                return [[self._cell_or_error(
                    idx, make_ref(r1 + dr, c1 + dc))
                    for dc in range(cols)] for dr in range(rows)]
            return [[self.cell_value(idx, make_ref(r1 + dr,
                                                    c1 + dc))
                     for dc in range(cols)]
                    for dr in range(rows)]
        return self._grid(node, sheet_idx, tolerant=tolerant)

    def _criteria_mask(self, pairs, sheet_idx):
        """(rows, cols, [bool per cell]) for criteria pairs;
        every range must share one shape, as in Excel."""
        grids = []
        shape = None
        for range_node, criteria_node in pairs:
            grid = self._grid(range_node, sheet_idx, tolerant=True)
            dims = (len(grid), len(grid[0]) if grid else 0)
            if shape is None:
                shape = dims
            elif dims != shape:
                raise _CellError("#VALUE!")
            criteria = self.scalar(criteria_node, sheet_idx)
            grids.append((grid, criteria))
        rows, cols = shape
        mask = [all(_criteria_match(grid[r][c], criteria)
                    for grid, criteria in grids)
                for r in range(rows) for c in range(cols)]
        return rows, cols, mask

    @staticmethod
    def _lookup_position(lookup, line, mode):
        """Index into ``line`` or None. Modes: "exact" (text
        wildcards), "exact_plain", "floor" (largest <= lookup,
        ascending), "ceil" (smallest >= lookup, descending for
        MATCH -1 / ascending scan for XLOOKUP next-larger is
        handled by the caller passing the line as written)."""
        if mode in ("exact", "exact_plain"):
            for i, value in enumerate(line):
                if _lookup_equal(lookup, value,
                                 wildcards=mode == "exact"):
                    return i
            return None
        # Approximate match assumes the line is sorted (ascending
        # for "floor", descending for "ceil_desc") and stops at
        # the first value past the lookup, as Excel's search
        # does on a sorted line.
        best = None
        for i, value in enumerate(line):
            if isinstance(value, _CellError):
                # P51B88-F: an error cell ends the sorted
                # scan (LibreOffice MATCH(10,{5,error,10},1)
                # is 1); it never propagates from here.
                break
            if value is None or value == "":
                continue
            if mode == "floor":
                if _Evaluator.compare("<=", value, lookup):
                    best = i
                else:
                    break
            elif _Evaluator.compare(">=", value, lookup):
                best = i
            else:
                break
        return best

    def _ref_arg(self, node, sheet_idx) -> bool:
        """An aggregate argument arriving through a
        reference (P51B102-F: an @/SINGLE pick of a cell
        counts, so COUNT/SUM ignore its text/boolean/error
        exactly as COUNT(A1)/SUM(A1) do; @5/@"x" stay
        direct scalars, and a pick with no intersecting
        cell stays a formula #VALUE!, never swallowed)."""
        if node[0] in ("ref", "range", "range3d", "name",
                       "spill", "rangeof", "table"):
            return True
        operand = None
        if node[0] == "implicit":
            operand = node[1]
        elif node[0] == "call" and node[1] == "SINGLE" \
                and len(node[2]) == 1:
            operand = node[2][0]
        if operand is None or self._implicit_multi(
                operand, sheet_idx):
            return False
        try:
            self._implicit_bounds(operand, sheet_idx)
        except _CellError:
            return False
        return True

    def flat(self, args, sheet_idx) -> list:
        out = []
        for arg in args:
            value = self.node(arg, sheet_idx)
            if isinstance(value, _Lambda):
                raise _CellError("#CALC!")
            out.extend(value if isinstance(value, list) else [value])
        if any(isinstance(v, _Lambda) for v in out):
            raise _CellError("#CALC!")
        return out

    def logical_values(self, args, sheet_idx) -> list:  # noqa: PLR0912 — one branch per value shape
        """AND/OR/XOR values (P51B88-F): text and empty cells
        arriving through a reference, range, name, spill or
        array are ignored (AND(text-cell,TRUE) is TRUE,
        OR(=""-cell,TRUE) is TRUE — verified in LibreOffice);
        a direct text scalar still #VALUE!s, an omitted slot
        still reads FALSE (P38), errors still propagate, and
        numbers/dates count by non-zero."""
        out = []
        for arg in args:
            value = self.node(arg, sheet_idx)
            if isinstance(value, _Lambda):
                raise _CellError("#CALC!")
            if isinstance(value, list) or self._ref_arg(
                    arg, sheet_idx):
                const = getattr(value, "const", False)
                items = value if isinstance(value, list) \
                    else [value]
                for item in items:
                    if isinstance(item, _CellError):
                        raise item
                    if isinstance(item, _Lambda):
                        raise _CellError("#CALC!")
                    if item is None or (isinstance(item, str)
                                        and not const):
                        continue
                    if isinstance(item, bool):
                        out.append(item)
                    elif isinstance(item, date):
                        out.append(True)
                    elif isinstance(item, (int, float)):
                        out.append(item != 0)
                    elif item is _MISSING:
                        out.append(False)
                    else:
                        out.append(_to_bool(item))
            else:
                out.append(_to_bool(value))
        return out

    def agg_numbers(self, args, sheet_idx,  # noqa: PLR0912 — one branch per argument shape
                    strict: bool = True) -> list:
        """Aggregate numbers with Excel's direct-argument
        rule (P51B86-F): a scalar written in the formula
        (TRUE, "2", "x", a date) coerces or errors, while
        booleans/text arriving through a reference, range,
        name or array result are ignored, as before.
        Sangam's Indian numeric-text reading in ranges is
        unchanged."""
        out = []
        for arg in args:
            if not strict and self._ref_arg(arg, sheet_idx):
                # P51B87-F: COUNT ignores error cells
                # arriving through a reference (a direct
                # error expression still propagates).
                self._tolerant += 1
                try:
                    value = self.node(arg, sheet_idx)
                except _CellError:
                    continue
                finally:
                    self._tolerant -= 1
            else:
                value = self.node(arg, sheet_idx)
            if isinstance(value, _Lambda):
                raise _CellError("#CALC!")
            if isinstance(value, list):
                const = getattr(value, "const", False)
                for item in value:
                    if isinstance(item, _CellError):
                        if strict or const:
                            raise item
                        continue
                    if const and isinstance(item, bool):
                        out.append(1 if item else 0)
                        continue
                    if const and isinstance(item, str):
                        continue  # text ignored, LO-verified
                    number = _agg_number(item)
                    if number is not None:
                        out.append(number)
            elif self._ref_arg(arg, sheet_idx):
                if isinstance(value, _CellError):
                    if strict:
                        raise value
                    continue
                number = _agg_number(value)
                if number is not None:
                    out.append(number)
            else:
                number = _direct_number(value, strict)
                if number is not None:
                    out.append(number)
        return out

    def numbers(self, args, sheet_idx) -> list:
        return self.agg_numbers(args, sheet_idx)

    def call(self, name, args, sheet_idx, sheet=None):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per spreadsheet function; a dispatch table would hide arity/laziness
        if sheet is not None:
            # Data!LocalFn(3) (P33-OFFICE): only a sheet-local
            # (or workbook) defined-name LAMBDA reads this way.
            return self._call_defined_name(
                sheet, name, args, sheet_idx)
        if name in ("AVERAGEA", "MAXA", "MINA", "MIRR",
                    "EFFECT", "NOMINAL",
                    # P39-OFFICE financial tail, same rule.
                    "DOLLARDE", "DOLLARFR", "FVSCHEDULE",
                    "CUMIPMT", "CUMPRINC", "ISPMT",
                    "PDURATION", "RRI", "DB", "VDB", "DISC",
                    "INTRATE", "RECEIVED", "TBILLEQ",
                    "TBILLPRICE", "TBILLYIELD") and (
                any(name.lower() in frame
                    for frame in self._let_env)
                or self._name_entry(
                    None, name, sheet_idx)[1] is not None):
            # P38-OFFICE, as with the P36/P37 families: a
            # workbook that already carries a defined name
            # (or LET variable) with one of these spellings
            # keeps calling it; new names are refused as
            # formula words. (STDEVA/DAYS360 ride the
            # everyday set, which already checks.)
            return self._call_defined_name(
                None, name, args, sheet_idx)
        if name == "SINGLE":
            # P51B102-F: Excel's legacy implicit-intersection
            # function, stored _xlfn.SINGLE(...) in XLSX
            # before the @ operator replaced it; same pick.
            if len(args) != 1:
                raise _CellError("#VALUE!")
            return self._implicit_value(args[0], sheet_idx)
        if name == "LET":
            return self._let_call(args, sheet_idx)
        if name == "LAMBDA":
            return self._lambda_call(args, sheet_idx)
        if name == "ISOMITTED":
            if len(args) != 1 or args[0][0] != "name" \
                    or args[0][1] is not None:
                raise _CellError("#VALUE!")
            key = args[0][2].lower()
            if key.startswith("_xlpm."):
                key = key[len("_xlpm."):]
            for frame in reversed(self._let_env):
                if key in frame:
                    return frame[key] is _OMITTED
            raise _CellError("#NAME?")
        if name in ("MAP", "REDUCE", "SCAN", "BYROW", "BYCOL",
                    "MAKEARRAY"):
            return self._lambda_helper_call(name, args, sheet_idx)
        # Lazy forms first: IF / IFERROR must not evaluate the dead branch.
        if name == "IF":
            if len(args) not in (2, 3):
                raise _CellError("#VALUE!")
            cond = _to_bool(self.scalar(args[0], sheet_idx))
            # P51B105-F: the chosen branch keeps its shape,
            # as IFS/SWITCH/CHOOSE already did here:
            # SUM(IF(TRUE,A1:B2)) is 10 and
            # SUM(IF(TRUE,(A1,B2))) / SUM(IF(TRUE,
            # Jan:Mar!A1)) aggregate the multi-area
            # reference (LibreOffice-verified), and
            # =IF(TRUE,SEQUENCE(3)) spills. Scalar
            # contexts still scalarise through scalar().
            if cond:
                return self.node(args[1], sheet_idx)
            return self.node(args[2], sheet_idx) if len(args) == 3 else False
        if name == "IFERROR":
            if len(args) != 2:
                raise _CellError("#VALUE!")
            try:
                return self.node(args[0], sheet_idx)
            except _CellError:
                return self.node(args[1], sheet_idx)
        if name == "ISERROR":
            if len(args) != 1:
                raise _CellError("#VALUE!")
            try:
                self.scalar(args[0], sheet_idx)
            except _CellError:
                return True
            return False
        if name == "IFNA":
            # Like IFERROR but only #N/A is caught (P30-OFFICE):
            # a #DIV/0! inside must stay visible.
            if len(args) != 2:
                raise _CellError("#VALUE!")
            try:
                return self.node(args[0], sheet_idx)
            except _CellError as exc:
                if exc.code != "#N/A":
                    raise
                return self.node(args[1], sheet_idx)
        if name == "ISNA":
            if len(args) != 1:
                raise _CellError("#VALUE!")
            try:
                self.scalar(args[0], sheet_idx)
            except _CellError as exc:
                return exc.code == "#N/A"
            return False
        if name == "NA":
            if args:
                raise _CellError("#VALUE!")
            raise _CellError("#N/A")
        if name == "IFS":
            # Lazy pairs (P31-OFFICE): the first true condition's
            # value, dead branches never evaluated; none true is
            # #N/A, as in Excel/LibreOffice.
            if len(args) < 2 or len(args) % 2:
                raise _CellError("#VALUE!")
            for i in range(0, len(args), 2):
                if _to_bool(self.scalar(args[i], sheet_idx)):
                    return self.node(args[i + 1], sheet_idx)
            raise _CellError("#N/A")
        if name == "SWITCH":
            if len(args) < 3:
                raise _CellError("#VALUE!")
            wanted = self.scalar(args[0], sheet_idx)
            rest = args[1:]
            pairs = len(rest) // 2
            for i in range(pairs):
                if self.compare(
                        "=", wanted,
                        self.scalar(rest[2 * i], sheet_idx)):
                    return self.node(rest[2 * i + 1], sheet_idx)
            if len(rest) % 2:
                return self.node(rest[-1], sheet_idx)
            raise _CellError("#N/A")
        if name == "CHOOSE":
            if len(args) < 2:
                raise _CellError("#VALUE!")
            pick = int(_to_number(self.scalar(args[0], sheet_idx)))
            if pick < 1 or pick > len(args) - 1:
                raise _CellError("#VALUE!")
            return self.node(args[pick], sheet_idx)
        if name in ("ROW", "COLUMN"):
            # No argument: the cell being read/checked (the classic
            # banded-rows highlight rule =MOD(ROW(),2)=0). With a
            # reference: that reference's row/column (OFFSET and
            # INDIRECT references included, P31-OFFICE).
            if not args:
                if self.current is None:
                    raise _CellError("#VALUE!")
                return self.current[0 if name == "ROW" else 1]
            if len(args) == 1:
                _idx, r1, c1, r2, c2 = self._ref_bounds(
                    args[0], sheet_idx)
                # P43-OFFICE: ROW/COLUMN of a range is
                # the array of its row/column numbers,
                # as in Excel — the shape AGGREGATE's
                # ignore-errors pattern divides by a
                # condition. A single cell stays scalar.
                if name == "ROW" and r2 > r1:
                    return _Array(
                        list(range(r1, r2 + 1)),
                        r2 - r1 + 1, 1)
                if name == "COLUMN" and c2 > c1:
                    return _Array(
                        list(range(c1, c2 + 1)),
                        1, c2 - c1 + 1)
                return r1 if name == "ROW" else c1
            raise _CellError("#VALUE!")
        if name in ("AVERAGEA", "MAXA", "MINA"):
            # The A-variants (P38-OFFICE): text and booleans
            # count (see _a_number), empty cells do not.
            if not args:
                raise _CellError("#VALUE!")
            nums = [n for v in self.flat(args, sheet_idx)
                    if (n := _a_number(v)) is not None]
            if name == "AVERAGEA":
                if not nums:
                    raise _CellError("#DIV/0!")
                return _guard(sum(nums) / len(nums))
            if not nums:
                return 0
            return max(nums) if name == "MAXA" else min(nums)
        if name in ("SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA",
                    "AND", "OR", "CONCAT") \
                and len(args) == 1 and (args[0][0] in ("range", "table")
                                        or self._is_table_name(args[0], sheet_idx)):
            return self._range_aggregate(name, args[0], sheet_idx)
        if name in ("SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA"):
            large = self._large_aggregate(name, args, sheet_idx)
            if large is not None:
                return large
            if name == "COUNTA":
                # P51B86-F: COUNTA("") is 1 in Excel — an
                # empty string written in the formula is a
                # value; a blank cell reference is not.
                total = 0
                for arg in args:
                    if self._ref_arg(arg, sheet_idx):
                        # P51B87-F: COUNTA counts error
                        # cells and "" formula cells in a
                        # reference; only truly blank
                        # cells are not counted.
                        self._tolerant += 1
                        try:
                            value = self.node(arg, sheet_idx)
                        except _CellError:
                            total += 1
                            continue
                        finally:
                            self._tolerant -= 1
                    else:
                        value = self.node(arg, sheet_idx)
                    if isinstance(value, list):
                        total += sum(
                            1 for v in value
                            if v is not None)
                    elif self._ref_arg(arg, sheet_idx):
                        total += value is not None
                    else:
                        # An omitted slot counts too
                        # (COUNTA(1,,3) is 3, P38-OFFICE).
                        total += 1
                return total
            nums = self.agg_numbers(
                args, sheet_idx, strict=name != "COUNT")
            if name == "SUM":
                return _guard(sum(nums))
            if name == "COUNT":
                return len(nums)
            if not nums:
                raise _CellError("#DIV/0!") if name == "AVERAGE" else _CellError("#VALUE!")
            if name == "AVERAGE":
                return _guard(sum(nums) / len(nums))
            return min(nums) if name == "MIN" else max(nums)
        if name in ("AND", "OR"):
            vals = self.logical_values(args, sheet_idx)
            if not vals:
                raise _CellError("#VALUE!")
            return all(vals) if name == "AND" else any(vals)
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731
        if name == "NOT" and len(args) == 1:
            return not _to_bool(scalar(0))
        if name == "ROUND" and len(args) in (1, 2):
            digits = int(num(1)) if len(args) == 2 else 0
            return _round_half_away(num(0), digits)
        if name == "ABS" and len(args) == 1:
            return abs(num(0))
        if name == "SQRT" and len(args) == 1:
            if num(0) < 0:
                raise _CellError("#NUM!")
            return math.sqrt(num(0))
        if name == "POWER" and len(args) == 2:
            return self.binary("^", args[0], args[1], sheet_idx)
        if name == "MOD" and len(args) == 2:
            if num(1) == 0:
                raise _CellError("#DIV/0!")
            return num(0) % num(1)
        if name == "INT" and len(args) == 1:
            return math.floor(num(0))
        if name == "LEN" and len(args) == 1:
            return len(_to_text(scalar(0)))
        if name in ("UPPER", "LOWER", "TRIM") and len(args) == 1:
            text = _to_text(scalar(0))
            return {"UPPER": text.upper, "LOWER": text.lower,
                    "TRIM": lambda: " ".join(text.split())}[name]()
        if name == "CONCAT":
            return _guard("".join(
                _to_text(v) for v in self.flat(args, sheet_idx)))
        if name in ("LEFT", "RIGHT") and len(args) in (1, 2):
            text, n = _to_text(scalar(0)), int(num(1)) if len(args) == 2 else 1
            if n < 0:
                raise _CellError("#VALUE!")
            return text[:n] if name == "LEFT" else (text[-n:] if n else "")
        if name == "MID" and len(args) == 3:
            text, start, n = _to_text(scalar(0)), int(num(1)), int(num(2))
            if start < 1 or n < 0:
                raise _CellError("#VALUE!")
            return text[start - 1:start - 1 + n]
        if name == "DATE" and len(args) == 3:
            # Excel rolls overflow: DATE(2024,13,1) is 1 Jan
            # 2025, DATE(2024,1,32) is 1 Feb (P30-OFFICE).
            year, month, day = int(num(0)), int(num(1)), int(num(2))
            if year < 0:
                raise _CellError("#NUM!")
            if year < 1900:
                year += 1900
            total = year * 12 + month - 1
            year, month = divmod(total, 12)
            month += 1
            if not 1 <= year <= 9999:
                raise _CellError("#NUM!")
            try:
                return date(year, month, 1) + timedelta(days=day - 1)
            except (ValueError, OverflowError):
                raise _CellError("#NUM!") from None
        if name in ("YEAR", "MONTH", "DAY") and len(args) == 1:
            value = scalar(0)
            if isinstance(value, str) and _DATE_RE.match(value.strip()):
                value = _literal(value)
            elif isinstance(value, str):
                parsed = _indian_date(value)
                if parsed is not None:
                    value = parsed
            if not isinstance(value, date):
                raise _CellError("#VALUE!")
            return {"YEAR": value.year, "MONTH": value.month, "DAY": value.day}[name]
        if name == "TODAY" and not args:
            return date.today()
        if name == "NOW" and not args:
            return datetime.now().replace(microsecond=0)
        if name == "TIME" and len(args) == 3:
            # Excel rolls overflow past midnight: TIME(25,70,0)
            # is 02:10 (P30-OFFICE).
            hour, minute, second = (int(num(0)), int(num(1)),
                                    int(num(2)))
            total = hour * 3600 + minute * 60 + second
            if total < 0:
                raise _CellError("#NUM!")
            return (total % 86400) / 86400
        if name in ("ISBLANK", "ISNUMBER", "ISTEXT") \
                and len(args) == 1:
            try:
                value = scalar(0)
            except _CellError:
                # P51B87-F: the IS family answers about
                # an error value, it does not propagate
                # it (ISNUMBER(MATCH(...)) is the classic
                # pattern); ISERROR/ISNA/ISERR aside.
                return False
            if name == "ISBLANK":
                # Only a truly empty cell is blank; ""
                # written or returned by a formula is
                # text (Excel), as COUNTA("")=1 (B86-F).
                return value is None
            if name == "ISNUMBER":
                return isinstance(value, (int, float, date)) \
                    and not isinstance(value, bool)
            return isinstance(value, str)
        if name in ("SEARCH", "FIND") and len(args) in (2, 3):
            needle = _to_text(scalar(0))
            haystack = _to_text(scalar(1))
            start = int(num(2)) if len(args) == 3 else 1
            if start < 1 or start > len(haystack) + 1:
                raise _CellError("#VALUE!")
            if name == "SEARCH":
                # Wildcards, as in Excel (P27 leftover, closed
                # P30): * any run, ? one character, ~ escapes.
                match = re.search(_wildcard_regex(needle),
                                  haystack[start - 1:],
                                  re.IGNORECASE | re.DOTALL)
                if match is None:
                    raise _CellError("#VALUE!")
                return start + match.start()
            found = haystack.find(needle, start - 1)
            if found < 0:
                raise _CellError("#VALUE!")
            return found + 1
        # ---- P30-OFFICE daily-driver families ----
        if name in ("COUNTIF", "COUNTIFS", "SUMIF", "SUMIFS",
                    "AVERAGEIF", "AVERAGEIFS", "MAXIFS", "MINIFS"):
            return self._criteria_call(name, args, sheet_idx)
        if name in ("VLOOKUP", "HLOOKUP", "INDEX", "MATCH",
                    "XLOOKUP"):
            return self._lookup_call(name, args, sheet_idx)
        if name in ("MEDIAN", "LARGE", "SMALL", "COUNTBLANK",
                    "SUMPRODUCT"):
            return self._stats_call(name, args, sheet_idx)
        if name in ("TEXTJOIN", "SUBSTITUTE", "REPT", "EXACT",
                    "PROPER", "VALUE", "TEXT"):
            return self._text_call(name, args, sheet_idx)
        if name in ("EDATE", "EOMONTH", "WEEKDAY", "DATEVALUE"):
            return self._date_call(name, args, sheet_idx)
        # ---- P31-OFFICE families ----
        if name in ("OFFSET", "INDIRECT", "ADDRESS", "ROWS",
                    "COLUMNS", "ISREF"):
            return self._reference_call(name, args, sheet_idx)
        if name in ("PMT", "PV", "FV", "NPER", "RATE", "IPMT",
                    "PPMT", "NPV", "IRR", "XNPV", "XIRR", "SLN",
                    "SYD", "DDB", "MIRR", "EFFECT", "NOMINAL",
                    # P39-OFFICE: the classic financial tail
                    # recorded in P38 (see _financial_call).
                    "DOLLARDE", "DOLLARFR", "FVSCHEDULE",
                    "CUMIPMT", "CUMPRINC", "ISPMT",
                    "PDURATION", "RRI", "DB", "VDB", "DISC",
                    "INTRATE", "RECEIVED", "TBILLEQ",
                    "TBILLPRICE", "TBILLYIELD"):
            return self._financial_call(name, args, sheet_idx)
        if name in ("SORT", "SORTBY", "UNIQUE", "FILTER",
                    "SEQUENCE", "TRANSPOSE", "TAKE", "DROP",
                    "HSTACK", "VSTACK", "TOCOL", "TOROW"):
            return self._array_call(name, args, sheet_idx)
        if name in _EVERYDAY_FUNCTIONS:
            # A workbook that already carries a defined name
            # (or LET variable) with this spelling keeps
            # calling it (P36-OFFICE): Fact the recursive
            # LAMBDA predates FACT the function here, and
            # existing sheets must not change meaning. New
            # names with these spellings are refused at
            # authoring time, as formula words.
            if any(name.lower() in frame
                   for frame in self._let_env) or \
                    self._name_entry(
                        None, name, sheet_idx)[1] is not None:
                return self._call_defined_name(
                    None, name, args, sheet_idx)
            return self._everyday_call(name, args, sheet_idx)
        # A defined-name or LET-bound LAMBDA called by name
        # (P33-OFFICE); anything else stays #NAME?.
        return self._call_defined_name(None, name, args, sheet_idx)

    # ---- P31-OFFICE reference family ----
    def _area_nodes(self, node, sheet_idx):
        """[(node, context sheet)] for a possibly multi-area
        reference (P51B98-F): a union's parts are its areas
        (nested unions flatten), a defined name pointing at
        a union resolves to its areas, anything else is one
        area. INDEX(...,area) and AREAS share this; before,
        INDEX((A1:B2,D1:E2),1,1,2) read #VALUE! and AREAS of
        a union read #VALUE! (LibreOffice: 10 and 2)."""
        if node[0] == "union":
            areas = []
            for part in node[1]:
                areas.extend(self._area_nodes(part, sheet_idx))
            return areas
        if node[0] == "name" and not (
                node[1] is None and any(
                    node[2].lower() in frame
                    for frame in self._let_env)):
            scope, entry = self._name_entry(
                node[1], node[2], sheet_idx)
            if entry is not None:
                key = (scope, node[2].lower())
                if key in self._visiting_names:
                    raise _CellError("#CIRC!")
                context = scope if scope is not None else sheet_idx
                self._visiting_names.add(key)
                try:
                    return self._area_nodes(
                        self._parse_name_ref(entry["ref"]), context)
                finally:
                    self._visiting_names.discard(key)
        return [(node, sheet_idx)]

    def _area_bounds_list(self, node, sheet_idx):
        """[(sheet, r1, c1, r2, c2)] a reference resolves
        to, or None (P51B105-F): union parts, every sheet
        of a 3D reference, a defined name, a lazy branch,
        INDIRECT 3D, or one ordinary rectangle."""
        if node[0] == "union":
            areas = []
            for part in node[1]:
                got = self._area_bounds_list(part, sheet_idx)
                if got is None:
                    return None
                areas.extend(got)
            return areas
        if node[0] == "range3d":
            lo, hi, r1, c1, r2, c2 = self._range3d_bounds(
                node, sheet_idx)
            return [(idx, r1, c1, r2, c2)
                    for idx in range(lo, hi + 1)]
        if node[0] == "call" and node[1] in (
                "IF", "IFS", "SWITCH", "CHOOSE"):
            return self._area_bounds_list(
                self._ref_branch(node, sheet_idx), sheet_idx)
        if node[0] == "call" and node[1] == "INDIRECT":
            node3d = self._indirect_3d_node(
                node[2], sheet_idx)
            if node3d is not None:
                return self._area_bounds_list(
                    node3d, sheet_idx)
            return [self._indirect_bounds(node[2], sheet_idx)]
        if node[0] == "name" and not (
                node[1] is None and any(
                    node[2].lower() in frame
                    for frame in self._let_env)):
            scope, entry = self._name_entry(
                node[1], node[2], sheet_idx)
            if entry is None:
                if self._is_table_name(node, sheet_idx):
                    return [self._table_bounds(
                        node[2], None, sheet_idx)]
                return None
            key = (scope, node[2].lower())
            if key in self._visiting_names:
                raise _CellError("#CIRC!")
            context = scope if scope is not None else sheet_idx
            self._visiting_names.add(key)
            try:
                return self._area_bounds_list(
                    self._parse_name_ref(entry["ref"]), context)
            finally:
                self._visiting_names.discard(key)
        try:
            return [self._ref_bounds(node, sheet_idx)]
        except _CellError as exc:
            if exc.code == "#VALUE!":
                return None
            raise

    def _large_aggregate(self, name, args, sheet_idx):
        """SUM/AVERAGE/MIN/MAX/COUNT/COUNTA over a
        reference too large to flatten (P51B105-F):
        SUM(Jan:Mar!A:A) is 4404 and SUM(Jan:Mar!1:1)
        3303 in Excel; the flattened 3D array broke the
        range cap and read #VALUE! here (LibreOffice
        reads #NAME? for whole-column/row 3D, verified).
        Per-sheet/per-column prefix aggregates combine,
        so error/empty semantics match a plain range.
        None when no argument is large (normal path)."""
        per_arg = []
        large = False
        for arg in args:
            try:
                areas = self._area_bounds_list(arg, sheet_idx)
            except _CellError:
                return None
            if areas is not None and sum(
                    (r2 - r1 + 1) * (c2 - c1 + 1)
                    for _i, r1, c1, r2, c2 in areas) \
                    > MAX_RANGE_CELLS:
                large = True
                per_arg.append(areas)
            else:
                per_arg.append(None)
        if not large:
            return None
        total, count, counta = 0, 0, 0
        extremes = []
        for arg, areas in zip(args, per_arg):
            if areas is None:
                if name == "COUNTA":
                    value = self.node(arg, sheet_idx)
                    counta += sum(
                        1 for v in value if v is not None) \
                        if isinstance(value, list) else 1
                    continue
                nums = self.agg_numbers(
                    [arg], sheet_idx, strict=name != "COUNT")
                total += sum(nums)
                count += len(nums)
                extremes.extend(nums)
                continue
            for idx, r1, c1, r2, c2 in areas:
                # Split a wide area into single columns so
                # each piece rides the line-prefix path.
                for col in range(c1, c2 + 1):
                    node = ("range",
                            self.wb["sheets"][idx]["name"],
                            make_ref(r1, col),
                            make_ref(r2, col))
                    if name == "COUNTA":
                        counta += self._range_aggregate(
                            "COUNTA", node, sheet_idx)
                        continue
                    if name in ("SUM", "AVERAGE"):
                        total += self._range_aggregate(
                            "SUM", node, sheet_idx)
                    if name in ("COUNT", "AVERAGE"):
                        count += self._range_aggregate(
                            "COUNT", node, sheet_idx)
                    if name in ("MIN", "MAX"):
                        try:
                            extremes.append(
                                self._range_aggregate(
                                    name, node, sheet_idx))
                        except _CellError as exc:
                            if exc.code != "#VALUE!":
                                raise
        if name == "SUM":
            return _guard(total)
        if name == "COUNT":
            return count
        if name == "COUNTA":
            return counta
        if name == "AVERAGE":
            if not count:
                raise _CellError("#DIV/0!")
            return _guard(total / count)
        if not extremes:
            raise _CellError("#VALUE!")
        return min(extremes) if name == "MIN" \
            else max(extremes)

    def _index_area(self, args, sheet_idx):
        """(area node, context, row, col|None) for INDEX
        (P51B98-F, LibreOffice-verified): the 4th argument
        picks the area (default 1, truncated; below 1 is
        #VALUE! — LO Err:502 — past the last area #REF!),
        and an omitted row, column or area reads as 0 like
        an explicit 0. P51B100-F: the 2-argument form over
        a multi-area reference reads the first area as a
        vector when that area is one row or one column
        (LibreOffice-verified: INDEX(A1~B2,1) = 1, ,2)
        #REF!, INDEX(A1:B1~D1:E1,2) = 2,
        INDEX(A1:A2~D1:D2,2) = 3); a two-dimensional
        first area still needs row and column (#VALUE!,
        as LibreOffice)."""
        if len(args) not in (2, 3, 4):
            raise _CellError("#VALUE!")
        areas = self._area_nodes(args[0], sheet_idx)
        if len(args) == 2 and len(areas) > 1:
            try:
                _idx, r1, c1, r2, c2 = self._ref_bounds(
                    areas[0][0], areas[0][1])
            except _CellError:
                pass  # value/ref form surfaces the error
            else:
                if r2 > r1 and c2 > c1:
                    raise _CellError("#VALUE!")
        area = int(_to_number(
            self.scalar(args[3], sheet_idx))) \
            if len(args) == 4 else 1
        if area < 1:
            raise _CellError("#VALUE!")
        if area > len(areas):
            raise _CellError("#REF!")
        node, context = areas[area - 1]
        bounds3d = self._resolve_range3d(node, context)
        if bounds3d is not None and bounds3d[1] > bounds3d[0]:
            # P51B105-F: INDEX over a 3D reference is
            # #REF! in LibreOffice (also with an area
            # argument); it read the first sheet here.
            raise _CellError("#REF!")
        row = int(_to_number(self.scalar(args[1], sheet_idx)))
        col = int(_to_number(
            self.scalar(args[2], sheet_idx))) \
            if len(args) >= 3 else None
        return node, context, row, col

    def _ref_branch(self, node, sheet_idx):  # noqa: PLR0911,PLR0912 — one branch per lazy shape
        """The branch node a lazy IF/IFS/SWITCH/CHOOSE picks
        (P51B99-F), mirroring evaluation exactly: same arity
        and selector errors, dead branches unread. A missing
        IF else-branch picks nothing (#VALUE! — LibreOffice
        Err:504 for ROWS(IF(FALSE,A1:B2)))."""
        name, args = node[1], node[2]
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        if name == "IF":
            if len(args) not in (2, 3):
                raise _CellError("#VALUE!")
            if _to_bool(scalar(0)):
                return args[1]
            if len(args) == 3:
                return args[2]
            raise _CellError("#VALUE!")
        if name == "IFS":
            if len(args) < 2 or len(args) % 2:
                raise _CellError("#VALUE!")
            for i in range(0, len(args), 2):
                if _to_bool(scalar(i)):
                    return args[i + 1]
            raise _CellError("#N/A")
        if name == "SWITCH":
            if len(args) < 3:
                raise _CellError("#VALUE!")
            wanted = scalar(0)
            rest = args[1:]
            for i in range(len(rest) // 2):
                if self.compare(
                        "=", wanted,
                        self.scalar(rest[2 * i], sheet_idx)):
                    return rest[2 * i + 1]
            if len(rest) % 2:
                return rest[-1]
            raise _CellError("#N/A")
        # CHOOSE
        if len(args) < 2:
            raise _CellError("#VALUE!")
        pick = int(_to_number(scalar(0)))
        if pick < 1 or pick > len(args) - 1:
            raise _CellError("#VALUE!")
        return args[pick]

    def _implicit_pick(self, bounds):  # noqa: PLR0911 — one return per range shape
        """The one cell implicit intersection picks from a
        reference (P51B102-F, LibreOffice's silent form
        verified: =A1:A3 in row 2 is 3, in row 5 #VALUE!;
        =A1:B1 in column B is 2, in column D #VALUE!;
        =Data!A1:B3 in B2 is Data!B2, in C2/B5 #VALUE!):
        a vertical range picks the formula's row, a
        horizontal range its column, a two-dimensional
        range needs both, a single cell is itself."""
        idx, r1, c1, r2, c2 = bounds
        if r1 == r2 and c1 == c2:
            return bounds
        if self.current is None:
            raise _CellError("#VALUE!")
        row, col = self.current
        if c1 == c2:
            if not r1 <= row <= r2:
                raise _CellError("#VALUE!")
            return idx, row, c1, row, c1
        if r1 == r2:
            if not c1 <= col <= c2:
                raise _CellError("#VALUE!")
            return idx, r1, col, r1, col
        if not (r1 <= row <= r2 and c1 <= col <= c2):
            raise _CellError("#VALUE!")
        return idx, row, col, row, col

    def _implicit_raw_bounds(self, node, sheet_idx):
        """Unpicked bounds when @operand points at cells —
        a range, name, INDEX/OFFSET/INDIRECT/lazy-branch
        reference, or a spill range A1# (its anchor
        footprint). Anything else is #VALUE! here and the
        caller reads the operand as a value instead; a
        reference with no intersecting cell is a separate
        #VALUE! from _implicit_pick and never falls back
        to a top-left value."""
        if node[0] == "implicit":
            return self._implicit_bounds(node[1], sheet_idx)
        if node[0] == "call" and node[1] == "SINGLE":
            if len(node[2]) != 1:
                raise _CellError("#VALUE!")
            return self._implicit_bounds(node[2][0], sheet_idx)
        if node[0] == "spill":
            return self._spill_bounds(node, sheet_idx)
        return self._ref_bounds(node, sheet_idx)

    def _implicit_bounds(self, node, sheet_idx):
        """Picked-cell bounds for @operand / SINGLE(operand),
        so ROW(@A1:A3) / ISREF(@A1:A3) / CELL of the pick
        point at the picked cell."""
        return self._implicit_pick(
            self._implicit_raw_bounds(node, sheet_idx))

    def _implicit_multi(self, node, sheet_idx):  # noqa: PLR0911,PLR0912 — one branch per operand shape
        """True when @operand resolves to a union or a 3D
        range: neither has one intersecting cell
        (LibreOffice's silent =(A1:A3,B1) and bare
        =Jan:Mar!A1 both read #VALUE!), so @ must not
        flatten them to a top-left value."""
        if node[0] in ("union", "range3d"):
            return True
        if node[0] == "implicit":
            return self._implicit_multi(node[1], sheet_idx)
        if node[0] == "call" and node[1] == "SINGLE" \
                and len(node[2]) == 1:
            return self._implicit_multi(node[2][0], sheet_idx)
        if node[0] == "call" and node[1] in (
                "IF", "IFS", "SWITCH", "CHOOSE"):
            try:
                branch = self._ref_branch(node, sheet_idx)
            except _CellError:
                return False  # evaluation reproduces it
            return self._implicit_multi(branch, sheet_idx)
        if node[0] == "name" and not (
                node[1] is None and any(
                    node[2].lower() in frame
                    for frame in self._let_env)):
            try:
                scope, entry = self._name_entry(
                    node[1], node[2], sheet_idx)
            except _CellError:
                return False
            if entry is None:
                return False
            key = (scope, node[2].lower())
            if key in self._visiting_names:
                return False
            context = scope if scope is not None else sheet_idx
            self._visiting_names.add(key)
            try:
                return self._implicit_multi(
                    self._parse_name_ref(entry["ref"]), context)
            except _CellError:
                return False
            finally:
                self._visiting_names.discard(key)
        return False

    def _implicit_value(self, node, sheet_idx):  # noqa: PLR0911,PLR0912,PLR0915 — one branch per operand shape
        """@operand / SINGLE(operand) (P51B102-F): a
        reference picks its intersecting cell (empty
        reads 0, as INDEX/OFFSET do here); a single value
        is itself; an array value picks its top-left
        (Microsoft's stated logic; LibreOffice's silent
        ={1;2;3} is 1 in rows 1, 2 and 5 alike)."""
        if self._implicit_multi(node, sheet_idx):
            raise _CellError("#VALUE!")
        if node[0] == "call" and node[1] == "IF":
            # IF scalarises its branch in plain evaluation
            # (the SUM(IF(TRUE,A1:A2)) remainder), so pick
            # from the chosen branch itself: @IF(TRUE,
            # A1:A3) is the row's cell, @IF(FALSE,A1:A3)
            # is FALSE, dead branch unread.
            if len(node[2]) not in (2, 3):
                raise _CellError("#VALUE!")
            if _to_bool(self.scalar(node[2][0], sheet_idx)):
                return self._implicit_value(
                    node[2][1], sheet_idx)
            if len(node[2]) == 3:
                return self._implicit_value(
                    node[2][2], sheet_idx)
            return False
        try:
            bounds = self._implicit_raw_bounds(node, sheet_idx)
        except _CellError as exc:
            if exc.code != "#VALUE!":
                raise
        else:
            return self._ref_value(self._implicit_pick(bounds))
        value = self.node(node, sheet_idx)
        if isinstance(value, _CellError):
            raise value
        if isinstance(value, _Lambda):
            raise _CellError("#CALC!")
        if value is _OMITTED:
            raise _CellError("#VALUE!")
        if isinstance(value, list):
            if not value:
                raise _CellError("#VALUE!")
            value = value[0]
            if isinstance(value, _CellError):
                raise value
            return 0 if value is None or value is _MISSING \
                else value
        return value

    def _range3d_bounds(self, node, sheet_idx):
        """(lo, hi, r1, c1, r2, c2) for a range3d node."""
        lo = self.sheet_index(node[1], sheet_idx)
        hi = self.sheet_index(node[2], sheet_idx)
        lo, hi = sorted((lo, hi))
        r1, c1 = parse_ref(node[3])
        r2, c2 = parse_ref(node[4])
        r1, r2 = sorted((r1, r2))
        c1, c2 = sorted((c1, c2))
        if r1 < 1 or r2 > MAX_ROWS or c1 < 1 or c2 > MAX_COLS:
            raise _CellError("#REF!")
        return lo, hi, r1, c1, r2, c2

    def _resolve_range3d(self, node, sheet_idx):
        """The range3d bounds a node resolves to — direct,
        through a defined name, or through a lazy branch —
        or None when it is not a 3D reference."""
        if node[0] == "range3d":
            return self._range3d_bounds(node, sheet_idx)
        if node[0] == "call" and node[1] == "INDIRECT":
            try:
                node3d = self._indirect_3d_node(
                    node[2], sheet_idx)
            except _CellError:
                return None
            return self._range3d_bounds(node3d, sheet_idx) \
                if node3d is not None else None
        if node[0] == "call" and node[1] in (
                "IF", "IFS", "SWITCH", "CHOOSE"):
            try:
                branch = self._ref_branch(node, sheet_idx)
            except _CellError:
                return None
            return self._resolve_range3d(branch, sheet_idx)
        if node[0] == "name" and not (
                node[1] is None and any(
                    node[2].lower() in frame
                    for frame in self._let_env)):
            scope, entry = self._name_entry(
                node[1], node[2], sheet_idx)
            if entry is None:
                return None
            key = (scope, node[2].lower())
            if key in self._visiting_names:
                return None
            context = scope if scope is not None else sheet_idx
            self._visiting_names.add(key)
            try:
                return self._resolve_range3d(
                    self._parse_name_ref(entry["ref"]), context)
            except _CellError:
                return None
            finally:
                self._visiting_names.discard(key)
        return None

    def _ref_bounds(self, node, sheet_idx):  # noqa: PLR0911,PLR0912,PLR0915 — one branch per reference shape
        """(sheet, r1, c1, r2, c2) for a reference-shaped node —
        a ref/range, or OFFSET/INDIRECT/INDEX producing one —
        without reading the cells. Anything else is #VALUE!;
        a reference outside the sheet is #REF!. Dynamic
        references only ever point inside this workbook."""
        if node[0] == "ref":
            idx = self.sheet_index(node[1], sheet_idx)
            row, col = parse_ref(node[2])
            if not (1 <= row <= MAX_ROWS and 1 <= col <= MAX_COLS):
                raise _CellError("#REF!")
            return idx, row, col, row, col
        if node[0] == "range":
            return self._range_bounds(node, sheet_idx)
        if node[0] == "range3d":
            # P51B105-F: a 3D reference is a reference
            # (LibreOffice ISREF(Jan:Mar!A1) TRUE,
            # AREAS 1, ROW/COLUMN/CELL("address") read the
            # first sheet's rectangle); it read
            # FALSE/#VALUE!/#REF! here. INDEX/OFFSET over
            # it stay refused in their own paths below.
            lo, _hi, r1, c1, r2, c2 = self._range3d_bounds(
                node, sheet_idx)
            return lo, r1, c1, r2, c2
        if node[0] == "table":
            return self._table_bounds(node[1], node[2], sheet_idx)
        if node[0] == "spill":
            # P51B103-F: a spill reference points at its
            # footprint cells (ROW/ISREF/OFFSET/… of A1#).
            return self._spill_bounds(node, sheet_idx)
        if node[0] == "rangeof":
            # P51B103-F: A1#:A3 spans both operands; a
            # cross-sheet span is not one rectangle.
            a = self._ref_bounds(node[1], sheet_idx)
            b = self._ref_bounds(node[2], sheet_idx)
            if a[0] != b[0]:
                raise _CellError("#REF!")
            return (a[0], min(a[1], b[1]), min(a[2], b[2]),
                    max(a[3], b[3]), max(a[4], b[4]))
        if node[0] == "implicit" or (
                node[0] == "call" and node[1] == "SINGLE"):
            # P51B102-F: the pick is a single-cell
            # reference (ROW/ISREF/CELL/ROWS of it);
            # a value operand is #VALUE! here, so
            # ISREF(@{1;2}) stays FALSE.
            operand = node[1] if node[0] == "implicit" \
                else node[2][0] if len(node[2]) == 1 else None
            if operand is None or self._implicit_multi(
                    operand, sheet_idx):
                raise _CellError("#VALUE!")
            return self._implicit_bounds(operand, sheet_idx)
        if node[0] == "isect":
            # P51B94-F overlap; disjoint or cross-sheet is
            # #NULL! (Excel/LibreOffice), never #VALUE!.
            a = self._ref_bounds(node[1], sheet_idx)
            b = self._ref_bounds(node[2], sheet_idx)
            if a[0] != b[0]:
                raise _CellError("#NULL!")
            r1, c1 = max(a[1], b[1]), max(a[2], b[2])
            r2, c2 = min(a[3], b[3]), min(a[4], b[4])
            if r1 > r2 or c1 > c2:
                raise _CellError("#NULL!")
            return a[0], r1, c1, r2, c2
        if node[0] == "name":
            # A defined name that points at cells is a reference
            # (ROW(Prices), OFFSET(Prices,...), ISREF(TaxRate));
            # a LET variable or a constant name is not.
            if node[1] is None and any(
                    node[2].lower() in frame
                    for frame in self._let_env):
                raise _CellError("#VALUE!")
            scope, entry = self._name_entry(
                node[1], node[2], sheet_idx)
            if entry is None:
                if self._is_table_name(node, sheet_idx):
                    return self._table_bounds(
                        node[2], None, sheet_idx)
                raise _CellError("#NAME?")
            context = scope if scope is not None else sheet_idx
            key = (scope, node[2].lower())
            if key in self._visiting_names:
                raise _CellError("#CIRC!")
            self._visiting_names.add(key)
            try:
                return self._ref_bounds(
                    self._parse_name_ref(entry["ref"]), context)
            finally:
                self._visiting_names.discard(key)
        if node[0] == "call" and node[1] == "OFFSET":
            return self._offset_bounds(node[2], sheet_idx)
        if node[0] == "call" and node[1] == "INDIRECT":
            return self._indirect_bounds(node[2], sheet_idx)
        if node[0] == "call" and node[1] in (
                "IF", "IFS", "SWITCH", "CHOOSE"):
            # P51B99-F: a lazy branch that picks a reference
            # is a reference (LibreOffice-verified:
            # ISREF(IF(TRUE,A1,B1)) and ISREF(CHOOSE(1,A1))
            # are TRUE, ROW(CHOOSE(2,A1,B2)) is 2,
            # CELL("address",IF(TRUE,B2,A1)) is $B$2); before,
            # every such form read #VALUE!/FALSE here. The
            # dead branch is never read, as in evaluation.
            return self._ref_bounds(
                self._ref_branch(node, sheet_idx), sheet_idx)
        if node[0] == "call" and node[1] == "INDEX":
            # P51B98-F: the area argument picks the union
            # part, so ROW/COLUMN/CELL of a multi-area
            # INDEX point at the picked area's cells.
            area_node, context, row, col = self._index_area(
                node[2], sheet_idx)
            idx, r1, c1, r2, c2 = self._ref_bounds(
                area_node, context)
            rows, cols = r2 - r1 + 1, c2 - c1 + 1
            if col is None:
                if rows == 1 and cols > 1:
                    row, col = 1, row
                elif cols == 1:
                    col = 1
                else:
                    col = 0
            if row < 0 or col < 0:
                # LibreOffice Err:502 (verified), as the
                # value form; past the area stays #REF!.
                raise _CellError("#VALUE!")
            if row > rows or col > cols:
                raise _CellError("#REF!")
            return (idx,
                    r1 if row == 0 else r1 + row - 1,
                    c1 if col == 0 else c1 + col - 1,
                    r2 if row == 0 else r1 + row - 1,
                    c2 if col == 0 else c1 + col - 1)
        raise _CellError("#VALUE!")

    def _offset_bounds(self, args, sheet_idx):
        if not 3 <= len(args) <= 5:
            raise _CellError("#VALUE!")
        bounds3d = self._resolve_range3d(args[0], sheet_idx)
        if (bounds3d is not None
                and bounds3d[1] > bounds3d[0]) or \
                len(self._area_nodes(args[0], sheet_idx)) > 1:
            # P51B105-F: OFFSET over a union/3D reference
            # is #VALUE! in LibreOffice; a 3D base read
            # the first sheet here once _ref_bounds
            # learned range3d.
            raise _CellError("#VALUE!")
        idx, r1, c1, r2, c2 = self._ref_bounds(args[0], sheet_idx)
        num = lambda i: int(_to_number(  # noqa: E731
            self.scalar(args[i], sheet_idx)))
        top, left = r1 + num(1), c1 + num(2)
        height = num(3) if len(args) >= 4 else r2 - r1 + 1
        width = num(4) if len(args) == 5 else c2 - c1 + 1
        if height < 1 or width < 1:
            raise _CellError("#REF!")
        if height * width > MAX_RANGE_CELLS:
            raise _CellError("#VALUE!")
        if top < 1 or top + height - 1 > MAX_ROWS \
                or left < 1 or left + width - 1 > MAX_COLS:
            raise _CellError("#REF!")
        return idx, top, left, top + height - 1, left + width - 1

    def _indirect_3d_node(self, args, sheet_idx):
        """The range3d node INDIRECT("Jan:Mar!A1") names
        (P51B105-F), or None. SUM(INDIRECT("Jan:Mar!A1"))
        is 1101 in LibreOffice; it read #REF! here
        because a colon in the sheet part was refused.
        Whole-column/row tails ride the same node."""
        if len(args) not in (1, 2):
            return None
        try:
            text = _to_text(
                self.scalar(args[0], sheet_idx)).strip()
            a1 = _to_bool(self.scalar(args[1], sheet_idx)) \
                if len(args) == 2 else True
        except _CellError:
            return None
        if not a1 or any(mark in text
                         for mark in ("[", "]", "://", "\\")):
            return None
        quoted = re.fullmatch(
            r"'((?:[^']|'')+):((?:[^']|'')+)'!(.+)",
            text, re.DOTALL)
        plain = re.fullmatch(
            r"([^\s!:'\"]+):([^\s!:'\"]+)!(.+)", text,
            re.DOTALL)
        match = quoted or plain
        if not match:
            return None
        first = match.group(1).replace("''", "'")
        second = match.group(2).replace("''", "'")
        rest = match.group(3).strip()
        whole = re.fullmatch(
            r"\$?([A-Za-z]{1,3}):\$?([A-Za-z]{1,3})", rest)
        if whole:
            cols = [letters_to_col(whole.group(i))
                    for i in (1, 2)]
            if not all(1 <= c <= MAX_COLS for c in cols):
                raise _CellError("#REF!")
            return ("range3d", first, second,
                    f"{col_to_letters(cols[0])}1",
                    f"{col_to_letters(cols[1])}{MAX_ROWS}")
        whole = re.fullmatch(r"\$?(\d{1,7}):\$?(\d{1,7})", rest)
        if whole:
            rows = [int(whole.group(i)) for i in (1, 2)]
            if not all(1 <= r <= MAX_ROWS for r in rows):
                raise _CellError("#REF!")
            return ("range3d", first, second, f"A{rows[0]}",
                    f"{col_to_letters(MAX_COLS)}{rows[1]}")
        cell = re.fullmatch(
            r"\$?[A-Za-z]{1,3}\$?\d{1,7}"
            r"(?::\$?[A-Za-z]{1,3}\$?\d{1,7})?", rest)
        if not cell:
            return None
        start, _, end = rest.partition(":")
        return ("range3d", first, second, start, end or start)

    def _indirect_bounds(self, args, sheet_idx):  # noqa: PLR0912 — one branch per address shape
        if len(args) not in (1, 2):
            raise _CellError("#VALUE!")
        node3d = self._indirect_3d_node(args, sheet_idx)
        if node3d is not None:
            return self._ref_bounds(node3d, sheet_idx)
        text = _to_text(self.scalar(args[0], sheet_idx)).strip()
        a1 = _to_bool(self.scalar(args[1], sheet_idx)) \
            if len(args) == 2 else True
        # INDIRECT("Sales[Qty]") (P51B104-F): a structured
        # reference, before the bracket refusal below.
        table_match = re.fullmatch(
            r"([^\W\d_][\w.]*)\[(.*)\]", text, re.DOTALL) \
            if a1 else None
        if table_match and table_match.group(1).lower() \
                in self._tables:
            return self._table_bounds(
                table_match.group(1), table_match.group(2),
                sheet_idx)
        # Another file, a URL or a path is never opened.
        if not text or any(mark in text
                           for mark in ("[", "]", "://", "\\")):
            raise _CellError("#REF!")
        sheet, rest = None, text
        quoted = re.match(r"^'((?:[^']|'')+)'!(.+)$", text,
                          re.DOTALL)
        if quoted:
            sheet = quoted.group(1).replace("''", "'")
            rest = quoted.group(2)
        elif "!" in text:
            sheet, rest = text.split("!", 1)
            sheet = sheet.strip()
            if not sheet or "/" in sheet or ":" in sheet:
                raise _CellError("#REF!")
        # INDIRECT("TaxRate") / INDIRECT("Data!Prices")
        # (P32-OFFICE): a defined name that points at cells.
        # An unknown name is #REF!, as in Excel.
        if a1 and _valid_defined_name(rest.strip()) is not None:
            try:
                return self._ref_bounds(
                    ("name", sheet, rest.strip()), sheet_idx)
            except _CellError as exc:
                if exc.code in ("#NAME?", "#VALUE!"):
                    raise _CellError("#REF!") from None
                raise
        idx = self.sheet_index(sheet, sheet_idx)
        # The far corner may repeat the sheet (Sheet!A1:Sheet!B2).
        rest = re.sub(r":(?:'[^']+'|[A-Za-z_][\w.]*)!", ":", rest)
        if a1:
            whole = re.fullmatch(
                r"\$?([A-Za-z]{1,3}):\$?([A-Za-z]{1,3})", rest)
            if whole:  # INDIRECT("A:A") (P51B93-F)
                c1, c2 = (letters_to_col(whole.group(i))
                          for i in (1, 2))
                if not all(1 <= c <= MAX_COLS for c in (c1, c2)):
                    raise _CellError("#REF!")
                return idx, 1, min(c1, c2), MAX_ROWS, max(c1, c2)
            whole = re.fullmatch(r"\$?(\d{1,7}):\$?(\d{1,7})",
                                 rest)
            if whole:  # INDIRECT("1:1")
                r1, r2 = int(whole.group(1)), int(whole.group(2))
                if not all(1 <= r <= MAX_ROWS for r in (r1, r2)):
                    raise _CellError("#REF!")
                return idx, min(r1, r2), 1, max(r1, r2), MAX_COLS
            spill = re.fullmatch(
                r"\$?([A-Za-z]{1,3})\$?(\d{1,7})#"
                r"(?::\$?([A-Za-z]{1,3})\$?(\d{1,7}))?", rest)
            if spill:
                # P51B103-F: INDIRECT("A1#") (and "A1#:A3")
                # reads the spill range, as Excel does; it
                # read #REF! before.
                bounds = self._spill_bounds(
                    ("spill", sheet,
                     f"{spill.group(1)}{spill.group(2)}"),
                    sheet_idx)
                if not spill.group(3):
                    return bounds
                r2, c2 = int(spill.group(4)), \
                    letters_to_col(spill.group(3))
                if not (1 <= r2 <= MAX_ROWS
                        and 1 <= c2 <= MAX_COLS):
                    raise _CellError("#REF!")
                return (bounds[0], min(bounds[1], r2),
                        min(bounds[2], c2),
                        max(bounds[3], r2),
                        max(bounds[4], c2))
            match = re.fullmatch(
                r"\$?([A-Za-z]{1,3})\$?(\d{1,7})"
                r"(?::\$?([A-Za-z]{1,3})\$?(\d{1,7}))?", rest)
            if not match:
                raise _CellError("#REF!")
            r1, c1 = int(match.group(2)), \
                letters_to_col(match.group(1))
            r2 = int(match.group(4)) if match.group(4) else r1
            c2 = letters_to_col(match.group(3)) \
                if match.group(3) else c1
        else:
            def corner(part):
                found = re.fullmatch(
                    r"R(\d+|\[(-?\d+)\])?C(\d+|\[(-?\d+)\])?",
                    part, re.IGNORECASE)
                if not found or self.current is None and (
                        found.group(2) is not None
                        or found.group(4) is not None
                        or found.group(1) is None
                        or found.group(3) is None):
                    raise _CellError("#REF!")
                row = int(found.group(1)) if found.group(1) \
                    and found.group(2) is None else \
                    self.current[0] + int(found.group(2) or 0)
                col = int(found.group(3)) if found.group(3) \
                    and found.group(4) is None else \
                    self.current[1] + int(found.group(4) or 0)
                return row, col

            if rest.endswith("#"):
                # P51B103-F: INDIRECT("R1C1#",FALSE).
                r1, c1 = corner(rest[:-1])
                return self._spill_bounds(
                    ("spill", sheet, make_ref(r1, c1)),
                    sheet_idx)
            parts = rest.split(":")
            if len(parts) > 2:
                raise _CellError("#REF!")
            r1, c1 = corner(parts[0])
            r2, c2 = corner(parts[1]) if len(parts) == 2 \
                else (r1, c1)
        r1, r2 = sorted((r1, r2))
        c1, c2 = sorted((c1, c2))
        if r1 < 1 or r2 > MAX_ROWS or c1 < 1 or c2 > MAX_COLS:
            raise _CellError("#REF!")
        if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS:
            raise _CellError("#VALUE!")
        return idx, r1, c1, r2, c2

    def _ref_value(self, bounds):
        idx, r1, c1, r2, c2 = bounds
        if r1 == r2 and c1 == c2:
            value = self.cell_value(idx, make_ref(r1, c1))
            return 0 if value is None else value
        return _Array(
            [self.cell_value(idx, make_ref(r, c))
             for r in range(r1, r2 + 1)
             for c in range(c1, c2 + 1)],
            r2 - r1 + 1, c2 - c1 + 1)

    def _reference_call(self, name, args, sheet_idx):  # noqa: PLR0911,PLR0912 — one branch per reference shape
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731
        if name == "OFFSET":
            return self._ref_value(
                self._offset_bounds(args, sheet_idx))
        if name == "INDIRECT":
            node3d = self._indirect_3d_node(args, sheet_idx)
            if node3d is not None:
                return self.node(node3d, sheet_idx)
            return self._ref_value(
                self._indirect_bounds(args, sheet_idx))
        if name == "ISREF":
            if len(args) != 1:
                raise _CellError("#VALUE!")
            # P51B99-F: a multi-area union is a reference
            # (LibreOffice ISREF((A1:B2,D1:E2)) is TRUE, also
            # through a defined name); every area must point
            # at cells, so (A1:B2,5) stays FALSE. A lazy
            # branch picking a union counts the same way.
            def is_ref(node, context):
                areas = self._area_nodes(node, context)
                if len(areas) > 1:
                    return all(is_ref(part, part_context)
                               for part, part_context in areas)
                if node[0] == "call" and node[1] in (
                        "IF", "IFS", "SWITCH", "CHOOSE"):
                    return is_ref(
                        self._ref_branch(node, context), context)
                self._ref_bounds(node, context)
                return True
            try:
                return is_ref(args[0], sheet_idx)
            except _CellError:
                return False
        if name in ("ROWS", "COLUMNS"):
            if len(args) != 1:
                raise _CellError("#VALUE!")
            # P51B99-F (LibreOffice-verified, XLSX and ODS):
            # a multi-area union has no single shape —
            # ROWS/COLUMNS((A1:B2,D1:E2)) is Err:504, here
            # #VALUE!; before, the flattened union read
            # 8 rows x 1 column, a silently wrong shape. A
            # plain scalar is likewise Err:504 (ROWS(5),
            # ROWS("x"), ROWS(A1+1), a scalar defined name),
            # never 1; an array value keeps its shape.
            if len(self._area_nodes(args[0], sheet_idx)) > 1:
                raise _CellError("#VALUE!")
            bounds3d = self._resolve_range3d(args[0], sheet_idx)
            if bounds3d is not None:
                # P51B105-F (LibreOffice-verified):
                # ROWS(Jan:Mar!A1:B2) is 6 and COLUMNS is
                # 6 — each dimension times the sheet
                # count; ROWS(Jan:Mar!A1:A2) 6, COLUMNS 3.
                # It read the flattened 12x1 here.
                lo, hi, r1, c1, r2, c2 = bounds3d
                sheets = hi - lo + 1
                return (r2 - r1 + 1) * sheets \
                    if name == "ROWS" else (c2 - c1 + 1) * sheets
            try:
                _idx, r1, c1, r2, c2 = self._ref_bounds(
                    args[0], sheet_idx)
                return r2 - r1 + 1 if name == "ROWS" \
                    else c2 - c1 + 1
            except _CellError as exc:
                if exc.code != "#VALUE!":
                    raise
            value = self.node(args[0], sheet_idx)
            if isinstance(value, _Array):
                grid = value.grid()
            elif isinstance(value, list):
                grid = [value]
            else:
                raise _CellError("#VALUE!")
            return len(grid) if name == "ROWS" \
                else len(grid[0]) if grid else 0
        # ADDRESS(row, col, [abs], [a1], [sheet])
        if not 2 <= len(args) <= 5:
            raise _CellError("#VALUE!")
        row, col = int(num(0)), int(num(1))
        if not (1 <= row <= MAX_ROWS and 1 <= col <= MAX_COLS):
            raise _CellError("#REF!")
        absolute = int(num(2)) if len(args) >= 3 else 1
        a1 = _to_bool(scalar(3)) if len(args) >= 4 else True
        if absolute not in (1, 2, 3, 4):
            raise _CellError("#VALUE!")
        if a1:
            text = (f"{'$' if absolute in (1, 3) else ''}"
                    f"{col_to_letters(col)}"
                    f"{'$' if absolute in (1, 2) else ''}{row}")
        else:
            row_text = f"R{row}" if absolute in (1, 2) \
                else f"R[{row}]"
            col_text = f"C{col}" if absolute in (1, 3) \
                else f"C[{col}]"
            text = row_text + col_text
        if len(args) == 5:
            sheet = _to_text(scalar(4))
            if sheet:
                prefix = sheet if re.fullmatch(
                    r"[A-Za-z_][A-Za-z0-9_.]*", sheet) else \
                    "'" + sheet.replace("'", "''") + "'"
                text = f"{prefix}!{text}"
        return text

    # ---- P31-OFFICE financial family ----
    def _financial_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per financial shape
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: float(_to_number(scalar(i)))  # noqa: E731

        def opt(i, default=0.0):
            return num(i) if len(args) > i else default

        def annuity(rate, nper, pmt, pv, fv, kind):  # noqa: PLR0913,PLR0917 — the annuity identity
            # pv*(1+r)^n + pmt*(1+r*type)*((1+r)^n-1)/r + fv = 0
            if rate == 0:
                return pv + pmt * nper + fv
            factor = (1 + rate) ** nper
            return pv * factor + pmt * (1 + rate * kind) \
                * (factor - 1) / rate + fv

        try:
            if name in ("PMT", "PV", "FV", "NPER"):
                if not 3 <= len(args) <= 5:
                    raise _CellError("#VALUE!")
                rate = num(0)
                if name == "PMT":
                    nper, pv, fv, kind = num(1), num(2), \
                        opt(3), opt(4)
                    if nper == 0:
                        raise _CellError("#DIV/0!")
                    if rate == 0:
                        return _guard(-(pv + fv) / nper)
                    factor = (1 + rate) ** nper
                    return _guard(-(pv * factor + fv) * rate
                                  / (factor - 1)
                                  / (1 + rate * kind))
                if name == "PV":
                    nper, pmt, fv, kind = num(1), num(2), \
                        opt(3), opt(4)
                    if rate == 0:
                        return _guard(-(fv + pmt * nper))
                    factor = (1 + rate) ** nper
                    return _guard(-(fv + pmt * (1 + rate * kind)
                                    * (factor - 1) / rate)
                                  / factor)
                if name == "FV":
                    nper, pmt, pv, kind = num(1), num(2), \
                        num(3) if len(args) > 3 else 0.0, opt(4)
                    if rate == 0:
                        return _guard(-(pv + pmt * nper))
                    factor = (1 + rate) ** nper
                    return _guard(-(pv * factor
                                    + pmt * (1 + rate * kind)
                                    * (factor - 1) / rate))
                # NPER(rate, pmt, pv, [fv], [type])
                pmt, pv, fv, kind = num(1), num(2), opt(3), opt(4)
                if rate == 0:
                    if pmt == 0:
                        raise _CellError("#DIV/0!")
                    return _guard(-(pv + fv) / pmt)
                top = pmt * (1 + rate * kind) / rate - fv
                bottom = pv + pmt * (1 + rate * kind) / rate
                if bottom == 0 or top / bottom <= 0:
                    raise _CellError("#NUM!")
                return _guard(math.log(top / bottom)
                              / math.log(1 + rate))
            if name in ("IPMT", "PPMT"):
                if not 4 <= len(args) <= 6:
                    raise _CellError("#VALUE!")
                rate, per, nper, pv = num(0), num(1), num(2), num(3)
                fv, kind = opt(4), opt(5)
                if per < 1 or per > nper:
                    raise _CellError("#NUM!")
                pmt = self._financial_call(
                    "PMT", [args[0], args[2], args[3]]
                    + args[4:], sheet_idx)
                if rate == 0 or (kind == 1 and per == 1):
                    # A type-1 first payment falls at the
                    # start of the first period, so it
                    # carries no interest (P39-OFFICE fix,
                    # verified in LibreOffice; the identity
                    # below charged pv*rate/(1+rate)).
                    interest = 0.0
                else:
                    factor = (1 + rate) ** (per - 1)
                    interest = -(pv * factor
                                 + pmt * (1 + rate * kind)
                                 * (factor - 1) / rate) \
                        * rate / (1 + rate * kind)
                return _guard(interest if name == "IPMT"
                              else pmt - interest)
            if name == "RATE":
                if not 3 <= len(args) <= 6:
                    raise _CellError("#VALUE!")
                nper, pmt, pv = num(0), num(1), num(2)
                fv, kind = opt(3), opt(4)
                guess = opt(5, 0.1)
                rate = guess
                for _ in range(100):
                    value = annuity(rate, nper, pmt, pv, fv, kind)
                    if abs(value) < 1e-10:
                        return _guard(rate)
                    step = 1e-7
                    slope = (annuity(rate + step, nper, pmt, pv,
                                     fv, kind) - value) / step
                    if slope == 0:
                        break
                    rate -= value / slope
                    if rate <= -1 or not math.isfinite(rate):
                        break
                if abs(annuity(rate, nper, pmt, pv, fv, kind)) \
                        < 1e-6:
                    return _guard(rate)
                raise _CellError("#NUM!")
            if name == "NPV":
                if len(args) < 2:
                    raise _CellError("#VALUE!")
                rate = num(0)
                values = [n for v in self.flat(args[1:], sheet_idx)
                          if (n := _agg_number(v)) is not None]
                return _guard(sum(
                    v / (1 + rate) ** (i + 1)
                    for i, v in enumerate(values)))
            if name in ("IRR", "XIRR"):
                if name == "IRR":
                    if len(args) not in (1, 2):
                        raise _CellError("#VALUE!")
                    values = [float(n) for v in
                              self.flat(args[:1], sheet_idx)
                              if (n := _agg_number(v)) is not None]
                    spans = [float(i) for i in range(len(values))]
                    guess = num(1) if len(args) == 2 else 0.1
                else:
                    if len(args) not in (2, 3):
                        raise _CellError("#VALUE!")
                    values, spans = self._dated_cashflows(
                        args, sheet_idx)
                    guess = num(2) if len(args) == 3 else 0.1
                if not any(v > 0 for v in values) \
                        or not any(v < 0 for v in values):
                    raise _CellError("#NUM!")
                return _guard(self._solve_rate(
                    values, spans, guess))
            if name == "XNPV":
                if len(args) != 3:
                    raise _CellError("#VALUE!")
                values, spans = self._dated_cashflows(
                    args[1:], sheet_idx)
                rate = num(0)
                return _guard(sum(
                    v / (1 + rate) ** span
                    for v, span in zip(values, spans,
                                       strict=True)))
            if name in ("EFFECT", "NOMINAL"):
                # EFFECT/NOMINAL (P38-OFFICE), verified in
                # LibreOffice 24.2.7.2: periods truncate,
                # a negative rate or fewer than one period
                # is #NUM! (LibreOffice Err:502); a zero
                # EFFECT rate is honestly 0.
                if len(args) != 2:
                    raise _CellError("#VALUE!")
                rate, periods = num(0), int(num(1))
                if periods < 1 or rate < 0 \
                        or (name == "NOMINAL" and rate == 0):
                    raise _CellError("#NUM!")
                if name == "EFFECT":
                    return _guard(
                        (1 + rate / periods) ** periods - 1)
                return _guard(periods
                              * ((1 + rate) ** (1 / periods)
                                 - 1))
            if name == "MIRR":
                # MIRR(values, finance, reinvest) (P38-OFFICE):
                # positives compound forward at the reinvest
                # rate, negatives discount back at the finance
                # rate, over n-1 periods. No positive or no
                # negative flow is #DIV/0! (Excel; LibreOffice
                # Err:502); a rate at or below -100% is #NUM!.
                if len(args) != 3:
                    raise _CellError("#VALUE!")
                finance, reinvest = num(1), num(2)
                if finance <= -1 or reinvest <= -1:
                    raise _CellError("#NUM!")
                values = [float(n) for v in
                          self.flat(args[:1], sheet_idx)
                          if (n := _agg_number(v)) is not None]
                if not any(v > 0 for v in values) \
                        or not any(v < 0 for v in values):
                    raise _CellError("#DIV/0!")
                last = len(values) - 1
                future = sum(
                    v * (1 + reinvest) ** (last - i)
                    for i, v in enumerate(values) if v > 0)
                present = sum(
                    v / (1 + finance) ** i
                    for i, v in enumerate(values) if v < 0)
                return _guard(
                    (future / -present) ** (1 / last) - 1)
            if name in ("DOLLARDE", "DOLLARFR"):
                # Fractional-price conversion (P39-OFFICE),
                # Excel's formula verified in LibreOffice:
                # the digits are ceil(log10(fraction)), so
                # 1.02 in sixteenths is 1 + 2/16. A zero
                # fraction is #DIV/0!, negative #NUM!
                # (LibreOffice spells both #VALUE!).
                if len(args) != 2:
                    raise _CellError("#VALUE!")
                value, fraction = num(0), num(1)
                if fraction < 0:
                    raise _CellError("#NUM!")
                fraction = int(fraction)
                if fraction == 0:
                    raise _CellError("#DIV/0!")
                digits = math.ceil(math.log10(fraction)) \
                    if fraction > 1 else 0
                whole = math.floor(abs(value))
                part = abs(value) - whole
                if name == "DOLLARDE":
                    result = whole + part * 10 ** digits \
                        / fraction
                else:
                    result = whole + part * fraction \
                        / 10 ** digits
                return _guard(math.copysign(result, value))
            if name == "FVSCHEDULE":
                if len(args) != 2:
                    raise _CellError("#VALUE!")
                result = num(0)
                for rate in [float(n) for v in
                             self.flat(args[1:], sheet_idx)
                             if (n := _agg_number(v))
                             is not None]:
                    result = _guard(result * (1 + rate))
                return result
            if name in ("CUMIPMT", "CUMPRINC"):
                # Cumulative interest/principal between two
                # periods (P39-OFFICE), closed form over the
                # IPMT identity so a huge span never loops.
                # Bad rate/periods/type is #NUM! (Excel;
                # LibreOffice #VALUE!, verified).
                if len(args) != 6:
                    raise _CellError("#VALUE!")
                rate = num(0)
                nper, pv = int(num(1)), num(2)
                start, end = int(num(3)), int(num(4))
                kind = int(num(5))
                if rate <= 0 or nper <= 0 or start < 1 \
                        or end < start or end > nper \
                        or kind not in (0, 1):
                    raise _CellError("#NUM!")
                q = 1 + rate
                # The type-0 payment; a type-1 payment is
                # this divided by (1 + rate), which the
                # IPMT identity below already carries.
                pmt = -(pv * q ** nper) * rate \
                    / (q ** nper - 1) / (1 + rate * kind)
                # IPMT(per) = -((pv + C) q^(per-1) - C)
                #             * rate / (1 + rate*kind),
                # C = pmt (1 + rate*kind) / rate.
                c_term = pmt * (1 + rate * kind) / rate
                span = end - start + 1
                geometric = q ** (start - 1) \
                    * (q ** span - 1) / rate
                interest = -((pv + c_term) * geometric
                             - c_term * span) * rate \
                    / (1 + rate * kind)
                if kind == 1 and start == 1:
                    # The identity charges interest on the
                    # first type-1 payment; it carries
                    # none (see IPMT above).
                    interest += pv * rate / (1 + rate)
                return _guard(interest if name == "CUMIPMT"
                              else span * pmt - interest)
            if name == "ISPMT":
                if len(args) != 4:
                    raise _CellError("#VALUE!")
                rate, per, nper, pv = (num(0), num(1),
                                       num(2), num(3))
                if nper == 0:
                    raise _CellError("#DIV/0!")
                return _guard(pv * rate * (per / nper - 1))
            if name in ("PDURATION", "RRI"):
                # PDURATION/RRI (P39-OFFICE) ride _xlfn. in
                # XLSX and bare in ODS (verified); a bad
                # rate/period/value is #NUM! (Excel;
                # LibreOffice #VALUE! for some, verified).
                if len(args) != 3:
                    raise _CellError("#VALUE!")
                if name == "PDURATION":
                    rate, pv, fv = num(0), num(1), num(2)
                    if rate <= 0 or pv <= 0 or fv <= 0:
                        raise _CellError("#NUM!")
                    return _guard(
                        (math.log(fv) - math.log(pv))
                        / math.log(1 + rate))
                nper, pv, fv = num(0), num(1), num(2)
                if nper <= 0 or pv <= 0 or fv < 0:
                    raise _CellError("#NUM!")
                return _guard((fv / pv) ** (1 / nper) - 1)
            if name == "DB":
                # Fixed-declining-balance (P39-OFFICE): the
                # rate rounds to three decimals, the first
                # period prorates by month, and a short
                # first year leaves a life+1th period.
                if len(args) not in (4, 5):
                    raise _CellError("#VALUE!")
                cost, salvage = num(0), num(1)
                life, per = int(num(2)), int(num(3))
                month = int(num(4)) if len(args) == 5 else 12
                if cost < 0 or salvage < 0 or life <= 0 \
                        or per < 1 or not 1 <= month <= 12 \
                        or per > life + (month < 12):
                    raise _CellError("#NUM!")
                if cost == 0:
                    return 0
                rate = _round_half_away(
                    1 - (salvage / cost) ** (1 / life), 3)
                accumulated = 0.0
                result = 0.0
                for period in range(1, per + 1):
                    if period == 1:
                        result = cost * rate * month / 12
                    elif period == life + 1:
                        result = (cost - accumulated) * rate \
                            * (12 - month) / 12
                    else:
                        result = (cost - accumulated) * rate
                    accumulated += result
                return _guard(result)
            if name == "VDB":
                # Variable declining balance (P39-OFFICE):
                # declining at factor/life, switching to
                # straight-line when that is larger (unless
                # no_switch), never below salvage; start
                # and end may fall inside a period and
                # prorate it. Bad shapes are #NUM! (Excel;
                # LibreOffice #VALUE!, verified).
                if len(args) not in (5, 6, 7):
                    raise _CellError("#VALUE!")
                cost, salvage, life = num(0), num(1), num(2)
                start, end = num(3), num(4)
                factor = opt(5, 2.0)
                no_switch = len(args) == 7 \
                    and _to_bool(scalar(6))
                if cost < 0 or salvage < 0 or life <= 0 \
                        or start < 0 or end < start \
                        or end > life or factor <= 0 \
                        or end - start > 1_000_000:
                    raise _CellError("#NUM!")
                book = cost
                total = 0.0
                period = 0
                while period < end:
                    declining = book * factor / life
                    straight = (book - salvage) \
                        / (life - period)
                    depreciation = declining if no_switch \
                        or declining >= straight \
                        else straight
                    depreciation = min(
                        depreciation, book - salvage)
                    depreciation = max(depreciation, 0.0)
                    overlap = min(end, period + 1) \
                        - max(start, period)
                    if overlap > 0:
                        total += depreciation * overlap
                    book -= depreciation
                    period += 1
                return _guard(total)
            if name in ("DISC", "INTRATE", "RECEIVED",
                        "TBILLEQ", "TBILLPRICE",
                        "TBILLYIELD"):
                # Discount securities (P39-OFFICE). DISC /
                # INTRATE / RECEIVED divide by the basis
                # year fraction; basis 1 counts actual
                # days over the settlement year's length
                # (verified against LibreOffice across
                # year ends, where it differs from
                # YEARFRAC basis 1). TBILL* count actual
                # days to maturity, Excel's documented
                # DSM — LibreOffice instead counts
                # DAYS360+1 there (verified), so values
                # differ where those counts differ; Excel
                # wins, as with error codes (#NUM! here,
                # LibreOffice #VALUE!). LibreOffice's
                # INTRATE/RECEIVED also count some
                # February spans a day differently from
                # its own DISC (verified); Sangam keeps
                # the one documented B/DSM count.
                settle = _as_date(scalar(0))
                maturity = _as_date(scalar(1))
                if name.startswith("TBILL"):
                    if len(args) != 3:
                        raise _CellError("#VALUE!")
                    days = (maturity - settle).days
                    if days <= 0 or maturity > _add_months(
                            settle, 12):
                        raise _CellError("#NUM!")
                    if name == "TBILLYIELD":
                        price = num(2)
                        if price <= 0:
                            raise _CellError("#NUM!")
                        return _guard((100 - price) / price
                                      * 360 / days)
                    discount = num(2)
                    if discount <= 0:
                        raise _CellError("#NUM!")
                    if name == "TBILLPRICE":
                        return _guard(100 * (
                            1 - discount * days / 360))
                    denominator = 360 - discount * days
                    if denominator <= 0:
                        raise _CellError("#NUM!")
                    return _guard(365 * discount
                                  / denominator)
                if len(args) not in (4, 5):
                    raise _CellError("#VALUE!")
                basis = int(num(4)) if len(args) == 5 else 0
                if basis not in (0, 1, 2, 3, 4) \
                        or maturity <= settle:
                    raise _CellError("#NUM!")
                if basis == 1:
                    leap = settle.year % 4 == 0 and (
                        settle.year % 100 != 0
                        or settle.year % 400 == 0)
                    fraction = (maturity - settle).days \
                        / (366 if leap else 365)
                else:
                    fraction = _yearfrac(
                        settle, maturity, basis)
                if fraction <= 0:
                    raise _CellError("#NUM!")
                if name == "DISC":
                    price, redemption = num(2), num(3)
                    if price <= 0 or redemption <= 0:
                        raise _CellError("#NUM!")
                    return _guard((redemption - price)
                                  / redemption / fraction)
                if name == "INTRATE":
                    invested, redemption = num(2), num(3)
                    if invested <= 0 or redemption <= 0:
                        raise _CellError("#NUM!")
                    return _guard((redemption - invested)
                                  / invested / fraction)
                invested, discount = num(2), num(3)
                if invested <= 0 or discount <= 0 \
                        or discount * fraction >= 1:
                    raise _CellError("#NUM!")
                return _guard(invested
                              / (1 - discount * fraction))
            if name in ("SLN", "SYD", "DDB"):
                cost, salvage = num(0), num(1)
                life = num(2)
                if life == 0:
                    raise _CellError("#DIV/0!")
                if name == "SLN":
                    if len(args) != 3:
                        raise _CellError("#VALUE!")
                    return _guard((cost - salvage) / life)
                if len(args) not in (4, 5):
                    raise _CellError("#VALUE!")
                per = num(3)
                if per < 1 or per > life:
                    raise _CellError("#NUM!")
                if name == "SYD":
                    return _guard((cost - salvage)
                                  * (life - per + 1)
                                  / (life * (life + 1) / 2))
                factor = opt(4, 2.0)
                rate = factor / life
                if rate >= 1:
                    raise _CellError("#NUM!")
                book = cost * (1 - rate) ** (per - 1)
                return _guard(max(
                    min(book * rate, book - salvage), 0))
        except OverflowError:
            raise _CellError("#NUM!") from None
        raise _CellError("#VALUE!")

    def _dated_cashflows(self, args, sheet_idx):
        values = self.flat(args[:1], sheet_idx)
        dates = self.flat(args[1:2], sheet_idx)
        if len(values) != len(dates) or not values:
            raise _CellError("#VALUE!")
        numbers = []
        for value in values:
            number = _agg_number(value)
            if number is None:
                raise _CellError("#VALUE!")
            numbers.append(float(number))
        days = [_as_date(day) for day in dates]
        spans = [(day - days[0]).days / 365 for day in days]
        if any(span < 0 for span in spans):
            raise _CellError("#NUM!")
        return numbers, spans

    @staticmethod
    def _solve_rate(values, spans, guess):
        """IRR/XIRR root by bounded Newton with a bisection
        fallback on (-0.9999, 100]; no sign change is #NUM!."""
        def npv(rate):
            return sum(v / (1 + rate) ** span
                       for v, span in zip(values, spans,
                                          strict=True))

        rate = guess if guess > -1 else 0.1
        for _ in range(100):
            value = npv(rate)
            if abs(value) < 1e-10:
                return rate
            slope = sum(-span * v / (1 + rate) ** (span + 1)
                        for v, span in zip(values, spans,
                                           strict=True))
            if slope == 0:
                break
            rate -= value / slope
            if rate <= -1 or not math.isfinite(rate):
                break
        low, high = -0.9999, 100.0
        low_value, high_value = npv(low), npv(high)
        if low_value * high_value > 0:
            raise _CellError("#NUM!")
        for _ in range(200):
            middle = (low + high) / 2
            value = npv(middle)
            if abs(value) < 1e-12:
                return middle
            if low_value * value <= 0:
                high, high_value = middle, value
            else:
                low, low_value = middle, value
        return (low + high) / 2

    # ---- P31-OFFICE dynamic-array family ----
    @staticmethod
    def _sort_key(value):
        if value is None or value == "":
            return (3, 0.0, "")
        if isinstance(value, bool):
            return (2, float(value), "")
        if isinstance(value, (int, float)):
            return (0, float(value), "")
        if isinstance(value, date):
            return (0, float((value - _SERIAL_EPOCH).days), "")
        return (1, 0.0, str(value).lower())

    def _array_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per array shape
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731
        if name == "SEQUENCE":
            if not 1 <= len(args) <= 4:
                raise _CellError("#VALUE!")
            rows = int(num(0))
            cols = int(num(1)) if len(args) >= 2 else 1
            start = num(2) if len(args) >= 3 else 1
            step = num(3) if len(args) == 4 else 1
            if rows < 1 or cols < 1 \
                    or rows * cols > MAX_RANGE_CELLS:
                raise _CellError("#VALUE!")
            return _Array(
                [_guard(start + i * step)
                 for i in range(rows * cols)], rows, cols)
        if name in ("HSTACK", "VSTACK"):
            if not args:
                raise _CellError("#VALUE!")
            grids = [self._grid(arg, sheet_idx) for arg in args]
            if name == "HSTACK":
                rows = max(len(g) for g in grids)
                return _array_from_grid([
                    [cell for g in grids
                     for cell in (g[r] if r < len(g)
                                  else [None] * len(g[0]))]
                    for r in range(rows)])
            cols = max(len(g[0]) for g in grids)
            return _array_from_grid([
                row + [None] * (cols - len(row))
                for g in grids for row in g])
        if not args:
            raise _CellError("#VALUE!")
        grid = self._grid(args[0], sheet_idx)
        rows, cols = len(grid), len(grid[0]) if grid else 0
        if name == "TRANSPOSE":
            if len(args) != 1:
                raise _CellError("#VALUE!")
            return _array_from_grid(
                [[grid[r][c] for r in range(rows)]
                 for c in range(cols)])
        if name in ("TOCOL", "TOROW"):
            if len(args) > 3:
                raise _CellError("#VALUE!")
            ignore = int(num(1)) if len(args) >= 2 else 0
            by_col = _to_bool(scalar(2)) if len(args) == 3 \
                else False
            if ignore not in (0, 1, 2, 3):
                raise _CellError("#VALUE!")
            flat = [grid[r][c]
                    for c in range(cols) for r in range(rows)] \
                if by_col else [v for row in grid for v in row]
            if ignore in (1, 3):
                flat = [v for v in flat
                        if v is not None and v != ""]
            if not flat:
                raise _CellError("#CALC!")
            return _Array(flat, len(flat), 1) \
                if name == "TOCOL" else _Array(flat, 1, len(flat))
        if name in ("TAKE", "DROP"):
            if len(args) not in (2, 3):
                raise _CellError("#VALUE!")

            def slice_lines(lines, count):
                if count == 0:
                    raise _CellError("#CALC!")
                if name == "TAKE":
                    return lines[:count] if count > 0 \
                        else lines[count:]
                kept = lines[count:] if count > 0 \
                    else lines[:count]
                if not kept:
                    raise _CellError("#CALC!")
                return kept

            kept_rows = slice_lines(grid, int(num(1)))
            if len(args) == 3:
                picks = slice_lines(list(range(cols)),
                                    int(num(2)))
                kept_rows = [[row[c] for c in picks]
                             for row in kept_rows]
            return _array_from_grid(kept_rows)
        if name == "SORT":
            if len(args) > 4:
                raise _CellError("#VALUE!")
            index = int(num(1)) if len(args) >= 2 else 1
            order = int(num(2)) if len(args) >= 3 else 1
            by_col = _to_bool(scalar(3)) if len(args) == 4 \
                else False
            if order not in (1, -1):
                raise _CellError("#VALUE!")
            lines = [[grid[r][c] for r in range(rows)]
                     for c in range(cols)] if by_col else grid
            if not 1 <= index <= (rows if by_col else cols):
                raise _CellError("#VALUE!")
            # Blanks stay last in both directions, as in Excel.
            keyed = sorted(
                lines,
                key=lambda line: (
                    self._sort_key(line[index - 1])[0] == 3,
                    self._sort_key(line[index - 1])),
                reverse=False)
            if order == -1:
                filled = [line for line in keyed
                          if self._sort_key(
                              line[index - 1])[0] != 3]
                blanks = [line for line in keyed
                          if self._sort_key(
                              line[index - 1])[0] == 3]
                keyed = list(reversed(filled)) + blanks
            if by_col:
                keyed = [[keyed[c][r] for c in range(cols)]
                         for r in range(rows)]
            return _array_from_grid(keyed)
        if name == "SORTBY":
            if len(args) < 2:
                raise _CellError("#VALUE!")
            keys = []
            i = 1
            while i < len(args):
                key_grid = self._grid(args[i], sheet_idx)
                if len(key_grid) != rows \
                        or len(key_grid[0]) != 1:
                    raise _CellError("#VALUE!")
                order = 1
                if i + 1 < len(args) and args[i + 1][0] in (
                        "num", "unary", "str", "bool"):
                    order = int(num(i + 1))
                    i += 1
                if order not in (1, -1):
                    raise _CellError("#VALUE!")
                keys.append(([row[0] for row in key_grid], order))
                i += 1
            order_rows = list(range(rows))
            for values, direction in reversed(keys):
                filled = [r for r in order_rows
                          if self._sort_key(values[r])[0] != 3]
                blanks = [r for r in order_rows
                          if self._sort_key(values[r])[0] == 3]
                filled.sort(
                    key=lambda r: self._sort_key(values[r]),
                    reverse=direction == -1)
                order_rows = filled + blanks
            return _array_from_grid([grid[r] for r in order_rows])
        if name == "UNIQUE":
            if len(args) > 3:
                raise _CellError("#VALUE!")
            by_col = _to_bool(scalar(1)) if len(args) >= 2 \
                else False
            once = _to_bool(scalar(2)) if len(args) == 3 \
                else False
            lines = [[grid[r][c] for r in range(rows)]
                     for c in range(cols)] if by_col else grid

            def line_key(line):
                return tuple(
                    (self._sort_key(v)[0],
                     self._sort_key(v)[1],
                     self._sort_key(v)[2]) for v in line)

            counts: dict = {}
            for line in lines:
                counts[line_key(line)] = \
                    counts.get(line_key(line), 0) + 1
            seen, kept = set(), []
            for line in lines:
                key = line_key(line)
                if key in seen:
                    continue
                seen.add(key)
                if once and counts[key] != 1:
                    continue
                kept.append(line)
            if not kept:
                raise _CellError("#CALC!")
            if by_col:
                kept = [[kept[c][r] for c in range(len(kept))]
                        for r in range(rows)]
            return _array_from_grid(kept)
        # FILTER(array, include, [if_empty])
        if len(args) not in (2, 3):
            raise _CellError("#VALUE!")
        include = self._grid(args[1], sheet_idx)
        if len(include) == rows and len(include[0]) == 1:
            kept = [grid[r] for r in range(rows)
                    if _to_bool(include[r][0])
                    if include[r][0] is not None]
        elif len(include) == 1 and len(include[0]) == cols:
            picks = [c for c in range(cols)
                     if include[0][c] is not None
                     and _to_bool(include[0][c])]
            kept = [[row[c] for c in picks] for row in grid] \
                if picks else []
        else:
            raise _CellError("#VALUE!")
        if not kept:
            if len(args) == 3:
                return self.node(args[2], sheet_idx)
            raise _CellError("#CALC!")
        return _array_from_grid(kept)

    def _criteria_call(self, name, args, sheet_idx):
        if name in ("COUNTIF", "SUMIF", "AVERAGEIF"):
            if len(args) not in ((2,) if name == "COUNTIF"
                                 else (2, 3)):
                raise _CellError("#VALUE!")
            rows, cols, mask = self._criteria_mask(
                [(args[0], args[1])], sheet_idx)
            if name == "COUNTIF":
                return sum(mask)
            grid = self._grid_sized(args[2], sheet_idx, rows, cols,
                                    tolerant=True) \
                if len(args) == 3 else self._grid(
                    args[0], sheet_idx, tolerant=True)
            flat = [grid[r][c] for r in range(rows)
                    for c in range(cols)]
        else:
            # SUMIFS/AVERAGEIFS/MAXIFS/MINIFS lead with the value
            # range; COUNTIFS is pairs only.
            lead = 0 if name == "COUNTIFS" else 1
            rest = args[lead:]
            if not rest or len(rest) % 2:
                raise _CellError("#VALUE!")
            pairs = [(rest[i], rest[i + 1])
                     for i in range(0, len(rest), 2)]
            rows, cols, mask = self._criteria_mask(pairs, sheet_idx)
            if name == "COUNTIFS":
                return sum(mask)
            grid = self._grid(args[0], sheet_idx, tolerant=True)
            if (len(grid), len(grid[0]) if grid else 0) != (rows, cols):
                raise _CellError("#VALUE!")
            flat = [grid[r][c] for r in range(rows)
                    for c in range(cols)]
        nums = []
        for value, keep in zip(flat, mask, strict=True):
            if not keep:
                continue
            if isinstance(value, _CellError):
                # P51B88-F: a matched value cell's error
                # propagates; an unmatched one is ignored
                # (SUMIF over a sum range holding #N/A on a
                # non-matching row still totals, verified).
                raise value
            number = _agg_number(value)
            if number is not None:
                nums.append(number)
        if name in ("SUMIF", "SUMIFS"):
            return _guard(sum(nums))
        if name in ("AVERAGEIF", "AVERAGEIFS"):
            if not nums:
                raise _CellError("#DIV/0!")
            return _guard(sum(nums) / len(nums))
        if not nums:
            return 0
        return max(nums) if name == "MAXIFS" else min(nums)

    def _lookup_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per lookup shape
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731
        if name in ("VLOOKUP", "HLOOKUP"):
            if len(args) not in (3, 4):
                raise _CellError("#VALUE!")
            grid = self._grid(args[1], sheet_idx, tolerant=True)
            pick = int(num(2))
            if pick < 1:
                raise _CellError("#VALUE!")
            exact = len(args) == 4 and not _to_bool(scalar(3))
            if name == "VLOOKUP":
                if pick > len(grid[0]):
                    raise _CellError("#REF!")
                line = [row[0] for row in grid]
                pos = self._lookup_position(
                    scalar(0), line, "exact" if exact else "floor")
                if pos is None:
                    raise _CellError("#N/A")
                value = grid[pos][pick - 1]
            else:
                if pick > len(grid):
                    raise _CellError("#REF!")
                pos = self._lookup_position(
                    scalar(0), grid[0], "exact" if exact else "floor")
                if pos is None:
                    raise _CellError("#N/A")
                value = grid[pick - 1][pos]
            if isinstance(value, _CellError):
                raise value
            return 0 if value is None else value
        if name == "INDEX":
            # P51B98-F multi-area INDEX (LibreOffice-
            # verified): INDEX((A1:B2,D1:E2),1,1,2) = 10,
            # no area argument picks area 1, row/column 0
            # or omitted reads the whole column/row, both
            # 0 the whole area (SUM = 100), a negative
            # row/column is #VALUE! (LO Err:502).
            area_node, context, row, col = self._index_area(
                args, sheet_idx)
            grid = self._grid(
                area_node, context, tolerant=True)
            rows, cols = len(grid), len(grid[0])
            if col is None:
                if rows == 1 and cols > 1:
                    row, col = 1, row
                elif cols == 1:
                    col = 1
                else:
                    col = 0
            if row < 0 or col < 0:
                raise _CellError("#VALUE!")
            if row > rows or col > cols:
                raise _CellError("#REF!")
            if row == 0 and col == 0:
                return _Array(
                    [value for line in grid for value in line],
                    rows, cols)
            if row == 0:
                return _Array([grid[r][col - 1]
                               for r in range(rows)], rows, 1)
            if col == 0:
                return _Array(grid[row - 1], 1, cols)
            value = grid[row - 1][col - 1]
            if isinstance(value, _CellError):
                raise value
            return 0 if value is None else value
        if name == "MATCH":
            if len(args) not in (2, 3):
                raise _CellError("#VALUE!")
            grid = self._grid(args[1], sheet_idx, tolerant=True)
            if len(grid) > 1 and len(grid[0]) > 1:
                raise _CellError("#N/A")
            line = [row[0] for row in grid] if len(grid) > 1 \
                else list(grid[0])
            kind = int(num(2)) if len(args) == 3 else 1
            mode = {0: "exact", 1: "floor",
                    -1: "ceil_desc"}.get(kind)
            if mode is None:
                raise _CellError("#VALUE!")
            pos = self._lookup_position(scalar(0), line, mode)
            if pos is None:
                raise _CellError("#N/A")
            return pos + 1
        # XLOOKUP(lookup, lookup_array, return_array,
        # [if_not_found], [match_mode], [search_mode])
        if not 3 <= len(args) <= 6:
            raise _CellError("#VALUE!")
        lookup = scalar(0)
        look_grid = self._grid(args[1], sheet_idx, tolerant=True)
        return_grid = self._grid(args[2], sheet_idx, tolerant=True)
        vertical = len(look_grid) >= len(look_grid[0])
        line = [row[0] for row in look_grid] if vertical \
            else list(look_grid[0])
        match_mode = int(num(4)) if len(args) >= 5 else 0
        search_mode = int(num(5)) if len(args) == 6 else 1
        if match_mode not in (0, -1, 1, 2) \
                or search_mode not in (1, -1, 2, -2):
            raise _CellError("#VALUE!")
        pos = None
        if match_mode in (0, 2):
            order = range(len(line) - 1, -1, -1) \
                if search_mode == -1 else range(len(line))
            for i in order:
                if _lookup_equal(lookup, line[i],
                                 wildcards=match_mode == 2):
                    pos = i
                    break
        else:
            # Exact or next smaller (-1) / next larger (1): the
            # nearest value on the asked side, wherever it sits.
            best = None
            for i, value in enumerate(line):
                if value is None or value == "" or isinstance(
                        value, _CellError):
                    continue
                if _lookup_equal(lookup, value):
                    best = i
                    break
                side = "<=" if match_mode == -1 else ">="
                if self.compare(side, value, lookup) and (
                        best is None or self.compare(
                            ">=" if match_mode == -1 else "<=",
                            value, line[best])):
                    best = i
            pos = best
        if pos is None:
            if len(args) >= 4:
                return scalar(3)
            raise _CellError("#N/A")
        if vertical:
            if pos >= len(return_grid):
                raise _CellError("#VALUE!")
            row = return_grid[pos]
            if len(row) == 1 and isinstance(row[0], _CellError):
                raise row[0]
            return row[0] if len(row) == 1 \
                else _Array(row, 1, len(row))
        if pos >= len(return_grid[0]):
            raise _CellError("#VALUE!")
        column = [row[pos] for row in return_grid]
        if len(column) == 1 and isinstance(column[0], _CellError):
            raise column[0]
        return column[0] if len(column) == 1 \
            else _Array(column, len(column), 1)

    def _stats_call(self, name, args, sheet_idx):  # noqa: PLR0912 — one branch per stat shape
        if name == "SUMPRODUCT":
            if not args:
                raise _CellError("#VALUE!")
            grids = [self._grid(arg, sheet_idx) for arg in args]
            shape = (len(grids[0]), len(grids[0][0]))
            if any((len(g), len(g[0])) != shape for g in grids):
                raise _CellError("#VALUE!")
            total = 0
            for r in range(shape[0]):
                for c in range(shape[1]):
                    product = 1
                    for grid in grids:
                        number = _agg_number(grid[r][c])
                        product *= number if number is not None else 0
                    total += product
            return _guard(total)
        if name == "COUNTBLANK":
            if len(args) != 1:
                raise _CellError("#VALUE!")
            if self._ref_arg(args[0], sheet_idx):
                # P51B87-F: an error cell is not blank
                # and does not propagate; a "" formula
                # cell still counts as blank here.
                self._tolerant += 1
                try:
                    values = self.flat(args, sheet_idx)
                except _CellError:
                    return 0
                finally:
                    self._tolerant -= 1
            else:
                values = self.flat(args, sheet_idx)
            return sum(1 for v in values
                       if v is None or v == "")
        if name in ("LARGE", "SMALL"):
            if len(args) != 2:
                raise _CellError("#VALUE!")
            nums = sorted(self.agg_numbers(args[:1], sheet_idx))
            k = int(_to_number(self.scalar(args[1], sheet_idx)))
            if k < 1 or k > len(nums):
                raise _CellError("#NUM!")
            return nums[-k] if name == "LARGE" else nums[k - 1]
        # MEDIAN
        nums = sorted(self.agg_numbers(args, sheet_idx))
        if not nums:
            raise _CellError("#NUM!")
        middle = len(nums) // 2
        if len(nums) % 2:
            return nums[middle]
        return _guard((nums[middle - 1] + nums[middle]) / 2)

    def _text_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per text shape
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        if name == "TEXT":
            if len(args) != 2:
                raise _CellError("#VALUE!")
            return _text_format(scalar(0), _to_text(scalar(1)))
        if name == "TEXTJOIN":
            if len(args) < 3:
                raise _CellError("#VALUE!")
            delimiter = _to_text(scalar(0))
            ignore = _to_bool(scalar(1))
            parts = [_to_text(v)
                     for v in self.flat(args[2:], sheet_idx)]
            if ignore:
                parts = [p for p in parts if p != ""]
            return _guard(delimiter.join(parts))
        if name == "SUBSTITUTE":
            if len(args) not in (3, 4):
                raise _CellError("#VALUE!")
            text, old, new = (_to_text(scalar(0)),
                              _to_text(scalar(1)),
                              _to_text(scalar(2)))
            if old == "":
                return text
            if len(args) == 3:
                return _guard(text.replace(old, new))
            which = int(_to_number(scalar(3)))
            if which < 1:
                raise _CellError("#VALUE!")
            seen, start = 0, 0
            while True:
                found = text.find(old, start)
                if found < 0:
                    return text
                seen += 1
                if seen == which:
                    return _guard(text[:found] + new
                                  + text[found + len(old):])
                start = found + len(old)
        if name == "REPT":
            if len(args) != 2:
                raise _CellError("#VALUE!")
            text = _to_text(scalar(0))
            count = int(_to_number(scalar(1)))
            if count < 0 or len(text) * count > MAX_RESULT_CHARS:
                raise _CellError("#VALUE!")
            return text * count
        if name == "EXACT":
            if len(args) != 2:
                raise _CellError("#VALUE!")
            return _to_text(scalar(0)) == _to_text(scalar(1))
        if name == "PROPER":
            if len(args) != 1:
                raise _CellError("#VALUE!")
            return _guard(re.sub(
                r"[A-Za-z]+",
                lambda m: m.group(0).capitalize(),
                _to_text(scalar(0)).lower()))
        # VALUE: a number, a percent, a date or a time as text.
        if len(args) != 1:
            raise _CellError("#VALUE!")
        value = scalar(0)
        if isinstance(value, (int, float)) \
                and not isinstance(value, bool):
            return value
        text = _to_text(value).strip()
        if text.endswith("%") and _NUM_RE.match(text[:-1].strip()):
            return _to_number(text[:-1].strip()) / 100
        if _DATE_RE.match(text):
            with contextlib.suppress(ValueError):
                return date.fromisoformat(text)
        clock = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?",
                             text)
        if clock:
            hour, minute = int(clock.group(1)), int(clock.group(2))
            second = int(clock.group(3) or 0)
            if hour <= 23 and minute <= 59 and second <= 59:
                return (hour * 3600 + minute * 60 + second) / 86400
        if _NUM_RE.match(text):
            return _to_number(text)
        # P51B18-B: VALUE("₹500") / VALUE("1,00,000") /
        # VALUE("(500)") was #VALUE! while A1+1 and SUM over
        # the same cell read the money fine — VALUE is the
        # explicit text-to-number door, so it must accept
        # every shape arithmetic already accepts.
        indian = _indian_number(text)
        if indian is not None:
            return indian
        raise _CellError("#VALUE!")

    def _date_call(self, name, args, sheet_idx):
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        if name == "DATEVALUE":
            if len(args) != 1:
                raise _CellError("#VALUE!")
            raw_text = _to_text(scalar(0)).strip()
            parsed = _indian_date(raw_text)
            if parsed is not None:
                return parsed
            text = raw_text.replace("/", "-")
            if _DATE_RE.match(text):
                with contextlib.suppress(ValueError):
                    return date.fromisoformat(text)
            raise _CellError("#VALUE!")
        if name == "WEEKDAY":
            if len(args) not in (1, 2):
                raise _CellError("#VALUE!")
            day = _as_date(scalar(0))
            kind = int(_to_number(scalar(1))) \
                if len(args) == 2 else 1
            # Python: Monday 0 .. Sunday 6.
            if kind == 1:
                return (day.weekday() + 1) % 7 + 1
            if kind == 2:
                return day.weekday() + 1
            if kind == 3:
                return day.weekday()
            raise _CellError("#NUM!")
        if len(args) != 2:
            raise _CellError("#VALUE!")
        day = _as_date(scalar(0))
        months = int(_to_number(scalar(1)))
        shifted = _add_months(day.replace(day=1), months) \
            if name == "EOMONTH" else _add_months(day, months)
        if name == "EDATE":
            return shifted
        return _add_months(shifted, 1) - timedelta(days=1)

    # ---- P36-OFFICE everyday family ----
    # The functions an ordinary Excel/LibreOffice sheet uses
    # daily that Sangam read as #NAME? until now: rounding
    # variants, PRODUCT/SUMSQ, sample/population spread,
    # percentile/quartile/rank/mode, trig/log/exp, GCD/LCM/
    # FACT/COMBIN/PERMUT, XOR and the IS/TYPE/N/T info
    # family, CHAR/CODE/CLEAN, clock parts and workday
    # dates, XMATCH/LOOKUP, TEXTBEFORE/TEXTAFTER and the
    # CHOOSE/WRAP array shapers. Excel semantics throughout,
    # verified against LibreOffice 24.2.7.2 conversions
    # (docs/planning/phase36/P36-OFFICE.md); where the two
    # differ (MODE with no repeat, TYPE(TRUE), DATEDIF "MD")
    # Excel wins and the record says so.
    def _p40_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        """P40-OFFICE: regression (SLOPE…LOGEST, COVAR family,
        STANDARDIZE, FISHER pair), hyperbolic/reciprocal trig,
        the math tail (SQRTPI…PERMUTATIONA) and ROMAN/ARABIC,
        BASE/DECIMAL, BIT*, UNICHAR/UNICODE. Values verified
        against LibreOffice 24.2.7.2; where Excel and
        LibreOffice differ, Excel wins (error codes, BIT shift
        ceiling, BASE length cap, UNICHAR surrogates)."""
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731

        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def bool_arg(i, default):
            if i >= len(args) or args[i][0] == "missing":
                return default
            value = scalar(i)
            if isinstance(value, bool):
                return value
            return _to_number(value) != 0

        def paired(y_arg, x_arg):
            """(ys, xs) numeric pairs, row-major. A pair with
            text/blank on either side is dropped (verified);
            different shapes are #N/A (Excel)."""
            yg = self._grid(y_arg, sheet_idx)
            xg = self._grid(x_arg, sheet_idx)
            if len(yg) != len(xg) or any(
                    len(a) != len(b)
                    for a, b in zip(yg, xg, strict=True)):
                raise _CellError("#N/A")
            ys, xs = [], []
            for y_row, x_row in zip(yg, xg, strict=True):
                for y_val, x_val in zip(
                        y_row, x_row, strict=True):
                    y_num = _agg_number(y_val)
                    x_num = _agg_number(x_val)
                    if y_num is not None and x_num is not None:
                        ys.append(float(y_num))
                        xs.append(float(x_num))
            return ys, xs

        def pair_stats(ys, xs):
            count = len(ys)
            mean_y = sum(ys) / count if count else 0.0
            mean_x = sum(xs) / count if count else 0.0
            sxx = sum((v - mean_x) ** 2 for v in xs)
            syy = sum((v - mean_y) ** 2 for v in ys)
            sxy = sum((a - mean_y) * (b - mean_x)
                      for a, b in zip(ys, xs, strict=True))
            return count, mean_y, mean_x, sxx, syy, sxy

        def fit(ys, xcols, const):  # noqa: PLR0912,PLR0915 — one pass per QR stage
            """Least squares by modified Gram-Schmidt. A
            collinear column is dropped with coefficient and
            standard error 0, as Excel's LINEST does."""
            count = len(ys)
            cols = [list(col) for col in xcols]
            if const:
                cols.append([1.0] * count)
            basis, r_cols, kept = [], [], []
            for index, col in enumerate(cols):
                vec = list(col)
                coeffs = []
                for unit in basis:
                    coeff = sum(a * b for a, b in
                                zip(vec, unit, strict=True))
                    coeffs.append(coeff)
                    vec = [a - coeff * b for a, b in
                           zip(vec, unit, strict=True)]
                norm = math.sqrt(sum(v * v for v in vec))
                orig = math.sqrt(sum(v * v for v in col))
                if norm == 0 or norm <= 1e-10 * orig:
                    continue
                basis.append([v / norm for v in vec])
                r_cols.append(coeffs + [norm])
                kept.append(index)
            size = len(kept)
            # R is upper triangular: R[i][j] from r_cols[j][i].
            qty = [sum(a * b for a, b in zip(unit, ys,
                                             strict=True))
                   for unit in basis]
            beta_kept = [0.0] * size
            for i in range(size - 1, -1, -1):
                rest = qty[i] - sum(
                    r_cols[j][i] * beta_kept[j]
                    for j in range(i + 1, size))
                beta_kept[i] = rest / r_cols[i][i]
            beta = [0.0] * len(cols)
            for pos, index in enumerate(kept):
                beta[index] = beta_kept[pos]
            fitted = [sum(beta[j] * cols[j][i]
                          for j in range(len(cols)))
                      for i in range(count)]
            ss_resid = sum((a - b) ** 2 for a, b in
                           zip(ys, fitted, strict=True))
            df = count - size
            se_y = math.sqrt(ss_resid / df) if df > 0 else 0.0
            se = [0.0] * len(cols)
            if df > 0 and size:
                # Inverse of R, then diag of R^-1 (R^-1)'.
                r_inv = [[0.0] * size for _ in range(size)]
                for col_i in range(size):
                    for i in range(col_i, -1, -1):
                        rest = (1.0 if i == col_i else 0.0) - sum(
                            r_cols[j][i] * r_inv[j][col_i]
                            for j in range(i + 1, col_i + 1))
                        r_inv[i][col_i] = rest / r_cols[i][i]
                for pos, index in enumerate(kept):
                    var = sum(r_inv[pos][j] ** 2
                              for j in range(pos, size))
                    se[index] = se_y * math.sqrt(var)
            if const:
                mean_y = sum(ys) / count if count else 0.0
                ss_total = sum((v - mean_y) ** 2 for v in ys)
                ss_reg = sum((v - mean_y) ** 2
                             for v in fitted)
                num_df = size - 1
            else:
                ss_total = sum(v * v for v in ys)
                ss_reg = sum(v * v for v in fitted)
                num_df = size
            if ss_total == 0:
                r_squared = 1.0 if ss_resid == 0 else 0.0
            else:
                r_squared = 1.0 - ss_resid / ss_total
            if df <= 0 or num_df <= 0:
                f_stat = "#N/A"
            elif ss_resid == 0:
                f_stat = "#DIV/0!"
            else:
                f_stat = (ss_reg / num_df) / (ss_resid / df)
            return {"beta": beta, "se": se, "r2": r_squared,
                    "se_y": se_y, "f": f_stat, "df": df,
                    "ss_reg": ss_reg, "ss_resid": ss_resid}

        def regression_data(y_arg, x_arg):
            """(ys, xcols, y_is_row): numeric rows only. A
            single-row known_y reads known_x rows as the
            variables, as Excel does."""
            yg = self._grid(y_arg, sheet_idx)
            y_is_row = len(yg) == 1 and len(yg[0]) > 1
            if y_is_row:
                y_vals = list(yg[0])
            elif all(len(row) == 1 for row in yg):
                y_vals = [row[0] for row in yg]
            else:
                raise _CellError("#VALUE!")
            count = len(y_vals)
            if x_arg is None:
                x_rows = [[float(i + 1)] for i in range(count)]
            else:
                xg = self._grid(x_arg, sheet_idx)
                if y_is_row:
                    if any(len(row) != count for row in xg):
                        raise _CellError("#N/A")
                    x_rows = [[row[i] for row in xg]
                              for i in range(count)]
                elif len(xg) == count:
                    x_rows = [list(row) for row in xg]
                elif count == 1 and len(xg) == 1:
                    x_rows = [list(xg[0])]
                else:
                    raise _CellError("#N/A")
            ys, kept_rows = [], []
            for y_val, x_row in zip(y_vals, x_rows,
                                    strict=True):
                y_num = _agg_number(y_val)
                x_nums = [_agg_number(v) for v in x_row]
                if y_num is None or any(
                        v is None for v in x_nums):
                    continue
                ys.append(float(y_num))
                kept_rows.append([float(v) for v in x_nums])
            width = len(x_rows[0]) if x_rows else 1
            xcols = [[row[j] for row in kept_rows]
                     for j in range(width)]
            return ys, xcols, y_is_row

        # ---- regression, simple pairs ----
        if name in ("SLOPE", "INTERCEPT", "CORREL", "RSQ",
                    "STEYX", "COVAR", "COVARIANCE.P",
                    "COVARIANCE.S"):
            arity(2)
            ys, xs = paired(args[0], args[1])
            count, mean_y, mean_x, sxx, syy, sxy = \
                pair_stats(ys, xs)
            if name in ("COVAR", "COVARIANCE.P"):
                if count == 0:
                    raise _CellError("#DIV/0!")
                return _guard(sxy / count)
            if name == "COVARIANCE.S":
                if count < 2:
                    raise _CellError("#DIV/0!")
                return _guard(sxy / (count - 1))
            if count == 0 or sxx == 0:
                raise _CellError("#DIV/0!")
            if name == "SLOPE":
                return _guard(sxy / sxx)
            if name == "INTERCEPT":
                return _guard(mean_y - sxy / sxx * mean_x)
            if name == "STEYX":
                if count <= 2:
                    raise _CellError("#DIV/0!")
                resid = max(syy - sxy * sxy / sxx, 0.0)
                return _guard(math.sqrt(resid / (count - 2)))
            if syy == 0:
                raise _CellError("#DIV/0!")
            correl = sxy / math.sqrt(sxx * syy)
            return _guard(correl if name == "CORREL"
                          else correl * correl)
        if name in ("FORECAST", "FORECAST.LINEAR"):
            arity(3)
            value = num(0)
            ys, xs = paired(args[1], args[2])
            count, mean_y, mean_x, sxx, _syy, sxy = \
                pair_stats(ys, xs)
            if count == 0 or sxx == 0:
                raise _CellError("#DIV/0!")
            return _guard(mean_y + sxy / sxx
                          * (value - mean_x))
        if name == "STANDARDIZE":
            arity(3)
            if num(2) <= 0:
                raise _CellError("#NUM!")
            return _guard((num(0) - num(1)) / num(2))
        if name in ("FISHER", "FISHERINV"):
            arity(1)
            value = num(0)
            if name == "FISHER":
                if not -1 < value < 1:
                    raise _CellError("#NUM!")
                return _guard(math.atanh(value))
            try:
                return _guard(math.tanh(value))
            except OverflowError:
                raise _CellError("#VALUE!") from None

        # ---- regression, array forms ----
        if name in ("TREND", "GROWTH", "LINEST", "LOGEST"):
            arity(1, 4)
            # LINEST/LOGEST const is argument 3; TREND/
            # GROWTH carry new_x there and const fourth.
            const = bool_arg(
                2 if name in ("LINEST", "LOGEST") else 3, True)
            x_arg = args[1] if len(args) >= 2 and \
                args[1][0] != "missing" else None
            ys, xcols, y_is_row = regression_data(
                args[0], x_arg)
            if not ys:
                raise _CellError("#VALUE!")
            log_form = name in ("GROWTH", "LOGEST")
            if log_form and any(v <= 0 for v in ys):
                raise _CellError("#NUM!")
            target = [math.log(v) for v in ys] \
                if log_form else ys
            result = fit(target, xcols, const)
            beta, se = result["beta"], result["se"]
            width = len(xcols)
            intercept = beta[width] if const else 0.0
            if name in ("LINEST", "LOGEST"):
                coeffs = list(reversed(beta[:width]))
                errors = list(reversed(se[:width]))
                if log_form:
                    coeffs = [math.exp(v) for v in coeffs]
                    head = math.exp(intercept) if const else 1.0
                else:
                    head = intercept
                grid = [[_guard(v) for v in coeffs]
                        + [_guard(head)]]
                if bool_arg(3, False):
                    grid.append(
                        [_guard(v) for v in errors]
                        + [_guard(se[width]) if const
                           else "#N/A"])
                    pad = ["#N/A"] * (width - 1)
                    grid.append([_guard(result["r2"]),
                                 _guard(result["se_y"])] + pad)
                    grid.append([
                        result["f"] if isinstance(
                            result["f"], str)
                        else _guard(result["f"]),
                        result["df"]] + pad)
                    grid.append([_guard(result["ss_reg"]),
                                 _guard(result["ss_resid"])]
                                + pad)
                return _array_from_grid(grid)

            def predict(row):
                total = intercept + sum(
                    beta[j] * row[j] for j in range(width))
                if log_form:
                    try:
                        return _guard(math.exp(total))
                    except OverflowError:
                        raise _CellError("#VALUE!") from None
                return _guard(total)

            return self._p40_trend(
                args, sheet_idx, xcols, y_is_row, predict,
                width)
        return self._p40_scalar(name, args, sheet_idx)

    def _p40_trend(self, args, sheet_idx, xcols, y_is_row,  # noqa: PLR0913,PLR0917 — the trend's full identity
                   predict, width):
        """TREND/GROWTH predictions (P40-OFFICE): new_x
        defaults to known_x; a single variable keeps
        new_x's shape, several variables read rows (or
        columns, for a row known_y) as observations."""
        if len(args) < 3 or args[2][0] == "missing":
            rows = [[xcols[j][i] for j in range(width)]
                    for i in range(len(xcols[0]))]
            values = [predict(row) for row in rows]
            return _array_from_grid(
                [values] if y_is_row
                else [[v] for v in values])
        grid = self._grid(args[2], sheet_idx)
        if width == 1:
            return _array_from_grid([
                [predict([float(_agg_number(v))])
                 if _agg_number(v) is not None else "#VALUE!"
                 for v in row] for row in grid])
        if y_is_row:
            if any(len(row) != len(grid[0]) for row in grid) \
                    or len(grid) != width:
                raise _CellError("#N/A")
            rows = [[grid[j][i] for j in range(width)]
                    for i in range(len(grid[0]))]
            return _array_from_grid(
                [[predict(row) if all(
                    _agg_number(v) is not None for v in row)
                  else "#VALUE!" for row in rows]])
        if any(len(row) != width for row in grid):
            raise _CellError("#N/A")
        return _array_from_grid([
            [predict([float(_agg_number(v)) for v in row])
             if all(_agg_number(v) is not None for v in row)
             else "#VALUE!"] for row in grid])

    def _p40_scalar(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        """P40-OFFICE scalar tail: hyperbolic/reciprocal trig,
        SQRTPI/FACTDOUBLE/MULTINOMIAL/SERIESSUM/COMBINA/
        PERMUTATIONA, ROMAN/ARABIC, BASE/DECIMAL, BIT* and
        UNICHAR/UNICODE. Excel error codes win where
        LibreOffice spells Err:502/#VALUE!."""
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731

        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        if name in ("SINH", "COSH", "TANH", "ASINH", "ACOSH",
                    "ATANH", "SEC", "CSC", "COT", "SECH",
                    "CSCH", "COTH", "ACOT", "ACOTH", "SQRTPI"):
            arity(1)
            value = num(0)
            try:
                if name == "SQRTPI":
                    if value < 0:
                        raise _CellError("#NUM!")
                    return _guard(math.sqrt(value * math.pi))
                if name == "ACOSH" and value < 1:
                    raise _CellError("#NUM!")
                if name == "ATANH" and not -1 < value < 1:
                    raise _CellError("#NUM!")
                if name == "ACOTH" and -1 <= value <= 1:
                    raise _CellError("#NUM!")
                if name in ("CSC", "COT") \
                        and math.sin(value) == 0:
                    raise _CellError("#DIV/0!")
                if name == "SEC" and math.cos(value) == 0:
                    raise _CellError("#DIV/0!")
                if name in ("CSCH", "COTH") and value == 0:
                    raise _CellError("#DIV/0!")
                plain = {
                    "SINH": math.sinh, "COSH": math.cosh,
                    "TANH": math.tanh, "ASINH": math.asinh,
                    "ACOSH": math.acosh, "ATANH": math.atanh,
                    "SEC": lambda v: 1 / math.cos(v),
                    "CSC": lambda v: 1 / math.sin(v),
                    "COT": lambda v: 1 / math.tan(v),
                    "SECH": lambda v: 1 / math.cosh(v),
                    "CSCH": lambda v: 1 / math.sinh(v),
                    "COTH": lambda v: 1 / math.tanh(v),
                    # ACOT's range is (0, pi), Excel's.
                    "ACOT": lambda v: math.pi / 2
                    - math.atan(v),
                    "ACOTH": lambda v: math.atanh(1 / v),
                }
                return _guard(plain[name](value))
            except OverflowError:
                raise _CellError("#VALUE!") from None
        if name == "FACTDOUBLE":
            arity(1)
            count = int(num(0))
            if count < 0:
                raise _CellError("#NUM!")
            result = 1.0
            for term in range(count, 0, -2):
                result *= term
                if not math.isfinite(result):
                    raise _CellError("#VALUE!")
            return _guard(result)
        if name == "MULTINOMIAL":
            if not args:
                raise _CellError("#VALUE!")
            counts = [int(v) for v in
                      self.numbers(args, sheet_idx)]
            if any(v < 0 for v in counts):
                raise _CellError("#NUM!")
            result, total = 1, 0
            for count in counts:
                total += count
                result *= math.comb(total, count)
            return _guard(result)
        if name == "SERIESSUM":
            arity(4)
            value, start, step = num(0), num(1), num(2)
            coeffs = self.numbers(args[3:], sheet_idx)
            total = 0.0
            for i, coeff in enumerate(coeffs):
                power = start + i * step
                if value == 0 and power < 0 and coeff:
                    raise _CellError("#DIV/0!")
                try:
                    total += coeff * value ** power
                except OverflowError:
                    raise _CellError("#VALUE!") from None
            return _guard(total)
        if name in ("COMBINA", "PERMUTATIONA"):
            arity(2)
            total, pick = int(num(0)), int(num(1))
            if total < 0 or pick < 0:
                raise _CellError("#NUM!")
            if name == "PERMUTATIONA":
                if total == 0 and pick == 0:
                    return 1
                try:
                    return _guard(float(total) ** pick)
                except OverflowError:
                    raise _CellError("#VALUE!") from None
            if total == 0:
                if pick == 0:
                    return 0
                raise _CellError("#NUM!")
            return _guard(math.comb(total + pick - 1, pick))
        if name == "ROMAN":
            arity(1, 2)
            number = int(num(0))
            form = int(num(1)) if len(args) == 2 else 0
            if not 0 <= form <= 4 or not 0 <= number <= 3999:
                raise _CellError("#VALUE!")
            if number == 0:
                return ""
            # Greedy denominations; each form adds the
            # subtractive pairs verified in LibreOffice
            # (form 1 VL/VC/LD/LM, 2 IL/IC/XD/XM, 3 VD/VM,
            # 4 ID/IM).
            table = [(1000, "M"), (900, "CM"), (500, "D"),
                     (400, "CD"), (100, "C"), (90, "XC"),
                     (50, "L"), (40, "XL"), (10, "X"),
                     (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
            extra = {1: [(950, "LM"), (450, "LD"),
                         (95, "VC"), (45, "VL")],
                     2: [(990, "XM"), (490, "XD"),
                         (99, "IC"), (49, "IL")],
                     3: [(995, "VM"), (495, "VD")],
                     4: [(999, "IM"), (499, "ID")]}
            for level in range(1, form + 1):
                table.extend(extra[level])
            table.sort(key=lambda item: -item[0])
            out = []
            for value, glyph in table:
                while number >= value:
                    out.append(glyph)
                    number -= value
            return "".join(out)
        if name == "ARABIC":
            arity(1)
            text = _to_text(scalar(0)).strip().upper()
            sign = 1
            if text.startswith("-"):
                sign, text = -1, text[1:]
            if not text:
                return 0
            values = {"I": 1, "V": 5, "X": 10, "L": 50,
                      "C": 100, "D": 500, "M": 1000}
            if any(ch not in values for ch in text) \
                    or len(text) > 255:
                raise _CellError("#VALUE!")
            total, previous = 0, 0
            for ch in reversed(text):
                value = values[ch]
                if value < previous:
                    # Only a power of ten subtracts (ID is
                    # 499, VX is not a number).
                    if value not in (1, 10, 100):
                        raise _CellError("#VALUE!")
                    total -= value
                else:
                    total += value
                    previous = value
            return sign * total
        if name == "BASE":
            arity(2, 3)
            number, radix = int(num(0)), int(num(1))
            length = int(num(2)) if len(args) == 3 else 0
            if number < 0 or not 2 <= radix <= 36 \
                    or length < 0:
                raise _CellError("#NUM!")
            if length > 255:
                raise _CellError("#VALUE!")
            digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            out = "0" if number == 0 else ""
            while number:
                out = digits[number % radix] + out
                number //= radix
            return out.rjust(length, "0")
        if name == "DECIMAL":
            arity(2)
            text = _to_text(scalar(0)).strip().upper()
            radix = int(num(1))
            if not 2 <= radix <= 36 or len(text) > 255:
                raise _CellError("#NUM!")
            if not text:
                return 0
            digits = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            total = 0
            for ch in text:
                digit = digits.find(ch)
                if digit < 0 or digit >= radix:
                    raise _CellError("#NUM!")
                total = total * radix + digit
            return _guard(total)
        if name in ("BITAND", "BITOR", "BITXOR",
                    "BITLSHIFT", "BITRSHIFT"):
            arity(2)
            left, right = int(num(0)), int(num(1))
            ceiling = 2 ** 48 - 1
            if name in ("BITLSHIFT", "BITRSHIFT"):
                if not 0 <= left <= ceiling:
                    raise _CellError("#NUM!")
                shift = right if name == "BITLSHIFT" \
                    else -right
                if shift >= 0:
                    if left and shift > 47:
                        raise _CellError("#NUM!")
                    result = left << shift
                    if result > ceiling:
                        raise _CellError("#NUM!")
                    return result
                return left >> min(-shift, 63)
            if not 0 <= left <= ceiling \
                    or not 0 <= right <= ceiling:
                raise _CellError("#NUM!")
            return {"BITAND": left & right,
                    "BITOR": left | right,
                    "BITXOR": left ^ right}[name]
        if name == "UNICHAR":
            arity(1)
            code = int(num(0))
            if not 1 <= code <= 0x10FFFF \
                    or 0xD800 <= code <= 0xDFFF:
                raise _CellError("#VALUE!")
            return chr(code)
        if name == "UNICODE":
            arity(1)
            text = _to_text(scalar(0))
            if not text:
                raise _CellError("#VALUE!")
            return ord(text[0])
        raise _CellError("#NAME?")


    def _p41_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        """P41-OFFICE: the distribution family recorded in
        P40 (NORM/T/CHISQ/F/BINOM/POISSON/EXPON/GAMMA/
        BETA/WEIBULL/HYPGEOM/NEGBINOM, modern and legacy
        spellings), CONFIDENCE/Z.TEST/T.TEST/CHISQ.TEST/
        F.TEST/PROB, ERF/ERFC and DOLLAR/FIXED. Values
        verified against LibreOffice 24.2.7.2; where Excel
        and LibreOffice differ, Excel wins (domain errors
        are #NUM!, not #VALUE!; LOGNORM.DIST x<=0 and
        EXPON.DIST x<0 are #NUM!, not 0). Both engines run
        the same Lanczos / incomplete-gamma / incomplete-
        beta arithmetic, so they agree to the last digits.
        """
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: float(_to_number(scalar(i)))  # noqa: E731

        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def trunc(value):
            return int(value)

        def bool_arg(i):
            return _to_bool(scalar(i))

        def num_error():
            raise _CellError("#NUM!")

        # ---- shared numeric core (mirrored in JS) ----
        def lgamma(x):
            # Lanczos, g=7: same coefficients both engines.
            coeff = (0.99999999999980993, 676.5203681218851,
                     -1259.1392167224028, 771.32342877765313,
                     -176.61502916214059, 12.507343278686905,
                     -0.13857109526572012, 9.9843695780195716e-6,
                     1.5056327351493116e-7)
            if x < 0.5:
                return (math.log(math.pi)
                        - math.log(abs(math.sin(math.pi * x)))
                        - lgamma(1 - x))
            x -= 1
            total = coeff[0]
            for i in range(1, 9):
                total += coeff[i] / (x + i)
            t = x + 7.5
            return (0.5 * math.log(2 * math.pi)
                    + (x + 0.5) * math.log(t) - t
                    + math.log(total))

        def gamma_fn(x):
            if x == trunc(x) and x <= 0:
                num_error()
            try:
                if x < 0:
                    return math.pi / (math.sin(math.pi * x)
                                      * math.exp(lgamma(1 - x)))
                return math.exp(lgamma(x))
            except OverflowError:
                num_error()

        def gamma_p(a, x):
            """Regularised lower incomplete gamma P(a, x)."""
            if x <= 0:
                return 0.0
            if x < a + 1:
                term = 1.0 / a
                total = term
                for n in range(1, 10000):
                    term *= x / (a + n)
                    total += term
                    if abs(term) < abs(total) * 1e-16:
                        break
                return total * math.exp(
                    -x + a * math.log(x) - lgamma(a))
            return 1.0 - gamma_q(a, x)

        def gamma_q(a, x):
            """Regularised upper incomplete gamma Q(a, x)."""
            if x <= 0:
                return 1.0
            if x < a + 1:
                return 1.0 - gamma_p(a, x)
            tiny = 1e-300
            b = x + 1 - a
            c = 1.0 / tiny
            d = 1.0 / b if b else 1.0 / tiny
            h = d
            for i in range(1, 10000):
                an = -i * (i - a)
                b += 2
                d = an * d + b
                if abs(d) < tiny:
                    d = tiny
                c = b + an / c
                if abs(c) < tiny:
                    c = tiny
                d = 1.0 / d
                delta = d * c
                h *= delta
                if abs(delta - 1) < 1e-16:
                    break
            return math.exp(-x + a * math.log(x)
                            - lgamma(a)) * h

        def beta_i(x, a, b):
            """Regularised incomplete beta I_x(a, b)."""
            if x <= 0:
                return 0.0
            if x >= 1:
                return 1.0
            front = math.exp(
                lgamma(a + b) - lgamma(a) - lgamma(b)
                + a * math.log(x) + b * math.log(1 - x))

            def fraction(aa, bb, xx):
                tiny = 1e-300
                qab, qap, qam = aa + bb, aa + 1, aa - 1
                c = 1.0
                d = 1 - qab * xx / qap
                if abs(d) < tiny:
                    d = tiny
                d = 1.0 / d
                h = d
                for m in range(1, 10000):
                    m2 = 2 * m
                    aa_step = (m * (bb - m) * xx
                               / ((qam + m2) * (aa + m2)))
                    d = 1 + aa_step * d
                    if abs(d) < tiny:
                        d = tiny
                    c = 1 + aa_step / c
                    if abs(c) < tiny:
                        c = tiny
                    d = 1.0 / d
                    h *= d * c
                    aa_step = (-(aa + m) * (qab + m) * xx
                               / ((aa + m2) * (qap + m2)))
                    d = 1 + aa_step * d
                    if abs(d) < tiny:
                        d = tiny
                    c = 1 + aa_step / c
                    if abs(c) < tiny:
                        c = tiny
                    d = 1.0 / d
                    delta = d * c
                    h *= delta
                    if abs(delta - 1) < 3e-16:
                        break
                return h

            if x < (a + 1) / (a + b + 2):
                return front * fraction(a, b, x) / a
            return 1 - front * fraction(b, a, 1 - x) / b

        def erf_fn(x):
            if x == 0:
                return 0.0
            return math.copysign(gamma_p(0.5, x * x), x)

        def erfc_fn(x):
            if x >= 0:
                return gamma_q(0.5, x * x)
            return 2 - gamma_q(0.5, x * x)

        def norm_cdf(z):
            return 0.5 * erfc_fn(-z / math.sqrt(2))

        def norm_pdf(z):
            return math.exp(-z * z / 2) / math.sqrt(
                2 * math.pi)

        def norm_inv(p):
            # Acklam's rational start, Halley-refined with
            # the same cdf both engines run.
            a = (-3.969683028665376e+01, 2.209460984245205e+02,
                 -2.759285984469534e+02, 1.383577518672690e+02,
                 -3.066479806614716e+01, 2.506628277459239e+00)
            b = (-5.447609879822406e+01, 1.615858368580409e+02,
                 -1.556989798598866e+02, 6.680131188771972e+01,
                 -1.328068155288572e+01)
            c = (-7.784894002430293e-03, -3.223964580411365e-01,
                 -2.400758277161838e+00, -2.549732539343734e+00,
                 4.374664141464968e+00, 2.938163982698783e+00)
            d = (7.784695709041462e-03, 3.224671290700398e-01,
                 2.445134137142996e+00, 3.754408661907416e+00)
            if p < 0.02425:
                q = math.sqrt(-2 * math.log(p))
                x = (((((c[0] * q + c[1]) * q + c[2]) * q
                       + c[3]) * q + c[4]) * q + c[5]) / \
                    ((((d[0] * q + d[1]) * q + d[2]) * q
                      + d[3]) * q + 1)
            elif p <= 1 - 0.02425:
                q = p - 0.5
                r = q * q
                x = (((((a[0] * r + a[1]) * r + a[2]) * r
                       + a[3]) * r + a[4]) * r + a[5]) * q / \
                    (((((b[0] * r + b[1]) * r + b[2]) * r
                       + b[3]) * r + b[4]) * r + 1)
            else:
                q = math.sqrt(-2 * math.log(1 - p))
                x = -(((((c[0] * q + c[1]) * q + c[2]) * q
                        + c[3]) * q + c[4]) * q + c[5]) / \
                    ((((d[0] * q + d[1]) * q + d[2]) * q
                      + d[3]) * q + 1)
            for _ in range(2):
                err = norm_cdf(x) - p
                u = err * math.sqrt(2 * math.pi) * math.exp(
                    x * x / 2)
                x -= u / (1 + x * u / 2)
            return x

        def invert(cdf, p, lo, hi):
            """Bisection inverse; brackets expand by
            doubling. Deterministic in both engines."""
            while cdf(lo) > p:
                hi, lo = lo, lo - max(1.0, abs(lo))
                if lo < -1e18:
                    break
            while cdf(hi) < p:
                lo, hi = hi, hi + max(1.0, abs(hi))
                if hi > 1e18:
                    break
            for _ in range(200):
                mid = (lo + hi) / 2
                if cdf(mid) < p:
                    lo = mid
                else:
                    hi = mid
            return (lo + hi) / 2

        def t_cdf(t, df):
            x = df / (df + t * t)
            tail = 0.5 * beta_i(x, df / 2, 0.5)
            return 1 - tail if t >= 0 else tail

        def t_pdf(t, df):
            return math.exp(
                lgamma((df + 1) / 2) - lgamma(df / 2)
                - 0.5 * math.log(df * math.pi)
                - (df + 1) / 2 * math.log(1 + t * t / df))

        def chisq_cdf(x, df):
            return gamma_p(df / 2, x / 2)

        def f_cdf(x, d1, d2):
            if x <= 0:
                return 0.0
            return beta_i(d1 * x / (d1 * x + d2),
                          d1 / 2, d2 / 2)

        def log_comb(n, k):
            return (lgamma(n + 1) - lgamma(k + 1)
                    - lgamma(n - k + 1))

        def binom_pmf(k, n, p):
            if k < 0 or k > n:
                return 0.0
            if p == 0:
                return 1.0 if k == 0 else 0.0
            if p == 1:
                return 1.0 if k == n else 0.0
            return math.exp(log_comb(n, k) + k * math.log(p)
                            + (n - k) * math.log(1 - p))

        def binom_cdf(k, n, p):
            if k < 0:
                return 0.0
            if k >= n:
                return 1.0
            if p == 0:
                return 1.0
            if p == 1:
                return 0.0
            # Sum downward from pmf(k): exact for the
            # everyday sizes, no underflow at pmf(0).
            term = binom_pmf(k, n, p)
            total = term
            for i in range(k, 0, -1):
                term *= (i / (n - i + 1)) * ((1 - p) / p)
                total += term
            return min(total, 1.0)

        def poisson_pmf(k, mean):
            if mean == 0:
                return 1.0 if k == 0 else 0.0
            return math.exp(-mean + k * math.log(mean)
                            - lgamma(k + 1))

        def poisson_cdf(k, mean):
            if k < 0:
                return 0.0
            if mean == 0:
                return 1.0
            term = poisson_pmf(k, mean)
            total = term
            for i in range(k, 0, -1):
                term *= i / mean
                total += term
            return min(total, 1.0)

        def negbinom_pmf(x, r, p):
            return math.exp(
                log_comb(x + r - 1, x) + r * math.log(p)
                + x * math.log(1 - p))

        def negbinom_cdf(x, r, p):
            term = negbinom_pmf(x, r, p)
            total = term
            for i in range(x, 0, -1):
                term *= (i / (i + r - 1)) / (1 - p)
                total += term
            return min(total, 1.0)

        def hypgeom_pmf(x, sample, successes, population):
            return math.exp(
                log_comb(successes, x)
                + log_comb(population - successes,
                           sample - x)
                - log_comb(population, sample))

        def hypgeom_cdf(x, sample, successes, population):
            low = max(0, sample - (population - successes))
            if x < low:
                return 0.0
            term = hypgeom_pmf(x, sample, successes,
                               population)
            total = term
            for i in range(x, low, -1):
                term *= ((i / (successes - i + 1))
                         * ((population - successes
                             - sample + i) / (sample - i + 1)))
                total += term
            return min(total, 1.0)

        def df_arg(i):
            df = trunc(num(i))
            if df < 1:
                num_error()
            return df

        def prob_open(p):
            if not 0 < p < 1:
                num_error()
            return p

        # Legacy spellings that are the modern function.
        name = {"NORMDIST": "NORM.DIST",
                "NORMINV": "NORM.INV",
                "NORMSDIST": "NORM.S.DIST1",
                "NORMSINV": "NORM.S.INV",
                "LOGINV": "LOGNORM.INV",
                "BINOMDIST": "BINOM.DIST",
                "CRITBINOM": "BINOM.INV",
                "POISSON": "POISSON.DIST",
                "EXPONDIST": "EXPON.DIST",
                "GAMMADIST": "GAMMA.DIST",
                "GAMMAINV": "GAMMA.INV",
                "WEIBULL": "WEIBULL.DIST",
                "CONFIDENCE": "CONFIDENCE.NORM",
                "ZTEST": "Z.TEST", "TTEST": "T.TEST",
                "CHITEST": "CHISQ.TEST",
                "FTEST": "F.TEST"}.get(name, name)

        if name in ("NORM.DIST", "NORM.S.DIST",
                    "NORM.S.DIST1"):
            if name == "NORM.S.DIST1":
                arity(1)
                return _guard(norm_cdf(num(0)))
            if name == "NORM.S.DIST":
                arity(2)
                z, cumulative = num(0), bool_arg(1)
                return _guard(norm_cdf(z) if cumulative
                              else norm_pdf(z))
            arity(4)
            x, mean, sd = num(0), num(1), num(2)
            cumulative = bool_arg(3)
            if sd <= 0:
                num_error()
            z = (x - mean) / sd
            return _guard(norm_cdf(z) if cumulative
                          else norm_pdf(z) / sd)
        if name in ("NORM.INV", "NORM.S.INV",
                    "LOGNORM.INV"):
            if name == "NORM.S.INV":
                arity(1)
                return _guard(norm_inv(prob_open(num(0))))
            arity(3)
            p, mean, sd = prob_open(num(0)), num(1), num(2)
            if sd <= 0:
                num_error()
            z = norm_inv(p)
            if name == "LOGNORM.INV":
                return _guard(math.exp(mean + sd * z))
            return _guard(mean + sd * z)
        if name in ("LOGNORM.DIST", "LOGNORMDIST"):
            if name == "LOGNORMDIST":
                arity(3)
                cumulative = True
            else:
                arity(4)
                cumulative = bool_arg(3)
            x, mean, sd = num(0), num(1), num(2)
            if x <= 0 or sd <= 0:
                num_error()
            z = (math.log(x) - mean) / sd
            if cumulative:
                return _guard(norm_cdf(z))
            return _guard(norm_pdf(z) / (x * sd))
        if name in ("T.DIST", "T.DIST.RT", "T.DIST.2T",
                    "TDIST"):
            if name == "TDIST":
                arity(3)
                x, df, tails = num(0), df_arg(1), trunc(num(2))
                if x < 0 or tails not in (1, 2):
                    num_error()
                right = 0.5 * beta_i(
                    df / (df + x * x), df / 2, 0.5)
                return _guard(right if tails == 1
                              else 2 * right)
            if name == "T.DIST":
                arity(3)
                x, df = num(0), df_arg(1)
                cumulative = bool_arg(2)
                return _guard(t_cdf(x, df) if cumulative
                              else t_pdf(x, df))
            arity(2)
            x, df = num(0), df_arg(1)
            if name == "T.DIST.2T" and x < 0:
                num_error()
            # Right tail direct from the incomplete beta,
            # never 1 - cdf (that cancels to 0 far out).
            tail = 0.5 * beta_i(df / (df + x * x),
                                df / 2, 0.5)
            right = tail if x >= 0 else 1 - tail
            return _guard(right if name == "T.DIST.RT"
                          else 2 * tail)
        if name in ("T.INV", "T.INV.2T", "TINV"):
            arity(2)
            p, df = num(0), df_arg(1)
            if name == "T.INV":
                prob_open(p)
                return _guard(invert(
                    lambda t: t_cdf(t, df), p, -1.0, 1.0))
            if not 0 < p <= 1:
                num_error()
            if p == 1:
                return 0
            return _guard(invert(
                lambda t: t_cdf(t, df), 1 - p / 2, 0.0, 1.0))
        if name in ("CHISQ.DIST", "CHISQ.DIST.RT",
                    "CHIDIST"):
            if name == "CHISQ.DIST":
                arity(3)
                x, df = num(0), df_arg(1)
                cumulative = bool_arg(2)
                if x < 0:
                    num_error()
                if cumulative:
                    return _guard(chisq_cdf(x, df))
                if x == 0:
                    if df < 2:
                        num_error()
                    return 0.5 if df == 2 else 0.0
                return _guard(math.exp(
                    (df / 2 - 1) * math.log(x) - x / 2
                    - (df / 2) * math.log(2)
                    - lgamma(df / 2)))
            arity(2)
            x, df = num(0), df_arg(1)
            if x < 0:
                num_error()
            return _guard(gamma_q(df / 2, x / 2))
        if name in ("CHISQ.INV", "CHISQ.INV.RT", "CHIINV"):
            arity(2)
            p, df = num(0), df_arg(1)
            if name == "CHISQ.INV":
                if not 0 <= p < 1:
                    num_error()
                if p == 0:
                    return 0
            else:
                if not 0 < p <= 1:
                    num_error()
                if p == 1:
                    return 0
                p = 1 - p
            return _guard(invert(
                lambda x: chisq_cdf(x, df), p, 0.0,
                max(1.0, float(df))))
        if name in ("F.DIST", "F.DIST.RT", "FDIST"):
            if name == "F.DIST" or (name == "FDIST"
                                    and len(args) == 4):
                arity(4)
                x, d1, d2 = num(0), df_arg(1), df_arg(2)
                cumulative = bool_arg(3)
                if x < 0:
                    num_error()
                if cumulative:
                    return _guard(f_cdf(x, d1, d2))
                if x == 0:
                    if d1 < 2:
                        raise _CellError("#NUM!")
                    return 1.0 if d1 == 2 else 0.0
                return _guard(math.exp(
                    lgamma((d1 + d2) / 2) - lgamma(d1 / 2)
                    - lgamma(d2 / 2)
                    + (d1 / 2) * math.log(d1 / d2)
                    + (d1 / 2 - 1) * math.log(x)
                    - (d1 + d2) / 2
                    * math.log(1 + d1 * x / d2)))
            arity(3)
            x, d1, d2 = num(0), df_arg(1), df_arg(2)
            if x < 0:
                num_error()
            if x == 0:
                return 1.0
            return _guard(beta_i(
                d2 / (d2 + d1 * x), d2 / 2, d1 / 2))
        if name in ("F.INV", "F.INV.RT", "FINV"):
            arity(3)
            p, d1, d2 = num(0), df_arg(1), df_arg(2)
            if name == "F.INV":
                if not 0 <= p < 1:
                    num_error()
                if p == 0:
                    return 0
            else:
                if not 0 < p <= 1:
                    num_error()
                if p == 1:
                    return 0
                p = 1 - p
            return _guard(invert(
                lambda x: f_cdf(x, d1, d2), p, 0.0, 1.0))
        if name == "BINOM.DIST":
            arity(4)
            k, n, p = trunc(num(0)), trunc(num(1)), num(2)
            cumulative = bool_arg(3)
            if k < 0 or n < 0 or k > n or not 0 <= p <= 1:
                num_error()
            return _guard(binom_cdf(k, n, p) if cumulative
                          else binom_pmf(k, n, p))
        if name == "BINOM.DIST.RANGE":
            arity(3, 4)
            n, p = trunc(num(0)), num(1)
            low = trunc(num(2))
            high = trunc(num(3)) if len(args) == 4 else n
            if n < 0 or not 0 <= p <= 1 or low < 0 \
                    or high > n or high < low:
                num_error()
            total = 0.0
            term = binom_pmf(low, n, p)
            for i in range(low, high + 1):
                if i > low:
                    term *= ((n - i + 1) / i) * (p / (1 - p)) \
                        if 0 < p < 1 else 0.0
                    if p == 1:
                        term = 1.0 if i == n else 0.0
                total += term
            return _guard(min(total, 1.0))
        if name == "BINOM.INV":
            arity(3)
            n, p, alpha = trunc(num(0)), num(1), num(2)
            if n < 0 or not 0 <= p <= 1 \
                    or not 0 <= alpha <= 1:
                num_error()
            if alpha == 0 or p == 0:
                return 0
            if p == 1:
                return n
            # Smallest k with cdf(k) >= alpha; cdf is
            # monotone, so binary-search it.
            lo, hi = 0, n
            while lo < hi:
                mid = (lo + hi) // 2
                if binom_cdf(mid, n, p) >= alpha:
                    hi = mid
                else:
                    lo = mid + 1
            return lo
        if name == "POISSON.DIST":
            arity(3)
            k, mean = trunc(num(0)), num(1)
            cumulative = bool_arg(2)
            if k < 0 or mean < 0:
                num_error()
            return _guard(poisson_cdf(k, mean) if cumulative
                          else poisson_pmf(k, mean))
        if name == "EXPON.DIST":
            arity(3)
            x, rate = num(0), num(1)
            cumulative = bool_arg(2)
            if x < 0 or rate <= 0:
                num_error()
            if cumulative:
                return _guard(1 - math.exp(-rate * x))
            return _guard(rate * math.exp(-rate * x))
        if name == "GAMMA.DIST":
            arity(4)
            x, alpha, beta = num(0), num(1), num(2)
            cumulative = bool_arg(3)
            if x < 0 or alpha <= 0 or beta <= 0:
                num_error()
            if cumulative:
                return _guard(gamma_p(alpha, x / beta))
            if x == 0:
                if alpha < 1:
                    num_error()
                return 1.0 / beta if alpha == 1 else 0.0
            return _guard(math.exp(
                (alpha - 1) * math.log(x) - x / beta
                - lgamma(alpha) - alpha * math.log(beta)))
        if name == "GAMMA.INV":
            arity(3)
            p, alpha, beta = num(0), num(1), num(2)
            if not 0 <= p < 1 or alpha <= 0 or beta <= 0:
                num_error()
            if p == 0:
                return 0
            return _guard(beta * invert(
                lambda x: gamma_p(alpha, x), p, 0.0,
                max(1.0, alpha)))
        if name in ("GAMMALN", "GAMMALN.PRECISE"):
            arity(1)
            x = num(0)
            if x <= 0:
                num_error()
            return _guard(lgamma(x))
        if name == "GAMMA":
            arity(1)
            return _guard(gamma_fn(num(0)))
        if name in ("BETA.DIST", "BETADIST"):
            if name == "BETADIST":
                arity(3, 5)
                cumulative = True
                x, a, b = num(0), num(1), num(2)
                low = num(3) if len(args) >= 4 else 0.0
                high = num(4) if len(args) == 5 else 1.0
            else:
                arity(4, 6)
                x, a, b = num(0), num(1), num(2)
                cumulative = bool_arg(3)
                low = num(4) if len(args) >= 5 else 0.0
                high = num(5) if len(args) == 6 else 1.0
            if a <= 0 or b <= 0 or low >= high \
                    or x < low or x > high:
                num_error()
            scaled = (x - low) / (high - low)
            if cumulative:
                return _guard(beta_i(scaled, a, b))
            if scaled in (0.0, 1.0):
                edge = a if scaled == 0 else b
                if edge < 1:
                    num_error()
                if edge > 1:
                    return 0.0
                other = b if scaled == 0 else a
                return _guard(other / (high - low))
            return _guard(math.exp(
                (a - 1) * math.log(scaled)
                + (b - 1) * math.log(1 - scaled)
                - (lgamma(a) + lgamma(b) - lgamma(a + b)))
                / (high - low))
        if name in ("BETA.INV", "BETAINV"):
            arity(3, 5)
            p, a, b = num(0), num(1), num(2)
            low = num(3) if len(args) >= 4 else 0.0
            high = num(4) if len(args) == 5 else 1.0
            if not 0 <= p <= 1 or a <= 0 or b <= 0 \
                    or low >= high:
                num_error()
            if p == 0:
                return _guard(low)
            if p == 1:
                return _guard(high)
            scaled = invert(
                lambda x: beta_i(x, a, b), p, 0.0, 1.0)
            return _guard(low + scaled * (high - low))
        if name == "WEIBULL.DIST":
            arity(4)
            x, alpha, beta = num(0), num(1), num(2)
            cumulative = bool_arg(3)
            if x < 0 or alpha <= 0 or beta <= 0:
                num_error()
            if cumulative:
                return _guard(
                    1 - math.exp(-((x / beta) ** alpha)))
            if x == 0:
                if alpha < 1:
                    num_error()
                return 1.0 / beta if alpha == 1 else 0.0
            return _guard(
                (alpha / beta) * (x / beta) ** (alpha - 1)
                * math.exp(-((x / beta) ** alpha)))
        if name in ("HYPGEOM.DIST", "HYPGEOMDIST"):
            if name == "HYPGEOMDIST":
                arity(4)
                cumulative = False
            else:
                arity(5)
                cumulative = bool_arg(4)
            x = trunc(num(0))
            sample = trunc(num(1))
            successes = trunc(num(2))
            population = trunc(num(3))
            if x < 0 or sample < 0 or successes < 0 \
                    or population < 0 or sample > population \
                    or successes > population \
                    or x > sample or x > successes \
                    or sample - x > population - successes:
                num_error()
            if cumulative:
                return _guard(hypgeom_cdf(
                    x, sample, successes, population))
            return _guard(hypgeom_pmf(
                x, sample, successes, population))
        if name in ("NEGBINOM.DIST", "NEGBINOMDIST"):
            if name == "NEGBINOMDIST":
                arity(3)
                cumulative = False
            else:
                arity(4)
                cumulative = bool_arg(3)
            x, r, p = trunc(num(0)), trunc(num(1)), num(2)
            if x < 0 or r < 1 or not 0 < p < 1:
                num_error()
            return _guard(negbinom_cdf(x, r, p)
                          if cumulative
                          else negbinom_pmf(x, r, p))
        if name in ("CONFIDENCE.NORM", "CONFIDENCE.T"):
            arity(3)
            alpha, sd = num(0), num(1)
            size = trunc(num(2))
            if not 0 < alpha < 1 or sd <= 0 or size < 1:
                num_error()
            if name == "CONFIDENCE.NORM":
                return _guard(norm_inv(1 - alpha / 2)
                              * sd / math.sqrt(size))
            if size < 2:
                num_error()
            crit = invert(lambda t: t_cdf(t, size - 1),
                          1 - alpha / 2, 0.0, 1.0)
            return _guard(crit * sd / math.sqrt(size))
        if name in ("ERF", "ERF.PRECISE"):
            arity(1, 2) if name == "ERF" else arity(1)
            if len(args) == 2:
                return _guard(erf_fn(num(1))
                              - erf_fn(num(0)))
            return _guard(erf_fn(num(0)))
        if name in ("ERFC", "ERFC.PRECISE"):
            arity(1)
            return _guard(erfc_fn(num(0)))
        if name in ("DOLLAR", "FIXED"):
            if name == "DOLLAR":
                arity(1, 2)
                decimals = trunc(num(1)) \
                    if len(args) == 2 else 2
                no_commas = False
            else:
                arity(1, 3)
                decimals = trunc(num(1)) \
                    if len(args) >= 2 else 2
                no_commas = len(args) == 3 and bool_arg(2)
            if not -100 <= decimals <= 100:
                raise _CellError("#VALUE!")
            rounded = _round_half_away(num(0), decimals)
            negative = rounded < 0
            text = f"{abs(rounded):.{max(decimals, 0)}f}"
            whole, _, frac = text.partition(".")
            if not no_commas:
                whole = f"{int(whole):,}"
            shown = whole + ("." + frac if frac else "")
            if name == "DOLLAR":
                shown = "$" + shown
            return _guard(("-" if negative else "") + shown)
        if name == "PROB":
            arity(3, 4)
            xs = self.flat(args[:1], sheet_idx)
            probs = self.flat(args[1:2], sheet_idx)
            if len(xs) != len(probs):
                raise _CellError("#N/A")
            lower = num(2)
            upper = num(3) if len(args) == 4 else lower
            if upper < lower:
                lower, upper = upper, lower
            total = 0.0
            picked = 0.0
            for x_val, p_val in zip(xs, probs, strict=True):
                x_num = _agg_number(x_val)
                p_num = _agg_number(p_val)
                if x_num is None or p_num is None:
                    continue
                if not 0 < p_num <= 1:
                    num_error()
                total += p_num
                if lower <= x_num <= upper:
                    picked += p_num
            if abs(total - 1) > 1e-9:
                num_error()
            return _guard(picked)
        if name in ("Z.TEST", "T.TEST", "CHISQ.TEST",
                    "F.TEST"):
            return self._p41_test_call(
                name, args, sheet_idx, erfc_fn, beta_i,
                gamma_q, f_cdf)
        raise _CellError("#NAME?")

    def _p41_test_call(self, name, args, sheet_idx,  # noqa: PLR0912,PLR0913,PLR0915,PLR0917 — one branch per test shape
                       erfc_fn, beta_i, gamma_q, f_cdf):
        """Z.TEST / T.TEST / CHISQ.TEST / F.TEST
        (P41-OFFICE): one-tailed p-values as Excel spells
        them, verified against LibreOffice."""
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: float(_to_number(scalar(i)))  # noqa: E731

        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def nums(i):
            return [float(n) for v in
                    self.flat(args[i:i + 1], sheet_idx)
                    if (n := _agg_number(v)) is not None]

        def mean_var(values):
            count = len(values)
            mean = sum(values) / count
            var = (sum((v - mean) ** 2 for v in values)
                   / (count - 1)) if count > 1 else 0.0
            return count, mean, var

        if name == "Z.TEST":
            arity(2, 3)
            values = nums(0)
            if not values:
                raise _CellError("#N/A")
            count, mean, var = mean_var(values)
            sd = num(2) if len(args) == 3 else math.sqrt(var)
            if sd <= 0:
                raise _CellError(
                    "#NUM!" if len(args) == 3 else "#DIV/0!")
            z = (mean - num(1)) / (sd / math.sqrt(count))
            return _guard(
                0.5 * erfc_fn(z / math.sqrt(2)))
        if name == "F.TEST":
            arity(2)
            first, second = nums(0), nums(1)
            if len(first) < 2 or len(second) < 2:
                raise _CellError("#DIV/0!")
            _, _, var1 = mean_var(first)
            _, _, var2 = mean_var(second)
            if var1 == 0 or var2 == 0:
                raise _CellError("#DIV/0!")
            ratio = var1 / var2
            d1, d2 = len(first) - 1, len(second) - 1
            left = f_cdf(ratio, d1, d2)
            right = beta_i(d2 / (d2 + d1 * ratio),
                           d2 / 2, d1 / 2)
            return _guard(2 * min(left, right))
        if name == "CHISQ.TEST":
            arity(2)
            actual = self.flat(args[:1], sheet_idx)
            expected = self.flat(args[1:2], sheet_idx)
            if len(actual) != len(expected):
                raise _CellError("#N/A")
            pairs = []
            for a_val, e_val in zip(actual, expected,
                                    strict=True):
                a_num = _agg_number(a_val)
                e_num = _agg_number(e_val)
                if a_num is not None and e_num is not None:
                    pairs.append((float(a_num),
                                  float(e_num)))
            if len(pairs) < 2 or any(
                    e == 0 for _, e in pairs):
                raise _CellError("#DIV/0!")
            stat = sum((a - e) ** 2 / e for a, e in pairs)
            return _guard(gamma_q((len(pairs) - 1) / 2,
                                  stat / 2))
        # T.TEST: tails 1/2, type 1 paired, 2 equal
        # variance, 3 unequal variance (Welch).
        arity(4)
        first, second = nums(0), nums(1)
        tails, kind = int(num(2)), int(num(3))
        if tails not in (1, 2) or kind not in (1, 2, 3):
            raise _CellError("#NUM!")
        if kind == 1:
            raw1 = self.flat(args[:1], sheet_idx)
            raw2 = self.flat(args[1:2], sheet_idx)
            if len(raw1) != len(raw2):
                raise _CellError("#N/A")
            diffs = []
            for a_val, b_val in zip(raw1, raw2, strict=True):
                a_num = _agg_number(a_val)
                b_num = _agg_number(b_val)
                if a_num is not None and b_num is not None:
                    diffs.append(float(a_num)
                                 - float(b_num))
            if len(diffs) < 2:
                raise _CellError("#DIV/0!")
            count, mean, var = mean_var(diffs)
            if var == 0:
                raise _CellError("#DIV/0!")
            stat = mean / math.sqrt(var / count)
            df = count - 1
        else:
            if len(first) < 2 or len(second) < 2:
                raise _CellError("#DIV/0!")
            n1, mean1, var1 = mean_var(first)
            n2, mean2, var2 = mean_var(second)
            if kind == 2:
                pooled = ((n1 - 1) * var1 + (n2 - 1) * var2) \
                    / (n1 + n2 - 2)
                if pooled == 0:
                    raise _CellError("#DIV/0!")
                stat = (mean1 - mean2) / math.sqrt(
                    pooled * (1 / n1 + 1 / n2))
                df = n1 + n2 - 2
            else:
                if var1 == 0 and var2 == 0:
                    raise _CellError("#DIV/0!")
                se2 = var1 / n1 + var2 / n2
                stat = (mean1 - mean2) / math.sqrt(se2)
                df = se2 ** 2 / (
                    (var1 / n1) ** 2 / (n1 - 1)
                    + (var2 / n2) ** 2 / (n2 - 1))
                # Welch df stays fractional (verified
                # against LibreOffice; truncating it
                # moves the p-value in the 3rd decimal).
                if df < 1:
                    raise _CellError("#DIV/0!")
        right = 0.5 * beta_i(df / (df + stat * stat),
                             df / 2, 0.5)
        return _guard(right if tails == 1 else 2 * right)

    def _p42_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        # P42-OFFICE: the bond-coupon family recorded in
        # P41 (PRICE/YIELD/ACCRINT/COUP*/DURATION/
        # MDURATION/ODD* plus PRICEDISC/YIELDDISC/
        # PRICEMAT/YIELDMAT/ACCRINTM), mirroring the JS
        # p42Call exactly. Coupon dates anchor at
        # maturity (clamped to month end, verified
        # against LibreOffice 24.2.7.2); basis day
        # counts follow the P37/P39 rules (30/360 via
        # _yearfrac, actual for bases 1-3, coupon-period
        # length 360/freq, 365/freq on basis 3, actual
        # on basis 1). Domain errors are #NUM! (Excel;
        # LibreOffice spells them Err:502). ODDFPRICE/
        # ODDFYIELD read #VALUE! in LibreOffice 24.2 for
        # every valid shape probed, so those two follow
        # the documented Excel cash-flow structure and
        # reduce exactly to PRICE on a regular first
        # period; the rest are verified against
        # LibreOffice values both file directions.
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: float(_to_number(scalar(i)))  # noqa: E731

        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def num_error():
            raise _CellError("#NUM!")

        def freq_basis(freq_i, basis_i):
            freq = int(num(freq_i))
            basis = int(num(basis_i)) \
                if basis_i is not None and len(args) > basis_i \
                else 0
            if freq not in (1, 2, 4) \
                    or basis not in (0, 1, 2, 3, 4):
                num_error()
            return freq, basis

        def basis_only(basis_i):
            basis = int(num(basis_i)) \
                if len(args) > basis_i else 0
            if basis not in (0, 1, 2, 3, 4):
                num_error()
            return basis

        def count_days(start, end, basis):
            if end < start:
                return -count_days(end, start, basis)
            if basis in (1, 2, 3):
                return float((end - start).days)
            return float(round(
                _yearfrac(start, end, basis) * 360))

        def fraction(start, end, basis):
            if end < start:
                return -fraction(end, start, basis)
            if basis == 2:
                return (end - start).days / 360
            if basis == 3:
                return (end - start).days / 365
            return _yearfrac(start, end, basis)

        def period_days(pcd, ncd, freq, basis):
            if basis == 1:
                return float((ncd - pcd).days)
            return (365 if basis == 3 else 360) / freq

        def schedule(settle, maturity, freq):
            # (ncd, pcd, coupons remaining) on the
            # maturity-anchored schedule; settlement on a
            # coupon date makes it the previous date.
            if settle >= maturity:
                num_error()
            months = 12 // freq
            span = (maturity.year - settle.year) * 12 \
                + maturity.month - settle.month
            k = max(0, span // months - 1)
            while _add_months(maturity, -k * months) <= settle:
                k -= 1
                if k < 0:
                    num_error()
            while _add_months(
                    maturity, -(k + 1) * months) > settle:
                k += 1
            return (_add_months(maturity, -k * months),
                    _add_months(maturity, -(k + 1) * months),
                    k + 1)

        def regular(settle, maturity, freq, basis):
            ncd, pcd, count = schedule(settle, maturity, freq)
            return {
                "ncd": ncd, "pcd": pcd, "count": count,
                "a": count_days(pcd, settle, basis),
                "dsc": count_days(settle, ncd, basis),
                "e": period_days(pcd, ncd, freq, basis)}

        def price_regular(rate, yld, redemption, reg, freq):
            coupon = 100 * rate / freq
            exponent = reg["dsc"] / reg["e"]
            base = 1 + yld / freq
            if yld == 0:
                dirty = redemption + coupon * reg["count"]
            else:
                v = 1 / base
                dirty = redemption * v ** (
                    reg["count"] - 1 + exponent) \
                    + coupon * v ** exponent \
                    * (1 - v ** reg["count"]) / (1 - v)
            return dirty - coupon * reg["a"] / reg["e"]

        def solve_yield(price_of, target, freq):
            # Price falls as yield rises; bracket from
            # just above -freq (price unbounded) upward.
            def value(yld):
                try:
                    return price_of(yld)
                except OverflowError:
                    return math.inf
            delta = freq / 2
            low = -freq + delta
            while value(low) < target:
                delta /= 4
                if delta < 1e-15:
                    num_error()
                low = -freq + delta
            high = 1.0
            while value(high) > target:
                high *= 2
                if high > 1e15:
                    num_error()
            for _ in range(200):
                middle = (low + high) / 2
                if value(middle) > target:
                    low = middle
                else:
                    high = middle
            return (low + high) / 2

        def quasi_units(start, end, anchor, freq, basis):
            # Whole-and-part quasi-coupon periods from
            # start to end on the anchor schedule: each
            # overlap counted over its period length.
            months = 12 // freq
            span = (anchor.year - start.year) * 12 \
                + anchor.month - start.month
            k = span // months + 1
            while _add_months(anchor, -k * months) > start:
                k += 1
            while _add_months(
                    anchor, -(k - 1) * months) <= start:
                k -= 1
            total = 0.0
            guard = 0
            while True:
                q_start = _add_months(anchor, -k * months)
                q_end = _add_months(
                    anchor, -(k - 1) * months)
                overlap_start = max(start, q_start)
                overlap_end = min(end, q_end)
                if overlap_end > overlap_start:
                    total += count_days(
                        overlap_start, overlap_end, basis) \
                        / period_days(
                            q_start, q_end, freq, basis)
                if q_end >= end:
                    return total
                k -= 1
                guard += 1
                if guard > 100_000:
                    num_error()

        try:
            if name.startswith("COUP"):
                arity(3, 4)
                settle = _as_date(scalar(0))
                maturity = _as_date(scalar(1))
                freq, basis = freq_basis(2, 3)
                reg = regular(settle, maturity, freq, basis)
                if name == "COUPNCD":
                    return reg["ncd"]
                if name == "COUPPCD":
                    return reg["pcd"]
                if name == "COUPNUM":
                    return reg["count"]
                if name == "COUPDAYS":
                    return _guard(reg["e"])
                if name == "COUPDAYBS":
                    return _guard(reg["a"])
                return _guard(reg["dsc"])
            if name in ("PRICE", "YIELD", "DURATION",
                        "MDURATION"):
                if name in ("PRICE", "YIELD"):
                    arity(6, 7)
                    freq, basis = freq_basis(5, 6)
                else:
                    arity(5, 6)
                    freq, basis = freq_basis(4, 5)
                settle = _as_date(scalar(0))
                maturity = _as_date(scalar(1))
                rate = num(2)
                if rate < 0:
                    num_error()
                reg = regular(settle, maturity, freq, basis)
                if name == "YIELD":
                    price, redemption = num(3), num(4)
                    if price <= 0 or redemption <= 0:
                        num_error()
                    return _guard(solve_yield(
                        lambda y: price_regular(
                            rate, y, redemption, reg, freq),
                        price, freq))
                yld = num(3)
                if yld < 0:
                    num_error()
                if name == "PRICE":
                    redemption = num(4)
                    if redemption <= 0:
                        num_error()
                    return _guard(price_regular(
                        rate, yld, redemption, reg, freq))
                coupon = 100 * rate / freq
                exponent = reg["dsc"] / reg["e"]
                base = 1 + yld / freq
                dirty = 0.0
                weighted = 0.0
                for i in range(reg["count"]):
                    when = (i + exponent) / freq
                    cash = coupon + (
                        100 if i == reg["count"] - 1 else 0)
                    present = cash / base ** (i + exponent)
                    dirty += present
                    weighted += when * present
                if dirty <= 0:
                    num_error()
                duration = weighted / dirty
                return _guard(duration if name == "DURATION"
                              else duration / base)
            if name in ("ACCRINT", "ACCRINTM"):
                if name == "ACCRINT":
                    arity(6, 8)
                    issue = _as_date(scalar(0))
                    first = _as_date(scalar(1))
                    settle = _as_date(scalar(2))
                    rate, par = num(3), num(4)
                    freq, basis = freq_basis(5, 6)
                    start = issue
                    if len(args) == 8 and settle > first \
                            and not _to_bool(scalar(7)):
                        # Excel's calc_method FALSE (the
                        # eighth argument LibreOffice 24.2
                        # refuses, Err:504): accrue from
                        # the first interest date instead
                        # of issue once settlement is past
                        # it. TRUE keeps issue, the default.
                        start = first
                    if issue >= settle or rate <= 0 or par <= 0:
                        num_error()
                    # Basis 1 accrues actual/365 here
                    # (verified, leap spans included),
                    # unlike ACCRINTM's issue-year rule.
                    span = (settle - start).days / 365 \
                        if basis == 1 else fraction(
                            start, settle, basis)
                    return _guard(par * rate * span)
                arity(3, 5)
                issue = _as_date(scalar(0))
                settle = _as_date(scalar(1))
                rate = num(2)
                par = num(3) if len(args) > 3 else 1000.0
                basis = basis_only(4)
                if issue >= settle or rate <= 0 or par <= 0:
                    num_error()
                if basis == 1:
                    leap = issue.year % 4 == 0 and (
                        issue.year % 100 != 0
                        or issue.year % 400 == 0)
                    span = (settle - issue).days \
                        / (366 if leap else 365)
                else:
                    span = fraction(issue, settle, basis)
                return _guard(par * rate * span)
            if name in ("PRICEDISC", "YIELDDISC"):
                arity(4, 5)
                settle = _as_date(scalar(0))
                maturity = _as_date(scalar(1))
                basis = basis_only(4)
                if settle >= maturity:
                    num_error()
                if basis == 1:
                    leap = settle.year % 4 == 0 and (
                        settle.year % 100 != 0
                        or settle.year % 400 == 0)
                    span = (maturity - settle).days \
                        / (366 if leap else 365)
                else:
                    span = fraction(settle, maturity, basis)
                if name == "PRICEDISC":
                    discount, redemption = num(2), num(3)
                    if discount <= 0 or redemption <= 0:
                        num_error()
                    return _guard(
                        redemption * (1 - discount * span))
                price, redemption = num(2), num(3)
                if price <= 0 or redemption <= 0 or span <= 0:
                    num_error()
                return _guard(
                    (redemption - price) / price / span)
            if name in ("PRICEMAT", "YIELDMAT"):
                arity(5, 6)
                settle = _as_date(scalar(0))
                maturity = _as_date(scalar(1))
                issue = _as_date(scalar(2))
                rate = num(3)
                basis = basis_only(5)
                if settle >= maturity or issue >= settle \
                        or rate < 0:
                    num_error()
                # Each span carries its own basis
                # fraction (basis 1 is YEARFRAC's
                # actual/actual per span, verified).
                to_maturity = fraction(issue, maturity, basis)
                settle_span = fraction(settle, maturity, basis)
                accrued_span = fraction(issue, settle, basis)
                if name == "PRICEMAT":
                    yld = num(4)
                    if yld < 0:
                        num_error()
                    return _guard(
                        (100 + 100 * rate * to_maturity)
                        / (1 + yld * settle_span)
                        - 100 * rate * accrued_span)
                price = num(4)
                if price <= 0 or settle_span <= 0:
                    num_error()
                return _guard(
                    ((100 + 100 * rate * to_maturity)
                     / (price + 100 * rate * accrued_span)
                     - 1) / settle_span)
            if name in ("ODDFPRICE", "ODDFYIELD"):
                arity(8, 9)
                settle = _as_date(scalar(0))
                maturity = _as_date(scalar(1))
                issue = _as_date(scalar(2))
                first = _as_date(scalar(3))
                rate = num(4)
                redemption = num(6)
                freq, basis = freq_basis(7, 8)
                if not issue < settle < first <= maturity \
                        or rate < 0 or redemption <= 0:
                    num_error()
                months = 12 // freq
                coupon = 100 * rate / freq
                # A long first period (issue before the
                # quasi period that ends at the first
                # coupon) pays the accrued quasi units;
                # a short one pays the regular coupon.
                long_first = issue < _add_months(
                    first, -months)
                first_cash = coupon * quasi_units(
                    issue, first, first, freq, basis) \
                    if long_first else coupon
                accrued = coupon * quasi_units(
                    issue, settle, first, freq, basis)
                exponent = quasi_units(
                    settle, first, first, freq, basis)
                dates = []
                when = first
                while when < maturity:
                    dates.append(when)
                    when = _add_months(when, months)
                    if len(dates) > 100_000:
                        num_error()
                dates.append(maturity)

                def oddf_price(yld):
                    base = 1 + yld / freq
                    dirty = 0.0
                    for i in range(len(dates)):
                        cash = first_cash if i == 0 else coupon
                        if i == len(dates) - 1:
                            cash += redemption
                        dirty += cash / base ** (exponent + i)
                    return dirty - accrued

                if name == "ODDFPRICE":
                    yld = num(5)
                    if yld < 0:
                        num_error()
                    return _guard(oddf_price(yld))
                price = num(5)
                if price <= 0:
                    num_error()
                return _guard(solve_yield(
                    oddf_price, price, freq))
            if name in ("ODDLPRICE", "ODDLYIELD"):
                arity(7, 8)
                settle = _as_date(scalar(0))
                maturity = _as_date(scalar(1))
                last = _as_date(scalar(2))
                rate = num(3)
                redemption = num(5)
                freq, basis = freq_basis(6, 7)
                if not last < settle < maturity \
                        or rate < 0 or redemption <= 0:
                    num_error()
                # The final payment carries interest
                # from the last coupon to maturity and
                # discounts at simple yield over the
                # settlement span (verified against
                # LibreOffice, basis 1 included).
                final_span = fraction(last, maturity, basis)
                settle_span = fraction(settle, maturity, basis)
                accrued_span = fraction(last, settle, basis)
                if name == "ODDLPRICE":
                    yld = num(4)
                    if yld < 0:
                        num_error()
                    return _guard(
                        (redemption + 100 * rate * final_span)
                        / (1 + yld * settle_span)
                        - 100 * rate * accrued_span)
                price = num(4)
                if price <= 0 or settle_span <= 0:
                    num_error()
                return _guard(
                    ((redemption + 100 * rate * final_span)
                     / (price + 100 * rate * accrued_span)
                     - 1) / settle_span)
        except OverflowError:
            raise _CellError("#NUM!") from None
        raise _CellError("#VALUE!")

    def _p43_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        # P43-OFFICE: SUBTOTAL and AGGREGATE (the
        # filtered-total pair an ordinary sheet uses
        # daily — both read #NAME? before), the
        # French depreciation pair AMORDEGRC/AMORLINC
        # recorded as the last financial leftover in
        # P42, and ISERR/ERROR.TYPE. Semantics
        # verified against LibreOffice 24.2.7.2;
        # where Excel and LibreOffice differ, Excel
        # wins: bad function/options numbers are
        # #VALUE! (LibreOffice Err:502), MODE with no
        # repeat is #N/A and MEDIAN of nothing #NUM!
        # (LibreOffice #VALUE!), AMOR domain errors
        # are #NUM! (LibreOffice Err:502), and a
        # LARGE/SMALL k outside the data is #NUM!
        # (LibreOffice #VALUE!), as Sangam's own
        # LARGE/SMALL already answer.
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: float(_to_number(scalar(i)))  # noqa: E731

        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        if name in ("ISERR", "ERROR.TYPE"):
            arity(1)
            try:
                self.scalar(args[0], sheet_idx)
            except _CellError as exc:
                if name == "ISERR":
                    return exc.code != "#N/A"
                code = {"#NULL!": 1, "#DIV/0!": 2,
                        "#VALUE!": 3, "#REF!": 4,
                        "#NAME?": 5, "#NUM!": 6,
                        "#N/A": 7}.get(exc.code)
                if code is None:
                    # Sangam's own #CIRC!/#SPILL!/#CALC!
                    # have no Excel number.
                    raise _CellError("#N/A") from None
                return code
            if name == "ISERR":
                return False
            raise _CellError("#N/A")

        if name in ("AMORDEGRC", "AMORLINC"):
            arity(6, 7)
            cost, salvage = num(0), num(3)
            purchase = _as_date(scalar(1))
            first_end = _as_date(scalar(2))
            period = int(num(4))
            rate = num(5)
            basis = int(num(6)) if len(args) == 7 else 0
            if cost <= 0 or salvage < 0 or salvage > cost \
                    or purchase > first_end or period < 0 \
                    or rate <= 0 or basis not in (0, 1, 2, 3, 4):
                raise _CellError("#NUM!")
            # The first period is prorated by the
            # YEARFRAC from purchase to the end of the
            # first period (verified for all five
            # bases, basis 2 included).
            first_fraction = _yearfrac(
                purchase, first_end, basis)
            if name == "AMORLINC":
                annual = cost * rate
                first = annual * first_fraction
                if period == 0:
                    return _guard(first)
                # Later periods are the full annual
                # amount, the cumulative total capped
                # at cost - salvage (verified: the
                # last period takes only what is left,
                # then 0).
                before = first + (period - 1) * annual
                return _guard(min(
                    annual,
                    max(0.0, cost - salvage - before)))
            # AMORDEGRC: declining balance at rate
            # times the French coefficient for the
            # asset's life, each period rounded to a
            # whole number (verified, halves up).
            life = 1 / rate
            coefficient = (1 if life < 3 else
                           1.5 if life < 5 else
                           2 if life <= 6 else 2.5)
            book = cost
            amount = 0.0
            for index in range(period + 1):
                if index > 1_000_000:
                    # A period this far out with the
                    # book still moving is not a real
                    # schedule; an honest error beats a
                    # hung sheet.
                    raise _CellError("#NUM!")
                declining = book * rate * coefficient
                if index == 0:
                    declining *= first_fraction
                elif book - declining < salvage:
                    # The final split (verified): once
                    # a declining period would take
                    # the book under salvage, half the
                    # book is taken and every later
                    # period is 0 — even though the
                    # remaining half may sit under
                    # salvage.
                    amount = _round_half_away(book / 2, 0)
                    if index < period:
                        return 0
                    break
                amount = _round_half_away(declining, 0)
                if amount == 0 and index < period:
                    # The book no longer moves, so no
                    # later period can either.
                    return 0
                book -= amount
            return _guard(amount)

        # ---- SUBTOTAL / AGGREGATE ----
        def filter_hidden(idx, row):
            sheet = self.wb["sheets"][idx]
            for cond in sheet.get("filter") or []:
                ref = make_ref(row, cond["col"])
                try:
                    value = self.cell_value(idx, ref)
                except _CellError as exc:
                    value = exc.code
                shown = format_value(
                    value,
                    sheet["cells"].get(ref, {})
                    .get("fmt", "general"))
                if cond["text"].lower() not in shown.lower():
                    return True
            return False

        def nested_aggregate(idx, ref):
            key = (idx, ref)
            cached = self._nested_cache.get(key)
            if cached is not None:
                return cached
            cell = self.wb["sheets"][idx]["cells"].get(ref)
            raw = cell.get("v", "") if cell else ""
            found = False
            if raw.startswith("="):
                try:
                    stack = [self._parse(raw)]
                except _CellError:
                    stack = []
                while stack and not found:
                    node = stack.pop()
                    if isinstance(node, tuple):
                        if node and node[0] == "call" \
                                and node[1] in (
                                    "SUBTOTAL", "AGGREGATE"):
                            found = True
                        else:
                            stack.extend(node)
                    elif isinstance(node, list):
                        stack.extend(node)
            self._nested_cache[key] = found
            return found

        def collect(arg_nodes, ignore_manual,  # noqa: PLR0912,PLR0913,PLR0915,PLR0917 — one branch per argument shape
                    ignore_filter, ignore_nested,
                    ignore_errors, fn):
            """(value, direct) entries for the refs.

            A range argument skips hidden/filtered
            rows and (when asked) cells whose formula
            contains a nested SUBTOTAL/AGGREGATE —
            verified: any such call anywhere in the
            formula excludes the cell, while a direct
            single-cell reference to a subtotal still
            counts. COUNT never propagates an error
            cell and COUNTA counts it, as in Excel;
            the other functions propagate unless
            errors are being ignored.
            """
            entries = []
            for node in arg_nodes:
                bounds = None
                is_range = False
                if node[0] == "range":
                    bounds = self._range_bounds(
                        node, sheet_idx)
                    is_range = True
                elif node[0] == "ref":
                    idx = self.sheet_index(
                        node[1], sheet_idx)
                    row, col = parse_ref(node[2])
                    if not (1 <= row <= MAX_ROWS
                            and 1 <= col <= MAX_COLS):
                        raise _CellError("#REF!")
                    bounds = (idx, row, col, row, col)
                elif node[0] in ("name", "table", "isect",
                                 "rangeof", "spill") or (
                        node[0] == "call" and node[1] in (
                            "OFFSET", "INDIRECT", "INDEX")):
                    try:
                        bounds = self._ref_bounds(
                            node, sheet_idx)
                        is_range = True
                    except _CellError as exc:
                        if exc.code != "#VALUE!":
                            raise
                        bounds = None
                if bounds is not None:
                    idx, r1, c1, r2, c2 = bounds
                    sheet = self.wb["sheets"][idx]
                    hidden = set(
                        sheet.get("hidden_rows") or [])
                    for row in range(r1, r2 + 1):
                        if ignore_manual and row in hidden:
                            continue
                        if ignore_filter \
                                and sheet.get("filter") \
                                and filter_hidden(idx, row):
                            continue
                        for col in range(c1, c2 + 1):
                            ref = make_ref(row, col)
                            if is_range and ignore_nested \
                                    and nested_aggregate(
                                        idx, ref):
                                continue
                            try:
                                value = self.cell_value(
                                    idx, ref)
                            except _CellError as exc:
                                if ignore_errors \
                                        or fn == 2:
                                    continue
                                if fn == 3:
                                    entries.append(
                                        (exc, False))
                                    continue
                                raise
                            entries.append((value, False))
                    continue
                # An expression argument: AGGREGATE's
                # array form (SUBTOTAL refuses an
                # array, verified #VALUE!), or one
                # direct value.
                try:
                    if ignore_errors:
                        self._tolerant += 1
                        try:
                            value = self.node(
                                node, sheet_idx)
                        finally:
                            self._tolerant -= 1
                    else:
                        value = self.node(node, sheet_idx)
                except _CellError:
                    if ignore_errors:
                        continue
                    raise
                if isinstance(value, _Lambda):
                    raise _CellError("#CALC!")
                if isinstance(value, list):
                    if name == "SUBTOTAL":
                        raise _CellError("#VALUE!")
                    for item in value:
                        if isinstance(item, _CellError):
                            if ignore_errors or fn == 2:
                                continue
                            if fn == 3:
                                entries.append(
                                    (item, False))
                                continue
                            raise item
                        entries.append((item, False))
                else:
                    entries.append((value, True))
            return entries

        def aggregate_value(fn, entries, k):  # noqa: PLR0911,PLR0912,PLR0915 — one branch per function number
            def entry_number(entry):
                value, direct = entry
                if isinstance(value, _CellError):
                    return None
                if direct:
                    # A direct value counts the way a
                    # direct SUM argument does: TRUE
                    # is 1, a date its serial (both
                    # verified); text words are not
                    # numbers here either.
                    if isinstance(value, bool):
                        return 1 if value else 0
                    if isinstance(value, date):
                        return _a_number(value)
                return _agg_number(value)

            if fn == 3:
                # P51B87-F: as plain COUNTA, a ""
                # formula cell counts.
                return sum(
                    1 for value, _direct in entries
                    if value is not None)
            nums = [n for entry in entries
                    if (n := entry_number(entry))
                    is not None]
            if fn == 2:
                return len(nums)
            if fn == 9:
                return _guard(sum(nums))
            if fn == 1:
                if not nums:
                    raise _CellError("#DIV/0!")
                return _guard(sum(nums) / len(nums))
            if fn in (4, 5):
                if not nums:
                    return 0
                return max(nums) if fn == 4 else min(nums)
            if fn == 6:
                result = 1
                for value in nums:
                    result = _guard(result * value)
                return result if nums else 0
            if fn in (7, 8, 10, 11):
                sample = fn in (7, 10)
                if len(nums) < (2 if sample else 1):
                    raise _CellError("#DIV/0!")
                mean = sum(nums) / len(nums)
                variance = sum(
                    (v - mean) ** 2 for v in nums) / (
                    len(nums) - 1 if sample
                    else len(nums))
                return _guard(
                    math.sqrt(variance)
                    if fn in (7, 8) else variance)
            if fn == 12:
                if not nums:
                    raise _CellError("#NUM!")
                ordered = sorted(nums)
                middle = len(ordered) // 2
                if len(ordered) % 2:
                    return ordered[middle]
                return _guard(
                    (ordered[middle - 1]
                     + ordered[middle]) / 2)
            if fn == 13:
                counts: dict = {}
                for value in nums:
                    counts[value] = counts.get(value, 0) + 1
                best = max(counts.values(), default=0)
                if best < 2:
                    raise _CellError("#N/A")
                return next(v for v in nums
                            if counts[v] == best)
            ordered = sorted(nums)
            if fn in (14, 15):
                pick = int(k)
                if pick < 1 or pick > len(ordered):
                    raise _CellError("#NUM!")
                return ordered[-pick] if fn == 14 \
                    else ordered[pick - 1]
            if fn in (16, 17):
                if fn == 16:
                    fraction = k
                    if not 0 <= fraction <= 1:
                        raise _CellError("#NUM!")
                else:
                    quart = int(k)
                    if not 0 <= quart <= 4:
                        raise _CellError("#NUM!")
                    fraction = quart / 4
                if not ordered:
                    raise _CellError("#NUM!")
                return _guard(_percentile(
                    ordered, fraction * 100))
            # 18/19: the exclusive percentile/quartile.
            if fn == 18:
                fraction = k
            else:
                quart = int(k)
                if quart not in (1, 2, 3):
                    raise _CellError("#NUM!")
                fraction = quart / 4
            rank = fraction * (len(ordered) + 1)
            if not ordered or rank < 1 \
                    or rank > len(ordered):
                raise _CellError("#NUM!")
            low = int(rank)
            if low >= len(ordered):
                return _guard(ordered[-1])
            return _guard(
                ordered[low - 1]
                + (ordered[low] - ordered[low - 1])
                * (rank - low))

        if name == "SUBTOTAL":
            if len(args) < 2:
                raise _CellError("#VALUE!")
            function = int(num(0))
            if 101 <= function <= 111:
                ignore_manual = True
                function -= 100
            elif 1 <= function <= 11:
                ignore_manual = False
            else:
                raise _CellError("#VALUE!")
            entries = collect(
                args[1:], ignore_manual,
                # Filter-hidden rows never count in a
                # SUBTOTAL, whichever function number
                # (Excel); manually hidden rows count
                # for 1-11 and not for 101-111
                # (verified).
                ignore_filter=True,
                ignore_nested=True,
                ignore_errors=False, fn=function)
            return aggregate_value(function, entries, None)
        # AGGREGATE
        if len(args) < 3:
            raise _CellError("#VALUE!")
        function = int(num(0))
        options = int(num(1))
        if not 1 <= function <= 19 \
                or not 0 <= options <= 7:
            raise _CellError("#VALUE!")
        ignore_nested = options in (0, 1, 2, 3)
        ignore_hidden = options in (1, 3, 5, 7)
        ignore_errors = options in (2, 3, 6, 7)
        if function >= 14:
            if len(args) != 4:
                raise _CellError("#VALUE!")
            k = num(3)
            ref_args = args[2:3]
        else:
            k = None
            ref_args = args[2:]
        entries = collect(
            ref_args, ignore_hidden, ignore_hidden,
            ignore_nested, ignore_errors, fn=function)
        return aggregate_value(function, entries, k)

    def _p44_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        # P44-OFFICE: the database family (DSUM and
        # kin, recorded in P43) and the matrix family
        # (MMULT/MINVERSE/MDETERM/MUNIT). Semantics
        # verified against LibreOffice 24.2.7.2;
        # where Excel and LibreOffice differ, Excel
        # wins: a bad field/criteria label is #VALUE!
        # (LibreOffice Err:504), DGET with several
        # matches is #NUM! (Err:502) and with none
        # #VALUE! (verified), sample/population
        # spread of too few values is #DIV/0!
        # (LibreOffice #NUM!), a non-square or
        # mismatched matrix is #VALUE! (Err:502) and
        # a singular inverse is #NUM! (Err:502).
        # MUNIT is Excel 2013, so it rides _xlfn. in
        # XLSX (bare reads #NAME? in LibreOffice,
        # verified) and bare in ODS (verified); the
        # rest are pre-2007 and ride bare in both.
        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        if name in ("MMULT", "MINVERSE", "MDETERM", "MUNIT"):
            if name == "MUNIT":
                arity(1)
                size = int(_to_number(
                    self.scalar(args[0], sheet_idx)))
                if size < 1 or size * size > MAX_RANGE_CELLS:
                    raise _CellError("#VALUE!")
                return _array_from_grid([
                    [1 if r == c else 0 for c in range(size)]
                    for r in range(size)])

            def matrix(node):
                grid = self._grid(node, sheet_idx)
                out = []
                for row in grid:
                    line = []
                    for value in row:
                        if isinstance(
                                value, (bool, int, float, date)):
                            line.append(float(_a_number(value)))
                        else:
                            # Text (numeric text too) and
                            # blanks are #VALUE! (verified);
                            # an error cell already raised
                            # its own code in _grid.
                            raise _CellError("#VALUE!")
                    out.append(line)
                return out

            if name == "MMULT":
                arity(2)
                left = matrix(args[0])
                right = matrix(args[1])
                if len(left[0]) != len(right):
                    raise _CellError("#VALUE!")
                return _array_from_grid([
                    [_guard(sum(left[r][k] * right[k][c]
                                 for k in range(len(right))))
                     for c in range(len(right[0]))]
                    for r in range(len(left))])
            arity(1)
            grid = matrix(args[0])
            size = len(grid)
            if any(len(row) != size for row in grid):
                raise _CellError("#VALUE!")
            # Gauss-Jordan with partial pivoting, the
            # same steps in the JS mirror so both
            # engines answer bit-for-bit alike. A
            # pivot that vanishes against the matrix
            # scale is a singular matrix: MDETERM
            # answers 0 there, MINVERSE #NUM!.
            scale = max((abs(v) for row in grid for v in row),
                        default=0.0)
            work = [row[:] + [1.0 if r == c else 0.0
                               for c in range(size)]
                    for r, row in enumerate(grid)]
            determinant = 1.0
            for col in range(size):
                pivot = max(range(col, size),
                            key=lambda r: abs(work[r][col]))
                if abs(work[pivot][col]) <= 1e-12 * scale:
                    if name == "MDETERM":
                        return 0
                    raise _CellError("#NUM!")
                if pivot != col:
                    work[col], work[pivot] = \
                        work[pivot], work[col]
                    determinant = -determinant
                head = work[col][col]
                determinant *= head
                work[col] = [v / head for v in work[col]]
                for r in range(size):
                    if r != col and work[r][col] != 0:
                        factor = work[r][col]
                        work[r] = [
                            v - factor * p
                            for v, p in zip(work[r], work[col],
                                            strict=True)]
            if name == "MDETERM":
                return _guard(determinant)
            return _array_from_grid([
                [_guard(v) for v in row[size:]]
                for row in work])

        # ---- database family ----
        arity(3)

        def read_grid(node):
            """(grid, bounds): cell errors ride as their
            _CellError so an error in a column nobody
            reads never poisons the answer (verified:
            DSUM ignores an error yield in a record
            the criteria exclude); only a matching
            record's field, or a tested criteria
            column, propagates it."""
            try:
                bounds = self._ref_bounds(node, sheet_idx)
            except _CellError as exc:
                if exc.code != "#VALUE!":
                    raise
                return self._grid(node, sheet_idx), None
            idx, r1, c1, r2, c2 = bounds
            grid = []
            for r in range(r1, r2 + 1):
                row = []
                for c in range(c1, c2 + 1):
                    try:
                        row.append(self.cell_value(
                            idx, make_ref(r, c)))
                    except _CellError as exc:
                        row.append(exc)
                grid.append(row)
            return grid, bounds

        def label_key(value):
            if isinstance(value, str):
                return ("text", value.strip().lower())
            if isinstance(value, bool):
                return ("bool", value)
            if isinstance(value, (int, float)):
                return ("number", float(value))
            if isinstance(value, date):
                return ("date", value)
            return None

        database, db_bounds = read_grid(args[0])
        criteria, crit_bounds = read_grid(args[2])
        if not database or not database[0] \
                or not criteria or not criteria[0]:
            raise _CellError("#VALUE!")
        headers = database[0]
        width = len(headers)

        field_value = self.scalar(args[1], sheet_idx)
        if field_value is _MISSING:
            # An omitted field counts matching records
            # (verified for DCOUNT/DCOUNTA); the other
            # functions have nothing to aggregate.
            if name not in ("DCOUNT", "DCOUNTA"):
                raise _CellError("#VALUE!")
            field = None
        elif isinstance(field_value, (bool, int, float)):
            # A column number, truncating (verified,
            # TRUE reads as column 1); outside the
            # database is #VALUE! (verified).
            field = int(field_value) - 1
            if not 0 <= field < width:
                raise _CellError("#VALUE!")
        elif isinstance(field_value, str):
            wanted = label_key(field_value)
            field = next(
                (i for i, header in enumerate(headers)
                 if label_key(header) == wanted), None)
            if field is None:
                raise _CellError("#VALUE!")
        else:
            raise _CellError("#VALUE!")

        # Each criteria column either names a database
        # column (case-insensitive label, verified) or
        # is a computed column: a blank or unmatched
        # header whose formula cells answer TRUE/FALSE
        # per record, relative rows shifting from the
        # first data row (Excel; LibreOffice answers
        # Err:504 there, verified — Excel wins). A
        # constant under an unmatched header is
        # #VALUE! (LibreOffice Err:504).
        crit_columns = []
        for header in criteria[0]:
            key = label_key(header)
            match = next(
                (i for i, db_header in enumerate(headers)
                 if key is not None
                 and label_key(db_header) == key), None)
            crit_columns.append(match)

        def shift_ref(ref, delta):
            parsed = _REF_RE.match(ref)
            if parsed is None or parsed.group(3) == "$":
                return ref
            row = int(parsed.group(4)) + delta
            if not 1 <= row <= MAX_ROWS:
                raise _CellError("#REF!")
            return (f"{parsed.group(1)}{parsed.group(2)}"
                    f"{row}")

        def shifted(node, delta):
            if isinstance(node, tuple):
                if node and node[0] in ("ref", "spill"):
                    return (node[0], node[1],
                            shift_ref(node[2], delta))
                if node and node[0] == "range":
                    return ("range", node[1],
                            shift_ref(node[2], delta),
                            shift_ref(node[3], delta))
                return tuple(shifted(item, delta)
                             for item in node)
            if isinstance(node, list):
                return [shifted(item, delta) for item in node]
            return node

        def computed_test(row_index, col_index, record_row):
            if crit_bounds is None or db_bounds is None:
                raise _CellError("#VALUE!")
            idx, r1, c1, _r2, _c2 = crit_bounds
            cell = self.wb["sheets"][idx]["cells"].get(
                make_ref(r1 + row_index, c1 + col_index))
            raw = cell.get("v", "") if cell else ""
            if not raw.startswith("="):
                raise _CellError("#VALUE!")
            delta = record_row - (db_bounds[1] + 1)
            value = self.node(
                shifted(self._parse(raw), delta), idx)
            if isinstance(value, list):
                if len(value) != 1:
                    raise _CellError("#VALUE!")
                value = value[0]
            return _to_bool(value)

        crit_rows = criteria[1:] or [[None] * len(criteria[0])]
        matching = []
        for record_index, record in enumerate(database[1:]):
            record_row = (db_bounds[1] + 1 + record_index
                          if db_bounds else record_index + 2)
            for row_index, crit_row in enumerate(crit_rows, 1):
                ok = True
                for j, crit_value in enumerate(crit_row):
                    if crit_value is None or crit_value == "":
                        continue  # a blank criteria cell
                        # restricts nothing (verified)
                    column = crit_columns[j]
                    if column is None:
                        if not computed_test(
                                row_index, j, record_row):
                            ok = False
                            break
                        continue
                    if isinstance(crit_value, _CellError):
                        raise crit_value
                    cell = record[column]
                    if isinstance(cell, _CellError):
                        raise cell
                    if not _criteria_match(cell, crit_value):
                        ok = False
                        break
                if ok:
                    matching.append(record)
                    break

        if name == "DGET":
            if not matching:
                raise _CellError("#VALUE!")
            if len(matching) > 1:
                raise _CellError("#NUM!")
            value = matching[0][field]
            if isinstance(value, _CellError):
                raise value
            return 0 if value is None else value
        if field is None:
            return len(matching)
        values = [record[field] for record in matching]
        for value in values:
            if isinstance(value, _CellError):
                # Even DCOUNT/DCOUNTA propagate a
                # matching record's error (verified).
                raise value
        if name == "DCOUNTA":
            return sum(1 for v in values
                       if v is not None and v != "")
        nums = [n for v in values
                if (n := _agg_number(v)) is not None]
        if name == "DCOUNT":
            return len(nums)
        if name == "DSUM":
            return _guard(sum(nums))
        if name == "DAVERAGE":
            if not nums:
                raise _CellError("#DIV/0!")
            return _guard(sum(nums) / len(nums))
        if name in ("DMAX", "DMIN"):
            if not nums:
                return 0
            return max(nums) if name == "DMAX" else min(nums)
        if name == "DPRODUCT":
            result = 1
            for value in nums:
                result = _guard(result * value)
            return result if nums else 0
        sample = name in ("DSTDEV", "DVAR")
        if len(nums) < (2 if sample else 1):
            raise _CellError("#DIV/0!")
        mean = sum(nums) / len(nums)
        variance = sum((v - mean) ** 2 for v in nums) / (
            len(nums) - 1 if sample else len(nums))
        return _guard(math.sqrt(variance)
                      if name.startswith("DSTDEV")
                      else variance)

    def _p45_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        # P45-OFFICE: the engineering conversions
        # recorded in P44 — BIN2DEC/HEX2DEC/OCT2DEC and
        # kin, CONVERT, COMPLEX and the IM* complex
        # family. Semantics verified against
        # LibreOffice 24.2.7.2; where Excel and
        # LibreOffice differ, Excel wins: invalid
        # digits, out-of-range values and bad places
        # are #NUM! (LibreOffice Err:502), an unknown
        # or incompatible CONVERT unit is #N/A
        # (Err:502), CONVERT factors are the exact
        # definitions (LibreOffice carries slightly
        # stale constants for a few units, and its
        # flb/MTON factors are wrong), and a complex
        # coefficient of 1 is omitted (LibreOffice
        # writes 2+1i from IMSQRT/IMPOWER). IMDIV is
        # Excel's quotient; IMQUOTIENT and IMCOTH are
        # not Excel/LibreOffice functions (#NAME?
        # there, verified) and calculate in Sangam
        # only. Everything else is pre-2007 and rides
        # bare in XLSX and ODS (verified, the
        # IMSINH/IMCOSH/IMTAN/IMCOT/IMSEC/IMCSC/
        # IMSECH/IMCSCH group included: bare
        # calculates in LibreOffice, _xlfn. reads
        # #NAME? there).
        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def scalar(i):
            return self.scalar(args[i], sheet_idx)

        # ---- base conversions ----
        if name in _BASE_CONVERSIONS:
            src, dst = _BASE_CONVERSIONS[name]
            arity(1, 2 if dst != "DEC" else 1)
            places = None
            if len(args) == 2:
                raw_places = scalar(1)
                if raw_places is not _MISSING:
                    if isinstance(raw_places, bool):
                        raise _CellError("#NUM!")
                    places = int(_to_number(raw_places))
                    if not 1 <= places <= 10:
                        raise _CellError("#NUM!")
            if src == "DEC":
                value = int(_to_number(scalar(0)))
            else:
                raw = scalar(0)
                if isinstance(raw, bool):
                    text = "1" if raw else "0"
                elif isinstance(raw, (int, float)):
                    if raw < 0 or int(raw) != raw:
                        raise _CellError("#NUM!")
                    text = str(int(raw))
                elif isinstance(raw, str):
                    text = raw
                elif raw is None or raw is _MISSING:
                    text = ""
                else:
                    raise _CellError("#NUM!")
                base, width = _BASE_WIDTHS[src]
                digits = "0123456789ABCDEF"[:base]
                if len(text) > 10 or any(
                        char not in digits
                        for char in text.upper()):
                    raise _CellError("#NUM!")
                unsigned = int(text, base) if text else 0
                # A full-width value whose top bit is set
                # is negative (two's complement).
                value = unsigned - (1 << width) \
                    if unsigned >= (1 << (width - 1)) \
                    else unsigned
            if dst == "DEC":
                return value
            base, width = _BASE_WIDTHS[dst]
            low, high = -(1 << (width - 1)), \
                (1 << (width - 1)) - 1
            if not low <= value <= high:
                raise _CellError("#NUM!")
            digits = "0123456789ABCDEF"
            if value < 0:
                # Negative answers are always the full
                # 10-character two's complement; places
                # is validated above but ignored here
                # (verified).
                rest = value + (1 << width)
                out = ""
                for _ in range(10):
                    out = digits[rest % base] + out
                    rest //= base
                return out
            out = digits[0] if value == 0 else ""
            rest = value
            while rest:
                out = digits[rest % base] + out
                rest //= base
            if places is not None:
                if places < len(out):
                    raise _CellError("#NUM!")
                out = out.rjust(places, "0")
            return out

        # ---- CONVERT ----
        if name == "CONVERT":
            arity(3)
            number = _to_number(scalar(0))
            units = []
            for i in (1, 2):
                raw = scalar(i)
                if not isinstance(raw, str):
                    raise _CellError("#N/A")
                units.append(_convert_unit(raw))
            (from_group, from_factor, _from_base), \
                (to_group, to_factor, _to_base) = units
            if from_group != to_group:
                raise _CellError("#N/A")
            if from_group == "temperature":
                return _guard(_convert_temperature(
                    number, units[0], units[1]))
            return _guard(number * from_factor / to_factor)

        # ---- COMPLEX and the IM* family ----
        if name == "COMPLEX":
            arity(2, 3)
            real = _to_number(scalar(0))
            imag = _to_number(scalar(1))
            suffix = "i"
            if len(args) == 3:
                raw = scalar(2)
                if raw is not _MISSING:
                    if raw not in ("i", "j"):
                        raise _CellError("#VALUE!")
                    suffix = raw
            return _complex_text(real, imag, suffix)

        def complex_arg(i):
            return _parse_complex(scalar(i))

        if name in ("IMSUM", "IMPRODUCT"):
            if not args:
                raise _CellError("#VALUE!")
            parts = [complex_arg(i)
                     for i in range(len(args))]
            suffix = next(
                (s for _r, _i, s in parts if s), "i")
            if name == "IMSUM":
                real = sum(r for r, _i, _s in parts)
                imag = sum(i for _r, i, _s in parts)
            else:
                real, imag = 1.0, 0.0
                for r, i, _s in parts:
                    real, imag = real * r - imag * i, \
                        real * i + imag * r
            return _complex_result(real, imag, suffix)

        if name in ("IMSUB", "IMDIV", "IMQUOTIENT"):
            arity(2)
            (a, b, suffix_a), (c, d, suffix_b) = \
                complex_arg(0), complex_arg(1)
            suffix = suffix_a or suffix_b or "i"
            if name == "IMSUB":
                return _complex_result(
                    a - c, b - d, suffix)
            return _complex_result(
                *_complex_divide(a, b, c, d), suffix)

        if name == "IMPOWER":
            arity(2)
            a, b, suffix = complex_arg(0)
            power = _to_number(scalar(1))
            if a == 0 and b == 0:
                if power <= 0:
                    raise _CellError("#NUM!")
                return _complex_result(0, 0, suffix or "i")
            radius = math.hypot(a, b) ** power
            angle = power * math.atan2(b, a)
            return _complex_result(
                radius * math.cos(angle),
                radius * math.sin(angle), suffix or "i")

        arity(1)
        a, b, suffix = complex_arg(0)
        suffix = suffix or "i"
        if name == "IMABS":
            return _guard(math.hypot(a, b))
        if name == "IMREAL":
            return _guard(a)
        if name == "IMAGINARY":
            return _guard(b)
        if name == "IMARGUMENT":
            if a == 0 and b == 0:
                raise _CellError("#NUM!")
            return math.atan2(b, a)
        if name == "IMCONJUGATE":
            return _complex_result(a, -b, suffix)
        if name == "IMEXP":
            scale = math.exp(a) if a < 710 else math.inf
            return _complex_result(
                scale * math.cos(b), scale * math.sin(b),
                suffix)
        if name in ("IMLN", "IMLOG10", "IMLOG2"):
            if a == 0 and b == 0:
                raise _CellError("#NUM!")
            radius = math.hypot(a, b)
            angle = math.atan2(b, a)
            if name == "IMLN":
                return _complex_result(
                    math.log(radius), angle, suffix)
            if name == "IMLOG10":
                return _complex_result(
                    math.log10(radius),
                    angle / math.log(10), suffix)
            return _complex_result(
                math.log2(radius), angle / math.log(2),
                suffix)
        if name == "IMSQRT":
            radius = math.hypot(a, b)
            real = math.sqrt((radius + a) / 2)
            imag = math.sqrt((radius - a) / 2)
            if b < 0:
                imag = -imag
            return _complex_result(real, imag, suffix)
        # Trig and hyperbolic family, via sin/cos and
        # sinh/cosh pairs so both engines take the
        # same steps.
        def pair(kind):
            if kind == "sin":
                return (math.sin(a) * _cosh(b),
                        math.cos(a) * _sinh(b))
            if kind == "cos":
                return (math.cos(a) * _cosh(b),
                        -math.sin(a) * _sinh(b))
            if kind == "sinh":
                return (_sinh(a) * math.cos(b),
                        _cosh(a) * math.sin(b))
            return (_cosh(a) * math.cos(b),
                    _sinh(a) * math.sin(b))

        shapes = {
            "IMSIN": ("sin", None), "IMCOS": ("cos", None),
            "IMSINH": ("sinh", None),
            "IMCOSH": ("cosh", None),
            "IMTAN": ("sin", "cos"),
            "IMCOT": ("cos", "sin"),
            "IMSEC": (None, "cos"),
            "IMCSC": (None, "sin"),
            "IMSECH": (None, "cosh"),
            "IMCSCH": (None, "sinh"),
            "IMCOTH": ("cosh", "sinh"),
        }
        top, bottom = shapes[name]
        if bottom is None:
            real, imag = pair(top)
            return _complex_result(real, imag, suffix)
        num_r, num_i = (1.0, 0.0) if top is None \
            else pair(top)
        den_r, den_i = pair(bottom)
        return _complex_result(
            *_complex_divide(num_r, num_i, den_r, den_i),
            suffix)

    def _p46_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        # P46-OFFICE: the recorded tail — SUMX2MY2/
        # SUMX2PY2/SUMXMY2, RANDARRAY and ARRAYTOTEXT/
        # VALUETOTEXT/NUMBERVALUE. SUMX* are pre-2007
        # and ride bare in XLSX and ODS (verified in
        # LibreOffice 24.2.7.2 both directions).
        # NUMBERVALUE is Excel 2013: _xlfn. in XLSX
        # (bare reads #NAME? in LibreOffice, verified),
        # bare in ODS where LibreOffice calculates it
        # natively (verified; its ODS->XLSX conversion
        # writes _xlfn.NUMBERVALUE). RANDARRAY rides
        # _xlfn._xlws. and ARRAYTOTEXT/VALUETOTEXT
        # _xlfn. in XLSX, preserved under the same
        # spellings in ODS: LibreOffice 24.2 cannot
        # calculate those three in either format or
        # spelling (verified #NAME?), so their
        # semantics follow Excel's documented
        # behaviour and the ODS export note names
        # them. Where Excel and LibreOffice differ on
        # NUMBERVALUE, Excel wins: an empty text is 0
        # (LibreOffice #VALUE!), only the first
        # character of a separator argument counts
        # (LibreOffice Err:502), and omitted
        # separators are the English "." and ","
        # (LibreOffice reads its locale, which under
        # a POSIX locale rejects "1,000.5" outright).
        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def scalar(i):
            return self.scalar(args[i], sheet_idx)

        # ---- SUMX2MY2 / SUMX2PY2 / SUMXMY2 ----
        if name in ("SUMX2MY2", "SUMX2PY2", "SUMXMY2"):
            arity(2)
            grids = [self._grid(arg, sheet_idx)
                     for arg in args]
            shape = (len(grids[0]), len(grids[0][0]))
            if (len(grids[1]), len(grids[1][0])) != shape:
                raise _CellError("#VALUE!")

            def element(value):
                # Verified: an empty cell is 0, TRUE is
                # 1, numeric text counts, plain text is
                # #VALUE! (unlike SUMPRODUCT's 0), and
                # an error cell propagates.
                if isinstance(value, date):
                    return _a_number(value)
                return _to_number(value)

            total = 0
            for r in range(shape[0]):
                for c in range(shape[1]):
                    x = element(grids[0][r][c])
                    y = element(grids[1][r][c])
                    if name == "SUMX2MY2":
                        total += x * x - y * y
                    elif name == "SUMX2PY2":
                        total += x * x + y * y
                    else:
                        total += (x - y) * (x - y)
            return _guard(total)

        # ---- RANDARRAY ----
        if name == "RANDARRAY":
            # Volatile, honestly, like RAND (P37-OFFICE):
            # a fresh draw on every recalculation.
            arity(0, 5)

            def dimension(i):
                if i >= len(args):
                    return 1
                raw = scalar(i)
                if raw is _MISSING:
                    return 1
                if raw is None:
                    # A blank cell reference is #CALC!
                    # in Excel, unlike an omitted
                    # argument.
                    raise _CellError("#CALC!")
                return int(_to_number(raw))

            rows, cols = dimension(0), dimension(1)
            if rows < 1 or cols < 1:
                raise _CellError("#CALC!")
            if rows * cols > MAX_RANGE_CELLS:
                raise _CellError("#VALUE!")

            def bound(i, default):
                if i >= len(args):
                    return default
                raw = scalar(i)
                if raw is _MISSING or raw is None:
                    return default
                return _to_number(raw)

            low, high = bound(2, 0), bound(3, 1)
            whole = False
            if len(args) == 5:
                raw = scalar(4)
                if raw is not _MISSING and raw is not None:
                    whole = _to_bool(raw)
            if low > high:
                raise _CellError("#VALUE!")
            if whole and (int(low) != low
                          or int(high) != high):
                raise _CellError("#VALUE!")
            if whole:
                values = [random.randint(int(low), int(high))
                          for _ in range(rows * cols)]
            else:
                values = [_guard(low + random.random()
                                  * (high - low))
                          for _ in range(rows * cols)]
            return _Array(values, rows, cols)

        # ---- ARRAYTOTEXT / VALUETOTEXT ----
        if name in ("ARRAYTOTEXT", "VALUETOTEXT"):
            arity(1, 2)
            fmt = 0
            if len(args) == 2:
                raw = scalar(1)
                if raw is not _MISSING and raw is not None:
                    fmt = int(_to_number(raw))
                if fmt not in (0, 1):
                    raise _CellError("#VALUE!")

            def render(value):  # noqa: PLR0911 — one return per value kind
                # Errors render as their code text, as
                # in Excel — they never propagate here.
                if isinstance(value, _CellError):
                    return value.code
                if isinstance(value, _Lambda):
                    raise _CellError("#CALC!")
                if value is _OMITTED:
                    raise _CellError("#VALUE!")
                if value is None or value is _MISSING:
                    return ""
                if isinstance(value, bool):
                    return "TRUE" if value else "FALSE"
                if isinstance(value, date):
                    # General format shows the serial.
                    return _complex_number_text(
                        _a_number(value))
                if isinstance(value, (int, float)):
                    return _complex_number_text(value)
                text = str(value)
                if fmt == 1:
                    return '"' + text.replace(
                        '"', '""') + '"'
                return text

            # Tolerant evaluation: error cells ride as
            # elements so they can render as text.
            self._tolerant += 1
            try:
                try:
                    value = self.node(args[0], sheet_idx)
                except _CellError as exc:
                    value = exc
            finally:
                self._tolerant -= 1
            if name == "VALUETOTEXT":
                if isinstance(value, list):
                    rendered = [render(v) for v in value]
                    if isinstance(value, _Array):
                        return _Array(rendered, value.rows,
                                      value.cols)
                    return _Array(rendered, 1, len(rendered))
                return _guard(render(value))
            if isinstance(value, _Array):
                grid = value.grid()
            elif isinstance(value, list):
                grid = [list(value)]
            elif value is None or value is _MISSING:
                # A lone blank is #VALUE! in Excel
                # (ARRAYTOTEXT("") is {""} strict).
                raise _CellError("#VALUE!")
            else:
                grid = [[value]]
            if fmt == 0:
                return _guard(", ".join(
                    render(v) for row in grid for v in row))
            return _guard("{" + ";".join(
                ",".join(render(v) for v in row)
                for row in grid) + "}")

        # ---- NUMBERVALUE ----
        arity(1, 3)
        separators = []
        for i, default in ((1, "."), (2, ",")):
            if i >= len(args):
                separators.append(default)
                continue
            raw = scalar(i)
            if raw is _MISSING or raw is None:
                separators.append(default)
            elif isinstance(raw, str) and raw:
                # Only the first character counts
                # (Excel; LibreOffice Err:502).
                separators.append(raw[0])
            else:
                raise _CellError("#VALUE!")
        decimal_sep, group_sep = separators
        if decimal_sep == group_sep:
            raise _CellError("#VALUE!")

        def parse(value):  # noqa: PLR0912 — one branch per text shape
            if isinstance(value, _CellError):
                raise value
            if isinstance(value, _Lambda):
                raise _CellError("#CALC!")
            if value is _OMITTED:
                raise _CellError("#VALUE!")
            if value is None or value is _MISSING:
                return 0
            if isinstance(value, (bool, int, float, date)):
                # A non-text value passes through
                # (TRUE verified in LibreOffice).
                return value
            text = str(value).replace(" ", "")
            if not text:
                # Empty text is 0 in Excel
                # (LibreOffice #VALUE!).
                return 0
            percent = 0
            while text.endswith("%"):
                percent += 1
                text = text[:-1]
            if not text:
                return 0
            sign = 1
            if text[0] in "+-":
                sign = -1 if text[0] == "-" else 1
                text = text[1:]
            exponent = 0
            if decimal_sep not in "eE" \
                    and group_sep not in "eE":
                for marker in ("e", "E"):
                    if marker in text:
                        text, _sep, exp_text = \
                            text.partition(marker)
                        if not re.fullmatch(
                                r"[+-]?\d+", exp_text):
                            raise _CellError("#VALUE!")
                        exponent = int(exp_text)
                        break
            if text.count(decimal_sep) > 1:
                raise _CellError("#VALUE!")
            whole, _sep, fraction = text.partition(
                decimal_sep)
            if group_sep in fraction:
                raise _CellError("#VALUE!")
            whole = whole.replace(group_sep, "")
            if not whole and not fraction:
                raise _CellError("#VALUE!")
            if not whole.isdigit() and whole:
                raise _CellError("#VALUE!")
            if not fraction.isdigit() and fraction:
                raise _CellError("#VALUE!")
            number = float(
                f"{whole or '0'}.{fraction or '0'}"
                f"e{exponent}")
            return _guard(sign * number / 100 ** percent)

        value = self.node(args[0], sheet_idx)
        if isinstance(value, list):
            parsed = [parse(v) for v in value]
            if isinstance(value, _Array):
                return _Array(parsed, value.rows,
                              value.cols)
            return _Array(parsed, 1, len(parsed))
        return parse(value)

    def _p47_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        # P47-OFFICE: the next recorded #NAME? family —
        # BESSELI/J/K/Y, DELTA, GESTEP, FREQUENCY and
        # REPLACE are pre-2007 and ride bare in XLSX and
        # ODS (verified calculating in LibreOffice
        # 24.2.7.2 both formats). EXPAND (Excel 365)
        # rides _xlfn._xlws. and ENCODEURL (Excel 2013)
        # _xlfn. in XLSX. EXPAND is preserved under
        # that spelling in ODS, where LibreOffice 24.2
        # reads it #NAME? (verified) and the export
        # note names it; ENCODEURL rides
        # COM.MICROSOFT. in ODS and LibreOffice
        # calculates it in both formats (verified).
        # Bessel K/Y at x <= 0 and a negative order are
        # #NUM! in Excel (LibreOffice Err:502, verified).
        # Sangam's Bessel values are the accurate series
        # values; LibreOffice/Excel BESSELK differs by
        # about 1e-8 relative (their approximation).
        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def scalar(i):
            return self.scalar(args[i], sheet_idx)

        def num(i):
            value = scalar(i)
            if isinstance(value, date):
                return _a_number(value)
            return _to_number(value)

        # ---- BESSELI / BESSELJ / BESSELK / BESSELY ----
        if name in ("BESSELI", "BESSELJ", "BESSELK",
                    "BESSELY"):
            arity(2)
            x = float(num(0))
            order = int(num(1))
            if order < 0:
                raise _CellError("#NUM!")
            kind = name[-1]
            if kind in ("K", "Y") and x <= 0:
                raise _CellError("#NUM!")
            return _guard(_bessel(kind, x, order))

        # ---- DELTA / GESTEP ----
        if name in ("DELTA", "GESTEP"):
            arity(1, 2)
            value = num(0)
            other = num(1) if len(args) == 2 else 0
            if name == "DELTA":
                return 1 if value == other else 0
            return 1 if value >= other else 0

        # ---- FREQUENCY ----
        if name == "FREQUENCY":
            arity(2)

            def readings(arg):
                # A range/array reads element by element:
                # numbers and booleans count, text and
                # blanks are ignored (verified). A scalar
                # must be a number: scalar text or a blank
                # reference is #VALUE! (verified).
                value = self.node(arg, sheet_idx)
                if isinstance(value, list):
                    out = []
                    for item in value:
                        if isinstance(item, _CellError):
                            raise item
                        if isinstance(item, bool):
                            out.append(1 if item else 0)
                        elif isinstance(item, (int, float)):
                            out.append(item)
                        elif isinstance(item, date):
                            out.append(_a_number(item))
                    return out
                if isinstance(value, bool):
                    return [1 if value else 0]
                if isinstance(value, (int, float)):
                    return [value]
                if isinstance(value, date):
                    return [_a_number(value)]
                raise _CellError("#VALUE!")

            data = readings(args[0])
            bins = sorted(readings(args[1]))
            counts = []
            counted = 0
            for edge in bins:
                upto = sum(1 for v in data if v <= edge)
                counts.append(upto - counted)
                counted = upto
            counts.append(len(data) - counted)
            return _Array(counts, len(counts), 1)

        # ---- REPLACE ----
        if name == "REPLACE":
            arity(4)
            text = _to_text(scalar(0))
            start = int(num(1))
            count = int(num(2))
            if start < 1 or count < 0:
                raise _CellError("#VALUE!")
            new = _to_text(scalar(3))
            return _guard(text[:start - 1] + new
                          + text[start - 1 + count:])

        # ---- EXPAND ----
        if name == "EXPAND":
            arity(2, 4)
            grid = self._grid(args[0], sheet_idx)
            cur_rows = len(grid)
            cur_cols = len(grid[0]) if grid else 0

            def dimension(i, current):
                if i >= len(args):
                    return current
                raw = scalar(i)
                if raw is _MISSING:
                    return current
                return int(_to_number(raw))

            rows = dimension(1, cur_rows)
            cols = dimension(2, cur_cols)
            if rows < cur_rows or cols < cur_cols:
                raise _CellError("#VALUE!")
            if rows * cols > MAX_RANGE_CELLS:
                raise _CellError("#VALUE!")
            pad = _CellError("#N/A")
            if len(args) == 4:
                try:
                    raw = self.node(args[3], sheet_idx)
                except _CellError as exc:
                    raw = exc
                if isinstance(raw, list):
                    if len(raw) != 1:
                        raise _CellError("#VALUE!")
                    raw = raw[0]
                if isinstance(raw, _Lambda):
                    raise _CellError("#CALC!")
                if raw is not _MISSING:
                    pad = raw
            out = []
            for r in range(rows):
                for c in range(cols):
                    if r < cur_rows and c < cur_cols:
                        out.append(grid[r][c])
                    else:
                        out.append(pad)
            return _Array(out, rows, cols)

        # ---- ENCODEURL ----
        arity(1)

        def encode(value):
            if isinstance(value, _CellError):
                raise value
            text = _to_text(value)
            safe = ("ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                    "abcdefghijklmnopqrstuvwxyz"
                    "0123456789-_.~")
            return _guard("".join(
                chr(byte) if chr(byte) in safe
                else f"%{byte:02X}"
                for byte in text.encode("utf-8")))

        value = self.node(args[0], sheet_idx)
        if isinstance(value, list):
            encoded = [encode(v) for v in value]
            if isinstance(value, _Array):
                return _Array(encoded, value.rows,
                              value.cols)
            return _Array(encoded, 1, len(encoded))
        return encode(value)

    def _p48_call(self, name, args, sheet_idx):  # noqa: PLR0911,PLR0912 — one branch per function shape
        # P48-OFFICE: the reference-inspection family —
        # HYPERLINK and AREAS are pre-2007 and ride bare
        # in XLSX and ODS (verified calculating in
        # LibreOffice 24.2.7.2 both formats);
        # ISFORMULA, FORMULATEXT, SHEET and SHEETS are
        # Excel 2013 and ride _xlfn. in XLSX (bare
        # reads #NAME? in LibreOffice, verified), bare
        # in ODS except FORMULATEXT, whose native ODS
        # spelling is FORMULA (verified by conversion
        # both ways). CELL joined in P51B89-F with only answers
        # Sangam truly knows (see its branch); INFO
        # stays #NAME?: its system/release answers
        # would fake an Excel platform identity.
        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def bounds():
            # The reference the argument points at, or
            # None when it is not a reference at all (a
            # plain value, an unknown name). A reference
            # outside the sheet stays #REF!.
            try:
                return self._ref_bounds(args[0], sheet_idx)
            except _CellError as exc:
                if exc.code in ("#VALUE!", "#NAME?"):
                    return None
                raise

        # ---- HYPERLINK ----
        if name == "HYPERLINK":
            arity(1, 2)
            link = _to_text(self.scalar(args[0], sheet_idx))
            if len(args) == 2:
                return _guard(_to_text(
                    self.scalar(args[1], sheet_idx)))
            return _guard(link)

        # ---- ISFORMULA / FORMULATEXT ----
        if name in ("ISFORMULA", "FORMULATEXT"):
            arity(1)
            found = bounds()
            if found is None:
                # A plain value holds no formula
                # (verified): ISFORMULA is FALSE,
                # FORMULATEXT is #N/A.
                if name == "ISFORMULA":
                    return False
                raise _CellError("#N/A")
            idx, r1, c1, r2, c2 = found
            if r1 != r2 or c1 != c2:
                # A range is not one formula cell:
                # ISFORMULA is FALSE, FORMULATEXT is
                # #VALUE! (both verified).
                if name == "ISFORMULA":
                    return False
                raise _CellError("#VALUE!")
            cell = self.wb["sheets"][idx]["cells"].get(
                make_ref(r1, c1))
            raw = cell.get("v", "") if cell else ""
            if not isinstance(raw, str) \
                    or not raw.startswith("="):
                if name == "ISFORMULA":
                    return False
                raise _CellError("#N/A")
            return True if name == "ISFORMULA" else _guard(raw)

        # ---- SHEET / SHEETS ----
        if name in ("SHEET", "SHEETS"):
            arity(0, 1)
            if not args:
                return sheet_idx + 1 if name == "SHEET" \
                    else len(self.wb["sheets"])
            found = bounds()
            if found is not None:
                # SHEETS of a reference counts the sheets
                # it spans — one here, as 3-D references
                # do not parse yet (verified).
                return found[0] + 1 if name == "SHEET" else 1
            if name == "SHEET":
                # A sheet name as text reads that sheet
                # (verified); an unknown name is #N/A
                # (LibreOffice Err:502, verified).
                value = self.scalar(args[0], sheet_idx)
                if isinstance(value, str) \
                        and value.lower() in self.by_name:
                    return self.by_name[value.lower()] + 1
                if isinstance(value, str):
                    raise _CellError("#N/A")
            raise _CellError("#VALUE!")

        # ---- CELL (P51B89-F) ----
        # CELL is pre-2007 and rides bare in XLSX/ODS
        # (verified calculating in LibreOffice). Only
        # answers Sangam truly knows are given: the
        # reference's address/row/col, its contents and
        # type (v/l/b, verified), its column width in
        # Excel units (the same px/7 the XLSX export
        # writes), the format code of Sangam's own fmt
        # (general G, number F2, percent P2, currency
        # C2 — the decimals its export formats carry;
        # date has no exact Excel code, so G, as
        # LibreOffice answers an unlisted format), a
        # text label's left-align prefix, and honest
        # zeros/empty for protect/color/parentheses/
        # filename (Sangam has no cell locking, no
        # negative-colour or parenthesis formats, and
        # the workbook carries no file path — Excel's
        # unsaved-workbook filename is ""). INFO stays
        # #NAME?: its system/release/memory answers
        # would fake a platform identity.
        if name == "CELL":
            arity(1, 2)
            info = _to_text(
                self.scalar(args[0], sheet_idx)).strip().lower()
            if info not in ("address", "row", "col",
                            "contents", "type", "width",
                            "format", "prefix", "protect",
                            "color", "parentheses",
                            "filename"):
                raise _CellError("#VALUE!")
            if len(args) == 2:
                try:
                    idx, r1, c1, _r2, _c2 = self._ref_bounds(
                        args[1], sheet_idx)
                except _CellError as exc:
                    if exc.code in ("#VALUE!", "#NAME?"):
                        # A plain value is not a cell
                        # (verified: #REF!).
                        raise _CellError("#REF!") from None
                    raise
            elif self.current is not None:
                idx = sheet_idx
                r1, c1 = self.current
            else:
                raise _CellError("#VALUE!")
            if info == "address":
                return f"${col_to_letters(c1)}${r1}"
            if info == "row":
                return r1
            if info == "col":
                return c1
            if info == "filename":
                return ""
            if info in ("protect", "color", "parentheses"):
                return 0
            sheet = self.wb["sheets"][idx]
            if info == "width":
                px = sheet.get("col_widths", {}).get(
                    col_to_letters(c1), DEFAULT_COL_WIDTH)
                return int(px / 7 + 0.5)
            cell = sheet["cells"].get(make_ref(r1, c1))
            if info == "format":
                return {"number": "F2", "percent": "P2",
                        "currency": "C2"}.get(
                            (cell or {}).get("fmt"), "G")
            try:
                value = self.cell_value(idx, make_ref(r1, c1))
            except _CellError:
                if info == "contents":
                    raise
                # An error cell's type is v (verified).
                return "v" if info == "type" else ""
            if value is None:
                return {"contents": 0, "type": "b"}.get(
                    info, "")
            if isinstance(value, str):
                if info == "contents":
                    return _guard(value)
                return "l" if info == "type" else "'"
            if info == "contents":
                return value
            return "v" if info == "type" else ""

        # ---- AREAS ----
        arity(1)
        # P51B98-F: a union reference counts its areas
        # (AREAS((A1:B2,D1:E2)) = 2, LibreOffice-verified;
        # it read #VALUE!). Every part must still be a
        # reference, as a plain value is #VALUE!.
        areas = self._area_nodes(args[0], sheet_idx)
        if len(areas) > 1:
            for area_node, context in areas:
                try:
                    self._ref_bounds(area_node, context)
                except _CellError as exc:
                    if exc.code in ("#VALUE!", "#NAME?"):
                        raise _CellError("#VALUE!") from None
                    raise
            return len(areas)
        if bounds() is None:
            raise _CellError("#VALUE!")
        return 1

    def _p49_call(self, name, args, sheet_idx):  # noqa: PLR0911,PLR0912,PLR0915 — one branch per function shape
        # P49-OFFICE: the DBCS/width text family recorded
        # in P48. LEFTB/RIGHTB/MIDB/LENB/FINDB/SEARCHB/
        # REPLACEB, ASC and JIS are pre-2007 and ride
        # bare in XLSX and ODS (verified calculating in
        # LibreOffice 24.2.7.2). BAHTTEXT bare reads
        # #NAME? there; _xlfn. in XLSX and
        # COM.MICROSOFT. in ODS calculate (verified).
        # PHONETIC reads #NAME? there in every spelling
        # (verified); Sangam stores no furigana reading,
        # so it returns the cell text itself, Excel's
        # answer when no reading is stored, and the ODS
        # export note names it. INFO stays #NAME?
        # (P48 record: no faked platform identity).
        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def scalar(i):
            return self.scalar(args[i], sheet_idx)

        def num(i):
            return _to_number(scalar(i))

        # LibreOffice's byte-width table, extracted
        # whole-BMP by probe (LENB of every codepoint):
        # width 2 exactly on these ranges, astral
        # characters count 4, everything else 1.
        wide = ((0x1100, 0x11FF), (0x2E80, 0x2FDF),
                (0x2FF0, 0x31EF), (0x3200, 0x4DBF),
                (0x4E00, 0xA4CF), (0xAC00, 0xD7AF),
                (0xE000, 0xFAFF), (0xFE30, 0xFE4F),
                (0xFF00, 0xFFEF))

        def width(char):
            code = ord(char)
            if code > 0xFFFF:
                return 4
            return 2 if any(lo <= code <= hi
                            for lo, hi in wide) else 1

        def byte_len(text):
            return sum(width(char) for char in text)

        def byte_slice(text, start, end):
            # Bytes [start, end); a character only half
            # inside reads as one space (verified).
            out, offset = [], 0
            for char in text:
                size = width(char)
                if offset >= start and offset + size <= end:
                    out.append(char)
                elif offset < end and offset + size > start:
                    out.append(" ")
                offset += size
            return "".join(out)

        # ---- LENB / LEFTB / RIGHTB / MIDB ----
        if name == "LENB":
            arity(1)
            return byte_len(_to_text(scalar(0)))
        if name in ("LEFTB", "RIGHTB"):
            arity(1, 2)
            text = _to_text(scalar(0))
            count = int(num(1)) if len(args) == 2 else 1
            if count < 0:
                raise _CellError("#VALUE!")
            if name == "LEFTB":
                return _guard(byte_slice(text, 0, count))
            return _guard(byte_slice(
                text, byte_len(text) - count,
                byte_len(text)))
        if name == "MIDB":
            arity(3)
            text = _to_text(scalar(0))
            start, count = int(num(1)), int(num(2))
            if start < 1 or count < 0:
                raise _CellError("#VALUE!")
            return _guard(byte_slice(
                text, start - 1, start - 1 + count))

        # ---- FINDB / SEARCHB ----
        if name in ("FINDB", "SEARCHB"):
            arity(2, 3)
            needle = _to_text(scalar(0))
            haystack = _to_text(scalar(1))
            start = int(num(2)) if len(args) == 3 else 1
            if start < 1 or start > byte_len(haystack) + 1:
                raise _CellError("#VALUE!")
            if not needle:
                # Excel FIND/SEARCH of "" is the start
                # position; LibreOffice FINDB("") is
                # #VALUE! (verified) — Excel kept.
                return start
            offset = 0
            for index, char in enumerate(haystack):
                if offset >= start - 1:
                    if name == "FINDB":
                        hit = haystack.startswith(
                            needle, index)
                    else:
                        hit = re.match(
                            _wildcard_regex(needle),
                            haystack[index:],
                            re.IGNORECASE | re.DOTALL)
                    if hit:
                        return offset + 1
                offset += width(char)
            raise _CellError("#VALUE!")

        # ---- REPLACEB ----
        if name == "REPLACEB":
            arity(4)
            text = _to_text(scalar(0))
            start, count = int(num(1)), int(num(2))
            if start < 1 or count < 0:
                raise _CellError("#VALUE!")
            new = _to_text(scalar(3))
            # A start past the end appends, as REPLACE
            # does here; LibreOffice REPLACEB errors
            # there (verified) — Excel kept.
            return _guard(
                byte_slice(text, 0, start - 1) + new
                + byte_slice(text, start - 1 + count,
                             byte_len(text)))

        # Half-width katakana FF61-FF9F and their
        # full-width forms, in codepoint order.
        half = ("｡｢｣､･ｦｧｨｩｪｫｬｭｮｯｰ"
                "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄ"
                "ﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖ"
                "ﾗﾘﾙﾚﾛﾜﾝﾞﾟ")
        full = ("。「」、・ヲァィゥェォャュョッー"
                "アイウエオカキクケコサシスセソタチツテト"
                "ナニヌネノハヒフヘホマミムメモヤユヨ"
                "ラリルレロワン゛゜")
        to_full = dict(zip(half, full, strict=True))
        to_half = {v: k for k, v in to_full.items()}
        # Voiced kana have no single half-width form:
        # ASC writes the base plus ﾞ/ﾟ (verified).
        voiced = {
            "ガ": "ｶﾞ", "ギ": "ｷﾞ", "グ": "ｸﾞ", "ゲ": "ｹﾞ",
            "ゴ": "ｺﾞ", "ザ": "ｻﾞ", "ジ": "ｼﾞ", "ズ": "ｽﾞ",
            "ゼ": "ｾﾞ", "ゾ": "ｿﾞ", "ダ": "ﾀﾞ", "ヂ": "ﾁﾞ",
            "ヅ": "ﾂﾞ", "デ": "ﾃﾞ", "ド": "ﾄﾞ", "バ": "ﾊﾞ",
            "ビ": "ﾋﾞ", "ブ": "ﾌﾞ", "ベ": "ﾍﾞ", "ボ": "ﾎﾞ",
            "パ": "ﾊﾟ", "ピ": "ﾋﾟ", "プ": "ﾌﾟ", "ペ": "ﾍﾟ",
            "ポ": "ﾎﾟ", "ヴ": "ｳﾞ", "ヷ": "ﾜﾞ", "ヸ": "ヰﾞ",
            "ヹ": "ヱﾞ", "ヺ": "ｦﾞ"}
        # JIS composes base + ﾞ/ﾟ back, except ウ + ﾞ
        # which stays ウ゛ (verified); ヲ/ワ compose to
        # ヺ/ヷ (verified).
        compose = {to_full[v[0]] + v[1]: k
                   for k, v in voiced.items()
                   if len(v) == 2 and v[0] in half
                   and k != "ヴ"}

        # ---- ASC ----
        if name == "ASC":
            arity(1)
            out = []
            for char in _to_text(scalar(0)):
                code = ord(char)
                if 0xFF01 <= code <= 0xFF5E:
                    out.append(chr(code - 0xFEE0))
                elif char == "￥":
                    out.append("\\")
                elif char in voiced:
                    out.append(voiced[char])
                else:
                    out.append(to_half.get(char, char))
            return _guard("".join(out))

        # ---- JIS / DBCS ----
        # DBCS is Excel's legacy name for JIS (same
        # half-width -> full-width conversion); it was
        # #NAME? in Sangam (P51B91-F). LibreOffice
        # 24.2 reads bare DBCS #NAME? (verified), so
        # file export canonicalises it to JIS below.
        if name in ("JIS", "DBCS"):
            arity(1)
            out = []
            for char in _to_text(scalar(0)):
                code = ord(char)
                if char in ("ﾞ", "ﾟ") and out:
                    joined = compose.get(out[-1] + char)
                    if joined is not None:
                        out[-1] = joined
                        continue
                    # ウ + ﾞ stays ウ゛, never ヴ (verified).
                    out.append(to_full[char])
                elif char in to_full:
                    out.append(to_full[char])
                elif char == "\\":
                    out.append("￥")
                elif 0x21 <= code <= 0x7E:
                    out.append(chr(code + 0xFEE0))
                else:
                    out.append(char)
            return _guard("".join(out))

        # ---- PHONETIC ----
        if name == "PHONETIC":
            arity(1)
            value = self.node(args[0], sheet_idx)
            if isinstance(value, list):
                # A range reads its top-left cell.
                value = value[0] if value else None
            return _guard(_to_text(value))

        # ---- BAHTTEXT ----
        arity(1)
        value = num(0)
        # Round to whole satang half-up on the entered
        # decimal text, so 1.005 is 101 satang exactly
        # as LibreOffice answers (verified), never a
        # float artefact.
        from decimal import ROUND_HALF_UP, Decimal  # noqa: PLC0415
        satang = int((Decimal(repr(abs(value))) * 100)
                     .quantize(Decimal("1"),
                               rounding=ROUND_HALF_UP))
        digits = ("ศูนย์", "หนึ่ง", "สอง", "สาม", "สี่",
                  "ห้า", "หก", "เจ็ด", "แปด", "เก้า")
        places = ("", "สิบ", "ร้อย", "พัน", "หมื่น",
                  "แสน")

        def group_words(group):
            # One six-digit group; เอ็ด only when the
            # tens digit is present (101 is หนึ่งร้อยหนึ่ง,
            # 11 is สิบเอ็ด — both verified).
            out = []
            for place in range(5, -1, -1):
                digit = group // 10 ** place % 10
                if not digit:
                    continue
                if place == 1 and digit == 1:
                    out.append("สิบ")
                elif place == 1 and digit == 2:
                    out.append("ยี่สิบ")
                elif place == 0 and digit == 1 \
                        and group // 10 % 10:
                    out.append("เอ็ด")
                else:
                    out.append(digits[digit]
                               + places[place])
            return "".join(out)

        def baht_words(amount):
            if not amount:
                return digits[0]
            out, level = [], 0
            while amount:
                group = amount % 1_000_000
                if group:
                    out.append(group_words(group)
                               + "ล้าน" * level)
                amount //= 1_000_000
                level += 1
            return "".join(reversed(out))

        baht, sat = divmod(satang, 100)
        if sat and baht:
            shown = (baht_words(baht) + "บาท"
                     + group_words(sat) + "สตางค์")
        elif sat:
            shown = group_words(sat) + "สตางค์"
        else:
            shown = baht_words(baht) + "บาทถ้วน"
        # The minus word rides even when the amount
        # rounds to zero (verified: -0.004).
        return _guard(("ลบ" if value < 0 else "") + shown)

    # ---- P50-OFFICE aggregation family ----
    def _aggregator(self, node, sheet_idx, error="#VALUE!"):
        """(lambda, eta name or None) for an aggregator
        argument (P50-OFFICE): a LAMBDA, a LET/defined-name
        lambda (those win, as everywhere), or an
        eta-reduced function name (SUM, PERCENTOF, ...).
        An unknown bare name stays #NAME?; anything else
        that is not a lambda is the caller's error."""
        if node[0] == "name" and node[1] is None:
            upper = node[2].upper()
            for prefix in ("_XLFN._XLWS.", "_XLFN.",
                           "COM.MICROSOFT."):
                if upper.startswith(prefix):
                    upper = upper[len(prefix):]
                    break
            try:
                value = self.node(node, sheet_idx)
            except _CellError as exc:
                if exc.code == "#NAME?" and upper in \
                        KNOWN_FUNCTIONS and upper not in (
                        "LET", "LAMBDA", "ISOMITTED"):
                    params = [("_eta_a", False)]
                    call_args = [("name", None, "_eta_a")]
                    if upper == "PERCENTOF":
                        params.append(("_eta_b", False))
                        call_args.append(
                            ("name", None, "_eta_b"))
                    return _Lambda(
                        params,
                        ("call", upper, call_args, None),
                        [], sheet_idx), upper
                raise
            if isinstance(value, _Lambda):
                return value, None
            raise _CellError(error)
        value = self.node(node, sheet_idx)
        if isinstance(value, _Lambda):
            return value, None
        raise _CellError(error)

    def _aggregators(self, node, sheet_idx):
        """The function argument of GROUPBY/PIVOTBY: one
        aggregator, or an HSTACK vector of them (P50).
        A VSTACK vector (row-wise layout) is refused
        plainly rather than guessed."""
        if node[0] == "call" and node[1] == "HSTACK" \
                and node[3] is None:
            if not node[2]:
                raise _CellError("#VALUE!")
            return [self._aggregator(arg, sheet_idx)
                    for arg in node[2]]
        if node[0] == "call" and node[1] == "VSTACK" \
                and node[3] is None:
            raise _CellError("#VALUE!")
        return [self._aggregator(node, sheet_idx)]

    def _p50_call(self, name, args, sheet_idx):  # noqa: PLR0911,PLR0912,PLR0915 — one branch per function shape
        # P50-OFFICE: GROUPBY/PIVOTBY/PERCENTOF/TRIMRANGE,
        # the modern aggregation family recorded since
        # P46. All four ride _xlfn. in XLSX and ODS
        # (LibreOffice 24.2 preserves the spelling, reads
        # #NAME? — verified); semantics follow Microsoft's
        # documented behaviour. INFO stays #NAME?.
        def opt(index, default=None):
            if index >= len(args) \
                    or args[index][0] == "missing":
                return default
            return self.scalar(args[index], sheet_idx)

        def opt_int(index, default=None):
            value = opt(index, None)
            return default if value is None else int(
                _to_number(value))

        if name == "PERCENTOF":
            if len(args) != 2:
                raise _CellError("#VALUE!")
            subset = sum(self.numbers(args[:1], sheet_idx))
            total = sum(self.numbers(args[1:], sheet_idx))
            if total == 0:
                raise _CellError("#DIV/0!")
            return _guard(subset / total)

        if name == "TRIMRANGE":
            if not 1 <= len(args) <= 3:
                raise _CellError("#VALUE!")
            grid = self._grid(args[0], sheet_idx)
            trim_rows = opt_int(1, 3)
            trim_cols = opt_int(2, 3)
            if trim_rows not in (0, 1, 2, 3) \
                    or trim_cols not in (0, 1, 2, 3):
                raise _CellError("#VALUE!")

            def blank(value):
                return value is None or value == ""

            filled_rows = [r for r, row in enumerate(grid)
                           if any(not blank(v) for v in row)]
            filled_cols = [
                c for c in range(len(grid[0]) if grid else 0)
                if any(not blank(grid[r][c])
                       for r in range(len(grid)))]
            if not filled_rows or not filled_cols:
                if trim_rows == 0 and trim_cols == 0:
                    return _array_from_grid(grid)
                raise _CellError("#CALC!")
            r1 = filled_rows[0] if trim_rows in (1, 3) else 0
            r2 = filled_rows[-1] if trim_rows in (2, 3) \
                else len(grid) - 1
            c1 = filled_cols[0] if trim_cols in (1, 3) else 0
            c2 = filled_cols[-1] if trim_cols in (2, 3) \
                else len(grid[0]) - 1
            return _array_from_grid(
                [row[c1:c2 + 1] for row in grid[r1:r2 + 1]])

        # ---- GROUPBY / PIVOTBY shared preparation ----
        pivot = name == "PIVOTBY"
        if pivot:
            if not 4 <= len(args) <= 11:
                raise _CellError("#VALUE!")
            row_grid = self._grid(args[0], sheet_idx)
            col_grid = self._grid(args[1], sheet_idx)
            val_grid = self._grid(args[2], sheet_idx)
            fn_node, base = args[3], 4
        else:
            if not 3 <= len(args) <= 8:
                raise _CellError("#VALUE!")
            row_grid = self._grid(args[0], sheet_idx)
            col_grid = None
            val_grid = self._grid(args[1], sheet_idx)
            fn_node, base = args[2], 3
        grids = [row_grid, val_grid] + (
            [col_grid] if pivot else [])
        if any(len(g) != len(row_grid) for g in grids) \
                or not row_grid:
            raise _CellError("#VALUE!")
        aggregators = self._aggregators(fn_node, sheet_idx)
        val_cols = len(val_grid[0])
        if len(aggregators) == 1:
            agg_cols = [(aggregators[0], c)
                        for c in range(val_cols)]
        elif val_cols == 1:
            agg_cols = [(fn, 0) for fn in aggregators]
        elif len(aggregators) == val_cols:
            agg_cols = [(fn, c) for c, fn in
                        enumerate(aggregators)]
        else:
            raise _CellError("#VALUE!")

        field_headers = opt_int(base, None)
        if field_headers is not None \
                and field_headers not in (0, 1, 2, 3):
            raise _CellError("#VALUE!")
        auto_headers = field_headers is None
        headers_present = field_headers in (1, 3) or (
            auto_headers and len(val_grid) > 1
            and isinstance(val_grid[0][0], str)
            and val_grid[0][0] != ""
            and isinstance(val_grid[1][0], (int, float))
            and not isinstance(val_grid[1][0], bool))
        row_fields = len(row_grid[0])
        col_fields = len(col_grid[0]) if pivot else 0
        show_headers = field_headers in (2, 3) or (
            auto_headers and headers_present
            and (row_fields > 1 or col_fields > 1))
        source_headers = None
        if headers_present:
            source_headers = (
                list(row_grid[0]),
                list(col_grid[0]) if pivot else [],
                list(val_grid[0]))
            row_grid = row_grid[1:]
            val_grid = val_grid[1:]
            if pivot:
                col_grid = col_grid[1:]
            if not row_grid:
                raise _CellError("#CALC!")

        def value_header(agg_index):
            (fn, eta), val_col = agg_cols[agg_index]
            if field_headers == 2:
                return eta if eta and len(agg_cols) > 1 \
                    else f"Value {val_col + 1}"
            if eta and len(agg_cols) > 1:
                return eta
            if source_headers:
                return source_headers[2][val_col]
            return f"Value {val_col + 1}"

        def field_header(kind, index):
            if field_headers == 2 or not source_headers:
                label = "Row Field" if kind == "row" \
                    else "Column Field"
                return f"{label} {index + 1}"
            return source_headers[
                0 if kind == "row" else 1][index]

        # Filter, after headers: its length may count the
        # header row or only the data rows.
        filter_index = base + (5 if pivot else 3)
        kept = list(range(len(row_grid)))
        if filter_index < len(args) \
                and args[filter_index][0] != "missing":
            mask_grid = self._grid(
                args[filter_index], sheet_idx)
            if len(mask_grid[0]) != 1:
                raise _CellError("#VALUE!")
            mask = [row[0] for row in mask_grid]
            if headers_present \
                    and len(mask) == len(row_grid) + 1:
                mask = mask[1:]
            if len(mask) != len(row_grid):
                raise _CellError("#VALUE!")
            kept = [i for i in kept
                    if mask[i] is not None
                    and _to_bool(mask[i])]
            if not kept:
                raise _CellError("#CALC!")

        def group_key(row):
            return tuple(self._sort_key(v) for v in row)

        def groups_of(grid):
            """[(display key, [row indices])] in first-seen
            order; blank reads as one group, text groups
            case-insensitively like SORT."""
            order, by_key = [], {}
            for i in kept:
                key = group_key(grid[i])
                if key not in by_key:
                    by_key[key] = (
                        [None if v is None or v == "" else v
                         for v in grid[i]], [])
                    order.append(key)
                by_key[key][1].append(i)
            return [by_key[key] for key in order]

        def aggregate(agg_index, rows, total_rows):
            (fn, _eta), val_col = agg_cols[agg_index]
            subset = _Array(
                [val_grid[i][val_col] for i in rows],
                len(rows), 1)
            if len(fn.params) >= 2:
                totalset = _Array(
                    [val_grid[i][val_col]
                     for i in total_rows],
                    len(total_rows), 1)
                value = self._apply_lambda_values(
                    fn, [subset, totalset])
            elif len(fn.params) == 1:
                value = self._apply_lambda_values(
                    fn, [subset])
            else:
                raise _CellError("#VALUE!")
            return self._helper_scalar(value)

        def sort_specs(index, fields):
            """[(column, direction)] or ('values', agg,
            direction); None means the default field order."""
            if index >= len(args) \
                    or args[index][0] == "missing":
                return None
            grid = self._grid(args[index], sheet_idx)
            flat = [v for row in grid for v in row]
            specs = []
            for value in flat:
                number = int(_to_number(value))
                if number == 0 or abs(number) > \
                        fields + val_cols:
                    raise _CellError("#VALUE!")
                specs.append(number)
            if len(specs) > 1:
                if any(abs(s) > fields for s in specs):
                    raise _CellError("#VALUE!")
                return [(abs(s) - 1, 1 if s > 0 else -1)
                        for s in specs]
            number = specs[0]
            if abs(number) <= fields:
                return [(abs(number) - 1,
                         1 if number > 0 else -1)]
            agg_index = min(abs(number) - fields - 1,
                            len(agg_cols) - 1)
            return ("values", agg_index,
                    1 if number > 0 else -1)

        def order_groups(groups, specs, fields,
                         flat_values=False):
            """Groups in output order. Field sorts are
            lexicographic (unspecified fields ascending);
            a values sort orders siblings inside each
            parent by their subtree aggregate, keeping the
            hierarchy together (flat when asked)."""
            if specs is None:
                specs = [(i, 1) for i in range(fields)]
            if isinstance(specs, tuple):
                _tag, agg_index, direction = specs

                def agg_of(rows):
                    value = aggregate(
                        agg_index, rows, kept)
                    return self._sort_key(value)

                # Recursive sibling ordering.
                def order_level(items, level):
                    if level == fields:
                        return items
                    buckets, seen = [], {}
                    for item in items:
                        prefix = group_key(
                            item[0][:level + 1])
                        if prefix not in seen:
                            seen[prefix] = []
                            buckets.append(seen[prefix])
                        seen[prefix].append(item)

                    def bucket_rows(bucket):
                        return [i for _k, rows in bucket
                                for i in rows]

                    def bucket_key(bucket):
                        return [self._sort_key(v) for v in
                                bucket[0][0][:level + 1]]

                    filled = [b for b in buckets
                              if agg_of(bucket_rows(b))[0]
                              != 3]
                    blanks = [b for b in buckets
                              if agg_of(bucket_rows(b))[0]
                              == 3]
                    filled.sort(key=bucket_key)
                    filled.sort(
                        key=lambda b: agg_of(
                            bucket_rows(b)),
                        reverse=direction == -1)
                    blanks.sort(key=bucket_key)
                    out = []
                    for bucket in filled + blanks:
                        out.extend(
                            order_level(bucket, level + 1))
                    return out

                if flat_values:
                    filled = [g for g in groups
                              if agg_of(g[1])[0] != 3]
                    blanks = [g for g in groups
                              if agg_of(g[1])[0] == 3]
                    filled.sort(
                        key=lambda g: [self._sort_key(v)
                                       for v in g[0]])
                    filled.sort(
                        key=lambda g: agg_of(g[1]),
                        reverse=direction == -1)
                    blanks.sort(
                        key=lambda g: [self._sort_key(v)
                                       for v in g[0]])
                    return filled + blanks
                return order_level(groups, 0)
            full = list(specs) + [
                (i, 1) for i in range(fields)
                if i not in {c for c, _d in specs}]
            ordered = list(groups)
            for column, direction in reversed(full):
                filled = [g for g in ordered
                          if self._sort_key(
                              g[0][column])[0] != 3]
                blanks = [g for g in ordered
                          if self._sort_key(
                              g[0][column])[0] == 3]
                filled.sort(
                    key=lambda g: self._sort_key(
                        g[0][column]),
                    reverse=direction == -1)
                ordered = filled + blanks
            return ordered

        def total_depth(index, fields):
            value = opt_int(index, None)
            if value is None:
                return 2 if fields >= 2 else 1
            if value == 0:
                return 0
            capped = min(abs(value), max(1, fields))
            return capped if value > 0 else -capped

        def entries(groups, depth, fields,
                    subtotals=True):
            """[(label cells, rows, is_total)] with grand
            and subtotal rows placed by the depth sign."""
            levels = abs(depth)
            if not subtotals:
                levels = min(levels, 1)
            out = []

            def label(prefix, level):
                if level == 0:
                    head = "Total" if levels == 1 \
                        else "Grand Total"
                    return [head] + [None] * (fields - 1)
                return list(prefix) + [None] * (
                    fields - level)

            def walk(items, level):
                rows = [i for _k, group_rows in items
                        for i in group_rows]
                is_total_level = levels >= 1 \
                    and level <= levels - 1
                if depth < 0 and is_total_level:
                    out.append((label(
                        items[0][0][:level], level),
                        rows, True))
                if level == fields:
                    for key, group_rows in items:
                        out.append(
                            (list(key), group_rows, False))
                else:
                    buckets, seen = [], {}
                    for item in items:
                        prefix = group_key(
                            item[0][:level + 1])
                        if prefix not in seen:
                            seen[prefix] = []
                            buckets.append(seen[prefix])
                        seen[prefix].append(item)
                    for bucket in buckets:
                        walk(bucket, level + 1)
                if depth > 0 and is_total_level:
                    out.append((label(
                        items[0][0][:level], level),
                        rows, True))

            walk(groups, 0)
            return out

        if not pivot:
            relationship = opt_int(base + 4, 0)
            if relationship not in (0, 1):
                raise _CellError("#VALUE!")
            groups = order_groups(
                groups_of(row_grid),
                sort_specs(base + 2, row_fields),
                row_fields,
                flat_values=relationship == 1)
            depth = total_depth(base + 1, row_fields)
            out = []
            if show_headers:
                out.append(
                    [field_header("row", i)
                     for i in range(row_fields)]
                    + [value_header(a)
                       for a in range(len(agg_cols))])
            for label_cells, rows, _is_total in entries(
                    groups, depth, row_fields,
                    subtotals=relationship == 0):
                out.append(label_cells + [
                    aggregate(a, rows, kept)
                    for a in range(len(agg_cols))])
            return _array_from_grid(out)

        # ---- PIVOTBY ----
        relative_to = opt_int(base + 6, 0)
        if relative_to not in (0, 1, 2, 3, 4):
            raise _CellError("#VALUE!")
        row_groups = order_groups(
            groups_of(row_grid),
            sort_specs(base + 2, row_fields), row_fields)
        col_groups = order_groups(
            groups_of(col_grid),
            sort_specs(base + 4, col_fields), col_fields)
        row_entries = entries(
            row_groups, total_depth(base + 1, row_fields),
            row_fields)
        col_entries = entries(
            col_groups, total_depth(base + 3, col_fields),
            col_fields)
        out = []
        for level in range(col_fields):
            header = []
            for i in range(row_fields):
                header.append(
                    field_header("row", i)
                    if level == 0 and show_headers else None)
            for label_cells, _rows, _total in col_entries:
                header.extend(
                    [label_cells[level]]
                    * len(agg_cols))
            out.append(header)
        if len(agg_cols) > 1:
            out.append([None] * row_fields + [
                value_header(a)
                for _entry in col_entries
                for a in range(len(agg_cols))])
        elif show_headers:
            # The values header rides under the column
            # labels only when headers are shown.
            pass
        for row_label, row_rows, _rt in row_entries:
            line = list(row_label)
            row_set = set(row_rows)
            for col_label, col_rows, _ct in col_entries:
                both = [i for i in col_rows
                        if i in row_set]
                for a in range(len(agg_cols)):
                    if not both:
                        line.append(None)
                        continue
                    if relative_to == 0:
                        total_rows = col_rows
                    elif relative_to == 1:
                        total_rows = row_rows
                    elif relative_to == 2:
                        total_rows = kept
                    elif relative_to == 3:
                        parent = [
                            i for i in kept
                            if group_key(
                                col_grid[i][:max(
                                    0, col_fields - 1)])
                            == group_key(
                                col_label[:max(
                                    0, col_fields - 1)])
                            ] if col_fields > 1 else kept
                        total_rows = parent
                    else:
                        parent = [
                            i for i in kept
                            if group_key(
                                row_grid[i][:max(
                                    0, row_fields - 1)])
                            == group_key(
                                row_label[:max(
                                    0, row_fields - 1)])
                            ] if row_fields > 1 else kept
                        total_rows = parent
                    line.append(aggregate(
                        a, both, total_rows))
            out.append(line)
        return _array_from_grid(out)

    def _p51_call(self, name, args, sheet_idx):  # noqa: PLR0911,PLR0912,PLR0915 — one branch per function shape
        """P51-OFFICE: the recorded pure-local tail —
        CONCATENATE, PEARSON, GAUSS, PHI, EUROCONVERT,
        NUMBERSTRING and the FORECAST.ETS family. Values
        and spellings verified against LibreOffice
        24.2.7.2 where it calculates them (all but
        NUMBERSTRING, which it preserves and reads
        #NAME?); ETS arguments and errors follow
        Microsoft's documentation, and the model is AAA
        exponential smoothing fitted to the entered
        series — Sangam's own fit, stated plainly, so a
        fitted number can differ in the last digits from
        Excel's. INFO stays #NAME? (P48 record)."""
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731

        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def opt(index, default=None):
            if index >= len(args) \
                    or args[index][0] == "missing":
                return default
            return self.scalar(args[index], sheet_idx)

        def opt_int(index, default=None):
            value = opt(index, None)
            return default if value is None else int(
                _to_number(value))

        if name == "CONCATENATE":
            # The legacy join: scalar arguments only, a
            # multi-cell argument is #VALUE! (verified);
            # flattening a range is CONCAT's job.
            if not args:
                raise _CellError("#VALUE!")
            pieces = []
            for arg in args:
                grid = self._grid(arg, sheet_idx)
                if len(grid) != 1 or len(grid[0]) != 1:
                    raise _CellError("#VALUE!")
                pieces.append(_to_text(grid[0][0]))
            return _guard("".join(pieces))

        if name == "PEARSON":
            arity(2)
            yg = self._grid(args[0], sheet_idx)
            xg = self._grid(args[1], sheet_idx)
            if len(yg) != len(xg) or any(
                    len(a) != len(b)
                    for a, b in zip(yg, xg, strict=True)):
                raise _CellError("#N/A")
            ys, xs = [], []
            for y_row, x_row in zip(yg, xg, strict=True):
                for y_val, x_val in zip(
                        y_row, x_row, strict=True):
                    y_num = _agg_number(y_val)
                    x_num = _agg_number(x_val)
                    if y_num is not None and x_num is not None:
                        ys.append(float(y_num))
                        xs.append(float(x_num))
            count = len(ys)
            if not count:
                raise _CellError("#DIV/0!")
            mean_y = sum(ys) / count
            mean_x = sum(xs) / count
            sxx = sum((v - mean_x) ** 2 for v in xs)
            syy = sum((v - mean_y) ** 2 for v in ys)
            if sxx == 0 or syy == 0:
                raise _CellError("#DIV/0!")
            sxy = sum((a - mean_y) * (b - mean_x)
                      for a, b in zip(ys, xs, strict=True))
            return _guard(sxy / math.sqrt(sxx * syy))

        if name in ("GAUSS", "PHI"):
            arity(1)
            value = float(num(0))
            if name == "PHI":
                return _guard(math.exp(-value * value / 2)
                              / math.sqrt(2 * math.pi))
            return _guard(0.5 * math.erfc(
                -value / math.sqrt(2)) - 0.5)

        if name == "EUROCONVERT":
            arity(3, 5)
            # The fixed conversion rates (units per euro)
            # Excel and LibreOffice carry; the zero-
            # decimal targets round to whole units, the
            # rest to two (verified). Same currency comes
            # back unrounded; triangulation rounds the
            # euro leg to the entered precision first.
            rates = {
                "EUR": 1.0, "ATS": 13.7603, "BEF": 40.3399,
                "DEM": 1.95583, "ESP": 166.386,
                "FIM": 5.94573, "FRF": 6.55957,
                "GRD": 340.750, "IEP": 0.787564,
                "ITL": 1936.27, "LUF": 40.3399,
                "NLG": 2.20371, "PTE": 200.482,
                "SIT": 239.640, "CYP": 0.585274,
                "MTL": 0.429300, "SKK": 30.1260,
                "EEK": 15.6466, "LVL": 0.702804,
                "LTL": 3.45280, "HRK": 7.53450,
            }
            whole = {"BEF", "ESP", "ITL", "LUF", "SIT"}
            amount = float(num(0))
            source = _to_text(scalar(1)).strip().upper()
            target = _to_text(scalar(2)).strip().upper()
            if source not in rates or target not in rates:
                raise _CellError("#VALUE!")
            full = opt(3, False)
            full = full if isinstance(full, bool) \
                else _to_number(full) != 0
            triangulation = opt_int(4, None)
            if triangulation is not None \
                    and triangulation < 3:
                raise _CellError("#VALUE!")
            if source == target:
                return _guard(amount)
            euros = amount / rates[source]
            if triangulation is not None \
                    and source != "EUR" and target != "EUR":
                euros = _round_half_away(euros, triangulation)
            result = euros * rates[target]
            if not full:
                result = _round_half_away(
                    result, 0 if target in whole else 2)
            return _guard(result)

        if name == "NUMBERSTRING":
            arity(2)
            value = float(num(0))
            kind = int(num(1))
            if kind not in (1, 2, 3) \
                    or not math.isfinite(value) \
                    or abs(value) >= 1e16:
                raise _CellError("#VALUE!"
                                 if kind not in (1, 2, 3)
                                 else "#NUM!")
            digits = {
                1: "零一二三四五六七八九",
                2: "零壹贰叁肆伍陆柒捌玖",
                3: "零一二三四五六七八九",
            }[kind]
            whole = int(abs(value))
            fraction = abs(value) - whole
            frac_text = f"{fraction:.10f}"[2:].rstrip("0") \
                if fraction else ""
            if kind == 3:
                shown = "".join(digits[int(c)]
                                for c in str(whole))
            else:
                units = ("十", "百", "千") if kind == 1 \
                    else ("拾", "佰", "仟")
                groups = ("", "万", "亿", "兆")
                if whole == 0:
                    shown = digits[0]
                else:
                    parts = []
                    rest = whole
                    while rest:
                        parts.append(rest % 10000)
                        rest //= 10000
                    shown = ""
                    zero_group = False
                    for gi in range(len(parts) - 1, -1, -1):
                        group = parts[gi]
                        if group == 0:
                            if shown and gi > 0:
                                zero_group = True
                            continue
                        if zero_group or (shown
                                          and group < 1000):
                            shown += digits[0]
                        zero_group = False
                        started = False
                        zero_in = False
                        for pos in (3, 2, 1, 0):
                            digit = group // 10 ** pos % 10
                            if digit == 0:
                                if started and pos > 0:
                                    zero_in = True
                                continue
                            if zero_in:
                                shown += digits[0]
                                zero_in = False
                            # 一十 reads 十 at the head of
                            # the number or a group (type 1
                            # only; the formal type keeps
                            # 壹拾).
                            if not (kind == 1 and digit == 1
                                    and pos == 1
                                    and not started
                                    and (not shown
                                         or shown[-1]
                                         in groups[1:])):
                                shown += digits[digit]
                            if pos > 0:
                                shown += units[pos - 1]
                            started = True
                        shown += groups[gi]
            if frac_text:
                shown += "点" + "".join(
                    digits[int(c)] for c in frac_text)
            return _guard(("负" if value < 0 else "") + shown)

        # ---- FORECAST.ETS family ----
        # AAA exponential smoothing: additive error,
        # trend and seasonality, parameters fitted by
        # minimising one-step squared error with a
        # deterministic Nelder-Mead search both engines
        # run identically. Seasonality 1 (the default)
        # auto-detects a period from the detrended
        # autocorrelation and keeps it only when it beats
        # the trend-only model on AIC; 0 is trend only;
        # 2 or more is the entered period. Duplicate
        # timeline points aggregate, missing points
        # interpolate or read zero, and a monthly
        # timeline is a monthly step (verified against
        # LibreOffice, which forecasts the clean series
        # in the tests to the same numbers).
        def serial_of(value):
            if isinstance(value, bool) or value is None:
                return None
            if isinstance(value, datetime):
                return ((value.date() - _SERIAL_EPOCH).days
                        + (value.hour * 3600
                           + value.minute * 60
                           + value.second) / 86400)
            if isinstance(value, date):
                return float((value - _SERIAL_EPOCH).days)
            number = _agg_number(value)
            return None if number is None else float(number)

        def date_of(serial):
            if serial != int(serial) \
                    or not 1 <= serial <= 2958465:
                return None
            return _SERIAL_EPOCH + timedelta(days=int(serial))

        def ets_series(values_arg, timeline_arg,  # noqa: PLR0912,PLR0915 — one pass per preparation step
                       completion, aggregation):
            vg = self._grid(values_arg, sheet_idx)
            tg = self._grid(timeline_arg, sheet_idx)
            vflat = [v for row in vg for v in row]
            tflat = [v for row in tg for v in row]
            if len(vflat) != len(tflat):
                raise _CellError("#N/A")
            pairs = []
            for value, stamp in zip(vflat, tflat,
                                    strict=True):
                coord = serial_of(stamp)
                if coord is not None:
                    pairs.append((coord, value))
            if len(pairs) < 2:
                raise _CellError("#NUM!")
            # A monthly timeline (same day each month, or
            # every month-end) steps in months, as Excel
            # and LibreOffice read it.
            stamps = [date_of(coord) for coord, _v in pairs]
            monthly = all(stamps) and (
                len({d.day for d in stamps}) == 1
                or all((d + timedelta(days=1)).month
                       != d.month for d in stamps))
            if monthly:
                pairs = [(d.year * 12 + d.month, value)
                         for d, (_c, value)
                         in zip(stamps, pairs, strict=True)]
            grouped: dict = {}
            for coord, value in pairs:
                grouped.setdefault(coord, []).append(value)
            coords = sorted(grouped)
            if len(coords) < 2:
                raise _CellError("#NUM!")

            def aggregate(values):  # noqa: PLR0911 — one return per aggregation code
                if aggregation == 2:
                    return float(sum(
                        1 for v in values
                        if _agg_number(v) is not None))
                if aggregation == 3:
                    return float(sum(
                        1 for v in values
                        if v is not None and v != ""))
                nums = [float(n) for v in values
                        if (n := _agg_number(v)) is not None]
                if not nums:
                    return None
                if aggregation == 4:
                    return max(nums)
                if aggregation == 6:
                    return min(nums)
                if aggregation == 7:
                    return sum(nums)
                if aggregation == 5:
                    ordered = sorted(nums)
                    mid = len(ordered) // 2
                    return ordered[mid] if len(ordered) % 2 \
                        else (ordered[mid - 1]
                              + ordered[mid]) / 2
                return sum(nums) / len(nums)

            step = min(b - a for a, b in zip(
                coords, coords[1:], strict=False))
            if step <= 0:
                raise _CellError("#NUM!")
            span = (coords[-1] - coords[0]) / step
            if span > 200000 or abs(span - round(span)) > 1e-6:
                raise _CellError("#NUM!")
            series: list = [None] * (round(span) + 1)
            for coord in coords:
                place = (coord - coords[0]) / step
                if abs(place - round(place)) > 1e-6:
                    # No constant step in the timeline.
                    raise _CellError("#NUM!")
                series[round(place)] = aggregate(
                    grouped[coord])
            known = [(i, v) for i, v in enumerate(series)
                     if v is not None]
            if len(known) < 2:
                raise _CellError("#NUM!")
            for i, value in enumerate(series):
                if value is not None:
                    continue
                if completion == 0:
                    series[i] = 0.0
                    continue
                before = [kv for kv in known if kv[0] < i]
                after = [kv for kv in known if kv[0] > i]
                if before and after:
                    (i1, v1), (i2, v2) = before[-1], after[0]
                    series[i] = v1 + (v2 - v1) \
                        * (i - i1) / (i2 - i1)
                elif before:
                    series[i] = before[-1][1]
                else:
                    series[i] = after[0][1]
            return series, step, coords[-1], monthly

        def ets_fit(series, period):  # noqa: PLR0915 — init, run and search in one fit
            """Fit AAA ETS at one period (1 = trend only).
            Returns the fitted state and one-step
            residuals; deterministic in both engines."""
            count = len(series)
            seasonal = period >= 2
            m = period if seasonal else 1
            if seasonal:
                if count >= 2 * m:
                    mean1 = sum(series[:m]) / m
                    mean2 = sum(series[m:2 * m]) / m
                    trend0 = (mean2 - mean1) / m
                    level0 = mean1 + trend0 * (m - 1) / 2
                    seas0 = [series[i] - (mean1 + trend0
                             * (i - (m - 1) / 2))
                             for i in range(m)]
                else:
                    mean_x = (count - 1) / 2
                    mean_y = sum(series) / count
                    sxx = sum((i - mean_x) ** 2
                              for i in range(count))
                    trend0 = sum((i - mean_x)
                                 * (series[i] - mean_y)
                                 for i in range(count)) / sxx \
                        if sxx else 0.0
                    base = mean_y - trend0 * mean_x
                    level0 = base + trend0 * (m - 1)
                    seas0 = [series[i] - (base + trend0 * i)
                             for i in range(m)]
                    centre = sum(seas0) / m
                    seas0 = [s - centre for s in seas0]
                    level0 += centre
                start = m
            else:
                level0 = series[0]
                trend0 = series[1] - series[0] \
                    if count > 1 else 0.0
                seas0 = [0.0]
                start = 1

            def run(params):
                alpha = min(1.0, max(0.0, params[0]))
                beta = min(1.0, max(0.0, params[1]))
                gamma = min(1.0, max(0.0, params[2])) \
                    if seasonal else 0.0
                level, trend = level0, trend0
                seas = list(seas0)
                residuals = []
                for t in range(start, count):
                    fitted = level + trend + seas[t % m]
                    error = series[t] - fitted
                    residuals.append(
                        (t, series[t], fitted, error))
                    level = level + trend + alpha * error
                    trend = trend + beta * error
                    if seasonal:
                        seas[t % m] += gamma * error
                sse = sum(e * e for _t, _y, _f, e
                          in residuals)
                return sse, residuals, level, trend, seas

            def optimise():  # noqa: PLR0912,PLR0915 — Nelder-Mead, one branch per move
                dim = 3 if seasonal else 2
                starts = [(0.1, 0.1, 0.1), (0.5, 0.05, 0.1),
                          (0.9, 0.1, 0.5), (0.3, 0.3, 0.3)]
                if count > 2000:
                    starts = starts[:2]
                best = None
                for seed in starts:
                    simplex = [list(seed[:dim])]
                    for axis in range(dim):
                        point = list(seed[:dim])
                        point[axis] = min(
                            1.0, point[axis] + 0.2)
                        simplex.append(point)
                    values = [run(p)[0] for p in simplex]
                    for _step in range(300):
                        order = sorted(
                            range(dim + 1),
                            key=lambda i: values[i])
                        simplex = [simplex[i] for i in order]
                        values = [values[i] for i in order]
                        spread = max(
                            abs(simplex[i][axis]
                                - simplex[0][axis])
                            for i in range(1, dim + 1)
                            for axis in range(dim))
                        if spread < 1e-10:
                            break
                        centroid = [
                            sum(simplex[i][axis]
                                for i in range(dim)) / dim
                            for axis in range(dim)]
                        worst = simplex[-1]
                        reflected = [
                            centroid[axis]
                            + (centroid[axis] - worst[axis])
                            for axis in range(dim)]
                        reflected = [min(1.0, max(0.0, v))
                                     for v in reflected]
                        ref_value = run(reflected)[0]
                        if ref_value < values[0]:
                            expanded = [
                                centroid[axis] + 2
                                * (reflected[axis]
                                   - centroid[axis])
                                for axis in range(dim)]
                            expanded = [min(1.0, max(0.0, v))
                                        for v in expanded]
                            exp_value = run(expanded)[0]
                            if exp_value < ref_value:
                                simplex[-1] = expanded
                                values[-1] = exp_value
                            else:
                                simplex[-1] = reflected
                                values[-1] = ref_value
                        elif ref_value < values[-2]:
                            simplex[-1] = reflected
                            values[-1] = ref_value
                        else:
                            contracted = [
                                centroid[axis] + 0.5
                                * (worst[axis]
                                   - centroid[axis])
                                for axis in range(dim)]
                            contracted = [min(1.0, max(0.0, v))
                                          for v in contracted]
                            con_value = run(contracted)[0]
                            if con_value < values[-1]:
                                simplex[-1] = contracted
                                values[-1] = con_value
                            else:
                                for i in range(1, dim + 1):
                                    simplex[i] = [
                                        simplex[0][axis] + 0.5
                                        * (simplex[i][axis]
                                           - simplex[0][axis])
                                        for axis in range(dim)]
                                    values[i] = run(
                                        simplex[i])[0]
                    order = sorted(range(dim + 1),
                                   key=lambda i: values[i])
                    candidate = (values[order[0]],
                                 simplex[order[0]])
                    if best is None or candidate[0] < best[0]:
                        best = candidate
                params = [min(1.0, max(0.0, v))
                          for v in best[1]]
                while len(params) < 3:
                    params.append(0.0)
                return params

            params = optimise()
            sse, residuals, level, trend, seas = run(params)
            return {"period": period, "m": m,
                    "params": params, "sse": sse,
                    "residuals": residuals, "level": level,
                    "trend": trend, "seas": seas,
                    "start": start}

        def ets_detect(series):
            count = len(series)
            if count < 4:
                return []
            mean_x = (count - 1) / 2
            mean_y = sum(series) / count
            sxx = sum((i - mean_x) ** 2
                      for i in range(count))
            slope = sum((i - mean_x) * (series[i] - mean_y)
                        for i in range(count)) / sxx \
                if sxx else 0.0
            base = mean_y - slope * mean_x
            resid = [series[i] - (base + slope * i)
                     for i in range(count)]
            denom = sum(v * v for v in resid)
            if denom == 0:
                return []
            top = min(count // 2, 366)
            acf = [0.0] * (top + 2)
            for lag in range(1, top + 1):
                acf[lag] = sum(resid[t] * resid[t - lag]
                               for t in range(lag, count)) \
                    / denom
            # Every autocorrelation peak is a candidate
            # period (a period-4 pattern also peaks at
            # lag 2); the AIC comparison in ets_model
            # picks the period that actually fits.
            candidates = [
                lag for lag in range(2, top + 1)
                if acf[lag] > 0.25
                and acf[lag] >= acf[lag - 1]
                and acf[lag] >= acf[lag + 1]]
            return candidates[:3]

        def ets_model(series, seasonality):
            if seasonality == 0:
                return ets_fit(series, 1)
            if seasonality >= 2:
                if seasonality >= len(series):
                    raise _CellError("#VALUE!")
                return ets_fit(series, seasonality)
            candidates = ets_detect(series)
            plain = ets_fit(series, 1)
            if not candidates:
                return plain
            # Compare on the common window, AIC with the
            # seasonal states counted as parameters.
            window = len(series) - max(candidates)
            if window < 1:
                return plain
            sse_plain = sum(e * e for t, _y, _f, e
                            in plain["residuals"]
                            if t >= max(candidates))
            best_aic = window * math.log(
                max(sse_plain, 1e-300) / window) + 2 * 4
            best = plain
            for candidate in candidates:
                seasonal = ets_fit(series, candidate)
                sse = sum(e * e for t, _y, _f, e
                          in seasonal["residuals"]
                          if t >= max(candidates))
                aic = window * math.log(
                    max(sse, 1e-300) / window) \
                    + 2 * (5 + candidate)
                if aic < best_aic:
                    best_aic = aic
                    best = seasonal
            return best

        def ets_prepare(values_arg, timeline_arg,
                        seasonality, completion,
                        aggregation):
            if seasonality < 0 or seasonality > 8760:
                raise _CellError("#NUM!")
            if completion not in (0, 1) \
                    or not 1 <= aggregation <= 7:
                raise _CellError("#VALUE!")
            series, step, last, monthly = ets_series(
                values_arg, timeline_arg, completion,
                aggregation)
            model = ets_model(series, seasonality)
            return series, step, last, monthly, model

        def ets_horizon(target, step, last, monthly):
            coord = serial_of(target)
            if coord is None:
                raise _CellError("#VALUE!")
            if monthly:
                stamp = date_of(coord) if coord == int(coord) \
                    else None
                if stamp is None:
                    # A serial with a time part still names
                    # its month.
                    stamp = date_of(math.floor(coord))
                if stamp is None:
                    raise _CellError("#NUM!")
                coord = stamp.year * 12 + stamp.month \
                    + (stamp.day - 1) / 31
            horizon = (coord - last) / step
            if horizon < -1e-9:
                # A target inside the history is #NUM!
                # in Excel (LibreOffice answers the fitted
                # value there; Excel wins).
                raise _CellError("#NUM!")
            return max(horizon, 0.0)

        def ets_forecast(series, model, horizon):
            place = math.floor(len(series) - 1 + horizon
                               + 0.5)
            return model["level"] + horizon * model["trend"] \
                + model["seas"][place % model["m"]]

        if name == "FORECAST.ETS":
            arity(3, 6)
            series, step, last, monthly, model = ets_prepare(
                args[1], args[2], opt_int(3, 1),
                opt_int(4, 1), opt_int(5, 1))
            horizon = ets_horizon(scalar(0), step, last,
                                  monthly)
            return _guard(ets_forecast(series, model,
                                       horizon))

        if name == "FORECAST.ETS.CONFINT":
            arity(3, 7)
            confidence = opt(3, 0.95)
            confidence = float(_to_number(confidence))
            if not 0 < confidence < 1:
                raise _CellError("#NUM!")
            series, step, last, monthly, model = ets_prepare(
                args[1], args[2], opt_int(4, 1),
                opt_int(5, 1), opt_int(6, 1))
            horizon = ets_horizon(scalar(0), step, last,
                                  monthly)
            residuals = model["residuals"]
            rmse = math.sqrt(model["sse"] / len(residuals)) \
                if residuals else 0.0
            # Radius: the normal quantile for the entered
            # confidence, the fit RMSE, widening with the
            # square root of the steps ahead (Sangam's
            # stated form; a clean fit reads near zero,
            # as in LibreOffice).
            target_p = (1 + confidence) / 2
            lo, hi = -10.0, 10.0
            for _bisect in range(100):
                mid = (lo + hi) / 2
                cdf = 0.5 * math.erfc(-mid / math.sqrt(2))
                if cdf < target_p:
                    lo = mid
                else:
                    hi = mid
            z_value = (lo + hi) / 2
            return _guard(z_value * rmse
                          * math.sqrt(max(horizon, 1.0)))

        if name == "FORECAST.ETS.SEASONALITY":
            arity(2, 4)
            _series, _step, _last, _monthly, model = \
                ets_prepare(args[0], args[1], 1,
                            opt_int(2, 1), opt_int(3, 1))
            # No detected pattern reads 1 (LibreOffice,
            # verified), a detected period reads itself.
            return model["period"]

        if name == "FORECAST.ETS.STAT":
            arity(3, 6)
            statistic = int(num(2))
            if statistic not in range(1, 9):
                raise _CellError("#NUM!")
            series, step, _last, _monthly, model = \
                ets_prepare(args[0], args[1],
                            opt_int(3, 1), opt_int(4, 1),
                            opt_int(5, 1))
            if statistic <= 3:
                return _guard(model["params"][statistic - 1])
            if statistic == 8:
                return _guard(step)
            residuals = model["residuals"]
            if not residuals:
                return 0
            mae = sum(abs(e) for _t, _y, _f, e
                      in residuals) / len(residuals)
            if statistic == 6:
                return _guard(mae)
            if statistic == 7:
                return _guard(math.sqrt(
                    model["sse"] / len(residuals)))
            if statistic == 5:
                total = 0.0
                for _t, actual, fitted, error in residuals:
                    denom = abs(actual) + abs(fitted)
                    total += 2 * abs(error) / denom \
                        if denom else 0.0
                return _guard(total / len(residuals))
            # MASE against the seasonal naive walk.
            lag = model["m"]
            diffs = [abs(series[t] - series[t - lag])
                     for t in range(lag, len(series))]
            scale = sum(diffs) / len(diffs) if diffs else 0.0
            if scale == 0:
                if mae == 0:
                    return 0
                raise _CellError("#DIV/0!")
            return _guard(mae / scale)

        raise _CellError("#NAME?")

    def _everyday_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per function shape
        # P37-OFFICE dotted spellings that are the P36
        # function under its modern name, exactly.
        name = {"STDEV.S": "STDEV", "STDEV.P": "STDEVP",
                "VAR.S": "VAR", "VAR.P": "VARP",
                "MODE.SNGL": "MODE", "RANK.EQ": "RANK",
                "PERCENTILE.INC": "PERCENTILE",
                "QUARTILE.INC": "QUARTILE"}.get(name, name)
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731

        def arity(lo, hi=None):
            if not lo <= len(args) <= (lo if hi is None else hi):
                raise _CellError("#VALUE!")

        def nums_of(arg_list):
            return self.numbers(arg_list, sheet_idx)

        if name in ("PRODUCT", "SUMSQ", "STDEV", "STDEVP",
                    "VAR", "VARP", "GEOMEAN", "HARMEAN",
                    "MODE", "STDEVA", "STDEVPA", "VARA",
                    "VARPA"):
            if not args:
                raise _CellError("#VALUE!")
            # The A-variants read text/booleans as 0/1
            # (P38-OFFICE, see _a_number); the rest keep
            # Sangam's aggregate reading.
            nums = ([n for v in self.flat(args, sheet_idx)
                     if (n := _a_number(v)) is not None]
                    if name.endswith("A") else nums_of(args))
            if name == "PRODUCT":
                result = 1
                for value in nums:
                    result = _guard(result * value)
                return result if nums else 0
            if name == "SUMSQ":
                return _guard(sum(v * v for v in nums))
            if name == "MODE":
                counts: dict = {}
                for value in nums:
                    counts[value] = counts.get(value, 0) + 1
                best = max(counts.values(), default=0)
                if best < 2:
                    raise _CellError("#N/A")
                return next(v for v in nums
                            if counts[v] == best)
            if name in ("GEOMEAN", "HARMEAN"):
                if not nums or any(v <= 0 for v in nums):
                    raise _CellError("#NUM!")
                if name == "GEOMEAN":
                    return _guard(math.exp(
                        sum(math.log(v) for v in nums)
                        / len(nums)))
                return _guard(len(nums)
                              / sum(1 / v for v in nums))
            sample = name in ("STDEV", "VAR", "STDEVA", "VARA")
            if len(nums) < (2 if sample else 1):
                raise _CellError("#DIV/0!")
            mean = sum(nums) / len(nums)
            variance = sum((v - mean) ** 2 for v in nums) / (
                len(nums) - 1 if sample else len(nums))
            return _guard(math.sqrt(variance)
                          if name.startswith("STDEV")
                          else variance)
        if name in ("PERCENTILE", "QUARTILE"):
            arity(2)
            nums = sorted(nums_of(args[:1]))
            if not nums:
                raise _CellError("#NUM!")
            if name == "PERCENTILE":
                fraction = num(1)
                if not 0 <= fraction <= 1:
                    raise _CellError("#NUM!")
            else:
                quart = int(num(1))
                if not 0 <= quart <= 4:
                    raise _CellError("#NUM!")
                fraction = quart / 4
            return _guard(_percentile(nums, fraction * 100))
        if name in ("PERCENTILE.EXC", "QUARTILE.EXC"):
            arity(2)
            nums = sorted(nums_of(args[:1]))
            if name == "PERCENTILE.EXC":
                fraction = num(1)
            else:
                quart = int(num(1))
                if quart not in (1, 2, 3):
                    # Excel #NUM! (LibreOffice reads #VALUE!
                    # here, verified — Excel wins).
                    raise _CellError("#NUM!")
                fraction = quart / 4
            # Exclusive percentile: rank k*(n+1), and a rank
            # outside the data is #NUM!, never clamped.
            rank = fraction * (len(nums) + 1)
            if not nums or rank < 1 or rank > len(nums):
                raise _CellError("#NUM!")
            low = int(rank)
            if low >= len(nums):
                return _guard(nums[-1])
            return _guard(nums[low - 1]
                          + (nums[low] - nums[low - 1])
                          * (rank - low))
        if name == "MODE.MULT":
            if not args:
                raise _CellError("#VALUE!")
            nums = nums_of(args)
            counts: dict = {}
            for value in nums:
                counts[value] = counts.get(value, 0) + 1
            best = max(counts.values(), default=0)
            if best < 2:
                raise _CellError("#N/A")
            modes = []
            for value in nums:
                if counts[value] == best \
                        and value not in modes:
                    modes.append(value)
            return _array_from_grid([[v] for v in modes])
        if name in ("SKEW", "SKEW.P", "KURT", "AVEDEV",
                    "DEVSQ"):
            # Shape/spread statistics (P39-OFFICE, the
            # P38-recorded tail), values verified in
            # LibreOffice. Too few values or no spread is
            # #DIV/0! (Excel; LibreOffice #VALUE! for a
            # constant SKEW), AVEDEV of nothing #NUM!.
            if not args:
                raise _CellError("#VALUE!")
            nums = nums_of(args)
            if name == "AVEDEV" and not nums:
                raise _CellError("#NUM!")
            if name == "DEVSQ" and not nums:
                raise _CellError("#DIV/0!")
            if name == "SKEW" and len(nums) < 3:
                raise _CellError("#DIV/0!")
            if name == "SKEW.P" and len(nums) < 2:
                raise _CellError("#DIV/0!")
            if name == "KURT" and len(nums) < 4:
                raise _CellError("#DIV/0!")
            count = len(nums)
            mean = sum(nums) / count
            if name == "AVEDEV":
                return _guard(sum(abs(v - mean)
                                  for v in nums) / count)
            if name == "DEVSQ":
                return _guard(sum((v - mean) ** 2
                                  for v in nums))
            variance = sum((v - mean) ** 2 for v in nums)
            if variance == 0:
                raise _CellError("#DIV/0!")
            if name == "SKEW.P":
                return _guard(
                    (sum((v - mean) ** 3 for v in nums)
                     / count)
                    / (variance / count) ** 1.5)
            sample = math.sqrt(variance / (count - 1))
            if name == "SKEW":
                return _guard(
                    count / ((count - 1) * (count - 2))
                    * sum(((v - mean) / sample) ** 3
                          for v in nums))
            return _guard(
                count * (count + 1)
                / ((count - 1) * (count - 2) * (count - 3))
                * sum(((v - mean) / sample) ** 4
                      for v in nums)
                - 3 * (count - 1) ** 2
                / ((count - 2) * (count - 3)))
        if name == "TRIMMEAN":
            # TRIMMEAN(array, percent) (P39-OFFICE): the
            # excluded count is percent*n rounded down to
            # an even number, half from each end. A
            # percent outside [0, 1) is #NUM! (Excel;
            # LibreOffice #VALUE!, verified).
            arity(2)
            nums = sorted(nums_of(args[:1]))
            percent = num(1)
            if not nums or not 0 <= percent < 1:
                raise _CellError("#NUM!")
            trim = int(percent * len(nums)) // 2
            kept = nums[trim:len(nums) - trim] \
                if trim else nums
            return _guard(sum(kept) / len(kept))
        if name in ("PERCENTRANK", "PERCENTRANK.INC",
                    "PERCENTRANK.EXC"):
            # PERCENTRANK family (P39-OFFICE): the rank of
            # x in the array, interpolated between values
            # and rounded to significance digits (3 by
            # default, verified). .INC spans 0..1 over
            # n-1, .EXC spans 1/(n+1)..n/(n+1); x outside
            # the data is #N/A and significance under 1
            # is #NUM! (Excel; LibreOffice #VALUE!).
            arity(2, 3)
            nums = sorted(nums_of(args[:1]))
            value = num(1)
            significance = int(num(2)) \
                if len(args) == 3 else 3
            if significance < 1:
                raise _CellError("#NUM!")
            if not nums or value < nums[0] \
                    or value > nums[-1]:
                raise _CellError("#N/A")
            index = float(nums.index(value)) \
                if value in nums else None
            if index is None:
                below = max(i for i, v in enumerate(nums)
                            if v < value)
                index = below + (value - nums[below]) \
                    / (nums[below + 1] - nums[below])
            if name == "PERCENTRANK.EXC":
                rank = (index + 1) / (len(nums) + 1)
            elif len(nums) == 1:
                rank = 1.0
            else:
                rank = index / (len(nums) - 1)
            return _guard(_round_half_away(
                rank, significance))
        if name in (
                # P40-OFFICE: the regression family and the
                # hyperbolic / math / text tail recorded in
                # P39 — see the branch below.
                "SLOPE", "INTERCEPT", "CORREL", "RSQ", "STEYX",
                "FORECAST", "FORECAST.LINEAR", "TREND",
                "GROWTH", "LINEST", "LOGEST", "COVAR",
                "COVARIANCE.P", "COVARIANCE.S", "STANDARDIZE",
                "FISHER", "FISHERINV", "SINH", "COSH", "TANH",
                "ASINH", "ACOSH", "ATANH", "SEC", "CSC", "COT",
                "SECH", "CSCH", "COTH", "ACOT", "ACOTH",
                "SQRTPI", "FACTDOUBLE", "MULTINOMIAL",
                "SERIESSUM", "COMBINA", "PERMUTATIONA",
                "ROMAN", "ARABIC", "BASE", "DECIMAL", "BITAND",
                "BITOR", "BITXOR", "BITLSHIFT", "BITRSHIFT",
                "UNICHAR", "UNICODE"):
            return self._p40_call(name, args, sheet_idx)
        if name in (
                # P41-OFFICE: distributions, tests, ERF/ERFC
                # and DOLLAR/FIXED — see _p41_call.
                "NORM.DIST", "NORM.S.DIST", "NORM.INV",
                "NORM.S.INV", "LOGNORM.DIST", "LOGNORM.INV",
                "T.DIST", "T.DIST.RT", "T.DIST.2T", "T.INV",
                "T.INV.2T", "CHISQ.DIST", "CHISQ.DIST.RT",
                "CHISQ.INV", "CHISQ.INV.RT", "F.DIST",
                "F.DIST.RT", "F.INV", "F.INV.RT", "BINOM.DIST",
                "BINOM.DIST.RANGE", "BINOM.INV",
                "POISSON.DIST", "EXPON.DIST", "GAMMA.DIST",
                "GAMMA.INV", "GAMMALN.PRECISE", "GAMMA",
                "BETA.DIST", "BETA.INV", "WEIBULL.DIST",
                "HYPGEOM.DIST", "NEGBINOM.DIST",
                "CONFIDENCE.NORM", "CONFIDENCE.T", "Z.TEST",
                "T.TEST", "CHISQ.TEST", "F.TEST", "NORMDIST",
                "NORMSDIST", "NORMINV", "NORMSINV",
                "LOGNORMDIST", "LOGINV", "TDIST", "TINV",
                "CHIDIST", "CHIINV", "FDIST", "FINV",
                "BINOMDIST", "CRITBINOM", "POISSON",
                "EXPONDIST", "GAMMADIST", "GAMMAINV",
                "GAMMALN", "BETADIST", "BETAINV", "WEIBULL",
                "HYPGEOMDIST", "NEGBINOMDIST", "CONFIDENCE",
                "ZTEST", "TTEST", "CHITEST", "FTEST", "PROB",
                "ERF", "ERFC", "ERF.PRECISE", "ERFC.PRECISE",
                "DOLLAR", "FIXED"):
            return self._p41_call(name, args, sheet_idx)
        if name in (
                # P42-OFFICE: the bond-coupon family
                # recorded in P41 — see _p42_call.
                "ACCRINT", "ACCRINTM", "COUPDAYBS",
                "COUPDAYS", "COUPDAYSNC", "COUPNCD",
                "COUPNUM", "COUPPCD", "DURATION",
                "MDURATION", "ODDFPRICE", "ODDFYIELD",
                "ODDLPRICE", "ODDLYIELD", "PRICE",
                "PRICEDISC", "PRICEMAT", "YIELD",
                "YIELDDISC", "YIELDMAT"):
            return self._p42_call(name, args, sheet_idx)
        if name in (
                # P43-OFFICE: SUBTOTAL/AGGREGATE, the
                # French depreciation pair recorded in
                # P42, and ISERR/ERROR.TYPE — see
                # _p43_call.
                "SUBTOTAL", "AGGREGATE", "AMORDEGRC",
                "AMORLINC", "ISERR", "ERROR.TYPE"):
            return self._p43_call(name, args, sheet_idx)
        if name in (
                # P44-OFFICE: the database and matrix
                # families recorded in P43 — see
                # _p44_call.
                "DAVERAGE", "DCOUNT", "DCOUNTA", "DGET",
                "DMAX", "DMIN", "DPRODUCT", "DSTDEV",
                "DSTDEVP", "DSUM", "DVAR", "DVARP",
                "MMULT", "MINVERSE", "MDETERM", "MUNIT"):
            return self._p44_call(name, args, sheet_idx)
        if name in (
                # P45-OFFICE: the engineering
                # conversions recorded in P44 — see
                # _p45_call.
                "BIN2DEC", "BIN2HEX", "BIN2OCT",
                "DEC2BIN", "DEC2HEX", "DEC2OCT",
                "HEX2BIN", "HEX2DEC", "HEX2OCT",
                "OCT2BIN", "OCT2DEC", "OCT2HEX",
                "CONVERT", "COMPLEX", "IMABS",
                "IMAGINARY", "IMREAL", "IMARGUMENT",
                "IMCONJUGATE", "IMEXP", "IMLN",
                "IMLOG10", "IMLOG2", "IMPOWER",
                "IMPRODUCT", "IMDIV", "IMQUOTIENT",
                "IMSUB", "IMSUM", "IMSIN", "IMCOS",
                "IMTAN", "IMSINH", "IMCOSH", "IMSEC",
                "IMCSC", "IMCOT", "IMSECH", "IMCSCH",
                "IMCOTH", "IMSQRT"):
            return self._p45_call(name, args, sheet_idx)
        if name in (
                # P46-OFFICE: the recorded tail — see
                # _p46_call.
                "SUMX2MY2", "SUMX2PY2", "SUMXMY2",
                "RANDARRAY", "ARRAYTOTEXT",
                "VALUETOTEXT", "NUMBERVALUE"):
            return self._p46_call(name, args, sheet_idx)
        if name in (
                # P47-OFFICE: Bessel/DELTA/GESTEP/
                # FREQUENCY/REPLACE/EXPAND/ENCODEURL —
                # see _p47_call.
                "BESSELI", "BESSELJ", "BESSELK",
                "BESSELY", "DELTA", "GESTEP",
                "FREQUENCY", "REPLACE", "EXPAND",
                "ENCODEURL"):
            return self._p47_call(name, args, sheet_idx)
        if name in (
                # P48-OFFICE: reference inspection —
                # see _p48_call.
                "HYPERLINK", "ISFORMULA", "FORMULATEXT",
                "SHEET", "SHEETS", "AREAS", "CELL"):
            return self._p48_call(name, args, sheet_idx)
        if name in (
                # P49-OFFICE: DBCS/width text — see
                # _p49_call.
                "LEFTB", "RIGHTB", "MIDB", "LENB",
                "FINDB", "SEARCHB", "REPLACEB", "ASC",
                "JIS", "DBCS", "PHONETIC", "BAHTTEXT"):
            return self._p49_call(name, args, sheet_idx)
        if name in (
                # P50-OFFICE: aggregation family — see
                # _p50_call.
                "GROUPBY", "PIVOTBY", "PERCENTOF",
                "TRIMRANGE"):
            return self._p50_call(name, args, sheet_idx)
        if name in (
                # P51-OFFICE: the pure-local tail — see
                # _p51_call.
                "CONCATENATE", "PEARSON", "GAUSS", "PHI",
                "EUROCONVERT", "NUMBERSTRING",
                "FORECAST.ETS", "FORECAST.ETS.CONFINT",
                "FORECAST.ETS.SEASONALITY",
                "FORECAST.ETS.STAT"):
            return self._p51_call(name, args, sheet_idx)
        if name in ("RANK", "RANK.AVG"):
            arity(2, 3)
            value = num(0)
            nums = nums_of(args[1:2])
            ascending = len(args) == 3 and num(2) != 0
            ahead = sum(1 for v in nums
                        if (v < value if ascending
                            else v > value))
            if name == "RANK":
                return ahead + 1
            # RANK.AVG: tied values share the average of
            # the ranks they occupy.
            ties = sum(1 for v in nums if v == value)
            return ahead + 1 + (ties - 1) / 2 if ties \
                else ahead + 1
        if name in ("ROUNDUP", "ROUNDDOWN", "TRUNC"):
            arity(1, 2)
            digits = int(num(1)) if len(args) == 2 else 0
            if not -300 <= digits <= 300:
                raise _CellError("#VALUE!")
            from decimal import ROUND_DOWN, ROUND_UP  # noqa: PLC0415
            value = num(0)
            quantum = Decimal(1).scaleb(-digits)
            if name == "TRUNC":
                rounding = ROUND_DOWN
            elif name == "ROUNDUP":
                rounding = ROUND_UP
            else:
                rounding = ROUND_DOWN
            try:
                return _guard(float(Decimal(repr(value)).quantize(
                    quantum, rounding=rounding)))
            except Exception:  # noqa: BLE001 — huge value
                factor = 10.0 ** digits
                scaled = abs(value) * factor
                whole = math.ceil(scaled) \
                    if name == "ROUNDUP" else math.floor(scaled)
                return _guard(math.copysign(whole, value)
                              / factor)
        if name in ("CEILING", "FLOOR", "MROUND"):
            arity(2, 3) if name != "MROUND" else arity(2)
            value, step = num(0), num(1)
            if step == 0:
                if name == "MROUND":
                    raise _CellError("#DIV/0!")
                return 0
            if (value < 0) != (step < 0) and value != 0:
                # Legacy CEILING/FLOOR/MROUND refuse mixed
                # signs (LibreOffice spells them
                # COM.MICROSOFT.* in ODS for this reason).
                raise _CellError("#NUM!")
            ratio = abs(value) / abs(step)
            if name == "CEILING":
                whole = math.ceil(ratio - 1e-12)
            elif name == "FLOOR":
                whole = math.floor(ratio + 1e-12)
            else:
                whole = math.floor(ratio + 0.5)
            return _guard(math.copysign(whole * abs(step),
                                        value))
        if name in ("CEILING.MATH", "FLOOR.MATH",
                    "CEILING.PRECISE", "FLOOR.PRECISE",
                    "ISO.CEILING"):
            arity(1, 3) if name.endswith(".MATH") \
                else arity(1, 2)
            value = num(0)
            step = abs(num(1)) if len(args) >= 2 else 1
            if step == 0:
                return 0
            # The .MATH/.PRECISE family rounds toward
            # +infinity / -infinity whatever the signs
            # (significance's sign is ignored); a nonzero
            # .MATH mode flips negative numbers to away
            # from / toward zero. Verified in LibreOffice.
            mode = len(args) == 3 and num(2) != 0
            ratio = value / step
            if name.startswith(("CEILING", "ISO")):
                whole = math.floor(ratio + 1e-12) \
                    if mode and value < 0 \
                    else math.ceil(ratio - 1e-12)
            else:
                whole = math.ceil(ratio - 1e-12) \
                    if mode and value < 0 \
                    else math.floor(ratio + 1e-12)
            return _guard(whole * step)
        if name == "QUOTIENT":
            arity(2)
            if num(1) == 0:
                raise _CellError("#DIV/0!")
            return math.trunc(num(0) / num(1))
        if name in ("SIGN", "EVEN", "ODD", "ISEVEN", "ISODD"):
            arity(1)
            value = num(0)
            if name == "SIGN":
                return (value > 0) - (value < 0)
            if name in ("ISEVEN", "ISODD"):
                even = int(value) % 2 == 0
                return even if name == "ISEVEN" else not even
            whole = math.ceil(abs(value))
            want_even = name == "EVEN"
            if (whole % 2 == 0) != want_even:
                whole += 1
            return int(math.copysign(whole, value)) \
                if value else (0 if want_even else 1)
        if name == "PI":
            arity(0)
            return math.pi
        if name in ("RAND", "RANDBETWEEN"):
            # Volatile, honestly (P37-OFFICE): a fresh draw
            # on every recalculation — every evaluate pass
            # in Python, every grid recompute in the
            # browser — never a faked fixed value. Within
            # one pass a cell's value is cached like any
            # other, so two cells reading one RAND cell
            # agree, as in Excel; =RAND()=RAND() in one
            # formula draws twice, also as in Excel.
            if name == "RAND":
                arity(0)
                return random.random()
            arity(2)
            low, high = int(num(0)), int(num(1))
            if low > high:
                raise _CellError("#NUM!")
            if high - low > 9_007_199_254_740_991:
                raise _CellError("#VALUE!")
            return random.randint(low, high)
        if name in ("EXP", "LN", "LOG10", "LOG", "SIN",
                    "COS", "TAN", "ASIN", "ACOS", "ATAN",
                    "ATAN2", "DEGREES", "RADIANS"):
            if name in ("LOG", "ATAN2"):
                arity(1, 2) if name == "LOG" else arity(2)
            else:
                arity(1)
            value = num(0)
            try:
                if name == "EXP":
                    return _guard(math.exp(value))
                if name in ("LN", "LOG10", "LOG"):
                    if value <= 0:
                        raise _CellError("#NUM!")
                    if name == "LN":
                        return _guard(math.log(value))
                    if name == "LOG10":
                        return _guard(math.log10(value))
                    base = num(1) if len(args) == 2 else 10
                    if base <= 0 or base == 1:
                        raise _CellError("#NUM!")
                    return _guard(math.log(value, base))
                if name in ("ASIN", "ACOS"):
                    if not -1 <= value <= 1:
                        raise _CellError("#NUM!")
                    return _guard(getattr(math, name.lower())(
                        value))
                if name == "ATAN2":
                    # Excel ATAN2(x, y): the angle to (x, y).
                    return _guard(math.atan2(num(1), value))
                if name == "DEGREES":
                    return _guard(math.degrees(value))
                if name == "RADIANS":
                    return _guard(math.radians(value))
                return _guard(getattr(math, name.lower())(value))
            except OverflowError:
                raise _CellError("#VALUE!") from None
        if name in ("GCD", "LCM", "FACT", "COMBIN",
                    "PERMUT"):
            if name == "FACT":
                arity(1)
                count = int(num(0))
                if count < 0:
                    raise _CellError("#NUM!")
                if count > 170:
                    raise _CellError("#VALUE!")
                return math.factorial(count)
            if name in ("COMBIN", "PERMUT"):
                arity(2)
                total, pick = int(num(0)), int(num(1))
                if total < 0 or pick < 0 or pick > total:
                    raise _CellError("#NUM!")
                result = math.comb(total, pick) \
                    if name == "COMBIN" \
                    else math.perm(total, pick)
                return _guard(result)
            if not args:
                raise _CellError("#VALUE!")
            values = [int(v) for v in nums_of(args)]
            if any(v < 0 for v in values):
                raise _CellError("#NUM!")
            if name == "GCD":
                result = 0
                for value in values:
                    result = math.gcd(result, value)
                return result
            result = 1
            for value in values:
                if value == 0:
                    return 0
                result = _guard(result * value
                                // math.gcd(result, value))
            return result if values else 0
        if name == "XOR":
            if not args:
                raise _CellError("#VALUE!")
            vals = self.logical_values(args, sheet_idx)
            if not vals:
                raise _CellError("#VALUE!")
            return sum(vals) % 2 == 1
        if name in ("ISLOGICAL", "ISNONTEXT", "TYPE", "N",
                    "T"):
            arity(1)
            if name == "TYPE":
                try:
                    value = self.node(args[0], sheet_idx)
                except _CellError as error:
                    if error.code == "#CALC!":
                        raise
                    return 16
                if isinstance(value, _Lambda):
                    raise _CellError("#CALC!")
                if isinstance(value, list):
                    return 64
                if isinstance(value, bool):
                    return 4
                if isinstance(value, str):
                    return 2
                return 1
            if name in ("ISLOGICAL", "ISNONTEXT"):
                try:
                    value = scalar(0)
                except _CellError:
                    # P51B87-F: an error is not logical
                    # and is not text (Excel ISNONTEXT
                    # of #N/A is TRUE).
                    return name == "ISNONTEXT"
                if name == "ISLOGICAL":
                    return isinstance(value, bool)
                return not isinstance(value, str)
            value = scalar(0)
            if name == "T":
                return value if isinstance(value, str) else ""
            # N: a date reads as its Excel serial number.
            if isinstance(value, bool):
                return 1 if value else 0
            if isinstance(value, datetime):
                return ((value.date() - _SERIAL_EPOCH).days
                        + (value.hour * 3600 + value.minute * 60
                           + value.second) / 86400)
            if isinstance(value, date):
                return (value - _SERIAL_EPOCH).days
            if isinstance(value, (int, float)):
                return value
            return 0
        if name in ("CHAR", "CODE", "CLEAN"):
            arity(1)
            if name == "CHAR":
                code = int(num(0))
                if not 1 <= code <= 255:
                    raise _CellError("#VALUE!")
                return chr(code)
            text = _to_text(scalar(0))
            if name == "CODE":
                if not text:
                    raise _CellError("#VALUE!")
                return ord(text[0])
            return "".join(ch for ch in text if ord(ch) >= 32)
        if name in ("TEXTBEFORE", "TEXTAFTER"):
            arity(2, 6)
            text = _to_text(scalar(0))
            delimiter = _to_text(scalar(1))
            instance = int(num(2)) if len(args) >= 3 else 1
            fold = len(args) >= 4 and num(3) != 0
            match_end = len(args) >= 5 and num(4) != 0
            if instance == 0:
                raise _CellError("#VALUE!")
            if delimiter == "":
                return "" if name == "TEXTBEFORE" else text
            haystack = text.lower() if fold else text
            needle = delimiter.lower() if fold else delimiter
            starts = []
            at = haystack.find(needle)
            while at >= 0:
                starts.append(at)
                at = haystack.find(needle, at + len(needle))
            if match_end:
                starts.append(len(text))
            pick = instance - 1 if instance > 0 \
                else len(starts) + instance
            if not 0 <= pick < len(starts):
                if len(args) == 6:
                    return scalar(5)
                raise _CellError("#N/A")
            at = starts[pick]
            if name == "TEXTBEFORE":
                return text[:at]
            return text[at + (0 if at == len(text)
                              else len(delimiter)):]
        if name in ("HOUR", "MINUTE", "SECOND",
                    "TIMEVALUE"):
            arity(1)
            if name == "TIMEVALUE":
                return _guard(_clock_fraction(scalar(0)))
            value = scalar(0)
            if isinstance(value, datetime):
                parts = (value.hour, value.minute,
                         value.second)
            elif isinstance(value, date):
                parts = (0, 0, 0)
            elif isinstance(value, str):
                fraction = _clock_fraction(value)
                total = int(fraction * 86400 + 1e-6)
                parts = (total // 3600, total % 3600 // 60,
                         total % 60)
            else:
                number = _to_number(value)
                if number < 0:
                    raise _CellError("#NUM!")
                total = int((number % 1) * 86400 + 1e-6)
                parts = (total // 3600, total % 3600 // 60,
                         total % 60)
            return parts[("HOUR", "MINUTE",
                          "SECOND").index(name)]
        if name == "TEXTSPLIT":
            return self._textsplit_call(args, sheet_idx)
        if name in ("REGEXTEST", "REGEXEXTRACT",
                    "REGEXREPLACE"):
            return self._regex_call(name, args, sheet_idx)
        if name in ("DATEDIF", "DAYS", "NETWORKDAYS",
                    "WORKDAY", "WEEKNUM", "ISOWEEKNUM",
                    "YEARFRAC", "NETWORKDAYS.INTL",
                    "WORKDAY.INTL", "DAYS360"):
            return self._workday_call(name, args, sheet_idx)
        if name in ("XMATCH", "LOOKUP"):
            return self._xmatch_call(name, args, sheet_idx)
        if name in ("CHOOSECOLS", "CHOOSEROWS",
                    "WRAPROWS", "WRAPCOLS"):
            return self._shape_call(name, args, sheet_idx)
        raise _CellError("#NAME?")

    def _textsplit_call(self, args, sheet_idx):
        """TEXTSPLIT(text, col_delim, [row_delim],
        [ignore_empty], [match_mode], [pad]) (P37-OFFICE):
        spills right by columns, down by rows, a grid by
        both; ragged rows pad with #N/A unless the caller
        names a pad. A delimiter argument may carry several
        delimiters (a range/array); an empty-string
        delimiter means "no split on that axis", which is
        how a row-only split is written here."""
        if not 2 <= len(args) <= 6:
            raise _CellError("#VALUE!")
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        text = _to_text(scalar(0))

        def delimiters(index):
            if index >= len(args):
                return []
            values = self.flat(args[index:index + 1],
                               sheet_idx)
            return [d for d in (_to_text(v) for v in values)
                    if d != ""]

        col_delims = delimiters(1)
        row_delims = delimiters(2)
        if not col_delims and not row_delims:
            raise _CellError("#VALUE!")
        ignore_empty = len(args) >= 4 \
            and _to_number(scalar(3)) != 0
        fold = False
        if len(args) >= 5:
            mode = int(_to_number(scalar(4)))
            if mode not in (0, 1):
                raise _CellError("#VALUE!")
            fold = mode == 1
        pad = scalar(5) if len(args) == 6 else "#N/A"

        def split(value, delims):
            if not delims:
                return [value]
            haystack = value.lower() if fold else value
            pieces, start = [], 0
            while True:
                best_at, best_delim = None, None
                for delim in delims:
                    needle = delim.lower() if fold else delim
                    at = haystack.find(needle, start)
                    if at >= 0 and (best_at is None
                                    or at < best_at
                                    or (at == best_at
                                        and len(delim)
                                        > len(best_delim))):
                        best_at, best_delim = at, delim
                if best_at is None:
                    pieces.append(value[start:])
                    return pieces
                pieces.append(value[start:best_at])
                start = best_at + len(best_delim)
                if len(pieces) > MAX_RANGE_CELLS:
                    raise _CellError("#VALUE!")

        rows = []
        for line in split(text, row_delims):
            row = split(line, col_delims)
            if ignore_empty:
                row = [piece for piece in row if piece != ""]
            rows.append(row)
        if ignore_empty:
            rows = [row for row in rows if row]
        if not rows or not any(rows):
            # An empty array is #CALC!, as in Excel.
            raise _CellError("#CALC!")
        width = max(len(row) for row in rows)
        if len(rows) * width > MAX_RANGE_CELLS:
            raise _CellError("#VALUE!")
        for row in rows:
            row.extend([pad] * (width - len(row)))
        return _array_from_grid(rows)

    def _regex_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0915 — one branch per REGEX shape
        """REGEXTEST / REGEXEXTRACT / REGEXREPLACE
        (P37-OFFICE) on the bounded Pike-VM engine above:
        case_sensitivity 0 (default) is case-sensitive, 1
        ignores case, as Excel spells it."""
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731

        def case_flag(index):
            if index >= len(args):
                return False
            mode = int(_to_number(scalar(index)))
            if mode not in (0, 1):
                raise _CellError("#VALUE!")
            return mode == 1

        if name == "REGEXTEST":
            if len(args) not in (2, 3):
                raise _CellError("#VALUE!")
            text = _to_text(scalar(0))
            compiled = _regex_compile(
                _to_text(scalar(1)), case_flag(2))
            return bool(_regex_matches(compiled, text))
        if name == "REGEXEXTRACT":
            if not 2 <= len(args) <= 4:
                raise _CellError("#VALUE!")
            text = _to_text(scalar(0))
            mode = int(_to_number(scalar(2))) \
                if len(args) >= 3 else 0
            if mode not in (0, 1, 2):
                raise _CellError("#VALUE!")
            compiled = _regex_compile(
                _to_text(scalar(1)), case_flag(3))
            found = _regex_matches(compiled, text)
            if not found:
                raise _CellError("#N/A")
            if mode == 0:
                begin, end, _slots = found[0]
                return text[begin:end]
            if mode == 1:
                # All matches spill across the row, as in
                # Excel.
                return _array_from_grid(
                    [[text[begin:end]
                      for begin, end, _s in found]])
            if compiled[1] == 0:
                raise _CellError("#VALUE!")
            slots = found[0][2]
            return _array_from_grid([[
                "" if slots[2 * g] is None
                else text[slots[2 * g]:slots[2 * g + 1]]
                for g in range(1, compiled[1] + 1)]])
        # REGEXREPLACE(text, pattern, replacement,
        # [occurrence], [case_sensitivity]); occurrence 0
        # or omitted replaces every match.
        if not 3 <= len(args) <= 5:
            raise _CellError("#VALUE!")
        text = _to_text(scalar(0))
        replacement = _to_text(scalar(2))
        occurrence = int(_to_number(scalar(3))) \
            if len(args) >= 4 else 0
        if occurrence < 0:
            raise _CellError("#VALUE!")
        compiled = _regex_compile(
            _to_text(scalar(1)), case_flag(4))
        found = _regex_matches(compiled, text)
        if occurrence > len(found):
            return text
        chosen = found if occurrence == 0 \
            else [found[occurrence - 1]]

        def expand(hit):
            begin, end, slots = hit
            out, i = [], 0
            while i < len(replacement):
                char = replacement[i]
                if char != "$" \
                        or i + 1 >= len(replacement):
                    out.append(char)
                    i += 1
                    continue
                nxt = replacement[i + 1]
                if nxt == "$":
                    out.append("$")
                    i += 2
                elif nxt == "&":
                    out.append(text[begin:end])
                    i += 2
                elif nxt == "`":
                    out.append(text[:begin])
                    i += 2
                elif nxt == "'":
                    out.append(text[end:])
                    i += 2
                elif nxt.isdigit():
                    digits = nxt
                    if i + 2 < len(replacement) \
                            and replacement[i + 2].isdigit() \
                            and int(digits
                                    + replacement[i + 2]) \
                            <= compiled[1]:
                        digits += replacement[i + 2]
                    group = int(digits)
                    if group == 0 or group > compiled[1]:
                        out.append("$")
                        i += 1
                    else:
                        if slots[2 * group] is not None:
                            out.append(text[
                                slots[2 * group]:
                                slots[2 * group + 1]])
                        i += 1 + len(digits)
                else:
                    out.append("$")
                    i += 1
            return "".join(out)

        pieces, cursor = [], 0
        for hit in chosen:
            pieces.append(text[cursor:hit[0]])
            pieces.append(expand(hit))
            cursor = hit[1]
        pieces.append(text[cursor:])
        return _guard("".join(pieces))

    def _workday_call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per date shape
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731
        if name == "ISOWEEKNUM":
            if len(args) != 1:
                raise _CellError("#VALUE!")
            return _as_date(scalar(0)).isocalendar()[1]
        if name == "WEEKNUM":
            if len(args) not in (1, 2):
                raise _CellError("#VALUE!")
            day = _as_date(scalar(0))
            kind = int(num(1)) if len(args) == 2 else 1
            if kind == 21:
                return day.isocalendar()[1]
            # 1 = Sunday start, 2/11 = Monday, 12..17 =
            # Tuesday..Sunday (Excel return types).
            starts = {1: 6, 2: 0, 11: 0, 12: 1, 13: 2,
                      14: 3, 15: 4, 16: 5, 17: 6}
            if kind not in starts:
                raise _CellError("#NUM!")
            jan1 = date(day.year, 1, 1)
            offset = (jan1.weekday() - starts[kind]) % 7
            return ((day - jan1).days + offset) // 7 + 1
        if len(args) < 2:
            raise _CellError("#VALUE!")
        first = _as_date(scalar(0))
        if name == "DAYS":
            if len(args) != 2:
                raise _CellError("#VALUE!")
            return (first - _as_date(scalar(1))).days
        if name == "DATEDIF":
            if len(args) != 3:
                raise _CellError("#VALUE!")
            end = _as_date(scalar(1))
            unit = _to_text(scalar(2)).strip().upper()
            if end < first or unit not in (
                    "Y", "M", "D", "YM", "YD", "MD"):
                raise _CellError("#NUM!")
            if unit == "D":
                return (end - first).days
            years = end.year - first.year - (
                (end.month, end.day) < (first.month,
                                        first.day))
            months = (end.year - first.year) * 12 \
                + end.month - first.month \
                - (end.day < first.day)
            if unit == "Y":
                return years
            if unit == "M":
                return months
            if unit == "YM":
                return months % 12
            if unit == "MD":
                # Days past the whole-month anchor; never
                # negative (Excel's MD is a known bug —
                # LibreOffice answers -1 for 31 Jan to
                # 1 Mar, verified; Sangam answers 1).
                return (end - _add_months(first, months)).days
            # YD: days past the last anniversary.
            anchor = _add_months(first, years * 12)
            return (end - anchor).days
        if name == "DAYS360":
            # DAYS360(start, end, [european]) (P38-OFFICE),
            # verified in LibreOffice 24.2.7.2: US/NASD by
            # default — a start on February's last day or
            # the 31st counts as the 30th, an end on the
            # 31st counts as the 30th only when the
            # (adjusted) start is the 30th or later, so
            # 28 Feb -> 31 Mar is 30 here even though
            # YEARFRAC basis 0 counts 31 (its own quirk,
            # kept there). European caps both days at 30.
            # Reversed dates answer negative; no swapping.
            if len(args) not in (2, 3):
                raise _CellError("#VALUE!")
            end = _as_date(scalar(1))
            european = len(args) == 3 \
                and _to_bool(scalar(2))
            d1, d2 = first.day, end.day
            if european:
                d1, d2 = min(d1, 30), min(d2, 30)
            else:
                feb_last = first.month == 2 and (
                    first + timedelta(days=1)).month == 3
                if feb_last or d1 == 31:
                    d1 = 30
                if d2 == 31 and d1 >= 30:
                    d2 = 30
            return ((end.year - first.year) * 360
                    + (end.month - first.month) * 30
                    + d2 - d1)
        if name == "YEARFRAC":
            if len(args) not in (2, 3):
                raise _CellError("#VALUE!")
            basis = int(num(2)) if len(args) == 3 else 0
            if basis not in (0, 1, 2, 3, 4):
                # Excel #NUM! (LibreOffice #VALUE!, verified).
                raise _CellError("#NUM!")
            return _guard(_yearfrac(
                first, _as_date(scalar(1)), basis))
        if name in ("NETWORKDAYS.INTL", "WORKDAY.INTL"):
            return self._workday_intl_call(
                name, args, sheet_idx, first)
        holidays = set()
        if len(args) == 3:
            for value in self.flat(args[2:], sheet_idx):
                if value is not None and value != "":
                    holidays.add(_as_date(value))
        elif len(args) != 2:
            raise _CellError("#VALUE!")
        if name == "NETWORKDAYS":
            end = _as_date(scalar(1))
            sign = 1
            start = first
            if end < start:
                start, end, sign = end, first, -1
            span = (end - start).days + 1
            count = span // 7 * 5
            for extra in range(span % 7):
                if (start + timedelta(
                        days=span // 7 * 7 + extra)
                        ).weekday() < 5:
                    count += 1
            count -= sum(
                1 for holiday in holidays
                if start <= holiday <= end
                and holiday.weekday() < 5)
            return sign * count
        # WORKDAY
        days = int(num(1))
        if abs(days) > 200_000:
            raise _CellError("#NUM!")
        step = 1 if days >= 0 else -1
        remaining = abs(days)
        day = first
        while remaining:
            day += timedelta(days=step)
            if day.weekday() < 5 and day not in holidays:
                remaining -= 1
        return day

    def _workday_intl_call(self, name, args, sheet_idx,  # noqa: PLR0912 — weekend shapes + both functions
                           first):
        """NETWORKDAYS.INTL / WORKDAY.INTL (P37-OFFICE):
        the weekend is a code (1-7 two-day, 11-17 one-day,
        Excel's table) or a seven-character Monday-first
        string of 0/1. In ODS these ride COM.MICROSOFT.
        and LibreOffice 24.2 calculates them (verified);
        in XLSX _xlfn. they read #NAME? there and are
        preserved for Excel/Sangam."""
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731
        if not 2 <= len(args) <= 4:
            raise _CellError("#VALUE!")
        # Monday=0 .. Sunday=6.
        weekend = {5, 6}
        if len(args) >= 3:
            raw = scalar(2)
            if isinstance(raw, str) and len(raw.strip()) == 7 \
                    and set(raw.strip()) <= {"0", "1"}:
                weekend = {day for day, mark
                           in enumerate(raw.strip())
                           if mark == "1"}
            elif isinstance(raw, str) and raw.strip() != "" \
                    and not _NUM_RE.match(raw.strip()):
                raise _CellError("#VALUE!")
            else:
                code = int(_to_number(raw))
                table = {1: (5, 6), 2: (6, 0), 3: (0, 1),
                         4: (1, 2), 5: (2, 3), 6: (3, 4),
                         7: (4, 5), 11: (6,), 12: (0,),
                         13: (1,), 14: (2,), 15: (3,),
                         16: (4,), 17: (5,)}
                if code not in table:
                    raise _CellError("#VALUE!")
                weekend = set(table[code])
        holidays = set()
        if len(args) == 4:
            for value in self.flat(args[3:], sheet_idx):
                if value is not None and value != "":
                    holidays.add(_as_date(value))
        if name == "NETWORKDAYS.INTL":
            end = _as_date(scalar(1))
            sign = 1
            start = first
            if end < start:
                start, end, sign = end, first, -1
            span = (end - start).days + 1
            count = span // 7 * (7 - len(weekend))
            for extra in range(span % 7):
                if (start + timedelta(
                        days=span // 7 * 7 + extra)
                        ).weekday() not in weekend:
                    count += 1
            count -= sum(
                1 for holiday in holidays
                if start <= holiday <= end
                and holiday.weekday() not in weekend)
            return sign * count
        days = int(num(1))
        if abs(days) > 200_000:
            raise _CellError("#NUM!")
        if days == 0:
            return first
        if len(weekend) == 7:
            raise _CellError("#VALUE!")
        step = 1 if days > 0 else -1
        remaining = abs(days)
        day = first
        while remaining:
            day += timedelta(days=step)
            if day.weekday() not in weekend \
                    and day not in holidays:
                remaining -= 1
        return day

    def _xmatch_call(self, name, args, sheet_idx):  # noqa: PLR0912 — one branch per match shape
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731
        if name == "LOOKUP":
            if len(args) not in (2, 3):
                raise _CellError("#VALUE!")
            grid = self._grid(args[1], sheet_idx, tolerant=True)
            if len(args) == 3:
                result = self._grid(args[2], sheet_idx, tolerant=True)
                line = [row[0] for row in grid] \
                    if len(grid) > 1 else list(grid[0])
                values = [row[0] for row in result] \
                    if len(result) > 1 else list(result[0])
            elif len(grid[0]) > len(grid):
                line, values = list(grid[0]), list(grid[-1])
            else:
                line = [row[0] for row in grid]
                values = [row[-1] for row in grid]
            pos = self._lookup_position(scalar(0), line,
                                        "floor")
            if pos is None or pos >= len(values):
                raise _CellError("#N/A")
            value = values[pos]
            if isinstance(value, _CellError):
                raise value
            return 0 if value is None else value
        # XMATCH
        if not 2 <= len(args) <= 4:
            raise _CellError("#VALUE!")
        grid = self._grid(args[1], sheet_idx, tolerant=True)
        if len(grid) > 1 and len(grid[0]) > 1:
            raise _CellError("#VALUE!")
        line = [row[0] for row in grid] \
            if len(grid) > 1 else list(grid[0])
        match_mode = int(num(2)) if len(args) >= 3 else 0
        search_mode = int(num(3)) if len(args) == 4 else 1
        if match_mode not in (0, -1, 1, 2) \
                or search_mode not in (1, -1, 2, -2):
            raise _CellError("#VALUE!")
        lookup = scalar(0)
        if match_mode in (0, 2):
            order = list(range(len(line)))
            if search_mode < 0:
                order.reverse()
            for i in order:
                if _lookup_equal(lookup, line[i],
                                 wildcards=match_mode == 2):
                    return i + 1
            raise _CellError("#N/A")
        best = None
        for i, value in enumerate(line):
            if value is None or value == "" or isinstance(
                    value, _CellError):
                continue
            if _lookup_equal(lookup, value):
                return i + 1
            side = "<=" if match_mode == -1 else ">="
            closer = ">=" if match_mode == -1 else "<="
            if self.compare(side, value, lookup) and (
                    best is None or self.compare(
                        closer, value, line[best])):
                best = i
        if best is None:
            raise _CellError("#N/A")
        return best + 1

    def _shape_call(self, name, args, sheet_idx):
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731
        if name in ("CHOOSECOLS", "CHOOSEROWS"):
            if len(args) < 2:
                raise _CellError("#VALUE!")
            grid = self._grid(args[0], sheet_idx)
            lines = [[grid[r][c] for r in range(len(grid))]
                     for c in range(len(grid[0]))] \
                if name == "CHOOSECOLS" else grid
            picked = []
            for i in range(1, len(args)):
                for value in self.flat(args[i:i + 1],
                                       sheet_idx):
                    index = int(_to_number(value))
                    if index == 0 or abs(index) > len(lines):
                        raise _CellError("#VALUE!")
                    picked.append(lines[index - 1]
                                  if index > 0
                                  else lines[index])
            if not picked:
                raise _CellError("#VALUE!")
            if name == "CHOOSEROWS":
                return _array_from_grid(picked)
            return _array_from_grid([
                [line[r] for line in picked]
                for r in range(len(grid))])
        # WRAPROWS / WRAPCOLS
        if len(args) not in (2, 3):
            raise _CellError("#VALUE!")
        values = self.flat(args[:1], sheet_idx)
        wrap = int(num(1))
        if wrap < 1 or not values:
            raise _CellError("#VALUE!")
        pad = scalar(2) if len(args) == 3 else "#N/A"
        lines = [values[i:i + wrap]
                 for i in range(0, len(values), wrap)]
        for line in lines:
            line.extend([pad] * (wrap - len(line)))
        if name == "WRAPROWS":
            return _array_from_grid(lines)
        return _array_from_grid([
            [lines[c][r] for c in range(len(lines))]
            for r in range(wrap)])

def evaluate_workbook(wb: dict) -> list[dict]:
    """Computed value per filled cell, per sheet, plus the
    spilled values in empty cells (P32-OFFICE). Errors are
    error-code strings ("#DIV/0!" etc.), never exceptions."""
    wb = normalize_workbook(wb)
    ev = _Evaluator(wb)
    ev._ensure_spills()
    out = []
    for idx, sheet in enumerate(wb["sheets"]):
        values = {}
        for ref in sheet["cells"]:
            try:
                values[ref] = ev.cell_value(idx, ref)
            except _CellError as exc:
                values[ref] = exc.code
            except RecursionError:
                values[ref] = "#VALUE!"
        for ref, value in ev._spill_overlay[idx].items():
            values.setdefault(
                ref, value.code
                if isinstance(value, _CellError) else value)
        out.append(values)
    return out


def spill_overlay(wb: dict) -> list[dict]:
    """Per sheet, {ref: anchor ref} for cells whose value is
    spilled from an array formula elsewhere (P32-OFFICE) — so
    the grid can say where the value comes from."""
    wb = normalize_workbook(wb)
    ev = _Evaluator(wb)
    ev._ensure_spills()
    return [dict(ev._spill_anchor_of[idx])
            for idx in range(len(wb["sheets"]))]


# --------------------------------------------------------------- formatting
def _indian_group(int_part: str) -> str:
    """1234567 -> 12,34,567 (Indian digit grouping for ₹ amounts)."""
    if len(int_part) <= 3:
        return int_part
    head, tail = int_part[:-3], int_part[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


def _grouped(value: float, decimals: int = 2) -> str:
    text = f"{abs(value):,.{decimals}f}"
    int_part, _, frac = text.partition(".")
    grouped = _indian_group(int_part.replace(",", ""))
    return ("-" if value < 0 else "") + grouped + (f".{frac}" if decimals else "")


def format_value(value, fmt: str = "general") -> str:  # noqa: PLR0911 — one return per format
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith("#"):
        return value
    if fmt == "date":
        if isinstance(value, str) and _DATE_RE.match(value.strip()):
            value = _literal(value)
        if isinstance(value, date):
            return value.strftime("%d %b %Y")
        return _to_text(value)
    if fmt in ("number", "currency", "percent"):
        try:
            num = _to_number(value)
        except _CellError:
            return _to_text(value)
        try:
            if fmt == "currency":
                sign = "-" if num < 0 else ""
                return f"{sign}₹{_grouped(abs(num))}"
            if fmt == "percent":
                return f"{num * 100:.2f}%"
            return _grouped(num)
        except OverflowError:
            # A several-hundred-digit integer is a valid cell value;
            # float formatting must not crash the export (P11-STRESS).
            return _to_text(value)
    if isinstance(value, date):
        return value.isoformat()
    return _to_text(value)


# --------------------------------------------------------- structural edits
# A cell reference with its optional sheet prefix, outside string
# literals. The lookahead keeps a defined name that starts like
# a reference (Q1Sales) and a function call (LOG10()
# from being read as a reference (P32-OFFICE).
_REF_TOKEN_RE = re.compile(
    r'"(?:[^"]|"")*"'                       # string literal: leave alone
    r"|(?P<sheet>'(?:[^']|'')+'!|(?:[^\W\d_]|_)(?:[\w.]|[\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0fff\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f])*!)?"
    r"(?P<ref>\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}|\$?\d{1,7}:\$?\d{1,7}|\$?[A-Za-z]{1,3}\$?\d{1,7})(?![\w.(\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0fff\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f])")


def rewrite_formula(formula: str, fn) -> str:
    """Apply fn(ref_text) -> new ref text (or '#REF!') to every cell ref
    outside string literals."""
    if not formula.startswith("="):
        return formula

    def repl(m: re.Match) -> str:
        if not m.group("ref"):
            return m.group(0)
        return (m.group("sheet") or "") + fn(m.group("ref"))

    return _REF_TOKEN_RE.sub(repl, formula)


def _rewrite_structural(formula: str, edited_sheet: str,
                        own_sheet: str | None, fn) -> str:
    """Shift only the references that point at the edited sheet
    (P32-OFFICE): a qualified reference to another sheet keeps
    pointing at that sheet's cells when rows move here, and an
    unqualified reference shifts only in a formula that lives
    on the edited sheet (``own_sheet``)."""
    if not formula.startswith("="):
        return formula

    def repl(m: re.Match) -> str:
        if not m.group("ref"):
            return m.group(0)
        prefix = m.group("sheet")
        if prefix:
            target = prefix[:-1]
            if target.startswith("'"):
                target = target[1:-1].replace("''", "'")
            if target.lower() != edited_sheet:
                return m.group(0)
        elif own_sheet != edited_sheet:
            return m.group(0)
        return (prefix or "") + fn(m.group("ref"))

    return _REF_TOKEN_RE.sub(repl, formula)


def _shift_ref(ref: str, d_row: int, d_col: int,  # noqa: PLR0913,PLR0917 — the shift's full identity; callers pass it positionally once
               row_at: int | None, col_at: int | None,
               delete_row: int | None = None, delete_col: int | None = None,
               relative_only: bool = False) -> str:
    if ":" in ref:  # whole column/row A:A, 1:1 (P51B93-F)
        left, right = ref.split(":", 1)
        is_col = left.strip("$").isalpha()
        sides = []
        for text in (left, right):
            sides.append((text.startswith("$"),
                          letters_to_col(text.strip("$"))
                          if is_col else int(text.strip("$"))))
        lo, hi = sorted(sides, key=lambda side: side[1])
        cap = MAX_COLS if is_col else MAX_ROWS
        delete = delete_col if is_col else delete_row
        insert_at = col_at if is_col else row_at
        delta = d_col if is_col else d_row
        if delete is not None and lo[1] == hi[1] == delete:
            return "#REF!"
        out = []
        for pos, (absolute, value) in enumerate((lo, hi)):
            if relative_only:
                if not absolute:
                    value += delta
            else:
                if insert_at is not None and value >= insert_at:
                    value += delta
                if delete is not None:
                    if value > delete:
                        value -= 1
                    elif value == delete and pos == 1:
                        value -= 1  # end edge pulls back
            if not 1 <= value <= cap:
                return "#REF!"
            out.append(("$" if absolute else "")
                       + (col_to_letters(value) if is_col
                          else str(value)))
        return ":".join(out)
    m = _REF_RE.match(ref)
    col_abs, letters, row_abs, digits = m.group(1), m.group(2), m.group(3), m.group(4)
    row, col = int(digits), letters_to_col(letters)
    if delete_row is not None and row == delete_row:
        return "#REF!"
    if delete_col is not None and col == delete_col:
        return "#REF!"
    if relative_only:
        if not row_abs:
            row += d_row
        if not col_abs:
            col += d_col
    else:
        if row_at is not None and row >= row_at:
            row += d_row
        if col_at is not None and col >= col_at:
            col += d_col
        if delete_row is not None and row > delete_row:
            row -= 1
        if delete_col is not None and col > delete_col:
            col -= 1
    if row < 1 or col < 1 or row > MAX_ROWS or col > MAX_COLS:
        return "#REF!"
    return f"{col_abs}{col_to_letters(col)}{row_abs}{row}"


def _sheet_at(wb: dict, sheet_idx: int) -> dict:
    if not isinstance(sheet_idx, int) or isinstance(sheet_idx, bool) \
            or not 0 <= sheet_idx < len(wb["sheets"]):
        raise SpreadsheetError("That sheet does not exist.")
    return wb["sheets"][sheet_idx]


def _structural(wb: dict, sheet_idx: int, *, insert_row_at=None,  # noqa: PLR0913,PLR0912,PLR0915 — cells, widths, charts, freeze move together
                insert_col_at=None, delete_row_at=None, delete_col_at=None) -> dict:
    wb = normalize_workbook(copy.deepcopy(wb))
    sheet = _sheet_at(wb, sheet_idx)
    for at, cap, what in ((insert_row_at, MAX_ROWS, "row"),
                          (delete_row_at, MAX_ROWS, "row"),
                          (insert_col_at, MAX_COLS, "column"),
                          (delete_col_at, MAX_COLS, "column")):
        if at is not None and (isinstance(at, bool)
                               or not isinstance(at, int)
                               or not 1 <= at <= cap):
            raise SpreadsheetError(f"That {what} is outside the sheet.")

    def moved(row: int, col: int):
        if delete_row_at is not None:
            if row == delete_row_at:
                return None
            if row > delete_row_at:
                row -= 1
        if delete_col_at is not None:
            if col == delete_col_at:
                return None
            if col > delete_col_at:
                col -= 1
        if insert_row_at is not None and row >= insert_row_at:
            row += 1
        if insert_col_at is not None and col >= insert_col_at:
            col += 1
        return row, col

    def moved_range(area: str) -> str | None:
        """A range after the edit: it follows its cells, shrinks when
        an edge row/column is deleted (the surviving cells shift
        into its place), and is None when wholly deleted."""
        start, _, end = area.partition(":")
        r1, c1 = parse_ref(start)
        r2, c2 = parse_ref(end or start)
        a, b = moved(r1, c1), moved(r2, c2)
        if a is None and b is None:
            return None
        # A deleted start edge: the next row/column shifts into its
        # place, so the start stays put. A deleted end edge pulls
        # the end back one.
        top, left = a if a is not None else (r1, c1)
        if b is not None:
            bottom, right = b
        elif delete_row_at is not None:
            bottom, right = r2 - 1, c2
        else:
            bottom, right = r2, c2 - 1
        if delete_row_at is not None and r1 < delete_row_at < r2:
            bottom = r2 - 1
        if delete_col_at is not None and c1 < delete_col_at < c2:
            right = c2 - 1
        return f"{make_ref(top, left)}:{make_ref(bottom, right)}"

    def shift(ref: str) -> str:
        return _shift_ref(
            ref, 1 if insert_row_at else 0, 1 if insert_col_at else 0,
            insert_row_at, insert_col_at, delete_row_at, delete_col_at)

    name = sheet["name"].lower()
    cells = {}
    for ref, cell in sheet["cells"].items():
        spot = moved(*parse_ref(ref))
        if spot is None:
            continue
        cells[make_ref(*spot)] = {**cell, "v": _rewrite_structural(
            cell["v"], name, name, shift)}
    sheet["cells"] = cells
    # Formulas on other sheets that point here shift too; their
    # own unqualified references and references to third sheets
    # stay put (P32-OFFICE: inserting a row here used to shift
    # Other!A5 as well).
    for idx, other in enumerate(wb["sheets"]):
        if idx == sheet_idx:
            continue
        for cell in other["cells"].values():
            raw = cell["v"]
            if raw.startswith("=") and "!" in raw:
                cell["v"] = _rewrite_structural(raw, name, None, shift)
    # Defined names follow their cells the same way: a local
    # name of this sheet shifts its plain references, every
    # name shifts its qualified references to this sheet.
    for entry in wb.get("names") or []:
        own = name if (entry.get("sheet") or "").lower() == name \
            else None
        entry["ref"] = _rewrite_structural(
            "=" + entry["ref"], name, own, shift)[1:]
    widths = {}
    for letters, px in sheet["col_widths"].items():
        spot = moved(1, letters_to_col(letters))
        if spot is not None:
            widths[col_to_letters(spot[1])] = px
    sheet["col_widths"] = widths
    # Charts follow their cells; a chart whose whole range was deleted
    # goes with it. Freeze lines move with the rows/columns they pin.
    charts = []
    for chart in sheet.get("charts", []):
        rng = moved_range(chart["range"])
        if rng is None:
            continue
        kept = {**chart, "range": rng}
        if chart.get("cols"):
            # Picked series columns move with their data (P13);
            # deleting a picked column drops that series.
            picked = []
            for picked_col in chart["cols"]:
                col = picked_col
                if delete_col_at is not None and col == delete_col_at:
                    continue
                if delete_col_at is not None and col > delete_col_at:
                    col -= 1
                elif insert_col_at is not None and col >= insert_col_at:
                    col += 1
                picked.append(col)
            if picked:
                kept["cols"] = picked
            else:
                kept.pop("cols", None)
                kept.pop("multi", None)
        charts.append(kept)
    sheet["charts"] = charts
    # Saved filter / print areas follow their cells the same way
    # (P12/P13): deleting a filter column drops only its condition;
    # deleting a whole print area drops it instead of pointing at
    # other data.
    if sheet.get("filter"):
        conditions = []
        for cond in sheet["filter"]:
            col = cond["col"]
            if delete_col_at is not None and col == delete_col_at:
                continue
            if delete_col_at is not None and col > delete_col_at:
                col -= 1
            elif insert_col_at is not None and col >= insert_col_at:
                col += 1
            conditions.append({**cond, "col": col})
        sheet["filter"] = conditions or None

    sheet["print_areas"] = [kept for area in sheet.get("print_areas", [])
                            if (kept := moved_range(area)) is not None]
    sheet["print_area"] = (sheet["print_areas"][0]
                           if sheet["print_areas"] else None)
    # P24-OFFICE: merges, hidden rows/columns and rules follow their
    # cells the same way. A merge shrunk to one cell by a deletion
    # stops being a merge; deleting a hidden row/column removes it
    # from the list (its neighbour shifts into view, not into hiding).
    if sheet.get("merges"):
        sheet["merges"] = [
            kept for area in sheet["merges"]
            if (kept := moved_range(area)) is not None
            and _range_bounds(kept)[:2] != _range_bounds(kept)[2:]]
    for key, insert_at, delete_at in (
            ("hidden_rows", insert_row_at, delete_row_at),
            ("hidden_cols", insert_col_at, delete_col_at)):
        if sheet.get(key):
            moved_hidden = []
            for hidden_at in sheet[key]:
                if delete_at is not None and hidden_at == delete_at:
                    continue
                shifted = hidden_at
                if delete_at is not None and hidden_at > delete_at:
                    shifted = hidden_at - 1
                elif insert_at is not None and hidden_at >= insert_at:
                    shifted = hidden_at + 1
                moved_hidden.append(shifted)
            sheet[key] = moved_hidden
    for key in ("validations", "conditional"):
        if sheet.get(key):
            kept_rules = []
            for rule in sheet[key]:
                rng = moved_range(rule["range"])
                if rng is not None:
                    kept_rules.append({**rule, "range": rng})
            sheet[key] = kept_rules
    if insert_row_at and insert_row_at <= sheet.get("freeze_rows", 0):
        sheet["freeze_rows"] += 1
    if insert_col_at and insert_col_at <= sheet.get("freeze_cols", 0):
        sheet["freeze_cols"] += 1
    if delete_row_at and delete_row_at <= sheet.get("freeze_rows", 0):
        sheet["freeze_rows"] -= 1
    if delete_col_at and delete_col_at <= sheet.get("freeze_cols", 0):
        sheet["freeze_cols"] -= 1
    if insert_row_at:
        sheet["rows"] = min(MAX_ROWS, sheet["rows"] + 1)
    if insert_col_at:
        sheet["cols"] = min(MAX_COLS, sheet["cols"] + 1)
    return normalize_workbook(wb)


def insert_row(wb: dict, sheet_idx: int, at_row: int) -> dict:
    return _structural(wb, sheet_idx, insert_row_at=at_row)


def delete_row(wb: dict, sheet_idx: int, at_row: int) -> dict:
    return _structural(wb, sheet_idx, delete_row_at=at_row)


def insert_col(wb: dict, sheet_idx: int, at_col: int) -> dict:
    return _structural(wb, sheet_idx, insert_col_at=at_col)


def delete_col(wb: dict, sheet_idx: int, at_col: int) -> dict:
    return _structural(wb, sheet_idx, delete_col_at=at_col)


def fill_range(wb: dict, sheet_idx: int, source_ref: str, target_range: str) -> dict:
    """Copy one cell over a range, adjusting relative references (fill
    down / fill right / drag-fill all reduce to this)."""
    wb = normalize_workbook(copy.deepcopy(wb))
    sheet = _sheet_at(wb, sheet_idx)
    src_row, src_col = parse_ref(source_ref)
    source = sheet["cells"].get(make_ref(src_row, src_col), {"v": ""})
    start, _, end = target_range.partition(":")
    r1, c1 = parse_ref(start)
    r2, c2 = parse_ref(end or start)
    if max(r1, r2) > MAX_ROWS or max(c1, c2) > MAX_COLS \
            or min(r1, r2) < 1 or min(c1, c2) < 1:
        raise SpreadsheetError("That fill range is outside the sheet.")
    if (abs(r2 - r1) + 1) * (abs(c2 - c1) + 1) > MAX_CELLS_PER_SHEET:
        raise SpreadsheetError(
            f"A fill can cover at most {MAX_CELLS_PER_SHEET:,} cells.")
    merges = merge_map(sheet, min(r1, r2), min(c1, c2),
                       max(r1, r2), max(c1, c2))
    for row in range(min(r1, r2), max(r1, r2) + 1):
        for col in range(min(c1, c2), max(c1, c2) + 1):
            if (row, col) == (src_row, src_col):
                continue
            # A covered merge cell holds no value of its own; filling
            # into it would hide data under the merge (P24-OFFICE).
            area = merges.get((row, col))
            if area is not None and _range_bounds(area)[:2] != (row, col):
                continue
            raw = rewrite_formula(source["v"], lambda ref, dr=row - src_row,
                                  dc=col - src_col: _shift_ref(
                                      ref, dr, dc, None, None, relative_only=True))
            entry = {"v": raw}
            if source.get("fmt"):
                entry["fmt"] = source["fmt"]
            if source.get("link"):
                entry["link"] = source["link"]
            if raw == "" and not entry.get("fmt") \
                    and not entry.get("link"):
                sheet["cells"].pop(make_ref(row, col), None)
            else:
                sheet["cells"][make_ref(row, col)] = entry
    return normalize_workbook(wb)


def row_hidden_by_filter(sheet: dict, values: dict, row: int) -> bool:
    """Does the saved filter hide this row? Every condition must
    match (contains, case-insensitive, on the formatted value) for
    the row to show (P13; one condition = the P12 behaviour)."""
    for cond in sheet.get("filter") or []:
        ref = make_ref(row, cond["col"])
        shown = format_value(values.get(ref),
                             sheet["cells"].get(ref, {}).get("fmt", "general"))
        if cond["text"].lower() not in shown.lower():
            return True
    return False


# ------------------------------------------------- P24-OFFICE rules
_OPERATOR_WORDS = {
    "equal": "equal to", "not_equal": "not equal to",
    "greater_than": "greater than",
    "greater_than_or_equal": "at least", "less_than": "less than",
    "less_than_or_equal": "at most", "between": "between",
    "not_between": "outside",
}
_KIND_WORDS = {
    "whole": "a whole number", "decimal": "a number",
    "date": "a date", "time": "a time",
    "text_length": "text with a length",
}


def validation_description(rule: dict) -> str:  # noqa: PLR0911 — one return per rule kind
    """A validation rule in plain words, for the grid and messages."""
    values = rule.get("values") or []
    if rule["kind"] == "list":
        if rule.get("source") == "name":
            return (f"one of the values in the named range "
                    f"{values[0]}") if values \
                else "one of the listed values"
        if rule.get("source") == "range":
            return f"one of the values in {values[0]}" if values \
                else "one of the listed values"
        shown = ", ".join(values[:12])
        if len(values) > 12:
            shown += f", and {len(values) - 12} more"
        return f"one of {shown}"
    if rule["kind"] == "custom":
        return f"a value matching the rule {values[0]}" if values \
            else "a value matching its rule"
    operator = rule.get("operator") or "equal"
    words = _OPERATOR_WORDS.get(operator, operator)
    if rule["kind"] == "text_length":
        if operator in ("between", "not_between") and len(values) > 1:
            return (f"text {words} {values[0]} and {values[1]} "
                    "characters long")
        return f"text {words} {values[0]} characters long" if values \
            else "text of a set length"
    base = _KIND_WORDS.get(rule["kind"], "a value")
    if operator in ("between", "not_between") and len(values) > 1:
        return f"{base} {words} {values[0]} and {values[1]}"
    return f"{base} {words} {values[0]}" if values else base


def _bound_words(bound: dict) -> str:
    """One colour-scale/data-bar bound in plain words (P29)."""
    kind = bound.get("type")
    value = str(bound.get("value") or "")
    if kind == "min":
        return "the lowest value"
    if kind == "max":
        return "the highest value"
    if kind == "percent":
        return f"{value}% of the span"
    if kind == "percentile":
        return f"the {value} percentile"
    if kind == "formula":
        return f"={value}"
    return value


def conditional_description(rule: dict) -> str:  # noqa: PLR0911 — one return per rule kind
    """A highlight rule in plain words, for the grid status line."""
    kind = rule["kind"]
    where = f" on {rule['range']}"
    if kind == "colour_scale":
        stops = rule.get("stops") or []
        if len(stops) >= 2:
            return (f"a colour scale from "
                    f"{_bound_words(stops[0])} to "
                    f"{_bound_words(stops[-1])}{where}")
        return f"a colour scale{where}"
    if kind == "data_bar":
        if rule.get("min") and rule.get("max"):
            return (f"data bars from {_bound_words(rule['min'])} "
                    f"to {_bound_words(rule['max'])}{where}")
        return f"data bars{where}"
    if kind == "icon_set":
        name = str(rule.get("icon_set") or "").lower()
        label = ("traffic-light icons" if "traffic" in name
                 else "arrow icons" if "arrow" in name
                 else "flag icons" if "flag" in name
                 else "star icons" if "star" in name
                 else "rating icons" if "rating" in name
                 or "quarter" in name or "box" in name
                 else "icons")
        return f"{label}{where}"
    if kind == "top10":
        side = "bottom" if rule.get("bottom") else "top"
        amount = f"{rule['rank']}%" if rule.get("percent") \
            else str(rule["rank"])
        return f"the {side} {amount} highlighted{where}"
    if kind == "average":
        side = "above" if rule.get("above") else "below"
        equal = " or equal to" if rule.get("equal") else ""
        return f"values {side}{equal} average highlighted{where}"
    if kind in ("duplicate", "unique"):
        return f"{kind} values highlighted{where}"
    values = rule.get("values") or []
    shown = [v[1:-1].replace('""', '"')
             if len(v) >= 2 and v.startswith('"')
             and v.endswith('"') else v for v in values]
    if kind == "cell_is" and shown:
        words = _OPERATOR_WORDS.get(
            rule.get("operator") or "equal",
            rule.get("operator") or "equal to")
        if rule.get("operator") in ("between", "not_between") \
                and len(shown) > 1:
            return (f"values {words} {shown[0]} and {shown[1]} "
                    f"highlighted{where}")
        return f"values {words} {shown[0]} highlighted{where}"
    if kind == "text" and shown:
        words = {"contains": "containing",
                 "not_contains": "not containing",
                 "begins_with": "beginning with",
                 "ends_with": "ending with"}.get(
                     rule.get("operator") or "contains",
                     "containing")
        return f"text {words} “{shown[0]}” highlighted{where}"
    if kind == "formula":
        shown = values[0] if values else ""
        return (f"cells where {shown} is true highlighted{where}"
                if shown else f"a formula highlight rule{where}")
    return f"a highlight rule{where}"


def _rule_at(sheet: dict, row: int, col: int) -> dict | None:
    for rule in sheet.get("validations") or []:
        r1, c1, r2, c2 = _range_bounds(rule["range"])
        if r1 <= row <= r2 and c1 <= col <= c2:
            return rule
    return None


def _compare(operator: str, left, right, right2=None) -> bool:  # noqa: PLR0911 — one return per operator
    if operator == "equal":
        return left == right
    if operator == "not_equal":
        return left != right
    if operator == "greater_than":
        return left > right
    if operator == "greater_than_or_equal":
        return left >= right
    if operator == "less_than":
        return left < right
    if operator == "less_than_or_equal":
        return left <= right
    if operator == "between":
        return right <= left <= right2
    if operator == "not_between":
        return not right <= left <= right2
    return True


def _date_of(text: object) -> date | None:
    stamp = _parse_datetime_text(str(text or ""))
    if stamp is not None:
        return stamp.date()
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})",
                         str(text or "").strip())
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)),
                        int(match.group(3)))
        except ValueError:
            return None
    return None


def _time_minutes(text: object) -> float | None:
    match = re.fullmatch(r"(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?",
                         str(text or "").strip())
    if not match:
        return None
    return (int(match.group(1)) * 60 + int(match.group(2))
            + int(match.group(3) or 0) / 60)


def _workbook_context(sheet: dict,
                      workbook: dict | None) -> tuple[dict, int]:
    """(workbook, index of ``sheet`` in it) for rule evaluation.

    Without a workbook the sheet stands alone. With one, the sheet
    is found by identity, then by name; a sheet the workbook does
    not carry is placed first so cross-sheet references in its
    rules still resolve against the workbook's other sheets."""
    sheets = (workbook or {}).get("sheets") \
        if isinstance(workbook, dict) else None
    if not isinstance(sheets, list) or not sheets:
        return {"sangam_sheet": 1, "active": 0, "sheets": [sheet]}, 0
    for index, candidate in enumerate(sheets):
        if candidate is sheet:
            return workbook, index
    name = str(sheet.get("name") or "").lower()
    for index, candidate in enumerate(sheets):
        if str(candidate.get("name") or "").lower() == name:
            return workbook, index
    return {"sangam_sheet": 1, "active": 0,
            "sheets": [sheet, *sheets]}, 0


def resolve_defined_name_range(wb: dict, sheet_idx: int,
                               source: object) -> dict | None:
    """A defined name as the cells it points at (P33-OFFICE):
    {"sheet_idx", "sheet", "range"} or None when the name is
    missing, broken, or points at a value rather than cells
    (a constant, a LAMBDA). Follows OFFSET/INDIRECT/INDEX
    names the same way formulas do."""
    parsed = _parse_name_source(source)
    if parsed is None:
        return None
    sheet_name, name = parsed
    try:
        wb = normalize_workbook(wb)
        _sheet_at(wb, sheet_idx)
        evaluator = _Evaluator(wb)
        idx, r1, c1, r2, c2 = evaluator._ref_bounds(
            ("name", sheet_name, name), sheet_idx)
    except (SpreadsheetError, _CellError):
        return None
    return {"sheet_idx": idx, "sheet": wb["sheets"][idx]["name"],
            "range": f"{make_ref(r1, c1)}:{make_ref(r2, c2)}"}


def _finish_imported_charts(raw_wb: dict) -> dict:  # noqa: PLR0912,PLR0915 — resolve series names, then re-link
    """Imported charts -> finished workbook (P34-OFFICE).

    Two honest steps, shared by XLSX and ODS import:

    1. A series whose values/categories/title reference a
       defined name directly (Excel writes ``Book.xlsx!Sales``
       for a workbook name in a series; ODS addresses may be a
       bare name) resolves to the cells that name points at,
       so the chart plots the same data. The chart's own name
       is never set to a series name — in Sangam a chart name
       means the whole table, not one series column.
    2. A chart whose plotted cells exactly match the cells
       one defined name points at re-links to that name, so a
       named chart exported by Sangam (series written as the
       resolved cells, so Excel/LibreOffice plot them) comes
       back still reading its name live — through LibreOffice
       conversions too, since the name definition and the
       series cells both survive. A chart whose name table
       extends further right (unplotted series columns) also
       re-links, with its plotted columns pinned so the plot
       does not change. When two names point at the
       same cells the link is ambiguous and is not guessed:
       the chart keeps plotting its cells, unlinked.
    """
    pending: dict[tuple[int, int], list] = {}
    for sheet_idx, sheet in enumerate(raw_wb.get("sheets") or []):
        if not isinstance(sheet, dict):
            continue
        for chart_idx, chart in enumerate(
                sheet.get("charts") or []):
            if isinstance(chart, dict) \
                    and isinstance(chart.get("_series"), list):
                pending[(sheet_idx, chart_idx)] = chart["_series"]
    wb = normalize_workbook(raw_wb)
    evaluator = _Evaluator(wb)
    sheet_pos = {sheet["name"].lower(): i
                 for i, sheet in enumerate(wb["sheets"])}
    # Literal series titles per chart (P35-OFFICE): (values
    # column, typed words) — the evidence for a heading-row
    # re-link below. Never stored on the chart itself.
    literals: dict[int, list[tuple[int, str]]] = {}

    def resolve_component(component, chart_idx):  # noqa: PLR0911 — one return per component shape
        """(sheet_idx, range) for one series component."""
        if not isinstance(component, dict):
            return None
        if component.get("name"):
            parsed = _parse_name_source(component["name"])
            if parsed is None:
                return None
            if parsed[0] is not None:
                # An ODS dotted workbook name (My.Name) reads
                # sheet-qualified first; separate it against
                # the real sheets/names (P35-OFFICE).
                resolved = _dotted_name_source(
                    f"{parsed[0]}.{parsed[1]}",
                    [s["name"] for s in wb["sheets"]],
                    wb.get("names") or [])
                if resolved is not None:
                    parsed = _parse_name_source(resolved) \
                        or parsed
            try:
                idx, r1, c1, r2, c2 = evaluator._ref_bounds(
                    ("name", parsed[0], parsed[1]), chart_idx)
            except _CellError:
                return None
            return idx, f"{make_ref(r1, c1)}:{make_ref(r2, c2)}"
        rng = _clean_range(component.get("range"))
        if rng is None:
            return None
        sheet_name = component.get("sheet")
        if sheet_name:
            idx = sheet_pos.get(str(sheet_name).lower())
            if idx is None:
                return None
        else:
            idx = chart_idx
        return idx, rng

    for sheet_idx, sheet in enumerate(wb["sheets"]):
        finished = []
        for chart_idx, chart in enumerate(sheet["charts"]):
            series = pending.get((sheet_idx, chart_idx))
            if series is not None:
                rows, cols, values_cols = [], [], []
                source_idx = None
                kept = 0
                for item in series[:MAX_CHART_SERIES]:
                    if not isinstance(item, dict):
                        continue
                    values = resolve_component(
                        item.get("values"), sheet_idx)
                    if values is None:
                        continue
                    kept += 1
                    if source_idx is None:
                        source_idx = values[0]
                    for part in (values, resolve_component(
                            item.get("cats"), sheet_idx)):
                        if part is None:
                            continue
                        a, _, b = part[1].partition(":")
                        rows += [parse_ref(a)[0],
                                 parse_ref(b or a)[0]]
                        cols += [parse_ref(a)[1],
                                 parse_ref(b or a)[1]]
                    values_cols.append(
                        parse_ref(values[1].partition(":")[0])[1])
                    if isinstance(item.get("title_literal"),
                                  str) \
                            and item["title_literal"].strip():
                        literals.setdefault(id(chart), []).append(
                            (values_cols[-1],
                             item["title_literal"].strip()))
                    title = resolve_component(
                        item.get("title"), sheet_idx)
                    if title is not None:
                        t_row, t_col = parse_ref(
                            title[1].partition(":")[0])
                        v_row = parse_ref(
                            values[1].partition(":")[0])[0]
                        if t_row == v_row - 1:
                            rows.append(t_row)
                            cols.append(t_col)
                if not kept:
                    continue  # its series names point nowhere
                chart["range"] = (
                    f"{make_ref(min(rows), min(cols))}:"
                    f"{make_ref(max(rows), max(cols))}")
                if source_idx is not None \
                        and source_idx != sheet_idx:
                    chart["sheet"] = \
                        wb["sheets"][source_idx]["name"]
                else:
                    chart.pop("sheet", None)
                chart.pop("multi", None)
                chart.pop("cols", None)
                if kept > 1 and chart["kind"] != "pie":
                    chart["multi"] = True
                    label_col = min(cols)
                    if values_cols != list(range(
                            label_col + 1,
                            label_col + 1 + len(values_cols))):
                        chart["cols"] = values_cols
            finished.append(chart)
        sheet["charts"] = finished

    # Re-link each unlinked chart to the one name pointing at
    # exactly its cells (see the docstring). Candidates are
    # the name sources a chart on this sheet could carry: a
    # workbook name bare (unless a sheet-local name shadows
    # it here, when bare already means the local one), a
    # local name on this sheet bare, and any other sheet's
    # local name qualified.
    entries = wb.get("names") or []
    if not entries:
        return wb
    local_names = {(str(e.get("sheet") or "").lower(),
                    e["name"].lower()) for e in entries
                   if e.get("sheet")}
    resolved_cache: dict[tuple, tuple | None] = {}

    def entry_bounds(entry, chart_idx):
        key = (id(entry), chart_idx)
        if key not in resolved_cache:
            source_sheet = entry.get("sheet")
            try:
                resolved_cache[key] = evaluator._ref_bounds(
                    ("name", source_sheet, entry["name"]),
                    chart_idx)
            except _CellError:
                resolved_cache[key] = None
        return resolved_cache[key]

    for sheet_idx, sheet in enumerate(wb["sheets"]):
        for chart in sheet["charts"]:
            if chart.get("name"):
                continue
            source_idx = sheet_pos.get(
                str(chart.get("sheet") or "").lower(), sheet_idx)
            r1, c1, r2, c2 = _range_bounds(chart["range"])
            exact, heading, wider, heading_wider = [], [], [], []
            chart_literals = literals.get(id(chart)) or []
            heading_values = evaluate_workbook(wb)[source_idx] \
                if chart_literals else {}

            def heading_match(n_r1, n_c1, n_r2, n_c2,
                              _literals=chart_literals,
                              _bounds=(r1, c1, r2, c2),
                              _values=heading_values):
                """The name is this chart's table plus its
                heading row, and a literal series title is
                that heading's own words (P35-OFFICE). Without
                the literal there is no evidence the chart
                ever read the heading row, so it stays
                unlinked rather than guessing."""
                if not _literals or n_r1 != _bounds[0] - 1 \
                        or (n_c1, n_r2) != (_bounds[1],
                                            _bounds[2]) \
                        or n_c2 < _bounds[3]:
                    return False
                return all(
                    _to_text(_values.get(
                        make_ref(n_r1, col))).strip().casefold()
                    == words.casefold()
                    for col, words in _literals)
            for entry in entries:
                entry_sheet = entry.get("sheet")
                if entry_sheet:
                    if entry_sheet.lower() == sheet["name"].lower():
                        source = entry["name"]
                    else:
                        source = (f"{_quote_sheet_name(entry_sheet)}"
                                  f"!{entry['name']}")
                else:
                    if (sheet["name"].lower(),
                            entry["name"].lower()) in local_names:
                        continue  # bare reads the local name here
                    source = entry["name"]
                bounds = entry_bounds(entry, sheet_idx)
                if bounds is None or bounds[0] != source_idx:
                    continue
                _idx, n_r1, n_c1, n_r2, n_c2 = bounds
                if (n_r1, n_c1, n_r2, n_c2) == (r1, c1, r2, c2):
                    exact.append((source, bounds))
                elif n_c2 == c2 and heading_match(
                        n_r1, n_c1, n_r2, n_c2):
                    heading.append((source, bounds))
                elif chart["kind"] != "pie" and c2 > c1 \
                        and (n_r1, n_c1, n_r2) == (r1, c1, r2) \
                        and n_c2 > c2:
                    wider.append((source, bounds))
                elif chart["kind"] != "pie" and c2 > c1 \
                        and heading_match(n_r1, n_c1, n_r2, n_c2):
                    heading_wider.append((source, bounds))
            tier = exact or heading or wider or heading_wider
            if len(tier) == 1:
                picked, bounds = tier[0]
                chart["name"] = _canonical_name_source(picked) \
                    or picked
                if tier is heading or tier is heading_wider:
                    # The fallback range follows the name's
                    # table, heading row included, so deleting
                    # the name later keeps the same plot.
                    chart["range"] = (
                        f"{make_ref(bounds[1], bounds[2])}:"
                        f"{make_ref(bounds[3], bounds[4])}")
                if (tier is wider or tier is heading_wider) \
                        and not chart.get("cols"):
                    # The name table extends past the plotted
                    # columns: pin the columns the chart plots
                    # now, so following the wider name does not
                    # silently add series or move the values.
                    chart["cols"] = list(range(c1 + 1, c2 + 1)) \
                        if chart.get("multi") else [c2]
                    if len(chart["cols"]) > 1:
                        chart["multi"] = True
    return wb


def _list_options(  # noqa: PLR0911,PLR0912 — one branch per list source
        sheet: dict, rule: dict,
                  workbook: dict | None = None) -> list[str]:
    if rule.get("source") == "name" and rule["values"]:
        # Choices from a named range (P33-OFFICE), read live:
        # editing the named cells, or repointing the name,
        # changes the list. A name pointing at a computed
        # array (SORT(...)) lists its values; a missing or
        # broken name yields no choices, so the rule never
        # blocks on a guess.
        wb, sheet_idx = _workbook_context(sheet, workbook)
        resolved = resolve_defined_name_range(
            wb, sheet_idx, rule["values"][0])
        if resolved is not None:
            source_rule = {"source": "range",
                           "values": [
                               f"{_quote_sheet_name(resolved['sheet'])}!"
                               f"${resolved['range'].replace(':', ':$')}"]}
            return _list_options(sheet, source_rule, wb)
        parsed = _parse_name_source(rule["values"][0])
        if parsed is None:
            return []
        try:
            value = _Evaluator(wb)._name_value(
                parsed[0], parsed[1], sheet_idx)
        except _CellError:
            return []
        if isinstance(value, _Lambda) or value is _OMITTED:
            return []
        items = value if isinstance(value, list) else [value]
        options = []
        for item in items:
            if isinstance(item, _Lambda) or item is _OMITTED:
                continue
            text = _to_text(item)
            if text:
                options.append(text)
            if len(options) >= MAX_RULE_VALUES:
                break
        return options
    if rule.get("source") != "range" or not rule["values"]:
        return list(rule["values"])
    # Choices read live from the named cells (bounded), on the
    # sheet the source names (P28-OFFICE — the sheet prefix used
    # to be stripped and the wrong sheet read). A source sheet
    # that cannot be found yields no choices, so the rule never
    # blocks on a guess.
    sheet_name, rng = _parse_list_source(rule["values"][0])
    if rng is None:
        return []
    wb, sheet_idx = _workbook_context(sheet, workbook)
    source_idx = sheet_idx
    if sheet_name and sheet_name.lower() != str(
            sheet.get("name") or "").lower():
        source_idx = next(
            (i for i, candidate in enumerate(wb["sheets"])
             if str(candidate.get("name") or "").lower()
             == sheet_name.lower()), None)
        if source_idx is None:
            return []
    source = wb["sheets"][source_idx]
    r1, c1, r2, c2 = _range_bounds(rng)
    # P25-PERF: walk the filled cells (<= MAX_CELLS_PER_SHEET after
    # normalising), not the named rectangle — an empty 5,000x200
    # source range scanned 1,000,000 cells (0.60 s) per check.
    # Row-major order and the cap are unchanged. Formula cells
    # contribute their result, as Excel's dropdown shows it.
    evaluator = _Evaluator(wb)
    found = []
    for ref in source["cells"]:
        try:
            row, col = parse_ref(ref)
        except SpreadsheetError:
            continue
        if not (r1 <= row <= r2 and c1 <= col <= c2):
            continue
        try:
            value = evaluator.cell_value(source_idx, ref)
        except _CellError:
            continue
        text = _to_text(value)
        if text:
            found.append((row, col, text))
    found.sort(key=lambda item: item[:2])
    return [text for _row, _col, text in found[:MAX_RULE_VALUES]]


def _shift_rule_formula(formula: str, rule: dict,
                        row: int, col: int) -> str:
    """A rule formula is written for its range's top-left cell;
    relative references move with the cell being checked, exactly
    as Excel/LibreOffice read them."""
    r1, c1, _r2, _c2 = _range_bounds(rule["range"])
    text = formula if formula.startswith("=") else f"={formula}"
    return rewrite_formula(text, lambda ref: _shift_ref(
        ref, row - r1, col - c1, None, None, relative_only=True))


def _validation_bound(kind: str, text: str, rule: dict, row: int,  # noqa: PLR0911,PLR0912,PLR0913,PLR0917 — one return per bound shape
                      col: int, wb: dict, sheet_idx: int):
    """One checking-rule bound as a comparable value, or None when
    it cannot be read (P28-OFFICE). A literal bound reads as
    itself; anything else is an expression (``$B$1``, ``TODAY()``)
    written for the range's first cell, evaluated live — the same
    convention formula rules use. An unreadable bound never
    blocks typing."""
    if kind in ("whole", "decimal", "text_length"):
        number = _agg_number(text)
        if number is not None:
            return number
    elif kind == "date":
        when = _date_of(text)
        if when is not None:
            return when
    elif kind == "time":
        minutes = _time_minutes(text)
        if minutes is not None:
            return minutes
    try:
        result = _Evaluator(wb).node_at(_parse_formula(
            _shift_rule_formula(text, rule, row, col)),
            sheet_idx, row, col)
    except (_CellError, RecursionError):
        return None
    if kind in ("whole", "decimal", "text_length"):
        return _agg_number(result)
    if kind == "date":
        if isinstance(result, datetime):
            return result.date()
        if isinstance(result, date):
            return result
        if isinstance(result, str):
            return _date_of(result)
        number = _agg_number(result)
        if number is not None and number > 20_000:
            return date(1899, 12, 30) + timedelta(days=int(number))
        return None
    # time: a day fraction (TIME()), a clock text, or a date-time.
    if isinstance(result, datetime):
        return (result.hour * 60 + result.minute
                + result.second / 60)
    if isinstance(result, str):
        return _time_minutes(result)
    number = _agg_number(result)
    if number is not None and 0 <= number < 1:
        return number * 24 * 60
    return None


def _validation_problem(sheet: dict, ref: str, raw: str,  # noqa: PLR0911,PLR0912,PLR0915 — one branch per rule kind
                        workbook: dict | None) -> str | None:
    text = str(raw or "").strip()
    if text.startswith("="):
        return None
    row, col = parse_ref(ref)
    rule = _rule_at(sheet, row, col)
    if rule is None:
        return None
    if not text:
        if rule.get("allow_blank") is False:
            return (f"{make_ref(row, col)} cannot be left empty "
                    f"— it must be "
                    f"{validation_description(rule)}.")
        return None
    values = rule["values"]
    operator = rule.get("operator") or "equal"
    wb, sheet_idx = _workbook_context(sheet, workbook)
    ok: bool | None = None
    if rule["kind"] == "list":
        options = _list_options(sheet, rule, workbook)
        ok = any(text.casefold() == option.casefold()
                 for option in options) if options else None
    elif rule["kind"] == "custom" and values:
        probe = copy.deepcopy(sheet)
        probe["cells"][make_ref(row, col)] = {"v": text}
        sheets = list(wb["sheets"])
        sheets[sheet_idx] = probe
        probe_wb = {**wb, "sheets": sheets}
        try:
            result = _Evaluator(probe_wb).node_at(_parse_formula(
                _shift_rule_formula(values[0], rule, row, col)),
                sheet_idx, row, col)
            ok = _to_bool(result)
        except _CellError:
            ok = None  # a rule Sangam cannot read never blocks typing
    else:
        kind = rule["kind"]
        if kind in ("whole", "decimal"):
            left = _agg_number(text)
            if left is not None and kind == "whole" \
                    and float(left) != int(left):
                left = None
        elif kind == "date":
            left = _date_of(text)
        elif kind == "time":
            left = _time_minutes(text)
        else:  # text_length
            left = len(text)
        if left is None:
            ok = False  # wrong type of value, whatever the bounds
        elif not values:
            ok = True
        else:
            wanted = 2 if operator in ("between",
                                       "not_between") else 1
            bounds = [_validation_bound(
                kind, value, rule, row, col, wb, sheet_idx)
                for value in values[:wanted]]
            if len(bounds) < wanted or any(
                    bound is None for bound in bounds):
                ok = None  # unreadable bound never blocks
            else:
                ok = _compare(operator, left, bounds[0],
                              bounds[1] if wanted > 1 else None)
    if ok is not False:
        return None
    message = f"{make_ref(row, col)} must be " \
              f"{validation_description(rule)}."
    if rule.get("error") and rule["error"] not in message:
        message += f" {rule['error']}"
    return message


def validation_check(sheet: dict, ref: str, raw: str,
                     workbook: dict | None = None) -> str | None:
    """None when the typed value satisfies the cell's rule, else a
    plain-language message and the value is not saved. Blank
    passes unless the rule says the cell cannot be left empty
    (allow_blank=false, P27-OFFICE); a formula is checked by its
    result marker in the grid, not blocked while typing. A
    warn-but-allow rule (error_style, P28-OFFICE) never blocks —
    see validation_warning. ``workbook`` lets choice lists and
    expression bounds read other sheets."""
    row, col = parse_ref(ref)
    rule = _rule_at(sheet, row, col)
    if rule is not None and rule.get("error_style") in (
            "warning", "information"):
        return None
    return _validation_problem(sheet, ref, raw, workbook)


def validation_warning(sheet: dict, ref: str, raw: str,
                       workbook: dict | None = None) -> str | None:
    """The warning for a value that breaks a warn-but-allow rule
    (P28-OFFICE): the value is saved, and this message is shown.
    None for stop rules (validation_check covers those) and for
    values that satisfy the rule."""
    row, col = parse_ref(ref)
    rule = _rule_at(sheet, row, col)
    if rule is None or rule.get("error_style") not in (
            "warning", "information"):
        return None
    return _validation_problem(sheet, ref, raw, workbook)


def _duplicate_counts(values: dict, rule: dict) -> dict[str, int]:
    """Casefolded text -> count over a duplicate/unique rule's range.

    P25-PERF: counted once per rule. The old per-cell rescan made a
    50x50 rule 6.33 s CPU (quadratic in range cells); the count is
    the same number the rescan computed for every cell.
    """
    r1, c1, r2, c2 = _range_bounds(rule["range"])
    counts: dict[str, int] = {}
    for row in range(r1, r2 + 1):
        for col in range(c1, c2 + 1):
            value = values.get(make_ref(row, col))
            if value not in (None, ""):
                key = _to_text(value).casefold()
                counts[key] = counts.get(key, 0) + 1
    return counts


def _conditional_match(sheet: dict, values: dict, rule: dict,  # noqa: PLR0913,PLR0917,PLR0912,PLR0911 — the match's full identity, one branch per kind
                       row: int, col: int, evaluator,
                       counts: dict | None = None,
                       sheet_idx: int = 0) -> bool:
    ref = make_ref(row, col)
    value = values.get(ref)
    kind = rule["kind"]
    if kind in ("duplicate", "unique"):
        if value is None or value == "":
            return False
        if counts is None:
            counts = _duplicate_counts(values, rule)
        seen = counts.get(_to_text(value).casefold(), 0)
        return seen > 1 if kind == "duplicate" else seen == 1
    if kind == "text":
        text = _to_text(value).casefold()
        needle = (rule["values"][0] if rule["values"] else "").casefold()
        operator = rule.get("operator") or "contains"
        return {"contains": needle in text,
                "not_contains": needle not in text,
                "begins_with": text.startswith(needle),
                "ends_with": text.endswith(needle)}.get(operator, False)
    if kind == "formula":
        if not rule["values"]:
            return False
        try:
            result = evaluator.node_at(_parse_formula(
                _shift_rule_formula(rule["values"][0], rule,
                                    row, col)), sheet_idx, row, col)
            return _to_bool(result)
        except _CellError:
            return False
    # cell_is: bounds are literals, quoted text, or expressions
    # (a cell reference bound moves with the checked cell).
    if value is None or value == "":
        return False
    bounds = []
    for bound in rule["values"][:2]:
        text = bound.strip()
        if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
            bounds.append(text[1:-1].replace('""', '"'))
        elif _agg_number(text) is not None:
            bounds.append(_agg_number(text))
        elif _date_of(text) is not None:
            bounds.append(_date_of(text))
        else:
            try:
                bounds.append(evaluator.node_at(_parse_formula(
                    _shift_rule_formula(text, rule, row, col)),
                    sheet_idx, row, col))
            except _CellError:
                return False
    if not bounds:
        return False
    left = value
    if all(isinstance(b, (int, float)) and not isinstance(b, bool)
           for b in bounds):
        left = _agg_number(value)
        if left is None:
            return False
    elif all(isinstance(b, date) for b in bounds):
        left = value.date() if isinstance(value, datetime) \
            else value if isinstance(value, date) else _date_of(value)
        if left is None:
            return False
    else:
        left = _to_text(value).casefold()
        bounds = [_to_text(b).casefold() for b in bounds]
    return _compare(rule.get("operator") or "equal", left, bounds[0],
                    bounds[1] if len(bounds) > 1 else None)


def _range_numbers(values: dict, rule: dict) -> list[tuple[str, float]]:
    """(ref, number) for every numeric cell in a rule's range."""
    r1, c1, r2, c2 = _range_bounds(rule["range"])
    found = []
    for row in range(r1, r2 + 1):
        for col in range(c1, c2 + 1):
            ref = make_ref(row, col)
            number = _agg_number(values.get(ref))
            if number is not None and math.isfinite(number):
                found.append((ref, float(number)))
    return found


def _percentile(sorted_numbers: list[float], percent: float) -> float:
    """Excel PERCENTILE.INC: linear interpolation between ranks."""
    if not sorted_numbers:
        return 0.0
    rank = max(0.0, min(100.0, percent)) / 100 * (len(sorted_numbers) - 1)
    low = int(rank)
    high = min(low + 1, len(sorted_numbers) - 1)
    return sorted_numbers[low] + (sorted_numbers[high]
                                  - sorted_numbers[low]) * (rank - low)


def _cfvo_value(bound: dict, numbers: list[float], rule: dict,  # noqa: PLR0911 — one return per bound type
                evaluator, sheet_idx: int = 0) -> float | None:
    """A rule bound resolved against the range's numbers."""
    if not numbers:
        return None
    kind = bound["type"]
    if kind == "min":
        return min(numbers)
    if kind == "max":
        return max(numbers)
    if kind == "num":
        return _agg_number(bound.get("value"))
    if kind == "percent":
        percent = _agg_number(bound.get("value"))
        if percent is None:
            return None
        return min(numbers) + percent / 100 * (max(numbers)
                                               - min(numbers))
    if kind == "percentile":
        percent = _agg_number(bound.get("value"))
        return None if percent is None else _percentile(
            sorted(numbers), percent)
    # formula: written relative to the range's top-left cell.
    try:
        top_row, top_col = _range_bounds(rule["range"])[:2]
        result = evaluator.node_at(_parse_formula(
            _shift_rule_formula(bound.get("value") or "", rule,
                                top_row, top_col)),
            sheet_idx, top_row, top_col)
    except _CellError:
        return None
    return _agg_number(result)


def _blend(colour_a: str, colour_b: str, fraction: float) -> str:
    fraction = max(0.0, min(1.0, fraction))
    channels = []
    for i in (1, 3, 5):
        a, b = int(colour_a[i:i + 2], 16), int(colour_b[i:i + 2], 16)
        channels.append(round(a + (b - a) * fraction))
    return "#" + "".join(f"{c:02x}" for c in channels)


def _graded_styles(rule: dict, values: dict,  # noqa: PLR0912,PLR0915 — one branch per rule kind
                   evaluator, sheet_idx: int = 0) -> dict[str, dict]:
    """ref -> style for the P25 kinds (colour scale, data bar,
    icon set, top-10, average), evaluated over the whole range."""
    pairs = _range_numbers(values, rule)
    if not pairs:
        return {}
    numbers = [number for _ref, number in pairs]
    kind = rule["kind"]
    out: dict[str, dict] = {}
    if kind == "colour_scale":
        stops = [(_cfvo_value(stop, numbers, rule, evaluator, sheet_idx),
                  stop["colour"]) for stop in rule["stops"]]
        if any(at is None for at, _c in stops):
            return {}
        for ref, number in pairs:
            if number <= stops[0][0]:
                colour = stops[0][1]
            elif number >= stops[-1][0]:
                colour = stops[-1][1]
            else:
                colour = stops[-1][1]
                for (at_a, colour_a), (at_b, colour_b) in zip(
                        stops, stops[1:], strict=False):
                    if at_a <= number <= at_b:
                        colour = _blend(
                            colour_a, colour_b,
                            0.0 if at_b == at_a
                            else (number - at_a) / (at_b - at_a))
                        break
            out[ref] = {"fill": colour}
    elif kind == "data_bar":
        low = _cfvo_value(rule["min"], numbers, rule, evaluator,
                          sheet_idx)
        high = _cfvo_value(rule["max"], numbers, rule, evaluator,
                           sheet_idx)
        if low is None or high is None or high == low:
            return {}
        # Axis (P29-OFFICE): "middle" always grows bars either
        # way from a middle line; "automatic" does so only when
        # the span crosses zero; no axis named grows from the
        # left, as Excel and LibreOffice draw it.
        middle = rule.get("axis_position") == "middle" or (
            rule.get("axis_position") == "automatic"
            and low < 0 < high)
        for ref, number in pairs:
            if middle:
                if number >= 0:
                    fraction = max(0.0, min(
                        1.0, number / high)) if high > 0 else 1.0
                else:
                    fraction = max(-1.0, min(
                        0.0, number / abs(low))) if low < 0 \
                        else -1.0
            else:
                fraction = max(0.0, min(
                    1.0, (number - low) / (high - low)))
            colour = rule.get("negative_colour") \
                if number < 0 and rule.get("negative_colour") \
                else rule["colour"]
            bar = {"fraction": fraction, "colour": colour}
            if middle:
                bar["axis"] = "middle"
                if rule.get("axis_colour"):
                    bar["axis_colour"] = rule["axis_colour"]
            if rule.get("gradient"):
                bar["gradient"] = True
            for key in ("min_length", "max_length"):
                if rule.get(key) is not None:
                    bar[key] = rule[key]
            if rule.get("show_value") is False:
                bar["show_value"] = False
            out[ref] = {"bar": bar}
    elif kind == "icon_set":
        thresholds = [_cfvo_value(t, numbers, rule, evaluator,
                                  sheet_idx)
                      for t in rule["thresholds"]]
        if any(at is None for at in thresholds):
            return {}
        count = len(thresholds)
        for ref, number in pairs:
            index = 0
            for at, bound in zip(thresholds[1:],
                                 rule["thresholds"][1:],
                                 strict=False):
                if number > at or (bound.get("gte") is not False
                                   and number == at):
                    index += 1
            if rule.get("reverse"):
                index = count - 1 - index
            out[ref] = {"icon": {
                "set": rule["icon_set"], "index": index,
                "count": count,
                "show_value": rule.get("show_value") is not False}}
    elif kind == "top10":
        ordered = sorted(numbers, reverse=not rule.get("bottom"))
        if rule.get("percent"):
            wanted = max(1, int(rule["rank"] / 100 * len(ordered)))
        else:
            wanted = min(rule["rank"], len(ordered))
        cut = ordered[wanted - 1]
        for ref, number in pairs:
            if (number <= cut if rule.get("bottom")
                    else number >= cut):
                out[ref] = {key: rule[key] for key in
                            ("fill", "font", "bold", "italic")
                            if key in rule}
    elif kind == "average":
        mean = sum(numbers) / len(numbers)
        threshold = mean
        if rule.get("std_dev"):
            variance = sum((n - mean) ** 2 for n in numbers) \
                / len(numbers)
            offset = rule["std_dev"] * math.sqrt(variance)
            threshold = mean + offset if rule["above"] \
                else mean - offset
        for ref, number in pairs:
            if rule["above"]:
                hit = number > threshold or (
                    rule.get("equal") and number == threshold)
            else:
                hit = number < threshold or (
                    rule.get("equal") and number == threshold)
            if hit:
                out[ref] = {key: rule[key] for key in
                            ("fill", "font", "bold", "italic")
                            if key in rule}
    return out


def conditional_styles(sheet: dict, values: dict,
                       workbook: dict | None = None) -> dict[str, dict]:
    """ref -> {fill, font, bold, italic, bar, icon} for every cell
    a conditional rule lights up. First matching rule wins per
    property (Excel's priority order); a stop-if-true rule that
    matches a cell ends the checking there, so no lower rule
    applies to it (P28-OFFICE). Only cells inside rule ranges are
    considered; ``workbook`` lets expression bounds and formula
    thresholds read other sheets."""
    rules = sheet.get("conditional") or []
    if not rules:
        return {}
    wb, sheet_idx = _workbook_context(sheet, workbook)
    evaluator = _Evaluator(wb)
    styles: dict[str, dict] = {}
    stopped: set[str] = set()

    def merge(ref: str, style: dict) -> None:
        if ref in stopped:
            return
        target = styles.setdefault(ref, {})
        for key, value in style.items():
            if key not in target:
                target[key] = value

    for rule in rules:
        r1, c1, r2, c2 = _range_bounds(rule["range"])
        if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS:
            continue  # a whole-column rule must not hang the grid
        matched: list[str] = []
        if rule["kind"] in ("colour_scale", "data_bar", "icon_set",
                            "top10", "average"):
            for ref, style in _graded_styles(
                    rule, values, evaluator, sheet_idx).items():
                if ref not in stopped:
                    matched.append(ref)
                merge(ref, style)
        else:
            counts = (_duplicate_counts(values, rule)
                      if rule["kind"] in ("duplicate", "unique")
                      else None)
            for row in range(r1, r2 + 1):
                for col in range(c1, c2 + 1):
                    ref = make_ref(row, col)
                    if ref in stopped:
                        continue
                    if not _conditional_match(
                            sheet, values, rule, row, col,
                            evaluator, counts, sheet_idx):
                        continue
                    matched.append(ref)
                    merge(ref, {key: rule[key] for key in
                                ("fill", "font", "bold", "italic")
                                if key in rule})
        if rule.get("stop_if_true"):
            stopped.update(matched)
    return {ref: style for ref, style in styles.items() if style}


def conditional_style(sheet: dict, values: dict, ref: str,
                      workbook: dict | None = None) -> dict:
    return conditional_styles(sheet, values, workbook).get(ref, {})


# ------------------------------------------- P26/P27-OFFICE authoring
# Every highlight kind can be authored (P27 closed formula and
# icon-set): a formula is written for the range's first cell and
# moves with each checked cell, exactly as Excel reads it, and the
# form says so; icon thresholds are plain percent/number/
# percentile splits. An imported rule whose detail exceeds the
# form still cannot be edited — the grid says so instead of
# silently flattening it.
AUTHORABLE_CONDITIONAL_KINDS = ("cell_is", "text", "formula",
                                "duplicate", "unique", "top10",
                                "average", "colour_scale",
                                "data_bar", "icon_set")
# The icon sets Excel, LibreOffice and Sangam's writer all carry.
# The newer Excel sets (3Stars, 3Triangles, 5Boxes, P28-OFFICE)
# travel in XLSX as Excel's x14 extension — the spelling
# LibreOffice writes — and in ODS as calcext, like the rest.
ICON_SETS = ("3TrafficLights1", "3TrafficLights2", "3Arrows",
             "3ArrowsGray", "3Flags", "3Signs", "3Symbols",
             "3Symbols2", "4TrafficLights", "4Arrows",
             "4ArrowsGray", "4Rating", "4RedToBlack", "5Arrows",
             "5ArrowsGray", "5Quarters", "5Rating",
             "3Stars", "3Triangles", "5Boxes")
# Icon sets Excel carries only in the x14 extension.
X14_ICON_SETS = ("3Stars", "3Triangles", "5Boxes")
# Functions Sangam's formula engine knows. An authored rule using
# anything else would never light up, so the builder refuses it
# by name instead of saving a dead rule.
KNOWN_FUNCTIONS = frozenset({
    "IF", "IFERROR", "ISERROR", "ROW", "COLUMN", "SUM", "AVERAGE",
    "MIN", "MAX", "COUNT", "COUNTA", "AND", "OR", "CONCAT", "NOT",
    "ROUND", "ABS", "SQRT", "POWER", "MOD", "INT", "LEN", "UPPER",
    "LOWER", "TRIM", "LEFT", "RIGHT", "MID", "DATE", "YEAR",
    "MONTH", "DAY", "TODAY", "NOW", "TIME", "ISBLANK",
    "ISNUMBER", "ISTEXT", "SEARCH", "FIND",
    # P30-OFFICE daily-driver families.
    "IFNA", "ISNA", "COUNTIF", "COUNTIFS", "SUMIF", "SUMIFS",
    "AVERAGEIF", "AVERAGEIFS", "MAXIFS", "MINIFS", "VLOOKUP",
    "HLOOKUP", "INDEX", "MATCH", "XLOOKUP", "MEDIAN", "LARGE",
    "SMALL", "COUNTBLANK", "SUMPRODUCT", "TEXTJOIN",
    "SUBSTITUTE", "REPT", "EXACT", "PROPER", "VALUE", "EDATE",
    "EOMONTH", "WEEKDAY", "DATEVALUE",
    # P31-OFFICE: logic, reference, TEXT, financial, arrays.
    "IFS", "SWITCH", "CHOOSE", "NA", "OFFSET", "INDIRECT",
    "ADDRESS", "ROWS", "COLUMNS", "ISREF", "TEXT", "PMT", "PV",
    # P51B102-F: legacy implicit intersection, _xlfn.SINGLE.
    "SINGLE",
    "FV", "NPER", "RATE", "IPMT", "PPMT", "NPV", "IRR", "XNPV",
    "XIRR", "SLN", "SYD", "DDB", "SORT", "SORTBY", "UNIQUE",
    "FILTER", "SEQUENCE", "TRANSPOSE", "TAKE", "DROP", "HSTACK",
    "VSTACK", "TOCOL", "TOROW",
    # P32-OFFICE: LET (defined names resolve against the workbook).
    "LET",
    # P33-OFFICE: LAMBDA evaluates (called at once, LET-bound,
    # or a defined name called by name); ISOMITTED reads an
    # optional parameter.
    "LAMBDA", "ISOMITTED",
    # P34-OFFICE: the LAMBDA helper family evaluates too.
    "MAP", "REDUCE", "SCAN", "BYROW", "BYCOL", "MAKEARRAY",
    # P36-OFFICE: the everyday family an ordinary sheet
    # uses daily (rounding variants, spread statistics,
    # trig/log, workday dates, XMATCH/LOOKUP, text and
    # array shapers) — see _everyday_call.
    "PRODUCT", "SUMSQ", "ROUNDUP", "ROUNDDOWN", "TRUNC",
    "SIGN", "CEILING", "FLOOR", "MROUND", "QUOTIENT",
    "EVEN", "ODD", "EXP", "LN", "LOG", "LOG10", "PI",
    "SIN", "COS", "TAN", "ASIN", "ACOS", "ATAN", "ATAN2",
    "DEGREES", "RADIANS", "GCD", "LCM", "FACT", "COMBIN",
    "PERMUT", "STDEV", "STDEVP", "VAR", "VARP",
    "PERCENTILE", "QUARTILE", "RANK", "MODE", "GEOMEAN",
    "HARMEAN", "XOR", "ISEVEN", "ISODD", "ISLOGICAL",
    "ISNONTEXT", "TYPE", "N", "T", "CHAR", "CODE",
    "CLEAN", "HOUR", "MINUTE", "SECOND", "TIMEVALUE",
    "DATEDIF", "DAYS", "NETWORKDAYS", "WORKDAY",
    "WEEKNUM", "ISOWEEKNUM", "XMATCH", "LOOKUP",
    "TEXTBEFORE", "TEXTAFTER", "CHOOSECOLS",
    "CHOOSEROWS", "WRAPROWS", "WRAPCOLS",
    # P37-OFFICE: the dotted modern spellings, YEARFRAC,
    # TEXTSPLIT, the REGEX* family and volatile RAND —
    # see _everyday_call.
    "STDEV.S", "STDEV.P", "VAR.S", "VAR.P", "MODE.SNGL",
    "MODE.MULT", "RANK.EQ", "RANK.AVG", "PERCENTILE.INC",
    "PERCENTILE.EXC", "QUARTILE.INC", "QUARTILE.EXC",
    "CEILING.MATH", "FLOOR.MATH", "CEILING.PRECISE",
    "FLOOR.PRECISE", "ISO.CEILING", "NETWORKDAYS.INTL",
    "WORKDAY.INTL", "YEARFRAC", "TEXTSPLIT", "REGEXTEST",
    "REGEXEXTRACT", "REGEXREPLACE", "RAND", "RANDBETWEEN",
    # P38-OFFICE: the A-variants, MIRR/EFFECT/NOMINAL and
    # DAYS360 — all old enough to ride bare in XLSX/ODS.
    "AVERAGEA", "MAXA", "MINA", "STDEVA", "STDEVPA",
    "VARA", "VARPA", "MIRR", "EFFECT", "NOMINAL",
    "DAYS360",
    # P39-OFFICE: the classic financial/statistical tail
    # recorded in P38 — shape statistics and the
    # discount-security / depreciation family.
    "SKEW", "SKEW.P", "KURT", "AVEDEV", "DEVSQ",
    "TRIMMEAN", "PERCENTRANK", "PERCENTRANK.INC",
    "PERCENTRANK.EXC", "DOLLARDE", "DOLLARFR",
    "FVSCHEDULE", "CUMIPMT", "CUMPRINC", "ISPMT",
    "PDURATION", "RRI", "DB", "VDB", "DISC", "INTRATE",
    "RECEIVED", "TBILLEQ", "TBILLPRICE", "TBILLYIELD",
    # P40-OFFICE: regression, hyperbolic/reciprocal trig
    # and the math/text tail recorded in P39.
    "SLOPE", "INTERCEPT", "CORREL", "RSQ", "STEYX",
    "FORECAST", "FORECAST.LINEAR", "TREND", "GROWTH",
    "LINEST", "LOGEST", "COVAR", "COVARIANCE.P",
    "COVARIANCE.S", "STANDARDIZE", "FISHER", "FISHERINV",
    "SINH", "COSH", "TANH", "ASINH", "ACOSH", "ATANH",
    "SEC", "CSC", "COT", "SECH", "CSCH", "COTH", "ACOT",
    "ACOTH", "SQRTPI", "FACTDOUBLE", "MULTINOMIAL",
    "SERIESSUM", "COMBINA", "PERMUTATIONA", "ROMAN",
    "ARABIC", "BASE", "DECIMAL", "BITAND", "BITOR",
    "BITXOR", "BITLSHIFT", "BITRSHIFT", "UNICHAR",
    "UNICODE",    # P41-OFFICE: the distribution family recorded in
    # P40 (modern and legacy spellings), the test
    # family, ERF/ERFC and DOLLAR/FIXED.
    "NORM.DIST", "NORM.S.DIST", "NORM.INV", "NORM.S.INV",
    "LOGNORM.DIST", "LOGNORM.INV", "T.DIST", "T.DIST.RT",
    "T.DIST.2T", "T.INV", "T.INV.2T", "CHISQ.DIST",
    "CHISQ.DIST.RT", "CHISQ.INV", "CHISQ.INV.RT", "F.DIST",
    "F.DIST.RT", "F.INV", "F.INV.RT", "BINOM.DIST",
    "BINOM.DIST.RANGE", "BINOM.INV", "POISSON.DIST",
    "EXPON.DIST", "GAMMA.DIST", "GAMMA.INV",
    "GAMMALN.PRECISE", "GAMMA", "BETA.DIST", "BETA.INV",
    "WEIBULL.DIST", "HYPGEOM.DIST", "NEGBINOM.DIST",
    "CONFIDENCE.NORM", "CONFIDENCE.T", "Z.TEST", "T.TEST",
    "CHISQ.TEST", "F.TEST", "NORMDIST", "NORMSDIST",
    "NORMINV", "NORMSINV", "LOGNORMDIST", "LOGINV",
    "TDIST", "TINV", "CHIDIST", "CHIINV", "FDIST", "FINV",
    "BINOMDIST", "CRITBINOM", "POISSON", "EXPONDIST",
    "GAMMADIST", "GAMMAINV", "GAMMALN", "BETADIST",
    "BETAINV", "WEIBULL", "HYPGEOMDIST", "NEGBINOMDIST",
    "CONFIDENCE", "ZTEST", "TTEST", "CHITEST", "FTEST",
    "PROB", "ERF", "ERFC", "ERF.PRECISE", "ERFC.PRECISE",
    "DOLLAR", "FIXED",
    # P42-OFFICE: the bond-coupon family recorded in
    # P41 — coupon schedule, price/yield/duration,
    # accrued interest, odd first/last periods and the
    # discount/maturity securities. All pre-2007
    # spellings, bare in XLSX and ODS (verified).
    "ACCRINT", "ACCRINTM", "COUPDAYBS", "COUPDAYS",
    "COUPDAYSNC", "COUPNCD", "COUPNUM", "COUPPCD",
    "DURATION", "MDURATION", "ODDFPRICE", "ODDFYIELD",
    "ODDLPRICE", "ODDLYIELD", "PRICE", "PRICEDISC",
    "PRICEMAT", "YIELD", "YIELDDISC", "YIELDMAT",
    # P43-OFFICE: SUBTOTAL/AGGREGATE, the French
    # depreciation pair recorded in P42, and
    # ISERR/ERROR.TYPE. AGGREGATE is Excel 2010, so
    # it rides _xlfn. in XLSX and COM.MICROSOFT. in
    # ODS (verified); the rest are pre-2007 and
    # ride bare in both.
    "SUBTOTAL", "AGGREGATE", "AMORDEGRC",
    "AMORLINC", "ISERR", "ERROR.TYPE",
    # P44-OFFICE: the database family and the matrix
    # family recorded in P43. MUNIT is Excel 2013, so
    # it rides _xlfn. in XLSX (bare reads #NAME? in
    # LibreOffice, verified) and bare in ODS
    # (verified); the rest are pre-2007 and ride
    # bare in both.
    "DAVERAGE", "DCOUNT", "DCOUNTA", "DGET", "DMAX",
    "DMIN", "DPRODUCT", "DSTDEV", "DSTDEVP", "DSUM",
    "DVAR", "DVARP", "MMULT", "MINVERSE", "MDETERM",
    "MUNIT",
    # P45-OFFICE: the engineering conversions
    # recorded in P44 — base conversions, CONVERT,
    # COMPLEX and the IM* family, IMDIV included.
    # IMQUOTIENT/IMCOTH are not Excel/LibreOffice
    # functions (#NAME? there, verified) and
    # calculate in Sangam only; the rest are
    # pre-2007 and ride bare in XLSX and ODS
    # (verified).
    "BIN2DEC", "BIN2HEX", "BIN2OCT", "DEC2BIN",
    "DEC2HEX", "DEC2OCT", "HEX2BIN", "HEX2DEC",
    "HEX2OCT", "OCT2BIN", "OCT2DEC", "OCT2HEX",
    "CONVERT", "COMPLEX", "IMABS", "IMAGINARY",
    "IMREAL", "IMARGUMENT", "IMCONJUGATE", "IMEXP",
    "IMLN", "IMLOG10", "IMLOG2", "IMPOWER",
    "IMPRODUCT", "IMDIV", "IMQUOTIENT", "IMSUB",
    "IMSUM", "IMSIN", "IMCOS", "IMTAN", "IMSINH",
    "IMCOSH", "IMSEC", "IMCSC", "IMCOT", "IMSECH",
    "IMCSCH", "IMCOTH", "IMSQRT",
    # P46-OFFICE: the recorded tail. SUMX* ride bare
    # in XLSX and ODS (verified); NUMBERVALUE rides
    # _xlfn. in XLSX and bare in ODS (verified);
    # RANDARRAY (_xlfn._xlws.) and ARRAYTOTEXT/
    # VALUETOTEXT (_xlfn.) are preserved under those
    # spellings in ODS, where LibreOffice 24.2 reads
    # them #NAME? (verified) and the export note
    # names them.
    "SUMX2MY2", "SUMX2PY2", "SUMXMY2", "RANDARRAY",
    "ARRAYTOTEXT", "VALUETOTEXT", "NUMBERVALUE",
    # P47-OFFICE: the next recorded family. BESSEL*/
    # DELTA/GESTEP/FREQUENCY/REPLACE are pre-2007 and
    # ride bare in XLSX and ODS (verified);
    # ENCODEURL rides _xlfn. in XLSX and
    # COM.MICROSOFT. in ODS (LibreOffice calculates
    # both, verified); EXPAND rides _xlfn._xlws.,
    # preserved in ODS where LibreOffice 24.2 reads
    # it #NAME? (verified) and the export note
    # names it.
    "BESSELI", "BESSELJ", "BESSELK", "BESSELY",
    "DELTA", "GESTEP", "FREQUENCY", "REPLACE",
    "EXPAND", "ENCODEURL",
    # P48-OFFICE: the reference-inspection family.
    # HYPERLINK/AREAS are pre-2007 and ride bare in
    # XLSX and ODS (verified); ISFORMULA/FORMULATEXT/
    # SHEET/SHEETS are Excel 2013 — _xlfn. in XLSX
    # (bare reads #NAME? in LibreOffice, verified),
    # bare in ODS except FORMULATEXT, whose native
    # ODS spelling is FORMULA (verified both ways).
    # CELL (P51B89-F) is pre-2007 and rides bare;
    # INFO stays #NAME? (no faked platform identity).
    "HYPERLINK", "ISFORMULA", "FORMULATEXT",
    "SHEET", "SHEETS", "AREAS", "CELL",
    # P49-OFFICE: the DBCS/width text family. The
    # byte nine and ASC/JIS are pre-2007 and ride
    # bare in XLSX and ODS (verified); BAHTTEXT
    # rides _xlfn. in XLSX and COM.MICROSOFT. in
    # ODS (bare reads #NAME? in LibreOffice,
    # verified); PHONETIC rides bare and is
    # preserved in ODS, where LibreOffice reads it
    # #NAME? (verified) and the export note names
    # it. INFO stays #NAME? (P48 record).
    "LEFTB", "RIGHTB", "MIDB", "LENB", "FINDB",
    "SEARCHB", "REPLACEB", "ASC", "JIS", "DBCS",
    "PHONETIC",
    "BAHTTEXT",
    # P50-OFFICE: the modern aggregation family. All
    # four ride _xlfn. in XLSX and ODS (LibreOffice
    # 24.2 preserves the spelling, reads #NAME? —
    # verified, eta _xlfn.SUM included); semantics
    # follow Microsoft's documented behaviour.
    # INFO stays #NAME? (P48 record).
    "GROUPBY", "PIVOTBY", "PERCENTOF", "TRIMRANGE",
    # P51-OFFICE: the recorded pure-local tail closes.
    # CONCATENATE/PEARSON/EUROCONVERT ride bare in XLSX
    # and ODS and calculate in LibreOffice; GAUSS/PHI
    # ride _xlfn. in XLSX and bare in ODS, calculating
    # in both; the ETS four ride _xlfn. in XLSX and
    # COM.MICROSOFT. in ODS, calculating in both;
    # NUMBERSTRING rides _xlfn. in both, preserved in
    # ODS where LibreOffice reads it #NAME? (verified)
    # and the export note names it. INFO stays
    # #NAME? (P48 record).
    "CONCATENATE", "PEARSON", "GAUSS", "PHI",
    "EUROCONVERT", "NUMBERSTRING", "FORECAST.ETS",
    "FORECAST.ETS.CONFINT", "FORECAST.ETS.SEASONALITY",
    "FORECAST.ETS.STAT",
})



# P36-OFFICE: dispatch set for _everyday_call (kept beside
# KNOWN_FUNCTIONS so the two lists are reviewed together).
_EVERYDAY_FUNCTIONS = frozenset({
    "PRODUCT", "SUMSQ", "ROUNDUP", "ROUNDDOWN", "TRUNC",
    "SIGN", "CEILING", "FLOOR", "MROUND", "QUOTIENT",
    "EVEN", "ODD", "EXP", "LN", "LOG", "LOG10", "PI",
    "SIN", "COS", "TAN", "ASIN", "ACOS", "ATAN", "ATAN2",
    "DEGREES", "RADIANS", "GCD", "LCM", "FACT", "COMBIN",
    "PERMUT", "STDEV", "STDEVP", "VAR", "VARP",
    "PERCENTILE", "QUARTILE", "RANK", "MODE", "GEOMEAN",
    "HARMEAN", "XOR", "ISEVEN", "ISODD", "ISLOGICAL",
    "ISNONTEXT", "TYPE", "N", "T", "CHAR", "CODE",
    "CLEAN", "HOUR", "MINUTE", "SECOND", "TIMEVALUE",
    "DATEDIF", "DAYS", "NETWORKDAYS", "WORKDAY",
    "WEEKNUM", "ISOWEEKNUM", "XMATCH", "LOOKUP",
    "TEXTBEFORE", "TEXTAFTER", "CHOOSECOLS",
    "CHOOSEROWS", "WRAPROWS", "WRAPCOLS",
    # P37-OFFICE: the dotted modern spellings, YEARFRAC,
    # TEXTSPLIT, the REGEX* family and volatile RAND —
    # see _everyday_call.
    "STDEV.S", "STDEV.P", "VAR.S", "VAR.P", "MODE.SNGL",
    "MODE.MULT", "RANK.EQ", "RANK.AVG", "PERCENTILE.INC",
    "PERCENTILE.EXC", "QUARTILE.INC", "QUARTILE.EXC",
    "CEILING.MATH", "FLOOR.MATH", "CEILING.PRECISE",
    "FLOOR.PRECISE", "ISO.CEILING", "NETWORKDAYS.INTL",
    "WORKDAY.INTL", "YEARFRAC", "TEXTSPLIT", "REGEXTEST",
    "REGEXEXTRACT", "REGEXREPLACE", "RAND", "RANDBETWEEN",
    # P38-OFFICE: STDEVA/STDEVPA/VARA/VARPA and DAYS360
    # dispatch in _everyday_call; AVERAGEA/MAXA/MINA
    # dispatch in call() and MIRR/EFFECT/NOMINAL in
    # _financial_call, and ride this set so an existing
    # defined name with their spelling is kept and wins
    # at call time, as with the P36/P37 families.
    "STDEVA", "STDEVPA", "VARA", "VARPA", "DAYS360",
    "AVERAGEA", "MAXA", "MINA", "MIRR", "EFFECT",
    "NOMINAL",
    # P39-OFFICE: the statistics dispatch in
    # _everyday_call; the financial tail dispatches in
    # _financial_call and rides this set so an existing
    # defined name with its spelling is kept and wins
    # at call time, as with the P36-P38 families.
    "SKEW", "SKEW.P", "KURT", "AVEDEV", "DEVSQ",
    "TRIMMEAN", "PERCENTRANK", "PERCENTRANK.INC",
    "PERCENTRANK.EXC", "DOLLARDE", "DOLLARFR",
    "FVSCHEDULE", "CUMIPMT", "CUMPRINC", "ISPMT",
    "PDURATION", "RRI", "DB", "VDB", "DISC", "INTRATE",
    "RECEIVED", "TBILLEQ", "TBILLPRICE", "TBILLYIELD",
    # P40-OFFICE: dispatch in _everyday_call via
    # _p40_call; rides this set so an existing defined
    # name with its spelling keeps winning, as before.
    "SLOPE", "INTERCEPT", "CORREL", "RSQ", "STEYX",
    "FORECAST", "FORECAST.LINEAR", "TREND", "GROWTH",
    "LINEST", "LOGEST", "COVAR", "COVARIANCE.P",
    "COVARIANCE.S", "STANDARDIZE", "FISHER", "FISHERINV",
    "SINH", "COSH", "TANH", "ASINH", "ACOSH", "ATANH",
    "SEC", "CSC", "COT", "SECH", "CSCH", "COTH", "ACOT",
    "ACOTH", "SQRTPI", "FACTDOUBLE", "MULTINOMIAL",
    "SERIESSUM", "COMBINA", "PERMUTATIONA", "ROMAN",
    "ARABIC", "BASE", "DECIMAL", "BITAND", "BITOR",
    "BITXOR", "BITLSHIFT", "BITRSHIFT", "UNICHAR",
    "UNICODE",    # P41-OFFICE: dispatch in _everyday_call via
    # _p41_call; rides this set so an existing defined
    # name with its spelling keeps winning, as before.
    "NORM.DIST", "NORM.S.DIST", "NORM.INV", "NORM.S.INV",
    "LOGNORM.DIST", "LOGNORM.INV", "T.DIST", "T.DIST.RT",
    "T.DIST.2T", "T.INV", "T.INV.2T", "CHISQ.DIST",
    "CHISQ.DIST.RT", "CHISQ.INV", "CHISQ.INV.RT", "F.DIST",
    "F.DIST.RT", "F.INV", "F.INV.RT", "BINOM.DIST",
    "BINOM.DIST.RANGE", "BINOM.INV", "POISSON.DIST",
    "EXPON.DIST", "GAMMA.DIST", "GAMMA.INV",
    "GAMMALN.PRECISE", "GAMMA", "BETA.DIST", "BETA.INV",
    "WEIBULL.DIST", "HYPGEOM.DIST", "NEGBINOM.DIST",
    "CONFIDENCE.NORM", "CONFIDENCE.T", "Z.TEST", "T.TEST",
    "CHISQ.TEST", "F.TEST", "NORMDIST", "NORMSDIST",
    "NORMINV", "NORMSINV", "LOGNORMDIST", "LOGINV",
    "TDIST", "TINV", "CHIDIST", "CHIINV", "FDIST", "FINV",
    "BINOMDIST", "CRITBINOM", "POISSON", "EXPONDIST",
    "GAMMADIST", "GAMMAINV", "GAMMALN", "BETADIST",
    "BETAINV", "WEIBULL", "HYPGEOMDIST", "NEGBINOMDIST",
    "CONFIDENCE", "ZTEST", "TTEST", "CHITEST", "FTEST",
    "PROB", "ERF", "ERFC", "ERF.PRECISE", "ERFC.PRECISE",
    "DOLLAR", "FIXED",
    # P42-OFFICE: the bond-coupon family recorded in
    # P41 — coupon schedule, price/yield/duration,
    # accrued interest, odd first/last periods and the
    # discount/maturity securities. All pre-2007
    # spellings, bare in XLSX and ODS (verified).
    "ACCRINT", "ACCRINTM", "COUPDAYBS", "COUPDAYS",
    "COUPDAYSNC", "COUPNCD", "COUPNUM", "COUPPCD",
    "DURATION", "MDURATION", "ODDFPRICE", "ODDFYIELD",
    "ODDLPRICE", "ODDLYIELD", "PRICE", "PRICEDISC",
    "PRICEMAT", "YIELD", "YIELDDISC", "YIELDMAT",
    # P43-OFFICE: SUBTOTAL/AGGREGATE, the French
    # depreciation pair recorded in P42, and
    # ISERR/ERROR.TYPE. AGGREGATE is Excel 2010, so
    # it rides _xlfn. in XLSX and COM.MICROSOFT. in
    # ODS (verified); the rest are pre-2007 and
    # ride bare in both.
    "SUBTOTAL", "AGGREGATE", "AMORDEGRC",
    "AMORLINC", "ISERR", "ERROR.TYPE",
    # P44-OFFICE: the database family and the matrix
    # family recorded in P43. MUNIT is Excel 2013, so
    # it rides _xlfn. in XLSX (bare reads #NAME? in
    # LibreOffice, verified) and bare in ODS
    # (verified); the rest are pre-2007 and ride
    # bare in both.
    "DAVERAGE", "DCOUNT", "DCOUNTA", "DGET", "DMAX",
    "DMIN", "DPRODUCT", "DSTDEV", "DSTDEVP", "DSUM",
    "DVAR", "DVARP", "MMULT", "MINVERSE", "MDETERM",
    "MUNIT",
    # P45-OFFICE: the engineering conversions
    # recorded in P44 — base conversions, CONVERT,
    # COMPLEX and the IM* family, IMDIV included.
    # IMQUOTIENT/IMCOTH are not Excel/LibreOffice
    # functions (#NAME? there, verified) and
    # calculate in Sangam only; the rest are
    # pre-2007 and ride bare in XLSX and ODS
    # (verified).
    "BIN2DEC", "BIN2HEX", "BIN2OCT", "DEC2BIN",
    "DEC2HEX", "DEC2OCT", "HEX2BIN", "HEX2DEC",
    "HEX2OCT", "OCT2BIN", "OCT2DEC", "OCT2HEX",
    "CONVERT", "COMPLEX", "IMABS", "IMAGINARY",
    "IMREAL", "IMARGUMENT", "IMCONJUGATE", "IMEXP",
    "IMLN", "IMLOG10", "IMLOG2", "IMPOWER",
    "IMPRODUCT", "IMDIV", "IMQUOTIENT", "IMSUB",
    "IMSUM", "IMSIN", "IMCOS", "IMTAN", "IMSINH",
    "IMCOSH", "IMSEC", "IMCSC", "IMCOT", "IMSECH",
    "IMCSCH", "IMCOTH", "IMSQRT",
    # P46-OFFICE: dispatch in _everyday_call via
    # _p46_call; rides this set so an existing
    # defined name with its spelling keeps winning,
    # as before.
    "SUMX2MY2", "SUMX2PY2", "SUMXMY2", "RANDARRAY",
    "ARRAYTOTEXT", "VALUETOTEXT", "NUMBERVALUE",
    # P47-OFFICE: dispatch in _everyday_call via
    # _p47_call; rides this set so an existing
    # defined name with its spelling keeps winning,
    # as before.
    "BESSELI", "BESSELJ", "BESSELK", "BESSELY",
    "DELTA", "GESTEP", "FREQUENCY", "REPLACE",
    "EXPAND", "ENCODEURL",
    # P48-OFFICE: dispatch in _everyday_call via
    # _p48_call; rides this set so an existing
    # defined name with its spelling keeps winning,
    # as before.
    "HYPERLINK", "ISFORMULA", "FORMULATEXT",
    "SHEET", "SHEETS", "AREAS", "CELL",
    # P49-OFFICE: dispatch in _everyday_call via
    # _p49_call; rides this set so an existing
    # defined name with its spelling keeps winning,
    # as before.
    "LEFTB", "RIGHTB", "MIDB", "LENB", "FINDB",
    "SEARCHB", "REPLACEB", "ASC", "JIS", "DBCS",
    "PHONETIC",
    "BAHTTEXT",
    # P50-OFFICE: dispatch in _everyday_call via
    # _p50_call; rides this set so an existing
    # defined name with its spelling keeps winning,
    # as before.
    "GROUPBY", "PIVOTBY", "PERCENTOF", "TRIMRANGE",
    # P51-OFFICE: dispatch in _everyday_call via
    # _p51_call; rides this set so an existing defined
    # name with its spelling keeps winning, as before.
    "CONCATENATE", "PEARSON", "GAUSS", "PHI",
    "EUROCONVERT", "NUMBERSTRING", "FORECAST.ETS",
    "FORECAST.ETS.CONFINT", "FORECAST.ETS.SEASONALITY",
    "FORECAST.ETS.STAT",
})

def _yearfrac(start: date, end: date, basis: int) -> float:
    """YEARFRAC (P37-OFFICE), Excel's five bases, verified
    against LibreOffice 24.2.7.2 values including the
    month-end and February edges. The order of the dates
    does not matter; the answer is never negative."""
    if end < start:
        start, end = end, start
    actual = (end - start).days
    if basis == 2:
        return actual / 360
    if basis == 3:
        return actual / 365
    if basis == 1:
        # Actual/actual, Excel's rule (not ISDA): within a
        # year, 366 when the span lies in a leap year or
        # crosses 29 February; longer spans divide by the
        # average length of the calendar years touched.
        def leap(year):
            return year % 4 == 0 and (
                year % 100 != 0 or year % 400 == 0)

        within_year = start.year == end.year or (
            end.year == start.year + 1
            and (start.month > end.month
                 or (start.month == end.month
                     and start.day >= end.day)))
        if within_year:
            feb29 = any(
                leap(year)
                and start <= date(year, 2, 29) <= end
                for year in (start.year, end.year))
            year_length = 366 if (
                start.year == end.year and leap(start.year)
            ) or feb29 else 365
            return actual / year_length
        years = range(start.year, end.year + 1)
        average = sum(366 if leap(year) else 365
                      for year in years) / len(years)
        return actual / average
    # 30/360: basis 0 US (NASD), basis 4 European.
    d1, d2 = start.day, end.day
    if basis == 4:
        d1, d2 = min(d1, 30), min(d2, 30)
    else:
        def feb_last(day):
            return day.month == 2 and (
                day + timedelta(days=1)).month == 3

        if d1 == 31:
            d1 = 30
        if d2 == 31 and d1 >= 30:
            d2 = 30
        if feb_last(start):
            # Excel's known February quirk, kept faithfully:
            # a start on February's last day counts as the
            # 30th (after the 31st check above, so
            # 28 Feb -> 31 Mar counts 31), and when both
            # dates are February's last day the end does too.
            d1 = 30
            if feb_last(end):
                d2 = 30
    days360 = ((end.year - start.year) * 360
               + (end.month - start.month) * 30 + d2 - d1)
    return days360 / 360


def _clock_fraction(value) -> float:
    """A clock reading as a fraction of a day (P36-OFFICE):
    "13:30", "1:30 PM", "13:30:15", or a date with a clock
    after it. Anything else is #VALUE!, never a guess."""
    if isinstance(value, datetime):
        return (value.hour * 3600 + value.minute * 60
                + value.second) / 86400
    if isinstance(value, (int, float)) \
            and not isinstance(value, bool):
        if value < 0:
            raise _CellError("#NUM!")
        return value % 1
    text = _to_text(value).strip()
    match = re.search(
        r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?$",
        text)
    if not match:
        raise _CellError("#VALUE!")
    hour, minute = int(match.group(1)), int(match.group(2))
    second = int(match.group(3) or 0)
    marker = match.group(4)
    if marker:
        if not 1 <= hour <= 12:
            raise _CellError("#VALUE!")
        if marker.lower() == "pm" and hour != 12:
            hour += 12
        if marker.lower() == "am" and hour == 12:
            hour = 0
    if hour > 23 or minute > 59 or second > 59:
        raise _CellError("#VALUE!")
    return (hour * 3600 + minute * 60 + second) / 86400


def _authored_formula(raw: object,
                      names: object = None) -> tuple[str | None, str | None]:
    """(stored formula, None) or (None, plain error). The stored
    form drops the leading "=", as imported rules carry it.
    ``names`` is the workbook's defined-name list when the
    caller has it (P32-OFFICE): a bare name the workbook does
    not carry would never match, so it is refused by name;
    without it, bare names are allowed (they resolve against
    the workbook when the rule runs)."""
    text = str(raw or "").strip()
    if text.startswith("="):
        text = text[1:].strip()
    if not text:
        return None, ("Type a formula, like =MOD(ROW(),2)=0 for "
                      "banded rows.")
    if len(text) > MAX_RULE_VALUE_CHARS:
        return None, ("That formula is too long for a rule — "
                      "shorten it and try again.")
    try:
        node = _parse_formula(f"={text}")
    except _CellError:
        return None, ("That formula could not be read — check it "
                      "and try again. Write it for the first cell "
                      "of the range; other cells adjust.")
    known_names = None
    if isinstance(names, list):
        known_names = {str(entry.get("name") or "").lower()
                       for entry in names
                       if isinstance(entry, dict)}

    def check(item, bound: frozenset) -> str | None:  # noqa: PLR0911,PLR0912 — one refusal per node kind
        if not isinstance(item, tuple) or not item:
            return None
        if item[0] == "name":
            if item[1] is None and item[2].lower() in bound:
                return None
            if known_names is not None \
                    and item[2].lower() not in known_names:
                return (f"This workbook has no name "
                        f"\"{item[2]}\", so that rule would never "
                        "match — check the spelling, or use a "
                        "cell reference instead.")
            return None
        if item[0] == "call":
            if item[1] == "INDIRECT" and item[2] \
                    and item[2][0][0] == "str" and any(
                        mark in item[2][0][1]
                        for mark in ("[", "://", "\\")):
                return ("That formula points to another file, "
                        "which Sangam does not open — point "
                        "it at a cell in this workbook "
                        "instead.")
            if item[1] not in KNOWN_FUNCTIONS and not (
                    known_names is not None
                    and item[1].lower() in known_names) and \
                    item[1].lower() not in bound:
                # A defined-name or LET-bound LAMBDA called by
                # name (P33-OFFICE) is known; anything else
                # would never match.
                return (f"Sangam does not know the {item[1]} "
                        "function yet, so that rule would never "
                        "match — use a simpler formula.")
            if item[1] == "LAMBDA":
                # Parameters are in scope for the calculation.
                inner = bound
                args = item[2]
                for param in args[:-1]:
                    if param[0] == "optional":
                        inner = inner | {param[1].lower()}
                    elif param[0] == "name" and param[1] is None:
                        inner = inner | {param[2].lower()}
                    else:
                        return ("That LAMBDA formula could not "
                                "be read — write it like "
                                "=LAMBDA(x,x*2)(21).")
                return check(args[-1], inner) if args else None
            if item[1] == "LET":
                # Names LET binds are in scope for the values
                # after them and for the calculation.
                inner = bound
                args = item[2]
                for i in range(0, max(0, len(args) - 1), 2):
                    name_node = args[i]
                    if name_node[0] != "name" \
                            or name_node[1] is not None:
                        return ("That LET formula could not be "
                                "read — write it like "
                                "=LET(x,B1*2,x+1).")
                    problem = check(args[i + 1], inner)
                    if problem:
                        return problem
                    inner = inner | {name_node[2].lower()}
                return check(args[-1], inner) if args else None
        for part in item[1:]:
            if isinstance(part, list):
                for sub in part:
                    problem = check(sub, bound)
                    if problem:
                        return problem
            elif isinstance(part, tuple):
                problem = check(part, bound)
                if problem:
                    return problem
        return None

    problem = check(node, frozenset())
    if problem:
        return None, problem
    return text, None


def _authored_bound(kind: object, value: object,  # noqa: PLR0911 — one return per bound kind
                    label: str, names: object = None) -> tuple[dict | None, str | None]:
    """One colour-scale stop / data-bar bound from the editor
    (P29-OFFICE): lowest/highest value, a number, a percent of
    the span, a percentile, or a formula typed with "=". Returns
    (bound, None) or (None, plain error naming the end)."""
    if kind not in CFVO_TYPES:
        return None, (f"Choose how the {label} is measured: "
                      "lowest value, highest value, a number, "
                      "percent of the span, percentile or a "
                      "formula.")
    if kind in ("min", "max"):
        return {"type": kind}, None
    text = str(value or "").strip()
    if kind == "formula":
        if not text:
            return None, (f"Type a formula for the {label}, "
                          "like =$D$2/2.")
        stored, error = _authored_formula(text, names)
        if error:
            return None, error
        return {"type": "formula", "value": stored}, None
    if not text:
        return None, f"Type a value for the {label}."
    number = _agg_number(text)
    if number is None:
        return None, f"The {label} must be a number."
    if kind in ("percent", "percentile") and not 0 <= number <= 100:
        return None, (f"A percent or percentile for the {label} "
                      "runs from 0 to 100.")
    return {"type": kind, "value": _num_text(number)}, None


def _bounds_increasing(bounds: list[dict]) -> bool:
    """False only when same-kind numeric bounds plainly run
    backwards (a formula or mixed kinds cannot be judged
    without the cells, so they are left to evaluate live)."""
    for first, second in zip(bounds, bounds[1:], strict=False):
        if first["type"] == second["type"] and first["type"] in (
                "num", "percent", "percentile") and _agg_number(
                first["value"]) >= _agg_number(second["value"]):
            return False
    return True


def _authored_value(text: str) -> str:
    """A cell-is bound as stored: numbers and dates as themselves,
    anything else quoted text (Excel's own spelling)."""
    if _agg_number(text) is not None or _date_of(text) is not None:
        return text
    return '"' + text.replace('"', '""') + '"'


def conditional_rule_from_spec(  # noqa: PLR0911,PLR0912,PLR0915 — one refusal per field, in plain words
        spec: object, names: object = None) -> dict:
    """Build one highlight rule from the simple editor's fields.

    Returns {"rule": rule} or {"error": plain message}; never a
    half-built rule. Mirrors buildConditionalRule in
    spreadsheet_core.js field for field (camelCase keys included,
    so both engines read the same spec)."""
    if not isinstance(spec, dict):
        return {"error": "That rule could not be read."}
    kind = spec.get("kind")
    if kind not in AUTHORABLE_CONDITIONAL_KINDS:
        return {"error": "That kind of rule is not offered in the "
                "simple editor — imported rules of that kind keep "
                "working and can be deleted."}
    rng = _clean_range(spec.get("range"))
    if rng is None:
        return {"error": "Type a range like A1:A20 for the cells "
                "this rule covers."}
    r1, c1, r2, c2 = _range_bounds(rng)
    if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS:
        return {"error": "That range covers more than 10,000 "
                "cells — choose a smaller range so the rule can "
                "be checked live."}
    rule: dict = {"range": rng, "kind": kind, "values": []}
    if spec.get("stopIfTrue") is True:
        rule["stop_if_true"] = True
    if kind == "cell_is":
        operator = spec.get("operator")
        if operator not in RULE_OPERATORS:
            return {"error": "Choose how the value is compared."}
        value = str(spec.get("value") or "").strip()
        if not value:
            return {"error": "Type the value to compare with."}
        rule["operator"] = operator
        # A value typed with "=" is an expression bound (=$B$1,
        # P28-OFFICE), stored without the "=" as imported rules
        # carry it; anything else is a literal number/date/text.
        for text in ([value] if operator not in (
                "between", "not_between") else
                [value, str(spec.get("value2") or "").strip()]):
            if not text:
                return {"error": "Type the second value too."}
            if text.startswith("="):
                stored, error = _authored_formula(text, names)
                if error:
                    return {"error": error}
                rule["values"].append(stored)
            else:
                rule["values"].append(_authored_value(text))
        if operator in ("between", "not_between"):
            low = _agg_number(value)
            high = _agg_number(str(spec.get("value2") or ""))
            if low is not None and high is not None and low > high:
                return {"error": "The first value must be the "
                        "smaller one."}
    elif kind == "text":
        operator = spec.get("operator")
        if operator not in TEXT_OPERATORS:
            return {"error": "Choose how the text is matched."}
        value = str(spec.get("value") or "").strip()
        if not value:
            return {"error": "Type the text to look for."}
        rule["operator"] = operator
        rule["values"] = [value[:MAX_RULE_VALUE_CHARS]]
    elif kind == "formula":
        stored, error = _authored_formula(spec.get("value"), names)
        if error:
            return {"error": error}
        rule["values"] = [stored]
    elif kind == "icon_set":
        name = str(spec.get("iconSet") or "")
        if name not in ICON_SETS:
            return {"error": "Choose an icon set from the list."}
        threshold_type = spec.get("thresholdType")
        if threshold_type not in ("percent", "num", "percentile",
                                  "formula"):
            return {"error": "Choose how the icon thresholds are "
                    "measured: percent, number, percentile or "
                    "formula."}
        raw = spec.get("thresholds")
        # Formula thresholds separate with ";" — a formula may
        # itself contain commas (SUM(A1,A2)).
        separator = ";" if threshold_type == "formula" else ","
        parts = ([str(part).strip() for part in raw]
                 if isinstance(raw, list)
                 else [part.strip() for part in
                       str(raw or "").split(separator)
                       if part.strip()])
        count = int(name[0])
        if len(parts) != count:
            return {"error": f"That icon set needs {count} "
                    "thresholds, smallest first, separated by "
                    + ("semicolons." if separator == ";"
                       else "commas.")}
        if threshold_type == "formula":
            thresholds = []
            for part in parts:
                stored, error = _authored_formula(part, names)
                if error:
                    return {"error": error}
                thresholds.append({"type": "formula",
                                   "value": stored})
            rule["icon_set"] = name
            rule["thresholds"] = thresholds
            if spec.get("reverse") is True:
                rule["reverse"] = True
            if spec.get("showValue") is False:
                rule["show_value"] = False
            return {"rule": _clean_conditional([rule])[0]}
        numbers = [_agg_number(part) for part in parts]
        if any(number is None for number in numbers):
            return {"error": "Every icon threshold must be a "
                    "number."}
        if any(b <= a for a, b in zip(numbers, numbers[1:],
                                      strict=False)):
            return {"error": "Icon thresholds must be increasing, "
                    "smallest first."}
        if threshold_type in ("percent", "percentile") and (
                numbers[0] < 0 or numbers[-1] > 100):
            return {"error": "Percent and percentile thresholds "
                    "run from 0 to 100."}
        rule["icon_set"] = name
        rule["thresholds"] = [
            {"type": threshold_type,
             "value": _num_text(number)} for number in numbers]
        if spec.get("reverse") is True:
            rule["reverse"] = True
        if spec.get("showValue") is False:
            rule["show_value"] = False
        return {"rule": _clean_conditional([rule])[0]}
    elif kind == "top10":
        rank = spec.get("rank")
        if isinstance(rank, str) and rank.strip().isdigit():
            rank = int(rank.strip())
        if not isinstance(rank, int) or isinstance(rank, bool) \
                or rank < 1:
            return {"error": "Say how many values to highlight."}
        if spec.get("percent") is True and rank > 100:
            return {"error": "A percent rule can highlight at "
                    "most 100 percent."}
        rule["rank"] = min(rank, 1000)
        if spec.get("percent") is True:
            rule["percent"] = True
        if spec.get("bottom") is True:
            rule["bottom"] = True
    elif kind == "average":
        rule["above"] = spec.get("above") is not False
        if spec.get("equal") is True:
            rule["equal"] = True
    elif kind == "colour_scale":
        low = _clean_colour(spec.get("lowColour"))
        high = _clean_colour(spec.get("highColour"))
        mid = _clean_colour(spec.get("midColour")) \
            if spec.get("useMid") is True else None
        if not low or not high or (spec.get("useMid") is True
                                   and not mid):
            return {"error": "Choose a colour for the low and "
                    "high ends of the scale."}
        # Each end's bound is authorable (P29-OFFICE); a spec
        # without bound fields keeps the old meaning exactly
        # (lowest, 50th percentile, highest).
        ends = [("low end", spec.get("lowType") or "min",
                 spec.get("lowValue"), low)]
        if mid:
            ends.append(("middle", spec.get("midType")
                         or "percentile",
                         spec.get("midValue")
                         if spec.get("midValue") not in (None, "")
                         else "50", mid))
        ends.append(("high end", spec.get("highType") or "max",
                     spec.get("highValue"), high))
        stops = []
        for label, bound_kind, bound_value, colour in ends:
            bound, error = _authored_bound(
                bound_kind, bound_value, label, names)
            if error:
                return {"error": error}
            stops.append({**bound, "colour": colour})
        if not _bounds_increasing(stops):
            return {"error": "The scale bounds must be "
                    "increasing, low end first — check the "
                    "values and try again."}
        rule["stops"] = stops
        return {"rule": _clean_conditional([rule])[0]}
    elif kind == "data_bar":
        colour = _clean_colour(spec.get("barColour"))
        if not colour:
            return {"error": "Choose a colour for the bars."}
        rule["colour"] = colour
        negative = _clean_colour(spec.get("negativeColour"))
        if negative:
            rule["negative_colour"] = negative
        # Shortest/longest bounds are authorable (P29-OFFICE);
        # absent fields keep the old lowest-to-highest meaning.
        bounds = {}
        for key, label, type_key, value_key, fallback in (
                ("min", "shortest bar", "barMinType",
                 "barMinValue", "min"),
                ("max", "longest bar", "barMaxType",
                 "barMaxValue", "max")):
            bound, error = _authored_bound(
                spec.get(type_key) or fallback,
                spec.get(value_key), label, names)
            if error:
                return {"error": error}
            bounds[key] = bound
        if not _bounds_increasing([bounds["min"], bounds["max"]]):
            return {"error": "The bar bounds must be increasing, "
                    "shortest bar first — check the values and "
                    "try again."}
        rule["min"], rule["max"] = bounds["min"], bounds["max"]
        axis = spec.get("axisPosition")
        if axis in ("middle", "automatic"):
            rule["axis_position"] = axis
        elif axis not in (None, "", "none"):
            return {"error": "Choose where the bars start: from "
                    "the left, from a middle line, or "
                    "automatically."}
        if spec.get("axisColour"):
            axis_colour = _clean_colour(spec.get("axisColour"))
            if axis_colour is None:
                return {"error": "Choose a colour for the "
                        "middle line."}
            if axis_colour != "#000000":
                rule["axis_colour"] = axis_colour
        if spec.get("gradient") is True:
            rule["gradient"] = True
        lengths = {}
        for key, spec_key in (("min_length", "minLength"),
                              ("max_length", "maxLength")):
            raw = spec.get(spec_key)
            if raw in (None, ""):
                continue
            if isinstance(raw, str) and raw.strip().isdigit():
                raw = int(raw.strip())
            if not isinstance(raw, int) \
                    or isinstance(raw, bool) \
                    or not 0 <= raw <= 100:
                return {"error": "Bar lengths run from 0 to 100 "
                        "percent of the cell."}
            lengths[key] = raw
        if len(lengths) == 2 and lengths["min_length"] > \
                lengths["max_length"]:
            return {"error": "The shortest bar cannot be longer "
                    "than the longest bar."}
        rule.update(lengths)
        if spec.get("showValue") is False:
            rule["show_value"] = False
        return {"rule": _clean_conditional([rule])[0]}
    for key in ("fill", "font"):
        colour = _clean_colour(spec.get(key))
        if colour:
            rule[key] = colour
    if spec.get("bold") is True:
        rule["bold"] = True
    if spec.get("italic") is True:
        rule["italic"] = True
    if not any(key in rule for key in ("fill", "font", "bold",
                                       "italic")):
        return {"error": "Choose a fill colour, a text colour, "
                "bold or italic so matching cells stand out."}
    cleaned = _clean_conditional([rule])
    if not cleaned:
        return {"error": "That rule could not be saved."}
    return {"rule": cleaned[0]}


def upsert_conditional_rule(wb: dict, sheet_idx: int, rule: dict,
                            index: int | None = None) -> dict:
    """Add a highlight rule (first, so it is not hidden behind an
    older rule on the same cells) or replace the rule at index,
    keeping its place in the priority order."""
    wb = normalize_workbook(copy.deepcopy(wb))
    sheet = _sheet_at(wb, sheet_idx)
    cleaned = _clean_conditional([rule])
    if not cleaned:
        raise SpreadsheetError("That highlight rule could not "
                               "be saved.")
    rules = list(sheet.get("conditional") or [])
    if index is None:
        if len(rules) >= MAX_CONDITIONAL_PER_SHEET:
            raise SpreadsheetError(
                f"This sheet already has "
                f"{MAX_CONDITIONAL_PER_SHEET} highlight rules — "
                "delete one first.")
        rules.insert(0, cleaned[0])
    elif 0 <= index < len(rules):
        rules[index] = cleaned[0]
    else:
        raise SpreadsheetError("That highlight rule no longer "
                               "exists.")
    sheet["conditional"] = rules
    return normalize_workbook(wb)


def delete_conditional_rule(wb: dict, sheet_idx: int,
                            index: int) -> dict:
    wb = normalize_workbook(copy.deepcopy(wb))
    sheet = _sheet_at(wb, sheet_idx)
    rules = list(sheet.get("conditional") or [])
    if not 0 <= index < len(rules):
        raise SpreadsheetError("That highlight rule no longer "
                               "exists.")
    del rules[index]
    if rules:
        sheet["conditional"] = rules
    else:
        sheet.pop("conditional", None)
    return normalize_workbook(wb)


def _authored_date(text: str) -> str | None:
    """A strict YYYY-MM-DD real date, stored as itself."""
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)),
                    int(match.group(3))).isoformat()
    except ValueError:
        return None


def _authored_time(text: str) -> str | None:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def validation_rule_from_spec(  # noqa: PLR0911,PLR0912,PLR0915 — one refusal per field, in plain words
        spec: object, names: object = None) -> dict:
    """Build one checking rule from the simple editor's fields
    (P27-OFFICE). Returns {"rule": rule} or {"error": plain
    message}; mirrors buildValidationRule in spreadsheet_core.js
    field for field (camelCase keys included)."""
    if not isinstance(spec, dict):
        return {"error": "That rule could not be read."}
    kind = spec.get("kind")
    if kind not in VALIDATION_KINDS:
        return {"error": "Choose what kind of checking rule "
                "this is."}
    rng = _clean_range(spec.get("range"))
    if rng is None:
        return {"error": "Type a range like A1:A20 for the cells "
                "this rule covers."}
    r1, c1, r2, c2 = _range_bounds(rng)
    if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS:
        return {"error": "That range covers more than 10,000 "
                "cells — choose a smaller range so every cell "
                "can be checked live."}
    rule: dict = {"range": rng, "kind": kind, "values": []}
    if kind == "list":
        source = str(spec.get("sourceRange") or "").strip()
        if source:
            # Choices may live on another sheet (P28-OFFICE):
            # Lists!A1:A5 or 'My Lists'!A1:A5. Naming this sheet
            # itself stores the plain same-sheet form.
            sheet_name, cleaned = _parse_list_source(source)
            if cleaned is None and isinstance(names, list):
                # A named range as the list source (P33-OFFICE):
                # Cities, or Lists!Cities for a sheet-local name.
                # Only a name the workbook carries is accepted,
                # so a typo refuses plainly instead of saving a
                # list that never offers a choice.
                parsed = _parse_name_source(source)
                if parsed is not None:
                    want_sheet, want_name = parsed
                    carried = any(
                        isinstance(entry, dict)
                        and str(entry.get("name") or "").lower()
                        == want_name.lower()
                        and (want_sheet is None
                             or not entry.get("sheet")
                             or str(entry.get("sheet")).lower()
                             == want_sheet.lower())
                        for entry in names)
                    if not carried:
                        return {"error":
                                f"There is no named range "
                                f"\"{want_name}\" yet — create it "
                                f"with Named ranges first, or type "
                                f"cells like Lists!A1:A5."}
                    rule["values"] = [
                        _canonical_name_source(source)]
                    rule["source"] = "name"
                    cleaned = "name"  # handled; skip range path
            if cleaned is None:
                return {"error": "Type the cells the choices "
                        "come from, like D1:D5 on this sheet or "
                        "Lists!A1:A5 on another sheet."}
            if cleaned != "name":
                known = spec.get("sheetNames")
                if sheet_name and isinstance(known, list) \
                        and known and sheet_name.lower() not in (
                            str(name).lower() for name in known):
                    return {"error": f"There is no sheet called "
                            f"{sheet_name} — check the name and "
                            "try again."}
                if sheet_name and sheet_name.lower() != str(
                        spec.get("sheetName") or "").lower():
                    rule["values"] = [
                        _canonical_list_source(source)]
                else:
                    rule["values"] = [cleaned]
                rule["source"] = "range"
        else:
            raw = spec.get("choices")
            lines = (raw if isinstance(raw, list)
                     else str(raw or "").splitlines())
            choices: list[str] = []
            seen: set[str] = set()
            for line in lines:
                choice = str(line).strip()
                if not choice or choice.casefold() in seen:
                    continue
                if len(choice) > MAX_RULE_VALUE_CHARS:
                    return {"error": "One choice is too long — "
                            "shorten it and try again."}
                seen.add(choice.casefold())
                choices.append(choice)
            if not choices:
                return {"error": "Type at least one choice, one "
                        "per line."}
            if len(choices) > MAX_RULE_VALUES:
                return {"error": f"A list can hold at most "
                        f"{MAX_RULE_VALUES} choices."}
            rule["values"] = choices
    elif kind == "custom":
        stored, error = _authored_formula(spec.get("value"), names)
        if error:
            return {"error": error}
        rule["values"] = [stored]
    else:
        operator = spec.get("operator")
        value = str(spec.get("value") or "").strip()
        value2 = str(spec.get("value2") or "").strip()
        if not value and kind != "text_length":
            # "Any whole number / date / time": no bounds at all.
            rule["values"] = []
        else:
            if operator not in RULE_OPERATORS:
                return {"error": "Choose how the value is "
                        "compared."}
            texts = [value]
            if operator in ("between", "not_between"):
                if not value2:
                    return {"error": "Type the second value too."}
                texts.append(value2)
            stored_values: list[str] = []
            numbers: list[float] = []
            for text in texts:
                if text.startswith("="):
                    # An expression bound (=$B$1, =TODAY()),
                    # stored without "=" as imported rules are.
                    stored, error = _authored_formula(text, names)
                    if error:
                        return {"error": error}
                    stored_values.append(stored)
                    continue
                if kind in ("whole", "decimal", "text_length"):
                    number = _agg_number(text)
                    if number is None:
                        return {"error": "Type a number for the "
                                "bound."}
                    if kind == "whole" \
                            and float(number) != int(number):
                        return {"error": "A whole-number rule "
                                "needs whole-number bounds."}
                    if kind == "text_length" and (
                            float(number) != int(number)
                            or number < 0):
                        return {"error": "A text length must be "
                                "a whole number of characters, "
                                "0 or more."}
                    numbers.append(float(number))
                    stored_values.append(_num_text(number))
                elif kind == "date":
                    stored_date = _authored_date(text)
                    if stored_date is None:
                        return {"error": "Type a real date like "
                                "2026-01-31."}
                    stored_values.append(stored_date)
                else:  # time
                    stored_time = _authored_time(text)
                    if stored_time is None:
                        return {"error": "Type a real time like "
                                "09:00."}
                    stored_values.append(stored_time)
            if len(stored_values) == 2 and len(numbers) == 0 \
                    and all(not text.startswith("=")
                            for text in texts) \
                    and stored_values[0] > stored_values[1] \
                    and kind in ("date", "time"):
                return {"error": "The first value must be the "
                        "smaller one."}
            if len(numbers) == 2 and numbers[0] > numbers[1]:
                return {"error": "The first value must be the "
                        "smaller one."}
            rule["operator"] = operator
            rule["values"] = stored_values
    if isinstance(spec.get("allowBlank"), bool):
        rule["allow_blank"] = spec["allowBlank"]
    error_style = spec.get("errorStyle")
    if error_style in ("warning", "information"):
        rule["error_style"] = error_style
    elif error_style not in (None, "", "stop"):
        return {"error": "Choose what happens when a value "
                "breaks the rule."}
    for spec_key, rule_key, cap in (
            ("promptTitle", "prompt_title", 100),
            ("prompt", "prompt", 500),
            ("errorTitle", "error_title", 100),
            ("error", "error", 500)):
        text = str(spec.get(spec_key) or "").strip()
        if text:
            rule[rule_key] = text[:cap]
    cleaned = _clean_validations([rule])
    if not cleaned:
        return {"error": "That rule could not be saved."}
    return {"rule": cleaned[0]}


def upsert_validation_rule(wb: dict, sheet_idx: int, rule: dict,
                           index: int | None = None) -> dict:
    """Add a checking rule last (an older rule on the same cells
    keeps deciding — adding one never silently overrides it) or
    replace the rule at index, keeping its place."""
    wb = normalize_workbook(copy.deepcopy(wb))
    sheet = _sheet_at(wb, sheet_idx)
    cleaned = _clean_validations([rule])
    if not cleaned:
        raise SpreadsheetError("That checking rule could not "
                               "be saved.")
    rules = list(sheet.get("validations") or [])
    if index is None:
        if len(rules) >= MAX_VALIDATIONS_PER_SHEET:
            raise SpreadsheetError(
                f"This sheet already has "
                f"{MAX_VALIDATIONS_PER_SHEET} checking rules — "
                "delete one first.")
        rules.append(cleaned[0])
    elif 0 <= index < len(rules):
        rules[index] = cleaned[0]
    else:
        raise SpreadsheetError("That checking rule no longer "
                               "exists.")
    sheet["validations"] = rules
    return normalize_workbook(wb)


def delete_validation_rule(wb: dict, sheet_idx: int,
                           index: int) -> dict:
    wb = normalize_workbook(copy.deepcopy(wb))
    sheet = _sheet_at(wb, sheet_idx)
    rules = list(sheet.get("validations") or [])
    if not 0 <= index < len(rules):
        raise SpreadsheetError("That checking rule no longer "
                               "exists.")
    del rules[index]
    if rules:
        sheet["validations"] = rules
    else:
        sheet.pop("validations", None)
    return normalize_workbook(wb)


# ------------------------------------------------- named ranges (P33)
def defined_name_description(entry: dict) -> str:
    """A defined name in plain words, for the grid list."""
    where = (f"only on {entry['sheet']}" if entry.get("sheet")
             else "whole workbook")
    hidden = " (hidden)" if entry.get("hidden") else ""
    return (f"{entry.get('name', '')} — {where} — refers to "
            f"{entry.get('ref', '')}{hidden}")


def defined_name_from_spec(  # noqa: PLR0911,PLR0912 — one plain refusal per bad field
        spec: object, existing: object = None,
                           sheet_names: object = None,
                           editing_index: int | None = None) -> dict:
    """Build one defined name from the Named ranges form
    (P33-OFFICE). Returns {"entry": entry} or {"error": plain
    message}; mirrors buildDefinedName in spreadsheet_core.js.
    ``existing`` is the workbook's name list (duplicate check),
    ``sheet_names`` its sheets (scope check)."""
    if not isinstance(spec, dict):
        return {"error": "That name could not be read."}
    raw_name = str(spec.get("name") or "").strip()
    if not raw_name:
        return {"error": "Type a name, like TaxRate or Prices."}
    name = _valid_defined_name(raw_name)
    if name is None:
        if _REF_RE.match(raw_name) or _R1C1_NAME_RE.match(raw_name):
            return {"error": f"\"{raw_name}\" looks like a cell "
                    "address, so it cannot be a name — try "
                    f"{raw_name}Rate or a word that says what it "
                    "holds."}
        if raw_name.upper() in KNOWN_FUNCTIONS \
                or raw_name.upper() in ("TRUE", "FALSE"):
            return {"error": f"\"{raw_name}\" is already a "
                    "formula word, so it cannot be a name — add "
                    "a word, like "
                    f"{raw_name.title()}Value."}
        return {"error": "A name starts with a letter or _ and "
                "then uses letters, numbers, _ or . — no spaces. "
                "Like TaxRate or Q1_Sales."}
    ref = str(spec.get("ref") or "").strip()
    if ref.startswith("="):
        ref = ref[1:].strip()
    if not ref:
        return {"error": "Type what the name refers to, like "
                "Data!$B$1, Data!$B$1:$B$4, a number like 0.18, "
                "or a formula like LAMBDA(x,x*2)."}
    if len(ref) > MAX_FORMULA_CHARS:
        return {"error": "That refers-to formula is too long — "
                "shorten it and try again."}
    try:
        _parse_formula(_name_ref_formula(ref))
    except _CellError:
        if "#REF!" not in ref and "]!" not in ref \
                and not ref.startswith("["):
            return {"error": "That could not be read — check it "
                    "and try again. Examples: Data!$B$1:$B$4, "
                    "0.18, LAMBDA(x,x*2)."}
    scope = str(spec.get("scope") or "").strip()
    sheet = None
    if scope:
        known = sheet_names if isinstance(sheet_names, list) else []
        sheet = next((str(candidate) for candidate in known
                      if str(candidate).lower() == scope.lower()),
                     None)
        if sheet is None and known:
            return {"error": f"There is no sheet called {scope} "
                    "— choose the whole workbook or a sheet "
                    "that exists."}
        sheet = sheet or scope
    if isinstance(existing, list):
        for i, entry in enumerate(existing):
            if i == editing_index or not isinstance(entry, dict):
                continue
            if str(entry.get("name") or "").lower() \
                    == name.lower() and \
                    str(entry.get("sheet") or "").lower() \
                    == (sheet or "").lower():
                where = (f"on {sheet}" if sheet
                         else "for the whole workbook")
                return {"error": f"There is already a name "
                        f"\"{name}\" {where} — edit that one, "
                        "or choose a different name or scope."}
    entry: dict = {"name": name, "ref": ref}
    if sheet:
        entry["sheet"] = sheet
    if spec.get("hidden") is True:
        entry["hidden"] = True
    return {"entry": entry}


def upsert_defined_name(wb: dict, entry: dict,
                        index: int | None = None) -> dict:
    """Add a defined name, or replace the name at index
    (P33-OFFICE). Refuses plainly at the cap or on a duplicate
    in the same scope — never silently overwrites a name
    formulas may be using."""
    wb = normalize_workbook(copy.deepcopy(wb))
    cleaned = _clean_names(
        [entry], [sheet["name"] for sheet in wb["sheets"]])
    if not cleaned:
        raise SpreadsheetError("That name could not be saved.")
    names = list(wb.get("names") or [])
    built = defined_name_from_spec(
        {"name": cleaned[0]["name"], "ref": cleaned[0]["ref"],
         "scope": cleaned[0].get("sheet") or "",
         "hidden": cleaned[0].get("hidden") is True},
        names, [sheet["name"] for sheet in wb["sheets"]], index)
    if "error" in built:
        raise SpreadsheetError(built["error"])
    if index is None:
        if len(names) >= MAX_DEFINED_NAMES:
            raise SpreadsheetError(
                f"This workbook already has "
                f"{MAX_DEFINED_NAMES} named ranges — delete "
                "one first.")
        names.append(cleaned[0])
    elif 0 <= index < len(names):
        names[index] = cleaned[0]
    else:
        raise SpreadsheetError("That name no longer exists.")
    wb["names"] = names
    return normalize_workbook(wb)


def delete_defined_name(wb: dict, index: int) -> dict:
    wb = normalize_workbook(copy.deepcopy(wb))
    names = list(wb.get("names") or [])
    if not 0 <= index < len(names):
        raise SpreadsheetError("That name no longer exists.")
    del names[index]
    if names:
        wb["names"] = names
    else:
        wb.pop("names", None)
    return normalize_workbook(wb)


def replace_in_sheet(wb: dict, sheet_idx: int, find: str,
                     replacement: str) -> tuple[dict, int]:
    """Find & replace in one sheet's typed values (P13): literal,
    case-insensitive, every occurrence. Formulas are never rewritten
    — a formula is instructions, not text. Returns (workbook, cells
    changed); an empty search changes nothing."""
    wb = normalize_workbook(copy.deepcopy(wb))
    sheet = _sheet_at(wb, sheet_idx)
    needle = str(find or "")
    if not needle.strip():
        return wb, 0
    pattern = re.compile(re.escape(needle), re.IGNORECASE)
    changed = 0
    for cell in sheet["cells"].values():
        raw = cell["v"]
        if raw.startswith("="):
            continue
        new = pattern.sub(lambda _m: str(replacement), raw)
        if new != raw:
            cell["v"] = new
            changed += 1
    return normalize_workbook(wb), changed


# --------------------------------------------------- charts/sort (P11/P12)
def _chart_heading(values: dict, row: int, cols, multi: bool) -> bool:
    """Is the range's first row a heading row? Multi: at least one
    named (non-numeric, non-blank) series cell. Single: the number
    cell is not a number (the pre-P12 rule)."""
    first = [values.get(make_ref(row, c)) for c in cols]
    if multi:
        return any(not _plottable(v) and _to_text(v) for v in first)
    return not _plottable(first[0])


def chart_data(  # noqa: PLR0912,PLR0915 — labels, series and source in one pass
        wb: dict, sheet_idx: int, chart: dict) -> dict:
    """Labels + series a chart draws, read live from its range.

    Single-series (the pre-P12 meaning, kept for saved charts and for
    pie): first column is the labels, last column the numbers — so a
    whole marks table charts its Total column. Multi-series bar/line
    ("multi": true, P12): every column after the labels is its own
    named series (at most MAX_CHART_SERIES), aligned to the labels;
    a missing/text cell is a gap (None), never plotted as zero, and a
    row stays while any series has a number in it. A heading row (a
    non-numeric series cell in the first row) names the series, and
    names a single-series chart when it has no title. One column: the
    numbers themselves, labelled 1, 2, 3… At most MAX_CHART_POINTS.
    "values" mirrors the first series for older readers.
    """
    wb = normalize_workbook(wb)
    _sheet_at(wb, sheet_idx)  # validates the index
    if not isinstance(chart, dict):
        raise SpreadsheetError("That chart is not readable.")
    rng = _clean_range(chart.get("range"))
    if rng is None or chart.get("kind") not in CHART_KINDS:
        raise SpreadsheetError("That chart is not readable.")
    # A chart reading a defined name (P33-OFFICE) follows the
    # name live, even onto another sheet; if the name was
    # deleted or no longer points at cells, the chart keeps
    # drawing its last-known range instead of vanishing.
    source_idx = sheet_idx
    resolved = resolve_defined_name_range(
        wb, sheet_idx, chart.get("name")) \
        if chart.get("name") else None
    if resolved is not None:
        source_idx, rng = resolved["sheet_idx"], resolved["range"]
    elif chart.get("sheet"):
        for i, candidate in enumerate(wb["sheets"]):
            if candidate["name"].lower() == \
                    str(chart["sheet"]).lower():
                source_idx = i
                break
    start, _, end = rng.partition(":")
    r1, c1 = parse_ref(start)
    r2, c2 = parse_ref(end)
    values = evaluate_workbook(wb)[source_idx]
    title = str(chart.get("title") or "")
    # Picked columns (P13) compare exactly those, neighbours or not;
    # one picked column is a single-series chart of that column.
    picked = [c for c in chart.get("cols") or []
              if isinstance(c, int) and not isinstance(c, bool)
              and c1 < c <= c2][:MAX_CHART_SERIES] \
        if chart["kind"] != "pie" else []
    multi = c2 > c1 and chart["kind"] != "pie" and (
        len(picked) > 1 or (not picked and chart.get("multi") is True))
    if picked:
        series_cols = picked
    elif multi:
        series_cols = list(range(c1 + 1, min(c2, c1 + MAX_CHART_SERIES) + 1))
    else:
        series_cols = [c2]
    first = [values.get(make_ref(r1, c)) for c in series_cols]
    # A picked-column chart reads its heading like a multi chart, so
    # the picked column's own name titles it.
    heading = _chart_heading(values, r1, series_cols, multi or bool(picked))
    names = []
    for i, col in enumerate(series_cols):
        name = _to_text(values.get(make_ref(r1, col))) if heading else ""
        names.append(name or (f"Series {i + 1}" if multi or picked
                              else title or "Chart"))
    if not multi and not picked and heading and not title:
        title = _to_text(first[0]) or _to_text(values.get(make_ref(r1, c1)))
        names = [title or "Chart"]
    labels: list[str] = []
    series_values: list[list] = [[] for _ in series_cols]
    for row in range(r1 + (1 if heading else 0), r2 + 1):
        row_values = [values.get(make_ref(row, c)) for c in series_cols]
        if not any(_plottable(v) for v in row_values):
            continue
        label = (_to_text(values.get(make_ref(row, c1))) if c2 > c1
                 else str(row - r1 + 1))
        labels.append(label or str(len(labels) + 1))
        for bucket, value in zip(series_values, row_values, strict=True):
            bucket.append(_agg_number(value) if _plottable(value) else None)
        if len(labels) >= MAX_CHART_POINTS:
            break
    series = [{"name": name, "values": vals}
              for name, vals in zip(names, series_values, strict=True)]
    data = {"id": chart.get("id", ""), "kind": chart["kind"],
            "title": title or "Chart", "range": rng, "multi": multi,
            "labels": labels, "values": series[0]["values"],
            "series": series}
    if chart.get("name") or chart.get("sheet"):
        if chart.get("name"):
            data["name"] = chart["name"]
        data["source_sheet"] = wb["sheets"][source_idx]["name"]
        data["source_sheet_idx"] = source_idx
    return data


def _plottable(value) -> bool:
    """A number a chart can draw: finite as a float (a 400-digit
    integer cell is valid data, just not plottable — P11-STRESS)."""
    number = _agg_number(value)
    if number is None:
        return False
    try:
        return math.isfinite(number)
    except OverflowError:
        return False


def _sort_key(value):
    """Excel-ish order: numbers, then text (case-insensitive), then
    TRUE/FALSE, blanks always last (handled by the caller)."""
    if isinstance(value, bool):
        return (2, Decimal(int(value)), "")
    if isinstance(value, (int, float)):
        # Decimal, not float: a several-hundred-digit integer must
        # sort, not OverflowError the whole sort (P11-STRESS).
        return (0, Decimal(value), "")
    if isinstance(value, date):
        return (0, Decimal(value.toordinal()), "")
    return (1, Decimal(0), _to_text(value).lower())


def sort_range(wb: dict, sheet_idx: int, range_text: str, key_col: int,  # noqa: PLR0913 — the sort's full identity
               descending: bool = False, has_header: bool = True) -> dict:
    """Sort the rows of a range by one column's computed values.

    Cells move with their formats. Formula references to moved cells
    follow them (a marks-sheet Total =SUM(B2:D2) still sums its own
    row after sorting), including references from outside the range.
    Blanks stay at the bottom in both directions; equal keys keep
    their original order.
    """
    wb = normalize_workbook(copy.deepcopy(wb))
    sheet = _sheet_at(wb, sheet_idx)
    rng = _clean_range(range_text)
    if rng is None:
        raise SpreadsheetError("That sort range is outside the sheet.")
    start, _, end = rng.partition(":")
    r1, c1 = parse_ref(start)
    r2, c2 = parse_ref(end)
    if not c1 <= key_col <= c2:
        raise SpreadsheetError("Sort by a column inside the selection.")
    # Sorting through a merged range would tear the merge apart
    # (Excel refuses too); say so instead of corrupting the layout.
    for area in sheet.get("merges") or []:
        mr1, mc1, mr2, mc2 = _range_bounds(area)
        if mr1 <= r2 and r1 <= mr2 and mc1 <= c2 and c1 <= mc2:
            raise SpreadsheetError(
                f"Cells {area} are merged — unmerge them before "
                "sorting this selection.")
    first = r1 + 1 if has_header else r1
    if r2 - first < 1:
        return wb
    values = evaluate_workbook(wb)[sheet_idx]
    rows = list(range(first, r2 + 1))

    def key(row):
        value = values.get(make_ref(row, key_col))
        blank = value is None or value == ""
        return (blank, _sort_key(value))

    # Stable in both directions: descending inverts the comparison,
    # never the list, so equal keys keep their original order and
    # blanks stay last either way (P11-STRESS).
    def compare(a_row, b_row):
        a_blank, a_key = key(a_row)
        b_blank, b_key = key(b_row)
        if a_blank != b_blank:
            return 1 if a_blank else -1
        if a_key == b_key:
            return a_row - b_row
        order = -1 if a_key < b_key else 1
        return -order if descending else order

    from functools import cmp_to_key  # noqa: PLC0415 — sort-local
    ordered = sorted(rows, key=cmp_to_key(compare))
    row_map = {old: first + i for i, old in enumerate(ordered)}
    if all(row_map[r] == r for r in rows):
        return wb
    moved = {}
    for old in rows:
        for col in range(c1, c2 + 1):
            cell = sheet["cells"].pop(make_ref(old, col), None)
            if cell is not None:
                moved[make_ref(row_map[old], col)] = cell
    sheet["cells"].update(moved)

    def follow(ref: str) -> str:
        m = _REF_RE.match(ref)
        row, col = int(m.group(4)), letters_to_col(m.group(2))
        if row in row_map and c1 <= col <= c2:
            return f"{m.group(1)}{m.group(2)}{m.group(3)}{row_map[row]}"
        return ref

    # Range endpoints (SUM(B2:B9)) map to the span's new ends, which is
    # the same span — rewriting each end by row_map would invert it when
    # the sort reverses rows, so spans covering sorted rows stay put.
    for cell in sheet["cells"].values():
        if cell["v"].startswith("="):
            cell["v"] = _rewrite_sort_refs(
                cell["v"], follow, row_map, c1, c2, sheet["name"])
    return normalize_workbook(wb)


def _rewrite_sort_refs(formula: str, follow, row_map: dict,  # noqa: PLR0913, PLR0917 — the rewrite's full identity
                       c1: int, c2: int, sheet_name: str = "") -> str:
    # A sheet qualifier is part of the reference: =Other!A2 points at
    # Other's A2 and must never follow this sheet's sort, while
    # =Main!A2 on Main itself follows like a bare ref (P11-STRESS —
    # the qualifier used to match separately, leaving the ref bare).
    pattern = re.compile(
        r'"(?:[^"]|"")*"'
        r"|(?P<sheet>'(?:[^']|'')+'!|(?:[^\W\d_]|_)(?:[\w.]|[\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0fff\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f])*!)?"
        r"(?:(?P<range>\$?[A-Za-z]{1,3}\$?\d{1,7}:\$?[A-Za-z]{1,3}\$?\d{1,7})"
        r"|(?P<ref>\$?[A-Za-z]{1,3}\$?\d{1,7})(?![\w.(\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u064b-\u065f\u0670\u06d6-\u06ed\u0900-\u0fff\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]))")

    def repl(m: re.Match) -> str:
        qualifier = m.group("sheet") or ""
        if qualifier:
            name = qualifier[:-1]
            if name.startswith("'"):
                name = name[1:-1].replace("''", "'")
            if name.lower() != sheet_name.lower():
                return m.group(0)
        if m.group("range"):
            a, _, b = m.group("range").partition(":")
            ra, ca = parse_ref(a)
            rb, cb = parse_ref(b)
            if ca >= c1 and cb <= c2 and ra in row_map and rb in row_map:
                lo, hi = sorted((row_map[ra], row_map[rb]))
                # A span over sorted rows covers the same rows after.
                if hi - lo == abs(rb - ra):
                    return m.group(0)
            return f"{qualifier}{follow(a)}:{follow(b)}"
        if m.group("ref"):
            return qualifier + follow(m.group("ref"))
        return m.group(0)

    return pattern.sub(repl, formula)


# --------------------------------------------------------- templates (P11)
def _template_sheet(name, rows, widths, freeze_rows=1, charts=None):
    cells = {}
    for r, row in enumerate(rows, 1):
        for c, value in enumerate(row, 1):
            if value in (None, ""):
                continue
            if isinstance(value, tuple):  # (raw, fmt)
                cells[make_ref(r, c)] = {"v": str(value[0]), "fmt": value[1]}
            else:
                cells[make_ref(r, c)] = {"v": str(value)}
    sheet = _empty_sheet(name)
    sheet.update({"cells": cells, "col_widths": widths,
                  "rows": max(DEFAULT_ROWS, len(rows) + 10),
                  "cols": max([DEFAULT_COLS, *(len(r) for r in rows)]),
                  "freeze_rows": freeze_rows, "charts": charts or []})
    return normalize_workbook({"sangam_sheet": 1, "sheets": [sheet]})


def spreadsheet_template(name: str) -> dict:
    """Ready-made sheets for daily use — plain, editable, no AI."""
    if name == "budget":
        rows = [["Item", "Amount (₹)", "Notes"],
                ["Rent / home", "", ""], ["Food", "", ""],
                ["Travel", "", ""], ["Bills (phone, light, water)", "", ""],
                ["Study / work", "", ""], ["Savings", "", ""],
                ["Other", "", ""],
                ["Total", ("=SUM(B2:B8)", "currency"), ""]]
        return _template_sheet(
            "Monthly budget", rows, {"A": 240, "B": 140, "C": 220},
            charts=[{"id": "budget-chart", "kind": "pie",
                     "title": "Where the money goes", "range": "A1:B8"}])
    if name == "marks":
        rows = [["Student", "Maths", "Science", "English", "Total",
                 "Average %", "Grade"]]
        for i in range(2, 12):
            rows.append([f"Student {i - 1}", "", "", "",
                         f"=IF(COUNT(B{i}:D{i})=0,\"\",SUM(B{i}:D{i}))",
                         (f"=IF(COUNT(B{i}:D{i})=0,\"\",E{i}/3)", "number"),
                         f"=IF(F{i}=\"\",\"\",IF(F{i}>=90,\"A\","
                         f"IF(F{i}>=75,\"B\",IF(F{i}>=60,\"C\","
                         f"IF(F{i}>=40,\"D\",\"Needs work\")))))"])
        rows.append(["Class average", "=IFERROR(AVERAGE(B2:B11),\"\")",
                     "=IFERROR(AVERAGE(C2:C11),\"\")",
                     "=IFERROR(AVERAGE(D2:D11),\"\")",
                     "=IFERROR(AVERAGE(E2:E11),\"\")",
                     ("=IFERROR(AVERAGE(F2:F11),\"\")", "number"), ""])
        return _template_sheet(
            "Marks sheet", rows,
            {"A": 200, "B": 100, "C": 100, "D": 100, "E": 100,
             "F": 100, "G": 130},
            charts=[{"id": "marks-chart", "kind": "bar",
                     "title": "Total marks", "range": "A1:E11"},
                    {"id": "marks-subjects", "kind": "bar",
                     "title": "Subject marks", "range": "A1:D11",
                     "multi": True}])
    if name == "inventory":
        rows = [["Item", "Quantity", "Price each (₹)", "Value (₹)",
                 "Stock note"]]
        for i, item in enumerate(
                ["Notebook", "Pen", "Rice (kg)", "Oil (litre)", "Soap"], 2):
            rows.append([item, "", ("", "currency"),
                         (f"=IF(OR(B{i}=\"\",C{i}=\"\"),\"\",B{i}*C{i})",
                          "currency"),
                         f"=IF(B{i}=\"\",\"\",IF(B{i}<=5,\"Order soon\",\"OK\"))"])
        for i in range(7, 12):
            rows.append(["", "", ("", "currency"),
                         (f"=IF(OR(B{i}=\"\",C{i}=\"\"),\"\",B{i}*C{i})",
                          "currency"),
                         f"=IF(B{i}=\"\",\"\",IF(B{i}<=5,\"Order soon\",\"OK\"))"])
        rows.append(["Total value", "", "", ("=SUM(D2:D11)", "currency"), ""])
        return _template_sheet(
            "Inventory", rows,
            {"A": 220, "B": 110, "C": 140, "D": 140, "E": 130})
    raise SpreadsheetError(
        "Choose a template: budget, marks or inventory.")


TEMPLATE_NAMES = ("budget", "marks", "inventory")


# ------------------------------------------------------------- import/export
def import_csv(data: bytes, sheet_name: str = "Sheet1") -> dict:  # noqa: PLR0912 — one branch per encoding/cap shape
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise SpreadsheetError(
            "That file does not look like a CSV file. "
            "Nothing was imported.")
    data = bytes(data)
    if len(data) > MAX_IMPORT_BYTES:
        raise SpreadsheetError(
            "That file is larger than 5 MB — split it and import again.")
    # Excel's "Unicode text" save is UTF-16 with a BOM and older
    # Windows files are cp1252 (smart quotes, dashes, €) — both used
    # to import as garbage or control characters (P23-OFFICE, the
    # same decoding document extraction already used).
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    # P51B119-F: a damaged/binary file renamed .csv used to import
    # with success, NUL and control bytes kept in cells (the media
    # import defect, sheet form); a picture renamed .csv was refused
    # with a misleading "field may be too long". Real CSV text never
    # holds NUL, in any of the encodings above.
    if "\x00" in text:
        raise SpreadsheetError(
            "That file does not look like a CSV file. "
            "Nothing was imported.")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    # Streamed, with honest caps (P10-STRESS): a file past the sheet
    # limits is refused, never silently truncated, and a field past
    # the csv module's own limit is a readable error, not a crash.
    cells = {}
    row_count = col_count = 0
    try:
        for r, row in enumerate(csv.reader(io.StringIO(text), dialect), 1):
            if r > MAX_ROWS:
                if any(value != "" for value in row):
                    raise SpreadsheetError(
                        f"This file has more than {MAX_ROWS:,} rows — "
                        "split it and import again.")
                continue
            if len(row) > MAX_COLS and any(
                    value != "" for value in row[MAX_COLS:]):
                raise SpreadsheetError(
                    f"This file has more than {MAX_COLS} columns.")
            row_count = r
            col_count = max(col_count, len(row))
            for c, value in enumerate(row[:MAX_COLS], 1):
                if value != "":
                    cells[make_ref(r, c)] = {"v": value}
                    if len(cells) > MAX_CELLS_PER_SHEET:
                        raise SpreadsheetError(
                            "This file has too many filled cells to import.")
    except csv.Error as exc:
        raise SpreadsheetError(
            "That CSV file could not be read. A very long field "
            "may be the cause — split very long text and import "
            "again. Nothing was imported.") from exc
    sheet = _empty_sheet(_clean_sheet_name(sheet_name, "Sheet1"))
    sheet["cells"] = cells
    sheet["rows"] = max(DEFAULT_ROWS, row_count)
    sheet["cols"] = max(DEFAULT_COLS, col_count)
    return normalize_workbook({"sangam_sheet": 1, "sheets": [sheet]})


def _csv_safe(text: str) -> str:
    # A computed text cell starting with = + - @ (after any leading
    # blanks, which spreadsheet apps skip) could be read as a formula
    # by other spreadsheet apps; the apostrophe keeps it text.
    # (P11-STRESS: "=" itself and blank-prefixed forms were missing.)
    stripped = text.lstrip(" \t\r\n")
    return "'" + text if stripped[:1] in ("=", "+", "-", "@") else text


def export_csv(wb: dict, sheet_idx: int = 0) -> bytes:
    wb = normalize_workbook(wb)
    # P51B119-F: an out-of-range sheet raised raw IndexError and a
    # negative one silently exported the last sheet.
    sheet = _sheet_at(wb, sheet_idx)
    values = evaluate_workbook(wb)[sheet_idx]
    if not sheet["cells"]:
        return b""
    # Spilled values past the last filled cell are data too
    # (P32-OFFICE); the rectangle covers them.
    max_row = max(parse_ref(r)[0] for r in values)
    max_col = max(parse_ref(r)[1] for r in values)
    if max_row * max_col > MAX_EXPORT_GRID_CELLS:
        raise SpreadsheetError(
            "This sheet's filled cells span too wide an area to "
            "export as CSV in one file; export as Excel instead.")
    buf = io.StringIO()
    writer = csv.writer(buf)
    for row in range(1, max_row + 1):
        line = []
        for col in range(1, max_col + 1):
            ref = make_ref(row, col)
            value = values.get(ref)
            fmt = sheet["cells"].get(ref, {}).get("fmt", "general")
            text = format_value(value, fmt) if fmt != "general" else _to_text(value)
            # FIX24-BACKEND: the formula guard ran on the
            # formatted text, so every negative amount exported
            # as "'-500" text that Excel sums skip (the XLSX
            # defect fixed in FIX23, still live in CSV). Guard
            # only text values; a numeric/date value formatted
            # for display is not a formula. A text value under
            # a numeric format that formatted as a number is
            # likewise a number now, not a formula shape.
            if isinstance(value, str) and not (
                    fmt in ("number", "currency", "percent")
                    and re.fullmatch(
                        r"-?₹?[\d,]+(\.\d+)?%?", text.strip())):
                text = _csv_safe(text)
            line.append(text)
        writer.writerow(line)
    return buf.getvalue().encode("utf-8")


_XLSX_FORMATS = {"currency": "₹#,##0.00", "number": "#,##0.00",
                 "percent": "0.00%", "date": "dd mmm yyyy"}


def export_notes(wb: dict, fmt: str) -> list[str]:  # noqa: PLR0912,PLR0915 — one branch per format/limit
    """Plain-language fragments naming what an export format cannot
    carry (P24-OFFICE) — never a silent drop. Excel/ODS carry the
    layout and rules, so only their real limits are named."""
    # RAH judge: unsafe cell links (javascript:/data:/file:)
    # were dropped by normalisation with no word in the note.
    raw_unsafe_link = any(
        isinstance(cell, dict) and cell.get("link")
        and not _SAFE_LINK_RE.match(str(cell["link"]).strip())
        for sheet in (wb.get("sheets") or [])
        if isinstance(sheet, dict)
        for cell in (sheet.get("cells") or {}).values())
    wb = normalize_workbook(wb)
    notes: list[str] = []
    sheets = wb["sheets"]
    if fmt in ("csv", "html", "txt", "md"):
        label = {"csv": "this CSV", "html": "this HTML file",
                 "txt": "this text file",
                 "md": "this Markdown file"}[fmt]
        # Round W-C: the kept sheet is the one being viewed
        # (active), matching the rows actually exported.
        active = wb.get("active", 0)
        sheet = sheets[active]
        if len(sheets) > 1:
            which = ("only the first sheet" if active == 0 else
                     "only the sheet you were viewing")
            notes.append(f"{which} ('{sheet.get('name') or 'Sheet1'}') "
                         f"is in {label}")
        cells = sheet["cells"].values()
        # RAH-D: HTML/Markdown keep cell links as real links
        # now; only the plain grids still lose them.
        if fmt in ("csv", "txt") and any(c.get("link") for c in cells):
            notes.append(f"cell links are not in {label}")
        if fmt in ("html", "md") and raw_unsafe_link:
            notes.append(
                "cell links that are not web or mail links are "
                f"not included in {label}")
        if any(c.get("note") for c in cells):
            notes.append(f"cell notes are not in {label}")
        if sheet.get("merges"):
            notes.append(f"merged cells are not in {label} "
                         "(the value stays in the top-left cell)")
        if sheet.get("hidden_rows") or sheet.get("hidden_cols"):
            notes.append(f"hidden rows and columns are shown in "
                         f"{label}, not hidden")
        if sheet.get("validations"):
            notes.append("checking rules (data validation) are not "
                         f"in {label}")
        if sheet.get("conditional"):
            notes.append("highlight rules (conditional formatting) "
                         f"are not in {label}")
        # RAE-I: a chart vanished silently in the plain-grid
        # formats (HTML draws it, so it is not named there).
        if sheet.get("charts") and fmt != "html":
            notes.append(f"the chart is not in {label} "
                         "(the numbers behind it are)")
        return notes
    if fmt in ("xlsx", "ods") and raw_unsafe_link:
        notes.append(
            "cell links that are not web or mail links are "
            "not included in this file")
    if fmt == "xlsx":
        covered_values = 0
        comma_lists = 0
        newer_icons = 0
        for sheet in sheets:
            for area in sheet.get("merges") or []:
                r1, c1, r2, c2 = _range_bounds(area)
                for r in range(r1, r2 + 1):
                    for c in range(c1, c2 + 1):
                        if (r, c) == (r1, c1):
                            continue
                        cell = sheet["cells"].get(make_ref(r, c))
                        if cell and cell.get("v"):
                            covered_values += 1
            for rule in sheet.get("validations") or []:
                if rule["kind"] == "list" \
                        and rule.get("source") != "range" \
                        and any("," in v or '"' in v
                                for v in rule["values"]):
                    comma_lists += 1
            for rule in sheet.get("conditional") or []:
                # A data bar's negative colour, axis and fading
                # ride Excel's x14 extension (P29-OFFICE), so
                # they are carried, not named here.
                # An icon set Sangam does not know has no spelling
                # its writer can emit (newer Excel sets ride the
                # x14 extension since P28-OFFICE).
                if rule["kind"] == "icon_set" and \
                        rule.get("icon_set") not in ICON_SETS:
                    newer_icons += 1
        if covered_values:
            notes.append(
                f"{covered_values} value(s) sat inside merged "
                "cells, where only the top-left value shows, so "
                "they were not carried into this Excel file")
        if comma_lists:
            notes.append(
                "a choice-list rule has choices with commas, which "
                "Excel lists cannot hold, so that rule was not "
                "carried into this Excel file — export as ODS to "
                "keep it")
        if newer_icons:
            notes.append(
                "an icon set Sangam does not know is not in this "
                "Excel file — export as ODS to keep it")
        if _points_to_another_file(sheets):
            notes.append(
                "a formula points to another file, which "
                "Sangam does not open — it shows #REF! here "
                "and only works where that file is present")
        dropped = [entry["name"] for entry in wb.get("names") or []
                   if not _name_exportable(entry["ref"])]
        if dropped:
            notes.append(
                f"the named range {dropped[0]} could not be "
                "carried into this Excel file because its "
                "formula could not be read")
        return notes
    if fmt == "ods":
        # P30/P31/P32-OFFICE: LibreOffice (24.2, verified)
        # cannot calculate XLOOKUP, the dynamic-array family
        # or LET from an ODS file yet; the formula is written
        # and Sangam/Excel read it, but name it.
        texts = [cell.get("v", "") for sheet in sheets
                 for cell in sheet["cells"].values()]
        texts += [entry["ref"] for entry in wb.get("names") or []]
        found = sorted({
            match.group(1).upper()
            for text in texts
            for match in re.finditer(
                r"(?i)\b(XLOOKUP|MAXIFS|MINIFS|SORT|SORTBY|"
                r"UNIQUE|FILTER|SEQUENCE|TAKE|DROP|HSTACK|"
                r"VSTACK|TOCOL|TOROW|LET|LAMBDA|ISOMITTED|MAP|"
                r"REDUCE|SCAN|BYROW|BYCOL|MAKEARRAY|XMATCH|"
                r"TEXTBEFORE|TEXTAFTER|CHOOSECOLS|CHOOSEROWS|"
                r"WRAPROWS|WRAPCOLS|TEXTSPLIT|REGEXTEST|"
                r"REGEXEXTRACT|REGEXREPLACE|RANDARRAY|"
                r"ARRAYTOTEXT|VALUETOTEXT|EXPAND|PHONETIC|"
                r"GROUPBY|PIVOTBY|PERCENTOF|TRIMRANGE|"
                r"NUMBERSTRING)\s*\(",
                text)})
        if found:
            joined = " and ".join(found)
            notes.append(
                f"{joined} formulas are in this ODS file, "
                "but LibreOffice may show them as #NAME? — "
                f"export as Excel for {joined} there")
        dropped = [entry["name"] for entry in wb.get("names") or []
                   if not _name_exportable(entry["ref"])]
        if dropped:
            notes.append(
                f"the named range {dropped[0]} could not be "
                "carried into this ODS file because its "
                "formula could not be read")
        # A hidden name pointing at cells stays hidden in ODS
        # (P35-OFFICE); a hidden name holding a formula or a
        # value has no hidden spelling LibreOffice reads, so
        # it will show in its name lists — named, not silent.
        shown = []
        for entry in wb.get("names") or []:
            if not entry.get("hidden"):
                continue
            try:
                node = _parse_formula(_name_ref_formula(entry["ref"]))
            except _CellError:
                continue
            if node[0] not in ("ref", "range"):
                shown.append(entry["name"])
        if shown:
            notes.append(
                f"the hidden named range {shown[0]} holds a "
                "formula, so it will show in LibreOffice's "
                "name lists in this ODS file — export as "
                "Excel to keep it hidden")
        if _points_to_another_file(sheets):
            notes.append(
                "a formula points to another file, which "
                "Sangam does not open — it shows #REF! here "
                "and only works where that file is present")
    return notes


def _points_to_another_file(sheets) -> bool:
    """A formula reaching outside this workbook (P31-OFFICE):
    an external reference or an INDIRECT naming a file/URL.
    Sangam refuses both with #REF!; exports name it plainly."""
    for sheet in sheets:
        for cell in sheet["cells"].values():
            raw = cell.get("v", "")
            if re.search(r'(?i)INDIRECT\s*\(\s*"[^"]*(\[|://)',
                         raw) or re.search(
                             r"'\[[^\]]+\][^']*'!"
                             r"|\[[^\]]+\][A-Za-z_][\w.]*!", raw):
                return True
    return False


def _chart_layout(wb: dict, sheet_idx: int, chart: dict,
                  values: dict) -> dict:
    """Which columns a chart plots, shared by the Excel and ODS
    exporters so the two files can never draw different charts."""
    data_info = chart_data(wb, sheet_idx, chart)
    # The resolved range (a named chart follows its name,
    # P33-OFFICE), on the sheet those cells live on.
    source_idx = data_info.get("source_sheet_idx", sheet_idx)
    if source_idx != sheet_idx:
        values = evaluate_workbook(wb)[source_idx]
    start, _, end = data_info["range"].partition(":")
    r1, c1 = parse_ref(start)
    r2, c2 = parse_ref(end)
    multi = data_info["multi"]
    picked = chart.get("cols") if chart["kind"] != "pie" else None
    if picked:
        series_cols = picked
    elif multi:
        series_cols = list(range(c1 + 1,
                                 min(c2, c1 + MAX_CHART_SERIES) + 1))
    else:
        series_cols = [c2]
    return {"data": data_info, "source_idx": source_idx,
            "r1": r1, "c1": c1, "r2": r2, "c2": c2,
            "multi": multi, "picked": picked,
            "series_cols": series_cols,
            "heading": _chart_heading(values, r1, series_cols,
                                      multi or bool(picked))}


# Excel operator spellings <-> Sangam's (P24-OFFICE).
_XLSX_OPERATORS = {
    "equal": "equal", "not_equal": "notEqual",
    "greater_than": "greaterThan",
    "greater_than_or_equal": "greaterThanOrEqual",
    "less_than": "lessThan",
    "less_than_or_equal": "lessThanOrEqual",
    "between": "between", "not_between": "notBetween",
}
_OPERATORS_FROM_XLSX = {v: k for k, v in _XLSX_OPERATORS.items()}
_XLSX_VALIDATION_KINDS = {
    "list": "list", "whole": "whole", "decimal": "decimal",
    "date": "date", "time": "time", "text_length": "textLength",
    "custom": "custom",
}
_VALIDATION_KINDS_FROM_XLSX = {v: k for k, v in
                               _XLSX_VALIDATION_KINDS.items()}


def _xlsx_write_validations(ws, sheet: dict) -> None:
    from openpyxl.worksheet.datavalidation import (  # noqa: PLC0415
        DataValidation,
    )
    for rule in sheet.get("validations") or []:
        values = rule["values"]
        if rule["kind"] == "list" \
                and rule.get("source") not in ("range", "name"):
            if any("," in v or '"' in v for v in values):
                continue  # Excel lists cannot hold commas/quotes;
                # the export note names this (document_export)
            formula1 = '"' + ",".join(values) + '"'
            formula2 = None
        elif not values:
            # Excel needs bounds; use ones no real value crosses.
            formula1, formula2 = {
                "date": ("1900-01-01", "9999-12-31"),
                "time": ("00:00", "23:59"),
                "text_length": ("0", "32767"),
            }.get(rule["kind"], ("-999999999999", "999999999999"))
            rule = {**rule, "operator": "between"}  # noqa: PLW2901 — local copy, loop list untouched
        else:
            formula1 = values[0]
            formula2 = values[1] if len(values) > 1 else None
            if rule["kind"] == "custom" \
                    and formula1.startswith("="):
                # A custom rule is a formula: Excel's stored
                # spelling, like a cell (P35-OFFICE).
                formula1 = _xlsx_formula(formula1)
        dv = DataValidation(
            type=_XLSX_VALIDATION_KINDS[rule["kind"]],
            operator=_XLSX_OPERATORS.get(rule.get("operator") or ""),
            formula1=formula1, formula2=formula2,
            allow_blank=rule.get("allow_blank") is not False,
            showDropDown=False,
            promptTitle=rule.get("prompt_title"),
            prompt=rule.get("prompt"),
            errorTitle=rule.get("error_title"),
            error=rule.get("error"),
            errorStyle=rule.get("error_style") or "stop",
            showInputMessage=bool(rule.get("prompt")),
            showErrorMessage=bool(rule.get("error"))
            or rule.get("error_style") in ("warning",
                                           "information"))
        ws.add_data_validation(dv)
        dv.add(rule["range"])


def _xlsx_dxf(rule: dict):
    from openpyxl.styles import Font, PatternFill  # noqa: PLC0415
    from openpyxl.styles.differential import (  # noqa: PLC0415
        DifferentialStyle,
    )
    fill = PatternFill("solid", fgColor=rule["fill"][1:]) \
        if rule.get("fill") else None
    font = None
    if rule.get("font") or rule.get("bold") or rule.get("italic"):
        font = Font(color=rule["font"][1:] if rule.get("font") else None,
                    bold=bool(rule.get("bold")),
                    italic=bool(rule.get("italic")))
    return DifferentialStyle(fill=fill, font=font)


def _xlsx_cfvo(bound: dict):
    from openpyxl.formatting.rule import FormatObject  # noqa: PLC0415
    value = bound.get("value")
    if bound["type"] in ("num", "percent", "percentile") \
            and value is not None:
        number = _agg_number(value)
        value = number if number is not None else value
    return FormatObject(type=bound["type"], val=value,
                        gte=False if bound.get("gte") is False
                        else None)


def _xlsx_write_conditional(ws, sheet: dict) -> None:  # noqa: PLR0912 — one branch per rule kind
    from openpyxl.formatting.rule import (  # noqa: PLC0415
        ColorScale,
        DataBar,
        IconSet,
        Rule,
    )
    from openpyxl.styles.colors import Color  # noqa: PLC0415
    for rule in sheet.get("conditional") or []:
        dxf = _xlsx_dxf(rule)
        top_left = rule["range"].partition(":")[0]
        if rule["kind"] == "colour_scale":
            xl_rule = Rule(type="colorScale", colorScale=ColorScale(
                cfvo=[_xlsx_cfvo(stop) for stop in rule["stops"]],
                color=[Color(rgb="FF" + stop["colour"][1:].upper())
                       for stop in rule["stops"]]))
        elif rule["kind"] == "data_bar":
            xl_rule = Rule(type="dataBar", dataBar=DataBar(
                minLength=rule.get("min_length"),
                maxLength=rule.get("max_length"),
                showValue=rule.get("show_value") is not False,
                cfvo=[_xlsx_cfvo(rule["min"]),
                      _xlsx_cfvo(rule["max"])],
                color=Color(rgb="FF" + rule["colour"][1:].upper())))
        elif rule["kind"] == "icon_set":
            if rule["icon_set"] not in ICON_SETS \
                    or rule["icon_set"] in X14_ICON_SETS:
                # Unknown sets are named in the export note;
                # newer Excel sets are written as the x14
                # extension after the save (P28-OFFICE).
                continue
            xl_rule = Rule(type="iconSet", iconSet=IconSet(
                iconSet=rule["icon_set"],
                showValue=rule.get("show_value") is not False,
                reverse=bool(rule.get("reverse")),
                cfvo=[_xlsx_cfvo(t) for t in rule["thresholds"]]))
        elif rule["kind"] == "top10":
            xl_rule = Rule(type="top10", rank=rule["rank"],
                           percent=bool(rule.get("percent")),
                           bottom=bool(rule.get("bottom")), dxf=dxf)
        elif rule["kind"] == "average":
            xl_rule = Rule(type="aboveAverage",
                           aboveAverage=bool(rule["above"]),
                           equalAverage=bool(rule.get("equal")),
                           stdDev=rule.get("std_dev"), dxf=dxf)
        elif rule["kind"] == "cell_is":
            xl_rule = Rule(
                type="cellIs",
                operator=_XLSX_OPERATORS.get(
                    rule.get("operator") or "equal"),
                formula=list(rule["values"][:2]), dxf=dxf)
        elif rule["kind"] == "formula":
            # Excel's stored spelling, like a cell (P35-OFFICE).
            text = rule["values"][0]
            xl_rule = Rule(type="expression",
                           formula=[_xlsx_formula(text)
                                    if text.startswith("=")
                                    else text], dxf=dxf)
        elif rule["kind"] == "text":
            text = rule["values"][0].replace('"', '""')
            operator = rule.get("operator") or "contains"
            xl_operator = {"contains": "containsText",
                           "not_contains": "notContainsText",
                           "begins_with": "beginsWith",
                           "ends_with": "endsWith"}[operator]
            search = f'SEARCH("{text}",{top_left})'
            formula = {
                "contains": f"NOT(ISERROR({search}))",
                "not_contains": f"ISERROR({search})",
                "begins_with": f'{search}=1',
                "ends_with": f'RIGHT({top_left},LEN("{text}"))="{text}"',
            }[operator]
            xl_rule = Rule(type=xl_operator, operator=xl_operator,
                           text=rule["values"][0], formula=[formula],
                           dxf=dxf)
        else:  # duplicate / unique
            xl_rule = Rule(
                type="duplicateValues" if rule["kind"] == "duplicate"
                else "uniqueValues", dxf=dxf)
        if rule.get("stop_if_true"):
            xl_rule.stopIfTrue = True
        with contextlib.suppress(Exception):
            ws.conditional_formatting.add(rule["range"], xl_rule)

def _xlsx_add_x14(data: bytes, wb: dict) -> bytes:  # noqa: PLR0915 — icon and data-bar blocks in one pass
    """Excel's x14 conditional-formatting extension into the
    saved XLSX — the spelling LibreOffice writes. Newer icon
    sets (3Stars/3Triangles/5Boxes, P28-OFFICE) live only there,
    and a data bar's negative colour, axis and fading
    (gradient) detail too (P29-OFFICE): the standard dataBar
    rule stays as the fallback every reader sees, its extLst id
    points at the x14 rule carrying the detail. openpyxl cannot
    emit either, so the sheet XML is finished by hand: standard
    rules are renumbered to their authored priority and the x14
    icon rules slot in at theirs. A workbook with neither is
    returned byte-identical."""
    import uuid  # noqa: PLC0415 — only this writer needs it
    import zipfile  # noqa: PLC0415 — lazy, like the other XLSX code
    from xml.sax.saxutils import escape as xml_escape  # noqa: PLC0415

    def cfvo_xml(bound: dict) -> str:
        gte = ' gte="0"' if bound.get("gte") is False else ""
        value = xml_escape(str(bound.get("value") or "0"))
        return (f'<x14:cfvo type="{bound["type"]}"{gte}>'
                f"<xm:f>{value}</xm:f></x14:cfvo>")

    per_sheet: dict[str, tuple[dict[int, int], str, dict]] = {}
    for sheet_idx, sheet in enumerate(wb["sheets"]):
        rules = sheet.get("conditional") or []
        x14_icons = [(index, rule) for index, rule in enumerate(rules)
                     if rule["kind"] == "icon_set"
                     and rule.get("icon_set") in X14_ICON_SETS]
        bars = [(index, rule) for index, rule in enumerate(rules)
                if rule["kind"] == "data_bar"]
        if not x14_icons and not bars:
            continue
        # openpyxl numbered the standard rules it wrote 1..N in
        # authored order; map each back to its authored priority.
        standard = [index for index, rule in enumerate(rules)
                    if not (rule["kind"] == "icon_set"
                            and rule.get("icon_set")
                            not in ICON_SETS)
                    and not (rule["kind"] == "icon_set"
                             and rule.get("icon_set")
                             in X14_ICON_SETS)]
        renumber = {old + 1: index + 1
                    for old, index in enumerate(standard)}
        blocks = []
        for index, rule in x14_icons:
            guid = uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"sangam-icon-{sheet['name']}-{index}-"
                f"{rule['range']}-{rule['icon_set']}")
            stop = (' stopIfTrue="1"' if rule.get("stop_if_true")
                    else "")
            blocks.append(
                '<x14:conditionalFormatting '
                'xmlns:xm="http://schemas.microsoft.com/office/'
                'excel/2006/main">'
                f'<x14:cfRule type="iconSet" priority="{index + 1}"'
                f'{stop} id="{{{str(guid).upper()}}}">'
                f'<x14:iconSet iconSet="{rule["icon_set"]}" '
                f'reverse="{1 if rule.get("reverse") else 0}" '
                'showValue="'
                f'{0 if rule.get("show_value") is False else 1}">'
                + "".join(cfvo_xml(bound)
                          for bound in rule["thresholds"])
                + "</x14:iconSet></x14:cfRule>"
                f"<xm:sqref>{xml_escape(rule['range'])}</xm:sqref>"
                "</x14:conditionalFormatting>")
        bar_ids: dict[int, str] = {}
        for index, rule in bars:
            guid = str(uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"sangam-bar-{sheet['name']}-{index}-"
                f"{rule['range']}")).upper()
            bar_ids[index + 1] = guid
            attrs = ""
            if rule.get("min_length") is not None:
                attrs += f' minLength="{rule["min_length"]}"'
            if rule.get("max_length") is not None:
                attrs += f' maxLength="{rule["max_length"]}"'
            attrs += (' axisPosition="'
                      + (rule.get("axis_position") or "none") + '"')
            attrs += (' gradient="'
                      + ("1" if rule.get("gradient") else "0") + '"')
            colours = ('<x14:fillColor rgb="FF'
                       + rule["colour"][1:].upper() + '"/>')
            if rule.get("negative_colour"):
                colours += ('<x14:negativeFillColor rgb="FF'
                            + rule["negative_colour"][1:].upper()
                            + '"/>')
            if rule.get("axis_colour"):
                colours += ('<x14:axisColor rgb="FF'
                            + rule["axis_colour"][1:].upper()
                            + '"/>')
            blocks.append(
                '<x14:conditionalFormatting '
                'xmlns:xm="http://schemas.microsoft.com/office/'
                'excel/2006/main">'
                f'<x14:cfRule type="dataBar" id="{{{guid}}}">'
                f"<x14:dataBar{attrs}>"
                + cfvo_xml(rule["min"]) + cfvo_xml(rule["max"])
                + colours
                + "</x14:dataBar></x14:cfRule>"
                f"<xm:sqref>{xml_escape(rule['range'])}</xm:sqref>"
                "</x14:conditionalFormatting>")
        ext = ('<extLst><ext xmlns:x14="http://schemas.microsoft'
               '.com/office/spreadsheetml/2009/9/main" '
               'uri="{78C0D931-6437-407d-A8EE-F0AAD7539E65}">'
               "<x14:conditionalFormattings>"
               + "".join(blocks)
               + "</x14:conditionalFormattings></ext></extLst>")
        per_sheet[f"xl/worksheets/sheet{sheet_idx + 1}.xml"] = (
            renumber, ext, bar_ids)
    if not per_sheet:
        return data
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, \
            zipfile.ZipFile(out, "w",
                            zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            payload = source.read(info.filename)
            if info.filename in per_sheet:
                renumber, ext, bar_ids = per_sheet[info.filename]
                text = payload.decode("utf-8")
                text = re.sub(
                    r'(<cfRule[^>]* priority=")(\d+)(")',
                    lambda match, renumber=renumber: match.group(1)
                    + str(renumber.get(
                        int(match.group(2)),
                        int(match.group(2)))) + match.group(3),
                    text)

                def link_bar(match, bar_ids=bar_ids):
                    priority = int(match.group(2))
                    guid = bar_ids.get(priority)
                    if guid is None:
                        return match.group(0)
                    return (match.group(1)
                            + '<extLst><ext '
                            'xmlns:x14="http://schemas.microsoft'
                            '.com/office/spreadsheetml/2009/9/main" '
                            'uri="{B025F937-C7B1-47D3-B67F-'
                            'A62EFF666E3E}">'
                            f"<x14:id>{{{guid}}}</x14:id>"
                            "</ext></extLst></cfRule>")

                # Each standard dataBar rule points at its x14
                # twin by id, as LibreOffice and Excel write it.
                text = re.sub(
                    r'(<cfRule[^>]*type="dataBar"[^>]*'
                    r'priority="(\d+)"[^>]*>.*?)</cfRule>',
                    link_bar, text, flags=re.DOTALL)
                text = text.replace("</worksheet>",
                                    ext + "</worksheet>", 1)
                payload = text.encode("utf-8")
            target.writestr(info, payload)
    return out.getvalue()


# P30-OFFICE: functions Excel added after the 2007 format are
# stored with an _xlfn. prefix; written bare, Excel repairs the
# file or shows #NAME?. Imported formulas may already carry it.
_XLFN_FUNCTIONS = frozenset({
    "XLOOKUP", "TEXTJOIN", "CONCAT", "MAXIFS", "MINIFS", "IFS",
    "IFNA", "SWITCH",
    # P32/P33-OFFICE: LET and LAMBDA evaluate in Sangam and
    # Excel (LibreOffice 24.2 preserves the spelling but
    # cannot calculate them yet — verified Err:509); the
    # _xlfn. spelling is what Excel stores.
    "LET", "LAMBDA", "ISOMITTED",
    # P34-OFFICE: the helper family rides the same spelling.
    "MAP", "REDUCE", "SCAN", "BYROW", "BYCOL", "MAKEARRAY",
    # P36-OFFICE: verified against LibreOffice 24.2.7.2 —
    # written bare these read #NAME? there, with _xlfn.
    # XOR/ISOWEEKNUM/DAYS calculate and the rest are at
    # least preserved for Excel/Sangam.
    "XOR", "ISOWEEKNUM", "DAYS", "XMATCH", "TEXTBEFORE",
    "TEXTAFTER", "CHOOSECOLS", "CHOOSEROWS", "WRAPROWS",
    "WRAPCOLS",
    # P37-OFFICE: verified against LibreOffice 24.2.7.2 —
    # the dotted family, TEXTSPLIT, REGEX* and the .INTL
    # pair calculate or are preserved under _xlfn. there
    # and read #NAME? written bare; YEARFRAC/RAND/
    # RANDBETWEEN are old enough to ride bare.
    "STDEV.S", "STDEV.P", "VAR.S", "VAR.P", "MODE.SNGL",
    "MODE.MULT", "RANK.EQ", "RANK.AVG", "PERCENTILE.INC",
    "PERCENTILE.EXC", "QUARTILE.INC", "QUARTILE.EXC",
    "CEILING.MATH", "FLOOR.MATH", "CEILING.PRECISE",
    "FLOOR.PRECISE", "ISO.CEILING", "NETWORKDAYS.INTL",
    "WORKDAY.INTL", "TEXTSPLIT", "REGEXTEST",
    "REGEXEXTRACT", "REGEXREPLACE",
    # P39-OFFICE: verified against LibreOffice 24.2.7.2
    # — bare these read #NAME? there, with _xlfn. they
    # calculate; the rest of the P39 tail is old enough
    # to ride bare.
    "SKEW.P", "PERCENTRANK.INC", "PERCENTRANK.EXC",
    "PDURATION", "RRI",
    # P40-OFFICE: verified against LibreOffice 24.2.7.2
    # — bare these read #NAME? there, with _xlfn. they
    # calculate; the rest of the P40 family is old
    # enough to ride bare.
    "FORECAST.LINEAR", "COVARIANCE.P", "COVARIANCE.S",
    "SEC", "CSC", "COT", "SECH", "CSCH", "COTH", "ACOT",
    "ACOTH", "COMBINA", "PERMUTATIONA", "ARABIC", "BASE",
    "DECIMAL", "BITAND", "BITOR", "BITXOR", "BITLSHIFT",
    "BITRSHIFT", "UNICHAR", "UNICODE",
    # P41-OFFICE: verified against LibreOffice 24.2.7.2
    # — bare these read #NAME? there, with _xlfn. they
    # calculate (BINOM.DIST.RANGE is preserved only;
    # LibreOffice cannot calculate it yet). The legacy
    # spellings, ERF/ERFC, DOLLAR/FIXED and GAMMALN are
    # old enough to ride bare.
    "NORM.DIST", "NORM.S.DIST", "NORM.INV", "NORM.S.INV",
    "LOGNORM.DIST", "LOGNORM.INV", "T.DIST", "T.DIST.RT",
    "T.DIST.2T", "T.INV", "T.INV.2T", "CHISQ.DIST",
    "CHISQ.DIST.RT", "CHISQ.INV", "CHISQ.INV.RT", "F.DIST",
    "F.DIST.RT", "F.INV", "F.INV.RT", "BINOM.DIST",
    "BINOM.DIST.RANGE", "BINOM.INV", "POISSON.DIST",
    "EXPON.DIST", "GAMMA.DIST", "GAMMA.INV",
    "GAMMALN.PRECISE", "GAMMA", "BETA.DIST", "BETA.INV",
    "WEIBULL.DIST", "HYPGEOM.DIST", "NEGBINOM.DIST",
    "CONFIDENCE.NORM", "CONFIDENCE.T", "Z.TEST", "T.TEST",
    "CHISQ.TEST", "F.TEST", "ERF.PRECISE", "ERFC.PRECISE",
    # P43-OFFICE: AGGREGATE is Excel 2010 — bare it
    # reads #NAME? in LibreOffice, with _xlfn. it
    # calculates (verified).
    "AGGREGATE",
    # P46-OFFICE: NUMBERVALUE is Excel 2013 and
    # ARRAYTOTEXT/VALUETOTEXT are Excel 2021 —
    # _xlfn. in XLSX (verified: bare NUMBERVALUE
    # reads #NAME? in LibreOffice, _xlfn. calculates;
    # LibreOffice cannot calculate ARRAYTOTEXT/
    # VALUETOTEXT in any spelling yet). SUMX* are
    # pre-2007 and ride bare; RANDARRAY rides
    # _xlfn._xlws. below.
    "NUMBERVALUE", "ARRAYTOTEXT", "VALUETOTEXT",
    # P47-OFFICE: ENCODEURL is Excel 2013 — _xlfn.
    # in XLSX, where LibreOffice calculates it
    # (verified; bare reads #NAME?).
    # EXPAND rides _xlfn._xlws. below; the Bessel/
    # DELTA/GESTEP/FREQUENCY/REPLACE rest are
    # pre-2007 and ride bare.
    "ENCODEURL",
    # P48-OFFICE: ISFORMULA/FORMULATEXT/SHEET/SHEETS
    # are Excel 2013 — _xlfn. in XLSX, where
    # LibreOffice calculates them (verified; bare
    # reads #NAME?). HYPERLINK/AREAS are pre-2007
    # and ride bare.
    "ISFORMULA", "FORMULATEXT", "SHEET", "SHEETS",
    # P49-OFFICE: BAHTTEXT bare reads #NAME? in
    # LibreOffice, with _xlfn. it calculates
    # (verified); the byte/width nine and PHONETIC
    # ride bare.
    "BAHTTEXT",
    # P50-OFFICE: the aggregation family rides
    # _xlfn. in XLSX (LibreOffice 24.2 preserves it,
    # reads #NAME? — verified).
    "GROUPBY", "PIVOTBY", "PERCENTOF", "TRIMRANGE",
    # P51-OFFICE: GAUSS/PHI (Excel 2013) and the ETS
    # four (Excel 2016) ride _xlfn. in XLSX, where
    # LibreOffice calculates them (verified; bare
    # reads #NAME?); NUMBERSTRING rides _xlfn. too,
    # preserved there and read #NAME? (verified). The
    # legacy CONCATENATE/PEARSON/EUROCONVERT ride bare.
    "GAUSS", "PHI", "NUMBERSTRING", "FORECAST.ETS",
    # P51B102-F: legacy implicit intersection rides
    # _xlfn. in XLSX, as Excel stored it before @.
    "SINGLE",
    # P51B103-F: the spill operator's stored form.
    "ANCHORARRAY",
    "FORECAST.ETS.CONFINT", "FORECAST.ETS.SEASONALITY",
    "FORECAST.ETS.STAT",
    # P44-OFFICE: MUNIT is Excel 2013 — bare it
    # reads #NAME? in LibreOffice, with _xlfn. it
    # calculates (verified); the database/matrix
    # rest are pre-2007 and ride bare.
    "MUNIT",
})


def _name_exportable(ref: str) -> bool:
    """A defined name's expression can ride in a file: it
    parses, or it is a broken/external reference Excel itself
    stores (#REF!, [Book.xlsx]Sheet!A1). Anything else is
    named in the export note instead of breaking the file."""
    try:
        _parse_formula(_name_ref_formula(ref))
    except _CellError:
        return "#REF!" in ref or "]!" in ref or ref.startswith("[")
    return True
# P31-OFFICE: the dynamic-array family rides Excel's
# _xlfn._xlws. namespace in XLSX.
_XLWS_FUNCTIONS = frozenset({
    "SORT", "SORTBY", "UNIQUE", "FILTER", "SEQUENCE", "TAKE",
    "DROP", "HSTACK", "VSTACK", "TOCOL", "TOROW",
    # P46-OFFICE: RANDARRAY is a dynamic-array
    # function and rides the same namespace.
    "RANDARRAY",
    # P47-OFFICE: EXPAND is a dynamic-array
    # function and rides the same namespace.
    "EXPAND",
})


def _structured_to_plain(raw: str, wb: dict, sheet_idx: int,  # noqa: PLR0912 — one branch per token shape
                         current=None) -> str:
    """Structured references as plain ranges (P51B104-F):
    ODS has no structured spelling LibreOffice calculates
    (verified Err:508), and LibreOffice's own ODS save
    writes Sales[Qty] as [$Sheet1.$B$2:.$B$4] and @ this-row
    forms mangled — Sangam writes the plain range, with @
    resolved to this row's cell. Unknown tables/columns
    stay as written (cached value still rides)."""
    if not wb.get("tables") or not raw.startswith("="):
        return raw
    try:
        tokens = [t for t in _tokenize(raw[1:]) if t[0] != "end"]
    except _CellError:
        return raw
    ev = _Evaluator(wb)
    ev.current = current
    out, changed = [], False
    for i, (kind, text) in enumerate(tokens):
        node = None
        if kind == "tableref":
            if text.startswith("["):
                node = (None, text[1:-1])
            else:
                name, _, spec = text.partition("[")
                node = (name, spec[:-1])
        elif kind == "ident" and text.lower() in ev._tables \
                and (i + 1 >= len(tokens)
                     or tokens[i + 1] != ("op", "(")) \
                and (i == 0 or tokens[i - 1][0] != "sheet") \
                and ev._name_entry(None, text, sheet_idx)[1] is None:
            node = (text, None)
        if kind == "string":
            # INDIRECT("Sales[Qty]") rides ODS as the plain
            # range string LibreOffice can read.
            inner = text[1:-1].replace('""', '"')
            match = re.fullmatch(
                r"([^\W\d_][\w.]*)\[(.*)\]", inner, re.DOTALL)
            if match and match.group(1).lower() in ev._tables:
                try:
                    idx, r1, c1, r2, c2 = ev._table_bounds(
                        match.group(1), match.group(2), sheet_idx)
                except _CellError:
                    pass
                else:
                    sheet = wb["sheets"][idx]["name"]
                    plain = (f"{_quote_sheet_name(sheet)}!"
                             f"${col_to_letters(c1)}${r1}")
                    if (r1, c1) != (r2, c2):
                        plain += f":${col_to_letters(c2)}${r2}"
                    out.append('"' + plain.replace('"', '""') + '"')
                    changed = True
                    continue
        if node is None:
            out.append(text)
            continue
        try:
            idx, r1, c1, r2, c2 = ev._table_bounds(
                node[0], node[1], sheet_idx)
        except _CellError as exc:
            # Unknown table/column rides ODS as its error
            # literal, not a mangled structured spelling
            # that re-imports as a different error.
            out.append(exc.code)
            changed = True
            continue
        sheet = wb["sheets"][idx]["name"]
        start = f"${col_to_letters(c1)}${r1}"
        end = f"${col_to_letters(c2)}${r2}"
        out.append(f"{_quote_sheet_name(sheet)}!{start}"
                   + (f":{end}" if (r1, c1) != (r2, c2) else ""))
        changed = True
    return "=" + "".join(out) if changed else raw


def _xlsx_formula(raw: str) -> str:  # noqa: PLR0915 — binder, value and body scopes in one pass
    """A formula in Excel's stored spelling (P30/P35-OFFICE).

    Newer functions gain their ``_xlfn.`` prefix, and LET /
    LAMBDA variables gain Excel's ``_xlpm.`` prefix — the
    binder and every use of it, scope by scope, so a variable
    shadowing a defined name or an outer variable rewrites
    exactly where it is bound and nowhere else. String
    literals, sheet-qualified names and defined names are
    never touched; a formula already in Excel's spelling
    comes back unchanged (never ``_xlpm._xlpm.``).
    """
    if "~" in raw:
        # P51B105-F: a typed LibreOffice union SUM(A1~B2)
        # rides Excel's comma spelling in XLSX, never the
        # ~ Excel cannot read.
        from .document import wrap_bare_union  # noqa: PLC0415
        raw = wrap_bare_union(raw)
    try:
        tokens = [t for t in _tokenize(raw[1:]) if t[0] != "end"]
    except _CellError:
        return raw

    def bare(text: str) -> str:
        return text[6:] if text.lower().startswith("_xlpm.") \
            else text

    def binder(arg: list, optional_ok: bool) -> str | None:
        """The variable one LET/LAMBDA argument binds, if any."""
        if optional_ok and len(arg) == 3 \
                and arg[0] == ("op", "[") \
                and arg[2] == ("op", "]"):
            arg = arg[1:2]
        if len(arg) != 1 or arg[0][0] != "ident":
            return None
        name = bare(arg[0][1])
        if not _NAME_RE.match(name) or name.endswith(".") \
                or name.upper() in ("TRUE", "FALSE"):
            return None
        return name

    def split_args(segment: list,
                   start: int) -> tuple[list[list], int] | None:
        """(arguments, index past ')') for the '(' at start."""
        args, current, depth = [], [], 0
        for i in range(start, len(segment)):
            tok = segment[i]
            if tok in (("op", "("), ("op", "["), ("op", "{")):
                depth += 1
                if depth > 1:
                    current.append(tok)
            elif tok in (("op", ")"), ("op", "]"), ("op", "}")):
                depth -= 1
                if depth == 0:
                    args.append(current)
                    return args, i + 1
                current.append(tok)
            elif tok == ("op", ",") and depth == 1:
                args.append(current)
                current = []
            else:
                current.append(tok)
        return None

    def render(segment: list, bound: frozenset,
               depth: int) -> list[str]:
        out: list[str] = []
        i = 0
        while i < len(segment):
            kind, text = segment[i]
            nxt = segment[i + 1] if i + 1 < len(segment) else None
            prev = segment[i - 1] if i else None
            if kind == "sheet" and i + 2 < len(segment) \
                    and segment[i + 1][0] == "ref" \
                    and segment[i + 2] == ("op", "#"):
                # P51B103-F: Excel stores Data!A1# as
                # _xlfn.ANCHORARRAY(Data!A1); a literal #
                # in the stored formula is not Excel's
                # spelling and repairs/#NAME?s there.
                out.append(
                    f"_xlfn.ANCHORARRAY({text}"
                    f"{segment[i + 1][1]})")
                i += 3
                continue
            if kind == "ref" and nxt == ("op", "#"):
                out.append(f"_xlfn.ANCHORARRAY({text})")
                i += 2
                continue
            if kind != "ident" or (prev and prev[0] == "sheet"):
                out.append(text)
                i += 1
                continue
            upper = text.upper()
            for prefix in ("_XLFN._XLWS.", "_XLFN.",
                           "COM.MICROSOFT."):
                if upper.startswith(prefix):
                    upper = upper[len(prefix):]
                    break
            if upper in ("LET", "LAMBDA") \
                    and nxt == ("op", "(") and depth < 128:
                split = split_args(segment, i + 1)
                if split is not None:
                    args, past = split
                    out.append(f"_xlfn.{upper}(")
                    out.extend(render_call(
                        upper, args, bound, depth))
                    out.append(")")
                    i = past
                    continue
            if bare(text).lower() in bound:
                # A bound variable, called or read: Excel
                # stores both as _xlpm.name.
                out.append(f"_xlpm.{bare(text)}")
            elif nxt == ("op", "(") and upper == "DBCS":
                # P51B91-F: Excel's legacy DBCS is JIS;
                # LibreOffice reads bare DBCS #NAME?
                # (verified), JIS calculates in both.
                out.append("JIS")
            elif nxt == ("op", "(") and upper in _XLWS_FUNCTIONS:
                out.append(f"_xlfn._xlws.{upper}")
            elif nxt == ("op", "(") and upper in _XLFN_FUNCTIONS:
                out.append(f"_xlfn.{upper}")
            elif nxt != ("op", "(") and upper in KNOWN_FUNCTIONS \
                    and prev in (("op", "("), ("op", ",")):
                # P50-OFFICE: an eta-reduced aggregator
                # in argument position (GROUPBY(...,SUM),
                # BYROW(...,SUM)) is stored _xlfn.SUM,
                # as Excel writes it and LibreOffice
                # preserves it (verified).
                out.append(f"_xlfn.{upper}")
            else:
                out.append(text)
            i += 1
        return out

    def render_call(upper: str, args: list, bound: frozenset,
                    depth: int) -> list[str]:
        pieces: list[str] = []
        if upper == "LET" and len(args) >= 3 \
                and len(args) % 2 == 1:
            scope = set(bound)
            for j in range(0, len(args) - 1, 2):
                name = binder(args[j], optional_ok=False)
                if name is None:
                    pieces.append("".join(render(
                        args[j], frozenset(scope), depth + 1)))
                else:
                    pieces.append(f"_xlpm.{name}")
                # A value reads the variables bound before it
                # (re-binding reads the earlier value), exactly
                # as the evaluator does.
                pieces.append("".join(render(
                    args[j + 1], frozenset(scope), depth + 1)))
                if name is not None:
                    scope.add(name.lower())
            pieces.append("".join(render(
                args[-1], frozenset(scope), depth + 1)))
        elif upper == "LAMBDA" and len(args) >= 1:
            names = [binder(arg, optional_ok=True)
                     for arg in args[:-1]]
            if all(name is not None for name in names):
                for arg, name in zip(args[:-1], names,
                                     strict=True):
                    pieces.append(f"[_xlpm.{name}]"
                                  if len(arg) == 3
                                  else f"_xlpm.{name}")
                scope = bound | {name.lower() for name in names
                                 if name is not None}
                pieces.append("".join(render(
                    args[-1], frozenset(scope), depth + 1)))
            else:
                pieces = ["".join(render(arg, bound, depth + 1))
                          for arg in args]
        else:
            pieces = ["".join(render(arg, bound, depth + 1))
                      for arg in args]
        return [",".join(pieces)]

    joined = "".join(render(tokens, frozenset(), 0))
    return raw if joined == raw[1:] else "=" + joined


def export_xlsx(wb: dict) -> bytes:  # noqa: PLR0915,PLR0912 — cells, freeze, print setup and charts in one pass
    from openpyxl import Workbook  # noqa: PLC0415 — lazy: keep import cost off app startup
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference  # noqa: PLC0415
    from openpyxl.styles import Font  # noqa: PLC0415 — same lazy import

    wb = normalize_workbook(wb)
    values_all = evaluate_workbook(wb)
    book = Workbook()
    book.remove(book.active)
    # Excel needs at least one visible sheet; a workbook whose every
    # sheet is hidden exports its first sheet visible.
    any_visible = any(not s.get("hidden") for s in wb["sheets"])
    # Every sheet exists before any chart is written, so a
    # chart reading a named range on a later sheet (P33-OFFICE)
    # can point at it.
    worksheets = [book.create_sheet(sheet["name"])
                  for sheet in wb["sheets"]]
    for sheet_idx, sheet in enumerate(wb["sheets"]):
        ws = worksheets[sheet_idx]
        if sheet.get("hidden") and (any_visible or sheet_idx > 0):
            ws.sheet_state = "hidden"
        for letters, px in sheet["col_widths"].items():
            ws.column_dimensions[letters].width = max(8, px / 7)
        for ref, cell in sheet["cells"].items():
            raw, fmt = cell["v"], cell.get("fmt")
            target = ws[ref]
            stamp = None if raw.startswith("=") else \
                _parse_datetime_text(xml_safe(raw))
            if raw.startswith("="):
                target.value = xml_safe(_xlsx_formula(raw))
            elif stamp is not None:
                target.value = stamp
                target.number_format = "yyyy-mm-dd hh:mm:ss"
            else:
                value = _literal(xml_safe(raw))
                target.value = value if not isinstance(value, str) or value else raw
                if isinstance(value, str) and value[:1] in ("+", "-", "@"):
                    # quotePrefix is Excel's own "this is text" mark;
                    # a literal apostrophe showed in the cell and
                    # came back on re-import (P23-OFFICE).
                    target.quotePrefix = True
            if fmt in _XLSX_FORMATS and stamp is None:
                target.number_format = _XLSX_FORMATS[fmt]
            if cell.get("link"):
                target.hyperlink = cell["link"]
            if cell.get("note"):
                from openpyxl.comments import Comment  # noqa: PLC0415
                target.comment = Comment(xml_safe(cell["note"]),
                                         "Sangam")
        freeze_rows, freeze_cols = sheet["freeze_rows"], sheet["freeze_cols"]
        if freeze_rows or freeze_cols:
            ws.freeze_panes = make_ref(freeze_rows + 1, freeze_cols + 1)
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.page_setup.orientation = (
            "landscape" if sheet["cols"] > 6 else "portrait")
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.print_title_rows = "1:1"
        ws.oddHeader.center.text = xml_safe(sheet["name"])
        ws.oddFooter.center.text = "Page &P of &N"
        for cell in ws[1]:
            if cell.value not in (None, ""):
                cell.font = Font(bold=True)
        max_row = max((parse_ref(r)[0] for r in sheet["cells"]), default=1)
        max_col = max((parse_ref(r)[1] for r in sheet["cells"]), default=1)
        if sheet.get("print_areas"):
            # Excel print areas are comma-separated ranges (P13).
            ws.print_area = ",".join(sheet["print_areas"])
        if sheet.get("filter"):
            # Real Excel auto-filter: "contains" on every saved
            # condition column, over the used range. Excel hides the
            # same rows Sangam hides in the grid and in print.
            from openpyxl.worksheet.filters import (  # noqa: PLC0415
                CustomFilter,
                CustomFilters,
                FilterColumn,
            )
            ws.auto_filter.ref = f"A1:{make_ref(max_row, max_col)}"
            for cond in sheet["filter"]:
                ws.auto_filter.filterColumn.append(FilterColumn(
                    colId=cond["col"] - 1,
                    # Excel spells "contains" as equal with *wildcards*.
                    customFilters=CustomFilters(customFilter=[CustomFilter(
                        operator="equal",
                        val=f"*{xml_safe(cond['text'])}*")])))
        # P24-OFFICE layout/rules back into Excel's own shapes.
        for row in sheet.get("hidden_rows") or []:
            ws.row_dimensions[row].hidden = True
        for col in sheet.get("hidden_cols") or []:
            ws.column_dimensions[col_to_letters(col)].hidden = True
        for area in sheet.get("merges") or []:
            # openpyxl keeps the top-left value; covered cells with
            # values of their own are named in the export note
            # (document_export) rather than silently dropped here.
            with contextlib.suppress(Exception):
                ws.merge_cells(area)
        _xlsx_write_validations(ws, sheet)
        _xlsx_write_conditional(ws, sheet)
        # Charts become real Excel charts over the same cells, anchored
        # below the data so they never cover it. A multi chart exports
        # every series column with a legend; single/pie as before.
        for n, chart in enumerate(sheet["charts"]):
            layout = _chart_layout(wb, sheet_idx, chart,
                                   values_all[sheet_idx])
            data_info = layout["data"]
            if not data_info["labels"]:
                continue
            r1, c1, r2, c2 = (layout["r1"], layout["c1"],
                              layout["r2"], layout["c2"])
            multi, picked = layout["multi"], layout["picked"]
            series_cols, heading = (layout["series_cols"],
                                    layout["heading"])
            cls = {"bar": BarChart, "line": LineChart,
                   "pie": PieChart}[chart["kind"]]
            xl_chart = cls()
            xl_chart.title = xml_safe(data_info["title"])[:255]
            xl_chart.style = 2
            source_ws = book.worksheets[layout["source_idx"]]
            if picked:
                # One reference per picked column (P13): Excel series
                # need not be neighbours.
                for col in series_cols:
                    xl_chart.add_data(
                        Reference(source_ws, min_col=col,
                                  max_col=col,
                                  min_row=r1, max_row=r2),
                        titles_from_data=heading)
            else:
                data = Reference(source_ws, min_col=series_cols[0],
                                 max_col=series_cols[-1],
                                 min_row=r1, max_row=r2)
                xl_chart.add_data(data, titles_from_data=heading)
            if c2 > c1:
                cats = Reference(source_ws, min_col=c1,
                                 min_row=r1 + (1 if heading else 0),
                                 max_row=r2)
                xl_chart.set_categories(cats)
            if multi:
                xl_chart.legend.position = "b"
            elif chart["kind"] != "pie":
                xl_chart.legend = None
            ws.add_chart(xl_chart, f"A{max_row + 2 + n * 16}")
    # P51B104-F: Excel tables back into Excel's own shape
    # (tableParts + xl/tables/*.xml via openpyxl), so
    # structured references calculate in Excel/LibreOffice
    # instead of pointing at a table that is not there.
    from openpyxl.workbook.defined_name import DefinedName  # noqa: PLC0415
    from openpyxl.worksheet.table import (  # noqa: PLC0415
        Table, TableColumn, TableStyleInfo)
    # P32-OFFICE: defined names back into Excel's own shapes —
    # workbook names on the book, sheet-local names on their
    # sheet. A name whose expression cannot ride is named in
    # the export note, never written broken.
    sheet_pos = {sheet["name"].lower(): i
                 for i, sheet in enumerate(wb["sheets"])}
    for entry in wb.get("tables") or []:
        table = Table(displayName=entry["name"],
                      ref=entry["ref"])
        table.headerRowCount = 0 if entry.get("no_header") else 1
        table.totalsRowCount = 1 if entry.get("totals") else 0
        table.tableColumns = [
            TableColumn(id=i + 1, name=xml_safe(name))
            for i, name in enumerate(entry["columns"])]
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium9", showRowStripes=True)
        with contextlib.suppress(Exception):
            worksheets[sheet_pos[entry["sheet"].lower()]] \
                .add_table(table)
    for entry in wb.get("names") or []:
        if not _name_exportable(entry["ref"]):
            continue
        defined = DefinedName(
            entry["name"],
            attr_text=xml_safe(_xlsx_formula("=" + entry["ref"])[1:]),
            hidden=True if entry.get("hidden") else None)
        if entry.get("sheet"):
            book.worksheets[sheet_pos[entry["sheet"].lower()]] \
                .defined_names[entry["name"]] = defined
        else:
            book.defined_names[entry["name"]] = defined
    buf = io.BytesIO()
    book.save(buf)
    return _xlsx_add_x14(buf.getvalue(), wb)


def _fmt_from_xlsx(number_format: str) -> str | None:
    fmt = (number_format or "").lower()
    if "%" in fmt:
        return "percent"
    if any(sym in fmt for sym in ("₹", "$", "€", "£")):
        return "currency"
    if any(tok in fmt for tok in ("yyyy", "yy", "dd", "mmm")) and "0" not in fmt.split(";")[0].replace("yyyy", "").replace("dd", ""):
        return "date"
    if "#,##0" in fmt:
        return "number"
    return None


def _charts_from_xlsx(ws) -> list[dict]:
    """Best-effort chart import: kind + title + the cells it plots.

    openpyxl exposes each series' value/category references as formula
    strings like "'Sheet1'!$B$2:$B$6". Anything unparseable is skipped
    — the data itself always imports.
    """
    charts = []
    for raw in getattr(ws, "_charts", []) or []:
        try:
            chart = _chart_from_xlsx(raw, len(charts) + 1)
        except Exception:
            chart = None  # one malformed chart never sinks the data
        if chart is not None:
            if str(chart.get("sheet") or "").lower() == \
                    str(getattr(ws, "title", "")).lower():
                chart.pop("sheet", None)
            charts.append(chart)
        if len(charts) >= MAX_CHARTS_PER_SHEET:
            break
    return charts


def _chart_component_from_xlsx(obj) -> dict | None:
    """One chart series component as cells or a defined name
    (P34-OFFICE): ``'Sheet1'!$B$2:$B$6`` is cells; ``Sales``,
    ``Sheet1!Sales`` and Excel's workbook-name spelling
    ``Book.xlsx!Sales`` are a name, resolved against the
    workbook's names once they are collected. An external
    file's sheet (``[Book.xlsx]Sheet1!A1``) is not opened."""
    formula = getattr(getattr(obj, "numRef", None), "f", None) \
        or getattr(getattr(obj, "strRef", None), "f", None) \
        or getattr(obj, "f", None)
    if not formula:
        return None
    text = str(formula).strip()
    if text.startswith("="):
        text = text[1:].strip()
    if not text or "[" in text:
        return None
    head, bang, tail = text.rpartition("!")
    sheet = None
    if bang:
        sheet = head.strip()
        if sheet.startswith("'") and sheet.endswith("'") \
                and len(sheet) >= 2:
            sheet = sheet[1:-1].replace("''", "'")
        sheet = sheet or None
    tail = tail.strip()
    rng = _clean_range(tail.replace("$", ""))
    if rng is not None:
        component = {"range": rng}
        if sheet:
            component["sheet"] = sheet
        return component
    if sheet and re.search(
            r"\.(xlsx|xlsm|xlsb|xls)$", sheet, re.IGNORECASE):
        sheet = None  # Excel qualifies a workbook name so
    source = f"{_quote_sheet_name(sheet)}!{tail}" if sheet else tail
    if _parse_name_source(source) is None:
        return None
    return {"name": source}


def _chart_from_xlsx(  # noqa: PLR0912 — one branch per malformed chart shape
        raw, number: int) -> dict | None:
    kind = {"BarChart": "bar", "LineChart": "line",
            "PieChart": "pie"}.get(type(raw).__name__)
    if kind is None or not getattr(raw, "series", None):
        return None
    # Every series, not just the first (P12): a multi-series
    # Excel chart comes back as a multi chart over labels +
    # all its columns. Components stay as written (cells or
    # a defined name, P34-OFFICE); _finish_imported_charts
    # resolves names and bounds the chart once the workbook's
    # names are known. The range here is a placeholder from
    # the components that are already cells.
    parsed = []
    for series in raw.series[:MAX_CHART_SERIES]:
        values = _chart_component_from_xlsx(
            getattr(series, "val", None))
        if values is None:
            continue
        cats = _chart_component_from_xlsx(
            getattr(getattr(series, "cat", None), "numRef", None)
            or getattr(getattr(series, "cat", None), "strRef", None)
            or getattr(series, "cat", None))
        # The series title usually points at the heading cell
        # just above the values; when it does, the heading row
        # rejoins the range in the finisher. A literal title
        # (typed words, not a cell) is kept too: it is the
        # evidence that lets a named table including its
        # heading row re-link (P35-OFFICE).
        title_ref = _chart_component_from_xlsx(
            getattr(getattr(series, "title", None), "strRef", None)
            or getattr(series, "title", None))
        literal = getattr(getattr(series, "title", None),
                          "v", None)
        parsed.append({"values": values, "cats": cats,
                       "title": title_ref,
                       "title_literal": str(literal)[:80]
                       if isinstance(literal, str)
                       and literal.strip() else None})
    if not parsed:
        return None
    rows, cols = [], []
    for item in parsed:
        for component in (item["values"], item["cats"]):
            if component and component.get("range"):
                a, _, b = component["range"].partition(":")
                rows += [parse_ref(a)[0], parse_ref(b or a)[0]]
                cols += [parse_ref(a)[1], parse_ref(b or a)[1]]
    rng = (f"{make_ref(min(rows), min(cols))}:"
           f"{make_ref(max(rows), max(cols))}") if rows else "A1:A1"
    title = ""
    raw_title = getattr(raw, "title", None)
    try:
        title = raw_title.tx.rich.p[0].r[0].t or ""
    except (AttributeError, IndexError, TypeError):
        title = str(raw_title) if isinstance(raw_title, str) else ""
    return {"id": f"chart{number}", "kind": kind,
            "title": str(title)[:80], "range": rng,
            "_series": parsed}


def _filter_from_xlsx(ws) -> list[dict] | None:
    """Best-effort saved filter from an Excel auto-filter: every
    column's "contains" custom filter, else its first exact value
    (shown as a contains filter — close, and the user can clear it
    in one click)."""
    auto = getattr(ws, "auto_filter", None)
    conditions = []
    for column in getattr(auto, "filterColumn", None) or []:
        custom = getattr(getattr(column, "customFilters", None),
                         "customFilter", None) or []
        found = None
        for item in custom:
            val = str(getattr(item, "val", "") or "")
            if getattr(item, "operator", "") == "equal" \
                    and len(val) > 2 and val.startswith("*") \
                    and val.endswith("*"):
                found = val[1:-1]
                break
        if found is None:
            exact = getattr(getattr(column, "filters", None), "filter", None)
            if exact:
                found = str(exact[0]).strip("*")
        if found:
            conditions.append({"col": column.colId + 1, "text": found})
    return _clean_filter(conditions)


# P26-OFFICE: Excel theme-colour index -> theme scheme slot. The
# index order is fixed by the format (lt1/dk1 swap first); the
# colours themselves come from the file's own theme part, never
# from an assumed default palette.
_THEME_SLOTS = ("lt1", "dk1", "lt2", "dk2", "accent1", "accent2",
                "accent3", "accent4", "accent5", "accent6",
                "hlink", "folHlink")


def _xlsx_theme_colours(data: bytes) -> dict[str, str]:
    """Scheme slot -> '#rrggbb' from xl/theme/theme1.xml, or {}
    when the file carries no theme part (theme colours then stay
    unresolved rather than guessed)."""
    import zipfile  # noqa: PLC0415 — lazy, as in import_xlsx

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = [n for n in archive.namelist()
                     if re.fullmatch(r"xl/theme/theme\d+\.xml", n)]
            if not names:
                return {}
            info = archive.getinfo(sorted(names)[0])
            if info.file_size > 1024 * 1024:
                return {}
            root = parse_xml_no_entities(
                archive.read(info.filename))
    except Exception:  # noqa: BLE001 — a bad theme never sinks data
        return {}
    colours: dict[str, str] = {}
    for scheme in root.iter():
        if _ods_local(scheme.tag) != "clrScheme":
            continue
        for slot in scheme:
            name = _ods_local(slot.tag)
            if name not in _THEME_SLOTS:
                continue
            for child in slot:
                value = child.get("val") \
                    if _ods_local(child.tag) == "srgbClr" \
                    else child.get("lastClr") \
                    if _ods_local(child.tag) == "sysClr" else None
                if value and re.fullmatch(r"[0-9A-Fa-f]{6}",
                                          value):
                    colours[name] = f"#{value.lower()}"
        break
    return colours


def _tinted(colour: str, tint: float) -> str:
    """Excel's tint rule: move HSL luminance toward white
    (positive tint) or black (negative), hue/saturation kept."""
    import colorsys  # noqa: PLC0415 — only theme imports need it

    tint = max(-1.0, min(1.0, tint))
    red, green, blue = (int(colour[i:i + 2], 16) / 255
                        for i in (1, 3, 5))
    hue, lightness, saturation = colorsys.rgb_to_hls(
        red, green, blue)
    lightness = lightness * (1 + tint) if tint < 0 \
        else lightness * (1 - tint) + tint
    red, green, blue = colorsys.hls_to_rgb(
        hue, max(0.0, min(1.0, lightness)), saturation)
    return "#" + "".join(
        f"{round(channel * 255):02x}"
        for channel in (red, green, blue))


# P27-OFFICE: the standard Office indexed palette (slots 0-63),
# fixed by the format; 64/65 are the system foreground/background.
# A file may recolour slots in xl/styles.xml <indexedColors> —
# those win, exactly as the file's own theme wins for theme
# colours (P26). Verified against LibreOffice both ways.
_INDEXED_PALETTE = (
    "#000000", "#ffffff", "#ff0000", "#00ff00", "#0000ff",
    "#ffff00", "#ff00ff", "#00ffff", "#000000", "#ffffff",
    "#ff0000", "#00ff00", "#0000ff", "#ffff00", "#ff00ff",
    "#00ffff", "#800000", "#008000", "#000080", "#808000",
    "#800080", "#008080", "#c0c0c0", "#808080", "#9999ff",
    "#993366", "#ffffcc", "#ccffff", "#660066", "#ff8080",
    "#0066cc", "#ccccff", "#000080", "#ff00ff", "#ffff00",
    "#00ffff", "#800080", "#800000", "#008080", "#0000ff",
    "#00ccff", "#ccffff", "#ccffcc", "#ffff99", "#99ccff",
    "#ff99cc", "#cc99ff", "#ffcc99", "#3366ff", "#33cccc",
    "#99cc00", "#ffcc00", "#ff9900", "#ff6600", "#666699",
    "#969696", "#003366", "#339966", "#003300", "#333300",
    "#993300", "#993366", "#333399", "#333333",
    "#000000", "#ffffff",
)


def _xlsx_indexed_palette(data: bytes) -> tuple:
    """The file's indexed palette: standard slots recoloured by
    its own <indexedColors> when it carries one."""
    import zipfile  # noqa: PLC0415 — lazy, as in import_xlsx

    palette = list(_INDEXED_PALETTE)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if "xl/styles.xml" not in archive.namelist():
                return tuple(palette)
            info = archive.getinfo("xl/styles.xml")
            if info.file_size > 5 * 1024 * 1024:
                return tuple(palette)
            root = parse_xml_no_entities(
                archive.read("xl/styles.xml"))
    except Exception:  # noqa: BLE001 — a bad palette never sinks data
        return tuple(palette)
    for node in root.iter():
        if _ods_local(node.tag) != "indexedColors":
            continue
        for slot, entry in enumerate(node):
            if slot >= 64 or _ods_local(entry.tag) != "rgbColor":
                continue
            value = entry.get("rgb") or ""
            if re.fullmatch(r"[0-9A-Fa-f]{8}", value):
                palette[slot] = f"#{value[2:].lower()}"
            elif re.fullmatch(r"[0-9A-Fa-f]{6}", value):
                palette[slot] = f"#{value.lower()}"
        break
    return tuple(palette)


def _xlsx_colour(colour, theme: dict | None = None,
                 palette: tuple | None = None) -> str | None:
    """An openpyxl colour -> '#rrggbb'. Theme colours resolve
    against the file's own theme part with their tint (P26);
    indexed colours against the file's own palette, else the
    standard one, tint included (P27). Theme colours in a file
    with no theme part are left out rather than guessed."""
    rgb = getattr(colour, "rgb", None)
    if isinstance(rgb, str) and re.fullmatch(r"[0-9A-Fa-f]{8}", rgb) \
            and rgb != "00000000":
        return f"#{rgb[2:].lower()}"
    tint = getattr(colour, "tint", 0.0)

    def tinted(base: str) -> str:
        if isinstance(tint, (int, float)) \
                and not isinstance(tint, bool) and tint:
            return _tinted(base, float(tint))
        return base
    index = getattr(colour, "theme", None)
    if theme and isinstance(index, int) \
            and not isinstance(index, bool) \
            and 0 <= index < len(_THEME_SLOTS):
        base = theme.get(_THEME_SLOTS[index])
        if base:
            return tinted(base)
    indexed = getattr(colour, "indexed", None)
    slots = palette or _INDEXED_PALETTE
    if isinstance(indexed, int) and not isinstance(indexed, bool) \
            and 0 <= indexed < len(slots):
        return tinted(slots[indexed])
    return None


def _xlsx_rule_style(dxf, theme: dict | None = None,
                     palette: tuple | None = None) -> dict:
    style: dict = {}
    fill = getattr(dxf, "fill", None)
    if fill is not None:
        # LibreOffice writes the colour as bgColor, Excel as fgColor.
        colour = _xlsx_colour(getattr(fill, "fgColor", None),
                              theme, palette) \
            or _xlsx_colour(getattr(fill, "bgColor", None),
                            theme, palette)
        if colour:
            style["fill"] = colour
    font = getattr(dxf, "font", None)
    if font is not None:
        colour = _xlsx_colour(getattr(font, "color", None),
                              theme, palette)
        if colour:
            style["font"] = colour
        if getattr(font, "b", None):
            style["bold"] = True
        if getattr(font, "i", None):
            style["italic"] = True
    return style


def _xlsx_bound_text(kind: str, raw: object) -> str:  # noqa: PLR0911 — one return per bound shape
    """A validation bound as Sangam text: Excel date/time bounds may
    arrive as serial numbers or DATE()/TIME() calls."""
    text = str(raw or "").strip()
    match = re.fullmatch(r"DATE\((\d+),(\d+),(\d+)\)", text,
                         re.IGNORECASE)
    if match:
        return (f"{int(match.group(1)):04d}-{int(match.group(2)):02d}"
                f"-{int(match.group(3)):02d}")
    match = re.fullmatch(r"TIME\((\d+),(\d+),(\d+)\)", text,
                         re.IGNORECASE)
    if match:
        return f"{int(match.group(1)):02d}:{int(match.group(2)):02d}"
    number = _agg_number(text)
    if number is not None and kind == "date" and number > 20_000:
        return (date(1899, 12, 30)
                + timedelta(days=int(number))).isoformat()
    if number is not None and kind == "time" and 0 <= number < 1:
        minutes = round(number * 24 * 60)
        return f"{minutes // 60:02d}:{minutes % 60:02d}"
    when = _date_of(text)
    if kind == "date" and when is not None:
        return when.isoformat()
    if kind == "time":
        minutes = _time_minutes(text)
        if minutes is not None:
            whole = int(minutes)
            return f"{whole // 60:02d}:{whole % 60:02d}"
    return text


def _validations_from_xlsx(ws) -> list[dict]:  # noqa: PLR0912 — one branch per validation shape
    rules = []
    validations = getattr(getattr(ws, "data_validations", None),
                          "dataValidation", None) or []
    for dv in validations:
        kind = _VALIDATION_KINDS_FROM_XLSX.get(
            getattr(dv, "type", None) or "")
        if kind is None:
            continue
        formula1 = str(getattr(dv, "formula1", "") or "")
        formula2 = str(getattr(dv, "formula2", "") or "")
        source = None
        if kind == "list":
            if formula1.startswith('"') and formula1.endswith('"'):
                values = [v for v in formula1[1:-1].split(",")
                          if v != ""]
            elif formula1:
                # A named range as the list source (P33-OFFICE)
                # arrives as the bare name; cells as a range.
                if _parse_list_source(formula1)[1] is None \
                        and _parse_name_source(formula1):
                    values, source = [formula1], "name"
                else:
                    values, source = [formula1], "range"
            else:
                continue
        elif kind == "custom":
            values = [formula1]
        else:
            values = [_xlsx_bound_text(kind, formula1)]
            # LibreOffice writes a dummy formula2 ("0") even for
            # one-bound rules; only between/not-between carry two.
            if formula2 and getattr(dv, "operator", None) in (
                    "between", "notBetween"):
                values.append(_xlsx_bound_text(kind, formula2))
        # Sangam's own "any value of this type" export writes
        # bounds no real value crosses (Excel needs bounds);
        # reading them back as bounds would invent a limit.
        if getattr(dv, "operator", None) == "between" and tuple(
                values) in (
                ("-999999999999", "999999999999"),
                ("1900-01-01", "9999-12-31"),
                ("00:00", "23:59"), ("0", "32767")):
            values = []
        # One Excel rule can cover several ranges (sqref).
        for part in str(getattr(dv, "sqref", "") or "").split():
            rng = _clean_range(part.replace("$", ""))
            if rng is None:
                continue
            rule: dict = {"range": rng, "kind": kind, "values": values}
            operator = _OPERATORS_FROM_XLSX.get(
                getattr(dv, "operator", None) or "")
            if operator and values \
                    and kind not in ("list", "custom"):
                rule["operator"] = operator
            if source:
                rule["source"] = source
            if isinstance(getattr(dv, "allowBlank", None), bool):
                rule["allow_blank"] = dv.allowBlank
            # Warn-but-allow / just-tell (P28-OFFICE). A style
            # whose message is switched off never warns anywhere,
            # so it is not stored as one.
            if getattr(dv, "errorStyle", None) in (
                    "warning", "information") and getattr(
                    dv, "showErrorMessage", None) is not False:
                rule["error_style"] = dv.errorStyle
            for key, attr in (("prompt_title", "promptTitle"),
                              ("prompt", "prompt"),
                              ("error_title", "errorTitle"),
                              ("error", "error")):
                text = str(getattr(dv, attr, "") or "").strip()
                if text:
                    rule[key] = text
            rules.append(rule)
    return _clean_validations(rules)


def _num_text(value: object) -> str:
    """A bound value as Sangam text: 50.0 -> '50', formulas as-is."""
    if isinstance(value, bool) or value is None:
        return str(value or "")
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() \
            else repr(float(value))
    return str(value)


def _cfvo_from_xlsx(cfvo, colour=None, theme=None,
                    palette=None) -> dict:
    bound: dict = {"type": getattr(cfvo, "type", None) or "num"}
    if bound["type"] in ("num", "percent", "percentile", "formula"):
        bound["value"] = _num_text(getattr(cfvo, "val", None))
    if getattr(cfvo, "gte", None) is False:
        bound["gte"] = False
    if colour is not None:
        bound["colour"] = _xlsx_colour(colour, theme, palette)
    return bound


def _xlsx_x14_rules(data: bytes) -> tuple[dict, dict]:  # noqa: PLR0912,PLR0915 — workbook parts, then one branch per rule part
    """(icon rules, data-bar detail) from Excel's x14 extension:
    sheet title -> [(priority, rule)] for icon sets that live
    only there (3Stars and friends, P28-OFFICE), and sheet
    title -> [overlay] for a data bar's negative colour, axis
    and fading (P29-OFFICE). openpyxl drops the extension, so
    the sheet XML is read directly, as LibreOffice and Excel
    write it."""
    import zipfile  # noqa: PLC0415 — lazy, as in import_xlsx

    found: dict[str, list] = {}
    bars_found: dict[str, list] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            if "xl/workbook.xml" not in names:
                return found, bars_found
            book = parse_xml_no_entities(
                archive.read("xl/workbook.xml"))
            rels = {}
            if "xl/_rels/workbook.xml.rels" in names:
                rel_root = parse_xml_no_entities(archive.read(
                    "xl/_rels/workbook.xml.rels"))
                for rel in rel_root:
                    rels[rel.get("Id")] = rel.get("Target") or ""
            parts = {}
            for node in book.iter():
                if _ods_local(node.tag) != "sheet":
                    continue
                target = rels.get(
                    node.get("{http://schemas.openxmlformats.org/"
                             "officeDocument/2006/relationships}id"),
                    "")
                target = target.lstrip("/")
                if target and not target.startswith("xl/"):
                    target = "xl/" + target
                if target in names:
                    parts[node.get("name") or ""] = target
            for title, part in parts.items():
                info = archive.getinfo(part)
                if info.file_size > 20 * 1024 * 1024:
                    continue
                root = parse_xml_no_entities(archive.read(part))
                rules = []
                bar_overlays = []
                for block in root.iter():
                    if _ods_local(block.tag) != \
                            "conditionalFormatting" or \
                            "2009/9/main" not in str(block.tag):
                        continue
                    sqref = ""
                    for child in block:
                        if _ods_local(child.tag) == "sqref":
                            sqref = child.text or ""
                    for cf_rule in block:
                        if _ods_local(cf_rule.tag) != "cfRule":
                            continue
                        if cf_rule.get("type") == "dataBar":
                            bar = next(
                                (child for child in cf_rule
                                 if _ods_local(child.tag)
                                 == "dataBar"), None)
                            if bar is None:
                                continue
                            overlay: dict = {}
                            bounds = []
                            for child in bar:
                                local = _ods_local(child.tag)
                                if local == "cfvo":
                                    bound = {
                                        "type": child.get("type")
                                        or "num"}
                                    if bound["type"] in (
                                            "num", "percent",
                                            "percentile",
                                            "formula"):
                                        bound["value"] = "".join(
                                            node.text or ""
                                            for node in child.iter()
                                            if _ods_local(node.tag)
                                            == "f")
                                    bounds.append(bound)
                                elif local in (
                                        "fillColor",
                                        "negativeFillColor",
                                        "axisColor"):
                                    rgb = str(child.get("rgb")
                                              or "")
                                    colour = ("#" + rgb[-6:].lower()
                                              if len(rgb) >= 6
                                              and all(
                                                  c in "0123456789"
                                                  "abcdefABCDEF"
                                                  for c in rgb[-6:])
                                              else None)
                                    if colour:
                                        overlay[{
                                            "fillColor": "colour",
                                            "negativeFillColor":
                                                "negative_colour",
                                            "axisColor":
                                                "axis_colour",
                                        }[local]] = colour
                            if len(bounds) >= 2:
                                overlay["min"] = bounds[0]
                                overlay["max"] = bounds[1]
                            axis = bar.get("axisPosition")
                            if axis in ("middle", "automatic"):
                                overlay["axis_position"] = axis
                            if bar.get("gradient") in ("1", "true"):
                                overlay["gradient"] = True
                            for part_range in sqref.split():
                                rng = _clean_range(
                                    part_range.replace("$", ""))
                                if rng is not None:
                                    bar_overlays.append(
                                        {**overlay, "range": rng})
                            continue
                        if cf_rule.get("type") != "iconSet":
                            continue
                        icons = next(
                            (child for child in cf_rule
                             if _ods_local(child.tag) == "iconSet"),
                            None)
                        if icons is None:
                            continue
                        thresholds = []
                        for cfvo in icons:
                            if _ods_local(cfvo.tag) != "cfvo":
                                continue
                            bound = {"type": cfvo.get("type")
                                     or "percent"}
                            if bound["type"] in (
                                    "num", "percent", "percentile",
                                    "formula"):
                                bound["value"] = "".join(
                                    node.text or ""
                                    for node in cfvo.iter()
                                    if _ods_local(node.tag) == "f")
                            if cfvo.get("gte") in ("0", "false"):
                                bound["gte"] = False
                            thresholds.append(bound)
                        try:
                            priority = int(
                                cf_rule.get("priority") or 0)
                        except ValueError:
                            priority = 0
                        for part_range in sqref.split():
                            rng = _clean_range(
                                part_range.replace("$", ""))
                            if rng is None:
                                continue
                            rule = {"range": rng,
                                    "kind": "icon_set",
                                    "values": [],
                                    "icon_set": icons.get(
                                        "iconSet") or "",
                                    "thresholds": thresholds}
                            if icons.get("reverse") in ("1", "true"):
                                rule["reverse"] = True
                            if icons.get("showValue") in (
                                    "0", "false"):
                                rule["show_value"] = False
                            if cf_rule.get("stopIfTrue") in (
                                    "1", "true"):
                                rule["stop_if_true"] = True
                            rules.append((priority, rule))
                if rules:
                    found[title] = rules
                if bar_overlays:
                    bars_found[title] = bar_overlays
    except Exception:  # noqa: BLE001 — a bad extension never sinks data
        return {}, {}
    return found, bars_found


def _xlsx_union(text: str) -> str:
    """P51B100-F: LibreOffice writes a union in XLSX with
    ``~`` and no parentheses (``=SUM(A1~B2)``, verified by
    recalculation); Excel's spelling is ``=SUM((A1,B2))``.
    Canonicalise on import so the cell, defined name or
    rule means the same in Sangam as it did there.

    P51B103-F: LibreOffice 24.2 cannot calculate the spill
    operator and mangles it on save (verified both
    formats): ``SUM(A1#)`` comes back ``SUM(A1#))`` and
    ``SUM(OFFSET(A1#,1,0))`` as ``SUM(OFFSET(A1#;1;0))))``
    in XLSX. A Sangam -> LibreOffice -> Sangam round-trip
    therefore read #VALUE! for every spill formula. Repair
    only that shape: a formula carrying ``#`` whose
    parentheses do not balance, trimming the surplus
    closing parentheses and reading ``;`` argument
    separators as commas (outside strings and array
    constants, where ``;`` is a row separator)."""
    if "~" in text:
        from .document import wrap_bare_union  # noqa: PLC0415
        text = wrap_bare_union(text)
    if "#" not in text:
        return text
    out, in_string, array_depth, depth = [], False, 0, 0
    i = 0
    while i < len(text):
        char = text[i]
        if char == '"':
            if in_string and text[i + 1:i + 2] == '"':
                out.append('""')
                i += 2
                continue
            in_string = not in_string
        elif not in_string:
            if char == "{":
                array_depth += 1
            elif char == "}":
                array_depth = max(0, array_depth - 1)
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif char == ";" and not array_depth:
                char = ","
        out.append(char)
        i += 1
    repaired = "".join(out)
    while depth < 0 and repaired.endswith(")"):
        repaired = repaired[:-1]
        depth += 1
    return repaired if depth == 0 else text


def _conditional_from_xlsx(ws, theme=None, palette=None,  # noqa: PLR0912,PLR0915 — one branch per rule kind
                           x14_rules=None,
                           x14_bars=None) -> list[dict]:
    """Every conditional kind Excel writes that Sangam carries:
    cell-is / formula / text / duplicate / unique (P24) plus
    colour scales, data bars, icon sets, top-10 and
    above/below-average (P25). Rules come back in Excel's
    priority order (P26): the file groups rules by range, so
    document order alone would reshuffle overlapping rules."""
    rules: list[tuple[int, int, dict]] = []
    try:
        groups = list(ws.conditional_formatting)
    except Exception:  # noqa: BLE001 — one bad rule never sinks data
        return []
    for group in groups:
        ranges = [part.replace("$", "") for part in
                  str(getattr(group, "sqref", "") or "").split()]
        try:
            xl_rules = ws.conditional_formatting[group]
        except Exception:  # noqa: BLE001
            continue
        for xl_rule in xl_rules:
            kind = {"cellIs": "cell_is", "expression": "formula",
                    "containsText": "text", "notContainsText": "text",
                    "beginsWith": "text", "endsWith": "text",
                    "duplicateValues": "duplicate",
                    "uniqueValues": "unique",
                    "colorScale": "colour_scale",
                    "dataBar": "data_bar", "iconSet": "icon_set",
                    "top10": "top10",
                    "aboveAverage": "average"}.get(
                        getattr(xl_rule, "type", None) or "")
            if kind is None:
                continue
            style = _xlsx_rule_style(
                getattr(xl_rule, "dxf", None), theme, palette)
            for part in ranges:
                rng = _clean_range(part)
                if rng is None:
                    continue
                rule: dict = {"range": rng, "kind": kind,
                              "values": [], **style}
                if kind == "cell_is":
                    rule["operator"] = _OPERATORS_FROM_XLSX.get(
                        getattr(xl_rule, "operator", None) or "",
                        "equal")
                    rule["values"] = [_xlsx_union(str(f))
                                      for f in
                                      (xl_rule.formula or [])[:2]]
                elif kind == "formula":
                    rule["values"] = [_xlsx_union(str(f))
                                      for f in
                                      (xl_rule.formula or [])[:1]]
                elif kind == "text":
                    rule["operator"] = {
                        "containsText": "contains",
                        "notContainsText": "not_contains",
                        "beginsWith": "begins_with",
                        "endsWith": "ends_with"}[xl_rule.type]
                    rule["values"] = [str(getattr(xl_rule, "text", "")
                                          or "")]
                elif kind == "colour_scale":
                    scale = getattr(xl_rule, "colorScale", None)
                    cfvos = list(getattr(scale, "cfvo", None) or [])
                    colours = list(getattr(scale, "color", None)
                                   or [])
                    rule["stops"] = [
                        _cfvo_from_xlsx(
                            cfvo,
                            colours[i] if i < len(colours) else None,
                            theme, palette)
                        for i, cfvo in enumerate(cfvos)]
                elif kind == "data_bar":
                    bar = getattr(xl_rule, "dataBar", None)
                    cfvos = list(getattr(bar, "cfvo", None) or [])
                    rule["colour"] = _xlsx_colour(
                        getattr(bar, "color", None), theme, palette)
                    if len(cfvos) >= 2:
                        rule["min"] = _cfvo_from_xlsx(cfvos[0])
                        rule["max"] = _cfvo_from_xlsx(cfvos[1])
                    if getattr(bar, "showValue", None) is False:
                        rule["show_value"] = False
                    for key, attr in (("min_length", "minLength"),
                                      ("max_length", "maxLength")):
                        length = getattr(bar, attr, None)
                        if isinstance(length, int):
                            rule[key] = length
                elif kind == "icon_set":
                    icons = getattr(xl_rule, "iconSet", None)
                    rule["icon_set"] = getattr(icons, "iconSet", None)
                    rule["thresholds"] = [
                        _cfvo_from_xlsx(cfvo) for cfvo in
                        getattr(icons, "cfvo", None) or []]
                    if getattr(icons, "reverse", None):
                        rule["reverse"] = True
                    if getattr(icons, "showValue", None) is False:
                        rule["show_value"] = False
                elif kind == "top10":
                    rule["rank"] = getattr(xl_rule, "rank", None)
                    if getattr(xl_rule, "percent", None):
                        rule["percent"] = True
                    if getattr(xl_rule, "bottom", None):
                        rule["bottom"] = True
                elif kind == "average":
                    # Excel omits aboveAverage for "above" in some
                    # writers; absent means above, as in the spec.
                    above = getattr(xl_rule, "aboveAverage", None)
                    rule["above"] = above is not False
                    if getattr(xl_rule, "equalAverage", None):
                        rule["equal"] = True
                    std_dev = getattr(xl_rule, "stdDev", None)
                    if isinstance(std_dev, int) and std_dev:
                        rule["std_dev"] = std_dev
                if getattr(xl_rule, "stopIfTrue", None):
                    rule["stop_if_true"] = True
                priority = getattr(xl_rule, "priority", None)
                rules.append((
                    priority if isinstance(priority, int)
                    and not isinstance(priority, bool)
                    else len(rules) + 1,
                    len(rules), rule))
    # x14 icon rules slot in at their authored priority.
    for offset, (priority, rule) in enumerate(x14_rules or []):
        rules.append((priority if priority > 0
                      else len(rules) + 1, 10_000 + offset, rule))
    # x14 data-bar detail (negative colour, axis, fading,
    # P29-OFFICE) overlays its standard fallback rule, matched
    # by range and bounds in priority order; a bar with no
    # standard twin still imports when it names its colour.
    def bound_key(bound):
        return (bound.get("type"), str(bound.get("value") or ""))
    claimed: set[int] = set()
    for overlay in x14_bars or []:
        match = None
        for _priority, seq, rule in sorted(rules):
            if seq in claimed or rule["kind"] != "data_bar" \
                    or rule["range"] != overlay["range"]:
                continue
            if "min" in overlay and (
                    bound_key(rule.get("min") or {})
                    != bound_key(overlay["min"])
                    or bound_key(rule.get("max") or {})
                    != bound_key(overlay["max"])):
                continue
            match = (seq, rule)
            break
        detail = {key: overlay[key] for key in (
            "negative_colour", "axis_position", "axis_colour",
            "gradient") if key in overlay}
        if match is not None:
            claimed.add(match[0])
            match[1].update(detail)
        elif overlay.get("colour") and "min" in overlay:
            rules.append((len(rules) + 1, 20_000 + len(rules), {
                "range": overlay["range"], "kind": "data_bar",
                "values": [], "colour": overlay["colour"],
                "min": overlay["min"], "max": overlay["max"],
                **detail}))
    rules.sort(key=lambda item: (item[0], item[1]))
    return _clean_conditional([rule for _p, _s, rule in rules])

def import_xlsx(data: bytes) -> dict:  # noqa: PLR0912,PLR0915 — one branch per Excel cell type
    from openpyxl import load_workbook  # noqa: PLC0415 — lazy: keep import cost off app startup

    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise SpreadsheetError("That Excel file could not be read.")
    data = bytes(data)
    if len(data) > MAX_IMPORT_BYTES:
        raise SpreadsheetError(
            "That file is larger than 5 MB — split it and import again.")
    # Zip-bomb guard (P10-STRESS): check the archive's declared
    # uncompressed size before openpyxl expands anything — a 200 KB
    # file must not become a 200 MB shared-strings table in memory.
    # FIX13-SEC: declared sizes are attacker-controlled, so actual
    # inflation is stream-validated too before any parser (theme,
    # palette, x14, openpyxl) reads a member.
    import zipfile  # noqa: PLC0415 — lazy, same reason
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > 1_000 or sum(
                    info.file_size for info in infos) \
                    > MAX_XLSX_UNCOMPRESSED:
                raise SpreadsheetError(
                    "That Excel file expands to too much data to "
                    "import safely.")
            from .zip_safety import (
                ZipSafetyError,
                validate_actual_uncompressed,
            )

            try:
                validate_actual_uncompressed(
                    archive, MAX_XLSX_UNCOMPRESSED, 1_000)
            except ZipSafetyError:
                raise SpreadsheetError(
                    "That Excel file expands to too much data to "
                    "import safely.") from None
    except zipfile.BadZipFile as exc:
        raise SpreadsheetError("That Excel file could not be read.") from exc
    theme = _xlsx_theme_colours(data)
    palette = _xlsx_indexed_palette(data)
    x14_icons, x14_bars = _xlsx_x14_rules(data)
    try:
        book = load_workbook(io.BytesIO(data), data_only=False, read_only=False)
    except Exception as exc:
        raise SpreadsheetError("That Excel file could not be read.") from exc
    if len(book.worksheets) > MAX_SHEETS:
        raise SpreadsheetError(
            f"That Excel file has more than {MAX_SHEETS} sheets — "
            "split it and import again.")
    sheets = []
    for ws in book.worksheets:
        cells = {}
        # Iterate the cells that exist, not the declared rectangle:
        # a sparse sheet claiming ZZ1000000 must not make the import
        # walk a billion empty positions.
        existing = getattr(ws, "_cells", None)
        rows = ([list(existing.values())] if isinstance(existing, dict)
                else ws.iter_rows())
        for row in rows:
            for cell in row:
                link = _clean_link(getattr(
                    getattr(cell, "hyperlink", None), "target", None))
                note = _clean_note(getattr(
                    getattr(cell, "comment", None), "text", None))
                if (cell.value is None or cell.value == "") \
                        and not link and not note:
                    continue
                if cell.row > MAX_ROWS or cell.column > MAX_COLS:
                    # Filled data past Sangam's caps: refuse honestly
                    # instead of silently dropping it (P11-STRESS).
                    raise SpreadsheetError(
                        "That Excel file has filled cells beyond "
                        f"row {MAX_ROWS:,} or column "
                        f"{col_to_letters(MAX_COLS)} — move them and "
                        "import again.")
                value = cell.value
                fmt = _fmt_from_xlsx(cell.number_format)
                if value is None or value == "":
                    raw = ""
                elif isinstance(value, bool):
                    raw = "TRUE" if value else "FALSE"
                elif isinstance(value, datetime):
                    # The time is part of the value: 15:30 used to
                    # vanish, leaving only the date (P23-OFFICE).
                    raw, fmt = _datetime_text(value), "date"
                elif isinstance(value, date):
                    raw, fmt = value.isoformat(), "date"
                elif isinstance(value, (int, float)):
                    raw = str(int(value)) if float(value).is_integer() else repr(value)
                else:
                    raw = str(value)
                if raw.startswith("="):
                    raw = _xlsx_union(raw)
                entry = {"v": raw}
                if fmt:
                    entry["fmt"] = fmt
                if link:
                    entry["link"] = link
                if note:
                    entry["note"] = note
                cells[make_ref(cell.row, cell.column)] = entry
        if len(cells) > MAX_CELLS_PER_SHEET:
            raise SpreadsheetError("This file has too many filled cells to import.")
        widths = {}
        hidden_cols = []
        for letters, dim in ws.column_dimensions.items():
            if dim.width and math.isfinite(dim.width):
                widths[letters.upper()] = int(
                    max(0.0, min(dim.width, 200.0)) * 7)
            if getattr(dim, "hidden", None):
                # A grouped dimension covers min..max columns.
                first = getattr(dim, "min", None) \
                    or letters_to_col(str(letters))
                last = getattr(dim, "max", None) or first
                hidden_cols.extend(range(
                    max(1, first), min(MAX_COLS, last) + 1))
        hidden_rows = [row for row, dim in ws.row_dimensions.items()
                       if getattr(dim, "hidden", None)
                       and isinstance(row, int)]
        sheet = _empty_sheet(_clean_sheet_name(ws.title, "Sheet1"))
        freeze_rows = freeze_cols = 0
        if ws.freeze_panes:
            with contextlib.suppress(SpreadsheetError):
                fr, fc = parse_ref(str(ws.freeze_panes))
                freeze_rows, freeze_cols = fr - 1, fc - 1
        print_areas = []
        if getattr(ws, "print_area", None):
            # One or more areas, each possibly sheet-qualified:
            # "'Sheet1'!$A$1:$B$2,'Sheet1'!$D$1:$E$2" (P13).
            for part in str(ws.print_area).split(","):
                tail = part.rsplit("!", 1)[-1].replace("$", "").strip()
                cleaned = _clean_range(tail)
                if cleaned and cleaned not in print_areas:
                    print_areas.append(cleaned)
        sheet.update({"cells": cells, "col_widths": widths,
                      "rows": max(DEFAULT_ROWS, ws.max_row or 0),
                      "cols": max(DEFAULT_COLS, ws.max_column or 0),
                      "freeze_rows": freeze_rows,
                      "freeze_cols": freeze_cols,
                      "charts": _charts_from_xlsx(ws),
                      "filter": _filter_from_xlsx(ws),
                      "print_areas": print_areas,
                      # P24-OFFICE: merges, hidden rows/columns and
                      # rules come along (normalize bounds them).
                      "merges": [str(area) for area in
                                 getattr(ws.merged_cells, "ranges",
                                         []) or []],
                      "hidden_rows": hidden_rows,
                      "hidden_cols": hidden_cols,
                      "validations": _validations_from_xlsx(ws),
                      "conditional": _conditional_from_xlsx(
                          ws, theme, palette,
                          x14_icons.get(ws.title),
                          x14_bars.get(ws.title))})
        if getattr(ws, "sheet_state", "visible") != "visible":
            sheet["hidden"] = True
        sheets.append(sheet)
    if not sheets:
        raise SpreadsheetError("That Excel file has no sheets.")
    # P32-OFFICE: defined names — workbook names on the book,
    # sheet-local names on each sheet. Excel's built-in
    # _xlnm.* names (print area/titles, filter database) ride
    # their own keys already and are not user names.
    names = []

    def collect(defined, sheet_name):
        for entry in list(defined.values())[:MAX_DEFINED_NAMES * 2]:
            name = str(getattr(entry, "name", "") or "")
            ref = str(getattr(entry, "attr_text", "") or "").strip()
            if not name or not ref \
                    or name.lower().startswith("_xlnm."):
                continue
            cleaned = {"name": name,
                       "ref": _xlsx_union(ref)}
            if sheet_name:
                cleaned["sheet"] = sheet_name
            if getattr(entry, "hidden", None):
                cleaned["hidden"] = True
            names.append(cleaned)

    with contextlib.suppress(Exception):
        collect(book.defined_names, None)
    for ws, sheet in zip(book.worksheets, sheets, strict=True):
        with contextlib.suppress(Exception):
            collect(ws.defined_names, sheet["name"])
    # P51B104-F: Excel tables (tableParts) — dropped before,
    # so every structured reference read #VALUE! on import.
    tables = []
    for ws, sheet in zip(book.worksheets, sheets, strict=True):
        raw_tables = getattr(ws, "tables", None)
        values = []
        with contextlib.suppress(Exception):
            values = list(raw_tables.values()) \
                if hasattr(raw_tables, "values") else \
                list(raw_tables or [])
        for table in values:
            columns = [str(getattr(col, "name", "") or "")
                       for col in getattr(
                           table, "tableColumns", None) or []]
            entry = {"name": str(getattr(
                         table, "displayName", None)
                         or getattr(table, "name", "") or ""),
                     "sheet": sheet["name"],
                     "ref": str(getattr(table, "ref", "") or ""),
                     "columns": columns}
            if getattr(table, "totalsRowCount", 0):
                entry["totals"] = True
            if getattr(table, "headerRowCount", 1) == 0:
                entry["no_header"] = True
            tables.append(entry)
    return _finish_imported_charts(
        {"sangam_sheet": 1, "sheets": sheets, "names": names,
         "tables": tables})


def _ods_local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _ods_attr(element, name: str) -> str:
    for key, value in element.attrib.items():
        if _ods_local(key) == name:
            return value
    return ""


def _ods_repeat(element, name: str) -> int:
    try:
        return max(1, min(int(_ods_attr(element, name) or 1), 10_000_000))
    except ValueError:
        return 1


def _ods_cell_parts(cell) -> tuple[str | None, str | None]:
    """(link, note) from a cell's text:a / office:annotation."""
    link = note = None
    for node in cell.iter():
        local = _ods_local(node.tag)
        if local == "a" and link is None:
            link = _clean_link(_ods_attr(node, "href"))
        elif local == "annotation" and note is None:
            paras = ["".join(p.itertext()).strip()
                     for p in node.iter()
                     if _ods_local(p.tag) in ("p", "h")]
            note = _clean_note("\n".join(p for p in paras if p))
    return link, note


def _ods_cell(cell):  # noqa: PLR0911 — one return per cell type
    """(raw, fmt, link, note) for one ODS cell, or None when empty.

    A formula cell imports as its formula (translated to Sangam's
    syntax), exactly as XLSX import keeps Excel formulas; typed
    values keep their type instead of their display text. Links and
    comments ride along (P23-OFFICE) and never leak into the text.
    """
    from .document import odf_formula_to_excel  # noqa: PLC0415 — lazy

    if _ods_local(cell.tag) == "covered-table-cell":
        return None  # merged-cell continuation
    link, note = _ods_cell_parts(cell)
    value_type = _ods_attr(cell, "value-type")
    value = _ods_attr(cell, "value")
    fmt = {"percentage": "percent", "currency": "currency",
           "date": "date"}.get(value_type)
    formula = _ods_attr(cell, "formula")
    if formula:
        # P51B103-F: the same LibreOffice spill mangle as
        # XLSX (SUM([.A1]#)) in ODS) repairs on import.
        return _xlsx_union(
            odf_formula_to_excel(formula)), fmt, link, note
    if value_type in ("float", "percentage", "currency") and value:
        try:
            number = float(value)
        except ValueError:
            return value, fmt, link, note
        raw = str(int(number)) if number.is_integer() \
            and abs(number) < 1e15 else repr(number)
        return raw, fmt, link, note
    if value_type == "date" and _ods_attr(cell, "date-value"):
        stamp = _ods_attr(cell, "date-value")
        parsed = _parse_datetime_text(stamp)
        if parsed is not None:
            return _datetime_text(parsed), "date", link, note
        return stamp[:10], "date", link, note
    if value_type == "time" and _ods_attr(cell, "time-value"):
        match = re.fullmatch(
            r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?",
            _ods_attr(cell, "time-value"))
        if match:
            hours = int(match.group(1) or 0)
            minutes = int(match.group(2) or 0)
            seconds = int(float(match.group(3) or 0))
            raw = f"{hours:02d}:{minutes:02d}"
            if seconds:
                raw += f":{seconds:02d}"
            return raw, None, link, note
    if value_type == "boolean":
        return ("TRUE" if _ods_attr(cell, "boolean-value") == "true"
                else "FALSE"), None, link, note
    paras = []

    def collect(node, in_annotation=False):
        local = _ods_local(node.tag)
        in_annotation = in_annotation or local == "annotation"
        if local in ("p", "h") and not in_annotation:
            # Paragraph text without any annotation nested inside.
            pieces = []

            def text_of(child, skip=False):
                skip = skip or _ods_local(child.tag) == "annotation"
                if not skip and child.text:
                    pieces.append(child.text)
                for grand in child:
                    text_of(grand, skip)
                    if not skip and grand.tail:
                        pieces.append(grand.tail)

            text_of(node)
            text = "".join(pieces).strip()
            if text:
                paras.append(text)
            return
        for child in node:
            collect(child, in_annotation)

    collect(cell)
    if paras or link or note:
        return "\n".join(paras), None, link, note
    return None


# P22-OFFICE: reading back what the ODS exporter (and LibreOffice)
# write — print ranges, database-range filters, embedded charts,
# column widths and frozen panes, mirroring the XLSX import.
_ODS_ADDR = r"(?:'(?:[^']|''|\\')+'|[^\s.:]+)\.\$?[A-Za-z]{1,3}\$?\d+"
_ODS_RANGE_RE = re.compile(_ODS_ADDR + r"(?::" + _ODS_ADDR + r")?")
_ODS_ONE_ADDR_RE = re.compile(
    r"(?:'((?:[^']|''|\\')+)'|([^\s.:]+))\.(\$?[A-Za-z]{1,3}\$?\d+)")


def _parse_ods_range(text: str) -> tuple[str, str, str] | None:
    """``'Marks Sheet'.A1:'Marks Sheet'.C3`` -> (sheet, A1, C3)."""
    found = _ODS_ONE_ADDR_RE.findall(text or "")
    if not found:
        return None
    sheet = (found[0][0] or found[0][1]).replace(
        "''", "'").replace("\\'", "'")
    start = found[0][2].replace("$", "").upper()
    end = found[-1][2].replace("$", "").upper()
    if _clean_range(f"{start}:{end}") is None:
        return None
    return sheet, start, end


def _ods_print_areas(table) -> list[str]:
    areas = []
    for token in _ODS_RANGE_RE.findall(
            _ods_attr(table, "print-ranges")):
        parsed = _parse_ods_range(token)
        if parsed:
            cleaned = _clean_range(f"{parsed[1]}:{parsed[2]}")
            if cleaned and cleaned not in areas:
                areas.append(cleaned)
    return areas[:MAX_PRINT_AREAS]


def _ods_column_widths(root) -> dict[str, int]:
    """Automatic table-column styles -> width in px."""
    widths = {}
    for node in root.iter():
        if _ods_local(node.tag) != "style" \
                or _ods_attr(node, "family") != "table-column":
            continue
        for child in node:
            raw = _ods_attr(child, "column-width")
            match = re.fullmatch(r"([\d.]+)(cm|mm|in|pt)", raw or "")
            if match:
                factor = {"cm": 96 / 2.54, "mm": 96 / 25.4,
                          "in": 96, "pt": 96 / 72}[match.group(2)]
                widths[_ods_attr(node, "name")] = round(
                    float(match.group(1)) * factor)
    return widths


def _chart_component_from_ods(address: str) -> dict | None:
    """One ODS chart address as cells or a defined name
    (P34-OFFICE): ``Lists.A6:Lists.A7`` is cells; a bare
    ``Sales`` or sheet-qualified ``Lists.Sales`` is a name,
    resolved once the workbook's names are collected."""
    text = str(address or "").strip()
    if not text:
        return None
    parsed = _parse_ods_range(text)
    if parsed is not None:
        component = {"range": f"{parsed[1]}:{parsed[2]}"}
        if parsed[0]:
            component["sheet"] = parsed[0]
        return component
    # A named range address: $$Sales, Sales, Lists.Sales or
    # 'My Lists'.Sales (a cell address already parsed above).
    rest = text.lstrip("$")
    sheet = None
    quoted = re.match(r"^'((?:[^']|''|\\')+)'\.(.+)$", rest)
    if quoted:
        sheet = quoted.group(1).replace(
            "''", "'").replace("\\'", "'")
        rest = quoted.group(2).strip().lstrip("$")
    elif "." in rest:
        sheet, rest = rest.split(".", 1)
        sheet, rest = sheet.strip().lstrip("$"), \
            rest.strip().lstrip("$")
        if not sheet:
            return None
    source = f"{_quote_sheet_name(sheet)}!{rest}" if sheet else rest
    if _parse_name_source(source) is None:
        return None
    return {"name": source}


def _chart_from_ods(content: bytes, number: int) -> dict | None:  # noqa: PLR0912 — one branch per malformed chart shape
    """One embedded chart object -> a Sangam chart, best-effort like
    the XLSX chart import: anything unparseable is skipped and the
    data itself always imports. Series components stay as
    written (cells or a defined name, P34-OFFICE);
    _finish_imported_charts resolves and bounds them."""

    try:
        root = parse_xml_no_entities(content)
    except Exception:  # noqa: BLE001 — one bad chart never sinks data
        return None
    chart_el = next((node for node in root.iter()
                     if _ods_local(node.tag) == "chart"
                     and _ods_attr(node, "class")), None)
    if chart_el is None:
        return None
    kind = {"chart:bar": "bar", "chart:line": "line",
            "chart:circle": "pie"}.get(_ods_attr(chart_el, "class"))
    if kind is None:
        return None
    title = ""
    for node in chart_el:
        if _ods_local(node.tag) == "title":
            title = "".join(node.itertext()).strip()
    cats = None
    for node in chart_el.iter():
        if _ods_local(node.tag) == "categories":
            cats = _chart_component_from_ods(
                _ods_attr(node, "cell-range-address"))
            break
    parsed = []
    for node in chart_el.iter():
        if _ods_local(node.tag) != "series":
            continue
        values = _chart_component_from_ods(
            _ods_attr(node, "values-cell-range-address"))
        if values is None:
            continue
        label = _chart_component_from_ods(
            _ods_attr(node, "label-cell-address"))
        # LibreOffice keeps a literal series title as
        # loext:label-string="\"Sales\"" (P35-OFFICE).
        literal = _ods_unquote(
            _ods_attr(node, "label-string")).strip()
        parsed.append({"values": values, "cats": cats,
                       "title": label,
                       "title_literal": literal[:80]
                       if literal else None})
        if len(parsed) >= MAX_CHART_SERIES:
            break
    if not parsed:
        return None
    rows, cols = [], []
    for item in parsed:
        for component in (item["values"], item["cats"]):
            if component and component.get("range"):
                a, _, b = component["range"].partition(":")
                rows += [parse_ref(a)[0], parse_ref(b or a)[0]]
                cols += [parse_ref(a)[1], parse_ref(b or a)[1]]
    rng = (f"{make_ref(min(rows), min(cols))}:"
           f"{make_ref(max(rows), max(cols))}") if rows else "A1:A1"
    return {"id": f"chart{number}", "kind": kind,
            "title": xml_safe(title)[:80], "range": rng,
            "_series": parsed}


def _ods_hidden_table_styles(root) -> set[str]:
    """Table styles that hide their sheet (table:display="false")."""
    hidden = set()
    for node in root.iter():
        if _ods_local(node.tag) != "style" \
                or _ods_attr(node, "family") != "table":
            continue
        for child in node:
            if _ods_local(child.tag) == "table-properties" \
                    and _ods_attr(child, "display") == "false":
                hidden.add(_ods_attr(node, "name"))
    return hidden


# P24-OFFICE ODS rules: LibreOffice writes validations as named
# conditions referenced per cell, and conditional formatting both as
# style:map on cell styles and as calcext ranges (the range-exact
# form). Both are read; calcext wins when present so rules never
# double up.
_ODS_COMPARE_RE = re.compile(
    r"^(?:cell-content\(\)|cell-content-text-length\(\))"
    r"\s*(>=|<=|<>|!=|=|>|<)\s*(.+)$")
_ODS_OPERATORS = {"=": "equal", "!=": "not_equal", "<>": "not_equal",
                  ">": "greater_than", ">=": "greater_than_or_equal",
                  "<": "less_than", "<=": "less_than_or_equal"}
_ODS_SYMBOL_OPERATORS = {v: k for k, v in _ODS_OPERATORS.items()
                         if k != "<>"}


def _ods_split_args(text: str) -> list[str]:
    """Split a condition argument list on top-level , or ; —
    string literals and brackets keep their separators."""
    parts, current, depth, in_string = [], [], 0, False
    for char in text:
        if char == '"':
            in_string = not in_string
        elif not in_string and char in "([":
            depth += 1
        elif not in_string and char in ")]":
            depth -= 1
        if not in_string and depth == 0 and char in ",;":
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if current:
        parts.append("".join(current).strip())
    return [part for part in parts if part != ""]


def _ods_unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return text[1:-1].replace('""', '"')
    return text


def _ods_formula_text(inner: str) -> str:
    """An ODF formula fragment -> Sangam formula text (no '=').
    LibreOffice writes arguments with ';' in some conditions and
    ',' in others; the shared translator handles both via the
    bracket-reference form, so normalise separators first."""
    from .document import odf_formula_to_excel  # noqa: PLC0415 — lazy
    return odf_formula_to_excel(f"of:={inner}")[1:]


def _ods_bound_text(kind: str, arg: str) -> str:
    """An ODS rule bound -> Sangam text (P28-OFFICE).
    LibreOffice writes bracket references ([.$B$1]), functions
    with ';' separators (DATE(2026;1;31), SUM([.$B$1:.$B$2])) and
    quoted literals; all translate to the Excel spelling Sangam
    stores, and DATE()/TIME() literals become plain date/time
    bounds."""
    text = arg.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return _xlsx_bound_text(kind, _ods_unquote(text))
    return _xlsx_bound_text(kind, _ods_formula_text(text))


def _ods_cell_is_bound(arg: str) -> str:
    """An ODS cell-is bound -> Sangam text: quoted text stays
    quoted, DATE()/TIME() literals become plain bounds, bracket
    references and functions translate."""
    text = arg.strip()
    if text.startswith('"'):
        return text
    if _agg_number(text) is not None or _date_of(text) is not None:
        return text
    return _xlsx_bound_text("date", _ods_formula_text(text))


def _ods_validation_rule(condition: str) -> dict | None:  # noqa: PLR0911,PLR0912 — one return per condition shape
    """A table:condition -> validation kind/operator/values."""
    text = condition.strip()
    if text.startswith("of:"):
        text = text[3:]
    kind = None
    for marker, name in (("cell-content-is-whole-number()", "whole"),
                         ("cell-content-is-decimal-number()", "decimal"),
                         ("cell-content-is-date()", "date"),
                         ("cell-content-is-time()", "time")):
        if marker in text:
            kind = name
            text = text.replace(marker, "").strip()
            text = re.sub(r"^and\s+", "", text)
            text = re.sub(r"\s+and$", "", text)
            break
    if "cell-content-is-in-list(" in text:
        inner = text[text.index("(") + 1:text.rindex(")")]
        args = _ods_split_args(inner)
        if args and args[0].startswith("["):
            source = _canonical_list_source(
                _ods_formula_text(args[0]))
            return {"kind": "list", "source": "range",
                    "values": [source or _ods_formula_text(args[0])]}
        if len(args) == 1 and not args[0].startswith('"'):
            # A named range source (P33-OFFICE): LibreOffice
            # writes the bare name, or Sheet.Name for a
            # sheet-local name (verified both ways).
            arg = args[0].strip()
            dotted = re.fullmatch(
                r"(?:'((?:[^']|'')+)'|([A-Za-z_][\w.]*))\.(.+)",
                arg)
            candidate = arg
            if dotted and _valid_defined_name(
                    dotted.group(3).strip()):
                sheet = (dotted.group(1) or dotted.group(2)) \
                    .replace("''", "'")
                candidate = f"{_quote_sheet_name(sheet)}!" \
                    f"{dotted.group(3).strip()}"
            if _parse_name_source(candidate):
                return {"kind": "list", "source": "name",
                        "values": [
                            _canonical_name_source(candidate)]}
        return {"kind": "list",
                "values": [_ods_unquote(arg) for arg in args]}
    if "is-true-formula(" in text:
        inner = text[text.index("(") + 1:text.rindex(")")]
        return {"kind": "custom", "values": [_ods_formula_text(inner)]}
    if "cell-content-text-length" in text:
        kind = "text_length"
    between = re.fullmatch(
        r"cell-content-is-(not-)?between\((.*)\)", text)
    if between:
        args = _ods_split_args(between.group(2))
        if kind is None or len(args) < 2:
            return None
        values = [_ods_bound_text(kind, arg) for arg in args[:2]]
        # The "any value of this type" sentinel bounds Sangam's
        # Excel export writes (P27) mean no bounds at all.
        if not between.group(1) and tuple(values) in (
                ("-999999999999", "999999999999"),
                ("1900-01-01", "9999-12-31"),
                ("00:00", "23:59"), ("0", "32767")):
            return {"kind": kind, "values": []}
        return {"kind": kind,
                "operator": "not_between" if between.group(1)
                else "between",
                "values": values}
    compare = _ODS_COMPARE_RE.match(text)
    if compare and kind is not None:
        return {"kind": kind,
                "operator": _ODS_OPERATORS[compare.group(1)],
                "values": [_ods_bound_text(
                    kind, compare.group(2))]}
    if kind is not None and not text:
        # "Whole number" with no bounds: any value of the type passes.
        return {"kind": kind, "values": []}
    return None


def _ods_conditional_rule(condition: str) -> dict | None:  # noqa: PLR0911,PLR0912 — one return per condition shape
    """A calcext value or style:map condition -> rule kind/operator/
    values (range and style are added by the caller)."""
    text = condition.strip()
    if text in ("duplicate", "unique"):
        return {"kind": text, "values": []}
    top = re.fullmatch(r"(top|bottom)-(elements|percent)\((\d+)\)",
                       text)
    if top:
        rule = {"kind": "top10", "values": [],
                "rank": int(top.group(3))}
        if top.group(2) == "percent":
            rule["percent"] = True
        if top.group(1) == "bottom":
            rule["bottom"] = True
        return rule
    average = re.fullmatch(r"(above|below)(-equal)?-average", text)
    if average:
        rule = {"kind": "average", "values": [],
                "above": average.group(1) == "above"}
        if average.group(2):
            rule["equal"] = True
        return rule
    for prefix, operator in (
            ("contains-text(", "contains"),
            ("not-contains-text(", "not_contains"),
            ("begins-with-text(", "begins_with"),
            ("ends-with-text(", "ends_with")):
        if text.startswith(prefix) and text.endswith(")"):
            return {"kind": "text", "operator": operator,
                    "values": [_ods_unquote(text[len(prefix):-1])]}
    if text.startswith("formula-is(") and text.endswith(")"):
        return {"kind": "formula",
                "values": [_ods_formula_text(text[len("formula-is("):-1])]}
    if text.startswith("is-true-formula(") and text.endswith(")"):
        inner = text[len("is-true-formula("):-1]
        return {"kind": "formula", "values": [_ods_formula_text(inner)]}
    between = re.fullmatch(r"(not-)?between\((.*)\)", text) or \
        re.fullmatch(r"cell-content-is-(not-)?between\((.*)\)", text)
    if between:
        args = _ods_split_args(between.group(2))
        if len(args) < 2:
            return None
        return {"kind": "cell_is",
                "operator": "not_between" if between.group(1)
                else "between",
                "values": [_ods_cell_is_bound(arg)
                           for arg in args[:2]]}
    compare = _ODS_COMPARE_RE.match(text)
    if compare:
        return {"kind": "cell_is",
                "operator": _ODS_OPERATORS[compare.group(1)],
                "values": [_ods_cell_is_bound(compare.group(2))]}
    symbol = re.match(r"^(>=|<=|<>|!=|=|>|<)\s*(.+)$", text)
    if symbol:
        return {"kind": "cell_is",
                "operator": _ODS_OPERATORS[symbol.group(1)],
                "values": [_ods_cell_is_bound(symbol.group(2))]}
    return None


def _ods_style_maps(root) -> tuple[dict, dict]:  # noqa: PLR0912 — one branch per style part
    """(apply-style name -> {fill, font, bold, italic},
    cell-style name -> [(condition, apply name, base address)]).
    Styles are registered under both style:name and display-name:
    calcext references the display name, style:map the internal."""
    apply_styles: dict[str, dict] = {}
    map_styles: dict[str, list] = {}
    for node in root.iter():
        if _ods_local(node.tag) != "style" \
                or _ods_attr(node, "family") != "table-cell":
            continue
        style: dict = {}
        maps = []
        for child in node:
            local = _ods_local(child.tag)
            if local == "table-cell-properties":
                colour = _clean_colour(
                    _ods_attr(child, "background-color"))
                if colour:
                    style["fill"] = colour
            elif local == "text-properties":
                colour = _clean_colour(_ods_attr(child, "color"))
                if colour:
                    style["font"] = colour
                if _ods_attr(child, "font-weight") == "bold":
                    style["bold"] = True
                if _ods_attr(child, "font-style") == "italic":
                    style["italic"] = True
            elif local == "map":
                maps.append((_ods_attr(child, "condition"),
                             _ods_attr(child, "apply-style-name"),
                             _ods_attr(child, "base-cell-address")))
        for name in {_ods_attr(node, "name"),
                     _ods_attr(node, "display-name")} - {""}:
            if style:
                apply_styles[name] = style
            if maps:
                map_styles[name] = maps
    return apply_styles, map_styles


def _coalesce_positions(positions: set) -> list[str]:
    """Exact cell positions -> rectangles (greedy, deterministic),
    so a validation on B2:B3 and B5 stays two rules, not one lie."""
    remaining = set(positions)
    ranges = []
    while remaining:
        r1, c1 = min(remaining)
        c2 = c1
        while (r1, c2 + 1) in remaining:
            c2 += 1
        r2 = r1
        while all((r2 + 1, c) in remaining
                   for c in range(c1, c2 + 1)):
            r2 += 1
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                remaining.discard((r, c))
        ranges.append(f"{make_ref(r1, c1)}:{make_ref(r2, c2)}")
    return ranges


class _PositionTracker:
    """Cell positions for one rule name, bounded: past the cap only
    the bounding box is kept (a whole-column rule must not expand
    into 5,000 stored positions per rule)."""

    def __init__(self):
        self.positions: set = set()
        self.box: list | None = None
        self.overflow = False

    def add(self, row: int, col: int, rows: int, cols: int) -> None:
        r2, c2 = row + rows - 1, col + cols - 1
        if r2 > MAX_ROWS or c2 > MAX_COLS:
            r2, c2 = min(r2, MAX_ROWS), min(c2, MAX_COLS)
        if row > MAX_ROWS or col > MAX_COLS:
            return
        if self.box is None:
            self.box = [row, col, r2, c2]
        else:
            self.box = [min(self.box[0], row), min(self.box[1], col),
                        max(self.box[2], r2), max(self.box[3], c2)]
        if self.overflow or rows * cols > 20_000 \
                or len(self.positions) + rows * cols > 20_000:
            self.overflow = True
            self.positions = set()
            return
        for r in range(row, r2 + 1):
            for c in range(col, c2 + 1):
                self.positions.add((r, c))

    def ranges(self) -> list[str]:
        if self.box is None:
            return []
        if self.overflow:
            r1, c1, r2, c2 = self.box
            return [f"{make_ref(r1, c1)}:{make_ref(r2, c2)}"]
        return _coalesce_positions(self.positions)


def _shift_from_base(formula: str, base: str, row: int,
                     col: int) -> str:
    """A rule formula written relative to its base cell, rewritten
    for the range's top-left cell (the model's convention)."""
    parsed = _parse_ods_range(base) if base else None
    if parsed is None:
        return formula
    base_row, base_col = parse_ref(parsed[1])
    if (base_row, base_col) == (row, col):
        return formula
    fake = {"range": f"{make_ref(base_row, base_col)}:"
                     f"{make_ref(base_row, base_col)}"}
    shifted = _shift_rule_formula(formula, fake, row, col)
    return shifted[1:] if shifted.startswith("=") else shifted


# LibreOffice calcext bound types <-> Sangam's (P25-OFFICE).
_ODS_CFVO_TYPES = {"minimum": "min", "maximum": "max",
                   "number": "num", "percent": "percent",
                   "percentile": "percentile", "formula": "formula"}
_CFVO_TYPES_TO_ODS = {v: k for k, v in _ODS_CFVO_TYPES.items()}


def _ods_cfvo(entry) -> dict:
    """A calcext formatting/color-scale entry -> a rule bound."""
    bound: dict = {"type": _ODS_CFVO_TYPES.get(
        _ods_attr(entry, "type"), "num")}
    if bound["type"] in ("num", "percent", "percentile"):
        bound["value"] = _ods_attr(entry, "value") or "0"
    elif bound["type"] == "formula":
        # LibreOffice writes "=[.$A$1]"; Sangam keeps Excel text.
        inner = _ods_attr(entry, "value").lstrip("=")
        bound["value"] = _ods_formula_text(inner)
    if _ods_attr(entry, "greater-than-or-equal") == "false":
        bound["gte"] = False
    colour = _clean_colour(_ods_attr(entry, "color"))
    if colour:
        bound["colour"] = colour
    return bound


def _ods_calcext_rule(node) -> dict | None:
    """A calcext color-scale / data-bar / icon-set element -> a
    rule (range added by the caller), in LibreOffice's shapes."""
    local = _ods_local(node.tag)
    entries = [child for child in node
               if _ods_local(child.tag) in ("formatting-entry",
                                            "color-scale-entry")]
    if local == "color-scale":
        return {"kind": "colour_scale", "values": [],
                "stops": [_ods_cfvo(entry) for entry in entries]}
    if local == "data-bar":
        rule: dict = {"kind": "data_bar", "values": [],
                      "colour": _clean_colour(
                          _ods_attr(node, "positive-color"))}
        negative = _clean_colour(_ods_attr(node, "negative-color"))
        if negative:
            rule["negative_colour"] = negative
        bounds = [_ods_cfvo(entry) for entry in entries]
        if len(bounds) >= 2:
            rule["min"], rule["max"] = bounds[0], bounds[1]
        if _ods_attr(node, "show-value") == "false":
            rule["show_value"] = False
        for key, attr in (("min_length", "min-length"),
                          ("max_length", "max-length")):
            with contextlib.suppress(ValueError):
                rule[key] = int(_ods_attr(node, attr))
        axis = _ods_attr(node, "axis-position")
        if axis in ("middle", "automatic"):
            rule["axis_position"] = axis
        axis_colour = _clean_colour(_ods_attr(node, "axis-color"))
        if axis_colour and axis_colour != "#000000":
            rule["axis_colour"] = axis_colour
        return rule
    if local == "icon-set":
        rule = {"kind": "icon_set", "values": [],
                "icon_set": _ods_attr(node, "icon-set-type"),
                "thresholds": [_ods_cfvo(entry)
                               for entry in entries]}
        if _ods_attr(node, "reverse") == "true":
            rule["reverse"] = True
        # LibreOffice marks show-value on the set or, in its own
        # files, on the first formatting entry.
        if _ods_attr(node, "show-value") == "false" or (
                entries and _ods_attr(entries[0], "show-value")
                == "false"):
            rule["show_value"] = False
        return rule
    return None


def _ods_sheet(table, fallback_name: str,  # noqa: PLR0915,PLR0912,PLR0913,PLR0917 — cells, widths, layout and rules in one pass
               column_styles: dict | None = None,
               chart_objects: dict | None = None,
               hidden_styles: set | None = None,
               validation_defs: dict | None = None,
               apply_styles: dict | None = None,
               map_styles: dict | None = None) -> dict:
    """One ODS table -> one Sangam sheet, caps enforced honestly."""
    cells: dict[str, dict] = {}
    state = {"row_idx": 0, "row_count": 0, "col_count": 0}
    merges: list[str] = []
    hidden_rows: list[int] = []
    validation_positions: dict[str, _PositionTracker] = {}
    map_positions: dict[tuple, _PositionTracker] = {}

    def track_layout(row_el, entries, repeat_rows: int) -> None:
        """Merges, hidden rows and rule positions (P24-OFFICE),
        tracked even on empty rows — a rule on empty cells or a
        hidden empty row is still layout the user made."""
        first_row = state["row_idx"] + 1
        if _ods_attr(row_el, "visibility") == "collapse":
            hidden_rows.extend(range(
                first_row,
                min(MAX_ROWS, first_row + repeat_rows - 1) + 1))
        for col, repeat, _entry, cell in entries:
            if _ods_local(cell.tag) == "covered-table-cell":
                continue
            spanned_cols = _ods_repeat(cell, "number-columns-spanned")
            spanned_rows = _ods_repeat(cell, "number-rows-spanned")
            if spanned_cols > 1 or spanned_rows > 1:
                merges.append(
                    f"{make_ref(first_row, col + 1)}:"
                    f"{make_ref(first_row + spanned_rows - 1, col + spanned_cols)}")
            name = _ods_attr(cell, "content-validation-name")
            if name and name in (validation_defs or {}):
                validation_positions.setdefault(
                    name, _PositionTracker()).add(
                        first_row, col + 1, repeat_rows, repeat)
            style_name = _ods_attr(cell, "style-name")
            for condition, apply_name, base in \
                    (map_styles or {}).get(style_name, []):
                map_positions.setdefault(
                    (condition, apply_name, base),
                    _PositionTracker()).add(
                        first_row, col + 1, repeat_rows, repeat)

    def add_row(row_el) -> None:  # noqa: PLR0912 — one branch per malformed shape
        entries = []  # (column, repeat, (raw, fmt) | None, element)
        column = 0
        for cell in row_el:
            if _ods_local(cell.tag) not in ("table-cell",
                                            "covered-table-cell"):
                continue
            repeat = _ods_repeat(cell, "number-columns-repeated")
            entries.append((column, repeat, _ods_cell(cell), cell))
            column += repeat
        repeat_rows = _ods_repeat(row_el, "number-rows-repeated")
        track_layout(row_el, entries, repeat_rows)
        if not any(entry for _col, _rep, entry, _el in entries):
            state["row_idx"] += repeat_rows  # padding: position only
            return
        if state["row_idx"] + repeat_rows > MAX_ROWS:
            raise SpreadsheetError(
                "That ODS file has filled cells beyond "
                f"row {MAX_ROWS:,} — move them and import again.")
        for col, rep, entry, _el in entries:
            if entry and col + rep > MAX_COLS:
                raise SpreadsheetError(
                    "That ODS file has filled cells beyond "
                    f"column {col_to_letters(MAX_COLS)} — move them "
                    "and import again.")
        filled = sum(rep for _col, rep, entry, _el in entries if entry)
        if len(cells) + filled * repeat_rows > MAX_CELLS_PER_SHEET:
            raise SpreadsheetError(
                "This file has too many filled cells to import.")
        for offset in range(repeat_rows):
            for col, rep, entry, _el in entries:
                if not entry:
                    continue
                raw, fmt, link, note = entry
                for extra in range(rep):
                    item = {"v": raw}
                    if fmt:
                        item["fmt"] = fmt
                    if link:
                        item["link"] = link
                    if note:
                        item["note"] = note
                    cells[make_ref(state["row_idx"] + offset + 1,
                                   col + extra + 1)] = item
                    state["col_count"] = max(state["col_count"],
                                             col + extra + 1)
        state["row_idx"] += repeat_rows
        state["row_count"] = max(state["row_count"], state["row_idx"])

    def walk(element, depth: int = 0) -> None:
        if depth > 20:
            return
        for child in element:
            local = _ods_local(child.tag)
            if local == "table-row":
                add_row(child)
            elif local in ("table-header-rows", "table-rows",
                           "table-row-group"):
                walk(child, depth + 1)

    walk(table)
    # Column widths: an explicitly styled single column always
    # counts; a repeated run is LibreOffice's padding to column
    # 16384, so it only counts over the columns the data uses.
    widths: dict[str, int] = {}
    hidden_cols: list[int] = []
    column_specs: list[tuple[str, int, bool]] = []

    def collect_columns(element, depth: int = 0) -> None:
        if depth > 4:
            return
        for child in element:
            local = _ods_local(child.tag)
            if local == "table-column":
                column_specs.append((
                    _ods_attr(child, "style-name"),
                    _ods_repeat(child, "number-columns-repeated"),
                    _ods_attr(child, "visibility") == "collapse"))
            elif local in ("table-columns", "table-header-columns"):
                collect_columns(child, depth + 1)

    collect_columns(table)
    position = 0
    for style_name, repeat, collapsed in column_specs:
        px = (column_styles or {}).get(style_name)
        for offset in range(min(repeat, MAX_COLS - position)):
            col = position + offset + 1
            if px and (repeat == 1 or col <= state["col_count"]):
                widths[col_to_letters(col)] = px
            if collapsed:
                hidden_cols.append(col)
        position += repeat
        if position >= MAX_COLS:
            break
    # Embedded chart objects anchored in this table.
    charts = []
    for node in table.iter():
        if _ods_local(node.tag) != "object":
            continue
        href = _ods_attr(node, "href").removeprefix("./")
        content = (chart_objects or {}).get(href)
        if content is None:
            continue
        chart = _chart_from_ods(content, len(charts) + 1)
        if chart is not None:
            if str(chart.get("sheet") or "").lower() == \
                    _ods_attr(table, "name").lower():
                chart.pop("sheet", None)
            charts.append(chart)
        if len(charts) >= MAX_CHARTS_PER_SHEET:
            break
    # Validations: named definitions + the cells referencing them.
    validations = []
    for name, tracker in validation_positions.items():
        definition = (validation_defs or {}).get(name)
        if definition is None:
            continue
        for rng in tracker.ranges():
            rule = {**definition, "range": rng}
            if rule["kind"] == "custom" and rule["values"]:
                r1, c1, _r2, _c2 = _range_bounds(rng)
                rule["values"] = [_shift_from_base(
                    rule["values"][0], rule.pop("base", ""), r1, c1)]
            else:
                rule.pop("base", None)
            validations.append(rule)
    # Conditional formatting: calcext ranges when present (exact),
    # else style:map positions coalesced into ranges.
    conditional = []
    for node in table.iter():
        if _ods_local(node.tag) != "conditional-format":
            continue
        targets = []
        for token in _ODS_RANGE_RE.findall(
                _ods_attr(node, "target-range-address")):
            parsed = _parse_ods_range(token)
            if parsed:
                targets.append(f"{parsed[1]}:{parsed[2]}")
        for cond in node:
            if _ods_local(cond.tag) in ("color-scale", "data-bar",
                                        "icon-set"):
                # P25-OFFICE graded rules ride as their own
                # calcext elements, not conditions.
                graded = _ods_calcext_rule(cond)
                if graded is not None:
                    conditional.extend(
                        {**graded, "range": rng} for rng in targets)
                continue
            if _ods_local(cond.tag) != "condition":
                continue
            parsed_rule = _ods_conditional_rule(
                _ods_attr(cond, "value"))
            if parsed_rule is None:
                continue
            style = (apply_styles or {}).get(
                _ods_attr(cond, "apply-style-name"), {})
            base = _ods_attr(cond, "base-cell-address")
            for rng in targets:
                rule = {**parsed_rule, "range": rng, **style}
                if rule["kind"] == "formula" and rule["values"]:
                    r1, c1, _r2, _c2 = _range_bounds(rng)
                    rule["values"] = [_shift_from_base(
                        rule["values"][0], base, r1, c1)]
                conditional.append(rule)
    if not conditional:
        for (condition, apply_name, base), tracker in \
                map_positions.items():
            parsed_rule = _ods_conditional_rule(condition)
            if parsed_rule is None:
                continue
            style = (apply_styles or {}).get(apply_name, {})
            for rng in tracker.ranges():
                rule = {**parsed_rule, "range": rng, **style}
                if rule["kind"] == "formula" and rule["values"]:
                    r1, c1, _r2, _c2 = _range_bounds(rng)
                    rule["values"] = [_shift_from_base(
                        rule["values"][0], base, r1, c1)]
                conditional.append(rule)
    sheet = _empty_sheet(_clean_sheet_name(
        _ods_attr(table, "name"), fallback_name))
    sheet.update({"cells": cells, "col_widths": widths,
                  "charts": charts,
                  "print_areas": _ods_print_areas(table),
                  "rows": max(DEFAULT_ROWS, state["row_count"]),
                  "cols": max(DEFAULT_COLS, state["col_count"]),
                  "merges": merges,
                  "hidden_rows": hidden_rows,
                  "hidden_cols": hidden_cols,
                  "validations": validations,
                  "conditional": conditional})
    if _ods_attr(table, "style-name") in (hidden_styles or set()):
        sheet["hidden"] = True
    return sheet


def import_ods(data: bytes) -> dict:  # noqa: PLR0912,PLR0915 — cells, filter, freeze and charts in one pass
    """ODS (OpenDocument spreadsheet) bytes -> workbook (P20-OFFICE).

    Stdlib zip/XML only, same caps and honest refusals as XLSX
    import: filled cells past the sheet limits refuse the file
    instead of silently dropping data, while the million repeated
    empty rows/columns every ODS declares as padding just advance
    the position counters.
    """
    import zipfile  # noqa: PLC0415 — lazy, same reason

    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise SpreadsheetError("That ODS file could not be read.")
    data = bytes(data)
    if len(data) > MAX_IMPORT_BYTES:
        raise SpreadsheetError(
            "That file is larger than 5 MB — split it and import again.")
    content = None
    settings_content = None
    styles_content = None
    chart_objects: dict[str, bytes] = {}
    too_big = False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            too_big = len(infos) > 1_000 or sum(
                info.file_size for info in infos) > MAX_XLSX_UNCOMPRESSED
            if not too_big:
                # FIX13-SEC: actual inflation, not the declared
                # sizes, must fit the budget before any member read.
                from .zip_safety import (
                    ZipSafetyError,
                    read_member_capped,
                    validate_actual_uncompressed,
                )

                try:
                    validate_actual_uncompressed(
                        archive, MAX_XLSX_UNCOMPRESSED, 1_000)
                except ZipSafetyError:
                    too_big = True
            if not too_big and "content.xml" in archive.namelist():
                content = read_member_capped(
                    archive, "content.xml", MAX_XLSX_UNCOMPRESSED)
                if "settings.xml" in archive.namelist():
                    settings_content = read_member_capped(
                        archive, "settings.xml", MAX_XLSX_UNCOMPRESSED)
                if "styles.xml" in archive.namelist():
                    # Conditional-format apply styles live here in
                    # LibreOffice files (P24-OFFICE).
                    styles_content = read_member_capped(
                        archive, "styles.xml", MAX_XLSX_UNCOMPRESSED)
                # Embedded chart subdocuments ("Object 1/content.xml").
                for info in infos:
                    if info.filename.endswith("/content.xml") \
                            and info.filename != "content.xml":
                        chart_objects[info.filename.rsplit(
                            "/", 1)[0]] = read_member_capped(
                                archive, info, MAX_XLSX_UNCOMPRESSED)
    except Exception as exc:
        raise SpreadsheetError("That ODS file could not be read.") from exc
    if too_big:
        raise SpreadsheetError(
            "That ODS file expands to too much data to import safely.")
    if content is None:
        raise SpreadsheetError("That ODS file could not be read.")
    try:
        root = parse_xml_no_entities(content)
    except Exception as exc:
        raise SpreadsheetError("That ODS file could not be read.") from exc
    container = next(
        (node for node in root.iter()
         if _ods_local(node.tag) == "spreadsheet"), None)
    tables = [child for child in container
              if _ods_local(child.tag) == "table"] \
        if container is not None else []
    if not tables:
        raise SpreadsheetError("That ODS file has no sheets.")
    if len(tables) > MAX_SHEETS:
        raise SpreadsheetError(
            f"That ODS file has more than {MAX_SHEETS} sheets — "
            "split it and import again.")
    column_styles = _ods_column_widths(root)
    hidden_styles = _ods_hidden_table_styles(root)
    apply_styles, map_styles = _ods_style_maps(root)
    if styles_content:
        try:
            extra_apply, extra_map = _ods_style_maps(
                parse_xml_no_entities(styles_content))
            apply_styles = {**extra_apply, **apply_styles}
            map_styles = {**extra_map, **map_styles}
        except Exception:  # noqa: BLE001 — styles are best-effort
            pass
    # Named validation definitions (P24-OFFICE): cells reference
    # them by name; the definition carries kind/bounds/messages.
    validation_defs: dict[str, dict] = {}
    for node in container:
        if _ods_local(node.tag) != "content-validations":
            continue
        for defn in node:
            if _ods_local(defn.tag) != "content-validation":
                continue
            parsed = _ods_validation_rule(
                _ods_attr(defn, "condition"))
            if parsed is None:
                continue
            if _ods_attr(defn, "allow-empty-cell") in (
                    "true", "false"):
                parsed["allow_blank"] = \
                    _ods_attr(defn, "allow-empty-cell") == "true"
            parsed["base"] = _ods_attr(defn, "base-cell-address")
            for message in defn:
                local = _ods_local(message.tag)
                if local not in ("help-message", "error-message"):
                    continue
                prefix = "prompt" if local == "help-message" \
                    else "error"
                if local == "error-message" and _ods_attr(
                        message, "message-type") in (
                        "warning", "information"):
                    parsed["error_style"] = _ods_attr(
                        message, "message-type")
                title = _ods_attr(message, "title").strip()
                body = " ".join(
                    "".join(par.itertext()).strip()
                    for par in message.iter()
                    if _ods_local(par.tag) in ("p", "h")).strip()
                if title:
                    parsed[f"{prefix}_title"] = title
                if body:
                    parsed[prefix] = body
            validation_defs[_ods_attr(defn, "name")] = parsed
    sheets = [_ods_sheet(table, f"Sheet{index + 1}",
                         column_styles, chart_objects, hidden_styles,
                         validation_defs, apply_styles, map_styles)
              for index, table in enumerate(tables)]
    by_name = {sheet["name"].lower(): sheet for sheet in sheets}
    # Saved filters: database ranges whose conditions all must
    # match. An OR filter cannot be a Sangam filter (every
    # condition must match), so it is left behind rather than
    # approximated into hiding different rows; operators other
    # than contains/equal are skipped the same way.
    for node in container:
        if _ods_local(node.tag) != "database-ranges":
            continue
        for range_el in node:
            if _ods_local(range_el.tag) != "database-range":
                continue
            target = _parse_ods_range(
                _ods_attr(range_el, "target-range-address"))
            if target is None:
                continue
            sheet = by_name.get(target[0].lower())
            if sheet is None or sheet.get("filter"):
                continue
            if any(_ods_local(n.tag) == "filter-or"
                   for n in range_el.iter()):
                continue
            start_col = parse_ref(target[1])[1]
            conditions = []
            for cond in range_el.iter():
                if _ods_local(cond.tag) != "filter-condition":
                    continue
                if _ods_attr(cond, "operator") not in (
                        "contains", "=", "equal"):
                    continue
                try:
                    field = int(_ods_attr(cond, "field-number"))
                except ValueError:
                    continue
                conditions.append({
                    "col": start_col + field,
                    "text": _ods_attr(cond, "value")})
            sheet["filter"] = _clean_filter(conditions)
    # Frozen panes live in settings.xml view settings.
    if settings_content:
        try:
            settings_root = parse_xml_no_entities(settings_content)
        except Exception:  # noqa: BLE001 — freeze is best-effort
            settings_root = None
        if settings_root is not None:
            for entry in settings_root.iter():
                if _ods_local(entry.tag) != "config-item-map-entry":
                    continue
                sheet = by_name.get(
                    _ods_attr(entry, "name").lower())
                if sheet is None:
                    continue
                items = {_ods_attr(item, "name"):
                         (item.text or "").strip()
                         for item in entry
                         if _ods_local(item.tag) == "config-item"}
                for mode_key, pos_key, field in (
                        ("VerticalSplitMode", "VerticalSplitPosition",
                         "freeze_rows"),
                        ("HorizontalSplitMode",
                         "HorizontalSplitPosition", "freeze_cols")):
                    if items.get(mode_key) == "2":
                        with contextlib.suppress(ValueError):
                            sheet[field] = _clean_freeze(
                                int(items.get(pos_key) or 0))
    # P32-OFFICE: defined names — sheet-local named-expressions
    # inside each table, workbook ones under the spreadsheet.
    # A named-range address and a named-expression both convert
    # through the same ODS formula translator cells use.
    from .document import odf_formula_to_excel  # noqa: PLC0415
    names = []

    def collect_named(container_el, sheet_name):
        for holder in container_el:
            if _ods_local(holder.tag) != "named-expressions":
                continue
            for entry in holder:
                local = _ods_local(entry.tag)
                name = _ods_attr(entry, "name").strip()
                if not name or local not in (
                        "named-range", "named-expression"):
                    continue
                if local == "named-range":
                    address = _ods_attr(
                        entry, "cell-range-address").strip()
                    if not address:
                        continue
                    ref = odf_formula_to_excel(
                        f"of:=[{address}]")[1:]
                else:
                    expression = _ods_attr(
                        entry, "expression").strip()
                    if not expression:
                        continue
                    ref = odf_formula_to_excel(
                        f"of:={expression}")[1:]
                cleaned = {"name": name, "ref": ref}
                if sheet_name:
                    cleaned["sheet"] = sheet_name
                if "hidden" in _ods_attr(
                        entry, "range-usable-as").split():
                    # LibreOffice writes a hidden name so
                    # (P35-OFFICE); read it on either shape.
                    cleaned["hidden"] = True
                names.append(cleaned)

    for table, sheet in zip(tables, sheets, strict=True):
        collect_named(table, sheet["name"])
    collect_named(container, None)
    # A checking-rule list reading a workbook name with a dot
    # (My.Name) was read as sheet-qualified (My!Name) before
    # the names were known; against the real sheets/names it
    # separates now (P35-OFFICE).
    for sheet in sheets:
        for rule in sheet.get("validations") or []:
            if rule.get("kind") != "list" \
                    or rule.get("source") != "name" \
                    or not rule.get("values"):
                continue
            parsed = _parse_name_source(rule["values"][0])
            if parsed is None or parsed[0] is None:
                continue
            resolved = _dotted_name_source(
                f"{parsed[0]}.{parsed[1]}",
                [s["name"] for s in sheets], names)
            if resolved is not None:
                rule["values"] = [resolved]
    # P51B104-F: a named database range is how LibreOffice
    # carries an Excel table in ODS (verified: Sales over
    # Sheet1.A1:C5); header/totals are not distinguished
    # there, so the first row reads as the header.
    tables = []
    for node in container:
        if _ods_local(node.tag) != "database-ranges":
            continue
        for range_el in node:
            if _ods_local(range_el.tag) != "database-range":
                continue
            name = _ods_attr(range_el, "name").strip()
            if not name or name.startswith("__Anonymous"):
                continue
            if any(_ods_local(n.tag) == "filter-condition"
                   for n in range_el.iter()):
                continue
            target = _parse_ods_range(
                _ods_attr(range_el, "target-range-address"))
            if target is None:
                continue
            tables.append({"name": name, "sheet": target[0],
                           "ref": f"{target[1]}:{target[2]}"})
    return _finish_imported_charts(
        {"sangam_sheet": 1, "sheets": sheets, "names": names,
         "tables": tables})


def _is_ods(data: bytes) -> bool:
    """True when a zip's stored mimetype member says ODS — so an
    extensionless download still imports as a spreadsheet."""
    import zipfile  # noqa: PLC0415 — lazy

    try:
        # P24-PERF-STRESS: read only a sniff-sized prefix. The
        # whole-member read inflated a crafted 50 MB mimetype
        # (49 KB compressed, 131 MB peak) before import_ods's
        # zip-bomb guard ever ran; the real mimetype is 46
        # bytes, so anything longer is not ODS anyway.
        with zipfile.ZipFile(io.BytesIO(data)) as archive, \
                archive.open("mimetype") as fh:
            return fh.read(128).strip() == \
                b"application/vnd.oasis.opendocument.spreadsheet"
    except Exception:  # noqa: BLE001 — not a zip / no mimetype member
        return False


def import_sheet_file(filename: str, data: bytes) -> dict:
    """CSV, XLSX or ODS bytes -> workbook, by extension (content-checked)."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise SpreadsheetError(
            "Import a .csv, .tsv, .txt, .xlsx or .ods file. "
            "Nothing was imported.")
    data = bytes(data)
    if not isinstance(filename, str):
        filename = ""
    name = filename.lower()
    if name.endswith(".ods") or (data[:2] == b"PK" and _is_ods(data)):
        return import_ods(data)
    if name.endswith(".xlsx") or data[:2] == b"PK":
        return import_xlsx(data)
    if name.endswith((".csv", ".tsv", ".txt")):
        stem = re.sub(r"\.[^.]+$", "", filename or "Sheet1")
        return import_csv(data, stem or "Sheet1")
    raise SpreadsheetError(
        "Import a .csv, .tsv, .txt, .xlsx or .ods file. "
        "Nothing was imported.")


# ------------------------------------------------- P21-OFFICE ODS export
# The other half of P20's ODS import: a Sangam workbook saves as a real
# OpenDocument spreadsheet (LibreOffice's native format) with typed
# cells, translated formulas plus their cached values, column widths,
# a bold header row and frozen panes. P22-OFFICE carries the rest of
# the sheet too: charts as embedded chart objects, the saved filter
# as a database range, print areas as print ranges — the same shapes
# LibreOffice writes. Only a chart that plots nothing is left out,
# and the export note names it — never a silent drop.
_ODS_DATA_STYLES = {
    "percent": ('<number:percentage-style style:name="Npct">'
                '<number:number number:decimal-places="2" '
                'number:min-integer-digits="1"/>'
                '<number:text>%</number:text>'
                '</number:percentage-style>'),
    "currency": ('<number:currency-style style:name="Ncur">'
                 '<number:currency-symbol number:language="en" '
                 'number:country="IN">₹</number:currency-symbol>'
                 '<number:number number:decimal-places="2" '
                 'number:min-integer-digits="1" '
                 'number:grouping="true"/>'
                 '</number:currency-style>'),
    "date": ('<number:date-style style:name="Ndate">'
             '<number:day number:style="long"/><number:text> </number:text>'
             '<number:month number:textual="true"/>'
             '<number:text> </number:text>'
             '<number:year number:style="long"/>'
             '</number:date-style>'),
    "number": ('<number:number-style style:name="Nnum">'
               '<number:number number:decimal-places="2" '
               'number:min-integer-digits="1" number:grouping="true"/>'
               '</number:number-style>'),
}
_ODS_DATA_STYLE_NAMES = {"percent": "Npct", "currency": "Ncur",
                         "date": "Ndate", "number": "Nnum"}


def excel_formula_to_odf(formula: str) -> str | None:  # noqa: PLR0912,PLR0915 — one branch per token shape
    """``=SUM(B2:B3)+Notes!A1`` -> ``of:=SUM([.B2:.B3])+[Notes.A1]``.

    The inverse of document.odf_formula_to_excel, token-based so string
    literals are never rewritten. Returns None when the text is not a
    formula Sangam itself can parse — such a cell exports as the text
    it is, never as a broken formula.
    """
    try:
        _parse_formula(formula)
        tokens = [t for t in _tokenize(formula[1:]) if t[0] != "end"]
    except _CellError:
        return None

    def odf_ref(ref: str, sheet: str | None) -> str:
        if sheet is None:
            return f".{ref}"
        name = sheet[:-1]  # drop the '!'
        if name.startswith("'"):
            name = name[1:-1].replace("''", "'")
            # P51B95-F: ODF doubles the apostrophe
            # ([$'O''Brien'.A1]); \' read #NAME? in LO.
            return f"$'{name.replace(chr(39), chr(39) * 2)}'.{ref}"
        return f"{name}.{ref}"

    out: list[str] = []
    i = 0
    frames: list[str] = []  # P51B94-F '(' kinds: call|group
    array_depth = 0  # P51B92-F: inside {…} ODF spells
    # columns ';' and rows '|' (LO-verified spelling)
    def odf_named_ref(name: str, ref: str) -> str:
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) \
                and not re.fullmatch(r"[A-Za-z]{1,3}\d{1,7}",
                                     name):
            return f"${name}.{ref}"
        return f"$'{name.replace(chr(39), chr(39) * 2)}'.{ref}"

    while i < len(tokens):
        kind, text = tokens[i]
        # P51B96-F 3D reference: Jan:Mar!A1:B2 and the
        # quoted span 'My Sheet:Other Sheet'!A1 both spell
        # [$Jan.A1:$Mar.B2] in ODS (LibreOffice's own
        # spelling, verified); they exported as broken
        # Jan:[Mar.A1] / [$'My Sheet:Other Sheet'.A1].
        span = None
        if kind in ("ident", "ref") and i + 3 < len(tokens) \
                and tokens[i + 1] == ("op", ":") \
                and tokens[i + 2][0] == "sheet" \
                and tokens[i + 3][0] in ("ref", "ident",
                                         "colref", "number",
                                         "rowref"):
            second = tokens[i + 2][1][:-1]
            if second.startswith("'"):
                second = second[1:-1].replace("''", "'")
            span = (text, second, tokens[i + 3], i + 4)
        elif kind == "sheet" and ":" in text \
                and i + 1 < len(tokens) \
                and tokens[i + 1][0] in ("ref", "ident",
                                         "colref", "number",
                                         "rowref"):
            name = text[:-1]
            if name.startswith("'"):
                name = name[1:-1].replace("''", "'")
            first, _, second = name.partition(":")
            if first and second:
                span = (first, second, tokens[i + 1], i + 2)
        if span is not None:
            first, second, (tail_kind, tail), nxt = span
            if tail_kind == "ref":
                start = end = tail
                if nxt + 1 < len(tokens) \
                        and tokens[nxt] == ("op", ":") \
                        and tokens[nxt + 1][0] == "ref":
                    end, nxt = tokens[nxt + 1][1], nxt + 2
            elif nxt + 1 < len(tokens) \
                    and tokens[nxt] == ("op", ":") \
                    and tokens[nxt + 1][0] in (
                        "ident", "colref", "number", "rowref"):
                # P51B105-F whole-column/row 3D in ODS:
                # the bounded rectangle Sangam's grid
                # holds ([$Jan.A1:$Mar.A5000]), never the
                # broken Jan:[$Mar.A:.A] shape.
                far = tokens[nxt + 1][1]
                nxt += 2
                if re.fullmatch(r"\$?[A-Za-z]{1,3}", tail):
                    start = f"{tail.strip('$')}1"
                    end = f"{far.strip('$')}{MAX_ROWS}"
                else:
                    start = f"A{tail.strip('$')}"
                    end = (f"{col_to_letters(MAX_COLS)}"
                           f"{far.strip('$')}")
            else:
                span = None
        if span is not None:
            out.append(
                f"[{odf_named_ref(first, start)}:"
                f"{odf_named_ref(second, end)}]")
            i = nxt
            continue
        sheet = None
        if kind == "sheet" and i + 1 < len(tokens) \
                and tokens[i + 1][0] in ("ref", "ident", "number",
                                         "colref", "rowref"):
            sheet, i = text, i + 1
            kind, text = tokens[i]
        # P51B93-F whole column/row: LO spells [.A:.A],
        # [.1:.1], [.$A:.$B], [$Sheet1.A:.A] (verified).
        if kind in ("ident", "number", "colref", "rowref") \
                and i + 2 < len(tokens) \
                and tokens[i + 1] == ("op", ":") \
                and tokens[i + 2][0] in ("ident", "number",
                                         "colref", "rowref") \
                and (re.fullmatch(r"\$?[A-Za-z]{1,3}", text)
                     and re.fullmatch(r"\$?[A-Za-z]{1,3}",
                                      tokens[i + 2][1])
                     or re.fullmatch(r"\$?\d+", text)
                     and re.fullmatch(r"\$?\d+",
                                      tokens[i + 2][1])):
            first = odf_ref(text, sheet)
            if sheet and not first.startswith("$"):
                first = "$" + first
            out.append(f"[{first}:{odf_ref(tokens[i + 2][1], None)}]")
            i += 3
            continue
        if kind == "ref":
            # A range is one bracket: [.B2:.B3] / [Notes.A1:Notes.B3].
            if i + 2 < len(tokens) and tokens[i + 1] == ("op", ":") \
                    and tokens[i + 2][0] in ("ref", "sheet"):
                end_sheet, end_ref, step = sheet, None, 2
                if tokens[i + 2][0] == "sheet" and i + 3 < len(tokens) \
                        and tokens[i + 3][0] == "ref":
                    end_sheet, end_ref, step = \
                        tokens[i + 2][1], tokens[i + 3][1], 3
                elif tokens[i + 2][0] == "ref":
                    end_ref = tokens[i + 2][1]
                if end_ref is not None:
                    out.append(f"[{odf_ref(text, sheet)}:"
                               f"{odf_ref(end_ref, end_sheet)}]")
                    i += step + 1
                    continue
            out.append(f"[{odf_ref(text, sheet)}]")
        elif kind == "ident" and text.upper() in ("TRUE", "FALSE") \
                and array_depth:
            out.append(text.upper())  # LO writes bare TRUE in {…}
        elif kind == "ident" and text.upper() in ("TRUE", "FALSE") \
                and (i + 1 >= len(tokens) or tokens[i + 1] != ("op", "(")):
            out.append(f"{text.upper()}()")  # ODF spells these as calls
        elif kind == "ident" and i > 0 \
                and tokens[i - 1] in (("op", "("), ("op", ",")) \
                and (i + 1 >= len(tokens)
                     or tokens[i + 1] != ("op", "(")) \
                and text.upper().removeprefix("_XLFN.") \
                .removeprefix("_XLWS.") in KNOWN_FUNCTIONS:
            # P50-OFFICE: an eta-reduced aggregator in
            # argument position rides _xlfn. in ODS too
            # (LibreOffice preserves it, verified).
            upper = text.upper()
            for prefix in ("_XLFN._XLWS.", "_XLFN.",
                           "COM.MICROSOFT."):
                if upper.startswith(prefix):
                    upper = upper[len(prefix):]
                    break
            out.append(f"_xlfn.{upper}")
        elif kind == "ident" and i + 1 < len(tokens) \
                and tokens[i + 1] == ("op", "("):
            # P30-OFFICE ODS spellings, verified against real
            # LibreOffice conversions: TEXTJOIN/CONCAT ride the
            # COM.MICROSOFT. namespace, Excel's _xlfn. prefix
            # drops, everything else shares its name.
            upper = text.upper()
            for prefix in ("_XLFN._XLWS.", "_XLFN.",
                           "COM.MICROSOFT."):
                if upper.startswith(prefix):
                    upper = upper[len(prefix):]
                    break
            if upper in ("TEXTJOIN", "CONCAT", "IFS", "SWITCH",
                         "CEILING", "FLOOR",
                         # P37-OFFICE dotted family: ODS
                         # rides COM.MICROSOFT.* and
                         # LibreOffice calculates it
                         # (verified 24.2.7.2).
                         "STDEV.S", "STDEV.P", "VAR.S",
                         "VAR.P", "MODE.SNGL", "MODE.MULT",
                         "RANK.EQ", "RANK.AVG",
                         "PERCENTILE.INC", "PERCENTILE.EXC",
                         "QUARTILE.INC", "QUARTILE.EXC",
                         "CEILING.MATH", "FLOOR.MATH",
                         "CEILING.PRECISE",
                         "FLOOR.PRECISE",
                         # The .INTL pair and ISO.CEILING
                         # too (verified: LibreOffice
                         # calculates COM.MICROSOFT.* here,
                         # #NAME? bare or _xlfn.).
                         "NETWORKDAYS.INTL",
                         "WORKDAY.INTL", "ISO.CEILING",
                         # P39-OFFICE: PERCENTRANK.INC/.EXC
                         # ride COM.MICROSOFT.* in ODS and
                         # LibreOffice calculates them
                         # (verified); SKEW.P rides its
                         # native SKEWP spelling below and
                         # PDURATION/RRI ride bare.
                         "PERCENTRANK.INC",
                         "PERCENTRANK.EXC",
                         # P40-OFFICE: FORECAST.LINEAR and
                         # COVARIANCE.P/.S ride
                         # COM.MICROSOFT.* in ODS (verified
                         # by LibreOffice conversion); the
                         # rest of the P40 family is native
                         # there and rides bare.
                         "FORECAST.LINEAR",
                         "COVARIANCE.P",
                         "COVARIANCE.S",
                         # P41-OFFICE: the modern
                         # distribution/test family rides
                         # COM.MICROSOFT.* in ODS and
                         # LibreOffice calculates it
                         # (verified; F.DIST/F.INV too,
                         # whose native FDIST/FINV ODS
                         # spellings mean the modern
                         # left tail, not the legacy
                         # right tail). BINOM.DIST.RANGE
                         # and GAMMA are native there and
                         # ride bare, as do the legacy
                         # spellings except the LEGACY.*
                         # set below.
                         "NORM.DIST", "NORM.S.DIST",
                         "NORM.INV", "NORM.S.INV",
                         "LOGNORM.DIST", "LOGNORM.INV",
                         "T.DIST", "T.DIST.RT", "T.DIST.2T",
                         "T.INV", "T.INV.2T", "CHISQ.DIST",
                         "CHISQ.DIST.RT", "CHISQ.INV",
                         "CHISQ.INV.RT", "F.DIST",
                         "F.DIST.RT", "F.INV", "F.INV.RT",
                         "BINOM.DIST", "BINOM.INV",
                         "POISSON.DIST", "EXPON.DIST",
                         "GAMMA.DIST", "GAMMA.INV",
                         "GAMMALN.PRECISE", "BETA.DIST",
                         "BETA.INV", "WEIBULL.DIST",
                         "HYPGEOM.DIST", "NEGBINOM.DIST",
                         "CONFIDENCE.NORM", "CONFIDENCE.T",
                         "Z.TEST", "T.TEST", "CHISQ.TEST",
                         "F.TEST", "ERF.PRECISE",
                         "ERFC.PRECISE",
                         # P43-OFFICE: AGGREGATE rides
                         # COM.MICROSOFT. in ODS and
                         # LibreOffice calculates it
                         # (verified by conversion; bare
                         # reads #NAME? there).
                         "AGGREGATE",
                         # P47-OFFICE: ENCODEURL rides
                         # COM.MICROSOFT. in ODS and
                         # LibreOffice calculates it
                         # (verified; bare and _xlfn.
                         # read #NAME? there, while
                         # _xlfn. in XLSX calculates).
                         "ENCODEURL",
                         # P49-OFFICE: BAHTTEXT rides
                         # COM.MICROSOFT. in ODS and
                         # LibreOffice calculates it
                         # (verified by conversion;
                         # bare reads #NAME? there).
                         "BAHTTEXT",
                         # P51-OFFICE: the ETS four ride
                         # COM.MICROSOFT. in ODS and
                         # LibreOffice calculates them
                         # (verified by conversion).
                         # GAUSS/PHI and the legacy
                         # CONCATENATE/PEARSON/
                         # EUROCONVERT ride bare there.
                         "FORECAST.ETS",
                         "FORECAST.ETS.CONFINT",
                         "FORECAST.ETS.SEASONALITY",
                         "FORECAST.ETS.STAT"):
                # CEILING/FLOOR join the COM.MICROSOFT.
                # spelling (P36-OFFICE, verified): the bare
                # ODF functions have different negative
                # semantics, the Microsoft ones are Excel's
                # legacy pair Sangam evaluates.
                out.append(f"COM.MICROSOFT.{upper}")
            elif upper in ("NORMSDIST", "NORMSINV",
                           "TDIST", "CHIDIST", "CHIINV",
                           "FDIST", "FINV", "CHITEST"):
                # P41-OFFICE: these legacy spellings
                # ride LEGACY.* in ODS (verified:
                # bare CHIDIST/CHIINV/NORMSDIST/
                # NORMSINV/CHITEST read #NAME? in
                # LibreOffice, and bare FDIST/FINV
                # there mean the modern F.DIST/
                # F.INV left tail); import maps
                # LEGACY.* back.
                out.append(f"LEGACY.{upper}")
            elif upper == "DBCS":
                # P51B91-F: legacy DBCS canonicalises
                # to JIS in ODS too (bare DBCS reads
                # #NAME? in LibreOffice, verified).
                out.append("JIS")
            elif upper == "FORMULATEXT":
                # P48-OFFICE: LibreOffice's native ODS
                # spelling (verified by conversion both
                # ways); import maps FORMULA back.
                out.append("FORMULA")
            elif upper == "SKEW.P":
                # LibreOffice's native ODS spelling
                # (P39-OFFICE, verified by conversion);
                # import maps SKEWP back to SKEW.P.
                out.append("SKEWP")
            elif upper in ("LET", "LAMBDA", "ISOMITTED", "MAP",
                           "REDUCE", "SCAN", "BYROW", "BYCOL",
                           "MAKEARRAY", "XMATCH",
                           "TEXTBEFORE", "TEXTAFTER",
                           "CHOOSECOLS", "CHOOSEROWS",
                           "WRAPROWS", "WRAPCOLS",
                           # P37-OFFICE: preserved under
                           # _xlfn. in ODS, #NAME? in
                           # LibreOffice 24.2 (verified);
                           # the export note names them.
                           # Bare REGEXTEST in ODS would
                           # calculate in LibreOffice with
                           # different meaning (it answers
                           # a position, not TRUE/FALSE —
                           # verified), so _xlfn. stays.
                           "TEXTSPLIT", "REGEXTEST",
                           "REGEXEXTRACT",
                           "REGEXREPLACE",
                           # P46-OFFICE: preserved under
                           # _xlfn. in ODS, #NAME? in
                           # LibreOffice 24.2 (verified);
                           # the export note names them.
                           # NUMBERVALUE is native there
                           # and rides bare (verified).
                           "ARRAYTOTEXT",
                           "VALUETOTEXT",
                           # P50-OFFICE: preserved under
                           # _xlfn. in ODS, #NAME? in
                           # LibreOffice 24.2 (verified);
                           # the export note names them.
                           "GROUPBY", "PIVOTBY",
                           "PERCENTOF", "TRIMRANGE",
                           # P51-OFFICE: NUMBERSTRING is
                           # preserved under _xlfn. in
                           # ODS, #NAME? in LibreOffice
                           # 24.2 (verified); the export
                           # note names it.
                           "NUMBERSTRING",
                           # P51B102-F: SINGLE rides
                           # _xlfn. in ODS too (verified:
                           # LibreOffice preserves that
                           # spelling, reads #NAME?).
                           "SINGLE",
                           # P51B103-F: a typed
                           # ANCHORARRAY(A1) rides _xlfn.
                           # in ODS; A1# itself spells
                           # [.A1]# there (LibreOffice's
                           # own spelling, verified).
                           "ANCHORARRAY"):
                # LibreOffice 24.2 preserves _xlfn.LET/LAMBDA
                # but cannot calculate them yet (the export
                # note names them); Sangam/Excel read them
                # back (P32/P33-OFFICE).
                out.append(f"_xlfn.{upper}")
            elif upper in _XLWS_FUNCTIONS:
                # LibreOffice 24.2 cannot calculate these yet
                # (the export note names it); the spelling is
                # preserved so Sangam/Excel read it back.
                out.append(f"_xlfn._xlws.{upper}")
            else:
                out.append(upper)
        elif kind == "op" and text == " ":
            out.append("!")  # P51B94-F ODS intersection
        elif kind == "op" and text == "(":
            prev = tokens[i - 1] if i else None
            frames.append("call" if prev and (
                prev[0] in ("ident", "ref")
                or prev == ("op", ")")) else "group")
            out.append(text)
        elif kind == "op" and text == ")":
            if frames:
                frames.pop()
            out.append(text)
        elif kind == "op" and text == "{":
            array_depth += 1
            out.append(text)
        elif kind == "op" and text == "}":
            array_depth = max(0, array_depth - 1)
            out.append(text)
        elif kind == "op" and text == ",":
            # P51B94-F: a union comma (plain-paren group)
            # spells ~ in ODS; call/array commas stay ;.
            out.append("~" if frames and frames[-1] == "group"
                       and not array_depth else ";")
        elif kind == "op" and text == ";" and array_depth:
            out.append("|")  # ODF array row separator
        else:
            out.append(text)
        i += 1
    return "of:=" + "".join(out)


def _ods_cell_xml(raw: str, fmt: str, value: object,  # noqa: PLR0913,PLR0917,PLR0912 — one cell's full identity, one branch per type
                  style: str | None, link: str | None = None,
                  note: str | None = None,
                  extra_attrs: str = "") -> str:
    """One table:table-cell: typed value + display text, formula with
    its cached result when the cell holds one. A link wraps the
    display text in text:a and a note rides as an annotation, the
    shapes LibreOffice writes (P23-OFFICE)."""
    from .odf import esc, esc_attr  # noqa: PLC0415 — lazy, same reason

    def wrap(text: str) -> str:
        shown = esc(xml_safe(text))
        if link:
            shown = (f'<text:a xlink:href="{esc_attr(link)}" '
                     f'xlink:type="simple">{shown}</text:a>')
        return shown

    annotation = ""
    if note:
        paras = "".join(f"<text:p>{esc(xml_safe(line))}</text:p>"
                        for line in note.split("\n"))
        annotation = ("<office:annotation><dc:creator>Sangam"
                      f"</dc:creator>{paras}</office:annotation>")

    attrs = (f' table:style-name="{style}"' if style else "") \
        + extra_attrs
    formula = excel_formula_to_odf(raw) if raw.startswith("=") else None
    stamp = None if formula else _parse_datetime_text(raw)
    if formula:
        attrs += f' table:formula="{esc_attr(formula)}"'
    elif stamp is not None:
        value = stamp
    else:
        value = _literal(raw)
    if isinstance(value, datetime):
        attrs += (' office:value-type="date" office:date-value="'
                  + value.strftime("%Y-%m-%dT%H:%M:%S") + '"')
        display = _datetime_text(value)
        return (f"<table:table-cell{attrs}>"
                f"<text:p>{wrap(display)}</text:p>{annotation}"
                "</table:table-cell>")
    if isinstance(value, bool):
        attrs += (' office:value-type="boolean" office:boolean-value="'
                  + ("true" if value else "false") + '"')
        display = "TRUE" if value else "FALSE"
    elif isinstance(value, date):
        attrs += (f' office:value-type="date" '
                  f'office:date-value="{value.isoformat()}"')
        display = format_value(value, fmt)
    elif isinstance(value, (int, float)) and math.isfinite(value):
        kind = {"percent": "percentage", "currency": "currency"}.get(
            fmt, "float")
        attrs += f' office:value-type="{kind}" office:value="{value!r}"'
        if kind == "currency":
            attrs += ' office:currency="INR"'
        display = format_value(value, fmt)
    elif isinstance(value, str) and value.startswith("#") and formula:
        attrs += ' office:value-type="error"'
        display = value
    elif raw == "" and not formula:
        if not annotation and not link:
            return f"<table:table-cell{attrs}/>"
        return (f"<table:table-cell{attrs}><text:p>{wrap('')}</text:p>"
                f"{annotation}</table:table-cell>")
    else:
        text = raw if not formula else _to_text(value)
        attrs += ' office:value-type="string"'
        paras = "".join(f"<text:p>{wrap(line)}</text:p>"
                        for line in text.split("\n"))
        return (f"<table:table-cell{attrs}>{paras}{annotation}"
                "</table:table-cell>")
    return (f"<table:table-cell{attrs}>"
            f"<text:p>{wrap(display)}</text:p>{annotation}"
            "</table:table-cell>")


# Calm categorical colours for ODS chart series/slices (paper-friendly,
# no neon): the same family the in-app charts draw with.
_ODS_CHART_COLOURS = ("#4f81bd", "#c0504d", "#9bbb59", "#8064a2",
                      "#4bacc6", "#f79646", "#7f7f7f", "#b08d57")


def _ods_address(sheet_name: str, ref: str) -> str:
    """``'Marks Sheet'.B2`` — quote the sheet name when it needs it."""
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", sheet_name):
        return f"{sheet_name}.{ref}"
    # P51B95-F: '' doubling, not \' (LibreOffice #NAME?).
    return "'" + sheet_name.replace("'", "''") + f"'.{ref}"


def _ods_range_address(sheet_name: str, start: str, end: str) -> str:
    return (f"{_ods_address(sheet_name, start)}:"
            f"{_ods_address(sheet_name, end)}")


def _ods_chart_object(wb: dict, sheet_idx: int, chart: dict,  # noqa: PLR0912,PLR0915 — title, axes, series and cache in one pass
                      values: dict) -> tuple[dict[str, str], str] | None:
    """One chart as an embedded OpenDocument chart subdocument
    (P22-OFFICE), or None when it plots nothing — the caller labels
    that in the export note instead of embedding an empty chart.

    Series/categories point at the real sheet cells, so editing the
    numbers in LibreOffice redraws the chart, exactly as in Sangam
    and in the Excel export. A cached local table carries the
    plotted labels/values for readers that do not recalculate.
    Returns (object parts, notify-on-update ranges)."""
    from .odf import NS, esc, esc_attr  # noqa: PLC0415 — lazy

    layout = _chart_layout(wb, sheet_idx, chart, values)
    data = layout["data"]
    if not data["labels"]:
        return None
    sheet_name = wb["sheets"][layout["source_idx"]]["name"]
    r1, c1, r2, c2 = (layout["r1"], layout["c1"],
                      layout["r2"], layout["c2"])
    series_cols, heading = layout["series_cols"], layout["heading"]
    first_data_row = r1 + (1 if heading else 0)
    kind = {"bar": "chart:bar", "line": "chart:line",
            "pie": "chart:circle"}[chart["kind"]]

    def addr(row: int, col: int) -> str:
        return _ods_address(sheet_name, make_ref(row, col))

    def rng(row_a: int, col_a: int, row_b: int, col_b: int) -> str:
        return (f"{addr(row_a, col_a)}:{addr(row_b, col_b)}")

    styles = [
        '<style:style style:name="ch-title" style:family="chart">'
        '<style:chart-properties chart:auto-position="true"/>'
        '<style:text-properties fo:font-size="14pt" '
        'fo:font-weight="bold"/></style:style>',
        '<style:style style:name="ch-legend" style:family="chart">'
        '<style:chart-properties chart:auto-position="true"/>'
        '<style:text-properties fo:font-size="10pt"/></style:style>',
        '<style:style style:name="ch-plot" style:family="chart">'
        '<style:chart-properties chart:auto-position="true" '
        'chart:auto-size="true" '
        'chart:treat-empty-cells="leave-gap"/></style:style>',
    ]
    for i in range(max(len(series_cols), len(data["labels"]))):
        colour = _ODS_CHART_COLOURS[i % len(_ODS_CHART_COLOURS)]
        styles.append(
            f'<style:style style:name="ch-s{i}" style:family="chart">'
            '<style:graphic-properties draw:stroke="none" '
            f'draw:fill-color="{colour}"/></style:style>')
    title_xml = ""
    if data["title"]:
        title_xml = ('<chart:title chart:style-name="ch-title">'
                     f"<text:p>{esc(xml_safe(data['title']))}</text:p>"
                     "</chart:title>")
    legend_xml = ""
    if layout["multi"] or chart["kind"] == "pie":
        position = "end" if chart["kind"] == "pie" else "bottom"
        legend_xml = (f'<chart:legend chart:legend-position="{position}" '
                      'chart:style-name="ch-legend"/>')
    has_labels_col = c2 > c1
    labels_kind = ("both" if heading and has_labels_col else
                   "row" if heading else
                   "column" if has_labels_col else "none")
    axes = ""
    if has_labels_col:
        axes += ('<chart:axis chart:dimension="x" '
                 'chart:name="primary-x"><chart:categories '
                 f'table:cell-range-address="'
                 f'{esc_attr(rng(first_data_row, c1, r2, c1))}"/>'
                 "</chart:axis>")
    if chart["kind"] != "pie":
        axes += ('<chart:axis chart:dimension="y" '
                 'chart:name="primary-y">'
                 '<chart:grid chart:class="major"/></chart:axis>')
    series_xml = []
    notify = []
    if has_labels_col:
        notify.append(rng(first_data_row, c1, r2, c1))
    for i, col in enumerate(series_cols):
        label_attr = ""
        if heading:
            label_attr = (' chart:label-cell-address="'
                          + esc_attr(rng(r1, col, r1, col)) + '"')
            notify.append(rng(r1, col, r1, col))
        values_range = rng(first_data_row, col, r2, col)
        notify.append(values_range)
        if chart["kind"] == "pie":
            points = "".join(
                f'<chart:data-point chart:style-name="ch-s{j}"/>'
                for j in range(len(data["labels"])))
        else:
            points = (f'<chart:data-point chart:repeated="'
                      f'{len(data["labels"])}"/>')
        series_xml.append(
            f'<chart:series chart:style-name="ch-s{i}" '
            f'chart:values-cell-range-address="'
            f'{esc_attr(values_range)}"{label_attr} '
            f'chart:class="{kind}">{points}</chart:series>')
    # Cached local table: heading row (when there is one) + one row
    # per plotted label, values as plotted (gaps stay empty cells).
    local_rows = []
    if heading:
        head = ["<table:table-cell><text:p/></table:table-cell>"]
        head += ['<table:table-cell office:value-type="string">'
                 f"<text:p>{esc(xml_safe(name))}</text:p>"
                 "</table:table-cell>"
                 for name in (s["name"] for s in data["series"])]
        local_rows.append("<table:table-row>" + "".join(head)
                          + "</table:table-row>")
    for row_idx, label in enumerate(data["labels"]):
        cells = ['<table:table-cell office:value-type="string">'
                 f"<text:p>{esc(xml_safe(label))}</text:p>"
                 "</table:table-cell>"]
        for series in data["series"]:
            value = series["values"][row_idx]
            if value is None:
                cells.append("<table:table-cell/>")
            else:
                cells.append(
                    '<table:table-cell office:value-type="float" '
                    f'office:value="{value!r}"><text:p>'
                    f"{esc(format_value(value, 'general'))}</text:p>"
                    "</table:table-cell>")
        local_rows.append("<table:table-row>" + "".join(cells)
                          + "</table:table-row>")
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-content {NS} office:version="1.2">'
        "<office:automatic-styles>" + "".join(styles)
        + "</office:automatic-styles>"
        "<office:body><office:chart>"
        '<chart:chart svg:width="15cm" svg:height="7.5cm" '
        'xlink:href=".." xlink:type="simple" '
        f'chart:class="{kind}">'
        + title_xml + legend_xml
        + '<chart:plot-area chart:style-name="ch-plot" '
        f'table:cell-range-address="'
        f'{esc_attr(rng(r1, c1, r2, c2))}" '
        f'chart:data-source-has-labels="{labels_kind}" '
        'svg:x="0.3cm" svg:y="1.2cm" svg:width="14.4cm" '
        'svg:height="5.8cm">'
        + axes + "".join(series_xml)
        + "</chart:plot-area>"
        '<table:table table:name="local-table">'
        + "".join(local_rows)
        + "</table:table></chart:chart>"
        "</office:chart></office:body></office:document-content>")
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-styles {NS} office:version="1.2">'
        "<office:styles/></office:document-styles>")
    meta_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-meta {NS} office:version="1.2">'
        "<office:meta><meta:generator>Sangam</meta:generator>"
        "</office:meta></office:document-meta>")
    parts = {"content.xml": content_xml, "styles.xml": styles_xml,
             "meta.xml": meta_xml}
    return parts, " ".join(notify)


# ------------------------------------------------- P24-OFFICE ODS rules
def _ods_formula_inner(formula: str) -> str | None:
    """Sangam formula text (no '=') -> ODF formula fragment."""
    converted = excel_formula_to_odf(
        formula if formula.startswith("=") else f"={formula}")
    return converted[4:] if converted else None


def _ods_bound_value(kind: str, value: str) -> str | None:
    """A stored checking-rule bound -> its ODS spelling
    (P28-OFFICE): literal dates/times as DATE()/TIME() calls,
    expression bounds as ODF formulas with bracket references,
    plain numbers as themselves."""
    text = str(value).strip()
    if kind == "date":
        when = _authored_date(text)
        if when:
            year, month, day = (int(part) for part in
                                when.split("-"))
            return f"DATE({year};{month};{day})"
    elif kind == "time":
        clock = _authored_time(text)
        if clock:
            hour, minute = (int(part) for part in clock.split(":"))
            return f"TIME({hour};{minute};0)"
    elif _agg_number(text) is not None:
        return text
    return _ods_formula_inner(text)


def _ods_cell_is_value(value: str) -> str | None:
    """A stored cell-is bound -> its ODS spelling: quoted text
    and numbers as themselves, date literals as DATE() calls,
    expressions as ODF formulas."""
    text = str(value).strip()
    if text.startswith('"') or _agg_number(text) is not None:
        return text
    when = _authored_date(text)
    if when:
        year, month, day = (int(part) for part in when.split("-"))
        return f"DATE({year};{month};{day})"
    return _ods_formula_inner(text)


def _ods_validation_condition(rule: dict) -> str | None:  # noqa: PLR0911,PLR0912 — one return per rule kind
    """A validation rule -> table:condition, LibreOffice's shapes."""
    values = rule["values"]
    kind = rule["kind"]
    if kind == "list":
        if rule.get("source") == "name":
            # LibreOffice's shape (P33-OFFICE, verified): the
            # bare name, Sheet.Name for a sheet-local name.
            parsed = _parse_name_source(values[0]) if values \
                else None
            if parsed is None:
                return None
            sheet_name, name = parsed
            if sheet_name:
                quoted = ("'" + sheet_name.replace("'", "''")
                          + "'") if not re.fullmatch(
                              r"[A-Za-z][A-Za-z0-9_]*",
                              sheet_name) else sheet_name
                return (f"of:cell-content-is-in-list("
                        f"{quoted}.{name})")
            return f"of:cell-content-is-in-list({name})"
        if rule.get("source") == "range":
            # LibreOffice's bracket shape (P28-OFFICE): the sheet
            # is named once, quoted when it needs it, and the
            # second end is plain — [$'My Lists'.$A$1:.$A$4].
            sheet_name, cleaned = _parse_list_source(values[0])
            if cleaned is None:
                return None
            start, _, end = cleaned.partition(":")
            if sheet_name:
                quoted = ("'" + sheet_name.replace("'", "''")
                          + "'") if not re.fullmatch(
                              r"[A-Za-z][A-Za-z0-9_]*",
                              sheet_name) else sheet_name
                bracket = (f"[${quoted}.${start}:.${end or start}]")
            else:
                bracket = f"[.{start}:.{end or start}]"
            return f"of:cell-content-is-in-list({bracket})"
        options = ";".join(
            '"' + xml_safe(v).replace('"', '""') + '"' for v in values)
        return f"of:cell-content-is-in-list({options})"
    if kind == "custom":
        inner = _ods_formula_inner(values[0])
        return f"of:is-true-formula({inner})" if inner else None
    operator = rule.get("operator") or "equal"
    symbol = _ODS_SYMBOL_OPERATORS.get(operator, "=")
    if kind == "text_length":
        bounds = [_ods_bound_value(kind, value)
                  for value in values[:2]]
        if any(bound is None for bound in bounds):
            return None
        if operator == "between" and len(bounds) > 1:
            return ("of:cell-content-text-length()>="
                    f"{bounds[0]} and "
                    f"cell-content-text-length()<={bounds[1]}")
        if operator == "not_between" and len(bounds) > 1:
            return ("of:cell-content-text-length()<"
                    f"{bounds[0]} or "
                    f"cell-content-text-length()>{bounds[1]}")
        return f"of:cell-content-text-length(){symbol}{bounds[0]}" \
            if bounds else None
    marker = {"whole": "cell-content-is-whole-number()",
              "decimal": "cell-content-is-decimal-number()",
              "date": "cell-content-is-date()",
              "time": "cell-content-is-time()"}.get(kind)
    if marker is None:
        return None
    if not values:
        return f"of:{marker}"
    bounds = [_ods_bound_value(kind, value)
              for value in values[:2]]
    if any(bound is None for bound in bounds):
        return None
    if operator in ("between", "not_between") and len(bounds) > 1:
        neg = "not-" if operator == "not_between" else ""
        return (f"of:{marker} and cell-content-is-{neg}between"
                f"({bounds[0]},{bounds[1]})")
    return f"of:{marker} and cell-content(){symbol}{bounds[0]}"


def _ods_conditional_value(rule: dict) -> str | None:  # noqa: PLR0911 — one return per rule kind
    """A conditional rule -> calcext:value."""
    kind = rule["kind"]
    if kind in ("duplicate", "unique"):
        return kind
    if kind == "top10":
        side = "bottom" if rule.get("bottom") else "top"
        form = "percent" if rule.get("percent") else "elements"
        return f"{side}-{form}({rule['rank']})"
    if kind == "average":
        side = "above" if rule.get("above") else "below"
        equal = "-equal" if rule.get("equal") else ""
        return f"{side}{equal}-average"
    if kind == "text":
        prefix = {"contains": "contains-text",
                  "not_contains": "not-contains-text",
                  "begins_with": "begins-with-text",
                  "ends_with": "ends-with-text"}.get(
                      rule.get("operator") or "contains")
        if prefix is None or not rule["values"]:
            return None
        text = xml_safe(rule["values"][0]).replace('"', '""')
        return f'{prefix}("{text}")'
    if kind == "formula":
        inner = _ods_formula_inner(rule["values"][0]) \
            if rule["values"] else None
        return f"formula-is({inner})" if inner else None
    operator = rule.get("operator") or "equal"
    bounds = [_ods_cell_is_value(value)
              for value in rule["values"][:2]]
    if any(bound is None for bound in bounds):
        return None
    if operator in ("between", "not_between") and len(bounds) > 1:
        neg = "not-" if operator == "not_between" else ""
        return f"{neg}between({bounds[0]},{bounds[1]})"
    if not bounds:
        return None
    return f"{_ODS_SYMBOL_OPERATORS.get(operator, '=')}{bounds[0]}"


def _ods_map_condition(rule: dict) -> str | None:
    """A conditional rule -> style:map condition, for the kinds
    LibreOffice writes that way (cell-is and formula; text and
    duplicate/unique ride in calcext only, as in its own files)."""
    if rule["kind"] == "formula":
        inner = _ods_formula_inner(rule["values"][0]) \
            if rule["values"] else None
        return f"is-true-formula({inner})" if inner else None
    if rule["kind"] != "cell_is" or not rule["values"]:
        return None
    operator = rule.get("operator") or "equal"
    bounds = [_ods_cell_is_value(value)
              for value in rule["values"][:2]]
    if any(bound is None for bound in bounds):
        return None
    if operator in ("between", "not_between") and len(bounds) > 1:
        neg = "not-" if operator == "not_between" else ""
        return (f"cell-content-is-{neg}between"
                f"({bounds[0]},{bounds[1]})")
    if not bounds:
        return None
    symbol = _ODS_SYMBOL_OPERATORS.get(operator, "=")
    return f"cell-content(){symbol}{bounds[0]}"


def _ods_cfvo_attrs(bound: dict, esc_attr) -> str:
    """A rule bound -> calcext entry attributes (LibreOffice's
    shapes: minimum/maximum carry value 0, formulas are ODF)."""
    value = bound.get("value") or "0"
    if bound["type"] == "formula":
        inner = _ods_formula_inner(value)
        value = f"={inner}" if inner else "=0"
    attrs = (f'calcext:value="{esc_attr(xml_safe(value))}" '
             f'calcext:type="{_CFVO_TYPES_TO_ODS[bound["type"]]}"')
    if bound.get("gte") is False:
        attrs += ' calcext:greater-than-or-equal="false"'
    if bound.get("colour"):
        attrs += f' calcext:color="{bound["colour"]}"'
    return attrs


def _ods_graded_xml(rule: dict, esc_attr) -> str | None:
    """A colour-scale / data-bar / icon-set rule -> its calcext
    element, as LibreOffice writes it (P25-OFFICE)."""
    if rule["kind"] == "colour_scale":
        entries = "".join(
            f"<calcext:color-scale-entry "
            f"{_ods_cfvo_attrs(stop, esc_attr)}/>"
            for stop in rule["stops"])
        return f"<calcext:color-scale>{entries}</calcext:color-scale>"
    if rule["kind"] == "data_bar":
        attrs = ""
        if rule.get("show_value") is False:
            attrs += ' calcext:show-value="false"'
        attrs += (f' calcext:min-length="{rule.get("min_length", 10)}"'
                  f' calcext:max-length="{rule.get("max_length", 90)}"'
                  ' calcext:negative-color="'
                  + (rule.get("negative_colour") or "#ff0000") + '"'
                  ' calcext:axis-position="'
                  + (rule.get("axis_position") or "none") + '"'
                  f' calcext:positive-color="{rule["colour"]}"'
                  ' calcext:axis-color="'
                  + (rule.get("axis_colour") or "#000000") + '"')
        entries = "".join(
            f"<calcext:formatting-entry "
            f"{_ods_cfvo_attrs(rule[key], esc_attr)}/>"
            for key in ("min", "max"))
        return f"<calcext:data-bar{attrs}>{entries}</calcext:data-bar>"
    if rule["kind"] == "icon_set":
        attrs = f' calcext:icon-set-type="{rule["icon_set"]}"'
        if rule.get("reverse"):
            attrs += ' calcext:reverse="true"'
        entries = []
        for i, bound in enumerate(rule["thresholds"]):
            extra = ' calcext:show-value="false"' \
                if i == 0 and rule.get("show_value") is False else ""
            entries.append(
                f"<calcext:formatting-entry{extra} "
                f"{_ods_cfvo_attrs(bound, esc_attr)}/>")
        return (f"<calcext:icon-set{attrs}>" + "".join(entries)
                + "</calcext:icon-set>")
    return None


def _ods_name_xml(entry: dict, wb: dict, esc_attr) -> str | None:
    """One defined name as ODS named-range / named-expression
    (P32-OFFICE), the shapes LibreOffice writes. None when the
    expression cannot ride (named in the export note)."""
    if not _name_exportable(entry["ref"]):
        return None
    try:
        node = _parse_formula(_name_ref_formula(entry["ref"]))
    except _CellError:
        return None
    first_sheet = wb["sheets"][0]["name"]
    if node[0] in ("ref", "range"):
        sheet = node[1] or entry.get("sheet") or first_sheet
        start = node[2]
        end = node[3] if node[0] == "range" else node[2]
        address = (f"${_ods_address(sheet, start)}:"
                   f"${_ods_address(sheet, end)}")
        base = f"${_ods_address(sheet, '$A$1')}"
        # LibreOffice's spelling for a hidden name (P35-OFFICE,
        # verified both ways): range-usable-as="hidden".
        hidden = ' table:range-usable-as="hidden"' \
            if entry.get("hidden") else ""
        return (f'<table:named-range '
                f'table:name="{esc_attr(entry["name"])}" '
                f'table:base-cell-address="{esc_attr(base)}" '
                f'table:cell-range-address="{esc_attr(address)}"'
                f'{hidden}/>')
    plain = _structured_to_plain(
        _name_ref_formula(entry["ref"]), wb,
        next((i for i, sh in enumerate(wb["sheets"])
              if sh["name"] == entry.get("sheet")), 0))
    converted = excel_formula_to_odf(plain)
    if converted is None:
        return None
    sheet = entry.get("sheet") or first_sheet
    base = f"${_ods_address(sheet, '$A$1')}"
    return (f'<table:named-expression '
            f'table:name="{esc_attr(entry["name"])}" '
            f'table:base-cell-address="{esc_attr(base)}" '
            f'table:expression="{esc_attr(converted[4:])}"/>')


def export_ods(wb: dict, title: str = "") -> tuple[bytes, str]:  # noqa: PLR0912,PLR0915 — styles, tables, layout, rules and note in one pass
    """Workbook -> (ODS bytes, honest note about anything not carried)."""
    from .odf import NS, esc, esc_attr, package  # noqa: PLC0415 — lazy

    wb = normalize_workbook(wb)
    values_all = evaluate_workbook(wb)
    styles: dict[tuple, str] = {}
    style_xml: list[str] = []
    used_fmts: set[str] = set()
    # Conditional apply styles live in styles.xml, as LibreOffice
    # writes them; map styles (per cell) in automatic styles.
    apply_style_xml: list[str] = []
    apply_names: dict[tuple, str] = {}

    def apply_style(rule: dict) -> str:
        key = (rule.get("fill"), rule.get("font"),
               bool(rule.get("bold")), bool(rule.get("italic")))
        if key not in apply_names:
            name = f"cf{len(apply_names) + 1}"
            apply_names[key] = name
            cell_props = (f'<style:table-cell-properties '
                          f'fo:background-color="{key[0]}"/>'
                          if key[0] else "")
            text_props = ""
            if key[1] or key[2] or key[3]:
                attrs = ""
                if key[1]:
                    attrs += f' fo:color="{key[1]}"'
                if key[2]:
                    attrs += ' fo:font-weight="bold"'
                if key[3]:
                    attrs += ' fo:font-style="italic"'
                text_props = f"<style:text-properties{attrs}/>"
            apply_style_xml.append(
                f'<style:style style:name="{name}" '
                'style:family="table-cell">'
                + cell_props + text_props + "</style:style>")
        return apply_names[key]

    def cell_style(fmt: str, bold: bool, maps: tuple = ()) -> str | None:
        if fmt == "general" and not bold and not maps:
            return None
        key = (fmt, bold, maps)
        if key not in styles:
            name = f"ce{len(styles) + 1}"
            styles[key] = name
            data = _ODS_DATA_STYLE_NAMES.get(fmt)
            if data:
                used_fmts.add(fmt)
            map_xml = "".join(
                f'<style:map style:condition="{esc_attr(condition)}" '
                f'style:apply-style-name="{apply}" '
                f'style:base-cell-address="{esc_attr(base)}"/>'
                for condition, apply, base in maps)
            style_xml.append(
                f'<style:style style:name="{name}" '
                'style:family="table-cell"'
                + (f' style:data-style-name="{data}"' if data else "")
                + ">"
                + ('<style:text-properties fo:font-weight="bold"/>'
                   if bold else "")
                + map_xml
                + "</style:style>")
        return styles[key]

    tables: list[str] = []
    settings: list[str] = []
    database_ranges: list[str] = []
    validation_xml: list[str] = []
    objects: dict[str, dict[str, str]] = {}
    empty_charts = 0
    rule_cells_capped = False
    overlapped_validations = False
    icon_details_ignored = False
    std_dev_ignored = False
    stop_if_true_ignored = False
    fading_bars_ignored = False
    covered_values = 0
    validation_counter = 0
    # Graphic style for chart frames, defined once.
    style_xml.append(
        '<style:style style:name="gr-chart" style:family="graphic">'
        '<style:graphic-properties draw:fill="none" '
        'draw:stroke="none"/></style:style>')
    for sheet_idx, sheet in enumerate(wb["sheets"]):
        sheet_values = values_all[sheet_idx]
        merges = sheet.get("merges") or []
        merge_top: dict[tuple, str] = {}
        covered: set[tuple] = set()
        for area in merges:
            r1, c1, r2, c2 = _range_bounds(area)
            merge_top[(r1, c1)] = area
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 1):
                    if (r, c) != (r1, c1):
                        covered.add((r, c))
                        cell = sheet["cells"].get(make_ref(r, c))
                        if cell and cell.get("v"):
                            covered_values += 1
        # Rule positions to materialise as cells. A rule over a huge
        # range is carried on filled cells only (and named in the
        # note) instead of emitting a million empty cells.
        validation_at: dict[tuple, str] = {}
        for rule in sheet.get("validations") or []:
            condition = _ods_validation_condition(rule)
            if condition is None:
                continue
            validation_counter += 1
            name = f"val{validation_counter}"
            r1, c1, r2, c2 = _range_bounds(rule["range"])
            messages = ""
            for prefix, tag in (("prompt", "help-message"),
                                ("error", "error-message")):
                if rule.get(prefix) or rule.get(f"{prefix}_title") \
                        or (prefix == "error"
                            and rule.get("error_style")):
                    type_attr = (
                        ' table:message-type="'
                        + (rule.get("error_style") or "stop") + '"'
                        if prefix == "error" else "")
                    messages += (
                        f"<table:{tag}{type_attr} "
                        f'table:title="{esc_attr(xml_safe(rule.get(f"{prefix}_title", "")))}" '
                        'table:display="true">'
                        f"<text:p>{esc(xml_safe(rule.get(prefix, '')))}</text:p>"
                        f"</table:{tag}>")
            display_list = (' table:display-list="unsorted"'
                            if rule["kind"] == "list" else "")
            validation_xml.append(
                f'<table:content-validation table:name="{name}" '
                f'table:condition="{esc_attr(condition)}" '
                'table:allow-empty-cell="'
                + ("false" if rule.get("allow_blank") is False
                   else "true")
                + f'"{display_list} table:base-cell-address="'
                + esc_attr(_ods_address(sheet["name"],
                                        make_ref(r1, c1)))
                + f'">{messages}</table:content-validation>')
            if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_CELLS_PER_SHEET:
                rule_cells_capped = True
                positions = [(r, c) for (r, c) in
                             (parse_ref(ref) for ref in sheet["cells"])
                             if r1 <= r <= r2 and c1 <= c <= c2]
            else:
                positions = [(r, c) for r in range(r1, r2 + 1)
                             for c in range(c1, c2 + 1)]
            for pos in positions:
                if pos in validation_at \
                        and validation_at[pos] != name:
                    # An ODS cell names one checking rule; the
                    # last covering rule wins there (named in
                    # the export note, never silent).
                    overlapped_validations = True
                validation_at[pos] = name
        conditional_at: dict[tuple, list] = {}
        conditional_formats: list[str] = []
        for rule in sheet.get("conditional") or []:
            if rule.get("stop_if_true"):
                # ODS has no stop-if-true spelling LibreOffice
                # keeps (verified live, P28-OFFICE); named below.
                stop_if_true_ignored = True
            r1, c1, r2, c2 = _range_bounds(rule["range"])
            graded = _ods_graded_xml(rule, esc_attr)
            if graded is not None:
                target = _ods_range_address(
                    sheet["name"], make_ref(r1, c1),
                    make_ref(r2, c2))
                conditional_formats.append(
                    '<calcext:conditional-format '
                    f'calcext:target-range-address="{esc_attr(target)}">'
                    + graded + "</calcext:conditional-format>")
                # LibreOffice ignores a reversed icon order and
                # hidden icon values in ODS (verified live); the
                # file carries them and the note names the limit.
                if rule["kind"] == "icon_set" and (
                        rule.get("reverse")
                        or rule.get("show_value") is False):
                    icon_details_ignored = True
                # ODS has no fading (gradient) data-bar spelling
                # (P29-OFFICE); bounds, negative colour and axis
                # ride calcext, the fading is named below.
                if rule["kind"] == "data_bar" \
                        and rule.get("gradient"):
                    fading_bars_ignored = True
                continue
            value = _ods_conditional_value(rule)
            if value is None:
                continue
            if rule["kind"] == "average" and rule.get("std_dev"):
                std_dev_ignored = True
            apply_name = apply_style(rule)
            target = _ods_range_address(
                sheet["name"], make_ref(r1, c1), make_ref(r2, c2))
            conditional_formats.append(
                '<calcext:conditional-format '
                f'calcext:target-range-address="{esc_attr(target)}">'
                f'<calcext:condition calcext:apply-style-name="'
                f'{apply_name}" calcext:value="{esc_attr(value)}" '
                'calcext:base-cell-address="'
                + esc_attr(_ods_address(sheet["name"],
                                        make_ref(r1, c1)))
                + '"/></calcext:conditional-format>')
            map_condition = _ods_map_condition(rule)
            if map_condition is None:
                continue
            base = _ods_address(sheet["name"], make_ref(r1, c1))
            if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_CELLS_PER_SHEET:
                rule_cells_capped = True
                positions = [(r, c) for (r, c) in
                             (parse_ref(ref) for ref in sheet["cells"])
                             if r1 <= r <= r2 and c1 <= c <= c2]
            else:
                positions = [(r, c) for r in range(r1, r2 + 1)
                             for c in range(c1, c2 + 1)]
            for pos in positions:
                conditional_at.setdefault(pos, []).append(
                    (map_condition, apply_name, base))
        # Columns: widths and hidden state, runs compressed.
        max_col = max(
            [parse_ref(r)[1] for r in sheet["cells"]]
            + [_range_bounds(a)[3] for a in merges]
            + [letters_to_col(k) for k in sheet["col_widths"]]
            + list(sheet.get("hidden_cols") or [])
            + [1])
        column_parts: list[tuple[str | None, bool, int]] = []
        for col in range(1, max_col + 1):
            letters = col_to_letters(col)
            style_name = None
            if letters in sheet["col_widths"]:
                cm = sheet["col_widths"][letters] * 2.54 / 96
                style_name = f"co{sheet_idx}-{letters}"
                style_xml.append(
                    f'<style:style style:name="{style_name}" '
                    'style:family="table-column">'
                    f'<style:table-column-properties '
                    f'style:column-width="{cm:.2f}cm"/></style:style>')
            collapsed = col in (sheet.get("hidden_cols") or [])
            if column_parts and column_parts[-1][0] == style_name \
                    and column_parts[-1][1] == collapsed \
                    and style_name is None:
                column_parts[-1] = (style_name, collapsed,
                                    column_parts[-1][2] + 1)
            else:
                column_parts.append((style_name, collapsed, 1))
        column_xml = "".join(
            "<table:table-column"
            + (f' table:style-name="{name}"' if name else "")
            + (' table:visibility="collapse"' if collapsed else "")
            + (f' table:number-columns-repeated="{count}"'
               if count > 1 else "")
            + "/>"
            for name, collapsed, count in column_parts)
        # Rows: filled, merged, hidden, rule and chart rows are
        # materialised; plain gaps compress into repeated rows.
        by_row: dict[int, dict[int, str]] = {}

        def put_cell(row: int, col: int, xml: str,
                     by_row=by_row) -> None:
            by_row.setdefault(row, {})[col] = xml

        for ref, cell in sheet["cells"].items():
            row, col = parse_ref(ref)
            if (row, col) in covered:
                continue  # named in the note when it held a value
            fmt = cell.get("fmt", "general")
            extra = ""
            if (row, col) in merge_top:
                r1, c1, r2, c2 = _range_bounds(merge_top[(row, col)])
                extra += (f' table:number-columns-spanned="{c2 - c1 + 1}"'
                          f' table:number-rows-spanned="{r2 - r1 + 1}"')
            if (row, col) in validation_at:
                extra += (' table:content-validation-name="'
                          + validation_at[(row, col)] + '"')
            maps = tuple(conditional_at.get((row, col), []))
            put_cell(row, col, _ods_cell_xml(
                xml_safe(_structured_to_plain(
                    cell["v"], wb, sheet_idx, (row, col))),
                fmt, sheet_values.get(ref),
                cell_style(fmt, row == 1, maps),
                cell.get("link"), cell.get("note"), extra))
        for (row, col), area in merge_top.items():
            if col in by_row.get(row, {}):
                continue
            r1, c1, r2, c2 = _range_bounds(area)
            extra = (f' table:number-columns-spanned="{c2 - c1 + 1}"'
                     f' table:number-rows-spanned="{r2 - r1 + 1}"')
            if (row, col) in validation_at:
                extra += (' table:content-validation-name="'
                          + validation_at[(row, col)] + '"')
            maps = tuple(conditional_at.get((row, col), []))
            put_cell(row, col, _ods_cell_xml(
                "", "general", None,
                cell_style("general", row == 1, maps), None, None,
                extra))
        for row, col in covered:
            put_cell(row, col, "<table:covered-table-cell/>")
        for (row, col), name in validation_at.items():
            if col in by_row.get(row, {}) or (row, col) in covered:
                continue
            maps = tuple(conditional_at.get((row, col), []))
            put_cell(row, col, _ods_cell_xml(
                "", "general", None,
                cell_style("general", row == 1, maps), None, None,
                f' table:content-validation-name="{name}"'))
        for (row, col), maps in conditional_at.items():
            if col in by_row.get(row, {}) or (row, col) in covered:
                continue
            put_cell(row, col, _ods_cell_xml(
                "", "general", None,
                cell_style("general", row == 1, tuple(maps))))
        max_row = max([parse_ref(r)[0] for r in sheet["cells"]]
                      + [_range_bounds(a)[2] for a in merges]
                      + list(sheet.get("hidden_rows") or [])
                      + [1])
        # Charts anchor below the data (the Excel export's layout),
        # each an embedded chart object over the same cells.
        for n, chart in enumerate(sheet["charts"]):
            built = _ods_chart_object(wb, sheet_idx, chart,
                                      sheet_values)
            if built is None:
                empty_charts += 1
                continue
            parts, notify = built
            directory = f"Object {len(objects) + 1}"
            objects[directory] = parts
            anchor = max_row + 2 + n * 16
            put_cell(anchor, 1,
                     "<table:table-cell>"
                     f'<draw:frame draw:name="'
                     f'{esc_attr(xml_safe(chart["title"] or chart["id"]))}" '
                     'draw:style-name="gr-chart" svg:x="0cm" svg:y="0cm" '
                     'svg:width="15cm" svg:height="7.5cm">'
                     f'<draw:object draw:notify-on-update-of-ranges="'
                     f'{esc_attr(notify)}" '
                     f'xlink:href="./{directory}" xlink:type="simple" '
                     'xlink:show="embed" xlink:actuate="onLoad"/>'
                     "</draw:frame></table:table-cell>")
        interesting = set(by_row) | set(sheet.get("hidden_rows") or [])
        if sheet.get("filter"):
            # Empty rows in the filtered range hide too; emit them
            # one by one so each can say so.
            interesting.update(range(1, max_row + 1))
        last_row = max(interesting | {1})

        def row_visibility(row: int, sheet=sheet,
                           sheet_values=sheet_values,
                           max_row=max_row) -> str:
            if row in (sheet.get("hidden_rows") or []):
                return ' table:visibility="collapse"'
            if 1 < row <= max_row and sheet.get("filter") and \
                    row_hidden_by_filter(sheet, sheet_values, row):
                return ' table:visibility="filter"'
            return ""

        rows_xml: list[str] = []
        row = 1
        while row <= last_row:
            if row not in interesting:
                gap_end = row
                while gap_end + 1 <= last_row \
                        and gap_end + 1 not in interesting:
                    gap_end += 1
                rows_xml.append(
                    '<table:table-row table:number-rows-repeated="'
                    f'{gap_end - row + 1}"><table:table-cell/>'
                    "</table:table-row>")
                row = gap_end + 1
                continue
            cells_xml: list[str] = []
            last_col = 0
            for col in sorted(by_row.get(row, {})):
                if col - last_col > 1:
                    cells_xml.append(
                        '<table:table-cell '
                        'table:number-columns-repeated="'
                        f'{col - last_col - 1}"/>')
                cells_xml.append(by_row[row][col])
                last_col = col
            if not cells_xml:
                cells_xml.append("<table:table-cell/>")
            rows_xml.append(
                f"<table:table-row{row_visibility(row)}>"
                + "".join(cells_xml) + "</table:table-row>")
            row += 1
        print_attr = ""
        if sheet.get("print_areas"):
            ranges = " ".join(
                _ods_range_address(sheet["name"],
                                   *area.partition(":")[::2])
                for area in sheet["print_areas"])
            print_attr = f' table:print-ranges="{esc_attr(ranges)}"'
        # A hidden sheet stays hidden: table:display="false" on its
        # table style is the shape LibreOffice writes (P23-OFFICE).
        # Every sheet hidden would leave nothing to open, so the
        # first sheet then stays visible, as in the Excel export.
        table_style = ""
        if sheet.get("hidden") and (
                any(not s.get("hidden") for s in wb["sheets"])
                or sheet_idx > 0):
            style_name = f"ta-hidden-{sheet_idx}"
            style_xml.append(
                f'<style:style style:name="{style_name}" '
                'style:family="table"><style:table-properties '
                'table:display="false"/></style:style>')
            table_style = f' table:style-name="{style_name}"'
        calcext_xml = ""
        if conditional_formats:
            calcext_xml = ("<calcext:conditional-formats>"
                           + "".join(conditional_formats)
                           + "</calcext:conditional-formats>")
        local_names = "".join(
            xml for entry in wb.get("names") or []
            if entry.get("sheet") == sheet["name"]
            and (xml := _ods_name_xml(entry, wb, esc_attr)))
        if local_names:
            local_names = ("<table:named-expressions>" + local_names
                           + "</table:named-expressions>")
        tables.append(
            f'<table:table table:name="{esc_attr(sheet["name"])}"'
            f"{table_style}{print_attr}>"
            + column_xml + "".join(rows_xml) + calcext_xml
            + local_names
            + "</table:table>")
        if sheet.get("filter"):
            # The saved filter as a database range over the used
            # cells: filter buttons on, every condition must match
            # (contains, like the grid and the Excel auto-filter).
            conditions = "".join(
                '<table:filter-condition '
                f'table:field-number="{cond["col"] - 1}" '
                'table:operator="contains" '
                f'table:value="{esc_attr(xml_safe(cond["text"]))}"/>'
                for cond in sheet["filter"])
            target = _ods_range_address(
                sheet["name"], "A1", make_ref(max_row, max_col))
            database_ranges.append(
                '<table:database-range '
                f'table:name="__Anonymous_Sheet_DB__{sheet_idx}" '
                f'table:target-range-address="{esc_attr(target)}" '
                'table:display-filter-buttons="true">'
                "<table:filter><table:filter-and>"
                + conditions
                + "</table:filter-and></table:filter>"
                "</table:database-range>")
        for entry in wb.get("tables") or []:
            if entry["sheet"] != sheet["name"]:
                continue
            r1, c1, r2, c2 = _range_bounds(entry["ref"])
            target = _ods_range_address(
                sheet["name"], make_ref(r1, c1), make_ref(r2, c2))
            database_ranges.append(
                '<table:database-range '
                f'table:name="{esc_attr(entry["name"])}" '
                f'table:target-range-address="{esc_attr(target)}"/>')
        freeze_rows, freeze_cols = sheet["freeze_rows"], sheet["freeze_cols"]
        if freeze_rows or freeze_cols:
            settings.append(
                f'<config:config-item-map-entry '
                f'config:name="{esc_attr(sheet["name"])}">'
                '<config:config-item config:name="HorizontalSplitMode" '
                f'config:type="short">{2 if freeze_cols else 0}'
                "</config:config-item>"
                '<config:config-item '
                'config:name="HorizontalSplitPosition" '
                f'config:type="short">{freeze_cols}</config:config-item>'
                '<config:config-item config:name="VerticalSplitMode" '
                f'config:type="short">{2 if freeze_rows else 0}'
                "</config:config-item>"
                '<config:config-item config:name="VerticalSplitPosition" '
                f'config:type="short">{freeze_rows}</config:config-item>'
                '<config:config-item config:name="ActiveSplitRange" '
                'config:type="short">2</config:config-item>'
                "</config:config-item-map-entry>")
    global_names = "".join(
        xml for entry in wb.get("names") or []
        if not entry.get("sheet")
        and (xml := _ods_name_xml(entry, wb, esc_attr)))
    global_names_xml = ("<table:named-expressions>" + global_names
                        + "</table:named-expressions>"
                        if global_names else "")
    data_styles = "".join(_ODS_DATA_STYLES[fmt] for fmt in sorted(used_fmts))
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-content {NS} office:version="1.2">'
        "<office:automatic-styles>" + data_styles + "".join(style_xml)
        + "</office:automatic-styles>"
        "<office:body><office:spreadsheet>"
        # Sangam's filter/formula matching is literal text, so the
        # file says wildcards/regex are off — a filter for "a*b"
        # must not become a pattern in LibreOffice.
        '<table:calculation-settings table:case-sensitive="false" '
        'table:use-regular-expressions="false" '
        'table:use-wildcards="false"/>'
        + ("<table:content-validations>" + "".join(validation_xml)
           + "</table:content-validations>" if validation_xml else "")
        + "".join(tables)
        + ("<table:database-ranges>" + "".join(database_ranges)
           + "</table:database-ranges>" if database_ranges else "")
        + global_names_xml
        + "</office:spreadsheet></office:body></office:document-content>")
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-styles {NS} office:version="1.2">'
        "<office:styles>" + "".join(apply_style_xml)
        + "</office:styles></office:document-styles>")
    settings_xml = None
    if settings:
        settings_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<office:document-settings {NS} office:version="1.2">'
            "<office:settings>"
            '<config:config-item-set config:name="ooo:view-settings">'
            '<config:config-item-map-indexed config:name="Views">'
            "<config:config-item-map-entry>"
            '<config:config-item-map-named config:name="Tables">'
            + "".join(settings)
            + "</config:config-item-map-named>"
            "</config:config-item-map-entry>"
            "</config:config-item-map-indexed>"
            "</config:config-item-set>"
            "</office:settings></office:document-settings>")
    notes = []
    if empty_charts:
        notes.append(
            f"{empty_charts} chart(s) plot no numbers yet, so "
            "they were not carried into this ODS file — add "
            "numbers to the chart's cells and export again.")
    if overlapped_validations:
        notes.append(
            "Checking rules overlap on some cells, and an ODS "
            "cell can carry only one, so the last rule covering "
            "each such cell is in this ODS file — export as "
            "Excel to keep every rule.")
    if rule_cells_capped:
        notes.append(
            "A checking or highlight rule covers too many cells to "
            "mark every one in this ODS file, so it was carried on "
            "the filled cells only — export as Excel to keep the "
            "full range.")
    if icon_details_ignored:
        notes.append(
            "A reversed icon order or hidden icon values are "
            "written in this ODS file, but LibreOffice may not "
            "show them — export as Excel to keep them everywhere.")
    if stop_if_true_ignored:
        notes.append(
            "A highlight rule that stops checking lower rules "
            "is written in this ODS file without the stop, so "
            "lower rules may also colour its cells there — "
            "export as Excel to keep the stop.")
    if fading_bars_ignored:
        notes.append(
            "A fading (gradient) data bar is written as a solid "
            "bar in this ODS file — export as Excel to keep the "
            "fading.")
    if std_dev_ignored:
        notes.append(
            "An above/below-average rule measured in standard "
            "deviations is written as a plain average rule in "
            "this ODS file — export as Excel to keep the "
            "measurement.")
    if covered_values:
        notes.append(
            f"{covered_values} value(s) sat inside merged cells, "
            "where only the top-left value shows, so they were not "
            "carried into this ODS file.")
    dropped_names = [entry["name"] for entry in wb.get("names") or []
                     if _ods_name_xml(entry, wb, esc_attr) is None]
    if dropped_names:
        notes.append(
            f"The named range {dropped_names[0]} could not be "
            "carried into this ODS file because its formula "
            "could not be read.")
    # A hidden name pointing at cells stays hidden in ODS
    # (P35-OFFICE); one holding a formula/value will show in
    # LibreOffice's name lists — named, not silent.
    shown_names = []
    for entry in wb.get("names") or []:
        if not entry.get("hidden"):
            continue
        try:
            node = _parse_formula(_name_ref_formula(entry["ref"]))
        except _CellError:
            continue
        if node[0] not in ("ref", "range"):
            shown_names.append(entry["name"])
    if shown_names:
        notes.append(
            f"The hidden named range {shown_names[0]} holds a "
            "formula, so it will show in LibreOffice's name "
            "lists in this ODS file — export as Excel to keep "
            "it hidden.")
    return package("ods", content_xml, styles_xml,
                   xml_safe(title or wb["sheets"][0]["name"]),
                   settings_xml=settings_xml,
                   objects=objects or None), " ".join(notes)
