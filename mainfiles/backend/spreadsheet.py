"""spreadsheet.py — P10-SHEET + P11/P12-OFFICE: grid, formulas, charts.

A sheet artifact's content is either legacy CSV text (Phase 9) or a JSON
workbook: {"sangam_sheet": 1, "active": 0, "sheets": [{"name", "cells":
{"A1": {"v": raw, "fmt": optional, "link": optional safe URL,
"note": optional cell comment}}, "col_widths": {"A": px},
"hidden": true when the sheet was hidden in the file it came from
(P23-OFFICE: links, notes and hidden sheets survive import/export),
"rows", "cols", "freeze_rows", "freeze_cols",
"filter": [{"col", "text"}, ...] | None (every condition must match;
the P12 single {"col", "text"} dict still reads), "print_areas":
["A1:C9", ...] with "print_area" kept as the derived first area for
older readers (a lone P12 print_area still reads), "charts": [{"id",
"kind": "bar|line|pie", "title", "range": "A1:B6", "multi": true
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
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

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
    m = _REF_RE.match(ref.strip())
    if not m:
        raise SpreadsheetError(f"Not a cell reference: {ref!r}")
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
    text = str(raw or "").strip()
    if len(text) > MAX_LINK_CHARS or not _SAFE_LINK_RE.match(text):
        return None
    return text


def _clean_note(raw: object) -> str | None:
    text = str(raw or "").strip()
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


def _clean_charts(raw: object) -> list[dict]:  # noqa: PLR0912 — one branch per malformed shape
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise SpreadsheetError("A sheet in this workbook is malformed.")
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
    for item in items:
        cleaned = _clean_range(item)
        if cleaned and cleaned not in areas:
            areas.append(cleaned)
    return areas[:MAX_PRINT_AREAS]


def _clean_freeze(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, min(MAX_FREEZE, value))


def _clean_sheet_name(name: object, fallback: str) -> str:
    text = re.sub(r"[\[\]:*?/\\]", " ", str(name or "")).strip()[:31]
    return text or fallback


def normalize_workbook(data: object) -> dict:  # noqa: PLR0912,PLR0915 — one branch per malformed shape; validation reads top-down
    if not isinstance(data, dict) or data.get("sangam_sheet") != 1:
        raise SpreadsheetError("This is not a Sangam spreadsheet workbook.")
    sheets_in = data.get("sheets")
    if not isinstance(sheets_in, list) or not sheets_in:
        raise SpreadsheetError("A spreadsheet needs at least one sheet.")
    if len(sheets_in) > MAX_SHEETS:
        raise SpreadsheetError(f"A spreadsheet can have at most {MAX_SHEETS} sheets.")
    sheets, seen = [], set()
    for i, raw in enumerate(sheets_in):
        if not isinstance(raw, dict):
            raise SpreadsheetError("A sheet in this workbook is malformed.")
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
            value = "" if value is None else str(value)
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
            raise SpreadsheetError("A sheet in this workbook is malformed.")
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
        })
    active = data.get("active") if isinstance(data.get("active"), int) \
        and not isinstance(data.get("active"), bool) else 0
    return {"sangam_sheet": 1, "active": max(0, min(active, len(sheets) - 1)),
            "sheets": sheets}


def serialize_workbook(wb: dict) -> str:
    return json.dumps(normalize_workbook(wb), ensure_ascii=False,
                      separators=(",", ":"))


def is_workbook_content(content: str) -> bool:
    text = (content or "").lstrip()
    return text.startswith("{") and '"sangam_sheet"' in text[:200]


def parse_workbook(content: str) -> dict:
    """Workbook JSON, or legacy CSV text, or empty -> a fresh workbook."""
    text = content or ""
    if is_workbook_content(text):
        try:
            return normalize_workbook(json.loads(text))
        except (json.JSONDecodeError, RecursionError) as exc:
            raise SpreadsheetError("This spreadsheet file is damaged.") from exc
    if not text.strip():
        return normalize_workbook({"sangam_sheet": 1, "sheets": [_empty_sheet()]})
    return import_csv(text.encode("utf-8"), "Sheet1")


# --------------------------------------------------------------- tokenising
_TOKEN_RE = re.compile(r"""
    \s*(?:
      (?P<string>"(?:[^"]|"")*")
    | (?P<sheet>'(?:[^']|'')+'!|[A-Za-z_][A-Za-z0-9_.]*!)
    | (?P<number>\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)
    | (?P<ref>\$?[A-Za-z]{1,3}\$?\d{1,7})
    | (?P<ident>[A-Za-z_][A-Za-z0-9_.]*)
    | (?P<op><=|>=|<>|[-+*/^&%(),:<>=\#])
    )""", re.VERBOSE)


def _tokenize(formula: str) -> list[tuple[str, str]]:
    tokens, pos = [], 0
    while pos < len(formula):
        if formula[pos].isspace():
            pos += 1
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
    def __init__(self, tokens):
        self.tokens, self.i = tokens, 0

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
        node = self.unary()
        if self.peek() == ("op", "^"):
            self.next()
            node = ("bin", "^", node, self.power())
        return node

    def unary(self):
        if self.peek() in [("op", "-"), ("op", "+")]:
            op = self.next()[1]
            return ("unary", op, self.unary())
        node = self.primary()
        while self.peek() == ("op", "%"):
            self.next()
            node = ("unary", "%", node)
        return node

    def primary(self):  # noqa: PLR0912,PLR0911 — one branch per primary form in the grammar
        kind, value = self.next()
        if kind == "number":
            return ("num", float(value) if any(c in value for c in ".eE") else int(value))
        if kind == "string":
            return ("str", value[1:-1].replace('""', '"'))
        if kind == "op" and value == "(":
            node = self.comparison()
            self.expect(")")
            return node
        if kind == "op" and value == "#":  # a literal #REF! left by a delete
            while self.peek()[0] == "ident":
                self.next()
            if self.peek() == ("op", "!"):
                self.next()
            raise _CellError("#REF!")
        sheet = None
        if kind == "sheet":
            sheet = value[:-1]
            if sheet.startswith("'"):
                sheet = sheet[1:-1].replace("''", "'")
            kind, value = self.next()
        if kind == "ref":
            if self.peek() == ("op", "("):  # e.g. LOG10( — a function, not a ref
                return self.call(value, sheet)
            if self.peek() == ("op", ":"):
                self.next()
                k2, v2 = self.next()
                if k2 == "sheet":
                    k2, v2 = self.next()
                if k2 != "ref":
                    raise _CellError("#REF!")
                return ("range", sheet, value, v2)
            return ("ref", sheet, value)
        if kind == "ident":
            upper = value.upper()
            if upper in ("TRUE", "FALSE") and self.peek() != ("op", "("):
                return ("bool", upper == "TRUE")
            if self.peek() == ("op", "("):
                return self.call(value, sheet)
            raise _CellError("#NAME?")
        raise _CellError("#VALUE!")

    def call(self, name, sheet):
        if sheet is not None:
            raise _CellError("#NAME?")
        self.expect("(")
        args = []
        if self.peek() != ("op", ")"):
            args.append(self.comparison())
            while self.peek() == ("op", ","):
                self.next()
                args.append(self.comparison())
        self.expect(")")
        return ("call", name.upper(), args)


def _parse_formula(formula: str):
    try:
        return _Parser(_tokenize(formula[1:])).parse()
    except RecursionError:
        raise _CellError("#VALUE!") from None  # nested past any real formula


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


def _to_number(value):  # noqa: PLR0911 — one return per accepted shape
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
    raise _CellError("#VALUE!")


def _agg_number(value):
    """The number an aggregate (SUM/COUNT/…) sees in a cell, or None.

    Numeric text counts — a leading-zero code is text in the grid
    (P23-OFFICE) but a total over it must not silently drop it.
    Plain words, booleans and dates never count."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str) and _NUM_RE.match(value.strip()):
        try:
            return _to_number(value)
        except _CellError:
            return None
    return None


def _to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _to_bool(value) -> bool:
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
    if isinstance(value, bool) or value is None or isinstance(value, date):
        return value
    if isinstance(value, int) and value.bit_length() > MAX_INT_BITS:
        raise _CellError("#VALUE!")
    if isinstance(value, float) and not math.isfinite(value):
        raise _CellError("#VALUE!")
    if isinstance(value, str) and len(value) > MAX_RESULT_CHARS:
        raise _CellError("#VALUE!")
    return value


class _Evaluator:
    def __init__(self, wb: dict):
        self.wb = wb
        self.by_name = {s["name"].lower(): i for i, s in enumerate(wb["sheets"])}
        self.cache: dict[tuple[int, str], object] = {}
        self.visiting: set[tuple[int, str]] = set()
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

    def cell_value(self, sheet_idx: int, ref: str):
        row, col = parse_ref(ref)
        if row < 1 or row > MAX_ROWS or col > MAX_COLS:
            raise _CellError("#REF!")
        key = (sheet_idx, make_ref(row, col))
        if key in self.cache:
            value = self.cache[key]
            if isinstance(value, _CellError):
                raise value
            return value
        if key in self.visiting:
            raise _CellError("#CIRC!")
        cell = self.wb["sheets"][sheet_idx]["cells"].get(key[1])
        if cell is None:
            return None
        raw = cell.get("v", "")
        if not raw.startswith("="):
            value = _literal(raw)
            self.cache[key] = value
            return value
        self.visiting.add(key)
        try:
            value = _guard(self.node(_parse_formula(raw), sheet_idx))
            if isinstance(value, list):  # a bare range in a cell
                if len(value) == 1:
                    value = value[0]
                else:
                    raise _CellError("#VALUE!")  # noqa: TRY301 — cached by the except below, by design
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
        self.cache[key] = value
        return value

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
            state["nonempties"].append(
                prev_nonempty + (1 if value is not None and value != "" else 0))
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
        idx, r1, c1, r2, c2 = self._range_bounds(node, sheet_idx)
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
                result = sum(1 for v in values if v is not None and v != "")
            elif name in ("AND", "OR"):
                vals = [_to_bool(v) for v in values if v is not None]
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

    def node(self, node, sheet_idx: int):  # noqa: PLR0911 — one return per node kind
        kind = node[0]
        if kind in ("num", "str", "bool"):
            return _guard(node[1])
        if kind == "ref":
            return self.cell_value(self.sheet_index(node[1], sheet_idx), node[2])
        if kind == "range":
            idx, r1, c1, r2, c2 = self._range_bounds(node, sheet_idx)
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
            values = [self.cell_value(idx, make_ref(r, c))
                      for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
            self._range_cache[key] = values
            return values
        if kind == "unary":
            value = _to_number(self.scalar(node[2], sheet_idx))
            return _guard(-value if node[1] == "-"
                          else value / 100 if node[1] == "%" else value)
        if kind == "bin":
            return self.binary(node[1], node[2], node[3], sheet_idx)
        if kind == "call":
            return self.call(node[1], node[2], sheet_idx)
        raise _CellError("#VALUE!")

    def scalar(self, node, sheet_idx: int):
        value = self.node(node, sheet_idx)
        if isinstance(value, list):
            if len(value) == 1:
                return value[0]
            raise _CellError("#VALUE!")
        return value

    def binary(self, op, left_node, right_node, sheet_idx):  # noqa: PLR0912,PLR0911 — one branch per operator
        left = self.scalar(left_node, sheet_idx)
        right = self.scalar(right_node, sheet_idx)
        if op == "&":
            return _guard(_to_text(left) + _to_text(right))
        if op in ("=", "<>", "<", "<=", ">", ">="):
            return self.compare(op, left, right)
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
                raise _CellError("#VALUE!")
            return _guard(result)
        raise _CellError("#VALUE!")

    @staticmethod
    def compare(op, left, right) -> bool:
        # An empty cell compares as "" against text and 0 against
        # numbers, like Excel — so =IF(B2="","",…) works on blanks.
        if left is None:
            left = "" if isinstance(right, str) else 0
        if right is None:
            right = "" if isinstance(left, str) else 0
        if isinstance(left, str) and isinstance(right, str):
            a, b = left.lower(), right.lower()
        elif isinstance(left, str) != isinstance(right, str) and not (
                isinstance(left, bool) or isinstance(right, bool)):
            # Mixed text/number, like Excel: never equal, numbers sort
            # before text — so =IF(F2="",…) is false when F2 is 90.
            rank = lambda v: 1 if isinstance(v, str) else 0  # noqa: E731
            a, b = rank(left), rank(right)
            if op in ("=", "<>"):
                return (a == b) if op == "=" else (a != b)
        elif isinstance(left, date) and isinstance(right, date):
            a, b = left, right
        elif isinstance(left, bool) or isinstance(right, bool):
            a, b = _to_bool(left), _to_bool(right)
        else:
            a, b = _to_number(left), _to_number(right)
        return {"=": a == b, "<>": a != b, "<": a < b, "<=": a <= b,
                ">": a > b, ">=": a >= b}[op]

    def flat(self, args, sheet_idx) -> list:
        out = []
        for arg in args:
            value = self.node(arg, sheet_idx)
            out.extend(value if isinstance(value, list) else [value])
        return out

    def numbers(self, args, sheet_idx) -> list:
        return [n for v in self.flat(args, sheet_idx)
                if (n := _agg_number(v)) is not None]

    def call(self, name, args, sheet_idx):  # noqa: PLR0912,PLR0911,PLR0915 — one branch per spreadsheet function; a dispatch table would hide arity/laziness
        # Lazy forms first: IF / IFERROR must not evaluate the dead branch.
        if name == "IF":
            if len(args) not in (2, 3):
                raise _CellError("#VALUE!")
            cond = _to_bool(self.scalar(args[0], sheet_idx))
            if cond:
                return self.scalar(args[1], sheet_idx)
            return self.scalar(args[2], sheet_idx) if len(args) == 3 else False
        if name == "IFERROR":
            if len(args) != 2:
                raise _CellError("#VALUE!")
            try:
                return self.scalar(args[0], sheet_idx)
            except _CellError:
                return self.scalar(args[1], sheet_idx)
        if name in ("SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA",
                    "AND", "OR", "CONCAT") \
                and len(args) == 1 and args[0][0] == "range":
            return self._range_aggregate(name, args[0], sheet_idx)
        if name in ("SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA"):
            if name == "COUNTA":
                return sum(1 for v in self.flat(args, sheet_idx)
                           if v is not None and v != "")
            nums = self.numbers(args, sheet_idx)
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
            vals = [_to_bool(v) for v in self.flat(args, sheet_idx) if v is not None]
            if not vals:
                raise _CellError("#VALUE!")
            return all(vals) if name == "AND" else any(vals)
        scalar = lambda i: self.scalar(args[i], sheet_idx)  # noqa: E731
        num = lambda i: _to_number(scalar(i))  # noqa: E731
        if name == "NOT" and len(args) == 1:
            return not _to_bool(scalar(0))
        if name == "ROUND" and len(args) in (1, 2):
            digits = int(num(1)) if len(args) == 2 else 0
            return round(float(num(0)), digits)
        if name == "ABS" and len(args) == 1:
            return abs(num(0))
        if name == "SQRT" and len(args) == 1:
            if num(0) < 0:
                raise _CellError("#VALUE!")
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
            try:
                return date(int(num(0)), int(num(1)), int(num(2)))
            except ValueError:
                raise _CellError("#VALUE!") from None
        if name in ("YEAR", "MONTH", "DAY") and len(args) == 1:
            value = scalar(0)
            if isinstance(value, str) and _DATE_RE.match(value.strip()):
                value = _literal(value)
            if not isinstance(value, date):
                raise _CellError("#VALUE!")
            return {"YEAR": value.year, "MONTH": value.month, "DAY": value.day}[name]
        if name == "TODAY" and not args:
            return date.today()
        raise _CellError("#NAME?")


def evaluate_workbook(wb: dict) -> list[dict]:
    """Computed value per filled cell, per sheet. Errors are error-code
    strings ("#DIV/0!" etc.), never exceptions."""
    wb = normalize_workbook(wb)
    ev = _Evaluator(wb)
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
        out.append(values)
    return out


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
_REF_TOKEN_RE = re.compile(
    r'"(?:[^"]|"")*"'                       # string literal: leave alone
    r"|'(?:[^']|'')+'!"                     # quoted sheet name
    r"|[A-Za-z_][A-Za-z0-9_.]*!"            # sheet name
    r"|(?P<ref>\$?[A-Za-z]{1,3}\$?\d{1,7})(?!\()")  # cell ref, not a call


def rewrite_formula(formula: str, fn) -> str:
    """Apply fn(ref_text) -> new ref text (or '#REF!') to every cell ref
    outside string literals."""
    if not formula.startswith("="):
        return formula

    def repl(m: re.Match) -> str:
        return fn(m.group("ref")) if m.group("ref") else m.group(0)

    return _REF_TOKEN_RE.sub(repl, formula)


def _shift_ref(ref: str, d_row: int, d_col: int,  # noqa: PLR0913,PLR0917 — the shift's full identity; callers pass it positionally once
               row_at: int | None, col_at: int | None,
               delete_row: int | None = None, delete_col: int | None = None,
               relative_only: bool = False) -> str:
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
        if at is not None and not 1 <= at <= cap:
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

    def rewrite(raw: str) -> str:
        return rewrite_formula(raw, lambda ref: _shift_ref(
            ref, 1 if insert_row_at else 0, 1 if insert_col_at else 0,
            insert_row_at, insert_col_at, delete_row_at, delete_col_at))

    cells = {}
    for ref, cell in sheet["cells"].items():
        spot = moved(*parse_ref(ref))
        if spot is None:
            continue
        cells[make_ref(*spot)] = {**cell, "v": rewrite(cell["v"])}
    sheet["cells"] = cells
    # Formulas on other sheets that point here shift too (same-sheet refs
    # on other sheets are theirs, not ours — only qualified refs to this
    # sheet). Keep it simple and correct for the common case: qualified.
    name = sheet["name"].lower()
    for idx, other in enumerate(wb["sheets"]):
        if idx == sheet_idx:
            continue
        for cell in other["cells"].values():
            raw = cell["v"]
            if raw.startswith("=") and "!" in raw:
                cell["v"] = _rewrite_qualified(raw, name, rewrite)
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


def _rewrite_qualified(formula: str, sheet_name: str, rewrite) -> str:
    pattern = re.compile(
        r"(?P<sheet>'(?:[^']|'')+'!|[A-Za-z_][A-Za-z0-9_.]*!)"
        r"(?P<ref>\$?[A-Za-z]{1,3}\$?\d{1,7})")

    def repl(m: re.Match) -> str:
        name = m.group("sheet")[:-1]
        if name.startswith("'"):
            name = name[1:-1].replace("''", "'")
        if name.lower() != sheet_name:
            return m.group(0)
        return m.group("sheet") + rewrite("=" + m.group("ref"))[1:]

    return pattern.sub(repl, formula)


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
    for row in range(min(r1, r2), max(r1, r2) + 1):
        for col in range(min(c1, c2), max(c1, c2) + 1):
            if (row, col) == (src_row, src_col):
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


def chart_data(wb: dict, sheet_idx: int, chart: dict) -> dict:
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
    rng = _clean_range(chart.get("range"))
    if rng is None or chart.get("kind") not in CHART_KINDS:
        raise SpreadsheetError("That chart is not readable.")
    start, _, end = rng.partition(":")
    r1, c1 = parse_ref(start)
    r2, c2 = parse_ref(end)
    values = evaluate_workbook(wb)[sheet_idx]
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
    return {"id": chart.get("id", ""), "kind": chart["kind"],
            "title": title or "Chart", "range": rng, "multi": multi,
            "labels": labels, "values": series[0]["values"],
            "series": series}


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
        r"|(?P<sheet>'(?:[^']|'')+'!|[A-Za-z_][A-Za-z0-9_.]*!)?"
        r"(?:(?P<range>\$?[A-Za-z]{1,3}\$?\d{1,7}:\$?[A-Za-z]{1,3}\$?\d{1,7})"
        r"|(?P<ref>\$?[A-Za-z]{1,3}\$?\d{1,7})(?!\())")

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
            "That CSV file could not be read (a field may be too "
            "long). Split very long text and import again.") from exc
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
    sheet = wb["sheets"][sheet_idx]
    values = evaluate_workbook(wb)[sheet_idx]
    if not sheet["cells"]:
        return b""
    max_row = max(parse_ref(r)[0] for r in sheet["cells"])
    max_col = max(parse_ref(r)[1] for r in sheet["cells"])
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
            line.append(_csv_safe(text))
        writer.writerow(line)
    return buf.getvalue().encode("utf-8")


_XLSX_FORMATS = {"currency": "₹#,##0.00", "number": "#,##0.00",
                 "percent": "0.00%", "date": "dd mmm yyyy"}


def _chart_layout(wb: dict, sheet_idx: int, chart: dict,
                  values: dict) -> dict:
    """Which columns a chart plots, shared by the Excel and ODS
    exporters so the two files can never draw different charts."""
    data_info = chart_data(wb, sheet_idx, chart)
    start, _, end = chart["range"].partition(":")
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
    return {"data": data_info, "r1": r1, "c1": c1, "r2": r2, "c2": c2,
            "multi": multi, "picked": picked,
            "series_cols": series_cols,
            "heading": _chart_heading(values, r1, series_cols,
                                      multi or bool(picked))}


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
    for sheet_idx, sheet in enumerate(wb["sheets"]):
        ws = book.create_sheet(sheet["name"])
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
                target.value = xml_safe(raw)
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
            if picked:
                # One reference per picked column (P13): Excel series
                # need not be neighbours.
                for col in series_cols:
                    xl_chart.add_data(
                        Reference(ws, min_col=col, max_col=col,
                                  min_row=r1, max_row=r2),
                        titles_from_data=heading)
            else:
                data = Reference(ws, min_col=series_cols[0],
                                 max_col=series_cols[-1],
                                 min_row=r1, max_row=r2)
                xl_chart.add_data(data, titles_from_data=heading)
            if c2 > c1:
                cats = Reference(ws, min_col=c1,
                                 min_row=r1 + (1 if heading else 0),
                                 max_row=r2)
                xl_chart.set_categories(cats)
            if multi:
                xl_chart.legend.position = "b"
            elif chart["kind"] != "pie":
                xl_chart.legend = None
            ws.add_chart(xl_chart, f"A{max_row + 2 + n * 16}")
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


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
            charts.append(chart)
        if len(charts) >= MAX_CHARTS_PER_SHEET:
            break
    return charts


def _chart_from_xlsx(raw, number: int) -> dict | None:
    kind = {"BarChart": "bar", "LineChart": "line",
            "PieChart": "pie"}.get(type(raw).__name__)
    if kind is None or not getattr(raw, "series", None):
        return None

    def ref_of(obj):
        formula = getattr(getattr(obj, "numRef", None), "f", None) \
            or getattr(getattr(obj, "strRef", None), "f", None) \
            or getattr(obj, "f", None)
        if not formula:
            return None
        tail = str(formula).rsplit("!", 1)[-1].replace("$", "")
        return _clean_range(tail)

    # Every series, not just the first (P12): a multi-series Excel
    # chart comes back as a multi chart over labels + all its columns.
    parsed = []
    for series in raw.series[:MAX_CHART_SERIES]:
        values_ref = ref_of(getattr(series, "val", None))
        if values_ref is None:
            continue
        cats_ref = ref_of(
            getattr(getattr(series, "cat", None), "numRef", None)
            or getattr(getattr(series, "cat", None), "strRef", None)
            or getattr(series, "cat", None))
        # The series title usually points at the heading cell just
        # above the values; when it does, the heading row rejoins the
        # range (best-effort improvement over P11, which lost it).
        title_ref = ref_of(getattr(getattr(series, "title", None),
                                   "strRef", None)
                           or getattr(series, "title", None))
        parsed.append((values_ref, cats_ref, title_ref))
    if not parsed:
        return None
    rows, cols = [], []
    for values_ref, cats_ref, title_ref in parsed:
        for ref in (values_ref, cats_ref):
            if ref:
                a, _, b = ref.partition(":")
                rows += [parse_ref(a)[0], parse_ref(b or a)[0]]
                cols += [parse_ref(a)[1], parse_ref(b or a)[1]]
        if title_ref:
            t_row, t_col = parse_ref(title_ref.partition(":")[0])
            v_row = parse_ref(values_ref.partition(":")[0])[0]
            if t_row == v_row - 1:
                rows.append(t_row)
                cols.append(t_col)
    rng = (f"{make_ref(min(rows), min(cols))}:"
           f"{make_ref(max(rows), max(cols))}")
    title = ""
    raw_title = getattr(raw, "title", None)
    try:
        title = raw_title.tx.rich.p[0].r[0].t or ""
    except (AttributeError, IndexError, TypeError):
        title = str(raw_title) if isinstance(raw_title, str) else ""
    chart = {"id": f"chart{number}", "kind": kind,
             "title": str(title)[:80], "range": rng}
    if len(parsed) > 1 and kind != "pie":
        chart["multi"] = True
        # Non-neighbour series columns come back as picked columns
        # (P13); a contiguous block stays plain multi, as before.
        series_cols = [parse_ref(v.partition(":")[0])[1]
                       for v, _c, _t in parsed]
        label_col = min(cols)
        if series_cols != list(range(label_col + 1,
                                     label_col + 1 + len(series_cols))):
            chart["cols"] = series_cols
    return chart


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


def import_xlsx(data: bytes) -> dict:  # noqa: PLR0912,PLR0915 — one branch per Excel cell type
    from openpyxl import load_workbook  # noqa: PLC0415 — lazy: keep import cost off app startup

    if len(data) > MAX_IMPORT_BYTES:
        raise SpreadsheetError(
            "That file is larger than 5 MB — split it and import again.")
    # Zip-bomb guard (P10-STRESS): check the archive's declared
    # uncompressed size before openpyxl expands anything — a 200 KB
    # file must not become a 200 MB shared-strings table in memory.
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
    except zipfile.BadZipFile as exc:
        raise SpreadsheetError("That Excel file could not be read.") from exc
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
        for letters, dim in ws.column_dimensions.items():
            if dim.width and math.isfinite(dim.width):
                widths[letters.upper()] = int(
                    max(0.0, min(dim.width, 200.0)) * 7)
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
                      "print_areas": print_areas})
        if getattr(ws, "sheet_state", "visible") != "visible":
            sheet["hidden"] = True
        sheets.append(sheet)
    if not sheets:
        raise SpreadsheetError("That Excel file has no sheets.")
    return normalize_workbook({"sangam_sheet": 1, "sheets": sheets})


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
        return odf_formula_to_excel(formula), fmt, link, note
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
_ODS_ADDR = r"(?:'(?:[^']|\\')+'|[^\s.:]+)\.\$?[A-Za-z]{1,3}\$?\d+"
_ODS_RANGE_RE = re.compile(_ODS_ADDR + r"(?::" + _ODS_ADDR + r")?")
_ODS_ONE_ADDR_RE = re.compile(
    r"(?:'((?:[^']|\\')+)'|([^\s.:]+))\.(\$?[A-Za-z]{1,3}\$?\d+)")


def _parse_ods_range(text: str) -> tuple[str, str, str] | None:
    """``'Marks Sheet'.A1:'Marks Sheet'.C3`` -> (sheet, A1, C3)."""
    found = _ODS_ONE_ADDR_RE.findall(text or "")
    if not found:
        return None
    sheet = (found[0][0] or found[0][1]).replace("\\'", "'")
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


def _chart_from_ods(content: bytes, number: int) -> dict | None:  # noqa: PLR0912 — one branch per malformed chart shape
    """One embedded chart object -> a Sangam chart, best-effort like
    the XLSX chart import: anything unparseable is skipped and the
    data itself always imports."""
    import xml.etree.ElementTree as ET  # noqa: PLC0415 — lazy

    try:
        root = ET.fromstring(content)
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
            cats = _parse_ods_range(
                _ods_attr(node, "cell-range-address"))
            break
    parsed = []
    for node in chart_el.iter():
        if _ods_local(node.tag) != "series":
            continue
        values = _parse_ods_range(
            _ods_attr(node, "values-cell-range-address"))
        if values is None:
            continue
        label = _parse_ods_range(
            _ods_attr(node, "label-cell-address"))
        parsed.append((values, label))
        if len(parsed) >= MAX_CHART_SERIES:
            break
    if not parsed:
        return None
    rows, cols = [], []
    for values, label in parsed:
        for ref in (values[1], values[2]):
            rows.append(parse_ref(ref)[0])
            cols.append(parse_ref(ref)[1])
        if label and parse_ref(label[1])[0] == \
                parse_ref(values[1])[0] - 1:
            rows.append(parse_ref(label[1])[0])
            cols.append(parse_ref(label[1])[1])
    if cats:
        for ref in (cats[1], cats[2]):
            rows.append(parse_ref(ref)[0])
            cols.append(parse_ref(ref)[1])
    chart = {"id": f"chart{number}", "kind": kind,
             "title": xml_safe(title)[:80],
             "range": f"{make_ref(min(rows), min(cols))}:"
                      f"{make_ref(max(rows), max(cols))}"}
    if len(parsed) > 1 and kind != "pie":
        chart["multi"] = True
        series_cols = [parse_ref(v[1])[1] for v, _label in parsed]
        if series_cols != list(range(min(cols) + 1,
                                     min(cols) + 1 + len(series_cols))):
            chart["cols"] = series_cols
    return chart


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


def _ods_sheet(table, fallback_name: str,  # noqa: PLR0915 — cells, widths and charts in one pass
               column_styles: dict | None = None,
               chart_objects: dict | None = None,
               hidden_styles: set | None = None) -> dict:
    """One ODS table -> one Sangam sheet, caps enforced honestly."""
    cells: dict[str, dict] = {}
    state = {"row_idx": 0, "row_count": 0, "col_count": 0}

    def add_row(row_el) -> None:  # noqa: PLR0912 — one branch per malformed shape
        entries = []  # (column, repeat, (raw, fmt) | None)
        column = 0
        for cell in row_el:
            if _ods_local(cell.tag) not in ("table-cell",
                                            "covered-table-cell"):
                continue
            repeat = _ods_repeat(cell, "number-columns-repeated")
            entries.append((column, repeat, _ods_cell(cell)))
            column += repeat
        repeat_rows = _ods_repeat(row_el, "number-rows-repeated")
        if not any(entry for _col, _rep, entry in entries):
            state["row_idx"] += repeat_rows  # padding: position only
            return
        if state["row_idx"] + repeat_rows > MAX_ROWS:
            raise SpreadsheetError(
                "That ODS file has filled cells beyond "
                f"row {MAX_ROWS:,} — move them and import again.")
        for col, rep, entry in entries:
            if entry and col + rep > MAX_COLS:
                raise SpreadsheetError(
                    "That ODS file has filled cells beyond "
                    f"column {col_to_letters(MAX_COLS)} — move them "
                    "and import again.")
        filled = sum(rep for _col, rep, entry in entries if entry)
        if len(cells) + filled * repeat_rows > MAX_CELLS_PER_SHEET:
            raise SpreadsheetError(
                "This file has too many filled cells to import.")
        for offset in range(repeat_rows):
            for col, rep, entry in entries:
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
    column_specs: list[tuple[str, int]] = []

    def collect_columns(element, depth: int = 0) -> None:
        if depth > 4:
            return
        for child in element:
            local = _ods_local(child.tag)
            if local == "table-column":
                column_specs.append((
                    _ods_attr(child, "style-name"),
                    _ods_repeat(child, "number-columns-repeated")))
            elif local in ("table-columns", "table-header-columns"):
                collect_columns(child, depth + 1)

    collect_columns(table)
    position = 0
    for style_name, repeat in column_specs:
        px = (column_styles or {}).get(style_name)
        for offset in range(min(repeat, MAX_COLS - position)):
            col = position + offset + 1
            if px and (repeat == 1 or col <= state["col_count"]):
                widths[col_to_letters(col)] = px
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
            charts.append(chart)
        if len(charts) >= MAX_CHARTS_PER_SHEET:
            break
    sheet = _empty_sheet(_clean_sheet_name(
        _ods_attr(table, "name"), fallback_name))
    sheet.update({"cells": cells, "col_widths": widths,
                  "charts": charts,
                  "print_areas": _ods_print_areas(table),
                  "rows": max(DEFAULT_ROWS, state["row_count"]),
                  "cols": max(DEFAULT_COLS, state["col_count"])})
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
    import xml.etree.ElementTree as ET  # noqa: PLC0415 — lazy
    import zipfile  # noqa: PLC0415 — lazy, same reason

    if len(data) > MAX_IMPORT_BYTES:
        raise SpreadsheetError(
            "That file is larger than 5 MB — split it and import again.")
    content = None
    settings_content = None
    chart_objects: dict[str, bytes] = {}
    too_big = False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            too_big = len(infos) > 1_000 or sum(
                info.file_size for info in infos) > MAX_XLSX_UNCOMPRESSED
            if not too_big and "content.xml" in archive.namelist():
                content = archive.read("content.xml")
                if "settings.xml" in archive.namelist():
                    settings_content = archive.read("settings.xml")
                # Embedded chart subdocuments ("Object 1/content.xml").
                for info in infos:
                    if info.filename.endswith("/content.xml") \
                            and info.filename != "content.xml":
                        chart_objects[info.filename.rsplit(
                            "/", 1)[0]] = archive.read(info.filename)
    except Exception as exc:
        raise SpreadsheetError("That ODS file could not be read.") from exc
    if too_big:
        raise SpreadsheetError(
            "That ODS file expands to too much data to import safely.")
    if content is None:
        raise SpreadsheetError("That ODS file could not be read.")
    try:
        root = ET.fromstring(content)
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
    sheets = [_ods_sheet(table, f"Sheet{index + 1}",
                         column_styles, chart_objects, hidden_styles)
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
            settings_root = ET.fromstring(settings_content)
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
    return normalize_workbook({"sangam_sheet": 1, "sheets": sheets})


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
    name = (filename or "").lower()
    if name.endswith(".ods") or (data[:2] == b"PK" and _is_ods(data)):
        return import_ods(data)
    if name.endswith(".xlsx") or data[:2] == b"PK":
        return import_xlsx(data)
    if name.endswith((".csv", ".tsv", ".txt")):
        stem = re.sub(r"\.[^.]+$", "", filename or "Sheet1")
        return import_csv(data, stem or "Sheet1")
    raise SpreadsheetError("Import a .csv, .xlsx or .ods file.")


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


def excel_formula_to_odf(formula: str) -> str | None:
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
            return f"$'{name.replace(chr(39), chr(92) + chr(39))}'.{ref}"
        return f"{name}.{ref}"

    out: list[str] = []
    i = 0
    while i < len(tokens):
        kind, text = tokens[i]
        sheet = None
        if kind == "sheet" and i + 1 < len(tokens) \
                and tokens[i + 1][0] == "ref":
            sheet, i = text, i + 1
            kind, text = tokens[i]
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
                and (i + 1 >= len(tokens) or tokens[i + 1] != ("op", "(")):
            out.append(f"{text.upper()}()")  # ODF spells these as calls
        elif kind == "op" and text == ",":
            out.append(";")  # ODF argument separator
        else:
            out.append(text)
        i += 1
    return "of:=" + "".join(out)


def _ods_cell_xml(raw: str, fmt: str, value: object,  # noqa: PLR0913,PLR0917,PLR0912 — one cell's full identity, one branch per type
                  style: str | None, link: str | None = None,
                  note: str | None = None) -> str:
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

    attrs = f' table:style-name="{style}"' if style else ""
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
    return "'" + sheet_name.replace("'", "\\'") + f"'.{ref}"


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
    sheet_name = wb["sheets"][sheet_idx]["name"]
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


def export_ods(wb: dict, title: str = "") -> tuple[bytes, str]:  # noqa: PLR0912,PLR0915 — styles, tables, freeze and note in one pass
    """Workbook -> (ODS bytes, honest note about anything not carried)."""
    from .odf import NS, esc_attr, package  # noqa: PLC0415 — lazy

    wb = normalize_workbook(wb)
    values_all = evaluate_workbook(wb)
    styles: dict[tuple[str, bool], str] = {}
    style_xml: list[str] = []
    used_fmts: set[str] = set()

    def cell_style(fmt: str, bold: bool) -> str | None:
        if fmt == "general" and not bold:
            return None
        key = (fmt, bold)
        if key not in styles:
            name = f"ce{len(styles) + 1}"
            styles[key] = name
            data = _ODS_DATA_STYLE_NAMES.get(fmt)
            if data:
                used_fmts.add(fmt)
            style_xml.append(
                f'<style:style style:name="{name}" '
                'style:family="table-cell"'
                + (f' style:data-style-name="{data}"' if data else "")
                + ">"
                + ('<style:text-properties fo:font-weight="bold"/>'
                   if bold else "")
                + "</style:style>")
        return styles[key]

    tables: list[str] = []
    settings: list[str] = []
    database_ranges: list[str] = []
    objects: dict[str, dict[str, str]] = {}
    empty_charts = 0
    # Graphic style for chart frames, defined once.
    style_xml.append(
        '<style:style style:name="gr-chart" style:family="graphic">'
        '<style:graphic-properties draw:fill="none" '
        'draw:stroke="none"/></style:style>')
    for sheet_idx, sheet in enumerate(wb["sheets"]):
        columns = []
        for letters in sorted(sheet["col_widths"],
                              key=letters_to_col):
            cm = sheet["col_widths"][letters] * 2.54 / 96  # px -> cm
            name = f"co{sheet_idx}-{letters}"
            style_xml.append(
                f'<style:style style:name="{name}" '
                'style:family="table-column">'
                f'<style:table-column-properties '
                f'style:column-width="{cm:.2f}cm"/></style:style>')
            gap = letters_to_col(letters) - 1 - sum(
                c[1] for c in columns)
            if gap > 0:
                columns.append((None, gap))
            columns.append((name, 1))
        column_xml = "".join(
            f'<table:table-column table:style-name="{name}"/>'
            if name else
            f'<table:table-column '
            f'table:number-columns-repeated="{count}"/>'
            for name, count in columns)
        by_row: dict[int, list[tuple[int, str]]] = {}
        for ref, cell in sheet["cells"].items():
            row, col = parse_ref(ref)
            fmt = cell.get("fmt", "general")
            xml = _ods_cell_xml(
                xml_safe(cell["v"]), fmt,
                values_all[sheet_idx].get(ref),
                cell_style(fmt, row == 1),
                cell.get("link"), cell.get("note"))
            by_row.setdefault(row, []).append((col, xml))
        sheet_values = values_all[sheet_idx]

        def hidden_attr(row: int, sheet=sheet,
                        sheet_values=sheet_values) -> str:
            # Rows the saved filter hides in the grid/print stay
            # hidden on open (header row 1 always shows).
            if row > 1 and sheet.get("filter") and \
                    row_hidden_by_filter(sheet, sheet_values, row):
                return ' table:visibility="filter"'
            return ""

        rows_xml: list[str] = []
        previous = 0
        for row in sorted(by_row):
            if row - previous > 1:
                if sheet.get("filter"):
                    # Empty rows in the filtered range hide too;
                    # emit them one by one so each can say so.
                    for gap_row in range(previous + 1, row):
                        rows_xml.append(
                            f"<table:table-row{hidden_attr(gap_row)}>"
                            "<table:table-cell/></table:table-row>")
                else:
                    rows_xml.append(
                        '<table:table-row table:number-rows-repeated="'
                        f'{row - previous - 1}"><table:table-cell/>'
                        "</table:table-row>")
            cells_xml: list[str] = []
            last_col = 0
            for col, xml in sorted(by_row[row]):
                if col - last_col > 1:
                    cells_xml.append(
                        '<table:table-cell '
                        'table:number-columns-repeated="'
                        f'{col - last_col - 1}"/>')
                cells_xml.append(xml)
                last_col = col
            rows_xml.append(f"<table:table-row{hidden_attr(row)}>"
                            + "".join(cells_xml) + "</table:table-row>")
            previous = row
        if not rows_xml:
            rows_xml.append(
                "<table:table-row><table:table-cell/></table:table-row>")
            previous = 1
        max_row = max((parse_ref(r)[0] for r in sheet["cells"]),
                      default=1)
        max_col = max((parse_ref(r)[1] for r in sheet["cells"]),
                      default=1)
        # Charts anchor below the data (the Excel export's layout),
        # each an embedded chart object over the same cells.
        for n, chart in enumerate(sheet["charts"]):
            built = _ods_chart_object(wb, sheet_idx, chart,
                                      values_all[sheet_idx])
            if built is None:
                empty_charts += 1
                continue
            parts, notify = built
            directory = f"Object {len(objects) + 1}"
            objects[directory] = parts
            anchor = max_row + 2 + n * 16
            if anchor - previous > 1:
                rows_xml.append(
                    '<table:table-row table:number-rows-repeated="'
                    f'{anchor - previous - 1}"><table:table-cell/>'
                    "</table:table-row>")
            rows_xml.append(
                "<table:table-row><table:table-cell>"
                f'<draw:frame draw:name="'
                f'{esc_attr(xml_safe(chart["title"] or chart["id"]))}" '
                'draw:style-name="gr-chart" svg:x="0cm" svg:y="0cm" '
                'svg:width="15cm" svg:height="7.5cm">'
                f'<draw:object draw:notify-on-update-of-ranges="'
                f'{esc_attr(notify)}" '
                f'xlink:href="./{directory}" xlink:type="simple" '
                'xlink:show="embed" xlink:actuate="onLoad"/>'
                "</draw:frame></table:table-cell></table:table-row>")
            previous = anchor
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
        tables.append(
            f'<table:table table:name="{esc_attr(sheet["name"])}"'
            f"{table_style}{print_attr}>"
            + column_xml + "".join(rows_xml) + "</table:table>")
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
        + "".join(tables)
        + ("<table:database-ranges>" + "".join(database_ranges)
           + "</table:database-ranges>" if database_ranges else "")
        + "</office:spreadsheet></office:body></office:document-content>")
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<office:document-styles {NS} office:version="1.2">'
        "<office:styles/></office:document-styles>")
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
    note = ""
    if empty_charts:
        note = (f"{empty_charts} chart(s) plot no numbers yet, so "
                "they were not carried into this ODS file — add "
                "numbers to the chart's cells and export again.")
    return package("ods", content_xml, styles_xml,
                   xml_safe(title or wb["sheets"][0]["name"]),
                   settings_xml=settings_xml,
                   objects=objects or None), note
