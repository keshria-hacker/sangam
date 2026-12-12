"""spreadsheet.py — P10-SHEET: spreadsheet grid + formulas, no AI needed.

A sheet artifact's content is either legacy CSV text (Phase 9) or a JSON
workbook: {"sangam_sheet": 1, "active": 0, "sheets": [{"name", "cells":
{"A1": {"v": raw, "fmt": optional}}, "col_widths": {"A": px},
"rows", "cols"}]}. Raw cell text starting with "=" is a formula.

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

_REF_RE = re.compile(r"^(\$?)([A-Za-z]{1,3})(\$?)(\d{1,7})$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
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
            "rows": DEFAULT_ROWS, "cols": DEFAULT_COLS}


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
        suffix = i + 1
        while name.lower() in seen:
            name = _clean_sheet_name(f"{name} {suffix}", f"Sheet{i + 1}")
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
            else:
                value, fmt = cell, None
            value = "" if value is None else str(value)
            if len(value) > MAX_FORMULA_CHARS and value.startswith("="):
                raise SpreadsheetError("A formula in this sheet is too long.")
            if len(value) > MAX_CELL_CHARS:
                raise SpreadsheetError(
                    f"A cell in this sheet holds more than "
                    f"{MAX_CELL_CHARS:,} characters.")
            if value == "" and not fmt:
                continue
            entry: dict = {"v": value}
            if fmt in FORMATS and fmt != "general":
                entry["fmt"] = fmt
            cells[make_ref(row, col)] = entry
            max_row, max_col = max(max_row, row), max(max_col, col)
        widths_in = raw.get("col_widths") or {}
        if not isinstance(widths_in, dict):
            raise SpreadsheetError("A sheet in this workbook is malformed.")
        widths = {}
        for letters, px in widths_in.items():
            if re.fullmatch(r"[A-Za-z]{1,3}", str(letters)):
                with contextlib.suppress(TypeError, ValueError):
                    widths[str(letters).upper()] = max(48, min(480, int(px)))
        rows = raw.get("rows") if isinstance(raw.get("rows"), int) \
            and not isinstance(raw.get("rows"), bool) else DEFAULT_ROWS
        cols = raw.get("cols") if isinstance(raw.get("cols"), int) \
            and not isinstance(raw.get("cols"), bool) else DEFAULT_COLS
        sheets.append({
            "name": name, "cells": cells, "col_widths": widths,
            "rows": max(DEFAULT_ROWS, min(MAX_ROWS, rows, ), max_row),
            "cols": max(DEFAULT_COLS, min(MAX_COLS, cols), max_col),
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
def _literal(raw: str):
    text = raw.strip()
    if text == "":
        return None
    if _NUM_RE.match(text):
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

    def node(self, node, sheet_idx: int):
        kind = node[0]
        if kind in ("num", "str", "bool"):
            return _guard(node[1])
        if kind == "ref":
            return self.cell_value(self.sheet_index(node[1], sheet_idx), node[2])
        if kind == "range":
            idx = self.sheet_index(node[1], sheet_idx)
            r1, c1 = parse_ref(node[2])
            r2, c2 = parse_ref(node[3])
            r1, r2 = sorted((r1, r2))
            c1, c2 = sorted((c1, c2))
            if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_RANGE_CELLS:
                raise _CellError("#VALUE!")
            return [self.cell_value(idx, make_ref(r, c))
                    for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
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
        if isinstance(left, str) and isinstance(right, str):
            a, b = left.lower(), right.lower()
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
        return [v for v in self.flat(args, sheet_idx)
                if isinstance(v, (int, float)) and not isinstance(v, bool)]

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
        if fmt == "currency":
            sign = "-" if num < 0 else ""
            return f"{sign}₹{_grouped(abs(num))}"
        if fmt == "percent":
            return f"{num * 100:.2f}%"
        return _grouped(num)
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


def _structural(wb: dict, sheet_idx: int, *, insert_row_at=None,  # noqa: PLR0913 — keyword-only structural options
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
            if raw == "" and not entry.get("fmt"):
                sheet["cells"].pop(make_ref(row, col), None)
            else:
                sheet["cells"][make_ref(row, col)] = entry
    return normalize_workbook(wb)


# ------------------------------------------------------------- import/export
def import_csv(data: bytes, sheet_name: str = "Sheet1") -> dict:
    if len(data) > MAX_IMPORT_BYTES:
        raise SpreadsheetError(
            "That file is larger than 5 MB — split it and import again.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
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
    # A computed text cell starting with + - @ could be read as a formula
    # by other spreadsheet apps; the apostrophe keeps it text.
    return "'" + text if text[:1] in ("+", "-", "@") else text


def export_csv(wb: dict, sheet_idx: int = 0) -> bytes:
    wb = normalize_workbook(wb)
    sheet = wb["sheets"][sheet_idx]
    values = evaluate_workbook(wb)[sheet_idx]
    if not sheet["cells"]:
        return b""
    max_row = max(parse_ref(r)[0] for r in sheet["cells"])
    max_col = max(parse_ref(r)[1] for r in sheet["cells"])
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


def export_xlsx(wb: dict) -> bytes:
    from openpyxl import Workbook  # noqa: PLC0415 — lazy: keep import cost off app startup
    from openpyxl.styles import Font  # noqa: PLC0415 — same lazy import

    wb = normalize_workbook(wb)
    book = Workbook()
    book.remove(book.active)
    for sheet in wb["sheets"]:
        ws = book.create_sheet(sheet["name"])
        for letters, px in sheet["col_widths"].items():
            ws.column_dimensions[letters].width = max(8, px / 7)
        for ref, cell in sheet["cells"].items():
            raw, fmt = cell["v"], cell.get("fmt")
            target = ws[ref]
            if raw.startswith("="):
                target.value = raw
            else:
                value = _literal(raw)
                target.value = value if not isinstance(value, str) or value else raw
                if isinstance(value, str) and value[:1] in ("+", "-", "@"):
                    target.value = "'" + value
            if fmt in _XLSX_FORMATS:
                target.number_format = _XLSX_FORMATS[fmt]
        ws.freeze_panes = "A2"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        for cell in ws[1]:
            if cell.value not in (None, ""):
                cell.font = Font(bold=True)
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


def import_xlsx(data: bytes) -> dict:  # noqa: PLR0912 — one branch per Excel cell type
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
    sheets = []
    for ws in book.worksheets[:MAX_SHEETS]:
        cells = {}
        # Iterate the cells that exist, not the declared rectangle:
        # a sparse sheet claiming ZZ1000000 must not make the import
        # walk a billion empty positions.
        existing = getattr(ws, "_cells", None)
        rows = ([list(existing.values())] if isinstance(existing, dict)
                else ws.iter_rows())
        for row in rows:
            for cell in row:
                if cell.value is None or cell.value == "":
                    continue
                if cell.row > MAX_ROWS or cell.column > MAX_COLS:
                    continue
                value = cell.value
                fmt = _fmt_from_xlsx(cell.number_format)
                if isinstance(value, bool):
                    raw = "TRUE" if value else "FALSE"
                elif isinstance(value, (datetime, date)):
                    raw, fmt = value.date().isoformat() if isinstance(value, datetime) else value.isoformat(), "date"
                elif isinstance(value, (int, float)):
                    raw = str(int(value)) if float(value).is_integer() else repr(value)
                else:
                    raw = str(value)
                entry = {"v": raw}
                if fmt:
                    entry["fmt"] = fmt
                cells[make_ref(cell.row, cell.column)] = entry
        if len(cells) > MAX_CELLS_PER_SHEET:
            raise SpreadsheetError("This file has too many filled cells to import.")
        widths = {}
        for letters, dim in ws.column_dimensions.items():
            if dim.width:
                widths[letters.upper()] = int(dim.width * 7)
        sheet = _empty_sheet(_clean_sheet_name(ws.title, "Sheet1"))
        sheet.update({"cells": cells, "col_widths": widths,
                      "rows": max(DEFAULT_ROWS, ws.max_row or 0),
                      "cols": max(DEFAULT_COLS, ws.max_column or 0)})
        sheets.append(sheet)
    if not sheets:
        raise SpreadsheetError("That Excel file has no sheets.")
    return normalize_workbook({"sangam_sheet": 1, "sheets": sheets})


def import_sheet_file(filename: str, data: bytes) -> dict:
    """CSV or XLSX bytes -> workbook, by extension (content-checked)."""
    name = (filename or "").lower()
    if name.endswith(".xlsx") or data[:2] == b"PK":
        return import_xlsx(data)
    if name.endswith((".csv", ".tsv", ".txt")):
        stem = re.sub(r"\.[^.]+$", "", filename or "Sheet1")
        return import_csv(data, stem or "Sheet1")
    raise SpreadsheetError("Import a .csv or .xlsx file.")
