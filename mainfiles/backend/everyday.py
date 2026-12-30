"""everyday.py — P17-CAPABILITY daily-driver tools, no-AI first.

The weekly jobs a single person otherwise leaves Sangam for: merging /
splitting / rotating / shrinking a PDF, tidying or checking JSON/CSV/
XML, making a strong password, splitting a bill fairly, and keeping a
habit streak. Everything here is deterministic and local — no provider,
no network, no invented numbers.

Privacy shape: PDF/format/password/split are stateless (the input is
processed in memory and never stored or logged; a generated password
exists only in the response). Habits are the one stateful piece and
are owner-scoped like life entries. A password is deliberately NOT an
agent tool: it must never land in a chat transcript.
"""
from __future__ import annotations

import base64
import binascii
import calendar as _calendar
import colorsys
import csv
import hashlib
import io
import json
import math
import re
import secrets
import string
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import date, timedelta

from .colours import colour_rgb
from .habit_models import Habit, HabitCheckin
from .natural_dates import parse_natural_date  # noqa: F401 — P37-PERF: tables live in the light module; re-exported identical
from .line_diff import unified_diff as _fast_unified_diff

MAX_PDF_FILES = 20
MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_TEXT_CHARS = 2_000_000


class EverydayError(ValueError):
    """Plain-language failure the route turns into a 422."""


# ------------------------------------------------------------------ PDF
def parse_pages(spec: str, total: int) -> list[int]:
    """'2-3,5' -> [1,2,4] (0-based). Empty spec means every page."""
    spec = (spec or "").strip()
    if not spec:
        return list(range(total))
    picked: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                lo_s, hi_s = part.split("-", 1)
                lo, hi = int(lo_s), int(hi_s)
                if lo > hi:
                    raise ValueError
                # FIX23-BACKEND: bounds-check BEFORE building the
                # list — "1-20000000" on a 5-page PDF allocated
                # 20M ints (4.3 s measured) before the range check
                # below ever ran; a bigger range would hang/OOM.
                if lo < 1 or hi > total:
                    bad = lo if lo < 1 else max(lo, total + 1)
                    raise EverydayError(
                        f"This PDF has {total} page(s); page {bad} "
                        "is not in it.")
                picked.extend(range(lo, hi + 1))
            else:
                picked.append(int(part))
        except EverydayError:
            raise
        except ValueError as exc:
            raise EverydayError(
                f"Pages must look like 1, 3-5 or 1,4 — “{part}” does not."
            ) from exc
    if not picked:
        raise EverydayError("Choose at least one page.")
    for page in picked:
        if page < 1 or page > total:
            raise EverydayError(
                f"This PDF has {total} page(s); page {page} is not in it.")
    # Keep the order asked for, drop exact repeats.
    seen: set[int] = set()
    return [p - 1 for p in picked if not (p in seen or seen.add(p))]


def _reader(data: bytes, name: str):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    if not data:
        raise EverydayError(f"“{name}” is empty.")
    if len(data) > MAX_PDF_BYTES:
        raise EverydayError(
            f"“{name}” is over {MAX_PDF_BYTES // (1024 * 1024)} MB — "
            "too large for this tool.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # Try the empty password (owner-locked files open this way);
            # a real password is the user's to remove first.
            if reader.decrypt("") == 0:
                raise EverydayError(
                    f"“{name}” is password-protected. Remove its password "
                    "first, then try again.")
        _ = len(reader.pages)
    except EverydayError:
        raise
    except (PdfReadError, Exception) as exc:  # noqa: BLE001 — plain words
        raise EverydayError(
            f"“{name}” could not be read as a PDF. Check the file and "
            "try again.") from exc
    return reader


def pdf_tool(operation: str, files: list[tuple[str, bytes]],
             pages: str = "", angle: int = 90) -> tuple[bytes, int, int]:
    """Run one PDF job. Returns (pdf_bytes, page_count, size_before)."""

    operation = (operation or "").strip().lower()
    if operation not in ("merge", "split", "rotate", "compress"):
        raise EverydayError(
            "Choose merge, split, rotate or shrink for the PDF.")
    if not files:
        raise EverydayError("Choose at least one PDF file.")
    if len(files) > MAX_PDF_FILES:
        raise EverydayError(f"At most {MAX_PDF_FILES} PDFs at a time.")
    if operation == "merge" and len(files) < 2:
        raise EverydayError("Merging needs at least two PDFs.")
    if operation != "merge" and len(files) != 1:
        raise EverydayError(
            f"{operation.capitalize()} works on one PDF at a time.")
    if operation == "rotate" and angle % 90 != 0:
        raise EverydayError("Rotate by 90, 180 or 270 degrees.")

    size_before = sum(len(data) for _, data in files)
    try:
        return _pdf_tool_inner(operation, files, pages, angle, size_before)
    except EverydayError:
        raise
    except Exception as exc:  # noqa: BLE001 — corrupt PDFs raise many types
        raise EverydayError(
            "That PDF could not be processed. It may be damaged — "
            "try opening it first to check.") from exc


def _pdf_tool_inner(operation, files, pages, angle, size_before):
    from pypdf import PdfWriter

    writer = PdfWriter()
    if operation == "merge":
        for name, data in files:
            for page in _reader(data, name).pages:
                writer.add_page(page)
    else:
        name, data = files[0]
        reader = _reader(data, name)
        total = len(reader.pages)
        if operation == "split":
            for index in parse_pages(pages, total):
                writer.add_page(reader.pages[index])
        elif operation == "rotate":
            chosen = set(parse_pages(pages, total))
            for index, page in enumerate(reader.pages):
                if index in chosen:
                    page.rotate(angle % 360)
                writer.add_page(page)
        else:  # compress — lossless stream recompression only
            for page in reader.pages:
                page.compress_content_streams()
                writer.add_page(page)
            writer.compress_identical_objects(
                remove_identicals=True, remove_orphans=True)
    buf = io.BytesIO()
    writer.write(buf)
    out = buf.getvalue()
    if operation == "compress" and len(out) >= size_before:
        # Honest: shrinking did not help; hand back the original bytes
        # rather than a bigger file pretending to be smaller.
        return files[0][1], len(_reader(files[0][1], files[0][0]).pages), \
            size_before
    return out, len(writer.pages), size_before


# ------------------------------------------------------- format / check
def format_data(kind: str, action: str, text: str) -> dict:  # noqa: PLR0911 — one return per kind/refusal
    """Tidy or check JSON/CSV/XML. Returns {ok, output|error, ...}."""
    kind = (kind or "").strip().lower()
    action = (action or "").strip().lower()
    text = text or ""
    if len(text) > MAX_TEXT_CHARS:
        return {"ok": False,
                "error": "That text is too large for this tool "
                         f"(over {MAX_TEXT_CHARS:,} characters)."}
    if not text.strip():
        return {"ok": False, "error": "Paste some text first."}
    try:
        if kind == "json":
            return _format_json(action, text)
        if kind == "csv":
            return _format_csv(action, text)
        if kind == "xml":
            return _format_xml(action, text)
    except EverydayError as exc:
        return {"ok": False, "error": str(exc)}
    except RecursionError:
        # Deeply nested input can parse yet exhaust the stack when
        # pretty-printing (json indent / ET.indent) — same honest
        # refusal as the parse-time guard, never a raised crash
        # out of the {ok, error} contract (P21-STRESS).
        return {"ok": False,
                "error": "That document is nested too deeply for "
                         "this tool. Flatten it and try again."}
    return {"ok": False,
            "error": "Choose JSON, CSV or XML."}


def _load_json(text: str):
    def _constant(name: str):
        # FIX24-BACKEND: Python's json accepts NaN/Infinity, which
        # are not JSON — "validate" blessed them and tidy/minify
        # emitted them back as invalid JSON other tools reject.
        raise EverydayError(
            f"Not valid JSON: {name} is not a JSON value. "
            "Use a number, or null if the value is missing.")

    def _float(raw: str) -> float:
        value = float(raw)
        if not math.isfinite(value):
            raise EverydayError(
                "That JSON has a number too large for this tool "
                f"({raw}).")
        return value

    def _object(pairs: list) -> dict:
        # FIX24-BACKEND: a repeated key silently kept only the
        # last value — the same column-loss the CSV path refuses.
        out: dict = {}
        for key, value in pairs:
            if key in out:
                raise EverydayError(
                    f"That JSON repeats the key {key!r} — keeping "
                    "only one would lose a value. Rename one and "
                    "try again.")
            out[key] = value
        return out

    try:
        return json.loads(text, parse_constant=_constant,
                          parse_float=_float,
                          object_pairs_hook=_object)
    except EverydayError:
        raise
    except json.JSONDecodeError as exc:
        raise EverydayError(
            f"Not valid JSON: {exc.msg} at line {exc.lineno}, "
            f"column {exc.colno}.") from exc
    except RecursionError as exc:
        raise EverydayError("That JSON is nested too deeply.") from exc
    except ValueError as exc:
        # FIX22-BACKEND: a 5,000-digit integer is valid JSON text
        # but past Python's int-conversion limit — plain refusal,
        # not a 500 out of the {ok, error} contract.
        raise EverydayError(
            "That JSON has a number with too many digits "
            "for this tool.") from exc


def _check_indent_depth(root) -> None:
    """Bound indentation growth independently of Python's recursion limit."""
    stack = [(root, 0)]
    while stack:
        value, depth = stack.pop()
        if depth > 512:
            raise EverydayError("That document is nested too deeply. Flatten it and try again.")
        if isinstance(value, dict):
            children = value.values()
        elif isinstance(value, list) or ET.iselement(value):
            children = value
        else:
            continue
        stack.extend((child, depth + 1) for child in children)


def _format_json(action: str, text: str) -> dict:
    value = _load_json(text)
    if action == "validate":
        return {"ok": True, "output": "",
                "note": f"Valid JSON ({type(value).__name__})."}
    if action == "pretty":
        _check_indent_depth(value)
        return {"ok": True,
                "output": json.dumps(value, indent=2, ensure_ascii=False)}
    if action == "minify":
        return {"ok": True, "output": json.dumps(
            value, separators=(",", ":"), ensure_ascii=False)}
    if action == "to_csv":
        if not isinstance(value, list) or not value or \
                not all(isinstance(row, dict) for row in value):
            raise EverydayError(
                "To make CSV, the JSON must be a list of objects, "
                'like [{"name": "Asha", "age": 30}].')
        # First-seen field order, set-backed: a list scan here is
        # quadratic in distinct keys (P21-STRESS: 8,000 keys in a
        # 95 KB paste cost 0.6 s CPU; near the 2M-char cap it hangs).
        fields: list[str] = []
        seen_fields: set[str] = set()
        for row in value:
            for key in row:
                if key not in seen_fields:
                    seen_fields.add(key)
                    fields.append(key)
        from .csv_safety import csv_safe_cell  # noqa: PLC0415

        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
        writer.writerow({k: csv_safe_cell(k) for k in fields})
        for row in value:
            writer.writerow({
                # FIX23-BACKEND: True/False leaked Python spelling
                # into the CSV; JSON values keep JSON spelling.
                k: csv_safe_cell(
                    json.dumps(v, ensure_ascii=False)
                    if isinstance(v, (dict, list, bool)) or v is None
                    else v)
                for k, v in row.items()})
        return {"ok": True, "output": buf.getvalue().rstrip("\r\n")}
    raise EverydayError("For JSON choose tidy, minify, check or make CSV.")


def _read_csv(text: str) -> tuple[list[str], list[list[str]]]:
    # FIX24-BACKEND: Excel writes a UTF-8 BOM; it used to become
    # part of the first heading ("\ufeffname") in JSON output.
    text = text.lstrip("\ufeff")
    try:
        rows = [row for row in csv.reader(io.StringIO(text)) if row]
    except csv.Error as exc:
        raise EverydayError(f"Not valid CSV: {exc}.") from exc
    if not rows:
        raise EverydayError("No CSV rows found.")
    header = rows[0]
    for i, row in enumerate(rows[1:], start=2):
        if len(row) != len(header):
            raise EverydayError(
                f"CSV row {i} has {len(row)} value(s) but the first row "
                f"has {len(header)} — every row must match.")
    return header, rows[1:]


def _format_csv(action: str, text: str) -> dict:
    header, rows = _read_csv(text)
    if action == "validate":
        return {"ok": True, "output": "",
                "note": f"Valid CSV: {len(rows)} row(s), "
                        f"{len(header)} column(s)."}
    if action == "to_json":
        # FIX23-BACKEND: duplicate or blank headings collapsed in
        # the record dict — "a,a / 1,2" became [{"a": "2"}] and
        # the first column vanished while the answer said ok.
        # (data_analysis.parse_csv already refuses these.)
        if any(not name.strip() for name in header) or \
                len(set(header)) != len(header):
            raise EverydayError(
                "To make JSON, every column needs its own heading "
                "name — a repeated or blank heading would lose a "
                "column. Rename the headings and try again.")
        records = [dict(zip(header, row, strict=True)) for row in rows]
        return {"ok": True,
                "output": json.dumps(records, indent=2, ensure_ascii=False)}
    if action == "pretty":
        from .csv_safety import csv_safe_cell  # noqa: PLC0415

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([csv_safe_cell(h.strip()) for h in header])
        writer.writerows([[csv_safe_cell(c.strip()) for c in row]
                          for row in rows])
        return {"ok": True, "output": buf.getvalue().rstrip("\r\n")}
    raise EverydayError("For CSV choose tidy, check or make JSON.")


def _format_xml(action: str, text: str) -> dict:
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        return {"ok": False,
                "error": "XML with a DOCTYPE or ENTITY is refused here — "
                         "it can hide unsafe expansions. Remove that part "
                         "and try again."}
    try:
        # FIX23-BACKEND: keep comments — the default parser drops
        # them, so tidy/minify silently deleted <!-- notes -->.
        # FIX24-BACKEND: same for processing instructions.
        parser = ET.XMLParser(
            target=ET.TreeBuilder(insert_comments=True,
                                  insert_pis=True))
        root = ET.fromstring(text, parser=parser)
    except ET.ParseError as exc:
        line, col = getattr(exc, "position", (0, 0))
        return {"ok": False,
                "error": f"Not valid XML: {exc.msg if hasattr(exc, 'msg') else exc} "
                         f"at line {line}, column {col}."}
    except RecursionError:
        return {"ok": False, "error": "That XML is nested too deeply."}
    if action == "validate":
        return {"ok": True, "output": "",
                "note": f"Valid XML (root <{root.tag}>)."}
    if action in ("pretty", "minify"):
        if action == "pretty":
            _check_indent_depth(root)
            ET.indent(root, space="  ")
        else:
            # FIX23-BACKEND: minify only re-serialised, keeping
            # every newline/indent between elements — the output
            # was no smaller. Drop whitespace-only text/tails
            # (real text content is untouched).
            for element in root.iter():
                if element.text is not None \
                        and not element.text.strip():
                    element.text = None
                if element.tail is not None \
                        and not element.tail.strip():
                    element.tail = None
        return {"ok": True,
                "output": ET.tostring(root, encoding="unicode")}
    raise EverydayError("For XML choose tidy, minify or check.")


# -------------------------------------------------------------- password
_AMBIGUOUS = set("Il1O0|`'\"")


def make_password(length: int = 16, lower: bool = True, upper: bool = True,
                  digits: bool = True, symbols: bool = True,
                  avoid_ambiguous: bool = False) -> dict:
    """A fresh password from the OS random source. Never stored."""
    length = int(length)
    if length < 8 or length > 128:
        raise EverydayError("Password length must be between 8 and 128.")
    classes = []
    if lower:
        classes.append(string.ascii_lowercase)
    if upper:
        classes.append(string.ascii_uppercase)
    if digits:
        classes.append(string.digits)
    if symbols:
        classes.append("!@#$%^&*()-_=+[]{}<>?")
    if avoid_ambiguous:
        classes = ["".join(c for c in cls if c not in _AMBIGUOUS)
                   for cls in classes]
    classes = [cls for cls in classes if cls]
    if not classes:
        raise EverydayError(
            "Choose at least one kind of character for the password.")
    if length < len(classes):
        raise EverydayError("Length is too short for the kinds chosen.")
    alphabet = "".join(classes)
    # One of each chosen kind, then fill, then shuffle — all with
    # secrets (the OS CSPRNG), never the random module.
    chars = [secrets.choice(cls) for cls in classes]
    chars += [secrets.choice(alphabet)
              for _ in range(length - len(classes))]
    for i in range(len(chars) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        chars[i], chars[j] = chars[j], chars[i]
    return {
        "password": "".join(chars),
        "entropy_bits": round(length * math.log2(len(alphabet)), 1),
        "note": "Made on this device and not stored anywhere. "
                "Save it in your password manager now.",
    }


# --------------------------------------------------------- expense split
def split_expenses(people: list, expenses: list,
                   currency: str = "INR") -> dict:
    """Who owes whom, in exact minor units (paise/cents)."""
    names: list[str] = []
    full_names: list[str] = []
    # P51B20-B: "Asha" and "asha" are one person, not two — the
    # case-variant pair split a bill with a phantom person and
    # produced a transfer from asha to Asha, while a payer typed
    # in another case was told they are not in the list.
    by_fold: dict[str, str] = {}
    for person in people or []:
        full = " ".join(str(person or "").split())
        name = full[:60]
        # FIX23-BACKEND: two different long names sharing their
        # first 60 characters silently merged into one person,
        # so balances/transfers were for the wrong people.
        if name and name.casefold() in by_fold \
                and full.casefold() not in {
                    f.casefold() for f in full_names}:
            raise EverydayError(
                "Two names in the people list look the same once "
                "shortened — use shorter, distinct names so each "
                "person stays separate.")
        if name and name.casefold() not in by_fold:
            names.append(name)
            full_names.append(full)
            by_fold[name.casefold()] = name
    if len(names) < 2:
        raise EverydayError("Add at least two people to split between.")
    if len(names) > 50:
        raise EverydayError("At most 50 people in one split.")
    if not expenses:
        raise EverydayError("Add at least one expense.")
    if len(expenses) > 200:
        raise EverydayError("At most 200 expenses in one split.")

    balance = dict.fromkeys(names, 0)  # minor units
    total = 0
    for i, expense in enumerate(expenses, start=1):
        if not isinstance(expense, dict):
            raise EverydayError(f"Expense {i} is not readable.")
        # FIX21-BACKEND: names are truncated to 60 above; the payer
        # was not, so a long-named payer was told they are "not in
        # the people list" when they plainly were.
        payer_full = " ".join(str(expense.get("payer") or "").split())
        payer = by_fold.get(payer_full[:60].casefold(),
                            payer_full[:60])
        if payer in balance and payer_full.casefold() not in {
                f.casefold() for f in full_names} \
                and len(payer_full) > 60:
            raise EverydayError(
                f"Expense {i}: the payer name only matches a person "
                "after shortening — use that person's exact name.")
        if payer not in balance:
            raise EverydayError(
                f"Expense {i}: “{payer or '(nobody)'}” is not in the "
                "people list.")
        raw_amount = expense.get("amount")
        # FIX21-BACKEND: True read as 1.00, and a sub-paise amount
        # (0.001) rounded to zero and silently vanished from the
        # split while the answer said ok.
        if isinstance(raw_amount, bool):
            raise EverydayError(f"Expense {i} needs an amount.")
        try:
            amount = float(raw_amount)
        except (TypeError, ValueError) as exc:
            raise EverydayError(f"Expense {i} needs an amount.") from exc
        if not math.isfinite(amount) or amount <= 0 or amount > 1e12:
            raise EverydayError(f"Expense {i} amount is out of range.")
        if round(amount * 100) < 1:
            raise EverydayError(
                f"Expense {i} amount is too small to split "
                "(under one paisa/cent).")
        among_raw = expense.get("among") or names
        # FIX21-BACKEND: a string "among" was iterated character by
        # character — "AB" silently split between A and B.
        if not isinstance(among_raw, list):
            raise EverydayError(
                f"Expense {i}: who shares it must be a list of names.")
        among: list[str] = []
        for person in among_raw:
            full = " ".join(str(person or "").split())
            name = by_fold.get(full[:60].casefold(), full[:60])
            if name in balance and full.casefold() not in {
                    f.casefold() for f in full_names} \
                    and len(full) > 60:
                raise EverydayError(
                    f"Expense {i}: a name only matches a person "
                    "after shortening — use that person's exact name.")
            if name not in balance:
                raise EverydayError(
                    f"Expense {i}: “{name}” is not in the people list.")
            if name not in among:
                among.append(name)
        if not among:
            raise EverydayError(f"Expense {i} is shared by nobody.")
        minor = round(amount * 100)
        total += minor
        balance[payer] += minor
        share, remainder = divmod(minor, len(among))
        for j, name in enumerate(among):
            # Leftover paise go to the first people in the list, so the
            # shares always add back to the exact amount paid.
            balance[name] -= share + (1 if j < remainder else 0)

    # Settle-up: greedily match biggest debtor to biggest creditor —
    # few, plain transfers; amounts stay exact.
    debtors = sorted(([n, -v] for n, v in balance.items() if v < 0),
                     key=lambda x: -x[1])
    creditors = sorted(([n, v] for n, v in balance.items() if v > 0),
                       key=lambda x: -x[1])
    transfers = []
    while debtors and creditors:
        pay = min(debtors[0][1], creditors[0][1])
        transfers.append({"from": debtors[0][0], "to": creditors[0][0],
                          "amount": pay / 100})
        debtors[0][1] -= pay
        creditors[0][1] -= pay
        if debtors[0][1] == 0:
            debtors.pop(0)
        if creditors[0][1] == 0:
            creditors.pop(0)
    return {
        "currency": (str(currency or "INR").strip().upper()[:8] or "INR"),
        "total": total / 100,
        "balances": [{"person": n, "balance": balance[n] / 100}
                     for n in names],
        "transfers": transfers,
        "note": "Positive balance = should receive; negative = should pay. "
                "Nothing is stored.",
    }


# ---------------------------------------------------------------- habits
# P37-PERF: Habit/HabitCheckin tables live in backend.habit_models
# (light) so startup table registration does not compile this whole
# module; they are re-exported at the top, identical objects.


def streak_for(days: set[date], today: date) -> int:
    """Consecutive days ending today (or yesterday, if today is pending)."""
    cursor = today if today in days else today - timedelta(days=1)
    streak = 0
    while cursor in days:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def habit_out(habit: Habit, days: set[date], today: date) -> dict:
    last7 = [(today - timedelta(days=offset)) in days
             for offset in range(6, -1, -1)]
    return {
        "id": habit.id, "title": habit.title,
        "checked_today": today in days,
        "streak": streak_for(days, today),
        "total_checkins": len(days),
        "last7": last7,
        "created_at": habit.created_at.isoformat() + "Z"
        if habit.created_at else None,
    }


# ------------------------------------------------- P18: money maths
def _paise(value):
    """P27: exact money — Decimal, half-up to the paise.

    Float + round() gave parts that did not add to totals (GST on
    10.15 at 10% showed tax 1.01, total 11.17). Every money result
    is now Decimal from the entered text form, rounded half-up
    once, and totals are sums of the rounded parts.
    """
    from decimal import ROUND_HALF_UP, Decimal, InvalidOperation  # noqa: PLC0415

    try:
        return Decimal(str(value)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        # FIX22-BACKEND: interest at the allowed extremes
        # (1e12 at 100% for 1200 months) overflowed Decimal's
        # quantize precision and 500'd; SIP already refused plainly.
        raise EverydayError(
            "That estimate is too large — check the amount, "
            "rate and time.") from exc


def _money(value) -> float:
    return float(_paise(value))


def _check_amount(amount: float, rate_percent: float) -> tuple[float, float]:
    if isinstance(amount, bool) or isinstance(rate_percent, bool):
        raise EverydayError("Enter an amount above zero.")
    amount, rate_percent = float(amount), float(rate_percent)
    if not math.isfinite(amount) or amount <= 0 or amount > 1e12:
        raise EverydayError("Enter an amount above zero.")
    # FIX24-BACKEND: a sub-paise amount (0.001) rounded to a
    # 0.00 base/tax/total — the money silently vanished while
    # the answer said ok (the split-expenses lesson, FIX21).
    if _paise(amount) == 0:
        raise EverydayError(
            "Enter an amount of at least one paisa (0.01).")
    if not math.isfinite(rate_percent) or rate_percent < 0 \
            or rate_percent > 100:
        raise EverydayError("Rate must be between 0 and 100 percent.")
    return amount, rate_percent


def _whole_months(months) -> int:
    # FIX24-BACKEND: int() truncated 12.9 months to 12 and read
    # True as 1; a fractional/bool length is a plain refusal.
    if isinstance(months, bool) or not isinstance(months, int):
        raise EverydayError("Months must be a whole number.")
    return months


def money_tool(  # noqa: PLR0911, PLR0912, PLR0913, PLR0915, PLR0917 — job table
        action: str, amount: float = 0, rate_percent: float = 0,
               months: int = 12, rate: float = 0,
               from_currency: str = "", to_currency: str = "") -> dict:
    """Loan EMI, monthly saving, interest, GST, discount, currency.

    Currency is honest-offline: Sangam has no live rate feed, so it
    converts only at a rate the user enters and says so — never an
    invented "today's rate". All results are exact Decimal paise
    (P27), parts summing to totals.
    """
    from decimal import Decimal  # noqa: PLC0415 — leaf helper

    action = (action or "").strip().lower()
    if action == "currency":
        if isinstance(amount, bool) or isinstance(rate, bool):
            raise EverydayError("Enter an amount of zero or more.")
        amount = float(amount)
        rate = float(rate)
        if not math.isfinite(amount) or amount < 0 or amount > 1e12:
            raise EverydayError("Enter an amount of zero or more.")
        if not math.isfinite(rate) or rate <= 0 or rate > 1e9:
            raise EverydayError(
                "Enter the exchange rate yourself — Sangam does not "
                "fetch live rates, so it will not invent one.")
        src = (from_currency or "from").strip().upper()[:8]
        dst = (to_currency or "to").strip().upper()[:8]
        # FIX24-BACKEND: the entered amount is shown as entered,
        # not paise-rounded — 0.001 of a foreign currency showed
        # as 0.0 beside a non-zero converted total.
        return {"ok": True, "action": action, "amount": amount,
                "rate": rate, "from_currency": src, "to_currency": dst,
                "total": float(_paise(Decimal(str(amount))
                                       * Decimal(str(rate)))),
                "note": f"Converted at the rate you entered "
                        f"(1 {src} = {rate} {dst}). Sangam has no live "
                        "rate feed, so check the rate before relying "
                        "on this."}
    amount, rate_percent = _check_amount(amount, rate_percent)
    amt = Decimal(str(amount))
    pct = Decimal(str(rate_percent))
    if action == "sip":
        # P26-CREATIVE-EVERYDAY: monthly saving estimate (SIP/RD
        # shape). Exact Decimal annuity-due maths: the deposit lands
        # at the start of each month and growth compounds monthly.
        # An estimate at the return the user enters — never a
        # promised return, and bank RD rules may differ.
        months = _whole_months(months)
        if months < 1 or months > 600:
            raise EverydayError(
                "Saving length must be 1 to 600 months.")
        monthly = amt
        monthly_rate = pct / 1200
        invested = monthly * months
        if monthly_rate == 0:
            total = invested
        else:
            total = (monthly
                     * ((1 + monthly_rate) ** months - 1)
                     / monthly_rate * (1 + monthly_rate))
        if total > Decimal(10) ** 15:
            raise EverydayError(
                "That estimate is too large — check the monthly "
                "amount, return and months.")
        total_q = _paise(total)
        invested_q = _paise(invested)
        return {"ok": True, "action": action,
                "monthly": float(_paise(monthly)),
                "months": months,
                "invested": float(invested_q),
                "total": float(total_q),
                "gain": float(total_q - invested_q),
                "note": f"You put in {float(invested_q):,.2f} over "
                        f"{months} months; estimated gain "
                        f"{float(total_q - invested_q):,.2f}. "
                        "Estimate only, not guaranteed: it assumes "
                        "the return you entered, a deposit at the "
                        "start of each month and monthly "
                        "compounding. Tax, fees and inflation are "
                        "not included, and a bank RD may work "
                        "slightly differently."}
    if action == "loan":
        months = _whole_months(months)
        if months < 1 or months > 600:
            raise EverydayError("Loan length must be 1 to 600 months.")
        monthly_rate = pct / 1200
        if monthly_rate == 0:
            exact_payment = amt / months
        else:
            factor = (1 + monthly_rate) ** months
            exact_payment = amt * monthly_rate * factor / (factor - 1)
        # P27: the EMI is rounded to paise first; totals are that
        # EMI times months, so the figures a person multiplies
        # agree exactly. The balance walk uses the rounded EMI.
        # FIX22-BACKEND: round UP to the paisa — half-up could
        # round below the exact EMI (at 1e12/100%/600mo, below
        # the monthly interest itself), so the shown balance
        # grew to 2.8e19 instead of reaching zero.
        from decimal import ROUND_CEILING  # noqa: PLC0415
        payment = exact_payment.quantize(
            Decimal("0.01"), rounding=ROUND_CEILING)
        yearly, balance = [], amt
        for month in range(1, months + 1):
            balance = balance * (1 + monthly_rate) - payment
            if month % 12 == 0 or month == months:
                yearly.append({
                    "year": (month + 11) // 12,
                    "paid_so_far": float(payment * month),
                    "still_owed": float(_paise(max(balance, Decimal(0))))})
        total_paid = payment * months
        return {"ok": True, "action": action,
                "monthly_payment": float(payment),
                "total_paid": float(total_paid),
                "total_interest": float(total_paid - _paise(amt)),
                "months": months, "yearly": yearly,
                "note": "Fixed-rate estimate. Fees, insurance and "
                        "floating rates are not included; a bank may "
                        "adjust the last payment by a few paise."}
    if action == "interest":
        months = _whole_months(months)
        if months < 1 or months > 1200:
            raise EverydayError("Time must be 1 to 1200 months.")
        total = _paise(amt * (1 + pct / 100) ** (Decimal(months) / 12))
        simple = _paise(amt * (1 + pct / 100 * months / 12))
        return {"ok": True, "action": action, "total": float(total),
                "interest": float(total - _paise(amt)),
                "simple_total": float(simple),
                "note": "Total assumes interest compounds once a year; "
                        "simple_total is shown for comparison. A bank "
                        "deposit may compound quarterly and differ."}
    if action == "gst_add":
        base = _paise(amt)
        tax = _paise(amt * pct / 100)
        return {"ok": True, "action": action, "base": float(base),
                "tax": float(tax), "total": float(base + tax)}
    if action == "gst_remove":
        total = _paise(amt)
        base = _paise(amt / (1 + pct / 100))
        return {"ok": True, "action": action, "base": float(base),
                "tax": float(total - base), "total": float(total)}
    if action == "discount":
        price = _paise(amt)
        saved = _paise(amt * pct / 100)
        return {"ok": True, "action": action, "saved": float(saved),
                "total": float(price - saved)}
    raise EverydayError(
        "Choose loan, monthly saving (SIP), interest, GST add, "
        "GST remove, discount or currency.")


# ----------------------------------------------------- P18: dates
def _parse_day(raw: str, label: str) -> date:
    text = (raw or "").strip()
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    # A full ISO datetime is still a clear day; trailing garbage
    # is not (FIX24-BACKEND: "2026-12-14garbage" was silently
    # truncated to the first 10 characters and accepted).
    try:
        from datetime import datetime  # noqa: PLC0415 — leaf helper
        return datetime.fromisoformat(
            text.replace("Z", "+00:00") if text.endswith("Z")
            else text).date()
    except ValueError:
        pass
    # P51B20-B: "20/12/2026" / "20 Dec 2026" / "20 disambar
    # 2026" are dates a person writes; only ISO was accepted.
    natural = parse_natural_date(text)
    if natural is not None:
        return natural
    raise EverydayError(
        f"{label} was not understood — try 20 Dec 2026 or "
        "2026-12-20.")


def _add_months(day: date, months: int) -> date:
    total = (day.year * 12 + day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    if not 1 <= year <= 9999:
        raise EverydayError("That date is out of range.")
    last = _calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def date_tool(  # noqa: PLR0912 — action table
        action: str, start: str = "", end: str = "",
        days: int = 0, weeks: int = 0, months: int = 0,
        years: int = 0) -> dict:
    action = (action or "").strip().lower()
    first = _parse_day(start, "Start date")
    if action == "add":
        counts = {}
        for value, label, cap in ((days, "days", 36600),
                                  (weeks, "weeks", 5200),
                                  (months, "months", 1200),
                                  (years, "years", 200)):
            # FIX24-BACKEND: int() truncated 1.9 days to 1, read
            # True as 1, and raised a bare ValueError on NaN.
            if isinstance(value, bool) \
                    or not isinstance(value, int):
                raise EverydayError(
                    f"{label.capitalize()} must be a whole number.")
            if abs(value) > cap:
                raise EverydayError(f"Too many {label} at once.")
            counts[label] = value
        try:
            result = _add_months(
                first, counts["months"] + 12 * counts["years"]) \
                + timedelta(days=counts["days"]
                            + 7 * counts["weeks"])
        except OverflowError as exc:
            # FIX23-BACKEND: 9999-12-31 + 1 day (or 0001-01-01 - 1)
            # raised OverflowError out of the plain-error contract.
            raise EverydayError(
                "That date is out of range — dates here run from "
                "year 1 to 9999.") from exc
        return {"ok": True, "action": action, "start": first.isoformat(),
                "result": result.isoformat(),
                "weekday": result.strftime("%A")}
    if action == "between":
        last = _parse_day(end, "End date")
        span = (last - first).days
        lo, hi = min(first, last), max(first, last)
        working = 0
        cursor = lo
        # Inclusive Mon-Fri count; bounded by the span cap below.
        if (hi - lo).days > 36600:
            raise EverydayError("Those dates are too far apart.")
        while True:
            if cursor.weekday() < 5:
                working += 1
            if cursor >= hi:
                # FIX24-BACKEND: incrementing past 9999-12-31
                # raised OverflowError (500 shape) for a span
                # ending at the last representable day.
                break
            cursor += timedelta(days=1)
        age = None
        if span >= 0:
            # FIX24-BACKEND: the borrow-one-month arithmetic
            # gave negative days (2026-01-31 -> 2026-03-01 was
            # 0y 1m -2d). Anchor on whole clamped months added
            # to the start, then count the remaining days.
            total_months = (last.year - first.year) * 12 \
                + last.month - first.month
            if _add_months(first, total_months) > last:
                total_months -= 1
            anchor = _add_months(first, total_months)
            y, m = divmod(total_months, 12)
            age = {"years": y, "months": m,
                   "days": (last - anchor).days}
        return {"ok": True, "action": action, "start": first.isoformat(),
                "end": last.isoformat(), "days": span,
                "weeks": abs(span) // 7, "extra_days": abs(span) % 7,
                "working_days": working, "age": age,
                "note": "Working days count Monday to Friday, both "
                        "end dates included; holidays are not known."}
    if action == "add_working":
        # P23-CREATIVE-EVERYDAY: "5 working days from Monday" — the
        # deadline question. Weekends skipped; holidays honestly not
        # known, so the note says to check them.
        if isinstance(days, bool) or not isinstance(days, int):
            raise EverydayError(
                "Working days must be a whole number.")
        count = days
        if abs(count) > 36600:
            raise EverydayError("Too many working days at once.")
        step = 1 if count > 0 else -1
        result, remaining = first, abs(count)
        try:
            while remaining:
                result += timedelta(days=step)
                if result.weekday() < 5:
                    remaining -= 1
        except OverflowError as exc:
            raise EverydayError(
                "That date is out of range — dates here run from "
                "year 1 to 9999.") from exc
        return {"ok": True, "action": action,
                "start": first.isoformat(),
                "result": result.isoformat(),
                "weekday": result.strftime("%A"),
                "working_days": count,
                "note": "Saturdays and Sundays are skipped; public "
                        "holidays are not known, so check those."}
    raise EverydayError(
        "Choose between two dates, add to a date, or add "
        "working days.")


# ------------------------------------------------------ P18: text
# P20-CREATIVE-EVERYDAY: speakable preparation for voice reading.
# Deterministic cleanup so a TTS engine does not read markdown symbols
# aloud; the words themselves are never rewritten by a model.
_ABBREVIATIONS = [
    (r"\bDr\.", "Doctor"), (r"\bMr\.", "Mister"), (r"\bMrs\.", "Missus"),
    (r"\bMs\.", "Miss"), (r"\bProf\.", "Professor"),
    (r"\be\.g\.", "for example"), (r"\bi\.e\.", "that is"),
    (r"\betc\.", "and so on"), (r"\bvs\.", "versus"),
    (r"\bapprox\.", "approximately"),
]


def _speakable(text: str) -> dict:
    out = text or ""
    # Code fences: drop the fence lines, keep the code words.
    out = re.sub(r"^```[^\n]*$", "", out, flags=re.MULTILINE)
    out = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", out)       # image alt
    out = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", out)        # link text
    out = re.sub(r"https?://\S+|www\.\S+", "", out)           # bare links
    out = re.sub(r"<[^>]+>", " ", out)                        # html tags
    lines = []
    for raw_line in out.splitlines():
        line = re.sub(r"^\s{0,3}#{1,6}\s+", "", raw_line)    # heading
        line = re.sub(r"^\s*>\s?", "", line)                  # quote
        line = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line)  # list marker
        if re.fullmatch(r"\s*(?:[-*_]\s*){3,}", line):
            continue                                          # rule
        if "|" in line:                                       # table row
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{3,}:?", c or "-") for c in cells):
                continue
            line = ", ".join(c for c in cells if c)
        lines.append(line)
    out = "\n".join(lines)
    out = re.sub(r"(\*\*|__|\*|_|~~|`)", "", out)             # emphasis/code
    out = re.sub(r"₹\s*([\d,]+(?:\.\d+)?)", r"\1 rupees", out)
    out = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"\1 percent", out)
    out = out.replace("&", " and ")
    for pattern, spoken in _ABBREVIATIONS:
        out = re.sub(pattern, spoken, out)
    # Pictographs are read as names or skipped unpredictably; drop them.
    out = re.sub(r"[\U0001f000-\U0001faff☀-➿️]", "", out)
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r" +([,.!?;:])", r"\1", out)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    if not out:
        raise EverydayError("Nothing readable in that text.")
    words = len(out.split())
    # Engine-sized parts (<=800 chars) split at sentence edges, so a
    # long reading can be spoken part by part without cutting words.
    sentences = re.split(r"(?<=[.!?])\s+", out.replace("\n", " "))
    parts: list[str] = []
    current = ""
    for raw_sentence in sentences:
        sentence = raw_sentence
        while len(sentence) > 800:
            cut = sentence.rfind(" ", 0, 800)
            cut = cut if cut > 0 else 800
            if current:
                parts.append(current)
                current = ""
            parts.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if current and len(current) + 1 + len(sentence) > 800:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return {"ok": True, "action": "speakable", "output": out,
            "words": words, "characters": len(out),
            "speaking_minutes": max(0.1, round(words / 150, 1)),
            "parts": parts, "part_count": len(parts),
            "note": "Cleaned on this device for reading aloud — "
                    "markdown and links removed, words unchanged. "
                    "Speaking time assumes about 150 words a minute."}


# P21-CREATIVE-EVERYDAY: transcript tidy (speech-to-text cleanup) and
# pulling emails/links/phone numbers out of messy text. Deterministic,
# local; words are never swapped for other words by a model.
_FILLERS = ("um", "uh", "erm", "hmm", "uhm")


def _transcript(text: str) -> dict:
    words_before = len(text.split())
    out = re.sub(r"[\[(]\d{1,2}:\d{2}(?::\d{2})?[\])]", " ", text)
    fillers = 0

    def _drop_filler(match: re.Match) -> str:
        nonlocal fillers
        fillers += 1
        return " "

    out = re.sub(r"(?i)\b(?:" + "|".join(_FILLERS) + r")\b[,.]?\s*",
                 _drop_filler, out)
    repeats = 0

    def _drop_repeat(match: re.Match) -> str:
        nonlocal repeats
        repeats += 1
        return match.group(1)

    out = re.sub(r"(?i)\b(\w+)(?:\s+\1\b)+", _drop_repeat, out)
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r" +([,.!?;:])", r"\1", out)
    out = re.sub(r"\bi\b", "I", out)
    out = re.sub(r"(^|[.!?]\s+)([a-z])",
                 lambda m: m.group(1) + m.group(2).upper(), out.strip())
    if out and out[-1].isalnum():
        out += "."
    if not out:
        raise EverydayError("Nothing readable in that transcript.")
    return {"ok": True, "action": "transcript", "output": out,
            "fillers_removed": fillers, "repeats_removed": repeats,
            "words_before": words_before,
            "words_after": len(out.split()),
            "note": "Tidied on this device: timestamps, filler sounds "
                    "(um, uh) and stuttered repeats removed, sentences "
                    "capitalised. Your words were not rewritten — "
                    "check names and numbers before sending."}


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_LINK_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"']+")
_PHONE_RE = re.compile(r"\+?\d[\d\s-]{7,}\d")
_EXTRACT_CAP = 500


def _extract(text: str, mode: str) -> dict:  # noqa: PLR0912 — kind table
    if mode not in ("", "all", "emails", "links", "phones"):
        raise EverydayError(
            "Choose emails, links, phone numbers, or all of them.")
    want = ("emails", "links", "phones") if mode in ("", "all") \
        else (mode,)
    found: dict[str, list[str]] = {"emails": [], "links": [],
                                   "phones": []}
    seen: dict[str, set[str]] = {k: set() for k in found}
    # P22-PERF: collection stops one past the cap per kind — the
    # output shows the first _EXTRACT_CAP and only needs to know a
    # 501st distinct item exists to say so honestly. Scanning on
    # (with a suffix scan over every phone seen) was quadratic:
    # 4,000 distinct numbers cost 1.74 s CPU in a 72 KB paste.
    limit = _EXTRACT_CAP + 1
    if "emails" in want:
        for found_match in _EMAIL_RE.finditer(text):
            key = found_match.group().lower()
            if key not in seen["emails"]:
                seen["emails"].add(key)
                found["emails"].append(key)
                if len(found["emails"]) >= limit:
                    break
    if "links" in want:
        for found_match in _LINK_RE.finditer(text):
            link = found_match.group().rstrip(".,;:!?)]}")
            if link.lower() not in seen["links"]:
                seen["links"].add(link.lower())
                found["links"].append(link)
                if len(found["links"]) >= limit:
                    break
    if "phones" in want:
        # Scan what is left after emails/links, so digits inside a
        # link are never mistaken for a phone number.
        rest = _LINK_RE.sub(" ", _EMAIL_RE.sub(" ", text))
        # Suffix index: every >=10-digit suffix of a kept number, so
        # "+91 …" vs bare "…" dedupe is a set lookup, not a scan.
        suffixes: set[str] = set()
        for found_match in _PHONE_RE.finditer(rest):
            match = found_match.group()
            digits = re.sub(r"\D", "", match)
            # A phone number, not an order number or a year range:
            # 10 digits, or 11-15 with a leading + country code.
            if not (len(digits) == 10
                    or (match.strip().startswith("+")
                        and 11 <= len(digits) <= 15)):
                continue
            if digits in suffixes or any(
                    digits[i:] in seen["phones"]
                    for i in range(len(digits) - 9)):
                continue
            number = ("+" if match.strip().startswith("+") else "") \
                + digits
            seen["phones"].add(digits)
            suffixes.update(
                digits[i:] for i in range(len(digits) - 9))
            found["phones"].append(number)
            if len(found["phones"]) >= limit:
                break
    truncated = any(len(v) > _EXTRACT_CAP for v in found.values())
    for key in found:
        found[key] = found[key][:_EXTRACT_CAP]
    labels = {"emails": "Emails", "links": "Links",
              "phones": "Phone numbers"}
    lines = []
    for key in want:
        if found[key]:
            lines.append(f"{labels[key]}:")
            lines.extend(found[key])
    total = sum(len(found[k]) for k in want)
    note = (f"Found {total} item(s) by pattern on this device — "
            "check each one; a pattern cannot prove an address or "
            "number is real.") if total else \
        "No emails, links or phone numbers found in that text."
    if truncated:
        note += f" Shown part is cut at {_EXTRACT_CAP} of each kind."
    return {"ok": True, "action": "extract", **found,
            "output": "\n".join(lines), "truncated": truncated,
            "note": note}


# P22-CREATIVE-EVERYDAY: subtitles from a transcript + a bounded
# pattern tester. Deterministic, local; words are never rewritten.
_STAMP_RE = re.compile(
    r"[\[(](?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?[\])]")


def _srt_time(seconds: float) -> str:
    total_ms = max(0, round(seconds * 1000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def _cue_chunks(text: str) -> list[str]:
    """Pack spoken text into subtitle cues (<=84 chars, word-safe)."""
    chunks: list[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        for word in sentence.split():
            if current and len(current) + 1 + len(word) > 84:
                chunks.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
            # A sentence end is a natural cue break once the cue is
            # long enough to read comfortably on its own.
            if current.endswith((".", "!", "?")) and len(current) >= 42:
                chunks.append(current)
                current = ""
    if current:
        chunks.append(current)
    return chunks


def _subtitles(text: str, mode: str = "") -> dict:
    # P23-CREATIVE-EVERYDAY: mode "vtt" makes WebVTT (the web-player
    # format) instead of .srt; any other mode is the shared UI select
    # and keeps the .srt default.
    import textwrap  # noqa: PLC0415 — leaf helper

    segments: list[tuple[float | None, str]] = []
    pos, start = 0, None
    for match in _STAMP_RE.finditer(text):
        before = text[pos:match.start()].strip()
        if before:
            segments.append((start, before))
        hours = int(match.group(1) or 0)
        start = hours * 3600 + int(match.group(2)) * 60 \
            + int(match.group(3)) + int(match.group(4) or 0) / 1000
        pos = match.end()
    tail = text[pos:].strip()
    if tail:
        segments.append((start, tail))
    timed = any(seg_start is not None for seg_start, _ in segments)
    cues: list[tuple[float, float, str]] = []
    clock = 0.0
    for index, (seg_start, seg_text) in enumerate(segments):
        chunks = _cue_chunks(seg_text)
        if not chunks:
            continue
        seg_clock = max(clock, seg_start or 0.0)
        next_start = next(
            (later for later, _ in segments[index + 1:]
             if later is not None), None)
        durations = [min(7.0, max(1.2, len(c.split()) / 2.5))
                     for c in chunks]
        if next_start is not None and seg_clock + sum(durations) \
                > next_start and sum(durations) > 0:
            room = max(0.5 * len(chunks), next_start - seg_clock)
            scale = room / sum(durations)
            durations = [max(0.5, d * scale) for d in durations]
        for chunk, duration in zip(chunks, durations, strict=True):
            cues.append((seg_clock, seg_clock + duration, chunk))
            seg_clock += duration
        clock = seg_clock
    if not cues:
        raise EverydayError("Nothing readable in that transcript.")
    if len(cues) > 5000:
        raise EverydayError(
            "That transcript makes over 5,000 subtitles — split it "
            "into parts first.")
    webvtt = (mode or "").strip().lower() == "vtt"
    blocks = []
    for number, (begin, end, chunk) in enumerate(cues, start=1):
        wrapped = "\n".join(textwrap.wrap(chunk, width=42))
        if webvtt:
            stamp = lambda s: _srt_time(s).replace(",", ".")  # noqa: E731
            blocks.append(f"{stamp(begin)} --> {stamp(end)}\n{wrapped}")
        else:
            blocks.append(f"{number}\n{_srt_time(begin)} --> "
                          f"{_srt_time(end)}\n{wrapped}")
    note = ("Subtitles timed from the timestamps in your transcript; "
            "words unchanged. Check them against the video before "
            "publishing." if timed else
            "Subtitle timing is estimated from speaking speed (about "
            "150 words a minute) because the transcript had no "
            "timestamps — check against the video and nudge as needed. "
            "Words unchanged.")
    return {"ok": True, "action": "subtitles",
            "output": ("WEBVTT\n\n" if webvtt else "")
                      + "\n\n".join(blocks) + "\n",
            "format": "vtt" if webvtt else "srt",
            "cues": len(cues), "timed_from_transcript": timed,
            "note": note}


_SRT_CUE_RE = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*"
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})[^\n]*\n"
    r"((?:(?!\n\s*\n).|\n(?!\s*\n))*?)(?=\n\s*\n|\Z)", re.DOTALL)


def _subtitle_shift(text: str, other: str) -> dict:
    """Move every .srt cue earlier/later (P23-CREATIVE-EVERYDAY).

    The fix when subtitles run ahead of or behind the voices: paste
    the .srt, give seconds like +2.5 or -1.25 in the second box.
    Cues pushed wholly before zero are dropped and counted; a cue
    straddling zero starts at zero. Words are never touched.
    """
    raw = (other or "").strip().replace("s", "")
    try:
        shift = float(raw)
    except ValueError as exc:
        raise EverydayError(
            "Give the seconds to move in the second box, like "
            "+2.5 (later) or -1.25 (earlier).") from exc
    if not math.isfinite(shift) or abs(shift) > 86400:
        raise EverydayError(
            "Move subtitles by at most a day (86400 seconds).")
    cues, dropped = [], 0
    for match in _SRT_CUE_RE.finditer(text or ""):
        parts = [int(match.group(i)) for i in range(1, 9)]
        begin = (parts[0] * 3600 + parts[1] * 60 + parts[2]
                 + parts[3] / 1000) + shift
        end = (parts[4] * 3600 + parts[5] * 60 + parts[6]
               + parts[7] / 1000) + shift
        words = match.group(9).strip()
        if end <= 0:
            dropped += 1
            continue
        cues.append((max(0.0, begin), end, words))
    if not cues and not dropped:
        raise EverydayError(
            "No subtitle cues found — paste an .srt file's text, "
            "with its 00:00:01,000 --> 00:00:03,000 lines.")
    if len(cues) > 5000:
        raise EverydayError(
            "That file has over 5,000 subtitles — split it first.")
    blocks = [f"{number}\n{_srt_time(begin)} --> {_srt_time(end)}\n"
              f"{words}"
              for number, (begin, end, words) in enumerate(cues, 1)]
    direction = "later" if shift > 0 else "earlier" if shift < 0 \
        else "not moved"
    note = (f"Every subtitle moved {abs(shift):g} second(s) "
            f"{direction}; words unchanged.")
    if dropped:
        note += (f" {dropped} subtitle(s) fell before the start "
                 "and were dropped.")
    return {"ok": True, "action": "subtitle_shift",
            "output": "\n\n".join(blocks) + ("\n" if blocks else ""),
            "cues": len(cues), "dropped": dropped, "shift": shift,
            "note": note}


# P24-CREATIVE-EVERYDAY: amount in words, percentages in plain
# words, and a subtitle check — the cheque/invoice, shop-maths and
# creator-QA jobs. Exact decimal maths; nothing invented.
_ONES = ["zero", "one", "two", "three", "four", "five", "six",
         "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
         "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty",
         "seventy", "eighty", "ninety"]


def _below_hundred(number: int) -> str:
    if number < 20:
        return _ONES[number]
    tens, rest = divmod(number, 10)
    return _TENS[tens] + (f"-{_ONES[rest]}" if rest else "")


def _below_thousand(number: int) -> str:
    hundreds, rest = divmod(number, 100)
    parts = []
    if hundreds:
        parts.append(f"{_ONES[hundreds]} hundred")
    if rest:
        parts.append(_below_hundred(rest))
    return " ".join(parts)


def _indian_words(number: int) -> str:
    """Lakh/crore grouping: 1,23,456 = one lakh twenty-three…"""
    if number == 0:
        return "zero"
    parts = []
    for value, name in ((10 ** 11, "kharab"), (10 ** 9, "arab"),
                        (10 ** 7, "crore"), (10 ** 5, "lakh"),
                        (1000, "thousand")):
        count, number = divmod(number, value)
        if count:
            parts.append(f"{_below_hundred(count)} {name}")
    if number:
        parts.append(_below_thousand(number))
    return " ".join(parts)


def _international_words(number: int) -> str:
    if number == 0:
        return "zero"
    parts = []
    for value, name in ((10 ** 12, "trillion"), (10 ** 9, "billion"),
                        (10 ** 6, "million"), (1000, "thousand")):
        count, number = divmod(number, value)
        if count:
            parts.append(f"{_below_thousand(count)} {name}")
    if number:
        parts.append(_below_thousand(number))
    return " ".join(parts)


def _number_words(text: str) -> dict:
    """Amount in words for a cheque/invoice (P24-CREATIVE-EVERYDAY).

    Indian system first (lakh, crore), international beside it.
    With a rupee sign the part after the point is paise (at most
    two digits — paise cannot split further); without it, decimal
    digits are spoken one by one, exactly as typed.
    """
    raw = (text or "").strip()
    rupees = bool(re.match(r"(?i)(?:\u20b9|rs\.?|inr)\s*", raw))
    raw = re.sub(r"(?i)^(?:\u20b9|rs\.?|inr)\s*", "", raw)
    raw = re.sub(r"(?i)\s*(?:rupees?|only)\.?$", "", raw).strip()
    match = re.fullmatch(r"([+-]?[\d,]+)(?:\.(\d+))?", raw)
    if not match:
        raise EverydayError(
            "Write the amount like 123456, 1,00,000 or "
            "\u20b95000.25.")
    whole = int(match.group(1).replace(",", ""))
    fraction = match.group(2) or ""
    if abs(whole) >= 10 ** 13:
        raise EverydayError(
            "That amount is too large to write in words here "
            "(under 10 lakh crore).")
    if len(fraction) > 10:
        raise EverydayError("Too many digits after the point.")
    negative = whole < 0 or (whole == 0 and raw.startswith("-"))
    indian = _indian_words(abs(whole))
    international = _international_words(abs(whole))
    if rupees:
        if len(fraction) > 2:
            raise EverydayError(
                "Paise go to two digits only, like \u20b95000.25.")
        paise = int((fraction + "00")[:2]) if fraction else 0
        unit = "rupee" if abs(whole) == 1 else "rupees"
        indian = f"{indian} {unit}"
        international = f"{international} {unit}"
        if paise:
            tail = (f" and {_below_hundred(paise)} "
                    f"{'paisa' if paise == 1 else 'paise'}")
            indian += tail
            international += tail
    elif fraction:
        spoken = " ".join(_ONES[int(digit)] for digit in fraction)
        indian = f"{indian} point {spoken}"
        international = f"{international} point {spoken}"
    if negative:
        indian = f"minus {indian}"
        international = f"minus {international}"
    indian = indian[:1].upper() + indian[1:]
    international = international[:1].upper() + international[1:]
    return {"ok": True, "action": "number_words",
            "indian": indian, "international": international,
            "output": f"Indian: {indian}\n"
                      f"International: {international}",
            "note": "Indian words use lakh and crore, the way "
                    "cheques and invoices here are written; check "
                    "the amount before signing."}


def _percent(text: str) -> dict:
    """Percentages in plain words (P24-CREATIVE-EVERYDAY).

    "15% of 2400", "450 is what percent of 900", "from 2400 to
    3000", "increase 2400 by 15%". Exact decimal maths; a
    repeating answer is shown as approximate, never fake-exact.
    """
    from decimal import Decimal  # noqa: PLC0415 — leaf helper

    raw = " ".join((text or "").strip().lower().split())
    num = r"([+-]?[\d,]+(?:\.\d+)?)"

    def dec(value: str) -> Decimal:
        return Decimal(value.replace(",", ""))

    def shown(value: Decimal) -> tuple[str, bool]:
        if value == value.to_integral_value():
            return f"{int(value):,}", True
        rounded = value.quantize(Decimal("0.0001"))
        if rounded == value:
            return f"{rounded.normalize():,f}", True
        return f"\u2248 {rounded.normalize():,f}", False

    match = re.fullmatch(
        rf"{num}\s*(?:%|percent|per cent)\s+of\s+{num}", raw)
    if match:
        rate, base = dec(match.group(1)), dec(match.group(2))
        result = rate * base / 100
        text_out, exact = shown(result)
        output = (f"{shown(rate)[0]}% of {shown(base)[0]} "
                  f"= {text_out}")
    elif (match := re.fullmatch(
            rf"{num}\s+is\s+what\s*(?:%|percent|per cent)\s+of\s+{num}",
            raw)):
        part, base = dec(match.group(1)), dec(match.group(2))
        if base == 0:
            raise EverydayError(
                "A share of zero has no percentage — check the "
                "second number.")
        result = part * 100 / base
        text_out, exact = shown(result)
        output = (f"{shown(part)[0]} is {text_out}% of "
                  f"{shown(base)[0]}")
    elif (match := re.fullmatch(rf"(?:from\s+)?{num}\s*(?:to|->)\s*{num}",
                                raw)) and raw.startswith("from"):
        start, end = dec(match.group(1)), dec(match.group(2))
        if start == 0:
            raise EverydayError(
                "Change from zero has no percentage — give the "
                "starting amount.")
        result = (end - start) * 100 / start
        text_out, exact = shown(abs(result))
        word = ("increase" if result > 0 else
                "decrease" if result < 0 else "no change")
        output = (f"From {shown(start)[0]} to {shown(end)[0]} is a "
                  f"{text_out}% {word}" if result else
                  f"From {shown(start)[0]} to {shown(end)[0]} is "
                  "no change (0%)")
    elif (match := re.fullmatch(
            rf"(increase|decrease|add|subtract)\s+{num}\s+by\s+"
            rf"{num}\s*(?:%|percent|per cent)", raw)) or (
            match := re.fullmatch(
                rf"{num}\s*([+-])\s*{num}\s*(?:%|percent|per cent)",
                raw)):
        if match.lastindex == 3 and match.group(1) in (
                "increase", "decrease", "add", "subtract"):
            up = match.group(1) in ("increase", "add")
            base, rate = dec(match.group(2)), dec(match.group(3))
        else:
            base, rate = dec(match.group(1)), dec(match.group(3))
            up = match.group(2) == "+"
        result = base * (100 + rate if up else 100 - rate) / 100
        text_out, exact = shown(result)
        output = (f"{shown(base)[0]} {'+' if up else '-'} "
                  f"{shown(rate)[0]}% = {text_out}")
    else:
        raise EverydayError(
            "Write it like: 15% of 2400, 450 is what percent of "
            "900, from 2400 to 3000, or increase 2400 by 15%.")
    if abs(result) > Decimal(10) ** 18:
        raise EverydayError("That answer is too large.")
    return {"ok": True, "action": "percent",
            "value": float(result), "exact": exact,
            "output": output,
            "note": "Worked out exactly on this device."
                    if exact else
                    "Rounded to 4 decimal places, marked \u2248."}


def _subtitle_check(text: str) -> dict:  # noqa: PLR0912 — check table
    """Check subtitles before publishing (P24-CREATIVE-EVERYDAY).

    Finds the problems viewers actually hit: overlapping cues,
    backwards timing, lines too long for the screen, more than two
    lines, and text that flashes past too fast to read. The
    limits (42 characters a line, 20 characters a second) are the
    common subtitle guidelines, and the note says so.
    """
    cues = []
    for match in _SRT_CUE_RE.finditer(text or ""):
        parts = [int(match.group(i)) for i in range(1, 9)]
        if max(parts[1], parts[2], parts[5], parts[6]) >= 60:
            cues.append((None, None, match.group(9).strip()))
            continue
        begin = (parts[0] * 3600 + parts[1] * 60 + parts[2]
                 + parts[3] / 1000)
        end = (parts[4] * 3600 + parts[5] * 60 + parts[6]
               + parts[7] / 1000)
        cues.append((begin, end, match.group(9).strip()))
    if not cues:
        raise EverydayError(
            "No subtitle cues found — paste an .srt or .vtt "
            "file's text, with its 00:00:01,000 --> 00:00:03,000 "
            "lines.")
    if len(cues) > 5000:
        raise EverydayError(
            "That file has over 5,000 subtitles — split it first.")
    problems: list[str] = []
    previous_end = None
    for number, (begin, end, words) in enumerate(cues, 1):
        if begin is None:
            problems.append(
                f"Subtitle {number}: its time is not a real clock "
                "time (minutes/seconds past 59).")
            continue
        if end <= begin:
            problems.append(
                f"Subtitle {number}: ends before it starts "
                f"({_srt_time(begin)} to {_srt_time(end)}).")
        if previous_end is not None and begin < previous_end:
            problems.append(
                f"Subtitle {number}: overlaps the one before it "
                f"(starts {_srt_time(begin)}, previous ends "
                f"{_srt_time(previous_end)}).")
        previous_end = max(previous_end or end, end)
        lines = [line.strip() for line in words.splitlines()
                 if line.strip()]
        if not lines:
            problems.append(f"Subtitle {number}: has no words.")
            continue
        if len(lines) > 2:
            problems.append(
                f"Subtitle {number}: {len(lines)} lines — two at "
                "most fits the screen.")
        for line in lines:
            if len(line) > 42:
                problems.append(
                    f"Subtitle {number}: a line is {len(line)} "
                    "characters long (42 fits most screens).")
                break
        duration = end - begin
        if duration > 0:
            speed = len(" ".join(lines)) / duration
            if speed > 20:
                problems.append(
                    f"Subtitle {number}: too fast to read "
                    f"({speed:.0f} characters a second; about 20 "
                    "is comfortable).")
            elif duration < 0.8:
                problems.append(
                    f"Subtitle {number}: shows for only "
                    f"{duration:.1f} seconds — a flash viewers "
                    "can miss.")
    shown = problems[:100]
    if problems:
        output = (f"{len(cues)} subtitle(s), {len(problems)} "
                  "problem(s):\n" + "\n".join(shown))
        if len(problems) > len(shown):
            output += (f"\n…and {len(problems) - len(shown)} more "
                       "problem(s) not shown.")
    else:
        output = (f"{len(cues)} subtitle(s) checked — no overlaps, "
                  "long lines or too-fast reading found.")
    return {"ok": True, "action": "subtitle_check",
            "cues": len(cues), "clean": not problems,
            "problems": shown, "problem_count": len(problems),
            "output": output,
            "note": "Limits are the common subtitle guidelines "
                    "(42 characters a line, two lines, about 20 "
                    "characters a second) — a guide, and only you "
                    "can check the words match the voices."}


# P23-CREATIVE-EVERYDAY: unit converter in plain words ("5 km to
# miles"). Factors are exact definitions where they exist (mile,
# pound, acre); data uses decimal 1000-based units and says so.
# Temperature is affine and handled apart. No live anything.
_UNIT_TABLE = {
    # kind: {canonical: (factor to base, [aliases])}
    "length": {
        "mm": (0.001, ["millimetre", "millimeter"]),
        "cm": (0.01, ["centimetre", "centimeter"]),
        "m": (1.0, ["metre", "meter"]),
        "km": (1000.0, ["kilometre", "kilometer"]),
        "inch": (0.0254, ["in", "inches"]),
        "foot": (0.3048, ["ft", "feet"]),
        "yard": (0.9144, ["yd"]),
        "mile": (1609.344, ["mi"]),
        "nautical mile": (1852.0, []),
    },
    "weight": {
        "g": (0.001, ["gram", "gramme"]),
        "kg": (1.0, ["kilogram", "kilo"]),
        "tonne": (1000.0, ["ton", "metric ton"]),
        "ounce": (0.028349523125, ["oz"]),
        "pound": (0.45359237, ["lb", "lbs"]),
        # P25-CREATIVE-EVERYDAY: Indian daily weights, exact.
        "quintal": (100.0, []),
        "tola": (0.0116638038, []),
        "carat": (0.0002, []),
        "stone": (6.35029318, []),
    },
    "volume": {
        "ml": (0.001, ["millilitre", "milliliter"]),
        "litre": (1.0, ["l", "liter"]),
        "gallon": (3.785411784, ["gal"]),
        "cup": (0.2365882365, []),
        # Metric recipe spoons (15 ml / 5 ml), stated in the note.
        "tablespoon": (0.015, ["tbsp"]),
        "teaspoon": (0.005, ["tsp"]),
    },
    "area": {
        "sqm": (1.0, ["square metre", "square meter", "m2"]),
        "sqft": (0.09290304, ["square foot", "square feet", "ft2"]),
        "acre": (4046.8564224, []),
        "hectare": (10000.0, ["ha"]),
        # Indian land measures with one fixed size. Bigha is NOT
        # here: its size changes by state, so it is refused plainly
        # in _units instead of guessed.
        "cent": (40.468564224, []),
        "guntha": (101.17141056, ["gunta"]),
        "sqyd": (0.83612736, ["square yard", "yd2"]),
        "sqkm": (1000000.0, ["square kilometre",
                             "square kilometer", "km2"]),
    },
    "data": {
        "bit": (0.125, []),
        "byte": (1.0, ["b"]),
        "kb": (1000.0, ["kilobyte"]),
        "mb": (1000.0 ** 2, ["megabyte"]),
        "gb": (1000.0 ** 3, ["gigabyte"]),
        "tb": (1000.0 ** 4, ["terabyte"]),
        # Binary sizes (1024-based), distinct from decimal above.
        "kib": (1024.0, ["kibibyte"]),
        "mib": (1024.0 ** 2, ["mebibyte"]),
        "gib": (1024.0 ** 3, ["gibibyte"]),
        "tib": (1024.0 ** 4, ["tebibyte"]),
    },
    "speed": {
        "kmh": (1.0, ["km/h", "kmph", "kilometres per hour",
                      "kilometers per hour"]),
        "mph": (1.609344, ["miles per hour"]),
        "ms": (3.6, ["m/s", "metres per second",
                     "meters per second"]),
        "knot": (1.852, []),
    },
    "time": {
        "second": (1.0, ["sec", "s"]),
        "minute": (60.0, ["min"]),
        "hour": (3600.0, ["hr", "h"]),
        "day": (86400.0, []),
        "week": (604800.0, []),
        # P51B96-B: "convert 1 year to days" / "ek saal me
        # kitne din" said Sangam does not know "year" while
        # the unit-span ask answered 365. A plain year is
        # 365 days, as that answer already states.
        "year": (365 * 86400.0, []),
    },
}
_UNIT_ALIASES = {}
for _kind, _units in _UNIT_TABLE.items():
    for _canonical, (_factor, _aliases) in _units.items():
        for _name in [_canonical, *_aliases]:
            _UNIT_ALIASES[_name] = (_kind, _canonical, _factor)
            _UNIT_ALIASES[_name + "s"] = (_kind, _canonical, _factor)
_TEMP_ALIASES = {"c": "c", "celsius": "c", "centigrade": "c",
                 "f": "f", "fahrenheit": "f",
                 "k": "k", "kelvin": "k"}


def _shown_number(number: float) -> str:
    # Plain readable rounding; the exact value rides in "value".
    # No scientific notation for small results a beginner must read.
    if number and abs(number) < 0.0001:
        shown = f"{number:,.10f}".rstrip("0").rstrip(".")
        if shown not in ("0", "-0"):
            return shown
        # P51B115-A: a tiny true answer (1 bit in TB) rounded
        # to a plain "0" — wrong, and stated as exact. Show
        # four significant digits as a plain decimal instead.
        from decimal import Decimal  # noqa: PLC0415 — rare path
        return format(Decimal(f"{number:.4g}"), "f")
    if abs(number) >= 1e16:
        # P51B115-A: past float's exact integers the .2f form
        # prints invented digits (8e27 as ...106,300,440,576).
        # Ten significant digits, plain and grouped, is honest.
        from decimal import Decimal  # noqa: PLC0415 — rare path
        return format(Decimal(f"{number:.10g}"), ",f")
    if abs(number) >= 100:
        return f"{number:,.2f}".rstrip("0").rstrip(".")
    return f"{number:,.4g}"


def _units(text: str) -> dict:  # noqa: PLR0912 — unit-kind table
    lowered = (text or "").strip().lower()
    # P25-CREATIVE-EVERYDAY: height the way people say it —
    # "5 ft 6 in to cm" / "5 feet 6 inches to cm".
    height = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s*(?:ft|feet|foot)\s+"
        r"(\d+(?:\.\d+)?)\s*(?:in|inch|inches)\s+"
        r"(?:to|=)\s+([a-z][a-z0-9 /]*?)\s*", lowered)
    if height:
        feet, inches = float(height.group(1)), float(height.group(2))
        dst_raw = " ".join(height.group(3).split())
        dst = _UNIT_ALIASES.get(dst_raw)
        if dst is None or dst[0] != "length":
            raise EverydayError(
                "Height is length — convert it to cm, metres, "
                "inches or another length unit.")
        result = (feet * 0.3048 + inches * 0.0254) / dst[2]
        return {"ok": True, "action": "units", "kind": "length",
                "value": result, "from_value": feet + inches / 12,
                "from_unit": "ft+in", "to_unit": dst[1],
                "output": f"{_shown_number(feet)} ft "
                          f"{_shown_number(inches)} in = "
                          f"{_shown_number(result)} {dst[1]}",
                "note": "Converted with exact unit definitions."}
    match = re.fullmatch(
        r"\s*([+-]?[\d,]+(?:\.\d+)?)\s*°?\s*([a-z][a-z0-9 /]*?)\s+"
        r"(?:to|in|=)\s+°?\s*([a-z][a-z0-9 /]*?)\s*",
        lowered)
    if not match:
        raise EverydayError(
            "Write it like: 5 km to miles, 100 c to f, "
            "5 ft 6 in to cm, or 2 gb to mb.")
    value = float(match.group(1).replace(",", ""))
    src_raw = " ".join(match.group(2).split())
    dst_raw = " ".join(match.group(3).split())
    if not math.isfinite(value) or abs(value) > 1e15:
        raise EverydayError("That number is too large to convert.")
    if src_raw in _TEMP_ALIASES or dst_raw in _TEMP_ALIASES:
        if src_raw not in _TEMP_ALIASES or dst_raw not in _TEMP_ALIASES:
            raise EverydayError(
                "Temperature only converts to another "
                "temperature. Choose Celsius, Fahrenheit or "
                "kelvin for both units.")
        src, dst = _TEMP_ALIASES[src_raw], _TEMP_ALIASES[dst_raw]
        celsius = {"c": value, "f": (value - 32) * 5 / 9,
                   "k": value - 273.15}[src]
        if celsius < -273.15:
            raise EverydayError(
                "That is colder than absolute zero — check the "
                "number.")
        result = {"c": celsius, "f": celsius * 9 / 5 + 32,
                  "k": celsius + 273.15}[dst]
        kind, note = "temperature", "Exact temperature conversion."
    else:
        if "bigha" in (src_raw, dst_raw) or \
                "beegha" in (src_raw, dst_raw):
            raise EverydayError(
                "A bigha is a different size in different states, "
                "so Sangam will not guess it. Convert from square "
                "feet or acres instead — like 1 acre to sqft.")
        src = _UNIT_ALIASES.get(src_raw)
        dst = _UNIT_ALIASES.get(dst_raw)
        if src is None or dst is None:
            # P51B114-A: never echo the typed unit back.
            raise EverydayError(
                "Sangam does not know that unit yet. It knows "
                "length, weight, temperature, volume, area, "
                "data, speed and time units — like kilometres, "
                "miles, kilograms, quintals, litres, acres, "
                "gigabytes, miles per hour and hours.")
        if src[0] != dst[0]:
            raise EverydayError(
                "Those units measure different things — one is "
                f"{src[0]} and the other is {dst[0]}. Choose "
                "two units that measure the same thing.")
        kind = src[0]
        result = value * src[2] / dst[2]
        src, dst = src[1], dst[1]
        if kind == "data" and {src, dst} & {"kib", "mib", "gib",
                                            "tib"}:
            note = ("Binary data: 1 KiB = 1024 bytes, "
                    "1 MiB = 1024 KiB, and so on. (KB/MB/GB here "
                    "are decimal, 1000-based.)")
        elif kind == "data":
            note = ("Data here is decimal: 1 KB = 1000 bytes, "
                    "1 MB = 1000 KB, and so on. For 1024-based "
                    "sizes use KiB/MiB/GiB.")
        elif {src, dst} & {"tablespoon", "teaspoon"}:
            note = ("Metric recipe spoons: 1 tablespoon = 15 ml, "
                    "1 teaspoon = 5 ml.")
        else:
            note = "Converted with exact unit definitions."

    return {"ok": True, "action": "units", "kind": kind,
            "value": result, "from_value": value,
            "from_unit": src, "to_unit": dst,
            "output": f"{_shown_number(value)} {src} = "
                      f"{_shown_number(result)} {dst}",
            "note": note}


# P25-CREATIVE-EVERYDAY: ratio / picture size + Roman numerals.
# Exact Fraction maths; a rounded resize or repeating percent is
# labelled, never presented as exact.
def _ratio(text: str) -> dict:
    from fractions import Fraction  # noqa: PLC0415 — small stdlib

    raw = " ".join((text or "").strip().lower().split())
    resize = re.fullmatch(
        r"(\d[\d,]*)\s*(?:x|×|:)\s*(\d[\d,]*)\s+to\s+"
        r"(width|height)\s+(\d[\d,]*)", raw)
    plain = re.fullmatch(r"(\d[\d,]*)\s*(x|×|:|/)\s*(\d[\d,]*)", raw)
    if not resize and not plain:
        raise EverydayError(
            "Write it like: 1920x1080, 1920x1080 to width 1280, "
            "3:2 to height 800, or 450/600.")
    match = resize or plain
    first = int(match.group(1).replace(",", ""))
    # Resize groups: first, second, width|height, target.
    # Plain groups: first, separator, second.
    second = int(match.group(2 if resize else 3).replace(",", ""))
    if first <= 0 or second <= 0 or first > 10 ** 9 \
            or second > 10 ** 9:
        raise EverydayError(
            "Both numbers must be above zero and not enormous.")
    share = Fraction(first, second)
    ratio = f"{share.numerator}:{share.denominator}"
    result: dict = {"ok": True, "action": "ratio", "ratio": ratio,
                    "value": float(share)}
    if resize:
        target = int(match.group(4).replace(",", ""))
        if target <= 0 or target > 10 ** 7:
            raise EverydayError(
                "The new width/height must be above zero.")
        exact = (Fraction(target * second, first)
                 if match.group(3) == "width"
                 else Fraction(target * first, second))
        # Nearest whole pixel, halves up (not banker's rounding).
        other = max(1, int(exact + Fraction(1, 2)))
        width, height = ((target, other) if match.group(3) == "width"
                         else (other, target))
        rounded = exact.denominator != 1
        result.update({
            "width": width, "height": height,
            "output": f"{first}x{second} ({ratio}) at "
                      f"{match.group(3)} {target} is "
                      f"{width}x{height}",
            "note": ("Rounded to the nearest whole pixel — the "
                     "exact size would be a fraction of a pixel."
                     if rounded else
                     "Exact: same shape, no rounding needed.")})
        return result
    if plain.group(2) in ("x", "×"):
        result.update({
            "width": first, "height": second,
            "megapixels": first * second / 1_000_000,
            "output": f"{first}x{second} is {ratio} "
                      f"({_shown_number(first * second / 1e6)} "
                      "megapixels)",
            "note": "Ratio is exact. To resize keeping the shape: "
                    f"{first}x{second} to width 1280."})
        return result
    percent = share * 100
    # Exact only when the percent terminates (denominator made of
    # 2s and 5s alone): 1/8 = 12.5% is exact, 1/3 repeats.
    rest = percent.denominator
    for factor in (2, 5):
        while rest % factor == 0:
            rest //= factor
    exact_pct = rest == 1
    if exact_pct:
        from decimal import Decimal, localcontext  # noqa: PLC0415

        with localcontext() as ctx:
            ctx.prec = 50
            shown_pct = format(
                (Decimal(percent.numerator)
                 / Decimal(percent.denominator)).normalize(), "f")
    else:
        shown_pct = f"≈{_shown_number(round(float(percent), 2))}"
    result.update({
        "percent": float(percent),
        "output": f"{first}/{second} = {ratio} = {shown_pct}%",
        "note": ("Exact." if exact_pct else
                 "Percent repeats forever, so it is shown "
                 "rounded with ≈.")})
    return result


_ROMAN_TABLE = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
                (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


def _roman(text: str) -> dict:
    raw = (text or "").strip()
    if re.fullmatch(r"\d+", raw):
        number = int(raw)
        if number == 0:
            raise EverydayError(
                "Roman numerals have no zero — they start at I (1).")
        if number > 3999:
            raise EverydayError(
                "Standard Roman numerals go up to 3999 (MMMCMXCIX).")
        out, rest = "", number
        for value, glyph in _ROMAN_TABLE:
            while rest >= value:
                out += glyph
                rest -= value
        return {"ok": True, "action": "roman", "value": number,
                "output": out,
                "note": f"{number} in Roman numerals."}
    upper = raw.upper()
    if re.fullmatch(r"[IVXLCDM]+", upper):
        values = {glyph: value for value, glyph in _ROMAN_TABLE
                  if len(glyph) == 1}
        number = 0
        for index, glyph in enumerate(upper):
            value = values[glyph]
            if index + 1 < len(upper) \
                    and values[upper[index + 1]] > value:
                number -= value
            else:
                number += value
        # Strict: only the standard writing is accepted (IIII,
        # VX and friends are refused, not silently reinterpreted).
        if not 1 <= number <= 3999 or _roman(str(number))["output"] \
                != upper:
            raise EverydayError(
                f"\"{raw}\" is not the standard Roman writing. "
                "For example 4 is IV and 49 is XLIX.")
        return {"ok": True, "action": "roman", "value": number,
                "output": str(number),
                "note": f"{upper} is {number}."}
    raise EverydayError(
        "Write a number like 2026, or Roman numerals like MMXXVI.")


# P26-CREATIVE-EVERYDAY: clock maths + fraction maths. Exact integer
# seconds / Fraction arithmetic; overnight and repeating decimals are
# named, never silently wrapped or faked exact.
_CLOCK = r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(am|pm)?"


def _clock_seconds(hour: str, minute: str, second: str | None,
                   meridiem: str | None) -> int:
    hours, minutes = int(hour), int(minute)
    seconds = int(second or 0)
    if minutes > 59 or seconds > 59:
        raise EverydayError(
            "Minutes and seconds on a clock go up to 59 — check "
            "the time.")
    if meridiem:
        if not 1 <= hours <= 12:
            raise EverydayError(
                "With am/pm the hour is 1 to 12 — like 5:45 pm.")
        hours = hours % 12 + (12 if meridiem == "pm" else 0)
    elif hours > 23:
        raise EverydayError(
            "The hour is 0 to 23, or 1 to 12 with am/pm — "
            "like 17:45 or 5:45 pm.")
    return hours * 3600 + minutes * 60 + seconds


def _clock_shown(total_seconds: int) -> str:
    total_seconds %= 86400
    return (f"{total_seconds // 3600:02d}:"
            f"{total_seconds % 3600 // 60:02d}")


def _span_shown(total_seconds: int) -> str:
    hours, rest = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour" + ("s" if hours != 1 else ""))
    if minutes or (not parts and not seconds):
        parts.append(f"{minutes} minute"
                     + ("s" if minutes != 1 else ""))
    if seconds:
        parts.append(f"{seconds} second"
                     + ("s" if seconds != 1 else ""))
    return " ".join(parts)


def _time_calc(text: str) -> dict:
    raw = " ".join((text or "").strip().lower().split())
    match = re.fullmatch(rf"{_CLOCK}\s+to\s+{_CLOCK}", raw)
    if match:
        start = _clock_seconds(*match.groups()[:4])
        end = _clock_seconds(*match.groups()[4:])
        overnight = end < start
        span = end - start + (86400 if overnight else 0)
        minutes = span // 60 if span % 60 == 0 else span / 60
        output = (f"{_clock_shown(start)} to {_clock_shown(end)}"
                  + (" (next day)" if overnight else "")
                  + f" is {_span_shown(span)} ({minutes} minutes)")
        return {"ok": True, "action": "time_calc",
                "minutes": minutes, "seconds": span,
                "overnight": overnight, "output": output,
                "note": "Counted forward from the first time; an "
                        "end earlier than the start is read as "
                        "the next day." if overnight else
                        "Counted forward from the first time."}
    match = re.fullmatch(
        rf"{_CLOCK}\s*([+-])\s*"
        r"(?:(\d+)\s*(?:h|hr|hrs|hour|hours))?\s*"
        r"(?:(\d+)\s*(?:m|min|mins|minute|minutes))?\s*"
        r"(?:(\d+)\s*(?:s|sec|secs|second|seconds))?", raw)
    if match and any(match.groups()[5:]):
        start = _clock_seconds(*match.groups()[:4])
        sign = 1 if match.group(5) == "+" else -1
        delta = sign * (int(match.group(6) or 0) * 3600
                        + int(match.group(7) or 0) * 60
                        + int(match.group(8) or 0))
        if abs(delta) > 7 * 86400:
            raise EverydayError(
                "That is more than a week of time — check the "
                "amount to add.")
        total = start + delta
        day_offset = total // 86400
        when = ("the next day" if day_offset == 1 else
                "the previous day" if day_offset == -1 else
                f"{abs(day_offset)} days "
                + ("later" if day_offset > 0 else "earlier")
                if day_offset else "the same day")
        output = (f"{_clock_shown(start)} "
                  f"{'+' if sign > 0 else '-'} "
                  f"{_span_shown(abs(delta))} is "
                  f"{_clock_shown(total)}"
                  + (f" ({when})" if day_offset else ""))
        return {"ok": True, "action": "time_calc",
                "result": _clock_shown(total),
                "day_offset": day_offset,
                "minutes": abs(delta) // 60
                if delta % 60 == 0 else abs(delta) / 60,
                "output": output,
                "note": f"The result is on {when}."}
    raise EverydayError(
        "Write it like: 9:30 to 17:45, 9:30 am to 5:45 pm, "
        "or 9:30 + 2h 15m.")


def _fraction(text: str) -> dict:  # noqa: PLR0912, PLR0915 — grammar table
    from fractions import Fraction  # noqa: PLC0415 — small stdlib

    raw = " ".join((text or "").strip().lower().split())
    part = r"(-?\d{1,12})(?:\s+(\d{1,12})/(\d{1,12})|/(\d{1,12}))?"

    def value(groups) -> Fraction:
        whole, mixed_num, mixed_den, den = groups
        if mixed_den is not None:
            if int(mixed_den) == 0:
                raise EverydayError(
                    "The bottom number of a fraction cannot be "
                    "zero.")
            sign = -1 if whole.startswith("-") else 1
            return Fraction(int(whole)) + sign * Fraction(
                int(mixed_num), int(mixed_den))
        if den is not None:
            if int(den) == 0:
                raise EverydayError(
                    "The bottom number of a fraction cannot be "
                    "zero.")
            return Fraction(int(whole), int(den))
        return Fraction(int(whole))

    def shown(frac: Fraction) -> str:
        if frac.denominator == 1:
            return str(frac.numerator)
        whole, rest = divmod(abs(frac.numerator), frac.denominator)
        sign = "-" if frac < 0 else ""
        if whole and rest:
            return f"{sign}{whole} {rest}/{frac.denominator}"
        return f"{frac.numerator}/{frac.denominator}"

    def decimal_shown(frac: Fraction) -> tuple[str, bool]:
        # Terminating only when the reduced denominator's prime
        # factors are 2s and 5s; anything else is marked ≈.
        den, twos, fives = frac.denominator, 0, 0
        while den % 2 == 0:
            den //= 2
            twos += 1
        while den % 5 == 0:
            den //= 5
            fives += 1
        exact = den == 1
        # Exact decimals get every place they need; repeating ones
        # are rounded half-up at 6 places and marked ≈ by caller.
        places = max(twos, fives, 1) if exact else 6
        scaled_frac = (abs(frac) * 10 ** places
                       + Fraction(1, 2))
        scaled = scaled_frac.numerator // scaled_frac.denominator
        digits = f"{scaled:0{places + 1}d}"
        body = (digits[:-places] + "." + digits[-places:])
        body = body.rstrip("0").rstrip(".") or "0"
        return ("-" if frac < 0 else "") + body, exact

    match = re.fullmatch(
        r"(-?\d+(?:\.\d+)?)\s*(%)?\s+(?:to|as)\s+(?:a\s+)?fraction",
        raw)
    if match:
        from decimal import Decimal  # noqa: PLC0415

        if len(match.group(1).replace("-", "").replace(".", "")) > 15:
            raise EverydayError("That number is too large.")
        result = Fraction(Decimal(match.group(1)))
        if match.group(2):
            result /= 100
        label = match.group(1) + (match.group(2) or "")
    else:
        match = re.fullmatch(
            rf"{part}(?:\s*([+\-*/x])\s*{part})?", raw)
        if not match or ("/" not in raw and not match.group(5)):
            raise EverydayError(
                "Write it like: 12/18, 3/4 + 1/6, 1 1/2 + 2 3/4, "
                "or 0.75 to fraction.")
        first = value(match.groups()[:4])
        if match.group(5):
            second = value(match.groups()[5:9])
            op = match.group(5)
            if op == "+":
                result = first + second
            elif op == "-":
                result = first - second
            elif op in ("*", "x"):
                result = first * second
            elif second == 0:
                raise EverydayError(
                    "Dividing by zero has no answer — check the "
                    "second fraction.")
            else:
                result = first / second
            label = (f"{shown(first)} "
                     f"{'×' if op in ('*', 'x') else op} "
                     f"{shown(second)}")
        else:
            result, label = first, raw
    if abs(result.numerator) > 10 ** 15 \
            or result.denominator > 10 ** 15:
        raise EverydayError("That answer is too large.")
    decimal, exact = decimal_shown(result)
    output = (f"{label} = {shown(result)}"
              + (f" ({result.numerator}/{result.denominator})"
                 if result.denominator != 1
                 and " " in shown(result) else "")
              + f" = {'' if exact else '≈ '}{decimal}")
    return {"ok": True, "action": "fraction",
            "numerator": result.numerator,
            "denominator": result.denominator,
            "exact": exact, "output": output,
            "note": "Worked out exactly; the decimal is exact."
                    if exact else
                    "The fraction is exact; the decimal repeats, "
                    "so it is rounded and marked ≈."}


_REGEX_FLAG_LETTERS = {"i": re.IGNORECASE, "m": re.MULTILINE,
                       "s": re.DOTALL, "x": re.VERBOSE}
# Modes belonging to the other text jobs in the shared UI select.
_SHARED_MODES = {"title", "upper", "lower", "sentence", "sort",
                 "sort_unique", "unique", "remove_blank", "reverse",
                 "base64", "url", "hex", "sha256", "sha1", "md5",
                 "all", "emails", "links", "phones"}


# --------------------------------------- P27: fuel / electricity / marks
def _plain_number(value, places: int = 2) -> str:
    """Trimmed plain number for everyday output (no trailing 0)."""
    from decimal import Decimal, InvalidOperation  # noqa: PLC0415

    try:
        rounded = Decimal(str(value)).quantize(
            Decimal(1).scaleb(-places))
    except InvalidOperation as exc:
        raise EverydayError("That number is too large.") from exc
    text = f"{rounded:,.{places}f}".rstrip("0").rstrip(".")
    return text or "0"


def _fuel(text: str) -> dict:
    """Fuel mileage, trip fuel/cost, budget distance (P27).

    "450 km in 15 litres" (mileage), "450 km at 15 km/l, petrol
    ₹105/litre" (trip), "₹2000 at ₹105/litre, 15 km/l" (budget).
    Exact Decimal; price only ever the one the user enters —
    Sangam has no live fuel price and will not invent one.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    raw = " ".join(raw.replace("₹", " rs ")
                   .replace("rs.", "rs").split())
    num = r"([\d,]+(?:\.\d+)?)"

    def dec(value: str) -> Decimal:
        return Decimal(value.replace(",", ""))

    def positive(value: Decimal, what: str) -> Decimal:
        if value <= 0 or value > Decimal(10) ** 9:
            raise EverydayError(f"Enter {what} above zero.")
        return value

    mileage = re.fullmatch(
        rf"{num}\s*(?:km|kilometres?|kilometers?)\s*"
        rf"(?:in|using|on|,)?\s*{num}\s*(?:litres?|liters?|l)\b",
        raw)
    if mileage:
        distance = positive(dec(mileage.group(1)), "a distance")
        litres = positive(dec(mileage.group(2)), "litres used")
        per_litre = distance / litres
        per_100 = litres * 100 / distance
        return {"ok": True, "action": "fuel",
                "distance_km": float(distance),
                "litres": float(_paise(litres)),
                "km_per_litre": float(_paise(per_litre)),
                "litres_per_100km": float(_paise(per_100)),
                "output": f"{_plain_number(distance)} km in "
                          f"{_plain_number(litres)} litres is "
                          f"{_plain_number(per_litre)} km per litre "
                          f"({_plain_number(per_100)} litres per "
                          "100 km).",
                "note": "Worked out from the distance and fuel you "
                        "entered; real mileage varies with traffic, "
                        "load and driving."}
    trip = re.fullmatch(
        rf"{num}\s*(?:km|kilometres?|kilometers?)\s*(?:at|,)?\s*"
        rf"{num}\s*km\s*(?:/|per)\s*(?:litre|liter|l)"
        rf"(?:\s*,?\s*(?:petrol|diesel|fuel)?\s*(?:rs\s*)?{num}"
        rf"\s*(?:/|per)\s*(?:litre|liter|l))?",
        raw)
    if trip:
        distance = positive(dec(trip.group(1)), "a distance")
        per_litre = positive(dec(trip.group(2)), "mileage")
        litres = distance / per_litre
        result = {"ok": True, "action": "fuel",
                  "distance_km": float(distance),
                  "km_per_litre": float(per_litre),
                  "litres": float(_paise(litres)),
                  "output": f"{_plain_number(distance)} km at "
                            f"{_plain_number(per_litre)} km per litre "
                            f"needs about {_plain_number(litres)} "
                            "litres.",
                  "note": "Estimate from the mileage you entered; "
                          "real mileage varies with traffic, load "
                          "and driving."}
        if trip.group(3):
            price = positive(dec(trip.group(3)), "a fuel price")
            cost = _paise(litres * price)
            result["cost"] = float(cost)
            result["output"] += (f" At ₹{_plain_number(price)} a "
                                 f"litre that is ₹{cost:,.2f}.")
            result["note"] += (" Price is the one you entered — "
                               "Sangam has no live fuel price.")
        return result
    budget = re.fullmatch(
        rf"(?:rs\s*)?{num}\s*(?:of\s+(?:petrol|diesel|fuel)\s*)?"
        rf"at\s*(?:rs\s*)?{num}\s*(?:/|per)\s*(?:litre|liter|l)"
        rf"\s*,?\s*{num}\s*km\s*(?:/|per)\s*(?:litre|liter|l)",
        raw)
    if budget:
        money = positive(dec(budget.group(1)), "an amount")
        price = positive(dec(budget.group(2)), "a fuel price")
        per_litre = positive(dec(budget.group(3)), "mileage")
        litres = money / price
        distance = litres * per_litre
        return {"ok": True, "action": "fuel",
                "litres": float(_paise(litres)),
                "distance_km": float(_paise(distance)),
                "km_per_litre": float(per_litre),
                "output": f"₹{_plain_number(money)} at "
                          f"₹{_plain_number(price)} a litre is "
                          f"{_plain_number(litres)} litres — about "
                          f"{_plain_number(distance)} km at "
                          f"{_plain_number(per_litre)} km per litre.",
                "note": "Estimate from the price and mileage you "
                        "entered; Sangam has no live fuel price."}
    raise EverydayError(
        "Write it like: 450 km in 15 litres, 450 km at 15 km/l "
        "petrol ₹105/litre, or ₹2000 at ₹105/litre, 15 km/l.")


def _electricity(text: str) -> dict:
    """Electricity units and cost (P27).

    "250 units at ₹7.50 per unit", "75 W for 10 hours a day for
    30 days at ₹7.50/unit", "1.5 kW for 8 hours". One unit is
    1 kWh. Exact Decimal. The rate is the user's own: real bills
    have slab rates, fixed charges and taxes that vary by state
    and connection, so those are named as excluded, never guessed.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    raw = " ".join(raw.replace("₹", " rs ")
                   .replace("rs.", "rs").split())
    num = r"([\d,]+(?:\.\d+)?)"
    rate = (rf"(?:\s*,?\s*(?:at\s*)?(?:rs\s*)?{num}"
            rf"\s*(?:/|per)\s*unit)?")

    def dec(value: str) -> Decimal:
        return Decimal(value.replace(",", ""))

    def finish(units: Decimal, price: str | None, lead: str) -> dict:
        if units <= 0 or units > Decimal(10) ** 9:
            raise EverydayError("That electricity use is out of range.")
        result = {"ok": True, "action": "electricity",
                  "units_kwh": float(_paise(units)),
                  "output": f"{lead}: {_plain_number(units, 3)} "
                            "units (kWh).",
                  "note": "One unit is 1 kWh. A real bill also has "
                          "slab rates, fixed charges and taxes that "
                          "vary by state and connection — those are "
                          "not included, so check your bill."}
        if price:
            per_unit = dec(price)
            if per_unit <= 0 or per_unit > 10000:
                raise EverydayError("Enter a price per unit above zero.")
            cost = _paise(units * per_unit)
            result["cost"] = float(cost)
            result["output"] += (f" At ₹{_plain_number(per_unit)} a "
                                 f"unit that is ₹{cost:,.2f}.")
        return result

    bill = re.fullmatch(
        rf"{num}\s*(?:units?|kwh)\s*(?:at\s*)?(?:rs\s*)?{num}"
        rf"\s*(?:/|per)\s*unit", raw)
    if bill:
        units = dec(bill.group(1))
        return finish(units, bill.group(2),
                      "Electricity used")
    appliance = re.fullmatch(
        rf"{num}\s*(kw|w|watts?)\s+for\s+{num}\s*"
        rf"(?:hours?|hrs?|h)(?:\s+a\s+day\s+for\s+{num}\s*days?)?"
        + rate, raw)
    if appliance:
        watts = dec(appliance.group(1)) * (
            1000 if appliance.group(2) == "kw" else 1)
        hours = dec(appliance.group(3))
        days = dec(appliance.group(4)) if appliance.group(4) else Decimal(1)
        if watts <= 0 or hours <= 0 or days <= 0 or hours > 24 * 366 \
                or days > 3660 or watts > Decimal(10) ** 7:
            raise EverydayError(
                "Enter watts, hours and days above zero, in range.")
        units = watts * hours * days / 1000
        lead = (f"{_plain_number(watts)} W for "
                f"{_plain_number(hours)} hours"
                + (f" a day for {_plain_number(days)} days"
                   if appliance.group(4) else ""))
        result = finish(units, appliance.group(5), lead)
        result["note"] += (" Watts are the label (nameplate) figure; "
                           "things like ACs and fridges switch on "
                           "and off, so real use is usually less.")
        return result
    raise EverydayError(
        "Write it like: 250 units at ₹7.50 per unit, or 75 W for "
        "10 hours a day for 30 days at ₹7.50/unit.")


def _marks(text: str) -> dict:
    """Marks, average and attendance (P27).

    "85/100, 42/50" (total + percent), "85, 90, 78" (average only —
    no maximum given, so no percent invented), "450/500", and
    "attended 68 of 80, need 75%" (exact can-miss / must-attend
    counts, Fraction maths; 100% after a miss is impossible and
    says so plainly).
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    attendance = re.fullmatch(
        r"(?:attended|present)\s+(\d+)\s+(?:of|out of|/)\s*(\d+)"
        r"\s*,?\s*(?:need|needed|required|target)\s*"
        r"([\d.]+)\s*(?:%|percent)", raw)
    if attendance:
        attended, total = int(attendance.group(1)), int(attendance.group(2))
        need = Fraction(attendance.group(3)) / 100
        if total <= 0 or attended < 0 or attended > total \
                or total > 100000:
            raise EverydayError(
                "Attended classes cannot be more than the total.")
        if need <= 0 or need > 1:
            raise EverydayError("Needed attendance must be 1 to 100%.")
        percent = Fraction(attended * 100, total)
        result = {"ok": True, "action": "marks",
                  "attended": attended, "total_classes": total,
                  "percent": float(_paise(percent.numerator
                                          / percent.denominator)),
                  "needed_percent": float(need * 100)}
        shown = _plain_number(result["percent"])
        if need == 1 and attended < total:
            result["must_attend_next"] = None
            result["output"] = (
                f"{attended} of {total} is {shown}%. 100% cannot "
                "be reached after a missed class — not possible "
                "from here.")
        elif percent / 100 >= need:
            # Largest misses x with attended/(total+x) >= need.
            can_miss = int(Fraction(attended, 1) / need) - total
            result["can_miss"] = max(can_miss, 0)
            result["output"] = (
                f"{attended} of {total} is {shown}%, at or above the "
                f"{_plain_number(float(need * 100))}% needed. You "
                f"can miss {result['can_miss']} more class(es) "
                "and stay at or above it.")
        else:
            # Smallest y with (attended+y)/(total+y) >= need.
            shortfall = need * total - attended
            must = -(-shortfall // (1 - need))
            result["must_attend_next"] = int(must)
            result["output"] = (
                f"{attended} of {total} is {shown}%, below the "
                f"{_plain_number(float(need * 100))}% needed. "
                f"Attend the next {int(must)} class(es) in a row "
                "to reach it.")
        result["note"] = ("Counts only the classes you entered; "
                          "check how your school or college rounds "
                          "and counts leave.")
        return result
    parts = [part.strip() for part in raw.split(",") if part.strip()]
    if not parts or len(parts) > 100:
        raise EverydayError(
            "Write marks like 85/100, 42/50 — or attended 68 of "
            "80, need 75%.")
    scored = [re.fullmatch(r"([\d.]+)\s*/\s*([\d.]+)", part)
              for part in parts]
    plain = [re.fullmatch(r"[\d.]+", part) for part in parts]
    from decimal import Decimal, InvalidOperation  # noqa: PLC0415

    try:
        if all(scored):
            total = sum(Decimal(m.group(1)) for m in scored if m)
            maximum = sum(Decimal(m.group(2)) for m in scored if m)
            if maximum <= 0 or total < 0 or total > maximum:
                raise EverydayError(
                    "Marks cannot be more than the maximum.")
            percent = _paise(total * 100 / maximum)
            return {"ok": True, "action": "marks",
                    "total": float(total), "maximum": float(maximum),
                    "percent": float(percent),
                    "average": float(_paise(total / len(parts))),
                    "output": f"{_plain_number(total)} of "
                              f"{_plain_number(maximum)} is "
                              f"{_plain_number(percent)}%.",
                    "note": "Worked out exactly from the marks you "
                            "entered."}
        if all(plain):
            values = [Decimal(part) for part in parts]
            if any(v < 0 or v > Decimal(10) ** 9 for v in values):
                raise EverydayError("Marks are out of range.")
            total = sum(values)
            average = _paise(total / len(values))
            return {"ok": True, "action": "marks",
                    "total": float(total),
                    "average": float(average),
                    "output": f"Total {_plain_number(total)} over "
                              f"{len(values)} mark(s); average "
                              f"{_plain_number(average)}.",
                    "note": "No maximum was given, so no percentage "
                            "is invented. Add it like 85/100 for a "
                            "percentage."}
    except InvalidOperation as exc:
        raise EverydayError("Those marks are not readable numbers.") from exc
    raise EverydayError(
        "Write marks like 85/100, 42/50 — or attended 68 of 80, "
        "need 75%.")


# ---------------- P28: recipe / home / travel / pay / tip / convert
def _fraction_shown(frac) -> str:
    """Exact plain fraction: 3, 3/4, or 2 1/4 (never a float)."""
    if frac.denominator == 1:
        return str(frac.numerator)
    whole, rest = divmod(abs(frac.numerator), frac.denominator)
    sign = "-" if frac < 0 else ""
    if whole and rest:
        return f"{sign}{whole} {rest}/{frac.denominator}"
    return f"{frac.numerator}/{frac.denominator}"


def _recipe(text: str) -> dict:  # noqa: PLR0912, PLR0915 — scale table
    """Scale a recipe exactly (P28).

    "serves 4 to 6: 200 g flour, 2 eggs, 1/2 tsp salt" scales
    every leading quantity by the exact fraction 3/2; "double:" /
    "half:" likewise. A line with no quantity ("salt to taste")
    is kept word for word and counted in the note — never given
    an invented amount. Ranges scale at both ends.
    """
    from fractions import Fraction  # noqa: PLC0415 — small stdlib

    raw = (text or "").strip()
    head, sep, body = raw.partition(":")
    if not sep or not body.strip():
        raise EverydayError(
            "Write it like: serves 4 to 6: 200 g flour, 2 eggs — "
            "or double: 200 g flour, 2 eggs.")
    head = " ".join(head.lower().split())
    serves = re.fullmatch(
        r"(?:serves|for)\s+(\d+)\s+(?:to|instead of)\s+(\d+)", head)
    # "for 8 instead of 4" reads new-first; "serves 4 to 6" old-first.
    if serves and head.startswith("for"):
        serves = (int(serves.group(2)), int(serves.group(1)))
    elif serves:
        serves = (int(serves.group(1)), int(serves.group(2)))
    if serves:
        old, new = serves
        if old <= 0 or new <= 0 or old > 10000 or new > 10000:
            raise EverydayError("Servings must be above zero.")
        scale = Fraction(new, old)
        lead = f"Serves {old} to {new} (×{_fraction_shown(scale)})"
    elif head in ("double", "twice"):
        scale, lead = Fraction(2), "Doubled (×2)"
    elif head in ("half", "halve"):
        scale, lead = Fraction(1, 2), "Halved (×1/2)"
    elif head in ("triple",):
        scale, lead = Fraction(3), "Tripled (×3)"
    else:
        raise EverydayError(
            "Start with serves 4 to 6:, double:, half: or triple: "
            "— then the ingredients.")
    qty = (r"(\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)"
           r"(?:\s*-\s*(\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?))?")

    def value(token: str) -> Fraction:
        token = token.strip()
        if " " in token:
            whole, part = token.split(None, 1)
            return Fraction(int(whole)) + Fraction(part)
        return Fraction(token)

    items = [item.strip() for chunk in body.splitlines()
             for item in chunk.split(",") if item.strip()]
    if not items or len(items) > 200:
        raise EverydayError("Give up to 200 ingredients to scale.")
    lines, unchanged = [], 0
    for item in items:
        match = re.match(rf"^{qty}\s*(.*)$", item)
        if not match or not match.group(3).strip():
            lines.append(item)
            unchanged += 1
            continue
        try:
            first = value(match.group(1)) * scale
            shown = _fraction_shown(first)
            if match.group(2):
                shown += "-" + _fraction_shown(
                    value(match.group(2)) * scale)
        except (ValueError, ZeroDivisionError) as exc:
            raise EverydayError(
                f"That quantity is not readable: {item}") from exc
        lines.append(f"{shown} {match.group(3).strip()}")
    if unchanged == len(items):
        raise EverydayError(
            "No quantities found to scale — write them first, "
            "like 200 g flour, 2 eggs.")
    note = ("Quantities scaled exactly. Cooking time and pan "
            "size do not scale the same way — check those "
            "yourself.")
    if unchanged:
        note += (f" {unchanged} line(s) had no quantity and are "
                 "unchanged.")
    return {"ok": True, "action": "recipe",
            "scale": f"{scale.numerator}/{scale.denominator}",
            "output": lead + ":\n" + "\n".join(lines),
            "note": note}


def _home(text: str) -> dict:  # noqa: PLR0912, PLR0915 — paint/tiles table
    """Paint litres and tile counts for a room (P28).

    Paint: "room 12 ft x 10 ft, height 9 ft, paint covers 100
    sq ft per litre, 2 coats" (optional "minus 40 sq ft for
    doors and windows", "include ceiling"). Tiles: "floor 12 ft
    x 10 ft, tile 2 ft x 2 ft, 10% extra, 8 per box". Exact
    Decimal; coverage is the figure on the user's tin — Sangam
    does not invent one. Feet or metres, converted exactly.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    unit = r"(ft|feet|foot|m|metres?|meters?)"

    def feet(value: str, unit_name: str) -> Decimal:
        amount = Decimal(value.replace(",", ""))
        if unit_name.startswith("m"):
            amount /= Decimal("0.3048")  # exact foot definition
        if amount <= 0 or amount > 10000:
            raise EverydayError("Room sizes must be above zero.")
        return amount

    paint = re.fullmatch(
        rf"room\s+{num}\s*{unit}\s*x\s*{num}\s*{unit}\s*,\s*"
        rf"height\s+{num}\s*{unit}"
        rf"(?:\s*,\s*minus\s+{num}\s*sq\s*(ft|m)"
        rf"(?:\s+for\s+doors\s+and\s+windows)?)?"
        rf"(?:\s*,\s*(include\s+ceiling))?"
        rf"\s*,\s*paint\s+covers\s+{num}\s*sq\s*(ft|m)"
        rf"\s+per\s+litre"
        rf"(?:\s*,\s*(\d+)\s+coats?)?", raw)
    if paint:
        length = feet(paint.group(1), paint.group(2))
        width = feet(paint.group(3), paint.group(4))
        height = feet(paint.group(5), paint.group(6))
        walls = 2 * (length + width) * height
        if paint.group(9):
            walls += length * width
        openings = Decimal(0)
        if paint.group(7):
            openings = Decimal(paint.group(7).replace(",", ""))
            if paint.group(8) == "m":
                openings /= Decimal("0.3048") ** 2
            if openings < 0 or openings >= walls:
                raise EverydayError(
                    "Doors and windows cannot be bigger than "
                    "the walls.")
        area = walls - openings
        covers = Decimal(paint.group(10).replace(",", ""))
        if paint.group(11) == "m":
            covers /= Decimal("0.3048") ** 2
        coats = int(paint.group(12) or 1)
        if covers <= 0 or covers > 10 ** 6 or not 1 <= coats <= 10:
            raise EverydayError(
                "Enter the coverage from the tin (sq ft per "
                "litre) and 1 to 10 coats.")
        litres = area * coats / covers
        return {"ok": True, "action": "home",
                "wall_area_sq_ft": float(_paise(area)),
                "coats": coats, "litres": float(_paise(litres)),
                "output": f"Walls are about "
                          f"{_plain_number(area)} sq ft"
                          + (" (ceiling included)"
                             if paint.group(9) else "")
                          + f". At {_plain_number(covers)} sq ft "
                          f"per litre, {coats} coat(s) need "
                          f"{_plain_number(litres)} litres — buy "
                          "a little more than that.",
                "note": "Doors and windows are "
                        + ("taken off as you entered."
                           if openings else
                           "not taken off unless you add "
                           "'minus 40 sq ft for doors and "
                           "windows'.")
                        + " Coverage is the figure you entered "
                        "from the tin; rough or new walls drink "
                        "more paint."}
    tiles = re.fullmatch(
        rf"floor\s+{num}\s*{unit}\s*x\s*{num}\s*{unit}\s*,\s*"
        rf"tile\s+{num}\s*{unit}\s*x\s*{num}\s*{unit}"
        rf"(?:\s*,\s*{num}\s*%\s+extra)?"
        rf"(?:\s*,\s*(\d+)\s+per\s+box)?", raw)
    if tiles:
        floor = (feet(tiles.group(1), tiles.group(2))
                 * feet(tiles.group(3), tiles.group(4)))
        tile = (feet(tiles.group(5), tiles.group(6))
                * feet(tiles.group(7), tiles.group(8)))
        extra = Decimal(tiles.group(9).replace(",", "")) \
            if tiles.group(9) else Decimal(0)
        if extra < 0 or extra > 100:
            raise EverydayError("Extra tiles: 0 to 100 percent.")
        exact = floor / tile * (1 + extra / 100)
        count = int(exact.to_integral_value(rounding="ROUND_CEILING"))
        result = {"ok": True, "action": "home",
                  "floor_area_sq_ft": float(_paise(floor)),
                  "tiles": count,
                  "output": f"Floor is {_plain_number(floor)} "
                            f"sq ft. You need {count} tiles"
                            + (f" (including "
                               f"{_plain_number(extra)}% extra)."
                               if extra else "."),
                  "note": "Counted by area. Edge tiles must be "
                          "cut to fit, and some break — extra "
                          "tiles (like 10% extra) cover that. "
                          "Grout gaps are not counted."}
        if tiles.group(10):
            per_box = int(tiles.group(10))
            if not 1 <= per_box <= 10000:
                raise EverydayError("Tiles per box is out of range.")
            boxes = -(-count // per_box)
            result["boxes"] = boxes
            result["output"] += (f" At {per_box} per box that "
                                 f"is {boxes} box(es).")
        return result
    raise EverydayError(
        "Write it like: room 12 ft x 10 ft, height 9 ft, paint "
        "covers 100 sq ft per litre, 2 coats — or floor 12 ft "
        "x 10 ft, tile 2 ft x 2 ft, 10% extra, 8 per box.")


def _duration_minutes(raw: str):
    """'2 hours 30 minutes' / '2h 30m' / '2.5 hours' / '90 minutes'."""
    from decimal import Decimal  # noqa: PLC0415

    match = re.fullmatch(
        r"(?:([\d,]+(?:\.\d+)?)\s*(?:hours?|hrs?|h))?\s*"
        r"(?:([\d,]+(?:\.\d+)?)\s*(?:minutes?|mins?|m))?", raw)
    if not match or not (match.group(1) or match.group(2)):
        return None
    minutes = Decimal(0)
    if match.group(1):
        minutes += Decimal(match.group(1).replace(",", "")) * 60
    if match.group(2):
        minutes += Decimal(match.group(2).replace(",", ""))
    return minutes


def _travel(text: str) -> dict:  # noqa: PLR0915 — three-shape table
    """Travel speed, time and distance (P28).

    "120 km in 2 hours 30 minutes" (average speed + pace),
    "120 km at 60 km/h" (time), "60 km/h for 45 minutes"
    (distance). Exact Decimal; a mile is exactly 1.609344 km.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    dist = rf"{num}\s*(km|kilometres?|kilometers?|miles?|mi)"
    speed = rf"{num}\s*(km/h|kmph|mph|miles?\s+per\s+hour)"
    note = ("Average over the whole time entered — stops and "
            "traffic are inside that average, not added.")

    def km(value: str, unit_name: str) -> Decimal:
        amount = Decimal(value.replace(",", ""))
        if unit_name.startswith(("mi", "mile")):
            amount *= Decimal("1.609344")
        if amount <= 0 or amount > Decimal(10) ** 9:
            raise EverydayError("Enter a distance above zero.")
        return amount

    def kmh(value: str, unit_name: str) -> Decimal:
        amount = Decimal(value.replace(",", ""))
        if unit_name.startswith(("mph", "mile")):
            amount *= Decimal("1.609344")
        if amount <= 0 or amount > 100000:
            raise EverydayError("Enter a speed above zero.")
        return amount

    match = re.fullmatch(rf"{dist}\s+in\s+(.+)", raw)
    if match:
        distance = km(match.group(1), match.group(2))
        minutes = _duration_minutes(match.group(3))
        if minutes is None or minutes <= 0:
            raise EverydayError(
                "Give the time like 2 hours 30 minutes.")
        per_hour = distance * 60 / minutes
        pace = minutes / distance
        pace_min = int(pace)
        pace_sec = int(_paise((pace - pace_min) * 60))
        if pace_sec == 60:
            pace_min, pace_sec = pace_min + 1, 0
        return {"ok": True, "action": "travel",
                "distance_km": float(_paise(distance)),
                "minutes": float(_paise(minutes)),
                "km_per_hour": float(_paise(per_hour)),
                "output": f"{_plain_number(distance)} km in "
                          f"{_plain_number(minutes)} minutes is "
                          f"{_plain_number(per_hour)} km/h on "
                          f"average ({pace_min} min "
                          f"{pace_sec:02d} sec per km).",
                "note": note}
    match = re.fullmatch(rf"{dist}\s+at\s+{speed}", raw)
    if match:
        distance = km(match.group(1), match.group(2))
        per_hour = kmh(match.group(3), match.group(4))
        minutes = distance * 60 / per_hour
        hours = int(minutes // 60)
        rest = int(_paise(minutes - hours * 60))
        if rest == 60:
            hours, rest = hours + 1, 0
        shown = (f"{hours} hour" + ("s" if hours != 1 else "")
                 if hours else "")
        if rest or not hours:
            shown = (shown + " " if shown else "") + \
                f"{rest} minute" + ("s" if rest != 1 else "")
        return {"ok": True, "action": "travel",
                "distance_km": float(_paise(distance)),
                "km_per_hour": float(_paise(per_hour)),
                "minutes": float(_paise(minutes)),
                "output": f"{_plain_number(distance)} km at "
                          f"{_plain_number(per_hour)} km/h takes "
                          f"{shown}.",
                "note": "At that steady average speed. " + note}
    match = re.fullmatch(rf"{speed}\s+for\s+(.+)", raw)
    if match:
        per_hour = kmh(match.group(1), match.group(2))
        minutes = _duration_minutes(match.group(3))
        if minutes is None or minutes <= 0:
            raise EverydayError(
                "Give the time like 45 minutes or 2 hours.")
        distance = per_hour * minutes / 60
        return {"ok": True, "action": "travel",
                "km_per_hour": float(_paise(per_hour)),
                "minutes": float(_paise(minutes)),
                "distance_km": float(_paise(distance)),
                "output": f"At {_plain_number(per_hour)} km/h for "
                          f"{_plain_number(minutes)} minutes you "
                          f"cover {_plain_number(distance)} km.",
                "note": "At that steady average speed. " + note}
    raise EverydayError(
        "Write it like: 120 km in 2 hours 30 minutes, 120 km "
        "at 60 km/h, or 60 km/h for 45 minutes.")


def _rupees(value: str, scale_word: str | None):
    """Exact rupees from '6,00,000' / '6 lakh' / '1.5 crore'."""
    from decimal import Decimal  # noqa: PLC0415

    amount = Decimal(value.replace(",", ""))
    if scale_word == "lakh":
        amount *= 100000
    elif scale_word == "crore":
        amount *= 10000000
    return amount


def _pay(text: str) -> dict:  # noqa: PLR0912, PLR0915 — period table
    """Pay conversion, gross only (P28).

    "₹6,00,000 a year", "₹500 an hour, 8 hours a day, 22 days
    a month", "₹50,000 a month, 22 days a month, 8 hours a
    day". Exact Decimal paise. In-hand/take-home and CTC are
    refused plainly: tax, PF and employer costs vary by person
    and company, so Sangam will not guess them.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    raw = " ".join(raw.replace("₹", " rs ")
                   .replace("rs.", "rs").split())
    if any(word in raw for word in
           ("in-hand", "in hand", "take home", "take-home", "ctc")):
        raise EverydayError(
            "Sangam cannot work out in-hand pay or CTC: income "
            "tax, PF and employer costs differ for every person "
            "and company. Give the gross pay instead, like "
            "₹50,000 a month, and check in-hand on the payslip.")
    num = r"([\d,]+(?:\.\d+)?)\s*(lakh|crore)?"
    # Hours/days clauses in either order, then the pay itself.
    hours_match = re.search(
        r",\s*([\d,]+(?:\.\d+)?)\s+hours?\s+a\s+day", raw)
    days_match = re.search(
        r",\s*([\d,]+(?:\.\d+)?)\s+days?\s+a\s+month", raw)
    main = re.sub(r",\s*[\d,]+(?:\.\d+)?\s+hours?\s+a\s+day",
                  "", raw)
    main = re.sub(r",\s*[\d,]+(?:\.\d+)?\s+days?\s+a\s+month",
                  "", main)
    match = re.fullmatch(
        rf"(?:rs\s*)?{num}\s+(?:a|an|per)\s+"
        r"(year|month|day|hour)", main)
    if not match:
        raise EverydayError(
            "Write it like: ₹6,00,000 a year, ₹50,000 a month, "
            "or ₹500 an hour, 8 hours a day, 22 days a month.")
    amount = _rupees(match.group(1), match.group(2))
    period = match.group(3)
    hours = Decimal(hours_match.group(1).replace(",", "")) \
        if hours_match else None
    days = Decimal(days_match.group(1).replace(",", "")) \
        if days_match else None
    if amount <= 0 or amount > Decimal(10) ** 12:
        raise EverydayError("Enter pay above zero.")
    if hours is not None and not 0 < hours <= 24:
        raise EverydayError("Hours a day must be 1 to 24.")
    if days is not None and not 0 < days <= 31:
        raise EverydayError("Days a month must be 1 to 31.")
    result: dict = {"ok": True, "action": "pay"}
    if period == "year":
        result["yearly"] = float(_paise(amount))
        result["monthly"] = float(_paise(amount / 12))
        lead = (f"₹{amount:,.2f} a year is "
                f"₹{_paise(amount / 12):,.2f} a month")
    elif period == "month":
        result["monthly"] = float(_paise(amount))
        result["yearly"] = float(_paise(amount * 12))
        lead = (f"₹{amount:,.2f} a month is "
                f"₹{_paise(amount * 12):,.2f} a year")
        if days:
            result["daily"] = float(_paise(amount / days))
            lead += (f", ₹{_paise(amount / days):,.2f} a day "
                     f"over {_plain_number(days)} days")
            if hours:
                result["hourly"] = float(
                    _paise(amount / days / hours))
                lead += (f" and "
                         f"₹{_paise(amount / days / hours):,.2f} "
                         "an hour")
    elif period == "day":
        result["daily"] = float(_paise(amount))
        lead = f"₹{amount:,.2f} a day"
        if days:
            result["monthly"] = float(_paise(amount * days))
            result["yearly"] = float(_paise(amount * days * 12))
            lead += (f" over {_plain_number(days)} days a month "
                     f"is ₹{_paise(amount * days):,.2f} a month, "
                     f"₹{_paise(amount * days * 12):,.2f} a year")
    else:  # hour
        result["hourly"] = float(_paise(amount))
        lead = f"₹{amount:,.2f} an hour"
        if hours:
            result["daily"] = float(_paise(amount * hours))
            lead += (f" for {_plain_number(hours)} hours a day "
                     f"is ₹{_paise(amount * hours):,.2f} a day")
            if days:
                monthly = amount * hours * days
                result["monthly"] = float(_paise(monthly))
                result["yearly"] = float(_paise(monthly * 12))
                lead += (f", ₹{_paise(monthly):,.2f} a month "
                         f"over {_plain_number(days)} days, "
                         f"₹{_paise(monthly * 12):,.2f} a year")
    result["output"] = lead + "."
    result["note"] = ("Gross pay only, before income tax, PF and "
                      "other deductions — in-hand pay will be "
                      "less and differs for every person, so "
                      "check the payslip. Rounded to the paise.")
    return result


def _tip(text: str) -> dict:
    """Tip and split a bill, shares summing exactly (P28).

    "₹1,250 bill, 10% tip, split 4", "₹900 bill, split between
    4 people", "₹1,000 bill, ₹100 tip, split 3". Exact Decimal
    paise: when the total does not divide evenly the first
    people pay one paise more, so the shares add to the total.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    raw = " ".join(raw.replace("₹", " rs ")
                   .replace("rs.", "rs").split())
    num = r"([\d,]+(?:\.\d+)?)\s*(lakh|crore)?"
    match = re.fullmatch(
        rf"(?:rs\s*)?{num}\s+bill"
        rf"(?:\s*,\s*(?:([\d,]+(?:\.\d+)?)\s*%\s*tip"
        rf"|(?:rs\s*)?{num}\s+tip))?"
        r"(?:\s*,\s*split(?:\s+between)?\s+(\d+)"
        r"(?:\s+(?:people|persons|ways))?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: ₹1,250 bill, 10% tip, split 4.")
    bill = _paise(_rupees(match.group(1), match.group(2)))
    if bill <= 0 or bill > Decimal(10) ** 12:
        raise EverydayError("Enter a bill above zero.")
    if match.group(3):
        percent = Decimal(match.group(3).replace(",", ""))
        if percent < 0 or percent > 100:
            raise EverydayError("Tip must be 0 to 100 percent.")
        tip = _paise(bill * percent / 100)
    elif match.group(4):
        tip = _paise(_rupees(match.group(4), match.group(5)))
        if tip < 0 or tip > bill:
            raise EverydayError(
                "The tip cannot be more than the bill.")
    else:
        tip = Decimal("0.00")
    people = int(match.group(6) or 1)
    if not 1 <= people <= 100:
        raise EverydayError("Split between 1 and 100 people.")
    total = bill + tip
    paise_total = int(total * 100)
    base, extra = divmod(paise_total, people)
    shares = [Decimal(base + (1 if index < extra else 0)) / 100
              for index in range(people)]
    result = {"ok": True, "action": "tip",
              "bill": float(bill), "tip": float(tip),
              "total": float(total), "people": people,
              "shares": [float(share) for share in shares],
              "output": f"Bill ₹{bill:,.2f} + tip ₹{tip:,.2f} "
                        f"= ₹{total:,.2f}."
                        + (f" Split {people} ways: "
                           + ", ".join(f"₹{share:,.2f}"
                                       for share in shares)
                           + " each." if people > 1 else ""),
              "note": "Worked out exactly to the paise from the "
                      "figures you entered; check whether the "
                      "bill already includes a service charge."}
    if extra:
        result["note"] += (f" The total does not divide evenly, "
                           f"so the first {extra} person(s) pay "
                           "one paise more and the shares still "
                           "add up exactly.")
    return result


def _subtitle_convert(text: str, mode: str) -> dict:
    """Convert subtitles .srt <-> .vtt (P28).

    Paste either format; mode "vtt"/"srt" picks the target, any
    other mode (the shared UI select) converts to the other
    format. Words and timings are carried exactly (",5" is
    500 ms); cue numbers/identifiers and timing settings are
    not carried, and the note says so.
    """
    cues = []
    for match in _SRT_CUE_RE.finditer(text or ""):
        stamps = []
        for hour, minute, second, milli in (
                match.groups()[0:4], match.groups()[4:8]):
            stamps.append(int(hour) * 3600 + int(minute) * 60
                          + int(second)
                          + int(milli.ljust(3, "0")) / 1000)
        cues.append((stamps[0], stamps[1],
                     match.group(9).strip()))
    if not cues:
        raise EverydayError(
            "No subtitle cues found — paste an .srt or .vtt "
            "file's text, with its 00:00:01,000 --> "
            "00:00:03,000 lines.")
    if len(cues) > 5000:
        raise EverydayError(
            "That file has over 5,000 subtitles — split it first.")
    is_vtt = (text or "").lstrip().upper().startswith("WEBVTT")
    target = (mode or "").strip().lower()
    if target not in ("srt", "vtt"):
        target = "srt" if is_vtt else "vtt"
    blocks = []
    for number, (begin, end, words) in enumerate(cues, 1):
        if target == "vtt":
            stamp = _srt_time(begin).replace(",", ".")
            stamp_end = _srt_time(end).replace(",", ".")
            blocks.append(f"{stamp} --> {stamp_end}\n{words}")
        else:
            blocks.append(f"{number}\n{_srt_time(begin)} --> "
                          f"{_srt_time(end)}\n{words}")
    return {"ok": True, "action": "subtitle_convert",
            "output": ("WEBVTT\n\n" if target == "vtt" else "")
                      + "\n\n".join(blocks) + "\n",
            "format": target, "cues": len(cues),
            "note": f"Converted to .{target}; words and timings "
                    "unchanged. Cue numbers, names and timing "
                    "settings are not carried across."}



# --------------------------------------- P29: creative/everyday depth
_LENGTH_UNIT = r"(ft|feet|foot|inch|inches|in|cm|m|metres?|meters?)"


def _length_cm(value: str, unit: str):
    """Exact length in cm (1 inch = 2.54 cm, 1 foot = 30.48 cm)."""
    from decimal import Decimal  # noqa: PLC0415

    amount = Decimal(value.replace(",", ""))
    factor = {"ft": "30.48", "feet": "30.48", "foot": "30.48",
              "inch": "2.54", "inches": "2.54", "in": "2.54",
              "cm": "1", "m": "100", "metre": "100",
              "metres": "100", "meter": "100", "meters": "100"}
    cm = amount * Decimal(factor[unit])
    if cm <= 0 or cm > 100000:
        raise EverydayError("Enter a size above zero (up to 1 km).")
    return cm


def _print_size(text: str) -> dict:
    """Print size <-> pixels at a DPI, plus A-paper (P29).

    "3000x2000 pixels at 300 dpi", "6x4 inch at 300 dpi",
    "15x10 cm at 300 dpi", "a4 at 300 dpi". Exact Decimal
    (1 inch = 2.54 cm); pixels rounded half-up to whole pixels
    and named as rounded. Printer margins/bleed not included.
    """
    from decimal import ROUND_HALF_UP, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    note = ("Print size only: printer margins and bleed (extra "
            "picture past the edge) are not included, and DPI "
            "does not change how big it looks on a screen.")

    def dpi_of(value: str) -> Decimal:
        dpi = Decimal(value.replace(",", ""))
        if dpi < 10 or dpi > 2400:
            raise EverydayError("DPI must be between 10 and 2400.")
        return dpi

    def whole(value) -> int:
        return int(value.quantize(Decimal("1"),
                                  rounding=ROUND_HALF_UP))

    pixels = re.fullmatch(
        rf"{num}\s*x\s*{num}\s*(?:pixels?|px)\s+at\s+"
        rf"{num}\s*dpi", raw)
    if pixels:
        width_px, height_px = (Decimal(pixels.group(1).replace(",", "")),
                               Decimal(pixels.group(2).replace(",", "")))
        if not (1 <= width_px <= 100000 and 1 <= height_px <= 100000):
            raise EverydayError("Pixel sizes must be 1 to 100,000.")
        dpi = dpi_of(pixels.group(3))
        width_in, height_in = width_px / dpi, height_px / dpi
        return {"ok": True, "action": "print_size",
                "width_in": float(_paise(width_in)),
                "height_in": float(_paise(height_in)),
                "output": f"{_plain_number(width_px)}x"
                          f"{_plain_number(height_px)} pixels at "
                          f"{_plain_number(dpi)} dpi prints at "
                          f"{_plain_number(width_in)} x "
                          f"{_plain_number(height_in)} inch "
                          f"({_plain_number(width_in * Decimal('2.54'))}"
                          f" x "
                          f"{_plain_number(height_in * Decimal('2.54'))}"
                          " cm).",
                "note": note}
    paper = re.fullmatch(rf"(a3|a4|a5|a6)\s+at\s+{num}\s*dpi", raw)
    sizes = {"a3": (297, 420), "a4": (210, 297),
             "a5": (148, 210), "a6": (105, 148)}
    if paper:
        dpi = dpi_of(paper.group(2))
        width_mm, height_mm = sizes[paper.group(1)]
        width_px = whole(Decimal(width_mm) / Decimal("25.4") * dpi)
        height_px = whole(Decimal(height_mm) / Decimal("25.4") * dpi)
        return {"ok": True, "action": "print_size",
                "width_px": width_px, "height_px": height_px,
                "output": f"{paper.group(1).upper()} is {width_mm} x "
                          f"{height_mm} mm. At "
                          f"{_plain_number(dpi)} dpi that is "
                          f"{width_px:,} x {height_px:,} pixels "
                          "(rounded to whole pixels).",
                "note": note}
    want = re.fullmatch(
        rf"{num}\s*x\s*{num}\s*(inch|inches|in|cm)\s+at\s+"
        rf"{num}\s*dpi", raw)
    if want:
        width_cm = _length_cm(want.group(1), want.group(3))
        height_cm = _length_cm(want.group(2), want.group(3))
        dpi = dpi_of(want.group(4))
        width_px = whole(width_cm / Decimal("2.54") * dpi)
        height_px = whole(height_cm / Decimal("2.54") * dpi)
        return {"ok": True, "action": "print_size",
                "width_px": width_px, "height_px": height_px,
                "output": f"{_plain_number(Decimal(want.group(1).replace(',', '')))}"
                          f"x{_plain_number(Decimal(want.group(2).replace(',', '')))} "
                          f"{want.group(3)} at {_plain_number(dpi)} "
                          f"dpi needs {width_px:,} x {height_px:,} "
                          "pixels (rounded to whole pixels).",
                "note": note}
    raise EverydayError(
        "Write it like: 3000x2000 pixels at 300 dpi, 6x4 inch "
        "at 300 dpi, or a4 at 300 dpi.")


def _fabric(text: str) -> dict:  # noqa: PLR0915 — curtain table
    """Curtain fabric panels and length (P29).

    "window 6 ft wide, 7 ft drop, fabric 54 inch wide,
    fullness 2, hem 6 inch". Panels rounded up; fullness
    defaults to 2 and is named when assumed; no hem is added
    unless entered. Pattern repeat, shrinkage and seam
    allowances are not included (note says so).
    """
    from decimal import ROUND_CEILING, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"window\s+{num}\s*{_LENGTH_UNIT}\s+wide\s*,\s*"
        rf"{num}\s*{_LENGTH_UNIT}\s+drop\s*,\s*"
        rf"fabric\s+{num}\s*{_LENGTH_UNIT}\s+wide"
        rf"(?:\s*,\s*fullness\s+{num})?"
        rf"(?:\s*,\s*hem\s+{num}\s*{_LENGTH_UNIT})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: window 6 ft wide, 7 ft drop, fabric "
            "54 inch wide, fullness 2, hem 6 inch.")
    window = _length_cm(match.group(1), match.group(2))
    drop = _length_cm(match.group(3), match.group(4))
    fabric_wide = _length_cm(match.group(5), match.group(6))
    assumed = match.group(7) is None
    fullness = Decimal(match.group(7).replace(",", "")) \
        if match.group(7) else Decimal(2)
    if fullness < 1 or fullness > 4:
        raise EverydayError(
            "Fullness is usually 1.5 to 2.5 (1 is flat, 4 is "
            "very gathered). Enter 1 to 4.")
    hem = _length_cm(match.group(8), match.group(9)) \
        if match.group(8) else Decimal(0)
    panels = int((window * fullness / fabric_wide).to_integral_value(
        rounding=ROUND_CEILING))
    if panels > 1000:
        raise EverydayError("That is over 1,000 panels — check "
                            "the sizes.")
    total_cm = panels * (drop + hem)
    metres = total_cm / 100
    return {"ok": True, "action": "fabric", "panels": panels,
            "fabric_metres": float(_paise(metres)),
            "output": f"At fullness {_plain_number(fullness)}"
                      + (" (assumed — add 'fullness 1.5' to "
                         "change it)" if assumed else "")
                      + f" you need {_plain_number(window * fullness / 100)}"
                        f" m of curtain width: {panels} panel(s) "
                        f"of your fabric, each "
                        f"{_plain_number((drop + hem) / 100)} m "
                        f"long — {_plain_number(metres)} m of "
                        "fabric in total.",
            "note": "Hem is "
                    + ("included as you entered it. "
                       if hem else
                       "not added — add 'hem 6 inch' if you "
                       "want it counted. ")
                    + "Pattern repeat matching, shrinkage and "
                      "seam allowances are not included; buy a "
                      "little extra."}


def _knitting(text: str) -> dict:
    """Knitting/crochet gauge -> stitches and rows (P29).

    "20 stitches and 28 rows per 10 cm, want 50 cm wide and
    60 cm long". Counts rounded to whole stitches/rows, with
    the exact figure shown when rounding happens. Pattern
    repeats and edge stitches are not included.
    """
    from decimal import ROUND_HALF_UP, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"{num}\s+stitches(?:\s+and\s+{num}\s+rows)?\s+per\s+"
        rf"{num}\s*(cm|inch|inches|in)\s*,\s*want\s+"
        rf"{num}\s*{_LENGTH_UNIT}\s+wide"
        rf"(?:\s+and\s+{num}\s*{_LENGTH_UNIT}\s+long)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: 20 stitches and 28 rows per 10 cm, "
            "want 50 cm wide and 60 cm long.")
    stitches_gauge = Decimal(match.group(1).replace(",", ""))
    rows_gauge = Decimal(match.group(2).replace(",", "")) \
        if match.group(2) else None
    basis_cm = _length_cm(match.group(3), match.group(4))
    want_wide = _length_cm(match.group(5), match.group(6))
    want_long = _length_cm(match.group(7), match.group(8)) \
        if match.group(7) else None
    if stitches_gauge <= 0 or stitches_gauge > 1000 or \
            (rows_gauge is not None and not 0 < rows_gauge <= 1000):
        raise EverydayError("Gauge counts must be above zero.")
    if (rows_gauge is None) != (want_long is None):
        raise EverydayError(
            "Give both the rows gauge and the length you want, "
            "or neither — like: 20 stitches and 28 rows per "
            "10 cm, want 50 cm wide and 60 cm long.")

    def count(gauge, want):
        exact = gauge * want / basis_cm
        whole = int(exact.quantize(Decimal("1"),
                                   rounding=ROUND_HALF_UP))
        if whole < 1 or whole > 1000000:
            raise EverydayError("That count is out of range — "
                                "check the gauge and size.")
        shown = _plain_number(exact)
        return whole, (f"{whole} ({shown} before rounding)"
                       if Decimal(shown.replace(",", "")) != whole
                       else f"{whole}")

    stitches, stitches_shown = count(stitches_gauge, want_wide)
    result = {"ok": True, "action": "knitting",
              "stitches": stitches,
              "output": f"Cast on about {stitches_shown} stitches "
                        f"for {_plain_number(want_wide)} cm wide.",
              "note": "From your gauge swatch as entered. "
                      "Pattern repeats and edge stitches are "
                      "not included — adjust to the nearest "
                      "whole repeat your pattern needs, and "
                      "wash/block the swatch the way the "
                      "finished piece will be treated."}
    if rows_gauge is not None and want_long is not None:
        rows, rows_shown = count(rows_gauge, want_long)
        result["rows"] = rows
        result["output"] += (
            f" Work about {rows_shown} rows for "
            f"{_plain_number(want_long)} cm long.")
    return result


def _garden(text: str) -> dict:
    """Garden bed plant count and soil volume (P29).

    "bed 10 ft x 4 ft, spacing 12 inch, soil depth 6 inch".
    Square grid, first plants half a spacing from the edge
    (count = whole spacings that fit). Soil is exact volume;
    it settles, so the note says buy a little more.
    """
    from decimal import ROUND_FLOOR, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"bed\s+{num}\s*{_LENGTH_UNIT}\s*x\s*"
        rf"{num}\s*{_LENGTH_UNIT}\s*,\s*spacing\s+"
        rf"{num}\s*{_LENGTH_UNIT}"
        rf"(?:\s*,\s*soil\s+depth\s+{num}\s*{_LENGTH_UNIT})?",
        raw)
    if not match:
        raise EverydayError(
            "Write it like: bed 10 ft x 4 ft, spacing 12 inch, "
            "soil depth 6 inch.")
    length = _length_cm(match.group(1), match.group(2))
    width = _length_cm(match.group(3), match.group(4))
    spacing = _length_cm(match.group(5), match.group(6))
    along = int((length / spacing).to_integral_value(
        rounding=ROUND_FLOOR))
    across = int((width / spacing).to_integral_value(
        rounding=ROUND_FLOOR))
    if along < 1 or across < 1:
        raise EverydayError(
            "That spacing is bigger than the bed — no whole "
            "spacing fits. Check the sizes.")
    if along * across > 1000000:
        raise EverydayError("That is over a million plants — "
                            "check the spacing.")
    result = {"ok": True, "action": "garden", "along": along,
              "across": across, "plants": along * across,
              "output": f"{along} along x {across} across = "
                        f"{along * across} plants in a square "
                        "grid.",
              "note": "Square grid with the first plants half "
                      "a spacing from the edge. Paths, bed "
                      "edges and how wide each plant spreads "
                      "are yours to allow for."}
    if match.group(7):
        depth = _length_cm(match.group(7), match.group(8))
        litres = length * width * depth / 1000
        cubic_feet = litres / Decimal("28.316846592")
        result["soil_litres"] = float(_paise(litres))
        result["output"] += (
            f" Soil {_plain_number(depth)} cm deep is "
            f"{_plain_number(litres)} litres "
            f"({_plain_number(cubic_feet)} cubic feet).")
        result["note"] += (" Soil settles after watering, so "
                           "buy a little more than this.")
    return result


def _tempo(text: str) -> dict:
    """Music tempo: bpm <-> bars, beats and delay times (P29).

    "120 bpm, 32 bars, 4 beats per bar", "120 bpm", or
    "420 beats in 3 minutes 30 seconds". Exact Fraction maths;
    a steady tempo is assumed and named.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"

    def bpm_of(value: str):
        bpm = Fraction(value.replace(",", ""))
        if bpm < 10 or bpm > 400:
            raise EverydayError("Tempo must be 10 to 400 bpm.")
        return bpm

    def shown(value) -> str:
        return _plain_number(value.numerator / value.denominator) \
            if isinstance(value, Fraction) else _plain_number(value)

    def span(seconds) -> str:
        total = Fraction(seconds)
        if total.denominator == 1:
            return _span_shown(int(total))
        return f"{shown(total)} seconds"

    bars = re.fullmatch(
        rf"{num}\s*bpm\s*,\s*(\d+)\s+bars?\s*,\s*"
        rf"(\d+)\s+beats?\s+per\s+bar", raw)
    plain = re.fullmatch(rf"{num}\s*bpm", raw)
    if bars or plain:
        bpm = bpm_of((bars or plain).group(1))
        beat_ms = Fraction(60000, 1) / bpm
        result = {"ok": True, "action": "tempo",
                  "bpm": float(_paise(bpm.numerator
                                      / bpm.denominator)),
                  "beat_ms": float(_paise(beat_ms.numerator
                                          / beat_ms.denominator)),
                  "output": f"At {shown(bpm)} bpm one beat is "
                            f"{shown(beat_ms)} ms (eighth note "
                            f"{shown(beat_ms / 2)} ms, sixteenth "
                            f"{shown(beat_ms / 4)} ms).",
                  "note": "Steady tempo assumed; a live player "
                          "will drift a little either way."}
        if bars:
            bar_count, per_bar = int(bars.group(2)), int(bars.group(3))
            if not 1 <= bar_count <= 100000 or not 1 <= per_bar <= 32:
                raise EverydayError(
                    "Bars 1 to 100,000, beats per bar 1 to 32.")
            beats = bar_count * per_bar
            seconds = Fraction(beats * 60, 1) / bpm
            result["beats"] = beats
            result["seconds"] = float(_paise(
                seconds.numerator / seconds.denominator))
            result["output"] += (
                f" {bar_count} bars of {per_bar} beats is "
                f"{beats} beats — {span(seconds)}.")
        return result
    back = re.fullmatch(
        rf"{num}\s+beats?\s+in\s+(?:{num}\s+minutes?\s*)?"
        rf"(?:{num}\s+seconds?)?", raw)
    if back and (back.group(2) or back.group(3)):
        beats = Fraction(back.group(1).replace(",", ""))
        seconds = Fraction(0)
        if back.group(2):
            seconds += Fraction(back.group(2).replace(",", "")) * 60
        if back.group(3):
            seconds += Fraction(back.group(3).replace(",", ""))
        if beats <= 0 or seconds <= 0:
            raise EverydayError("Beats and time must be above zero.")
        bpm = beats * 60 / seconds
        if bpm < 10 or bpm > 400:
            raise EverydayError(
                "That works out outside 10 to 400 bpm — check "
                "the beats and time.")
        return {"ok": True, "action": "tempo",
                "bpm": float(_paise(bpm.numerator / bpm.denominator)),
                "output": f"{shown(beats)} beats in {span(seconds)} "
                          f"is {shown(bpm)} bpm.",
                "note": "Average tempo over the whole time; "
                        "steady tempo assumed."}
    raise EverydayError(
        "Write it like: 120 bpm, 32 bars, 4 beats per bar — "
        "or 420 beats in 3 minutes 30 seconds.")


def _tank(text: str) -> dict:  # noqa: PLR0915 — tank shapes
    """Water-tank litres and fill time (P29).

    "tank 4 ft x 3 ft x 3 ft", "round tank diameter 4 ft,
    height 3 ft", optional ", fills at 20 litres per minute".
    Exact cm maths (round tank uses pi, marked "about").
    Enter inside measurements — walls, lid and outlet space
    make the usable amount less, and the note says so.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    fill = rf"(?:\s*,\s*fills\s+at\s+{num}\s+litres?\s+per\s+minute)?"
    box = re.fullmatch(
        rf"tank\s+{num}\s*{_LENGTH_UNIT}\s*x\s*"
        rf"{num}\s*{_LENGTH_UNIT}\s*x\s*"
        rf"{num}\s*{_LENGTH_UNIT}{fill}", raw)
    round_tank = re.fullmatch(
        rf"round\s+tank\s+diameter\s+{num}\s*{_LENGTH_UNIT}"
        rf"\s*,\s*height\s+{num}\s*{_LENGTH_UNIT}{fill}", raw)
    if not box and not round_tank:
        raise EverydayError(
            "Write it like: tank 4 ft x 3 ft x 3 ft — or round "
            "tank diameter 4 ft, height 3 ft. Add ', fills at "
            "20 litres per minute' for fill time.")
    about = ""
    if box:
        litres = (_length_cm(box.group(1), box.group(2))
                  * _length_cm(box.group(3), box.group(4))
                  * _length_cm(box.group(5), box.group(6)) / 1000)
        rate = box.group(7)
    else:
        diameter = _length_cm(round_tank.group(1),
                              round_tank.group(2))
        height = _length_cm(round_tank.group(3),
                            round_tank.group(4))
        litres = (Decimal("3.141592653589793238462643383279")
                  * (diameter / 2) ** 2 * height / 1000)
        rate = round_tank.group(5)
        about = "about "
    if litres > 10 ** 9:
        raise EverydayError("That tank is out of range — check "
                            "the sizes.")
    result = {"ok": True, "action": "tank",
              "litres": float(_paise(litres)),
              "output": f"That tank holds {about}"
                        f"{_plain_number(litres)} litres when "
                        "filled right to the top.",
              "note": "Worked out from the sizes you entered — "
                      "enter the inside measurements. Walls, "
                      "the lid and the outlet space mean the "
                      "usable water is a little less."}
    if rate:
        per_minute = Decimal(rate.replace(",", ""))
        if per_minute <= 0 or per_minute > 10 ** 6:
            raise EverydayError(
                "Fill rate must be above zero litres per minute.")
        minutes = litres / per_minute
        result["fill_minutes"] = float(_paise(minutes))
        result["output"] += (
            f" At {_plain_number(per_minute)} litres per "
            f"minute it fills from empty in "
            f"{_plain_number(minutes)} minutes.")
        result["note"] += (" Fill time assumes the rate stays "
                           "the same the whole way.")
    return result


# P30-CREATIVE-EVERYDAY: unit price, shop margin/break-even, cash
# change, inverter hours, download time, bricks, wallpaper. Exact
# Decimal/Fraction maths, paise-exact money, honest limits named.
_RUPEE = r"(?:₹|rs\.?|rupees?)\s*"


def _money_in(value: str):
    from decimal import Decimal  # noqa: PLC0415

    amount = Decimal(value.replace(",", ""))
    if amount <= 0 or amount > 10 ** 12:
        raise EverydayError("Enter an amount above zero.")
    return amount


def _unit_price(text: str) -> dict:
    """Pack price per kg/litre/piece, and which pack is cheaper.

    "₹99 for 400 g vs ₹230 for 1 kg", "₹60 for 500 ml", pieces.
    Exact Decimal; packs of different kinds are refused, and the
    note says price says nothing about quality.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    pack = rf"{_RUPEE}{num}\s+for\s+{num}\s*(kg|g|grams?|litres?|l|ml|pieces?|pcs?)"
    match = re.fullmatch(rf"{pack}(?:\s+vs\s+{pack})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: ₹99 for 400 g vs ₹230 for 1 kg — "
            "or one pack, like ₹60 for 500 ml.")
    kinds = {"kg": ("weight", Decimal(1)), "g": ("weight", Decimal("0.001")),
             "gram": ("weight", Decimal("0.001")),
             "grams": ("weight", Decimal("0.001")),
             "litre": ("liquid", Decimal(1)),
             "litres": ("liquid", Decimal(1)),
             "l": ("liquid", Decimal(1)),
             "ml": ("liquid", Decimal("0.001")),
             "piece": ("pieces", Decimal(1)),
             "pieces": ("pieces", Decimal(1)),
             "pcs": ("pieces", Decimal(1)),
             "pc": ("pieces", Decimal(1))}
    packs = []
    for start in (1, 4):
        if match.group(start) is None:
            continue
        price = _money_in(match.group(start))
        qty = Decimal(match.group(start + 1).replace(",", ""))
        kind, factor = kinds[match.group(start + 2)]
        if qty <= 0:
            raise EverydayError("Pack size must be above zero.")
        packs.append((kind, price / (qty * factor)))
    if len(packs) == 2 and packs[0][0] != packs[1][0]:
        raise EverydayError(
            "Those packs measure different things (weight, "
            "liquid or pieces) — compare like with like.")
    kind = packs[0][0]
    per = [p[1] for p in packs]
    unit_name = {"weight": "kg", "liquid": "litre",
                 "pieces": "piece"}[kind]
    key = {"weight": "per_kg", "liquid": "per_litre",
           "pieces": "per_piece"}[kind]
    result = {"ok": True, "action": "unit_price",
              key: [float(_paise(p)) for p in per],
              "note": "Price per amount only — it says nothing "
                      "about quality, freshness or how much of "
                      "the pack you will actually use."}
    if kind == "weight":
        result["per_100g"] = float(_paise(per[0] / 10))
    shown = [f"₹{_plain_number(p)} a {unit_name}" for p in per]
    if len(per) == 1:
        extra = (f" (₹{_plain_number(per[0] / 10)} per 100 g)"
                 if kind == "weight" else "")
        result["output"] = f"That pack works out at {shown[0]}{extra}."
        return result
    if per[0] == per[1]:
        result["cheaper"] = 0
        result["saving_percent"] = 0
        result["output"] = (f"Both packs cost the same per "
                            f"{unit_name}: {shown[0]}.")
        return result
    cheaper = 1 if per[0] < per[1] else 2
    dearer = max(per)
    saving = (dearer - min(per)) / dearer * 100
    result["cheaper"] = cheaper
    result["saving_percent"] = float(_paise(saving))
    result["output"] = (
        f"First pack {shown[0]}, second pack {shown[1]}. "
        f"The {'first' if cheaper == 1 else 'second'} pack is "
        f"cheaper per {unit_name} by {_plain_number(saving)}%.")
    return result


def _shop(text: str) -> dict:
    """Shop margin/markup and break-even units (P30).

    "cost ₹80, sell ₹100", "cost ₹80, want 20% margin",
    "fixed ₹10,000 a month, price ₹100, cost ₹80 each".
    Margin is profit as a share of the selling price; markup is
    profit as a share of cost — the note keeps them apart, the
    classic shopkeeper mix-up. Paise-exact.
    """
    from decimal import ROUND_CEILING, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    note = ("Margin is profit as a share of the selling price; "
            "markup is profit as a share of cost. Tax, delivery "
            "and card fees are not included.")
    even = re.fullmatch(
        rf"fixed\s+{_RUPEE}{num}(?:\s+a\s+month)?\s*,\s*price\s+"
        rf"{_RUPEE}{num}\s*,\s*cost\s+{_RUPEE}{num}\s+each", raw)
    if even:
        fixed, price, cost = (_money_in(even.group(i))
                              for i in (1, 2, 3))
        if price <= cost:
            raise EverydayError(
                "The price must be above the cost of each item, "
                "or no number of sales covers the fixed cost.")
        units = int((fixed / (price - cost)).to_integral_value(
            rounding=ROUND_CEILING))
        return {"ok": True, "action": "shop",
                "break_even_units": units,
                "output": f"Each sale keeps "
                          f"₹{_plain_number(price - cost)}. "
                          f"You cover ₹{_plain_number(fixed)} of "
                          f"fixed cost after {units:,} sale(s).",
                "note": "Fixed cost is what you pay even with no "
                        "sales (rent, salary, electricity). "
                        "Break-even is covering costs, not yet "
                        "making a profit."}
    want = re.fullmatch(
        rf"cost\s+{_RUPEE}{num}\s*,\s*want\s+{num}%?\s*"
        rf"(margin|markup)", raw)
    if want:
        cost = _money_in(want.group(1))
        percent = Decimal(want.group(2).replace(",", ""))
        if percent < 0 or percent > 1000:
            raise EverydayError("Enter a percent from 0 to 1000.")
        if want.group(3) == "margin":
            if percent >= 100:
                raise EverydayError(
                    "A margin of 100% or more is impossible — "
                    "margin is a share of the selling price. "
                    "Did you mean markup?")
            sell = cost / (1 - percent / 100)
        else:
            sell = cost * (1 + percent / 100)
        sell = _paise(sell)
        return {"ok": True, "action": "shop",
                "sell_price": float(sell),
                "output": f"Sell at ₹{_plain_number(sell)} for a "
                          f"{_plain_number(percent)}% "
                          f"{want.group(3)} on "
                          f"₹{_plain_number(cost)} cost "
                          f"(profit ₹{_plain_number(sell - cost)}).",
                "note": note}
    plain = re.fullmatch(
        rf"cost\s+{_RUPEE}{num}\s*,\s*sell\s+{_RUPEE}{num}", raw)
    if plain:
        cost, sell = _money_in(plain.group(1)), _money_in(plain.group(2))
        profit = sell - cost
        margin = profit / sell * 100
        markup = profit / cost * 100
        word = "Profit" if profit >= 0 else "Loss"
        return {"ok": True, "action": "shop",
                "profit": float(_paise(profit)),
                "margin_percent": float(_paise(margin)),
                "markup_percent": float(_paise(markup)),
                "output": f"{word} ₹{_plain_number(abs(profit))} "
                          f"on each sale — margin "
                          f"{_plain_number(margin)}%, markup "
                          f"{_plain_number(markup)}%.",
                "note": note}
    raise EverydayError(
        "Write it like: cost ₹80, sell ₹100 — or cost ₹80, "
        "want 20% margin — or fixed ₹10,000 a month, price "
        "₹100, cost ₹80 each.")


def _cash(text: str) -> dict:
    """Change broken into Indian notes and coins (P30).

    "bill ₹763, paid ₹2,000" or "break ₹1,237.50 into notes".
    Paise-exact greedy breakdown over ₹500/200/100/50/20/10/5/2/1
    and a 50-paise coin; the withdrawn ₹2,000 note is never used,
    and an amount needing smaller coins is refused plainly.
    """
    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    bill = re.fullmatch(
        rf"bill\s+{_RUPEE}{num}\s*,\s*paid\s+{_RUPEE}{num}", raw)
    broke = re.fullmatch(
        rf"break\s+{_RUPEE}{num}\s+into\s+notes", raw)
    if bill:
        due, paid = _money_in(bill.group(1)), _money_in(bill.group(2))
        if paid < due:
            raise EverydayError(
                f"Paid ₹{_plain_number(paid)} is less than the "
                f"bill ₹{_plain_number(due)} — "
                f"₹{_plain_number(due - paid)} still to pay.")
        change = paid - due
    elif broke:
        change = _money_in(broke.group(1))
    else:
        raise EverydayError(
            "Write it like: bill ₹763, paid ₹2,000 — or break "
            "₹1,237 into notes.")
    paise = int((change * 100).to_integral_value())
    if change * 100 != paise:
        raise EverydayError("Enter an amount exact to the paise.")
    notes = {}
    for value in (50000, 20000, 10000, 5000, 2000, 1000, 500,
                  200, 100, 50):
        count, paise = divmod(paise, value)
        if count:
            key = str(value // 100) if value >= 100 else "0.50"
            notes[key] = count
    if paise:
        raise EverydayError(
            "That amount needs coins smaller than 50 paise, "
            "which are not in use — round it to the nearest "
            "50 paise.")
    if change == 0:
        shown = "No change — paid exactly."
    else:
        parts = []
        for key, count in notes.items():
            label = "50 paise coin" if key == "0.50" else f"₹{key}"
            parts.append(f"{count} x {label}")
        shown = (f"Change ₹{_plain_number(change)}: "
                 + ", ".join(parts) + ".")
    return {"ok": True, "action": "cash",
            "change": float(_paise(change)), "notes": notes,
            "output": shown,
            "note": "Fewest notes and coins, using ₹500 down to "
                    "₹1 and a 50 paise coin. The withdrawn "
                    "₹2,000 note is not used, and whether the "
                    "shop has these notes is not checked."}


def _inverter(text: str) -> dict:
    """Inverter battery backup hours (P30).

    "battery 150 Ah, 12 V, load 200 W", optional "2 batteries",
    optional ", efficiency 80%". Watt-hours are exact; without
    an efficiency the answer is the before-losses figure and the
    note says real backup is less.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"(?:(\d+)\s+batteries\s+|battery\s+){num}\s*ah\s*,\s*"
        rf"{num}\s*v\s*,\s*load\s+{num}\s*w"
        rf"(?:\s*,\s*efficiency\s+{num}%)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: battery 150 Ah, 12 V, load 200 W — "
            "add ', efficiency 80%' if you know it.")
    count = int(match.group(1) or 1)
    if not 1 <= count <= 100:
        raise EverydayError("Enter 1 to 100 batteries.")
    ah = Decimal(match.group(2).replace(",", ""))
    volts = Decimal(match.group(3).replace(",", ""))
    load = Decimal(match.group(4).replace(",", ""))
    if ah <= 0 or volts <= 0 or load <= 0:
        raise EverydayError(
            "Battery Ah, volts and load must be above zero.")
    if ah > 100000 or volts > 1000 or load > 1000000:
        raise EverydayError("Those numbers look too large — "
                            "check the battery label.")
    watt_hours = count * ah * volts
    hours = watt_hours / load
    shown_eff = ""
    if match.group(5):
        efficiency = Decimal(match.group(5).replace(",", ""))
        if efficiency <= 0 or efficiency > 100:
            raise EverydayError(
                "Efficiency must be between 1% and 100%.")
        hours = hours * efficiency / 100
        shown_eff = f" at {_plain_number(efficiency)}% efficiency"
    return {"ok": True, "action": "inverter",
            "watt_hours": float(_paise(watt_hours)),
            "hours": float(_paise(hours)),
            "output": f"{count} x {_plain_number(ah)} Ah at "
                      f"{_plain_number(volts)} V stores "
                      f"{_plain_number(watt_hours)} watt-hours. "
                      f"At a {_plain_number(load)} W load that "
                      f"is {_plain_number(hours)} hours"
                      f"{shown_eff}.",
            "note": "Real backup is less: inverter losses, an "
                    "old battery, and not draining the battery "
                    "fully all cut it. A fridge or motor also "
                    "draws extra when it starts."}


def _download(text: str) -> dict:
    """Download time from size and speed, and back (P30).

    "2 GB at 50 Mbps", "500 MB at 10 Mbps", "50 Mbps for
    10 minutes". Decimal data units (1 GB = 1000 MB, as the
    units tool states); MBps is refused with the 8x warning,
    the classic speed-test mix-up.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    note = ("At the full speed you entered the whole time — "
            "real speed varies, and apps add a little overhead, "
            "so expect somewhat longer.")
    if re.search(r"\d\s*(?:MBps|MB/s)", text or ""):
        raise EverydayError(
            "That speed is in MBps (megabytes a second), 8 "
            "times faster than Mbps. Speed tests show Mbps — "
            "enter that number, like 50 Mbps.")
    sizes = {"kb": Decimal(1000), "mb": Decimal(1000) ** 2,
             "gb": Decimal(1000) ** 3, "tb": Decimal(1000) ** 4}
    speeds = {"kbps": Decimal(1000), "mbps": Decimal(1000) ** 2,
              "gbps": Decimal(1000) ** 3}
    match = re.fullmatch(
        rf"{num}\s*(kb|mb|gb|tb)\s+at\s+{num}\s*(kbps|mbps|gbps)",
        raw)
    if match:
        size = Decimal(match.group(1).replace(",", ""))
        speed = Decimal(match.group(3).replace(",", ""))
        if size <= 0 or speed <= 0:
            raise EverydayError("Size and speed must be above zero.")
        seconds = (size * sizes[match.group(2)] * 8
                   / (speed * speeds[match.group(4)]))
        if seconds > 10 ** 9:
            raise EverydayError("That download is out of range.")
        whole = int(seconds.to_integral_value())
        span = (_span_shown(whole)
                if seconds == whole
                else f"about {_plain_number(seconds)} seconds")
        return {"ok": True, "action": "download",
                "seconds": float(_paise(seconds)),
                "output": f"{_plain_number(size)} "
                          f"{match.group(2).upper()} at "
                          f"{_plain_number(speed)} "
                          f"{match.group(4)[:-3].upper()}bps "
                          f"takes {span}.",
                "note": note + " Speeds are in bits (Mbps); "
                        "file sizes are in bytes (MB) — 8 bits "
                        "make a byte, already counted here."}
    back = re.fullmatch(
        rf"{num}\s*(kbps|mbps|gbps)\s+for\s+{num}\s*"
        rf"(seconds?|minutes?|hours?)", raw)
    if back:
        speed = Decimal(back.group(1).replace(",", ""))
        span_n = Decimal(back.group(3).replace(",", ""))
        if speed <= 0 or span_n <= 0:
            raise EverydayError("Speed and time must be above zero.")
        factor = {"second": 1, "seconds": 1, "minute": 60,
                  "minutes": 60, "hour": 3600, "hours": 3600}
        seconds = span_n * factor[back.group(4)]
        gigabytes = (speed * speeds[back.group(2)] * seconds
                     / 8 / sizes["gb"])
        return {"ok": True, "action": "download",
                "gigabytes": float(_paise(gigabytes)),
                "output": f"At {_plain_number(speed)} "
                          f"{back.group(2)[:-3].upper()}bps for "
                          f"{_plain_number(span_n)} "
                          f"{back.group(4)} you can download "
                          f"about {_plain_number(gigabytes)} GB.",
                "note": note}
    raise EverydayError(
        "Write it like: 2 GB at 50 Mbps — or 50 Mbps for "
        "10 minutes. Speed is Mbps (bits), size is GB (bytes).")


def _bricks(text: str) -> dict:
    """Bricks for a wall, with mortar joints (P30).

    "wall 10 ft long, 9 ft high, brick 9 x 4.5 x 3 inch,
    mortar 10 mm", optional ", 5% extra", ", 2 layers".
    Face-module area maths (brick length/height plus one joint
    each), rounded up; doors, windows and corners excluded.
    """
    from decimal import ROUND_CEILING, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"wall\s+{num}\s*{_LENGTH_UNIT}\s+long\s*,\s*"
        rf"{num}\s*{_LENGTH_UNIT}\s+high\s*,\s*brick\s+"
        rf"{num}\s*x\s*{num}\s*x\s*{num}\s*(mm|{_LENGTH_UNIT[1:-1]})\s*,\s*"
        rf"mortar\s+{num}\s*(mm|cm)"
        rf"(?:\s*,\s*{num}% extra)?"
        rf"(?:\s*,\s*(\d+)\s+layers?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: wall 10 ft long, 9 ft high, brick "
            "9 x 4.5 x 3 inch, mortar 10 mm.")
    wall_long = _length_cm(match.group(1), match.group(2))
    wall_high = _length_cm(match.group(3), match.group(4))
    def brick_cm(value: str):
        if match.group(8) == "mm":
            cm = Decimal(value.replace(",", "")) / 10
            if cm <= 0 or cm > 100:
                raise EverydayError("Enter a brick size above zero.")
            return cm
        return _length_cm(value, match.group(8))

    brick_long = brick_cm(match.group(5))
    brick_high = brick_cm(match.group(7))
    joint = Decimal(match.group(9).replace(",", ""))
    joint_cm = joint / 10 if match.group(10) == "mm" else joint
    if joint_cm < 0 or joint_cm > 5:
        raise EverydayError(
            "Mortar joint is usually 8 to 12 mm. Enter 0 to "
            "50 mm.")
    layers = int(match.group(12) or 1)
    if not 1 <= layers <= 10:
        raise EverydayError("Enter 1 to 10 layers.")
    exact = (wall_long * wall_high
             / ((brick_long + joint_cm) * (brick_high + joint_cm))
             * layers)
    bricks = int(exact.to_integral_value(rounding=ROUND_CEILING))
    extra_shown = ""
    if match.group(11):
        extra = Decimal(match.group(11).replace(",", ""))
        if extra < 0 or extra > 100:
            raise EverydayError("Extra must be 0% to 100%.")
        bricks = int((Decimal(bricks) * (1 + extra / 100))
                     .to_integral_value(rounding=ROUND_CEILING))
        extra_shown = f" including {_plain_number(extra)}% extra"
    if bricks > 10 ** 7:
        raise EverydayError("That wall is out of range — "
                            "check the sizes.")
    return {"ok": True, "action": "bricks", "bricks": bricks,
            "output": f"About {bricks:,} bricks for that wall "
                      f"({layers} layer(s)){extra_shown}.",
            "note": "Counted by wall area with the mortar joint "
                    "you entered. Doors, windows, corners, "
                    "plaster and broken bricks are not taken "
                    "off — add extra for breakage, and check "
                    "with your mason before ordering."}


def _wallpaper(text: str) -> dict:
    """Wallpaper strips and rolls, pattern repeat honoured (P30).

    "wall 12 ft wide, 9 ft high, roll 53 cm wide, 10 m long",
    optional ", pattern repeat 64 cm" (strip length rounded up
    to whole repeats). Doors/windows excluded in the note.
    """
    from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"wall\s+{num}\s*{_LENGTH_UNIT}\s+wide\s*,\s*"
        rf"{num}\s*{_LENGTH_UNIT}\s+high\s*,\s*roll\s+"
        rf"{num}\s*{_LENGTH_UNIT}\s+wide\s*,\s*"
        rf"{num}\s*{_LENGTH_UNIT}\s+long"
        rf"(?:\s*,\s*pattern\s+repeat\s+{num}\s*{_LENGTH_UNIT})?",
        raw)
    if not match:
        raise EverydayError(
            "Write it like: wall 12 ft wide, 9 ft high, roll "
            "53 cm wide, 10 m long.")
    wall_wide = _length_cm(match.group(1), match.group(2))
    wall_high = _length_cm(match.group(3), match.group(4))
    roll_wide = _length_cm(match.group(5), match.group(6))
    roll_long = _length_cm(match.group(7), match.group(8))
    strip = wall_high
    repeat_shown = ""
    if match.group(9):
        repeat = _length_cm(match.group(9), match.group(10))
        strip = (wall_high / repeat).to_integral_value(
            rounding=ROUND_CEILING) * repeat
        repeat_shown = (f" Each strip is cut at "
                        f"{_plain_number(strip / 100)} m so the "
                        f"pattern repeat lines up.")
    if strip > roll_long:
        raise EverydayError(
            "One strip is longer than the whole roll — check "
            "the wall height and roll length.")
    strips = int((wall_wide / roll_wide).to_integral_value(
        rounding=ROUND_CEILING))
    per_roll = int((roll_long / strip).to_integral_value(
        rounding=ROUND_FLOOR))
    rolls = int((Decimal(strips) / per_roll).to_integral_value(
        rounding=ROUND_CEILING))
    if rolls > 10000:
        raise EverydayError("That is out of range — check the sizes.")
    return {"ok": True, "action": "wallpaper",
            "strips": strips, "strips_per_roll": per_roll,
            "rolls": rolls, "strip_metres": float(_paise(strip / 100)),
            "output": f"You need {strips} strip(s) across the "
                      f"wall, {per_roll} strip(s) from each "
                      f"roll — {rolls} roll(s) in total."
                      f"{repeat_shown}",
            "note": "Doors and windows are not taken off, and "
                    "trimming top and bottom is not added. "
                    "Buy rolls from the same batch so the "
                    "shade matches."}


def _concrete(text: str) -> dict:
    """Concrete mix materials from slab size and mix ratio (P31).

    "concrete 10 ft x 9 ft x 4 inch, mix 1:2:3" (cement:sand:
    stone). Wet volume exact from entered sizes; dry volume uses
    the standard 1.54 bulking factor and a 50 kg bag as 0.035 m3,
    both stated in the note. The ratio is the user's — Sangam
    does not choose a grade or promise strength.
    """
    from decimal import ROUND_CEILING, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    part = r"(\d+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"concrete\s+{num}\s*{_LENGTH_UNIT}\s*x\s*"
        rf"{num}\s*{_LENGTH_UNIT}\s*x\s*"
        rf"{num}\s*{_LENGTH_UNIT}\s*,\s*mix\s+"
        rf"{part}\s*:\s*{part}\s*:\s*{part}", raw)
    if not match:
        raise EverydayError(
            "Write it like: concrete 10 ft x 9 ft x 4 inch, "
            "mix 1:2:3 — length, width, thickness, then the "
            "cement:sand:stone mix your mason or engineer gave.")
    sides = [_length_cm(match.group(i), match.group(i + 1))
             for i in (1, 3, 5)]
    cement, sand, stone = (Decimal(match.group(i))
                           for i in (7, 8, 9))
    if cement != 1 or sand <= 0 or stone <= 0 \
            or sand > 20 or stone > 20:
        raise EverydayError(
            "Mix is written starting with 1 part cement, like "
            "1:2:3 (cement:sand:stone). Sangam will not choose "
            "the mix for you — use the ratio you were given.")
    wet = sides[0] * sides[1] * sides[2] / Decimal(1000000)
    if wet > 10000:
        raise EverydayError("That slab is out of range — "
                            "check the sizes.")
    dry = wet * Decimal("1.54")
    total_parts = cement + sand + stone
    cement_m3 = dry * cement / total_parts
    bags_exact = cement_m3 / Decimal("0.035")
    bags = int(bags_exact.to_integral_value(
        rounding=ROUND_CEILING))
    sand_m3 = dry * sand / total_parts
    stone_m3 = dry * stone / total_parts
    return {"ok": True, "action": "concrete",
            "wet_cubic_metres": float(_paise(wet)),
            "cement_bags": bags,
            "cement_bags_exact": float(_paise(bags_exact)),
            "sand_cubic_metres": float(_paise(sand_m3)),
            "stone_cubic_metres": float(_paise(stone_m3)),
            "output": f"That slab is {_plain_number(wet)} cubic "
                      f"metres of wet concrete. For a "
                      f"1:{_plain_number(sand)}:"
                      f"{_plain_number(stone)} mix you need "
                      f"about {bags} bag(s) of cement "
                      f"({_plain_number(bags_exact)} before "
                      f"rounding up), {_plain_number(sand_m3)} "
                      f"cubic metres of sand and "
                      f"{_plain_number(stone_m3)} cubic metres "
                      f"of stone.",
            "note": "Dry material is taken as 1.54 times the wet "
                    "volume and one 50 kg cement bag as 0.035 "
                    "cubic metres — the usual site rule, stated "
                    "so you can check it. Water, steel, shuttering "
                    "and wastage are not included, and the mix "
                    "ratio is yours: this does not promise "
                    "strength. For a roof or load-bearing slab, "
                    "get an engineer's design first."}


def _solar(text: str) -> dict:
    """Solar panel daily yield from entered sun hours (P31).

    "solar 1 kW, 5 sun hours, efficiency 80%", optional
    ", load 200 W". Sun hours and efficiency are the user's —
    Sangam has no weather feed and will not invent either.
    Without efficiency the figure is named before-losses.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"solar\s+{num}\s*(kw|w)(?:\s+panel)?\s*,\s*"
        rf"{num}\s+sun\s+hours?"
        rf"(?:\s*,\s*efficiency\s+{num}%)?"
        rf"(?:\s*,\s*load\s+{num}\s*w)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: solar 1 kW, 5 sun hours, "
            "efficiency 80% — sun hours are the full-sun hours "
            "a day where you live; Sangam cannot guess them.")
    watts = Decimal(match.group(1).replace(",", ""))
    if match.group(2) == "kw":
        watts *= 1000
    sun_hours = Decimal(match.group(3).replace(",", ""))
    if watts <= 0 or watts > 1000000:
        raise EverydayError("Enter the panel size above zero, "
                            "like 550 W or 1 kW.")
    if sun_hours <= 0 or sun_hours > 24:
        raise EverydayError(
            "Sun hours must be above 0 and at most 24 — most "
            "places get 3 to 6 full-sun hours a day.")
    efficiency = Decimal(100)
    shown_eff = " before losses"
    if match.group(4):
        efficiency = Decimal(match.group(4).replace(",", ""))
        if efficiency <= 0 or efficiency > 100:
            raise EverydayError(
                "Efficiency must be between 1% and 100%.")
        shown_eff = f" at {_plain_number(efficiency)}% efficiency"
    units_day = watts * sun_hours * efficiency / 100 / 1000
    peak = watts * efficiency / 100
    result = {"ok": True, "action": "solar",
              "units_per_day": float(_paise(units_day)),
              "units_per_month": float(_paise(units_day * 30)),
              "peak_watts": float(_paise(peak)),
              "note": "Only as good as the sun hours and "
                      "efficiency you entered: weather, shade, "
                      "dust, panel angle and season change real "
                      "output, and inverter/battery losses, "
                      "subsidy and tariff are not included. "
                      "One unit is one kilowatt-hour."}
    output = (f"About {_plain_number(units_day)} unit(s) a day"
              f"{shown_eff} — roughly "
              f"{_plain_number(units_day * 30)} units in "
              f"30 days.")
    if match.group(5):
        load = Decimal(match.group(5).replace(",", ""))
        if load <= 0 or load > 1000000:
            raise EverydayError("Enter the load above zero, "
                                "in watts.")
        spare = peak - load
        result["spare_watts"] = float(_paise(spare))
        if spare >= 0:
            output += (f" At full sun the panel makes about "
                       f"{_plain_number(peak)} W, so a "
                       f"{_plain_number(load)} W load leaves "
                       f"{_plain_number(spare)} W spare.")
        else:
            output += (f" At full sun the panel makes about "
                       f"{_plain_number(peak)} W — not enough "
                       f"alone for a {_plain_number(load)} W "
                       f"load ({_plain_number(-spare)} W short).")
    result["output"] = output
    return result


def _appliance(text: str) -> dict:
    """One appliance's units and running cost (P31).

    "appliance 75 W, 10 hours a day, 30 days, ₹7.50 per unit".
    The per-unit price is the user's own bill price; without it
    only units are given and no price is invented.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"appliance\s+{num}\s*w\s*,\s*{num}\s+hours?\s+a\s+day"
        rf"\s*,\s*{num}\s+days?"
        rf"(?:\s*,\s*{_RUPEE}{num}\s+per\s+unit)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: appliance 75 W, 10 hours a day, "
            "30 days, ₹7.50 per unit — watts from the label, "
            "price from your own bill.")
    watts = Decimal(match.group(1).replace(",", ""))
    hours = Decimal(match.group(2).replace(",", ""))
    days = Decimal(match.group(3).replace(",", ""))
    if watts <= 0 or watts > 100000:
        raise EverydayError("Enter the watts above zero, "
                            "from the appliance label.")
    if hours <= 0 or hours > 24:
        raise EverydayError("Hours a day must be above 0 "
                            "and at most 24.")
    if days != int(days) or not 1 <= days <= 3660:
        raise EverydayError("Enter whole days, 1 to 3660.")
    units = watts * hours * days / 1000
    result = {"ok": True, "action": "appliance",
              "units": float(_paise(units)), "cost": None}
    output = (f"That uses {_plain_number(units)} unit(s) in "
              f"{_plain_number(days)} day(s).")
    if match.group(4):
        price = _money_in(match.group(4))
        cost = _paise(units * price)
        result["cost"] = float(cost)
        output += (f" At ₹{_plain_number(price)} per unit "
                   f"that is ₹{_plain_number(cost)}.")
        result["note"] = (
            "At the flat per-unit price you entered — slab "
            "rates, fixed charges and tax on your bill are not "
            "included. Label watts are usually the maximum; a "
            "fridge or AC cycles on and off, so real use is "
            "often less.")
    else:
        result["note"] = (
            "Units only — add your bill's price, like "
            "', ₹7.50 per unit', for the cost. Sangam has no "
            "tariff feed and will not invent a price. Label "
            "watts are usually the maximum; a fridge or AC "
            "cycles on and off, so real use is often less.")
    result["output"] = output
    return result


def _field(text: str) -> dict:
    """Seed/fertiliser amounts from the user's own rate (P31).

    "seed 10 kg per acre, field 2 acre", optional ", bag 45 kg";
    "urea 46% nitrogen, want 46 kg nitrogen". The rate and the
    wanted nutrient are the user's (packet/soil advice) —
    Sangam does the field arithmetic and never decides a dose.
    """
    from decimal import ROUND_CEILING, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    nutrient = re.fullmatch(
        rf"([a-z][a-z \-]*?)\s+{num}%\s+"
        rf"(nitrogen|phosphorus|potassium|potash)\s*,\s*"
        rf"want\s+{num}\s*kg\s+"
        rf"(nitrogen|phosphorus|potassium|potash)", raw)
    if nutrient:
        if nutrient.group(3) != nutrient.group(5):
            raise EverydayError(
                "The percent and the wanted amount must be "
                "the same nutrient.")
        percent = Decimal(nutrient.group(2).replace(",", ""))
        want = Decimal(nutrient.group(4).replace(",", ""))
        if percent <= 0 or percent > 100:
            raise EverydayError(
                "The nutrient percent on the bag must be "
                "above 0 and at most 100.")
        if want <= 0 or want > 1000000:
            raise EverydayError("Enter the wanted nutrient "
                                "above zero, in kg.")
        product = want / (percent / 100)
        name = nutrient.group(1).strip()
        return {"ok": True, "action": "field",
                "product_kg": float(_paise(product)),
                "output": f"At {_plain_number(percent)}% "
                          f"{nutrient.group(3)}, you need "
                          f"{_plain_number(product)} kg of "
                          f"{name} for {_plain_number(want)} kg "
                          f"of {nutrient.group(3)}.",
                "note": "Arithmetic from the bag percent and "
                        "the amount you entered only. How much "
                        "nutrient your field needs depends on a "
                        "soil test and local agriculture advice "
                        "— Sangam does not decide the dose."}
    match = re.fullmatch(
        rf"(seed|fertiliser|fertilizer)\s+{num}\s*kg\s+per\s+"
        rf"(acre|hectare)\s*,\s*field\s+{num}\s+"
        rf"(acre|hectare)(?:\s*,\s*bag\s+{num}\s*kg)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: seed 10 kg per acre, field 2 acre "
            "— the rate from your packet or agriculture "
            "advice; Sangam will not guess a dose. Or: urea "
            "46% nitrogen, want 46 kg nitrogen.")
    kind = match.group(1)
    rate = Decimal(match.group(2).replace(",", ""))
    rate_unit, field_unit = match.group(3), match.group(5)
    field = Decimal(match.group(4).replace(",", ""))
    if rate <= 0 or rate > 100000:
        raise EverydayError("Enter the rate above zero, "
                            "in kg per acre or hectare.")
    if field <= 0 or field > 1000000:
        raise EverydayError("Enter the field size above zero.")
    # Exact: 1 acre = 4046.8564224 m2, 1 hectare = 10000 m2.
    if rate_unit != field_unit:
        if field_unit == "hectare":
            field = field * Decimal(10000) \
                / Decimal("4046.8564224")
        else:
            field = field * Decimal("4046.8564224") \
                / Decimal(10000)
    total = rate * field
    result = {"ok": True, "action": "field",
              "total_kg": float(_paise(total)),
              "note": "From the rate you entered only — check "
                      "the packet and local agriculture advice "
                      "for your soil and crop; Sangam does not "
                      "decide the dose."}
    output = (f"You need {_plain_number(total)} kg of "
              f"{kind} for that field at "
              f"{_plain_number(rate)} kg per {rate_unit}.")
    if match.group(6):
        bag = Decimal(match.group(6).replace(",", ""))
        if bag <= 0 or bag > 1000:
            raise EverydayError("Enter the bag size above "
                                "zero, in kg.")
        bags = int((total / bag).to_integral_value(
            rounding=ROUND_CEILING))
        result["bags"] = bags
        output += (f" That is {bags} bag(s) of "
                   f"{_plain_number(bag)} kg, rounded up.")
    result["output"] = output
    return result


def _list_total(text: str) -> dict:
    """Shopping-list total, paise-exact line by line (P31).

    "rice 2 x ₹60, dal ₹120, oil 1.5 x ₹140". Each line is
    rounded to the paise and the total is the sum of the
    rounded lines, so the parts always add to the total.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    item = re.compile(
        r"([a-z][a-z \-]*?)\s+"
        r"(?:([\d,]+(?:\.\d+)?)\s*x\s*)?"
        r"(?:₹|rs\.?|rupees?)\s*([\d,]+(?:\.\d+)?)")
    lines = []
    pos = 0
    while pos < len(raw):
        if raw[pos] in ",; ":
            pos += 1
            continue
        match = item.match(raw, pos)
        if not match:
            raise EverydayError(
                "Write each item like: rice 2 x ₹60, dal ₹120 "
                "— name, how many x price, or just the price.")
        qty = Decimal((match.group(2) or "1").replace(",", ""))
        price = _money_in(match.group(3))
        if qty <= 0 or qty > 10000:
            raise EverydayError(
                "How many must be above zero for each item.")
        lines.append((match.group(1).strip(), qty, price,
                      _paise(qty * price)))
        if len(lines) > 200:
            raise EverydayError("That list is over 200 items.")
        pos = match.end()
    if not lines:
        raise EverydayError(
            "Write each item like: rice 2 x ₹60, dal ₹120.")
    total = sum((line[3] for line in lines), Decimal(0))
    shown = "; ".join(
        f"{name} ₹{_plain_number(line_total)}"
        for name, _qty, _price, line_total in lines)
    return {"ok": True, "action": "list_total",
            "items": len(lines), "total": float(total),
            "output": f"{len(lines)} item(s) add up to "
                      f"₹{_plain_number(total)}: {shown}.",
            "note": "Only the items and prices you entered — "
                    "tax, delivery and discounts are not added "
                    "unless you enter them as items."}


def _numbers(text: str) -> dict:
    """Plain summary of a list of numbers (P31).

    "4, 8, 15, 16, 23, 42" -> count, total, average, middle
    (median), smallest, largest, most common. Exact Decimal;
    words instead of numbers are refused plainly.
    """
    from collections import Counter  # noqa: PLC0415
    from decimal import Decimal, InvalidOperation  # noqa: PLC0415

    raw = (text or "").strip()
    if re.search(r"\d,\d{3}\b", raw):
        tokens = [t.strip(",") for t in re.split(r"[\s;]+", raw)
                  if t.strip(",")]
        tokens = [t.replace(",", "") for t in tokens]
    else:
        tokens = [t for t in re.split(r"[,\s;]+", raw) if t]
    if not tokens:
        raise EverydayError(
            "Type the numbers, like: 4, 8, 15, 16, 23, 42.")
    if len(tokens) > 10000:
        raise EverydayError("That is over 10,000 numbers.")
    values = []
    for token in tokens:
        try:
            value = Decimal(token)
        except InvalidOperation:
            raise EverydayError(
                f"'{token}' is not a number — type numbers "
                f"only, like: 4, 8, 15, 16.") from None
        # FIX22-BACKEND: Decimal("nan") parsed, then the abs()
        # comparison raised InvalidOperation as a 500.
        if not value.is_finite():
            raise EverydayError(
                f"'{token}' is not a number — type numbers "
                f"only, like: 4, 8, 15, 16.")
        if abs(value) > 10 ** 12:
            raise EverydayError("Those numbers look too large.")
        values.append(value)
    ordered = sorted(values)
    count = len(values)
    total = sum(values, Decimal(0))
    average = total / count
    middle = ordered[count // 2] if count % 2 else \
        (ordered[count // 2 - 1] + ordered[count // 2]) / 2
    counts = Counter(values)
    top = max(counts.values())
    most = sorted(v for v, c in counts.items() if c == top) \
        if top > 1 else []
    most_shown = (", ".join(_plain_number(v) for v in most)
                  if most else "none repeats")
    return {"ok": True, "action": "numbers", "count": count,
            "total": float(_paise(total)),
            "average": float(_paise(average)),
            "middle": float(_paise(middle)),
            "smallest": float(_paise(ordered[0])),
            "largest": float(_paise(ordered[-1])),
            "most_common": [float(_paise(v)) for v in most],
            "output": f"{count} number(s): total "
                      f"{_plain_number(total)}, average "
                      f"{_plain_number(average)}, middle "
                      f"{_plain_number(middle)}, smallest "
                      f"{_plain_number(ordered[0])}, largest "
                      f"{_plain_number(ordered[-1])}, most "
                      f"common {most_shown}.",
            "note": "Average can be pulled by one very big or "
                    "small number; the middle value (median) "
                    "is the one in the centre when sorted."}


def _music(text: str) -> dict:
    """Music scale and chord notes, spelled correctly (P31).

    "C major scale", "A minor scale", "G major chord". Notes
    follow letter order, so F# major ends on E# (same key as F,
    correct spelling). Natural minor; sargam names included.
    """
    raw = " ".join((text or "").strip().lower().split())
    match = re.fullmatch(
        r"([a-g])(#|b)?\s+(major|minor)\s+(scale|chord)", raw)
    if not match:
        raise EverydayError(
            "Write it like: C major scale, A minor scale, "
            "or G major chord.")
    root_letter = match.group(1).upper()
    accidental = {"#": 1, "b": -1}.get(match.group(2) or "", 0)
    kind, shape = match.group(3), match.group(4)
    natural = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7,
               "A": 9, "B": 11}
    letters = "ABCDEFG"
    start = letters.index(root_letter)
    root_pc = (natural[root_letter] + accidental) % 12
    if shape == "scale":
        intervals = (0, 2, 4, 5, 7, 9, 11) if kind == "major" \
            else (0, 2, 3, 5, 7, 8, 10)
        steps = range(7)
    else:
        intervals = (0, 4, 7) if kind == "major" else (0, 3, 7)
        steps = (0, 2, 4)
    notes = []
    for step, interval in zip(steps, intervals, strict=True):
        letter = letters[(start + step) % 7]
        diff = (root_pc + interval - natural[letter] + 6) % 12 - 6
        sign = {0: "", 1: "#", 2: "##", -1: "b",
                -2: "bb"}[diff]
        notes.append(letter + sign)
    root_name = root_letter + (match.group(2) or "")
    output = (f"{root_name} {kind} {shape}: "
              + " ".join(notes) + ".")
    if shape == "scale":
        sargam = ("Sa Re Ga Ma Pa Dha Ni" if kind == "major"
                  else "Sa Re komal Ga Ma Pa komal Dha komal Ni")
        output += f" In sargam from Sa: {sargam}."
    return {"ok": True, "action": "music", "notes": notes,
            "output": output,
            "note": "Note spelling follows letter order, so a "
                    "scale can end on a note like E# (the same "
                    "key as F, spelled for its place in the "
                    "scale). Minor here is natural minor."}



# P32-CREATIVE-EVERYDAY: rainwater, LPG, stairs, power bank,
# video size, typing speed, rent rise. Exact Decimal maths;
# every price/rate/efficiency is the user's own entered number.
def _rainwater(text: str) -> dict:
    """Roof rainwater litres from entered rainfall (P32).

    "rain 50 mm on roof 10 ft x 12 ft, collect 80%". Exact:
    1 mm of rain on 1 square metre is 1 litre. How much is
    really collected is the user's own percent — without it
    only the gross figure is given, nothing invented.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"rain\s+{num}\s*mm\s+on\s+roof\s+{num}\s*{_LENGTH_UNIT}"
        rf"\s*x\s*{num}\s*{_LENGTH_UNIT}"
        rf"(?:\s*,\s*collect\s+{num}%)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: rain 50 mm on roof 10 ft x 12 ft, "
            "collect 80% — rainfall and roof size are yours; "
            "Sangam has no weather feed.")
    rain_mm = Decimal(match.group(1).replace(",", ""))
    if rain_mm <= 0 or rain_mm > 2000:
        raise EverydayError(
            "Enter the rainfall above 0 mm, like 50 mm.")
    side_a = _length_cm(match.group(2), match.group(3)) / 100
    side_b = _length_cm(match.group(4), match.group(5)) / 100
    area = side_a * side_b
    litres = area * rain_mm
    result = {"ok": True, "action": "rainwater",
              "roof_square_metres": float(_paise(area)),
              "litres": float(_paise(litres)),
              "collected_litres": None}
    output = (f"That roof is {_plain_number(area)} square "
              f"metres, so {_plain_number(rain_mm)} mm of rain "
              f"puts about {_plain_number(litres)} litres on it "
              f"(1 mm on 1 square metre is 1 litre).")
    if match.group(6):
        collect = Decimal(match.group(6).replace(",", ""))
        if collect <= 0 or collect > 100:
            raise EverydayError(
                "Collect percent must be between 1% and 100%.")
        collected = litres * collect / 100
        result["collected_litres"] = float(_paise(collected))
        output += (f" Collecting {_plain_number(collect)}% "
                   f"gives about {_plain_number(collected)} "
                   f"litres in the tank.")
        result["note"] = (
            "At the collect percent you entered: splash, leaks, "
            "a dirty first flush and a full tank all take some. "
            "Filter and store it properly before any drinking "
            "use — this is volume arithmetic only.")
    else:
        result["note"] = (
            "That is all the rain on the roof, before losses. "
            "Add your own collect percent, like ', collect "
            "80%', for what reaches the tank — Sangam will not "
            "guess it. Filter before any drinking use.")
    result["output"] = output
    return result


def _lpg(text: str) -> dict:
    """LPG cylinder days and daily cost from entered use (P32).

    "lpg 14.2 kg, use 300 g a day, refill ₹950". The gas weight,
    daily use and refill price are the user's; without a price
    only days are given and no price is invented.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"lpg\s+{num}\s*kg\s*,\s*use\s+{num}\s*(kg|g)\s+a\s+day"
        rf"(?:\s*,\s*refill\s+{_RUPEE}{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: lpg 14.2 kg, use 300 g a day, "
            "refill ₹950 — gas weight from the cylinder, use "
            "from your own kitchen.")
    gas_g = Decimal(match.group(1).replace(",", "")) * 1000
    use_g = Decimal(match.group(2).replace(",", ""))
    if match.group(3) == "kg":
        use_g *= 1000
    if gas_g <= 0 or gas_g > 1000000:
        raise EverydayError(
            "Enter the gas weight above zero, like 14.2 kg "
            "(the gas only, not the cylinder's own weight).")
    if use_g <= 0 or use_g > 100000:
        raise EverydayError(
            "Enter how much gas you use a day, above zero, "
            "like 300 g a day.")
    days = gas_g / use_g
    result = {"ok": True, "action": "lpg",
              "days": float(_paise(days)),
              "cost_per_day": None, "cost_30_days": None}
    output = (f"At {_plain_number(use_g)} g a day that "
              f"cylinder lasts about {_plain_number(days)} "
              f"days.")
    if match.group(4):
        price = _money_in(match.group(4))
        per_day = _paise(price / days)
        month = _paise(price / days * 30)
        result["cost_per_day"] = float(per_day)
        result["cost_30_days"] = float(month)
        output += (f" A ₹{_plain_number(price)} refill is "
                   f"₹{_plain_number(per_day)} a day, about "
                   f"₹{_plain_number(month)} for 30 days.")
        result["note"] = (
            "From your entered use and refill price only: "
            "subsidy, delivery charges, burner efficiency and "
            "leaks are not included, and real use varies with "
            "what you cook. If you smell gas, close the "
            "regulator and call your distributor — do not "
            "light anything.")
    else:
        result["note"] = (
            "Days only — add your refill price, like "
            "', refill ₹950', for the daily cost. Sangam has "
            "no price feed and will not invent one. Real use "
            "varies with what you cook.")
    result["output"] = output
    return result


def _stairs(text: str) -> dict:
    """Stair steps, exact riser and run from entered sizes (P32).

    "stairs rise 3 m, step height 17 cm, tread 25 cm". Steps
    round up so every riser is equal; the top floor is the
    last step, so treads are one fewer than risers. This is
    arithmetic, not a building approval.
    """
    import math as _math  # noqa: PLC0415
    from decimal import ROUND_CEILING, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"stairs\s+rise\s+{num}\s*{_LENGTH_UNIT}\s*,\s*step\s+"
        rf"height\s+{num}\s*{_LENGTH_UNIT}"
        rf"(?:\s*,\s*tread\s+{num}\s*{_LENGTH_UNIT})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: stairs rise 3 m, step height "
            "17 cm, tread 25 cm — total floor-to-floor rise, "
            "the step height you want, and tread depth.")
    rise_cm = _length_cm(match.group(1), match.group(2))
    want_cm = _length_cm(match.group(3), match.group(4))
    if want_cm < 5 or want_cm > 30:
        raise EverydayError(
            "Step height looks out of range — enter between "
            "5 cm and 30 cm, like 17 cm, and check the size.")
    if rise_cm <= want_cm:
        raise EverydayError(
            "The total rise must be more than one step height "
            "— check the sizes.")
    steps = int((rise_cm / want_cm).to_integral_value(
        rounding=ROUND_CEILING))
    if steps > 500:
        raise EverydayError("That staircase is out of range — "
                            "check the sizes.")
    riser_cm = rise_cm / steps
    result = {"ok": True, "action": "stairs", "steps": steps,
              "riser_cm": float(_paise(riser_cm)),
              "run_metres": None, "angle_degrees": None,
              "note": "Arithmetic from your sizes only, not a "
                      "building approval: headroom, landing, "
                      "railing, structure and local rules need "
                      "your mason or engineer, especially "
                      "before cutting a slab."}
    output = (f"That needs {steps} equal steps of "
              f"{_plain_number(riser_cm)} cm each.")
    if match.group(5):
        tread_cm = _length_cm(match.group(5), match.group(6))
        if tread_cm < 10 or tread_cm > 60:
            raise EverydayError(
                "Tread depth looks out of range — enter "
                "between 10 cm and 60 cm, like 25 cm.")
        run_m = tread_cm * (steps - 1) / 100
        angle = Decimal(str(_math.degrees(_math.atan(
            float(riser_cm / tread_cm)))))
        result["run_metres"] = float(_paise(run_m))
        result["angle_degrees"] = float(_paise(angle))
        output += (f" With {_plain_number(tread_cm)} cm treads "
                   f"the stair runs {_plain_number(run_m)} "
                   f"metres along the floor ({steps - 1} "
                   f"treads — the top floor is the last step), "
                   f"at about {_plain_number(angle)} degrees.")
    result["output"] = output
    return result


def _powerbank(text: str) -> dict:
    """Power-bank watt-hours and phone charges (P32).

    "power bank 20000 mAh, 3.7 V, phone 5000 mAh, 3.85 V,
    efficiency 85%". mAh alone misleads — volts decide the
    energy — so both are required and efficiency is the
    user's; without it the figure is named before-losses.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"power\s*bank\s+{num}\s*mah\s*,\s*{num}\s*v"
        rf"(?:\s*,\s*phone\s+{num}\s*mah\s*,\s*{num}\s*v)?"
        rf"(?:\s*,\s*efficiency\s+{num}%)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: power bank 20000 mAh, 3.7 V, "
            "phone 5000 mAh, 3.85 V, efficiency 85% — mAh "
            "and volts from both labels.")
    bank_mah = Decimal(match.group(1).replace(",", ""))
    bank_v = Decimal(match.group(2).replace(",", ""))
    if bank_mah <= 0 or bank_mah > 1000000:
        raise EverydayError(
            "Enter the power bank size above zero, in mAh.")
    if bank_v <= 0 or bank_v > 60:
        raise EverydayError(
            "Enter the power bank voltage above zero, like "
            "3.7 V from its label.")
    watt_hours = bank_mah / 1000 * bank_v
    efficiency = Decimal(100)
    shown_eff = " before losses"
    if match.group(5):
        efficiency = Decimal(match.group(5).replace(",", ""))
        if efficiency <= 0 or efficiency > 100:
            raise EverydayError(
                "Efficiency must be between 1% and 100%.")
        shown_eff = (f" at {_plain_number(efficiency)}% "
                     f"efficiency")
    usable = watt_hours * efficiency / 100
    result = {"ok": True, "action": "powerbank",
              "watt_hours": float(_paise(watt_hours)),
              "usable_watt_hours": float(_paise(usable)),
              "phone_charges": None,
              "note": "mAh alone misleads — the voltage decides "
                      "the energy, which is why both labels "
                      "are needed. Cable, heat, battery age "
                      "and using the phone while charging all "
                      "take some, so real charges are fewer "
                      "than the before-losses figure."}
    output = (f"That power bank holds "
              f"{_plain_number(watt_hours)} watt-hours"
              f"{shown_eff if match.group(5) else ''}"
              + (f", {_plain_number(usable)} usable."
                 if match.group(5) else "."))
    if match.group(3):
        phone_mah = Decimal(match.group(3).replace(",", ""))
        phone_v = Decimal(match.group(4).replace(",", ""))
        if phone_mah <= 0 or phone_mah > 100000:
            raise EverydayError(
                "Enter the phone battery above zero, in mAh.")
        if phone_v <= 0 or phone_v > 60:
            raise EverydayError(
                "Enter the phone voltage above zero, like "
                "3.85 V from its label.")
        phone_wh = phone_mah / 1000 * phone_v
        charges = usable / phone_wh
        result["phone_charges"] = float(_paise(charges))
        output += (f" That is about {_plain_number(charges)} "
                   f"full phone charge(s){shown_eff}.")
    result["output"] = output
    return result


def _video_size(text: str) -> dict:
    """Video file size from entered bitrate and length (P32).

    "video 8 Mbps, 10 minutes, audio 128 kbps, card 32 GB".
    Decimal sizes (1 GB = 1000 MB), stated in the note; the
    bitrate is the user's — real files vary.
    """
    from decimal import ROUND_FLOOR, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"video\s+{num}\s*mbps\s*,\s*{num}\s*"
        rf"(minutes?|mins?|hours?|hrs?|seconds?|secs?)"
        rf"(?:\s*,\s*audio\s+{num}\s*kbps)?"
        rf"(?:\s*,\s*card\s+{num}\s*gb)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: video 8 Mbps, 10 minutes — "
            "bitrate from your camera or app settings, then "
            "how long the video is.")
    mbps = Decimal(match.group(1).replace(",", ""))
    length = Decimal(match.group(2).replace(",", ""))
    unit = match.group(3)
    seconds = length * (3600 if unit.startswith("h") else
                        60 if unit.startswith("m") else 1)
    if mbps <= 0 or mbps > 10000:
        raise EverydayError(
            "Enter the bitrate above zero, in Mbps.")
    if seconds <= 0 or seconds > 7 * 24 * 3600:
        raise EverydayError(
            "Enter the video length above zero (up to a week).")
    total_mbps = mbps
    if match.group(4):
        kbps = Decimal(match.group(4).replace(",", ""))
        if kbps <= 0 or kbps > 10000:
            raise EverydayError(
                "Enter the audio bitrate above zero, in kbps.")
        total_mbps += kbps / 1000
    megabytes = total_mbps * seconds / 8
    result = {"ok": True, "action": "video_size",
              "megabytes": float(_paise(megabytes)),
              "gigabytes": float(_paise(megabytes / 1000)),
              "videos_that_fit": None,
              "note": "At the bitrate you entered: real video "
                      "bitrate varies scene by scene and the "
                      "file wrapper adds a little, so treat "
                      "this as a close estimate. Sizes here "
                      "are decimal (1 GB = 1000 MB) and a "
                      "card's usable space is a bit less "
                      "than its printed size."}
    output = (f"That video is about "
              f"{_plain_number(megabytes)} MB "
              f"({_plain_number(megabytes / 1000)} GB).")
    if match.group(5):
        card_gb = Decimal(match.group(5).replace(",", ""))
        if card_gb <= 0 or card_gb > 100000:
            raise EverydayError(
                "Enter the card size above zero, in GB.")
        fits = int((card_gb * 1000 / megabytes).to_integral_value(
            rounding=ROUND_FLOOR))
        result["videos_that_fit"] = fits
        output += (f" About {fits} such video(s) fit on a "
                   f"{_plain_number(card_gb)} GB card.")
    result["output"] = output
    return result


def _typing(text: str) -> dict:
    """Typing speed and accuracy from entered counts (P32).

    "typed 1500 characters in 5 minutes, 15 errors". One word
    is 5 characters including spaces — the usual convention,
    stated in the note; test rules differ.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"typed\s+{num}\s+characters?\s+in\s+{num}\s*"
        rf"(minutes?|mins?|seconds?|secs?)"
        rf"(?:\s*,\s*{num}\s+errors?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: typed 1500 characters in "
            "5 minutes, 15 errors.")
    chars = Decimal(match.group(1).replace(",", ""))
    length = Decimal(match.group(2).replace(",", ""))
    minutes = length / 60 if match.group(3).startswith("s") \
        else length
    if chars != int(chars) or not 1 <= chars <= 10000000:
        raise EverydayError(
            "Enter whole characters typed, above zero.")
    if minutes <= 0 or minutes > 24 * 60:
        raise EverydayError(
            "Enter the time above zero, like 5 minutes.")
    wpm = chars / 5 / minutes
    result = {"ok": True, "action": "typing",
              "words_per_minute": float(_paise(wpm)),
              "accuracy_percent": None,
              "net_words_per_minute": None,
              "note": "One word is counted as 5 characters "
                      "including spaces — the usual typing-"
                      "test convention. Some tests count "
                      "differently, so their number may not "
                      "match this one."}
    output = f"That is {_plain_number(wpm)} words a minute."
    if match.group(4):
        errors = Decimal(match.group(4).replace(",", ""))
        if errors != int(errors) or errors < 0:
            raise EverydayError(
                "Enter whole errors, zero or more.")
        if errors > chars:
            raise EverydayError(
                "Errors cannot be more than the characters "
                "typed — check the numbers.")
        accuracy = (chars - errors) / chars * 100
        net = (chars - errors) / 5 / minutes
        result["accuracy_percent"] = float(_paise(accuracy))
        result["net_words_per_minute"] = float(_paise(net))
        output += (f" With {_plain_number(errors)} error(s) "
                   f"accuracy is {_plain_number(accuracy)}% "
                   f"and net speed {_plain_number(net)} words "
                   f"a minute.")
    result["output"] = output
    return result


def _rent_rise(text: str) -> dict:
    """Rent year by year at the entered yearly rise (P32).

    "rent ₹15000 a month, rise 5% a year, 3 years". Each
    year's monthly rent is rounded to the paise and totals
    are sums of the rounded parts, so they always add up.
    Arithmetic only — no advice on what rent should be.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"rent\s+{_RUPEE}{num}\s+a\s+month\s*,\s*rise\s+"
        rf"{num}%\s+a\s+year\s*,\s*{num}\s+years?", raw)
    if not match:
        raise EverydayError(
            "Write it like: rent ₹15000 a month, rise 5% a "
            "year, 3 years — the rise from your agreement.")
    monthly = _money_in(match.group(1))
    rise = Decimal(match.group(2).replace(",", ""))
    years = Decimal(match.group(3).replace(",", ""))
    if rise < 0 or rise > 100:
        raise EverydayError(
            "Yearly rise must be between 0% and 100%.")
    if years != int(years) or not 1 <= years <= 30:
        raise EverydayError("Enter whole years, 1 to 30.")
    monthly_by_year = []
    current = _paise(monthly)
    for _year in range(int(years)):
        monthly_by_year.append(current)
        current = _paise(current * (1 + rise / 100))
    total = sum((m * 12 for m in monthly_by_year), Decimal(0))
    shown = "; ".join(
        f"year {i + 1} ₹{_plain_number(m)} a month"
        for i, m in enumerate(monthly_by_year))
    return {"ok": True, "action": "rent_rise",
            "monthly_by_year": [float(m) for m in monthly_by_year],
            "total": float(total),
            "output": f"{shown}. Total rent over "
                      f"{_plain_number(years)} year(s): "
                      f"₹{_plain_number(total)}.",
            "note": "From the rent and yearly rise you entered "
                    "only: deposit, maintenance, brokerage, "
                    "tax and what your agreement actually says "
                    "are not included. This does not say what "
                    "rent is fair — that is for you and the "
                    "owner to agree."}


# P33-CREATIVE-EVERYDAY: slab bill, CGPA, steel rod, plaster, EV
# charging, recharge a day, grain sale, dilution mix. Exact
# Decimal/Fraction maths, paise-exact money with parts summing to
# totals, every rate/price/ratio the user's own entered number.
def _slab_bill(text: str) -> dict:  # noqa: PLR0912, PLR0915 — slab table
    """Slab-wise bill from the user's own entered slabs (P33).

    "bill 250 units, slabs 100 at ₹3, next 100 at ₹5, rest at
    ₹7, fixed ₹50, tax 5%". Slabs, fixed charge and tax are all
    copied from the user's bill — Sangam has no tariff feed and
    will not invent one. Each part is rounded to the paise and
    the total is the sum of the rounded parts.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    head = re.fullmatch(
        rf"bill\s+{num}\s+units?\s*,\s*slabs\s+(.+)", raw)
    if not head:
        raise EverydayError(
            "Write it like: bill 250 units, slabs 100 at ₹3, "
            "next 100 at ₹5, rest at ₹7, fixed ₹50 — copy the "
            "slabs from your own bill.")
    units = Decimal(head.group(1).replace(",", ""))
    if units < 0 or units > Decimal(10) ** 9:
        raise EverydayError("Enter the units used, zero or more.")
    segments = [seg.strip() for seg in head.group(2).split(",")]
    if not segments or len(segments) > 14:
        raise EverydayError(
            "Write the slabs like: slabs 100 at ₹3, next 100 "
            "at ₹5, rest at ₹7.")
    slabs: list[tuple[Decimal | None, Decimal]] = []
    fixed = Decimal(0)
    tax_percent = Decimal(0)
    seen_fixed = seen_tax = False
    for index, segment in enumerate(segments):
        finite = re.fullmatch(
            rf"(?:first\s+|next\s+)?{num}\s+at\s+{_RUPEE}{num}",
            segment)
        rest = re.fullmatch(rf"rest\s+at\s+{_RUPEE}{num}", segment)
        fixed_match = re.fullmatch(rf"fixed\s+{_RUPEE}{num}", segment)
        tax_match = re.fullmatch(rf"tax\s+{num}%", segment)
        if finite and not seen_fixed and not seen_tax:
            if index and not segment.startswith("next"):
                raise EverydayError(
                    "After the first slab write 'next', like: "
                    "slabs 100 at ₹3, next 100 at ₹5, rest at ₹7.")
            if not index and segment.startswith("next"):
                raise EverydayError(
                    "The first slab is written without 'next', "
                    "like: slabs 100 at ₹3, next 100 at ₹5.")
            width = Decimal(finite.group(1).replace(",", ""))
            rate = Decimal(finite.group(2).replace(",", ""))
            if width <= 0 or width > Decimal(10) ** 9:
                raise EverydayError(
                    "Each slab size must be above zero units.")
            if rate < 0 or rate > 100000:
                raise EverydayError(
                    "Each slab rate must be ₹0 or more per unit.")
            slabs.append((width, rate))
        elif rest and not seen_fixed and not seen_tax:
            rate = Decimal(rest.group(1).replace(",", ""))
            if rate < 0 or rate > 100000:
                raise EverydayError(
                    "Each slab rate must be ₹0 or more per unit.")
            slabs.append((None, rate))
            # Anything slab-like after 'rest' is refused below
            # because a finite/rest segment after this one finds
            # a None-width slab already present.
            if any(width is None for width, _rate in slabs[:-1]):
                raise EverydayError(
                    "'rest' must be the last slab, like: slabs "
                    "100 at ₹3, rest at ₹7.")
        elif fixed_match and not seen_fixed and not seen_tax:
            seen_fixed = True
            fixed = Decimal(fixed_match.group(1).replace(",", ""))
            if fixed < 0 or fixed > Decimal(10) ** 9:
                raise EverydayError(
                    "Enter the fixed charge, ₹0 or more.")
        elif tax_match and not seen_tax:
            seen_tax = True
            tax_percent = Decimal(tax_match.group(1).replace(",", ""))
            if tax_percent < 0 or tax_percent > 100:
                raise EverydayError("Tax must be between 0% and 100%.")
        else:
            raise EverydayError(
                "Write it like: bill 250 units, slabs 100 at "
                "₹3, next 100 at ₹5, rest at ₹7, fixed ₹50 — "
                "slabs first, then fixed, then tax.")
        if (finite or rest) and any(
                width is None for width, _rate in slabs[:-1]):
            raise EverydayError(
                "'rest' must be the last slab, like: slabs "
                "100 at ₹3, rest at ₹7.")
    if not slabs:
        raise EverydayError(
            "Add at least one slab, like: slabs rest at ₹7.")
    remaining = units
    rows = []
    energy = Decimal(0)
    for width, rate in slabs:
        used = remaining if width is None else min(remaining, width)
        amount = _paise(used * rate)
        energy += amount
        rows.append({"units": float(_paise(used)),
                     "rate": float(rate),
                     "amount": float(amount)})
        remaining -= used
    if remaining > 0:
        raise EverydayError(
            "Those slabs do not cover all the units — add a "
            "final 'rest at ₹…' slab copied from your bill.")
    fixed_q = _paise(fixed)
    tax = _paise((energy + fixed_q) * tax_percent / 100)
    total = energy + fixed_q + tax
    shown = "; ".join(
        f"{_plain_number(row['units'])} units at "
        f"₹{_plain_number(row['rate'])} = "
        f"₹{_plain_number(row['amount'])}" for row in rows)
    return {"ok": True, "action": "slab_bill", "units": float(units),
            "slabs": rows, "energy_charge": float(energy),
            "fixed_charge": float(fixed_q),
            "tax": float(tax), "total": float(total),
            "output": f"{shown}. Energy ₹{_plain_number(energy)}"
                      + (f", fixed ₹{_plain_number(fixed_q)}"
                         if seen_fixed else "")
                      + (f", tax ₹{_plain_number(tax)}"
                         if seen_tax else "")
                      + f". Total ₹{_plain_number(total)}.",
            "note": "Worked out slab by slab from the slabs, "
                    "fixed charge and tax you entered — copy "
                    "them from your own bill, as they differ by "
                    "state and connection. Subsidy, arrears, "
                    "late fees and rounding on the real bill "
                    "are not included."}


def _cgpa(text: str) -> dict:
    """Credit-weighted grade average from entered points (P33).

    "cgpa 9 for 4 credits, 8 for 3 credits". Exact Fraction
    maths. No percentage conversion: universities convert
    differently, so inventing one would mislead.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    head = re.fullmatch(r"cgpa\s+(.+)", raw)
    if not head:
        raise EverydayError(
            "Write it like: cgpa 9 for 4 credits, 8 for "
            "3 credits — grade points and credits for each "
            "subject or semester.")
    parts = [part.strip() for part in head.group(1).split(",")]
    if not parts or len(parts) > 100:
        raise EverydayError(
            "Write it like: cgpa 9 for 4 credits, 8 for 3 credits.")
    points = Fraction(0)
    credits_total = Fraction(0)
    for part in parts:
        match = re.fullmatch(
            rf"{num}\s+for\s+{num}\s+credits?", part)
        if not match:
            raise EverydayError(
                "Write each one like: 9 for 4 credits — grade "
                "points, then that subject's credits.")
        grade = Fraction(match.group(1).replace(",", ""))
        credits = Fraction(match.group(2).replace(",", ""))
        if grade < 0 or grade > 10:
            raise EverydayError(
                "Grade points must be between 0 and 10 — check "
                "your marksheet's scale.")
        if credits <= 0 or credits > 100:
            raise EverydayError(
                "Credits for each subject must be above zero.")
        points += grade * credits
        credits_total += credits
    average = points / credits_total
    from decimal import Decimal  # noqa: PLC0415

    shown = _paise(Decimal(average.numerator)
                   / Decimal(average.denominator))
    credits_shown = _plain_number(
        Decimal(credits_total.numerator)
        / Decimal(credits_total.denominator))
    return {"ok": True, "action": "cgpa", "cgpa": float(shown),
            "total_credits": float(_paise(
                Decimal(credits_total.numerator)
                / Decimal(credits_total.denominator))),
            "output": f"That works out to {_plain_number(shown)} "
                      f"over {credits_shown} credits.",
            "note": "Credit-weighted from the grade points and "
                    "credits you entered. Sangam does not "
                    "convert this to a percentage — universities "
                    "convert differently, so use your own "
                    "university's formula and rounding rule."}


def _steel_rod(text: str) -> dict:
    """Steel rod weight and cost from diameter/length (P33).

    "steel rod 12 mm, length 12 m, 10 rods, ₹75 per kg".
    Weight uses steel density 7850 kg per cubic metre and the
    nominal diameter, both stated; cost from exact weight.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"steel\s+rod\s+{num}\s*mm\s*,\s*length\s+{num}\s*"
        rf"{_LENGTH_UNIT}(?:\s*,\s*{num}\s+rods?)?"
        rf"(?:\s*,\s*{_RUPEE}{num}\s+per\s+kg)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: steel rod 12 mm, length 12 m, "
            "10 rods, ₹75 per kg — diameter, length, how "
            "many, and your dealer's price.")
    diameter_mm = Decimal(match.group(1).replace(",", ""))
    if diameter_mm < 2 or diameter_mm > 100:
        raise EverydayError(
            "Rod diameter looks out of range — enter between "
            "2 mm and 100 mm, like 12 mm.")
    length_m = _length_cm(match.group(2), match.group(3)) / 100
    rods = Decimal(1)
    if match.group(4):
        rods = Decimal(match.group(4).replace(",", ""))
        if rods != int(rods) or not 1 <= rods <= 100000:
            raise EverydayError("Enter whole rods, 1 or more.")
    radius_m = diameter_mm / 2000
    kg_per_rod = (Decimal("3.141592653589793238462643383279")
                  * radius_m ** 2 * length_m * 7850)
    total_kg = kg_per_rod * rods
    result = {"ok": True, "action": "steel_rod",
              "kg_per_rod": float(_paise(kg_per_rod)),
              "rods": int(rods),
              "total_kg": float(_paise(total_kg)),
              "cost": None,
              "note": "Weight from the nominal diameter and "
                      "steel density 7850 kg per cubic metre. "
                      "Ribs, coating and making tolerance mean "
                      "the weighbridge figure can differ a "
                      "little — settle payment on the weighed "
                      "weight. Cutting and wastage are not "
                      "included."}
    output = (f"One rod weighs about "
              f"{_plain_number(kg_per_rod)} kg")
    if rods > 1:
        output += (f"; {_plain_number(rods)} rods about "
                   f"{_plain_number(total_kg)} kg")
    output += "."
    if match.group(5):
        price = _money_in(match.group(5))
        cost = _paise(total_kg * price)
        result["cost"] = float(cost)
        output += (f" At ₹{_plain_number(price)} per kg that "
                   f"is ₹{_plain_number(cost)}.")
    result["output"] = output
    return result


def _plaster(text: str) -> dict:
    """Plaster cement bags and sand from wall size (P33).

    "plaster wall 10 ft x 9 ft, thickness 12 mm, mix 1:4",
    optional ", both sides". Dry volume is 1.33 times wet and
    a 50 kg bag is 0.035 cubic metres, both stated; the mix
    ratio is the user's — Sangam does not choose it.
    """
    from decimal import ROUND_CEILING, Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    part = r"(\d+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"plaster\s+wall\s+{num}\s*{_LENGTH_UNIT}\s*x\s*"
        rf"{num}\s*{_LENGTH_UNIT}\s*,\s*thickness\s+{num}\s*mm"
        rf"\s*,\s*mix\s+{part}\s*:\s*{part}"
        rf"(?:\s*,\s*both\s+sides)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: plaster wall 10 ft x 9 ft, "
            "thickness 12 mm, mix 1:4 — wall size, plaster "
            "thickness, then the cement:sand mix you were given.")
    sides = 2 if raw.endswith("both sides") else 1
    area_m2 = (_length_cm(match.group(1), match.group(2))
               * _length_cm(match.group(3), match.group(4))
               / 10000 * sides)
    thickness_mm = Decimal(match.group(5).replace(",", ""))
    if thickness_mm < 5 or thickness_mm > 50:
        raise EverydayError(
            "Plaster thickness looks out of range — enter "
            "between 5 mm and 50 mm, like 12 mm.")
    cement = Decimal(match.group(6))
    sand = Decimal(match.group(7))
    if cement != 1 or sand <= 0 or sand > 12:
        raise EverydayError(
            "Mix is written starting with 1 part cement, like "
            "1:4 (cement:sand). Sangam will not choose the mix "
            "for you — use the ratio you were given.")
    wet = area_m2 * thickness_mm / 1000
    if wet > 10000:
        raise EverydayError(
            "That wall is out of range — check the sizes.")
    dry = wet * Decimal("1.33")
    total_parts = cement + sand
    bags_exact = dry * cement / total_parts / Decimal("0.035")
    bags = int(bags_exact.to_integral_value(rounding=ROUND_CEILING))
    sand_m3 = dry * sand / total_parts
    return {"ok": True, "action": "plaster",
            "area_square_metres": float(_paise(area_m2)),
            "cement_bags": bags,
            "cement_bags_exact": float(_paise(bags_exact)),
            "sand_cubic_metres": float(_paise(sand_m3)),
            "output": f"That is {_plain_number(area_m2)} square "
                      f"metres of plaster"
                      f"{' counting both sides' if sides == 2 else ''}. "
                      f"For a 1:{_plain_number(sand)} mix you "
                      f"need about {bags} bag(s) of cement "
                      f"({_plain_number(bags_exact)} before "
                      f"rounding up) and "
                      f"{_plain_number(sand_m3)} cubic metres "
                      f"of sand.",
            "note": "Dry material is taken as 1.33 times the "
                    "wet plaster volume and one 50 kg cement "
                    "bag as 0.035 cubic metres — the usual site "
                    "rule, stated so you can check it. Doors, "
                    "windows, uneven walls, curing water and "
                    "wastage are not taken off or added; "
                    "measure openings and ask your mason "
                    "before buying."}


def _ev_charge(text: str) -> dict:
    """EV charging energy, time and cost (P33).

    "ev battery 40 kWh, from 20% to 80%, charger 7 kW,
    efficiency 90%, ₹15 per unit". Battery size, charge levels,
    charger, efficiency and price are the user's; without
    efficiency the units are named before-losses.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"ev\s+battery\s+{num}\s*kwh\s*,\s*from\s+{num}%"
        rf"\s+to\s+{num}%"
        rf"(?:\s*,\s*charger\s+{num}\s*kw)?"
        rf"(?:\s*,\s*efficiency\s+{num}%)?"
        rf"(?:\s*,\s*{_RUPEE}{num}\s+per\s+unit)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: ev battery 40 kWh, from 20% to "
            "80%, charger 7 kW, efficiency 90%, ₹15 per unit "
            "— battery size and charge levels from your car.")
    battery = Decimal(match.group(1).replace(",", ""))
    start = Decimal(match.group(2).replace(",", ""))
    end = Decimal(match.group(3).replace(",", ""))
    if battery <= 0 or battery > 1000:
        raise EverydayError(
            "Enter the battery size above zero, in kWh.")
    if start < 0 or end > 100 or end <= start:
        raise EverydayError(
            "Charge levels must go up within 0% to 100%, "
            "like from 20% to 80%.")
    to_battery = battery * (end - start) / 100
    efficiency = Decimal(100)
    shown_eff = " before losses"
    if match.group(5):
        efficiency = Decimal(match.group(5).replace(",", ""))
        if efficiency <= 0 or efficiency > 100:
            raise EverydayError(
                "Efficiency must be between 1% and 100%.")
        shown_eff = (f" at {_plain_number(efficiency)}% "
                     f"efficiency")
    drawn = to_battery * 100 / efficiency
    result = {"ok": True, "action": "ev_charge",
              "energy_to_battery_kwh": float(_paise(to_battery)),
              "units_drawn": float(_paise(drawn)),
              "hours": None, "cost": None,
              "note": "From the battery size and charge levels "
                      "you entered: usable capacity can be less "
                      "than the printed size, and charging slows "
                      "down (tapers) near full, so real time is "
                      "usually longer than this steady-rate "
                      "figure. Public-charger fees and tax are "
                      "not included."}
    output = (f"That puts {_plain_number(to_battery)} kWh "
              f"into the battery and draws about "
              f"{_plain_number(drawn)} unit(s){shown_eff}.")
    if match.group(4):
        charger = Decimal(match.group(4).replace(",", ""))
        if charger <= 0 or charger > 1000:
            raise EverydayError(
                "Enter the charger size above zero, in kW.")
        hours = drawn / charger
        result["hours"] = float(_paise(hours))
        result["minutes"] = float(_paise(hours * 60))
        output += (f" On a {_plain_number(charger)} kW charger "
                   f"that is about {_plain_number(hours)} "
                   f"hours at a steady rate.")
    if match.group(6):
        price = _money_in(match.group(6))
        cost = _paise(drawn * price)
        result["cost"] = float(cost)
        output += (f" At ₹{_plain_number(price)} per unit "
                   f"that is ₹{_plain_number(cost)}.")
    result["output"] = output
    return result


def _recharge(text: str) -> dict:
    """Phone recharge cost a day and per GB (P33).

    "recharge ₹299, 28 days, 1.5 GB a day" or ", 56 GB total".
    Price, validity and data are the user's plan details —
    Sangam has no plan feed and will not invent one.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"recharge\s+{_RUPEE}{num}\s*,\s*{num}\s+days?"
        rf"(?:\s*,\s*{num}\s*gb\s+(a\s+day|total))?", raw)
    if not match:
        raise EverydayError(
            "Write it like: recharge ₹299, 28 days, 1.5 GB a "
            "day — price, validity and data from your plan.")
    price = _money_in(match.group(1))
    days = Decimal(match.group(2).replace(",", ""))
    if days != int(days) or not 1 <= days <= 3660:
        raise EverydayError("Enter whole days of validity, 1 or more.")
    per_day = _paise(price / days)
    result = {"ok": True, "action": "recharge",
              "cost_per_day": float(per_day),
              "total_gb": None, "cost_per_gb": None,
              "note": "From the price, validity and data you "
                      "entered. How validity days are counted "
                      "(calendar days or 24-hour cycles), when "
                      "unused data expires and what calls or "
                      "SMS are included are your operator's "
                      "rules — check the plan details."}
    output = (f"That recharge is ₹{_plain_number(per_day)} "
              f"a day over {_plain_number(days)} days.")
    if match.group(3):
        data = Decimal(match.group(3).replace(",", ""))
        if data <= 0 or data > 100000:
            raise EverydayError("Enter the data above zero, in GB.")
        total_gb = data * days if match.group(4) == "a day" else data
        per_gb = _paise(price / total_gb)
        result["total_gb"] = float(_paise(total_gb))
        result["cost_per_gb"] = float(per_gb)
        output += (f" Data is {_plain_number(total_gb)} GB in "
                   f"all, about ₹{_plain_number(per_gb)} per GB.")
    result["output"] = output
    return result


def _grain_sale(text: str) -> dict:
    """Grain sale by quintal, deduction and transport (P33).

    "grain 12 quintal 35 kg, ₹2275 per quintal, deduction 2%,
    transport ₹500" or "grain 500 kg, ₹2000 per quintal".
    1 quintal is 100 kg. Price, deduction and transport are
    the user's; parts are paise-exact and add up.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"grain\s+(?:{num}\s+quintal(?:\s+{num}\s*kg)?"
        rf"|{num}\s*kg)\s*,\s*{_RUPEE}{num}\s+per\s+quintal"
        rf"(?:\s*,\s*deduction\s+{num}%)?"
        rf"(?:\s*,\s*transport\s+{_RUPEE}{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: grain 12 quintal 35 kg, ₹2275 "
            "per quintal, deduction 2%, transport ₹500 — "
            "weight from the weighbridge, price from your sale.")
    if match.group(1):
        quintals = Decimal(match.group(1).replace(",", ""))
        extra_kg = Decimal(match.group(2).replace(",", "")) \
            if match.group(2) else Decimal(0)
        if extra_kg >= 100:
            raise EverydayError(
                "The kg part must be under 100 — write extra "
                "hundreds as more quintals, like 13 quintal "
                "35 kg.")
        total_kg = quintals * 100 + extra_kg
    else:
        total_kg = Decimal(match.group(3).replace(",", ""))
    if total_kg <= 0 or total_kg > Decimal(10) ** 9:
        raise EverydayError("Enter the grain weight above zero.")
    price = _money_in(match.group(4))
    gross = _paise(total_kg / 100 * price)
    deduction_amount = None
    net = gross
    if match.group(5):
        deduction = Decimal(match.group(5).replace(",", ""))
        if deduction < 0 or deduction >= 100:
            raise EverydayError(
                "Deduction must be between 0% and under 100%.")
        deduction_amount = _paise(gross * deduction / 100)
        net -= deduction_amount
    transport = Decimal(0)
    if match.group(6):
        transport = _paise(_money_in(match.group(6)))
        net -= transport
    if net < 0:
        raise EverydayError(
            "Deduction and transport come to more than the "
            "grain is worth — check the numbers.")
    output = (f"{_plain_number(total_kg)} kg at "
              f"₹{_plain_number(price)} per quintal is "
              f"₹{_plain_number(gross)}")
    if deduction_amount is not None:
        output += (f", less ₹{_plain_number(deduction_amount)} "
                   f"deduction")
    if match.group(6):
        output += f", less ₹{_plain_number(transport)} transport"
    output += f". You receive ₹{_plain_number(net)}."
    return {"ok": True, "action": "grain_sale",
            "total_kg": float(_paise(total_kg)),
            "gross": float(gross),
            "deduction_amount": (float(deduction_amount)
                                 if deduction_amount is not None
                                 else None),
            "transport": float(transport) if match.group(6) else None,
            "net": float(net),
            "output": output,
            "note": "1 quintal is 100 kg. Price, deduction and "
                    "transport are the numbers you entered: "
                    "moisture or quality cuts, mandi fees and "
                    "tax are included only if you put them in "
                    "the deduction or transport. Settle on the "
                    "weighbridge weight."}


def _dilution(text: str) -> dict:
    """Parts dilution mix amounts (P33).

    "mix 1 part concentrate with 9 parts water, make 5 litres"
    or "make 500 ml". The ratio is the user's, copied from the
    product label — Sangam does not decide strength or dose.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"mix\s+{num}\s+parts?\s+concentrate\s+with\s+{num}"
        rf"\s+parts?\s+water\s*,\s*make\s+{num}\s*"
        rf"(litres?|liters?|ml)", raw)
    if not match:
        raise EverydayError(
            "Write it like: mix 1 part concentrate with 9 "
            "parts water, make 5 litres — the ratio copied "
            "from the product label.")
    concentrate_parts = Decimal(match.group(1).replace(",", ""))
    water_parts = Decimal(match.group(2).replace(",", ""))
    total = Decimal(match.group(3).replace(",", ""))
    unit = match.group(4)
    if concentrate_parts <= 0 or concentrate_parts > 1000 \
            or water_parts <= 0 or water_parts > 1000:
        raise EverydayError(
            "Both parts must be above zero, like 1 part with "
            "9 parts.")
    total_litres = total / 1000 if unit == "ml" else total
    if total_litres <= 0 or total_litres > 10000:
        raise EverydayError(
            "Enter how much to make, above zero (up to "
            "10,000 litres).")
    parts_total = concentrate_parts + water_parts
    concentrate = total_litres * concentrate_parts / parts_total
    water = total_litres * water_parts / parts_total

    def litres3(value):
        from decimal import ROUND_HALF_UP  # noqa: PLC0415

        return float(value.quantize(Decimal("0.001"),
                                     rounding=ROUND_HALF_UP))

    if unit == "ml":
        shown = (f"{_plain_number(concentrate * 1000, 1)} ml "
                 f"concentrate and "
                 f"{_plain_number(water * 1000, 1)} ml water")
    else:
        shown = (f"{_plain_number(concentrate, 3)} litres "
                 f"concentrate and {_plain_number(water, 3)} "
                 f"litres water")
    return {"ok": True, "action": "dilution",
            "concentrate_litres": litres3(concentrate),
            "water_litres": litres3(water),
            "output": f"For {_plain_number(total)} {unit} in "
                      f"all: {shown}.",
            "note": "Arithmetic from the ratio you entered "
                    "only. Follow the product label exactly for "
                    "strength, safety gear and what it may be "
                    "mixed with — Sangam does not decide the "
                    "dose, and never mix chemicals unless the "
                    "label says to."}


# P34-CREATIVE-EVERYDAY: gold by karat, daily wage, printing,
# milk bill, sheet cutting, yarn balls, pump fill, bus pass.
# Exact Decimal/Fraction maths, paise-exact money with parts
# summing to totals, every rate/price the user's own entered
# number — no live gold rate, wage table, tariff or fare feed.
def _entered_raw(text: str) -> str:
    raw = " ".join((text or "").strip().lower().split())
    return " ".join(raw.replace("₹", " rs ")
                    .replace("rs.", "rs").split())


def _entered_decimal(value: str):
    from decimal import Decimal  # noqa: PLC0415

    return Decimal(value.replace(",", ""))


def _shown2(value) -> float:
    from decimal import ROUND_HALF_UP, Decimal  # noqa: PLC0415

    return float(Decimal(str(value)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP))


def _gold_price(text: str) -> dict:
    """Gold value by karat from the user's entered rate (P34).

    "gold 10 g, 22 karat, ₹7000 per gram, making 12%, tax 3%".
    The per-gram rate is for 24 karat and is the user's own —
    Sangam has no live gold rate and will not invent one.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"gold\s+{num}\s*(?:g|grams?)\s*,\s*{num}\s*karat\s*,"
        rf"\s*rs\s*{num}\s*per\s+gram"
        rf"(?:\s*,\s*making\s+{num}\s*%)?"
        rf"(?:\s*,\s*tax\s+{num}\s*%)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: gold 10 g, 22 karat, ₹7000 per "
            "gram, making 12%, tax 3% — the rate for 24 karat "
            "gold, copied from the shop's board or bill.")
    weight = _entered_decimal(match.group(1))
    karat = _entered_decimal(match.group(2))
    rate = _money_in(match.group(3))
    if weight <= 0 or weight > 100000:
        raise EverydayError("Enter the gold weight in grams, "
                            "above zero.")
    if karat <= 0 or karat > 24:
        raise EverydayError(
            "Karat must be above zero and at most 24 — 24 "
            "karat is pure gold, so a higher number cannot "
            "be right. Check the hallmark or bill.")
    metal = _paise(weight * rate * karat / 24)
    making = None
    if match.group(4) is not None:
        making_percent = _entered_decimal(match.group(4))
        if making_percent < 0 or making_percent > 100:
            raise EverydayError(
                "Making charge must be between 0 and 100 "
                "percent.")
        making = _paise(metal * making_percent / 100)
    subtotal = metal + (making or 0)
    tax = None
    if match.group(5) is not None:
        tax_percent = _entered_decimal(match.group(5))
        if tax_percent < 0 or tax_percent > 100:
            raise EverydayError(
                "Tax must be between 0 and 100 percent.")
        tax = _paise(subtotal * tax_percent / 100)
    total = subtotal + (tax or 0)
    parts = [f"metal value ₹{_plain_number(metal)}"]
    if making is not None:
        parts.append(f"making ₹{_plain_number(making)}")
    if tax is not None:
        parts.append(f"tax ₹{_plain_number(tax)}")
    return {"ok": True, "action": "gold_price",
            "metal_value": float(metal),
            "making_charge": (None if making is None
                              else float(making)),
            "tax": None if tax is None else float(tax),
            "total": float(total),
            "output": (f"{_plain_number(weight)} g of "
                       f"{_plain_number(karat)} karat gold: "
                       + ", ".join(parts)
                       + f" — total ₹{_plain_number(total)}."),
            "note": "From the rate you entered only — Sangam "
                    "has no live gold rate. Purity is taken "
                    "as karat divided by 24. Stones, wastage, "
                    "hallmark charges and buyback terms are "
                    "not included; match this against the "
                    "shop's bill breakup before paying."}


def _daily_wage(text: str) -> dict:
    """Daily-wage pay with overtime and advance (P34).

    "wage ₹600 a day, 26 days, overtime 10 hours at ₹100 an
    hour, advance ₹2000". Wage and overtime rate are entered;
    Sangam does not state any minimum wage.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"wage\s+rs\s*{num}\s+a\s+day\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*overtime\s+{num}\s+hours?\s+at\s+rs\s*"
        rf"{num}\s+an\s+hour)?"
        rf"(?:\s*,\s*advance\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: wage ₹600 a day, 26 days, "
            "overtime 10 hours at ₹100 an hour, advance "
            "₹2000.")
    wage = _money_in(match.group(1))
    days = int(match.group(2))
    if days < 1 or days > 31:
        raise EverydayError(
            "Enter the days worked in the month, from 1 "
            "to 31.")
    base = _paise(wage * days)
    overtime = None
    if match.group(3) is not None:
        hours = _entered_decimal(match.group(3))
        hour_rate = _money_in(match.group(4))
        if hours <= 0 or hours > 744:
            raise EverydayError(
                "Enter the overtime hours, above zero.")
        overtime = _paise(hours * hour_rate)
    earned = base + (overtime or 0)
    advance = None
    if match.group(5) is not None:
        advance = _paise(_entered_decimal(match.group(5)))
        if advance < 0 or advance > 10 ** 12:
            raise EverydayError("Enter the advance amount.")
        if advance > earned:
            raise EverydayError(
                f"The advance ₹{_plain_number(advance)} is "
                f"more than the ₹{_plain_number(earned)} "
                "earned here, so nothing would be left to "
                "pay. Check the days, wage and advance.")
    net = earned - (advance or 0)
    parts = [f"base ₹{_plain_number(base)}"]
    if overtime is not None:
        parts.append(f"overtime ₹{_plain_number(overtime)}")
    if advance is not None:
        parts.append(f"less advance ₹{_plain_number(advance)}")
    return {"ok": True, "action": "daily_wage",
            "base_pay": float(base),
            "overtime_pay": (None if overtime is None
                             else float(overtime)),
            "advance": (None if advance is None
                        else float(advance)),
            "net_pay": float(net),
            "output": (", ".join(parts)
                       + f" — to pay ₹{_plain_number(net)}."),
            "note": "From the wage and days you entered only. "
                    "PF, ESI, tax, paid holidays and leave "
                    "are not included, and this does not say "
                    "what the minimum wage is — that is set "
                    "by your state and your agreement."}


def _printing_cost(text: str) -> dict:
    """Printing/photocopy cost with copies and binding (P34).

    "print 120 pages, 2 copies, ₹3 a page, binding ₹50 a
    copy". The page rate is the shop's entered rate.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        r"print\s+(\d+)\s+pages?"
        r"(?:\s*,\s*(\d+)\s+cop(?:y|ies))?"
        rf"\s*,\s*rs\s*{num}\s+a\s+page"
        rf"(?:\s*,\s*binding\s+rs\s*{num}\s+a\s+copy)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: print 120 pages, 2 copies, ₹3 "
            "a page, binding ₹50 a copy.")
    pages = int(match.group(1))
    copies = int(match.group(2)) if match.group(2) else 1
    page_rate = _money_in(match.group(3))
    if pages < 1 or pages > 1000000:
        raise EverydayError("Enter the pages, above zero.")
    if copies < 1 or copies > 10000:
        raise EverydayError("Enter the copies, above zero.")
    printed = pages * copies
    if printed > 10000000:
        raise EverydayError(
            "That is over 10,000,000 printed pages — check "
            "the pages and copies.")
    printing = _paise(printed * page_rate)
    binding = None
    if match.group(4) is not None:
        binding = _paise(copies * _money_in(match.group(4)))
    total = printing + (binding or 0)
    parts = [f"{printed:,} printed page(s) "
             f"₹{_plain_number(printing)}"]
    if binding is not None:
        parts.append(f"binding ₹{_plain_number(binding)}")
    return {"ok": True, "action": "printing_cost",
            "printed_pages": printed, "copies": copies,
            "printing_charge": float(printing),
            "binding_charge": (None if binding is None
                               else float(binding)),
            "total": float(total),
            "output": (", ".join(parts)
                       + f" — total ₹{_plain_number(total)}."),
            "note": "Pages here are printed sides, as "
                    "entered: printing on both sides halves "
                    "the sheets, not the sides. Colour, "
                    "paper size and lamination cost extra "
                    "unless they are already in the rate you "
                    "entered."}


def _milk_bill(text: str) -> dict:
    """Monthly milk bill with missed days (P34).

    "milk 1.5 litres a day, ₹62 per litre, 30 days, missed
    2 days" or "milk 500 ml a day, ...". Rate is entered.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"milk\s+{num}\s*(litres?|liters?|ml)\s+a\s+day\s*,"
        rf"\s*rs\s*{num}\s+per\s+litre\s*,\s*(\d+)\s+days?"
        r"(?:\s*,\s*missed\s+(\d+)\s+days?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: milk 1.5 litres a day, ₹62 per "
            "litre, 30 days, missed 2 days.")
    amount = _entered_decimal(match.group(1))
    per_day = amount / 1000 if match.group(2) == "ml" else amount
    rate = _money_in(match.group(3))
    days = int(match.group(4))
    missed = (int(match.group(5))
              if match.group(5) is not None else None)
    if per_day <= 0 or per_day > 1000:
        raise EverydayError(
            "Enter the milk a day, above zero.")
    if days < 1 or days > 366:
        raise EverydayError("Enter the days, from 1 to 366.")
    if missed is not None and missed > days:
        raise EverydayError(
            "Missed days cannot be more than the days in "
            "the bill — check the two numbers.")
    taken = days - (missed or 0)
    total_litres = per_day * taken
    total = _paise(total_litres * rate)
    return {"ok": True, "action": "milk_bill",
            "days_taken": taken,
            "missed_days": missed,
            "total_litres": _shown2(total_litres),
            "total": float(total),
            "output": (f"{taken} day(s) taken, "
                       f"{_plain_number(total_litres)} litres "
                       f"in all — bill ₹{_plain_number(total)}."),
            "note": "From the daily amount, rate and missed "
                    "days you entered only. Packet or "
                    "delivery charges, curd and other extras, "
                    "and any price change during the month "
                    "are not included."}


def _sheet_cut(text: str) -> dict:
    """Cutting a sheet into equal pieces (P34, creative/home).

    "sheet 8 ft x 4 ft, pieces 2 ft x 1.5 ft, need 10 pieces,
    ₹2400 a sheet" — optionally ", keep grain direction" to
    forbid turning pieces. Exact Fraction grid maths; units
    ft, inch, cm or m, mixed freely.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    unit = r"(ft|feet|inch|inches|in|cm|m|metres?|meters?)"
    match = re.fullmatch(
        rf"sheet\s+{num}\s*{unit}\s*x\s*{num}\s*{unit}\s*,"
        rf"\s*pieces?\s+{num}\s*{unit}\s*x\s*{num}\s*{unit}\s*,"
        r"\s*need\s+(\d+)\s+pieces?"
        rf"(?:\s*,\s*rs\s*{num}\s+a\s+sheet)?"
        r"(?:\s*,\s*keep\s+grain\s+direction)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: sheet 8 ft x 4 ft, pieces 2 ft "
            "x 1.5 ft, need 10 pieces, ₹2400 a sheet. Add "
            "', keep grain direction' if pieces must not "
            "be turned.")
    millimetres = {"ft": Fraction(1524, 5),
                   "feet": Fraction(1524, 5),
                   "inch": Fraction(127, 5),
                   "inches": Fraction(127, 5),
                   "in": Fraction(127, 5),
                   "cm": Fraction(10), "m": Fraction(1000),
                   "metre": Fraction(1000),
                   "metres": Fraction(1000),
                   "meter": Fraction(1000),
                   "meters": Fraction(1000)}

    def side(value: str, unit_name: str) -> Fraction:
        return (Fraction(value.replace(",", ""))
                * millimetres[unit_name])

    sheet_w = side(match.group(1), match.group(2))
    sheet_h = side(match.group(3), match.group(4))
    piece_w = side(match.group(5), match.group(6))
    piece_h = side(match.group(7), match.group(8))
    need = int(match.group(9))
    if min(sheet_w, sheet_h, piece_w, piece_h) <= 0 \
            or max(sheet_w, sheet_h) > 100000:
        raise EverydayError(
            "Enter sheet and piece sizes above zero.")
    if need < 1 or need > 100000:
        raise EverydayError(
            "Enter how many pieces you need, above zero.")
    keep_grain = raw.endswith("keep grain direction")

    def grid(width: Fraction, height: Fraction) -> int:
        return int(width // piece_w) * int(height // piece_h)

    def grid_turned(width: Fraction, height: Fraction) -> int:
        return int(width // piece_h) * int(height // piece_w)

    per_sheet = grid(sheet_w, sheet_h)
    if not keep_grain:
        per_sheet = max(per_sheet, grid_turned(sheet_w, sheet_h))
    if per_sheet < 1:
        raise EverydayError(
            "That piece does not fit on that sheet either "
            "way round. Check the sheet and piece sizes — "
            "Sangam will not plan a join it cannot see.")
    sheets = -(-need // per_sheet)
    spare = sheets * per_sheet - need
    bought_area = sheets * sheet_w * sheet_h
    used_area = need * piece_w * piece_h
    waste_percent = round(
        float(100 * (1 - used_area / bought_area)), 2)
    cost = None
    if match.group(10) is not None:
        cost = _paise(sheets * _money_in(match.group(10)))
    shown = (f"{per_sheet} piece(s) a sheet, so {sheets} "
             f"sheet(s) for {need} piece(s)")
    if spare:
        shown += f", with room for {spare} spare"
    if cost is not None:
        shown += f" — ₹{_plain_number(cost)}"
    return {"ok": True, "action": "sheet_cut",
            "pieces_per_sheet": per_sheet, "sheets": sheets,
            "spare_pieces": spare,
            "waste_percent": waste_percent,
            "cost": None if cost is None else float(cost),
            "output": shown + ".",
            "note": "A simple straight grid. The saw blade's "
                    "kerf, edge trimming, defects and the "
                    "sheet's true measured size are not "
                    "taken off, and offcuts may still be "
                    "usable — about "
                    f"{_plain_number(waste_percent)}% of the "
                    "bought sheet area is outside the pieces "
                    "you asked for. Measure the real sheet "
                    "before cutting."}


def _yarn_balls(text: str) -> dict:
    """Yarn balls needed for a pattern length (P34, creative).

    "yarn need 850 m, 120 m a ball, ₹90 a ball". The length
    needed is the pattern's entered estimate.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"yarn\s+need\s+{num}\s*(?:m|metres?|meters?)\s*,"
        rf"\s*{num}\s*(?:m|metres?|meters?)\s+a\s+ball"
        rf"(?:\s*,\s*rs\s*{num}\s+a\s+ball)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: yarn need 850 m, 120 m a ball, "
            "₹90 a ball.")
    need = _entered_decimal(match.group(1))
    per_ball = _entered_decimal(match.group(2))
    if need <= 0 or need > 1000000:
        raise EverydayError(
            "Enter the yarn length the pattern needs, "
            "above zero.")
    if per_ball <= 0 or per_ball > 100000:
        raise EverydayError(
            "Enter the metres in one ball, from its label, "
            "above zero.")
    balls = -(-Fraction(need) // Fraction(per_ball))
    total_metres = per_ball * balls
    left = total_metres - need
    cost = None
    if match.group(3) is not None:
        cost = _paise(balls * _money_in(match.group(3)))
    shown = (f"{balls} ball(s) give "
             f"{_plain_number(total_metres)} m, "
             f"{_plain_number(left)} m left over")
    if cost is not None:
        shown += f" — ₹{_plain_number(cost)}"
    return {"ok": True, "action": "yarn_balls",
            "balls": int(balls),
            "total_metres": _shown2(total_metres),
            "left_metres": _shown2(left),
            "cost": None if cost is None else float(cost),
            "output": shown + ".",
            "note": "From the pattern length and the ball "
                    "label you entered. Your gauge, tension "
                    "and size changes alter how much yarn "
                    "you really use, so a spare ball is "
                    "cheap insurance — buy balls from the "
                    "same dye lot, and check the shop's "
                    "return rule for unopened balls."}


def _pump_fill(text: str) -> dict:
    """Pump fill time and energy for a tank (P34).

    "pump 20 litres a minute, tank 1000 litres, from 25% to
    100%, 750 W, ₹7 per unit". Flow, watts and price entered.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"pump\s+{num}\s+litres?\s+a\s+minute\s*,\s*tank\s+"
        rf"{num}\s+litres?\s*,\s*from\s+{num}\s*%\s+to\s+"
        rf"{num}\s*%"
        rf"(?:\s*,\s*{num}\s*w"
        rf"(?:\s*,\s*rs\s*{num}\s+per\s+unit)?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: pump 20 litres a minute, tank "
            "1000 litres, from 25% to 100%, 750 W, ₹7 per "
            "unit. Watts must come before the price.")
    flow = _entered_decimal(match.group(1))
    tank = _entered_decimal(match.group(2))
    start = _entered_decimal(match.group(3))
    finish = _entered_decimal(match.group(4))
    if flow <= 0 or flow > 100000:
        raise EverydayError(
            "Enter the pump flow in litres a minute, "
            "above zero.")
    if tank <= 0 or tank > 10000000:
        raise EverydayError(
            "Enter the tank size in litres, above zero.")
    if start < 0 or finish > 100 or finish <= start:
        raise EverydayError(
            "The finish level must be higher than the "
            "start level, and both between 0% and 100% — "
            "a pump cannot fill a tank backwards.")
    litres = tank * (finish - start) / 100
    minutes = litres / flow
    units = None
    cost = None
    if match.group(5) is not None:
        watts = _entered_decimal(match.group(5))
        if watts <= 0 or watts > 1000000:
            raise EverydayError(
                "Enter the pump watts from its label, "
                "above zero.")
        units = watts / 1000 * minutes / 60
        if match.group(6) is not None:
            cost = _paise(units * _money_in(match.group(6)))
    shown = (f"{_plain_number(litres)} litres to fill, "
             f"about {_plain_number(minutes)} minute(s) at "
             "that flow")
    if units is not None:
        shown += f", using {_plain_number(units)} unit(s)"
    if cost is not None:
        shown += f" — ₹{_plain_number(cost)}"
    return {"ok": True, "action": "pump_fill",
            "litres_to_fill": _shown2(litres),
            "minutes": _shown2(minutes),
            "units": None if units is None else _shown2(units),
            "cost": None if cost is None else float(cost),
            "output": shown + ".",
            "note": "At the flow you entered. A real pump's "
                    "flow falls as the height (head) it "
                    "lifts against grows, and with narrow "
                    "pipes and low voltage, so filling "
                    "usually takes longer. The percent is "
                    "the share of the tank's volume, as "
                    "entered."}


def _bus_pass(text: str) -> dict:
    """Bus pass versus daily tickets (P34).

    "bus ₹30 a trip, 2 trips a day, 22 days, pass ₹900".
    Fare and pass price are entered; no fare feed is invented.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"bus\s+rs\s*{num}\s+a\s+trip\s*,\s*(\d+)\s+trips?"
        rf"\s+a\s+day\s*,\s*(\d+)\s+days?\s*,\s*pass\s+rs\s*"
        rf"{num}", raw)
    if not match:
        raise EverydayError(
            "Write it like: bus ₹30 a trip, 2 trips a day, "
            "22 days, pass ₹900.")
    fare = _money_in(match.group(1))
    trips_a_day = int(match.group(2))
    days = int(match.group(3))
    pass_price = _paise(_money_in(match.group(4)))
    if trips_a_day < 1 or trips_a_day > 50:
        raise EverydayError(
            "Enter the trips a day, above zero.")
    if days < 1 or days > 366:
        raise EverydayError("Enter the days, from 1 to 366.")
    trips = trips_a_day * days
    ticket_total = _paise(fare * trips)
    saving = ticket_total - pass_price
    break_even = -(-Fraction(pass_price) // Fraction(fare))
    cheaper = ("pass" if saving > 0
               else "tickets" if saving < 0 else "equal")
    if cheaper == "pass":
        verdict = (f"the pass saves ₹{_plain_number(saving)}")
    elif cheaper == "tickets":
        verdict = ("tickets are cheaper by "
                   f"₹{_plain_number(-saving)}")
    else:
        verdict = "both cost the same"
    return {"ok": True, "action": "bus_pass",
            "trips": trips,
            "ticket_total": float(ticket_total),
            "saving_with_pass": float(saving),
            "break_even_trips": int(break_even),
            "cheaper": cheaper,
            "output": (f"{trips} trip(s) in tickets cost "
                       f"₹{_plain_number(ticket_total)}; "
                       f"{verdict}. The pass pays for itself "
                       f"at {break_even} trip(s)."),
            "note": "From the fare, trips and pass price "
                    "you entered only. Pass validity, the "
                    "routes it covers and transfer rules "
                    "are the operator's — a pass that does "
                    "not cover your route saves nothing."}


def _auto_fare(text: str) -> dict:
    """Auto fare from the user's entered fare chart (P35).

    "auto ₹30 first 1.5 km, ₹15 per km, trip 7 km, waiting 10
    minutes at ₹2 a minute". The chart is the user's own —
    Sangam has no live fare and will not invent one.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"auto\s+rs\s*{num}\s+first\s+{num}\s*km\s*,"
        rf"\s*rs\s*{num}\s+per\s+km\s*,\s*trip\s+{num}\s*km"
        rf"(?:\s*,\s*waiting\s+{num}\s+minutes?\s+at\s+rs\s*"
        rf"{num}\s+a\s+minute)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: auto ₹30 first 1.5 km, ₹15 per "
            "km, trip 7 km, waiting 10 minutes at ₹2 a "
            "minute — the fare chart from the meter card or "
            "the driver, copied as entered.")
    base = _paise(_money_in(match.group(1)))
    first_km = _entered_decimal(match.group(2))
    per_km = _money_in(match.group(3))
    trip_km = _entered_decimal(match.group(4))
    if first_km <= 0 or first_km > 1000:
        raise EverydayError(
            "Enter the first distance the base fare covers, "
            "in km, above zero.")
    if trip_km <= 0 or trip_km > 100000:
        raise EverydayError(
            "Enter the trip distance in km, above zero.")
    extra_km = max(trip_km - first_km, type(trip_km)(0))
    distance_charge = _paise(extra_km * per_km)
    waiting_charge = None
    if match.group(5) is not None:
        minutes = _entered_decimal(match.group(5))
        if minutes <= 0 or minutes > 10080:
            raise EverydayError(
                "Enter the waiting minutes, above zero.")
        waiting_charge = _paise(minutes * _money_in(match.group(6)))
    total = base + distance_charge + (waiting_charge or 0)
    parts = [f"base fare ₹{_plain_number(base)}"]
    if extra_km:
        parts.append(
            f"{_plain_number(extra_km)} extra km "
            f"₹{_plain_number(distance_charge)}")
    if waiting_charge is not None:
        parts.append(f"waiting ₹{_plain_number(waiting_charge)}")
    return {"ok": True, "action": "auto_fare",
            "base_fare": float(base),
            "extra_km": _shown2(extra_km),
            "distance_charge": float(distance_charge),
            "waiting_charge": (None if waiting_charge is None
                               else float(waiting_charge)),
            "total": float(total),
            "output": (", ".join(parts)
                       + f" — fare ₹{_plain_number(total)}."),
            "note": "From the fare chart you entered only — "
                    "Sangam has no live fare. Night charges, "
                    "luggage, tolls and any rounding the "
                    "meter or app applies are not included; "
                    "match this against the meter or bill."}


def _parcel_charge(text: str) -> dict:
    """Parcel charge by weight slab (P35).

    "parcel 2.5 kg, ₹80 first 500 g, ₹40 each extra 500 g".
    Slab prices are the courier's entered prices; a part slab
    counts as a whole slab, as entered charts usually bill.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"parcel\s+{num}\s*(kg|g)\s*,\s*rs\s*{num}\s+first\s+"
        rf"{num}\s*(kg|g)\s*,\s*rs\s*{num}\s+each\s+extra\s+"
        rf"{num}\s*(kg|g)", raw)
    if not match:
        raise EverydayError(
            "Write it like: parcel 2.5 kg, ₹80 first 500 g, "
            "₹40 each extra 500 g — the courier's own slab "
            "prices, copied as entered.")

    def grams(value: str, unit_name: str):
        amount = _entered_decimal(value)
        return amount * 1000 if unit_name == "kg" else amount

    weight_g = grams(match.group(1), match.group(2))
    first_g = grams(match.group(4), match.group(5))
    extra_g = grams(match.group(7), match.group(8))
    if weight_g <= 0 or weight_g > 10000000:
        raise EverydayError(
            "Enter the parcel weight, above zero.")
    if first_g <= 0 or extra_g <= 0:
        raise EverydayError(
            "Enter the slab weight, above zero.")
    if first_g != extra_g:
        raise EverydayError(
            "The first slab and each extra slab are "
            "different sizes here, so one slab count cannot "
            "price it. Enter the chart as the courier "
            "states it, with one slab size.")
    slabs = -(-Fraction(weight_g) // Fraction(first_g))
    if slabs > 100000:
        raise EverydayError(
            "That is over 100,000 slabs — check the weight "
            "and slab size.")
    total = _paise(_money_in(match.group(3))
                   + (slabs - 1) * _money_in(match.group(6)))
    return {"ok": True, "action": "parcel_charge",
            "slabs": int(slabs),
            "extra_slabs": int(slabs - 1),
            "total": float(total),
            "output": (f"{slabs} slab(s) of "
                       f"{_plain_number(first_g)} g — charge "
                       f"₹{_plain_number(total)}."),
            "note": "From the slab prices you entered only. "
                    "A part slab counts as a whole slab. "
                    "Volumetric (size-based) weight, fuel "
                    "surcharge, insurance, remote-area and "
                    "COD charges are not included unless "
                    "they are already in the prices entered."}


def _catering_plates(text: str) -> dict:
    """Catering plates with extra plates and advance (P35).

    "catering 200 plates, ₹350 a plate, extra 10%, advance
    ₹20000". Plate price is the caterer's entered price.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"catering\s+(\d+)\s+plates?\s*,\s*rs\s*{num}\s+a\s+"
        rf"plate(?:\s*,\s*extra\s+{num}\s*%)?"
        rf"(?:\s*,\s*advance\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: catering 200 plates, ₹350 a "
            "plate, extra 10%, advance ₹20000.")
    plates = int(match.group(1))
    if plates < 1 or plates > 1000000:
        raise EverydayError(
            "Enter how many plates, above zero.")
    extra_plates = 0
    if match.group(3) is not None:
        extra_percent = _entered_decimal(match.group(3))
        if extra_percent < 0 or extra_percent > 100:
            raise EverydayError(
                "Extra plates must be between 0 and 100 "
                "percent.")
        extra_plates = int(
            -(-Fraction(plates) * Fraction(extra_percent)
              // 100))
    total_plates = plates + extra_plates
    total = _paise(total_plates * _money_in(match.group(2)))
    advance = None
    balance = None
    if match.group(4) is not None:
        advance = _paise(_entered_decimal(match.group(4)))
        if advance < 0 or advance > 10 ** 12:
            raise EverydayError("Enter the advance amount.")
        if advance > total:
            raise EverydayError(
                f"The advance ₹{_plain_number(advance)} is "
                f"more than the ₹{_plain_number(total)} "
                "total here. Check the plates, price and "
                "advance.")
        balance = total - advance
    shown = (f"{total_plates} plate(s) in all"
             + (f" ({plates} + {extra_plates} extra)"
                if extra_plates else "")
             + f" — total ₹{_plain_number(total)}")
    if balance is not None:
        shown += (f", less advance ₹{_plain_number(advance)}"
                  f", balance ₹{_plain_number(balance)}")
    return {"ok": True, "action": "catering_plates",
            "plates": plates,
            "extra_plates": extra_plates,
            "total_plates": total_plates,
            "total": float(total),
            "advance": None if advance is None else float(advance),
            "balance": None if balance is None else float(balance),
            "output": shown + ".",
            "note": "From the plate price you entered only. "
                    "Extra plates round up to whole plates. "
                    "Menu items, tax, service charge, "
                    "transport, crockery and staff are not "
                    "included unless they are already in "
                    "the plate price entered."}


def _fees_instalments(text: str) -> dict:
    """Fees split into exact-paise instalments (P35).

    "fees ₹48000, 4 instalments, admission ₹5000" — admission
    is added to the first payment. Instalments sum exactly to
    the fees; the paise remainder rides on the first ones.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    # Admission rides at the end; parse it off first so both
    # instalment spellings share one grammar.
    admission = None
    admission_match = re.search(
        rf",\s*admission\s+rs\s*{num}$", raw)
    if admission_match:
        admission = _paise(
            _entered_decimal(admission_match.group(1)))
        raw = raw[:admission_match.start()]
    match = re.fullmatch(
        rf"fees\s+rs\s*{num}\s*,\s*(\d+)\s+"
        rf"instal(?:l)?ments?", raw)
    if not match:
        raise EverydayError(
            "Write it like: fees ₹48000, 4 instalments, "
            "admission ₹5000.")
    fees = _paise(_money_in(match.group(1)))
    count = int(match.group(2))
    if count < 1 or count > 60:
        raise EverydayError(
            "Enter the instalments, from 1 to 60.")
    if admission is not None and admission > 10 ** 12:
        raise EverydayError("Enter the admission amount.")
    total_paise = int(fees * 100)
    each, remainder = divmod(total_paise, count)
    instalments = [
        (each + (1 if index < remainder else 0)) / 100
        for index in range(count)]
    first_payment = _paise(instalments[0]) + (admission or 0)
    total = fees + (admission or 0)
    shown = (f"{count} instalment(s) of "
             f"₹{_plain_number(instalments[0])}"
             + ("" if len(set(instalments)) == 1 else
                f" then ₹{_plain_number(instalments[-1])}")
             + f" — fees ₹{_plain_number(fees)}")
    if admission is not None:
        shown += (f", first payment with admission "
                  f"₹{_plain_number(first_payment)}, total "
                  f"₹{_plain_number(total)}")
    return {"ok": True, "action": "fees_instalments",
            "instalments": instalments,
            "admission": (None if admission is None
                          else float(admission)),
            "first_payment": float(first_payment),
            "total": float(total),
            "output": shown + ".",
            "note": "From the fees you entered only; the "
                    "instalments add up to the fees exactly, "
                    "to the paisa. Due dates, late fees, "
                    "books, transport and any discount are "
                    "the school's or institute's — match "
                    "this against their fee slip."}


def _frame_moulding(text: str) -> dict:
    """Picture-frame moulding length and cost (P35, creative).

    "frame picture 12 inch x 18 inch, border 2 inch, ₹150 per
    foot, waste 10%". Border/waste optional in that order;
    units inch, cm, ft or m, mixed freely. Exact Fraction
    perimeter maths; the price per foot is entered.
    """
    from decimal import Decimal  # noqa: PLC0415
    from fractions import Fraction  # noqa: PLC0415

    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    unit = r"(ft|feet|inch|inches|in|cm|m|metres?|meters?)"
    match = re.fullmatch(
        rf"frame\s+picture\s+{num}\s*{unit}\s*x\s*{num}\s*{unit}"
        rf"(?:\s*,\s*border\s+{num}\s*{unit})?"
        rf"\s*,\s*rs\s*{num}\s+per\s+foot"
        rf"(?:\s*,\s*waste\s+{num}\s*%)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: frame picture 12 inch x 18 "
            "inch, border 2 inch, ₹150 per foot, waste 10%.")
    millimetres = {"ft": Fraction(1524, 5),
                   "feet": Fraction(1524, 5),
                   "inch": Fraction(127, 5),
                   "inches": Fraction(127, 5),
                   "in": Fraction(127, 5),
                   "cm": Fraction(10), "m": Fraction(1000),
                   "metre": Fraction(1000),
                   "metres": Fraction(1000),
                   "meter": Fraction(1000),
                   "meters": Fraction(1000)}

    def side(value: str, unit_name: str) -> Fraction:
        return (Fraction(value.replace(",", ""))
                * millimetres[unit_name])

    width = side(match.group(1), match.group(2))
    height = side(match.group(3), match.group(4))
    border = (side(match.group(5), match.group(6))
              if match.group(5) is not None else Fraction(0))
    if min(width, height) <= 0 or max(width, height) > 100000:
        raise EverydayError(
            "Enter the picture size, above zero.")
    if border < 0 or border > 10000:
        raise EverydayError(
            "Enter the border width, above zero.")
    outer_w = width + 2 * border
    outer_h = height + 2 * border
    perimeter_feet = (2 * (outer_w + outer_h)
                      / Fraction(1524, 5))
    waste_percent = (Fraction(0) if match.group(8) is None
                     else Fraction(
                         match.group(8).replace(",", "")))
    if waste_percent < 0 or waste_percent > 100:
        raise EverydayError(
            "Waste must be between 0 and 100 percent.")
    moulding_feet = perimeter_feet * (1 + waste_percent / 100)
    price = _money_in(match.group(7))
    cost = _paise(
        Decimal(moulding_feet.numerator)
        / Decimal(moulding_feet.denominator) * price)
    inch = Fraction(127, 5)
    return {"ok": True, "action": "frame_moulding",
            "outer_width_inch": _shown2(
                Decimal((outer_w / inch).numerator)
                / Decimal((outer_w / inch).denominator)),
            "outer_height_inch": _shown2(
                Decimal((outer_h / inch).numerator)
                / Decimal((outer_h / inch).denominator)),
            "perimeter_feet": _shown2(
                Decimal(perimeter_feet.numerator)
                / Decimal(perimeter_feet.denominator)),
            "moulding_feet": _shown2(
                Decimal(moulding_feet.numerator)
                / Decimal(moulding_feet.denominator)),
            "cost": float(cost),
            "output": (f"Outer size "
                       f"{_plain_number(float(outer_w / inch))} x "
                       f"{_plain_number(float(outer_h / inch))} "
                       f"inch; moulding about "
                       f"{_plain_number(float(moulding_feet))} "
                       f"foot with waste — "
                       f"₹{_plain_number(cost)}."),
            "note": "Perimeter of the outer size, plus the "
                    "waste you entered for mitre cuts and "
                    "mistakes. Glass, backing board, mount "
                    "board, hanging fittings and labour are "
                    "not included; measure the real picture "
                    "and moulding before cutting."}


def _timelapse(text: str) -> dict:
    """Timelapse frames, clip length and storage (P35, creative).

    "timelapse 2 hours, photo every 5 seconds, each photo 8
    MB, video 24 fps". Photo size and fps optional in that
    order. The first frame is taken at the start.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"timelapse\s+{num}\s+(hours?|minutes?)\s*,\s*photo\s+"
        rf"every\s+{num}\s+seconds?"
        rf"(?:\s*,\s*each\s+photo\s+{num}\s*mb)?"
        rf"(?:\s*,\s*video\s+{num}\s*fps)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: timelapse 2 hours, photo every "
            "5 seconds, each photo 8 MB, video 24 fps.")
    span = _entered_decimal(match.group(1))
    seconds = span * 3600 if match.group(2).startswith("hour") \
        else span * 60
    interval = _entered_decimal(match.group(3))
    if seconds <= 0 or seconds > 604800:
        raise EverydayError(
            "Enter the recording time, above zero and up "
            "to a week.")
    if interval <= 0:
        raise EverydayError(
            "Enter the seconds between photos, above zero.")
    if interval > seconds:
        raise EverydayError(
            "The gap between photos is longer than the "
            "whole recording, so only the first photo "
            "would be taken. Shorten the gap or record "
            "for longer.")
    frames = int(Fraction(seconds) // Fraction(interval)) + 1
    if frames > 10000000:
        raise EverydayError(
            "That is over 10,000,000 photos — check the "
            "time and gap.")
    clip_seconds = None
    if match.group(5) is not None:
        fps = _entered_decimal(match.group(5))
        if fps <= 0 or fps > 1000:
            raise EverydayError(
                "Enter the video frames a second (fps), "
                "above zero.")
        clip_seconds = _entered_decimal(str(frames)) / fps
    storage_mb = None
    storage_gb = None
    if match.group(4) is not None:
        photo_mb = _entered_decimal(match.group(4))
        if photo_mb <= 0 or photo_mb > 100000:
            raise EverydayError(
                "Enter each photo's size in MB, above zero.")
        storage_mb = photo_mb * frames
        storage_gb = storage_mb / 1000
    shown = f"{frames:,} photo(s)"
    if clip_seconds is not None:
        shown += (f", a clip of about "
                  f"{_plain_number(clip_seconds)} second(s)")
    if storage_mb is not None:
        shown += (f", using {_plain_number(storage_mb)} MB "
                  f"({_plain_number(storage_gb)} GB)")
    return {"ok": True, "action": "timelapse",
            "frames": frames,
            "clip_seconds": (None if clip_seconds is None
                             else _shown2(clip_seconds)),
            "storage_mb": (None if storage_mb is None
                           else _shown2(storage_mb)),
            "storage_gb": (None if storage_gb is None
                           else _shown2(storage_gb)),
            "output": shown + ".",
            "note": "Counts the first photo at the start, "
                    "then one every gap you entered. Real "
                    "photo sizes vary with the scene, and "
                    "the card or phone also needs room for "
                    "the finished video — keep spare space. "
                    "GB here is 1,000 MB, as card labels "
                    "state it."}


def _voiceover_time(text: str) -> dict:
    """Voiceover speaking time from an entered pace (P35, voice).

    "voiceover 900 words, 140 words a minute, 6 pauses of 2
    seconds". Pace is the speaker's own entered pace; Sangam
    does not decide how fast anyone should speak.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"voiceover\s+(\d+)\s+words?\s*,\s*{num}\s+words?\s+a\s+"
        rf"minute(?:\s*,\s*(\d+)\s+pauses?\s+of\s+{num}\s+"
        rf"seconds?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: voiceover 900 words, 140 words "
            "a minute, 6 pauses of 2 seconds — your own "
            "reading pace, timed from a rehearsal.")
    words = int(match.group(1))
    pace = _entered_decimal(match.group(2))
    if words < 1 or words > 10000000:
        raise EverydayError(
            "Enter how many words, above zero.")
    if pace < 40 or pace > 300:
        raise EverydayError(
            "That pace is outside 40 to 300 words a "
            "minute, so it is probably a typing slip. "
            "Time one minute of your own reading and "
            "enter that pace.")
    speaking = _entered_decimal(str(words)) / pace * 60
    pause_seconds = None
    if match.group(3) is not None:
        pauses = int(match.group(3))
        each = _entered_decimal(match.group(4))
        if pauses < 1 or pauses > 100000 or each <= 0 \
                or each > 3600:
            raise EverydayError(
                "Enter the pauses and their length, above "
                "zero.")
        pause_seconds = pauses * each
    total = speaking + (pause_seconds or 0)
    rounded = int(total + type(total)("0.5"))
    hours, rest = divmod(rounded, 3600)
    minutes, secs = divmod(rest, 60)
    shown = (f"{hours}:{minutes:02d}:{secs:02d}" if hours
             else f"{minutes}:{secs:02d}")
    return {"ok": True, "action": "voiceover_time",
            "speaking_seconds": _shown2(speaking),
            "pause_seconds": (None if pause_seconds is None
                              else _shown2(pause_seconds)),
            "total_seconds": _shown2(total),
            "shown": shown,
            "output": (f"About {shown} of speaking"
                       + (", pauses included"
                          if pause_seconds is not None else "")
                       + f" at {_plain_number(pace)} words a "
                         "minute."),
            "note": "From the pace you entered only. Real "
                    "reading speeds up and slows down, and "
                    "names, numbers and retakes add time — "
                    "rehearse once with a timer and enter "
                    "that pace for a closer estimate."}


def _chmod_calc(text: str) -> dict:  # noqa: PLR0912 — two spellings
    """Explain chmod permissions both ways (P35, code).

    "chmod 750", "chmod rwxr-x---", "chmod 4755". Read-only
    explanation only — nothing is changed on any file.
    """
    raw = " ".join((text or "").strip().lower().split())
    match = re.fullmatch(r"chmod\s+([0-7]{3,4}|[rwxst-]{9})", raw)
    if not match:
        raise EverydayError(
            "Write it like: chmod 750 or chmod rwxr-x--- "
            "(three or four digits 0-7, or nine letters). "
            "This only explains permissions; it does not "
            "change any file.")
    value = match.group(1)
    roles = ("owner", "group", "others")
    if value[0].isdigit():
        digits = [int(ch) for ch in value.rjust(4, "0")]
        special, perms = digits[0], digits[1:]
        letters = []
        for index, perm in enumerate(perms):
            letters.append("r" if perm & 4 else "-")
            letters.append("w" if perm & 2 else "-")
            execute = bool(perm & 1)
            if index < 2 and special & (4 >> index):
                letters.append("s" if execute else "S")
            elif index == 2 and special & 1:
                letters.append("t" if execute else "T")
            else:
                letters.append("x" if execute else "-")
        symbolic = "".join(letters)
        octal = value if len(value) == 4 else value
        if len(value) == 4 and value[0] == "0":
            octal = value[1:]
    else:
        symbolic = value
        pattern = (r"[r-][w-][xSs-][r-][w-][xSs-]"
                   r"[r-][w-][xTt-]")
        if not re.fullmatch(pattern, symbolic):
            raise EverydayError(
                "Those nine letters are not in permission "
                "order. Write it like: chmod rwxr-x--- — "
                "read, write, execute for owner, then "
                "group, then others, with - for none.")
        special = 0
        perms = []
        for index in range(3):
            chunk = symbolic[index * 3:index * 3 + 3]
            perm = ((4 if chunk[0] == "r" else 0)
                    + (2 if chunk[1] == "w" else 0)
                    + (1 if chunk[2] in "xst" else 0))
            perms.append(perm)
            if chunk[2] in "sS" and index < 2:
                special |= 4 >> index
            if chunk[2] in "tT" and index == 2:
                special |= 1
        octal = "".join(str(perm) for perm in perms)
        if special:
            octal = str(special) + octal

    def words(perm: int) -> str:
        names = [name for bit, name in
                 ((4, "read"), (2, "write"), (1, "execute"))
                 if perm & bit]
        return " and ".join(names) if names else "no access"

    described = {role: words(perm)
                 for role, perm in zip(roles, perms, strict=True)}
    return {"ok": True, "action": "chmod_calc",
            "octal": octal,
            "symbolic": symbolic,
            **described,
            "output": (f"{octal} is {symbolic}: owner can "
                       f"{described['owner']}, group can "
                       f"{described['group']}, others can "
                       f"{described['others']}."),
            "note": "This only explains the permission "
                    "letters and numbers; it does not change "
                    "any file. Who owns the file, access "
                    "lists (ACLs) and folder permissions "
                    "also decide real access."}


def _newspaper_bill(text: str) -> dict:
    """Monthly newspaper bill from entered prices (P36).

    "newspaper 26 regular days at ₹6, 4 sundays at ₹10,
    missed 2 regular days, delivery ₹50". Sunday, missed and
    delivery clauses optional in that order; missed days are
    regular days only, so the bill is never guessed.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"newspaper\s+(\d+)\s+regular\s+days?\s+at\s+rs\s*{num}"
        rf"(?:\s*,\s*(\d+)\s+sundays?\s+at\s+rs\s*{num})?"
        rf"(?:\s*,\s*missed\s+(\d+)\s+regular\s+days?)?"
        rf"(?:\s*,\s*delivery\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: newspaper 26 regular days at ₹6, "
            "4 sundays at ₹10, missed 2 regular days, "
            "delivery ₹50 — the vendor's own prices, copied "
            "as entered.")
    regular_days = int(match.group(1))
    if regular_days < 1 or regular_days > 366:
        raise EverydayError(
            "Enter the regular days, from 1 to 366.")
    missed = int(match.group(5)) if match.group(5) else 0
    if missed > regular_days:
        raise EverydayError(
            f"Missed {missed} regular days is more than the "
            f"{regular_days} regular days entered. Check "
            "both numbers.")
    billed = regular_days - missed
    regular_charge = _paise(billed * _money_in(match.group(2)))
    sunday_days = None
    sunday_charge = None
    if match.group(3) is not None:
        sunday_days = int(match.group(3))
        if sunday_days < 1 or sunday_days > 60:
            raise EverydayError(
                "Enter the Sundays, from 1 to 60.")
        sunday_charge = _paise(
            sunday_days * _money_in(match.group(4)))
    delivery = None
    if match.group(6) is not None:
        delivery = _paise(_entered_decimal(match.group(6)))
        if delivery < 0 or delivery > 10 ** 9:
            raise EverydayError("Enter the delivery charge.")
    total = regular_charge + (sunday_charge or 0) \
        + (delivery or 0)
    parts = [f"{billed} regular day(s) "
             f"₹{_plain_number(regular_charge)}"]
    if sunday_charge is not None:
        parts.append(f"{sunday_days} Sunday(s) "
                     f"₹{_plain_number(sunday_charge)}")
    if delivery is not None:
        parts.append(f"delivery ₹{_plain_number(delivery)}")
    return {"ok": True, "action": "newspaper_bill",
            "regular_days": regular_days,
            "missed_regular_days": missed,
            "billed_regular_days": billed,
            "regular_charge": float(regular_charge),
            "sunday_days": sunday_days,
            "sunday_charge": (None if sunday_charge is None
                              else float(sunday_charge)),
            "delivery": (None if delivery is None
                         else float(delivery)),
            "total": float(total),
            "output": (", ".join(parts)
                       + f" — bill ₹{_plain_number(total)}."),
            "note": "From the prices you entered only. "
                    "Holidays, special editions, a missed "
                    "Sunday and any old balance are the "
                    "vendor's bill — match this against it."}


def _parking_charge(text: str) -> dict:
    """Parking charge with part-hour and daily cap (P36).

    "parking 5 hours, ₹40 first 2 hours, ₹20 each extra
    hour, daily cap ₹150". A part extra hour counts as a
    whole extra hour; past 24 hours each day starts again
    at the first-hours price, capped per day if entered.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"parking\s+{num}\s+hours?\s*,\s*rs\s*{num}\s+first\s+"
        rf"{num}\s+hours?\s*,\s*rs\s*{num}\s+each\s+extra\s+"
        rf"hour(?:\s*,\s*daily\s+cap\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: parking 5 hours, ₹40 first 2 "
            "hours, ₹20 each extra hour, daily cap ₹150 — "
            "the board's own prices, copied as entered.")
    hours = _entered_decimal(match.group(1))
    first_price = _money_in(match.group(2))
    first_hours = _entered_decimal(match.group(3))
    extra_price = _money_in(match.group(4))
    if hours <= 0 or hours > 720:
        raise EverydayError(
            "Enter the parked hours, above zero and up "
            "to 720 (30 days).")
    if first_hours <= 0 or first_hours > 24:
        raise EverydayError(
            "Enter the first hours the flat price covers, "
            "above zero and up to 24.")
    cap = None
    if match.group(5) is not None:
        cap = _paise(_money_in(match.group(5)))
    days = int(-(-Fraction(hours) // 24))
    extra_hours = 0
    uncapped = _paise(0)
    total = _paise(0)
    left = hours
    while left > 0:
        block = min(left, type(left)(24))
        extra = 0
        if block > first_hours:
            extra = int(-(-Fraction(block - first_hours) // 1))
        extra_hours += extra
        block_charge = _paise(first_price + extra * extra_price)
        uncapped += block_charge
        total += min(block_charge, cap) if cap is not None \
            else block_charge
        left -= block
    shown = f"Parking ₹{_plain_number(total)}"
    if cap is not None and total < uncapped:
        shown += (f" (daily cap applied; without it "
                  f"₹{_plain_number(uncapped)})")
    return {"ok": True, "action": "parking_charge",
            "hours": _shown2(hours),
            "days": days,
            "extra_hours": extra_hours,
            "uncapped": float(uncapped),
            "daily_cap": None if cap is None else float(cap),
            "total": float(total),
            "output": shown + ".",
            "note": "From the prices you entered only, with "
                    "a part extra hour counted as a whole "
                    "extra hour. Grace minutes, lost-ticket "
                    "fees, taxes and how the operator rounds "
                    "entry and exit times are not included; "
                    "match this against the receipt."}


def _cricket_run_rate(text: str) -> dict:  # noqa: PLR0912 — score table
    """Cricket current and required run rate (P36).

    "cricket score 180 for 3, overs 32.3 of 50, target 287".
    Overs use cricket notation: 32.3 is 32 overs and 3
    balls, never 32.3 decimal overs.
    """
    from fractions import Fraction  # noqa: PLC0415

    raw = _entered_raw(text)
    match = re.fullmatch(
        r"cricket\s+score\s+(\d+)\s+for\s+(\d+)\s*,\s*overs\s+"
        r"(\d+)(?:\.(\d))?(?:\s+of\s+(\d+))?"
        r"(?:\s*,\s*target\s+(\d+))?", raw)
    if not match:
        raise EverydayError(
            "Write it like: cricket score 180 for 3, overs "
            "32.3 of 50, target 287 — 32.3 means 32 overs "
            "and 3 balls.")
    score = int(match.group(1))
    wickets = int(match.group(2))
    ball_digit = int(match.group(4)) if match.group(4) else 0
    if score > 10000:
        raise EverydayError("Enter the score, up to 10000.")
    if wickets > 10:
        raise EverydayError(
            "Wickets down run from 0 to 10 — check the "
            "score line.")
    if ball_digit > 5:
        raise EverydayError(
            f"Overs {match.group(3)}.{ball_digit} is not a "
            "real over: the number after the dot is balls, "
            "0 to 5. Write 32.3 for 32 overs and 3 balls.")
    balls_bowled = int(match.group(3)) * 6 + ball_digit
    total_overs = (int(match.group(5))
                   if match.group(5) else None)
    target = int(match.group(6)) if match.group(6) else None
    if total_overs is not None and not 1 <= total_overs <= 1000:
        raise EverydayError(
            "Enter the total overs, from 1 to 1000.")
    if total_overs is not None \
            and balls_bowled > total_overs * 6:
        raise EverydayError(
            "More balls bowled than the total overs allow. "
            "Check the overs entered.")
    if target is not None and total_overs is None:
        raise EverydayError(
            "A required run rate needs the total overs: "
            "write overs 32.3 of 50, target 287.")
    if target is not None and score >= target:
        raise EverydayError(
            f"The score {score} has already reached the "
            f"target {target} entered. Check both numbers.")
    from decimal import Decimal  # noqa: PLC0415

    def rate_shown(rate):
        exact = Decimal(rate.numerator) / rate.denominator
        return _shown2(exact)

    current = (Fraction(score * 6, balls_bowled)
               if balls_bowled else None)
    balls_left = (total_overs * 6 - balls_bowled
                  if total_overs is not None else None)
    runs_needed = target - score if target is not None else None
    required = None
    if runs_needed is not None and balls_left \
            and wickets < 10:
        required = Fraction(runs_needed * 6, balls_left)
    parts = []
    if current is not None:
        parts.append(
            f"scoring at {_plain_number(rate_shown(current))} "
            "an over")
    if runs_needed is not None:
        parts.append(f"{runs_needed} run(s) needed from "
                     f"{balls_left} ball(s), "
                     f"{10 - wickets} wicket(s) in hand")
    if required is not None:
        parts.append(
            f"required {_plain_number(rate_shown(required))} "
            "an over")
    elif runs_needed is not None and not balls_left:
        parts.append("no balls left")
    elif runs_needed is not None and wickets >= 10:
        parts.append("all out, so no required rate")
    return {"ok": True, "action": "cricket_run_rate",
            "score": score,
            "wickets": wickets,
            "wickets_left": 10 - wickets,
            "balls_bowled": balls_bowled,
            "balls_left": balls_left,
            "runs_needed": runs_needed,
            "current_run_rate": (None if current is None
                                 else rate_shown(current)),
            "required_run_rate": (None if required is None
                                  else rate_shown(required)),
            "output": ", ".join(parts) + ".",
            "note": "Plain arithmetic on the score entered. "
                    "Rain rules (such as DLS), revised "
                    "targets, penalties and super overs are "
                    "not modelled — the official scorecard "
                    "governs the match."}


# GSM-7 (plain SMS) alphabets: extension characters take two
# units each; anything outside both makes the message unicode.
_GSM_BASIC = (
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./"
    "0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿"
    "abcdefghijklmnopqrstuvwxyzäöñüà")
_GSM_EXTENSION = "^{}\\[~]|€\f"


def _sms_segments(text: str) -> dict:
    """SMS segment count, plain or unicode (P36).

    "sms: your message" or "sms ₹0.25 each: your message".
    Plain (GSM-7) text fits 160 units in one segment, then
    153 a segment; unicode text (Hindi, emoji) fits 70,
    then 67. The message itself is counted, never stored.
    """
    match = re.match(
        r"sms(?:\s+(?:₹|rs\.?)\s*([\d,]+(?:\.\d+)?)\s+each)?"
        r"\s*:\s?(.*)$", (text or "").strip("\r\n"),
        re.IGNORECASE | re.DOTALL)
    if not match or not match.group(2).strip():
        raise EverydayError(
            "Write it like: sms: your message — or sms "
            "₹0.25 each: your message, with your operator's "
            "price a segment.")
    message = match.group(2)
    if len(message) > 100000:
        raise EverydayError(
            "That message is over 100,000 characters — "
            "check what was pasted.")
    if all(ch in _GSM_BASIC or ch in _GSM_EXTENSION
           for ch in message):
        encoding = "plain"
        units = sum(2 if ch in _GSM_EXTENSION else 1
                    for ch in message)
        single, multi = 160, 153
    else:
        encoding = "unicode"
        units = len(message.encode("utf-16-be")) // 2
        single, multi = 70, 67
    segments = 1 if units <= single else -(-units // multi)
    cost = None
    if match.group(1) is not None:
        rate = _entered_decimal(match.group(1))
        if rate < 0 or rate > 10000:
            raise EverydayError(
                "Enter the price a segment, as charged.")
        cost = _paise(rate * segments)
    shown = (f"{segments} SMS segment(s), "
             f"{'plain text' if encoding == 'plain' else 'unicode text'}"
             f" ({units} unit(s), "
             f"{single if segments == 1 else multi} a segment)")
    if cost is not None:
        shown += f" — ₹{_plain_number(cost)}"
    return {"ok": True, "action": "sms_segments",
            "encoding": encoding,
            "characters": len(message),
            "units": units,
            "segments": segments,
            "per_segment_limit": single if segments == 1
            else multi,
            "cost": None if cost is None else float(cost),
            "output": shown + ".",
            "note": "Hindi and other non-plain letters, and "
                    "emoji, make the whole message unicode, "
                    "which fits fewer characters a segment. "
                    "Your operator's counting, template "
                    "rules and taxes govern the real bill; "
                    "the price here is only the one entered."}


def _candle_batch(text: str) -> dict:
    """Candle wax and fragrance for a batch (P36, creative).

    "candles 12 jars, 200 g wax each, fragrance 8%, wax
    ₹450 per kg, fragrance ₹1200 per kg". Fragrance percent
    is of the wax weight, as entered recipes state it.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"candles?\s+(\d+)\s+jars?\s*,\s*{num}\s*g\s+wax\s+each"
        rf"(?:\s*,\s*fragrance\s+{num}\s*%)?"
        rf"(?:\s*,\s*wax\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*fragrance\s+rs\s*{num}\s+per\s+kg)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: candles 12 jars, 200 g wax "
            "each, fragrance 8%, wax ₹450 per kg, fragrance "
            "₹1200 per kg.")
    jars = int(match.group(1))
    wax_each_g = _entered_decimal(match.group(2))
    if jars < 1 or jars > 100000:
        raise EverydayError("Enter how many jars, above zero.")
    if wax_each_g <= 0 or wax_each_g > 100000:
        raise EverydayError(
            "Enter the wax a jar in grams, above zero.")
    if match.group(5) is not None and match.group(3) is None:
        raise EverydayError(
            "A fragrance price needs the fragrance percent "
            "first: fragrance 8%, then its price per kg.")
    wax_g = wax_each_g * jars
    wax_kg = wax_g / 1000
    fragrance_g = None
    if match.group(3) is not None:
        percent = _entered_decimal(match.group(3))
        if percent <= 0 or percent > 50:
            raise EverydayError(
                "That fragrance percent looks like a typing "
                "slip — enter the percent from your recipe, "
                "up to 50. Your wax and fragrance supplier's "
                "own limit governs what is safe to pour.")
        fragrance_g = wax_g * percent / 100
    wax_cost = None
    if match.group(4) is not None:
        wax_cost = _paise(wax_kg * _money_in(match.group(4)))
    fragrance_cost = None
    if match.group(5) is not None:
        fragrance_cost = _paise(
            fragrance_g / 1000 * _money_in(match.group(5)))
    total = None
    per_candle = None
    if wax_cost is not None and (fragrance_g is None
                                 or fragrance_cost is not None):
        total = wax_cost + (fragrance_cost or 0)
        per_candle = _paise(total / jars)
    parts = [f"{_plain_number(wax_kg)} kg wax for {jars} jar(s)"]
    if fragrance_g is not None:
        parts.append(f"{_plain_number(fragrance_g)} g fragrance")
    if total is not None:
        parts.append(f"₹{_plain_number(total)} in all, "
                     f"₹{_plain_number(per_candle)} a candle")
    return {"ok": True, "action": "candle_batch",
            "jars": jars,
            "wax_kg": float(wax_kg),
            "fragrance_g": (None if fragrance_g is None
                            else _shown2(fragrance_g)),
            "wax_cost": (None if wax_cost is None
                         else float(wax_cost)),
            "fragrance_cost": (None if fragrance_cost is None
                               else float(fragrance_cost)),
            "total": None if total is None else float(total),
            "per_candle": (None if per_candle is None
                           else float(per_candle)),
            "output": ", ".join(parts) + ".",
            "note": "Fragrance percent is of the wax weight. "
                    "Follow your wax and fragrance supplier's "
                    "limits and test-burn one candle first — "
                    "this arithmetic does not approve a "
                    "recipe. Jars, wicks, dye, labels and "
                    "spillage are not included."}


def _baker_hydration(text: str) -> dict:  # noqa: PLR0912 — two shapes
    """Baker's percentages, both ways (P36, creative).

    "bread flour 500 g, water 350 g, salt 10 g, yeast 5 g"
    gives hydration 70%; "bread dough 1000 g, hydration
    70%, salt 2%, yeast 1%" splits a wanted dough weight.
    Every percent is of the flour weight.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    forward = re.fullmatch(
        rf"bread\s+flour\s+{num}\s*g\s*,\s*water\s+{num}\s*g"
        rf"(?:\s*,\s*salt\s+{num}\s*g)?"
        rf"(?:\s*,\s*yeast\s+{num}\s*g)?", raw)
    reverse = re.fullmatch(
        rf"bread\s+dough\s+{num}\s*g\s*,\s*hydration\s+"
        rf"{num}\s*%(?:\s*,\s*salt\s+{num}\s*%)?"
        rf"(?:\s*,\s*yeast\s+{num}\s*%)?", raw)
    if not forward and not reverse:
        raise EverydayError(
            "Write it like: bread flour 500 g, water 350 g, "
            "salt 10 g, yeast 5 g — or bread dough 1000 g, "
            "hydration 70%, salt 2%, yeast 1%.")
    if forward:
        flour = _entered_decimal(forward.group(1))
        water = _entered_decimal(forward.group(2))
        salt = (_entered_decimal(forward.group(3))
                if forward.group(3) else None)
        yeast = (_entered_decimal(forward.group(4))
                 if forward.group(4) else None)
        if flour <= 0 or flour > 1000000:
            raise EverydayError(
                "Enter the flour in grams, above zero.")
        if water <= 0 or water > 1000000:
            raise EverydayError(
                "Enter the water in grams, above zero.")
        for value, name in ((salt, "salt"), (yeast, "yeast")):
            if value is not None and not 0 < value <= 100000:
                raise EverydayError(
                    f"Enter the {name} in grams, above zero.")
        hydration = water / flour * 100
        salt_percent = salt / flour * 100 if salt else None
        yeast_percent = yeast / flour * 100 if yeast else None
        dough = flour + water + (salt or 0) + (yeast or 0)
    else:
        dough = _entered_decimal(reverse.group(1))
        hydration = _entered_decimal(reverse.group(2))
        salt_percent = (_entered_decimal(reverse.group(3))
                        if reverse.group(3) else None)
        yeast_percent = (_entered_decimal(reverse.group(4))
                         if reverse.group(4) else None)
        if dough <= 0 or dough > 10000000:
            raise EverydayError(
                "Enter the dough weight in grams, above zero.")
        if hydration <= 0 or hydration > 200:
            raise EverydayError(
                "That hydration looks like a typing slip — "
                "enter the water as a percent of the flour, "
                "up to 200.")
        for value, name in ((salt_percent, "salt"),
                            (yeast_percent, "yeast")):
            if value is not None and not 0 < value <= 10:
                raise EverydayError(
                    f"That {name} percent looks like a "
                    "typing slip — enter it as a percent of "
                    "the flour, up to 10.")
        parts_total = 100 + hydration + (salt_percent or 0) \
            + (yeast_percent or 0)
        flour = dough * 100 / parts_total
        water = flour * hydration / 100
        salt = (flour * salt_percent / 100
                if salt_percent else None)
        yeast = (flour * yeast_percent / 100
                 if yeast_percent else None)
    shown = (f"Hydration {_plain_number(_shown2(hydration))}%"
             f" — flour {_plain_number(_shown2(flour))} g, "
             f"water {_plain_number(_shown2(water))} g")
    if salt is not None:
        shown += (f", salt {_plain_number(_shown2(salt))} g "
                  f"({_plain_number(_shown2(salt_percent))}%)")
    if yeast is not None:
        shown += (f", yeast {_plain_number(_shown2(yeast))} g "
                  f"({_plain_number(_shown2(yeast_percent))}%)")
    shown += f", dough {_plain_number(_shown2(dough))} g"
    return {"ok": True, "action": "baker_hydration",
            "flour_g": _shown2(flour),
            "water_g": _shown2(water),
            "salt_g": None if salt is None else _shown2(salt),
            "yeast_g": None if yeast is None else _shown2(yeast),
            "hydration_percent": _shown2(hydration),
            "salt_percent": (None if salt_percent is None
                             else _shown2(salt_percent)),
            "yeast_percent": (None if yeast_percent is None
                              else _shown2(yeast_percent)),
            "dough_g": _shown2(dough),
            "output": shown + ".",
            "note": "Every percent is of the flour weight, "
                    "as baker's percentages work. Flours "
                    "drink different amounts of water and "
                    "your recipe governs the dough — this "
                    "is arithmetic, not baking advice. "
                    "Gram figures are rounded to two places."}


def _slow_motion(text: str) -> dict:
    """Slow-motion playback time (P36, creative video).

    "slow motion 10 seconds at 240 fps, play at 24 fps", or
    by frames: "slow motion 960 frames at 120 fps, play at
    30 fps". Playback must be slower than recording.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"slow\s+motion\s+{num}\s+(seconds?|minutes?|frames?)"
        rf"\s+at\s+{num}\s*fps\s*,\s*play\s+at\s+{num}\s*fps",
        raw)
    if not match:
        raise EverydayError(
            "Write it like: slow motion 10 seconds at 240 "
            "fps, play at 24 fps — or slow motion 960 "
            "frames at 120 fps, play at 30 fps.")
    amount = _entered_decimal(match.group(1))
    unit = match.group(2)
    record_fps = _entered_decimal(match.group(3))
    play_fps = _entered_decimal(match.group(4))
    if record_fps <= 0 or record_fps > 10000 \
            or play_fps <= 0 or play_fps > 10000:
        raise EverydayError(
            "Enter both frame rates (fps), above zero.")
    if play_fps >= record_fps:
        raise EverydayError(
            "Playing at the same speed or faster is not "
            "slow motion. The play rate must be lower than "
            "the recording rate — check both numbers.")
    if unit.startswith("frame"):
        if amount != int(amount) or amount < 1 \
                or amount > 1000000000:
            raise EverydayError(
                "Enter whole frames, above zero.")
        frames = amount
    else:
        seconds = amount * 60 if unit.startswith("minute") \
            else amount
        if seconds <= 0 or seconds > 86400:
            raise EverydayError(
                "Enter the recorded time, above zero and "
                "up to a day.")
        frames = seconds * record_fps
    recorded = frames / record_fps
    playback = frames / play_fps
    slowdown = record_fps / play_fps
    rounded = int(playback + type(playback)("0.5"))
    hours, rest = divmod(rounded, 3600)
    minutes, secs = divmod(rest, 60)
    shown_time = (f"{hours}:{minutes:02d}:{secs:02d}" if hours
                  else f"{minutes}:{secs:02d}")
    frames_shown = int(frames) if frames == int(frames) \
        else _shown2(frames)
    return {"ok": True, "action": "slow_motion",
            "frames": frames_shown,
            "recorded_seconds": _shown2(recorded),
            "playback_seconds": _shown2(playback),
            "shown": shown_time,
            "slowdown": _shown2(slowdown),
            "output": (f"{_plain_number(frames_shown)} frame(s) "
                       f"play for {shown_time}, "
                       f"{_plain_number(_shown2(slowdown))}x "
                       "slower than recorded."),
            "note": "From the frame rates entered only. "
                    "Dropped frames, variable frame rate "
                    "phone video, shutter blur and sound "
                    "are not modelled — the editor's "
                    "timeline governs the real clip."}


def _subnet_calc(text: str) -> dict:
    """IPv4 subnet facts, explained read-only (P36, code).

    "subnet 192.168.1.10/24" or with a mask: "subnet
    10.0.0.5 255.255.255.128". Nothing is changed anywhere.
    """
    import ipaddress  # noqa: PLC0415

    raw = " ".join((text or "").strip().lower().split())
    if ":" in raw:
        raise EverydayError(
            "This tool explains IPv4 addresses like "
            "192.168.1.10/24. That looks like an IPv6 "
            "address, which it does not work out.")
    match = re.fullmatch(
        r"subnet\s+(\d+\.\d+\.\d+\.\d+)"
        r"(?:/(\d+)|(\s+\d+\.\d+\.\d+\.\d+))", raw)
    if not match:
        raise EverydayError(
            "Write it like: subnet 192.168.1.10/24 — or "
            "subnet 10.0.0.5 255.255.255.128 with the mask.")
    address = match.group(1)
    if match.group(2) is not None and int(match.group(2)) > 32:
        raise EverydayError(
            "The number after the slash runs from 0 to 32 "
            "for IPv4. Check the address entered.")
    try:
        if match.group(2) is not None:
            prefix = int(match.group(2))
            network = ipaddress.IPv4Network(
                (address, prefix), strict=False)
        else:
            mask = match.group(3).strip()
            network = ipaddress.IPv4Network(
                f"{address}/{mask}", strict=False)
            prefix = network.prefixlen
    except ValueError:
        raise EverydayError(
            "That is not a usable IPv4 address and mask. "
            "Write it like: subnet 192.168.1.10/24, with "
            "each part from 0 to 255.") from None
    total = network.num_addresses
    if prefix == 32:
        usable = 1
        first = last = network.network_address
    elif prefix == 31:
        usable = 2
        first = network.network_address
        last = network.broadcast_address
    else:
        usable = total - 2
        first = network.network_address + 1
        last = network.broadcast_address - 1
    wildcard = ipaddress.IPv4Address(
        int(network.hostmask))
    return {"ok": True, "action": "subnet_calc",
            "address": address,
            "prefix": prefix,
            "netmask": str(network.netmask),
            "wildcard": str(wildcard),
            "network": str(network.network_address),
            "broadcast": str(network.broadcast_address),
            "total_addresses": total,
            "usable_addresses": usable,
            "first_usable": str(first),
            "last_usable": str(last),
            "output": (f"{network.network_address}/{prefix}: "
                       f"{total:,} address(es), {usable:,} "
                       f"usable, {first} to {last}, mask "
                       f"{network.netmask}, broadcast "
                       f"{network.broadcast_address}."),
            "note": "Explanation only — nothing is changed. "
                    "The network and broadcast addresses "
                    "are reserved, except a /31 link between "
                    "two routers and a /32 single host. "
                    "Which addresses your router hands out "
                    "is its own setting."}


def _tiffin_bill(text: str) -> dict:
    """Monthly tiffin/mess bill (P37, everyday).

    "tiffin 26 days, 2 meals a day at ₹70, skipped 3 meals,
    delivery ₹300". Skipped meals are counted in meals, so
    which days were skipped is never guessed.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"tiffin\s+(\d+)\s+days?\s*,\s*(\d+)\s+meals?\s+a\s+day"
        rf"\s+at\s+rs\s*{num}"
        rf"(?:\s*,\s*skipped\s+(\d+)\s+meals?)?"
        rf"(?:\s*,\s*delivery\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: tiffin 26 days, 2 meals a day at "
            "₹70, skipped 3 meals, delivery ₹300.")
    days = int(match.group(1))
    meals_a_day = int(match.group(2))
    if days < 1 or days > 366:
        raise EverydayError("Enter the days, above zero.")
    if meals_a_day < 1 or meals_a_day > 6:
        raise EverydayError(
            "That meals-a-day count looks like a typing "
            "slip — enter 1 to 6.")
    price = _money_in(match.group(3))
    meals_total = days * meals_a_day
    skipped = int(match.group(4)) if match.group(4) else 0
    if skipped > meals_total:
        raise EverydayError(
            f"Skipped meals ({skipped}) are more than the "
            f"meals entered ({meals_total}) — check both "
            "numbers.")
    meals_billed = meals_total - skipped
    meals_charge = _paise(meals_billed * price)
    delivery = (_paise(_money_in(match.group(5)))
                if match.group(5) else None)
    total = meals_charge + (delivery or 0)
    return {"ok": True, "action": "tiffin_bill",
            "days": days, "meals_a_day": meals_a_day,
            "meals_total": meals_total,
            "skipped_meals": skipped,
            "meals_billed": meals_billed,
            "meals_charge": float(meals_charge),
            "delivery": (None if delivery is None
                         else float(delivery)),
            "total": float(total),
            "output": (f"{meals_billed} meal(s) billed of "
                       f"{meals_total}, "
                       f"₹{_plain_number(meals_charge)}"
                       + (f" + delivery "
                          f"₹{_plain_number(delivery)}"
                          if delivery is not None else "")
                       + f" = ₹{_plain_number(total)}."),
            "note": "From the days, meals and price entered. "
                    "Whether skipped meals are charged, "
                    "holiday closures, extras and old balance "
                    "are the mess or tiffin service's own "
                    "rules — match their bill."}


def _coffee_brew(text: str) -> dict:
    """Coffee-to-water ratio, both ways (P37, creative).

    "coffee 500 ml water, ratio 1:15" gives the coffee in
    grams; "coffee 30 g, ratio 1:15" gives the water in ml.
    The ratio is coffee : water, as entered.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    by_water = re.fullmatch(
        rf"coffee\s+{num}\s*ml\s+water\s*,\s*ratio\s+"
        rf"{num}\s*:\s*{num}", raw)
    by_coffee = re.fullmatch(
        rf"coffee\s+{num}\s*g\s*,\s*ratio\s+{num}\s*:\s*{num}",
        raw)
    if not by_water and not by_coffee:
        raise EverydayError(
            "Write it like: coffee 500 ml water, ratio 1:15 "
            "— or coffee 30 g, ratio 1:15. The ratio is "
            "coffee to water.")
    match = by_water or by_coffee
    amount = _entered_decimal(match.group(1))
    coffee_part = _entered_decimal(match.group(2))
    water_part = _entered_decimal(match.group(3))
    if amount <= 0 or amount > 1000000:
        raise EverydayError("Enter the amount, above zero.")
    if coffee_part <= 0 or coffee_part > 10 \
            or water_part <= 0 or water_part > 100:
        raise EverydayError(
            "That ratio looks like a typing slip — write "
            "it coffee to water, like 1:15.")
    if by_water:
        water_ml = amount
        coffee_g = water_ml * coffee_part / water_part
    else:
        coffee_g = amount
        water_ml = coffee_g * water_part / coffee_part
    return {"ok": True, "action": "coffee_brew",
            "coffee_g": _shown2(coffee_g),
            "water_ml": _shown2(water_ml),
            "output": (f"{_plain_number(_shown2(coffee_g))} g "
                       f"coffee to "
                       f"{_plain_number(_shown2(water_ml))} ml "
                       "water."),
            "note": "From the ratio entered (1 ml of water "
                    "weighs about 1 g). Grind, water "
                    "temperature and your own taste govern "
                    "the cup — this is ratio arithmetic, "
                    "not a recipe. Figures are rounded to "
                    "two places."}


def _resin_mix(text: str) -> dict:
    """Resin and hardener split by ratio (P37, creative).

    "resin 600 ml total, ratio 2:1, resin ₹900 per litre,
    hardener ₹1100 per litre", or by weight in grams with
    per-kg prices. A price in the other basis is refused:
    converting needs a density Sangam does not know.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"resin\s+{num}\s*(ml|g)\s+total\s*,\s*ratio\s+"
        rf"{num}\s*:\s*{num}"
        rf"(?:\s*,\s*resin\s+rs\s*{num}\s+per\s+(litre|kg))?"
        rf"(?:\s*,\s*hardener\s+rs\s*{num}\s+per\s+"
        rf"(litre|kg))?", raw)
    if not match:
        raise EverydayError(
            "Write it like: resin 600 ml total, ratio 2:1, "
            "resin ₹900 per litre, hardener ₹1100 per "
            "litre — or resin 600 g total, ratio 2:1 with "
            "per-kg prices.")
    total_amount = _entered_decimal(match.group(1))
    unit = match.group(2)
    resin_part = _entered_decimal(match.group(3))
    hardener_part = _entered_decimal(match.group(4))
    if total_amount <= 0 or total_amount > 10000000:
        raise EverydayError(
            "Enter the total mix, above zero.")
    if resin_part <= 0 or resin_part > 100 \
            or hardener_part <= 0 or hardener_part > 100:
        raise EverydayError(
            "That ratio looks like a typing slip — write "
            "it resin to hardener, like 2:1, from the "
            "label.")
    want_price_unit = "litre" if unit == "ml" else "kg"
    for price_unit, name in ((match.group(6), "resin"),
                             (match.group(8), "hardener")):
        if price_unit is not None \
                and price_unit != want_price_unit:
            raise EverydayError(
                f"The mix is in {unit} but the {name} price "
                f"is per {price_unit}. Sangam will not "
                "convert with a guessed density — enter "
                f"the mix and prices in one basis "
                f"({unit} with per-{want_price_unit} "
                "prices).")
    parts = resin_part + hardener_part
    resin_amount = total_amount * resin_part / parts
    hardener_amount = total_amount * hardener_part / parts
    resin_cost = hardener_cost = total = None
    if match.group(5) is not None:
        resin_cost = _paise(
            resin_amount / 1000 * _money_in(match.group(5)))
    if match.group(7) is not None:
        hardener_cost = _paise(
            hardener_amount / 1000
            * _money_in(match.group(7)))
    if resin_cost is not None and hardener_cost is not None:
        total = resin_cost + hardener_cost
    shown = (f"Resin {_plain_number(_shown2(resin_amount))} "
             f"{unit}, hardener "
             f"{_plain_number(_shown2(hardener_amount))} "
             f"{unit}")
    if total is not None:
        shown += f", ₹{_plain_number(total)} in all"
    return {"ok": True, "action": "resin_mix",
            "unit": unit,
            "resin_amount": _shown2(resin_amount),
            "hardener_amount": _shown2(hardener_amount),
            "resin_cost": (None if resin_cost is None
                           else float(resin_cost)),
            "hardener_cost": (None if hardener_cost is None
                              else float(hardener_cost)),
            "total": None if total is None else float(total),
            "output": shown + ".",
            "note": "The label governs: some resins state "
                    "the ratio by weight and some by volume "
                    "— enter the basis your label states. "
                    "Temperature, cure time, pigment, "
                    "spillage and safety steps on the label "
                    "are not modelled or approved here."}


def _drip_irrigation(text: str) -> dict:
    """Drip emitter water a run (P37, everyday farm/garden).

    "drip 200 plants, 2 emitters each, 4 litres an hour
    each, run 45 minutes, tank 1000 litres". Tank optional.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"drip\s+(\d+)\s+plants?\s*,\s*(\d+)\s+emitters?\s+"
        rf"each\s*,\s*{num}\s+litres?\s+an\s+hour\s+each"
        rf"\s*,\s*run\s+{num}\s+minutes?"
        rf"(?:\s*,\s*tank\s+{num}\s+litres?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: drip 200 plants, 2 emitters "
            "each, 4 litres an hour each, run 45 minutes, "
            "tank 1000 litres.")
    plants = int(match.group(1))
    emitters = int(match.group(2))
    flow = _entered_decimal(match.group(3))
    minutes = _entered_decimal(match.group(4))
    if plants < 1 or plants > 10000000:
        raise EverydayError("Enter how many plants, above zero.")
    if emitters < 1 or emitters > 100:
        raise EverydayError(
            "Enter the emitters a plant, above zero.")
    if flow <= 0 or flow > 1000:
        raise EverydayError(
            "Enter an emitter's flow in litres an hour, "
            "above zero — it is printed on the emitter.")
    if minutes <= 0 or minutes > 1440:
        raise EverydayError(
            "Enter the run in minutes, above zero and up "
            "to a day.")
    per_plant = emitters * flow * minutes / 60
    total_litres = per_plant * plants
    tank_fills = None
    if match.group(5) is not None:
        tank = _entered_decimal(match.group(5))
        if tank <= 0 or tank > 100000000:
            raise EverydayError(
                "Enter the tank in litres, above zero.")
        tank_fills = math.ceil(total_litres / tank)
    shown = (f"{_plain_number(_shown2(per_plant))} litre(s) "
             f"a plant, "
             f"{_plain_number(_shown2(total_litres))} "
             "litre(s) in all")
    if tank_fills is not None:
        shown += f", {tank_fills} tank fill(s)"
    return {"ok": True, "action": "drip_irrigation",
            "plants": plants,
            "per_plant_litres": _shown2(per_plant),
            "total_litres": _shown2(total_litres),
            "tank_fills": tank_fills,
            "output": shown + ".",
            "note": "From the entered emitter flow and run "
                    "time. Real flow shifts with pressure, "
                    "height and clogged emitters, and how "
                    "much water a crop wants is the "
                    "farmer's call — this is arithmetic, "
                    "not watering advice."}


def _library_fine(text: str) -> dict:
    """Library late fine with grace and cap (P37, everyday).

    "library book 12 days late, ₹5 a day, grace 3 days,
    cap ₹200". Grace and cap optional, in that order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"library\s+book\s+(\d+)\s+days?\s+late\s*,\s*rs\s*"
        rf"{num}\s+a\s+day"
        rf"(?:\s*,\s*grace\s+(\d+)\s+days?)?"
        rf"(?:\s*,\s*cap\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: library book 12 days late, "
            "₹5 a day, grace 3 days, cap ₹200.")
    late = int(match.group(1))
    if late > 36500:
        raise EverydayError(
            "That days-late count looks like a typing "
            "slip — check it.")
    rate = _money_in(match.group(2))
    grace = int(match.group(3)) if match.group(3) else 0
    if grace > 3650:
        raise EverydayError(
            "That grace-days count looks like a typing "
            "slip — check it.")
    billable = max(0, late - grace)
    fine = _paise(billable * rate)
    cap = (_paise(_money_in(match.group(4)))
           if match.group(4) else None)
    if cap is not None and fine > cap:
        fine = cap
    return {"ok": True, "action": "library_fine",
            "days_late": late, "grace_days": grace,
            "billable_days": billable,
            "fine": float(fine),
            "output": (f"{billable} billable day(s), fine "
                       f"₹{_plain_number(fine)}."),
            "note": "From the entered rate, grace and cap. "
                    "Holidays, renewals, a lost-book charge "
                    "and the library's own rounding are "
                    "theirs to state — match their slip."}


def _excess_baggage(text: str) -> dict:
    """Excess baggage charge, exact and whole-kg (P37).

    "baggage 23 kg allowed, bag 27.5 kg, ₹400 per extra kg".
    Both figures are shown because airlines differ on part
    kilograms; Sangam does not pick one for the user.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"baggage\s+{num}\s*kg\s+allowed\s*,\s*bag\s+{num}"
        rf"\s*kg\s*,\s*rs\s*{num}\s+per\s+extra\s+kg", raw)
    if not match:
        raise EverydayError(
            "Write it like: baggage 23 kg allowed, bag "
            "27.5 kg, ₹400 per extra kg.")
    allowed = _entered_decimal(match.group(1))
    bag = _entered_decimal(match.group(2))
    if allowed <= 0 or allowed > 1000:
        raise EverydayError(
            "Enter the allowed weight in kg, above zero.")
    if bag <= 0 or bag > 1000:
        raise EverydayError(
            "Enter the bag weight in kg, above zero.")
    rate = _money_in(match.group(3))
    extra = max(allowed * 0, bag - allowed)
    exact = _paise(extra * rate)
    whole_kg = math.ceil(extra)
    whole = _paise(whole_kg * rate)
    if extra == 0:
        shown = "Within the allowance — no excess charge."
    else:
        shown = (f"{_plain_number(_shown2(extra))} kg over: "
                 f"₹{_plain_number(exact)} exact, "
                 f"₹{_plain_number(whole)} if a part kg "
                 "counts whole.")
    return {"ok": True, "action": "excess_baggage",
            "allowed_kg": _shown2(allowed),
            "bag_kg": _shown2(bag),
            "extra_kg": _shown2(extra),
            "exact_charge": float(exact),
            "whole_kg_charge": float(whole),
            "output": shown,
            "note": "From the entered allowance and rate. "
                    "Whether a part kg counts whole, size "
                    "limits, taxes and counter fees are the "
                    "airline's rules — both figures are "
                    "shown so nothing is guessed."}


def _barcode_check(text: str) -> dict:
    """EAN-13 / ISBN check digit (P37, code/everyday).

    "barcode 9780306406157" checks it; 12 digits (or 9 for
    ISBN-10) works the check digit out. Hyphens and spaces
    are ignored. A right check digit proves only that the
    number was typed consistently.
    """
    raw = " ".join((text or "").strip().lower().split())
    match = re.fullmatch(r"barcode\s+([0-9x\- ]+)", raw)
    if not match:
        raise EverydayError(
            "Write it like: barcode 9780306406157 — an "
            "EAN-13/ISBN-13, or an ISBN-10 like barcode "
            "0-306-40615-2.")
    code = re.sub(r"[\- ]", "", match.group(1)).upper()
    if len(code) in (12, 13) and code.isdigit():
        kind = "EAN-13 / ISBN-13"
        body = code[:12]
        total = sum(int(d) * (1 if i % 2 == 0 else 3)
                    for i, d in enumerate(body))
        check = str((10 - total % 10) % 10)
    elif len(code) in (9, 10) and code[:9].isdigit() \
            and (len(code) == 9 or code[9].isdigit()
                 or code[9] == "X"):
        kind = "ISBN-10"
        body = code[:9]
        total = sum(int(d) * (10 - i)
                    for i, d in enumerate(body))
        value = (11 - total % 11) % 11
        check = "X" if value == 10 else str(value)
    else:
        raise EverydayError(
            "That is not a barcode shape this tool knows: "
            "12 or 13 digits for EAN-13/ISBN-13, or 9 or "
            "10 characters for ISBN-10 (the last may be "
            "X). Check the number entered.")
    complete = body + check
    valid = None
    if len(code) == len(complete):
        valid = code == complete
    if valid is True:
        shown = f"{kind} {code}: check digit {check} is right."
    elif valid is False:
        shown = (f"{kind} {code}: check digit is wrong — "
                 f"it should be {check} ({complete}).")
    else:
        shown = (f"{kind}: check digit {check}, complete "
                 f"number {complete}.")
    return {"ok": True, "action": "barcode_check",
            "kind": kind, "code": code, "valid": valid,
            "check_digit": check, "complete": complete,
            "output": shown,
            "note": "The check digit only proves the number "
                    "was typed consistently. It does not "
                    "prove a product or book is genuine, "
                    "and it says nothing about price or "
                    "stock."}


_CRON_MONTHS = ("january", "february", "march", "april",
                "may", "june", "july", "august", "september",
                "october", "november", "december")
_CRON_DAYS = ("sunday", "monday", "tuesday", "wednesday",
              "thursday", "friday", "saturday")


def _cron_field(raw: str, low: int, high: int, names: tuple,
                label: str) -> tuple[str, bool]:
    """One cron field in plain words; (words, restricted)."""
    def value(token: str) -> int:
        token = token.strip()
        for i, name in enumerate(names):
            if token in (name, name[:3]):
                return low + i
        if not token.isdigit():
            raise EverydayError(
                f"The {label} part '{token}' is not "
                "understood. Cron fields use numbers, *, "
                "ranges like 1-5, steps like */15 and "
                "lists like 1,15.")
        number = int(token)
        if not low <= number <= high:
            raise EverydayError(
                f"The {label} runs from {low} to {high} "
                f"in cron; {number} is outside it. Check "
                "the expression.")
        return number

    def shown(number: int) -> str:
        if names:
            return names[number - low].capitalize()
        return str(number)

    if raw == "*":
        return "every " + label, False
    parts = []
    for piece in raw.split(","):
        base, slash, step_raw = piece.partition("/")
        step = None
        if slash:
            if not step_raw.isdigit() or int(step_raw) < 1:
                raise EverydayError(
                    f"The step in '{piece}' must be a whole "
                    "number above zero, like */15.")
            step = int(step_raw)
        if base == "*":
            if step is None:
                parts.append("every " + label)
            else:
                parts.append(f"every {step} {label}s")
            continue
        if "-" in base:
            start_raw, _, end_raw = base.partition("-")
            start, end = value(start_raw), value(end_raw)
            if end < start:
                raise EverydayError(
                    f"The {label} range '{base}' runs "
                    "backwards. Cron ranges go low to high, "
                    "like 1-5.")
            words = f"{shown(start)} to {shown(end)}"
            if step is not None:
                words += f", every {step}"
            parts.append(words)
            continue
        if step is not None:
            raise EverydayError(
                f"'{piece}' needs a range or * before the "
                "slash, like */15 or 9-17/2.")
        parts.append(shown(value(base)))
    return ", ".join(parts), True


def _cron_explain(text: str) -> dict:  # noqa: PLR0912 — field table
    """Cron expression in plain words, read-only (P37, code).

    "cron 30 9 * * 1-5" — minute, hour, day of month, month,
    day of week. Explanation only: no next run is promised,
    because the clock and timezone that will run it are not
    known here.
    """
    raw = " ".join((text or "").strip().lower().split())
    if raw.startswith("cron @") or "@" in raw:
        raise EverydayError(
            "Shortcuts like @daily are not explained here. "
            "Write the five fields out, like: cron 30 9 * "
            "* 1-5 (minute, hour, day of month, month, "
            "day of week).")
    match = re.fullmatch(r"cron\s+(\S+)\s+(\S+)\s+(\S+)\s+"
                         r"(\S+)\s+(\S+)", raw)
    if not match:
        raise EverydayError(
            "Write it like: cron 30 9 * * 1-5 — five "
            "fields: minute, hour, day of month, month, "
            "day of week.")
    minute_raw, hour_raw, dom_raw, month_raw, dow_raw = \
        match.groups()
    # Cron counts Sunday as both 0 and 7; fold 7 to 0 in the
    # day-of-week field before explaining it.
    dow_raw = re.sub(r"(?<![0-9])7(?![0-9])", "0", dow_raw)
    minute, _ = _cron_field(minute_raw, 0, 59, (), "minute")
    hour, _ = _cron_field(hour_raw, 0, 23, (), "hour")
    dom, dom_set = _cron_field(dom_raw, 1, 31, (),
                               "day of month")
    month, _ = _cron_field(month_raw, 1, 12, _CRON_MONTHS,
                           "month")
    dow, dow_set = _cron_field(dow_raw, 0, 6, _CRON_DAYS,
                               "day of week")

    def at(words: str, raw_field: str, label: str) -> str:
        if raw_field == "*":
            return f"every {label}"
        if raw_field.isdigit():
            return f"at {label} {words}"
        return words

    minute_words = at(minute, minute_raw, "minute")
    if hour_raw.isdigit():
        hour_number = int(hour_raw)
        suffix = "AM" if hour_number < 12 else "PM"
        shown_hour = hour_number % 12 or 12
        hour_words = (f"at hour {hour_number} "
                      f"({shown_hour} {suffix})")
    else:
        hour_words = at(hour, hour_raw, "hour")
    dom_words = (dom if dom_raw == "*"
                 else f"on day {dom} of the month"
                 if dom_raw.isdigit() else dom)
    month_words = (month if month_raw == "*"
                   else f"in {month}")
    dow_words = (dow if dow_raw == "*"
                 else f"on {dow}"
                 if "," not in dow and " to " not in dow
                 else dow)
    summary = (f"Runs {minute_words}, {hour_words}, "
               f"{dom_words}, {month_words}, {dow_words}.")
    note = ("Explanation only — nothing is scheduled. The "
            "next run depends on the clock and timezone of "
            "the machine that runs it, which are not known "
            "here.")
    if dom_set and dow_set:
        note += (" Both day-of-month and day-of-week are "
                 "set: standard cron runs when either one "
                 "matches, not only when both do.")
    return {"ok": True, "action": "cron_explain",
            "minute": minute_words, "hour": hour_words,
            "day_of_month": dom_words, "month": month_words,
            "day_of_week": dow_words,
            "output": summary, "note": note}


def _room_rent_split(text: str) -> dict:
    """Room/PG rent split by days each person stayed (P38).

    "room rent ₹9000, stayed 30, 20, 10 days" — shares follow
    person-days and add back to the rent to the paisa
    (largest-remainder), so nobody's share is invented.
    """
    from decimal import Decimal  # noqa: PLC0415

    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"room\s+rent\s+rs\s*{num}\s*,\s*stayed\s+"
        rf"(\d+(?:\s*,\s*\d+)+)\s+days?", raw)
    if not match:
        raise EverydayError(
            "Write it like: room rent ₹9000, stayed 30, 20, "
            "10 days — one number of days for each person.")
    rent = _paise(_money_in(match.group(1)))
    stayed = [int(part) for part in match.group(2).split(",")]
    if len(stayed) > 12:
        raise EverydayError(
            "That is more than 12 people — split the room "
            "rent in smaller groups, or check the numbers.")
    if any(days < 1 or days > 366 for days in stayed):
        raise EverydayError(
            "Enter each person's days stayed, from 1 to 366.")
    person_days = sum(stayed)
    total_paise = int(rent * 100)
    exact = [Decimal(total_paise * days) / person_days
             for days in stayed]
    shares_paise = [int(value) for value in exact]
    leftover = total_paise - sum(shares_paise)
    order = sorted(range(len(stayed)),
                   key=lambda i: exact[i] - shares_paise[i],
                   reverse=True)
    for index in order[:leftover]:
        shares_paise[index] += 1
    shares = [Decimal(paise) / 100 for paise in shares_paise]
    shown = ", ".join(
        f"{days} days → ₹{_plain_number(share)}"
        for days, share in zip(stayed, shares, strict=True))
    return {"ok": True, "action": "room_rent_split",
            "rent": float(rent), "stayed_days": stayed,
            "person_days": person_days,
            "shares": [float(share) for share in shares],
            "output": (f"Rent ₹{_plain_number(rent)} split by "
                       f"days stayed: {shown}."),
            "note": "Shares follow the days entered and add "
                    "back to the rent exactly. Deposit, food, "
                    "electricity, guests and who was away on "
                    "which dates are your own agreement — "
                    "match that."}


def _maid_wage(text: str) -> dict:
    """Maid/cook monthly wage less absent days (P38).

    "maid ₹4000 a month, 26 working days, absent 3 days".
    Payable and deduction add back to the monthly wage.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"(?:maid|cook)\s+rs\s*{num}\s+a\s+month\s*,\s*"
        rf"(\d+)\s+working\s+days?"
        rf"(?:\s*,\s*absent\s+(\d+)\s+days?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: maid ₹4000 a month, 26 working "
            "days, absent 3 days.")
    wage = _paise(_money_in(match.group(1)))
    working = int(match.group(2))
    absent = int(match.group(3)) if match.group(3) else 0
    if working < 1 or working > 31:
        raise EverydayError(
            "Enter the working days in the month, from 1 "
            "to 31.")
    if absent > working:
        raise EverydayError(
            f"Absent days ({absent}) are more than the "
            f"working days entered ({working}) — check both "
            "numbers.")
    per_day = wage / working
    payable = _paise(wage * (working - absent) / working)
    deduction = wage - payable
    return {"ok": True, "action": "maid_wage",
            "monthly_wage": float(wage),
            "working_days": working, "absent_days": absent,
            "per_day": float(_paise(per_day)),
            "deduction": float(deduction),
            "payable": float(payable),
            "output": (f"₹{_plain_number(_paise(per_day))} a "
                       f"working day; absent {absent} day(s) "
                       f"less ₹{_plain_number(deduction)} — "
                       f"to pay ₹{_plain_number(payable)}."),
            "note": "From the monthly wage and days entered "
                    "only. Paid leave, festival bonus, extra "
                    "work and your own agreement govern the "
                    "real pay, and this does not say what "
                    "any minimum wage is."}


def _water_tanker(text: str) -> dict:
    """Water tanker count and cost for a need (P38).

    "tanker 5000 litres at ₹800, need 12000 litres".
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"tanker\s+{num}\s+litres?\s+at\s+rs\s*{num}\s*,\s*"
        rf"need\s+{num}\s+litres?", raw)
    if not match:
        raise EverydayError(
            "Write it like: tanker 5000 litres at ₹800, "
            "need 12000 litres.")
    capacity = _entered_decimal(match.group(1))
    price = _money_in(match.group(2))
    need = _entered_decimal(match.group(3))
    if capacity <= 0 or capacity > 1000000:
        raise EverydayError(
            "Enter the tanker size in litres, above zero.")
    if need <= 0 or need > 100000000:
        raise EverydayError(
            "Enter how many litres you need, above zero.")
    tankers = math.ceil(need / capacity)
    delivered = capacity * tankers
    total = _paise(price * tankers)
    return {"ok": True, "action": "water_tanker",
            "capacity_litres": _shown2(capacity),
            "need_litres": _shown2(need),
            "tankers": tankers,
            "delivered_litres": _shown2(delivered),
            "spare_litres": _shown2(delivered - need),
            "total": float(total),
            "output": (f"{tankers} tanker(s) bring "
                       f"{_plain_number(_shown2(delivered))} "
                       f"litres for ₹{_plain_number(total)} "
                       f"({_plain_number(_shown2(delivered - need))} "
                       "litres spare)."),
            "note": "From the tanker size and price entered. "
                    "How much water actually arrives, its "
                    "quality and waiting time are the "
                    "seller's side — check the level before "
                    "paying."}


def _spray_mix(text: str) -> dict:
    """Spray chemical from the entered label dose (P38).

    "spray tank 15 litres, dose 2 ml per litre, spray 200
    litres". The dose is the user's, from the label; Sangam
    never recommends one.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"spray\s+tank\s+{num}\s+litres?\s*,\s*dose\s+{num}\s*"
        rf"(ml|g)\s+per\s+litre\s*,\s*spray\s+{num}\s+litres?",
        raw)
    if not match:
        raise EverydayError(
            "Write it like: spray tank 15 litres, dose 2 ml "
            "per litre, spray 200 litres — the dose from "
            "the label.")
    tank = _entered_decimal(match.group(1))
    dose = _entered_decimal(match.group(2))
    unit = match.group(3)
    spray = _entered_decimal(match.group(4))
    if tank <= 0 or tank > 100000 or spray <= 0 \
            or spray > 10000000:
        raise EverydayError(
            "Enter the tank and spray litres, above zero.")
    limit = 1000 if unit == "ml" else 500
    if dose <= 0 or dose > limit:
        raise EverydayError(
            "That dose looks like a typing slip — enter "
            "the label dose per litre of water.")
    chemical = dose * spray
    per_tank = dose * tank
    tanks = math.ceil(spray / tank)
    return {"ok": True, "action": "spray_mix",
            "tank_litres": _shown2(tank),
            "dose": _shown2(dose), "chemical_unit": unit,
            "spray_litres": _shown2(spray),
            "chemical_amount": _shown2(chemical),
            "per_tank": _shown2(per_tank), "tanks": tanks,
            "output": (f"{_plain_number(_shown2(chemical))} "
                       f"{unit} in all, "
                       f"{_plain_number(_shown2(per_tank))} "
                       f"{unit} a full tank, {tanks} tank(s) "
                       "to spray."),
            "note": "Arithmetic on the dose you entered "
                    "only. The label's dose, crop, safety "
                    "steps and waiting period before harvest "
                    "govern the real spray — Sangam does not "
                    "recommend a dose or a chemical."}


def _poultry_feed(text: str) -> dict:
    """Poultry feed amount, bags and cost (P38).

    "poultry 500 birds, 110 g feed a bird a day, 30 days,
    bag 50 kg at ₹1800". Bag and price optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"poultry\s+(\d+)\s+birds?\s*,\s*{num}\s*g\s+feed\s+"
        rf"a\s+bird\s+a\s+day\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*bag\s+{num}\s*kg"
        rf"(?:\s+at\s+rs\s*{num})?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: poultry 500 birds, 110 g feed "
            "a bird a day, 30 days, bag 50 kg at ₹1800.")
    birds = int(match.group(1))
    grams = _entered_decimal(match.group(2))
    days = int(match.group(3))
    if birds < 1 or birds > 10000000:
        raise EverydayError("Enter the birds, above zero.")
    if grams <= 0 or grams > 1000:
        raise EverydayError(
            "That feed a bird looks like a typing slip — "
            "enter grams a bird a day from your feed chart.")
    if days < 1 or days > 3660:
        raise EverydayError("Enter the days, above zero.")
    per_day_kg = birds * grams / 1000
    feed_kg = per_day_kg * days
    bags = total = None
    if match.group(4) is not None:
        bag_kg = _entered_decimal(match.group(4))
        if bag_kg <= 0 or bag_kg > 10000:
            raise EverydayError(
                "Enter the bag size in kg, above zero.")
        bags = math.ceil(feed_kg / bag_kg)
        if match.group(5) is not None:
            total = _paise(_money_in(match.group(5)) * bags)
    shown = (f"{_plain_number(_shown2(per_day_kg))} kg a "
             f"day, {_plain_number(_shown2(feed_kg))} kg in "
             f"{days} days")
    if bags is not None:
        shown += f", {bags} bag(s)"
    if total is not None:
        shown += f", ₹{_plain_number(total)}"
    return {"ok": True, "action": "poultry_feed",
            "birds": birds, "grams_a_bird": _shown2(grams),
            "days": days,
            "feed_kg_a_day": _shown2(per_day_kg),
            "feed_kg": _shown2(feed_kg), "bags": bags,
            "total": None if total is None else float(total),
            "output": shown + ".",
            "note": "From the birds and grams entered. Real "
                    "feed follows breed, age and the feed "
                    "chart, and wastage, mortality and price "
                    "changes are not modelled."}


def _tailor_cloth(text: str) -> dict:
    """Tailor cloth amount, cloth and stitching cost (P38).

    "tailor 4 kurtas, 2.5 m cloth each, cloth ₹180 per
    metre, stitching ₹600 each". Prices optional, in order;
    a missing price never fakes a total.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"tailor\s+(\d+)\s+([a-z]+)\s*,\s*{num}\s*m\s+cloth\s+"
        rf"each(?:\s*,\s*cloth\s+rs\s*{num}\s+per\s+metre)?"
        rf"(?:\s*,\s*stitching\s+rs\s*{num}\s+each)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: tailor 4 kurtas, 2.5 m cloth "
            "each, cloth ₹180 per metre, stitching ₹600 "
            "each.")
    count = int(match.group(1))
    garment = match.group(2)
    metres_each = _entered_decimal(match.group(3))
    if count < 1 or count > 100000:
        raise EverydayError("Enter how many, above zero.")
    if metres_each <= 0 or metres_each > 20:
        raise EverydayError(
            "That cloth each looks like a typing slip — "
            "enter metres a garment, as your tailor said.")
    cloth_metres = metres_each * count
    cloth_cost = stitching_cost = total = None
    if match.group(4) is not None:
        cloth_cost = _paise(
            cloth_metres * _money_in(match.group(4)))
    if match.group(5) is not None:
        stitching_cost = _paise(
            _money_in(match.group(5)) * count)
    if cloth_cost is not None and stitching_cost is not None:
        total = cloth_cost + stitching_cost
    shown = (f"{_plain_number(_shown2(cloth_metres))} m "
             f"cloth for {count} {garment}")
    if total is not None:
        shown += (f"; cloth ₹{_plain_number(cloth_cost)} + "
                  f"stitching ₹{_plain_number(stitching_cost)}"
                  f" = ₹{_plain_number(total)}")
    return {"ok": True, "action": "tailor_cloth",
            "count": count, "garment": garment,
            "metres_each": _shown2(metres_each),
            "cloth_metres": _shown2(cloth_metres),
            "cloth_cost": (None if cloth_cost is None
                           else float(cloth_cost)),
            "stitching_cost": (None if stitching_cost is None
                               else float(stitching_cost)),
            "total": None if total is None else float(total),
            "output": shown + ".",
            "note": "From the metres and prices entered. "
                    "Shrinkage, pattern matching, lining, "
                    "buttons and the tailor's own measure "
                    "govern the real cloth — confirm with "
                    "the tailor before cutting."}


def _biogas_yield(text: str) -> dict:
    """Biogas from dung at the entered yield (P38).

    "biogas 40 kg dung a day, yield 0.04 cubic metres per
    kg, stove 0.45 cubic metres an hour". Stove optional.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"biogas\s+{num}\s*kg\s+dung\s+a\s+day\s*,\s*yield\s+"
        rf"{num}\s+cubic\s+metres?\s+per\s+kg"
        rf"(?:\s*,\s*stove\s+{num}\s+cubic\s+metres?\s+an\s+"
        rf"hour)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: biogas 40 kg dung a day, yield "
            "0.04 cubic metres per kg, stove 0.45 cubic "
            "metres an hour.")
    dung = _entered_decimal(match.group(1))
    yield_each = _entered_decimal(match.group(2))
    if dung <= 0 or dung > 1000000:
        raise EverydayError(
            "Enter the dung in kg a day, above zero.")
    if yield_each <= 0 or yield_each > 1:
        raise EverydayError(
            "That yield looks like a typing slip — enter "
            "cubic metres of gas per kg of dung, from your "
            "plant's own figures.")
    gas = dung * yield_each
    stove_hours = None
    if match.group(3) is not None:
        stove = _entered_decimal(match.group(3))
        if stove <= 0 or stove > 100:
            raise EverydayError(
                "Enter the stove use in cubic metres an "
                "hour, above zero.")
        stove_hours = gas / stove
    shown = (f"{_plain_number(_shown2(gas))} cubic metres "
             "of gas a day")
    if stove_hours is not None:
        shown += (f", about "
                  f"{_plain_number(_shown2(stove_hours))} "
                  "hours of stove use")
    return {"ok": True, "action": "biogas_yield",
            "dung_kg": _shown2(dung),
            "yield_per_kg": _shown2(yield_each),
            "gas_cubic_metres": _shown2(gas),
            "stove_hours": (None if stove_hours is None
                            else _shown2(stove_hours)),
            "output": shown + ".",
            "note": "From the yield you entered. Real gas "
                    "shifts with feed, water, temperature "
                    "and plant condition, and gas safety is "
                    "not approved here — follow your plant's "
                    "own instructions."}


def _chit_fund(text: str) -> dict:
    """Chit instalment, winner amount and dividend (P38).

    "chit ₹100000, 20 members, auction discount ₹18000".
    Arithmetic on entered figures only; organiser commission
    and rules are not modelled.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"chit\s+rs\s*{num}\s*,\s*(\d+)\s+members?\s*,\s*"
        rf"auction\s+discount\s+rs\s*{num}", raw)
    if not match:
        raise EverydayError(
            "Write it like: chit ₹100000, 20 members, "
            "auction discount ₹18000.")
    pot = _paise(_money_in(match.group(1)))
    members = int(match.group(2))
    discount = _paise(_entered_decimal(match.group(3)))
    if members < 2 or members > 200:
        raise EverydayError(
            "Enter the members, from 2 to 200.")
    if discount < 0:
        raise EverydayError("Enter the auction discount.")
    if discount >= pot:
        raise EverydayError(
            "The auction discount is as much as the whole "
            "chit, so the winner would receive nothing — "
            "check both numbers.")
    instalment = _paise(pot / members)
    dividend = _paise(discount / members)
    winner = pot - discount
    pay = instalment - dividend
    return {"ok": True, "action": "chit_fund",
            "pot": float(pot), "members": members,
            "discount": float(discount),
            "instalment": float(instalment),
            "winner_receives": float(winner),
            "dividend": float(dividend),
            "pay_this_month": float(pay),
            "output": (f"Instalment ₹{_plain_number(instalment)}"
                       f"; winner receives "
                       f"₹{_plain_number(winner)}; dividend "
                       f"₹{_plain_number(dividend)} a member, "
                       f"so pay ₹{_plain_number(pay)} this "
                       "month."),
            "note": "Arithmetic on the figures entered. "
                    "Organiser commission, late fees and the "
                    "group's own rules are not included — "
                    "match your passbook. Sangam does not "
                    "judge whether a chit is safe or "
                    "registered; that check is yours."}



# P39-CREATIVE-EVERYDAY: laundry, generator fuel, tent hire,
# crochet blanket, pickle jars, tractor hire, flour mill,
# borewell. Exact Decimal maths, paise-exact money with parts
# summing to totals, every rate/price/loss the user's own
# entered number — no tariff, fare or yield feed.
def _laundry_bill(text: str) -> dict:
    """Laundry wash by kg plus ironing by piece (P39).

    "laundry 5 kg at ₹60 per kg, iron 20 clothes at ₹10 each".
    Ironing optional; both prices are the dhobi's entered ones.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"laundry\s+{num}\s*kg\s+at\s+rs\s*{num}\s+per\s+kg"
        rf"(?:\s*,\s*iron\s+(\d+)\s+clothes?\s+at\s+rs\s*{num}"
        rf"\s+each)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: laundry 5 kg at ₹60 per kg, iron "
            "20 clothes at ₹10 each.")
    kg = _entered_decimal(match.group(1))
    if kg <= 0 or kg > 10000:
        raise EverydayError(
            "Enter the laundry weight in kg, above zero.")
    wash_cost = _paise(kg * _money_in(match.group(2)))
    iron_cost = None
    clothes = None
    if match.group(3) is not None:
        clothes = int(match.group(3))
        if clothes < 1 or clothes > 100000:
            raise EverydayError(
                "Enter how many clothes to iron, above zero.")
        iron_cost = _paise(clothes * _money_in(match.group(4)))
    total = wash_cost + (iron_cost or 0)
    shown = (f"Washing {_plain_number(_shown2(kg))} kg is "
             f"₹{_plain_number(wash_cost)}")
    if iron_cost is not None:
        shown += (f", ironing {clothes} clothes "
                  f"₹{_plain_number(iron_cost)}")
    shown += f" — ₹{_plain_number(total)} in all"
    return {"ok": True, "action": "laundry_bill",
            "kg": _shown2(kg), "clothes": clothes,
            "wash_cost": float(wash_cost),
            "iron_cost": (None if iron_cost is None
                          else float(iron_cost)),
            "total": float(total),
            "output": shown + ".",
            "note": "From the weight and prices entered. "
                    "Minimum charges, dry cleaning, starch, "
                    "delivery and lost-button rules are the "
                    "laundry's own — match their slip."}


def _generator_fuel(text: str) -> dict:
    """Generator diesel for a run at the entered use (P39).

    "generator 2 litres an hour, run 6 hours, diesel ₹95 per
    litre, tank 15 litres". Tank optional. The litres-an-hour
    figure is the user's, from their machine and load.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"generator\s+{num}\s+litres?\s+an\s+hour\s*,\s*run\s+"
        rf"{num}\s+hours?\s*,\s*diesel\s+rs\s*{num}\s+per\s+litre"
        rf"(?:\s*,\s*tank\s+{num}\s+litres?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: generator 2 litres an hour, run "
            "6 hours, diesel ₹95 per litre, tank 15 litres.")
    per_hour = _entered_decimal(match.group(1))
    hours = _entered_decimal(match.group(2))
    if per_hour <= 0 or per_hour > 20:
        raise EverydayError(
            "That diesel use looks like a typing slip — "
            "enter litres an hour from your generator's own "
            "figures at your load.")
    if hours <= 0 or hours > 744:
        raise EverydayError(
            "Enter the run hours, above zero and up to a "
            "month of running.")
    litres = per_hour * hours
    total = _paise(litres * _money_in(match.group(3)))
    tankfuls = hours_a_tank = None
    if match.group(4) is not None:
        tank = _entered_decimal(match.group(4))
        if tank <= 0 or tank > 100000:
            raise EverydayError(
                "Enter the tank size in litres, above zero.")
        tankfuls = math.ceil(litres / tank)
        hours_a_tank = tank / per_hour
    shown = (f"{_plain_number(_shown2(litres))} litres of "
             f"diesel for {_plain_number(_shown2(hours))} "
             f"hours — ₹{_plain_number(total)}")
    if tankfuls is not None:
        shown += (f"; {tankfuls} tankful(s), a full tank "
                  f"lasts about "
                  f"{_plain_number(_shown2(hours_a_tank))} hours")
    return {"ok": True, "action": "generator_fuel",
            "litres_an_hour": _shown2(per_hour),
            "hours": _shown2(hours),
            "litres": _shown2(litres),
            "total": float(total), "tankfuls": tankfuls,
            "hours_a_tank": (None if hours_a_tank is None
                             else _shown2(hours_a_tank)),
            "output": shown + ".",
            "note": "From the litres an hour and diesel price "
                    "entered. Real use shifts with load and "
                    "machine condition, and fuel storage and "
                    "exhaust safety follow the maker's own "
                    "instructions — none of that is approved "
                    "here."}


def _tent_hire(text: str) -> dict:
    """Tent-house chairs and tables hire by the day (P39).

    "tent hire 200 chairs at ₹15 each, 20 tables at ₹100 each,
    2 days". Tables and days optional, in that order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"tent\s+hire\s+(\d+)\s+chairs?\s+at\s+rs\s*{num}\s+each"
        rf"(?:\s*,\s*(\d+)\s+tables?\s+at\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*(\d+)\s+days?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: tent hire 200 chairs at ₹15 each, "
            "20 tables at ₹100 each, 2 days.")
    chairs = int(match.group(1))
    if chairs < 1 or chairs > 1000000:
        raise EverydayError("Enter how many chairs, above zero.")
    chairs_cost = _paise(chairs * _money_in(match.group(2)))
    tables = tables_cost = None
    if match.group(3) is not None:
        tables = int(match.group(3))
        if tables < 1 or tables > 1000000:
            raise EverydayError(
                "Enter how many tables, above zero.")
        tables_cost = _paise(tables * _money_in(match.group(4)))
    days = int(match.group(5)) if match.group(5) else 1
    if days < 1 or days > 90:
        raise EverydayError(
            "Enter the hire days, from 1 to 90.")
    per_day = chairs_cost + (tables_cost or 0)
    total = _paise(per_day * days)
    shown = (f"Chairs ₹{_plain_number(chairs_cost)}")
    if tables_cost is not None:
        shown += f" + tables ₹{_plain_number(tables_cost)}"
    shown += (f" = ₹{_plain_number(per_day)} a day, "
              f"₹{_plain_number(total)} for {days} day(s)")
    return {"ok": True, "action": "tent_hire",
            "chairs": chairs, "tables": tables, "days": days,
            "chairs_cost": float(chairs_cost),
            "tables_cost": (None if tables_cost is None
                            else float(tables_cost)),
            "per_day": float(per_day), "total": float(total),
            "output": shown + ".",
            "note": "From the counts and hire prices entered. "
                    "Transport, setting up, damage deposit "
                    "and broken-item charges are the tent "
                    "house's own rules — match their slip."}


def _crochet_blanket(text: str) -> dict:
    """Crochet blanket squares and yarn needed (P39, creative).

    "crochet blanket 10 squares wide, 12 squares long, 15 g
    yarn a square, ball 100 g at ₹120". Ball and price
    optional, in order; a missing price never fakes a total.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"crochet\s+blanket\s+(\d+)\s+squares?\s+wide\s*,\s*"
        rf"(\d+)\s+squares?\s+long\s*,\s*{num}\s*g\s+yarn\s+a\s+"
        rf"square(?:\s*,\s*ball\s+{num}\s*g"
        rf"(?:\s+at\s+rs\s*{num})?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: crochet blanket 10 squares wide, "
            "12 squares long, 15 g yarn a square, ball 100 g "
            "at ₹120.")
    wide, long = int(match.group(1)), int(match.group(2))
    if wide < 1 or wide > 200 or long < 1 or long > 200:
        raise EverydayError(
            "Enter squares wide and long, from 1 to 200.")
    grams_each = _entered_decimal(match.group(3))
    if grams_each <= 0 or grams_each > 500:
        raise EverydayError(
            "That yarn a square looks like a typing slip — "
            "weigh one finished square and enter its grams.")
    squares = wide * long
    yarn_grams = grams_each * squares
    balls = spare = total = None
    if match.group(4) is not None:
        ball_grams = _entered_decimal(match.group(4))
        if ball_grams <= 0 or ball_grams > 10000:
            raise EverydayError(
                "Enter the ball weight in grams, from its "
                "label, above zero.")
        balls = math.ceil(yarn_grams / ball_grams)
        spare = balls * ball_grams - yarn_grams
        if match.group(5) is not None:
            total = _paise(balls * _money_in(match.group(5)))
    shown = (f"{squares} squares need "
             f"{_plain_number(_shown2(yarn_grams))} g of yarn")
    if balls is not None:
        shown += (f" — {balls} ball(s), "
                  f"{_plain_number(_shown2(spare))} g spare")
    if total is not None:
        shown += f", ₹{_plain_number(total)}"
    return {"ok": True, "action": "crochet_blanket",
            "wide": wide, "long": long, "squares": squares,
            "grams_a_square": _shown2(grams_each),
            "yarn_grams": _shown2(yarn_grams), "balls": balls,
            "spare_grams": (None if spare is None
                            else _shown2(spare)),
            "total": None if total is None else float(total),
            "output": shown + ".",
            "note": "From the grams in one square you entered. "
                    "Joining, border, tension differences and "
                    "colour changes use extra yarn, so the "
                    "spare is a floor, not a promise — buy "
                    "balls from the same dye lot."}


def _pickle_jars(text: str) -> dict:
    """Pickle packed into jars, and sale value if priced (P39).

    "pickle 5 kg ready, 250 g a jar, sell ₹150 a jar". Price
    optional; without it no sale value is invented.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"pickle\s+{num}\s*kg\s+ready\s*,\s*{num}\s*g\s+a\s+jar"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+jar)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: pickle 5 kg ready, 250 g a jar, "
            "sell ₹150 a jar.")
    ready_kg = _entered_decimal(match.group(1))
    jar_grams = _entered_decimal(match.group(2))
    if ready_kg <= 0 or ready_kg > 100000:
        raise EverydayError(
            "Enter the ready pickle in kg, above zero.")
    total_grams = ready_kg * 1000
    if jar_grams <= 0 or jar_grams > total_grams:
        raise EverydayError(
            "Enter the jar size in grams — no more than the "
            "pickle you have ready.")
    jars = math.ceil(total_grams / jar_grams)
    last_jar = total_grams - (jars - 1) * jar_grams
    sale_value = None
    if match.group(3) is not None:
        sale_value = _paise(jars * _money_in(match.group(3)))
    shown = (f"{jars} jar(s) from "
             f"{_plain_number(_shown2(ready_kg))} kg, the "
             f"last jar {_plain_number(_shown2(last_jar))} g")
    if sale_value is not None:
        shown += (f" — ₹{_plain_number(sale_value)} if every "
                  "jar sells at that price")
    return {"ok": True, "action": "pickle_jars",
            "ready_kg": _shown2(ready_kg),
            "jar_grams": _shown2(jar_grams), "jars": jars,
            "last_jar_grams": _shown2(last_jar),
            "sale_value": (None if sale_value is None
                           else float(sale_value)),
            "output": shown + ".",
            "note": "Packing arithmetic on the amounts "
                    "entered. Jar, oil, label and transport "
                    "costs are not included, and cleanliness, "
                    "sealing and shelf life are your own "
                    "recipe's side — Sangam does not judge "
                    "them."}


def _tractor_hire(text: str) -> dict:
    """Tractor hire by the hour or by the acre (P39).

    "tractor 5 acres, 1.5 hours an acre, ₹900 an hour" or
    "tractor 5 acres at ₹2500 an acre". Rates are the owner's
    entered ones; Sangam has no hire-rate table.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    hourly = re.fullmatch(
        rf"tractor\s+{num}\s+acres?\s*,\s*{num}\s+hours?\s+an\s+"
        rf"acre\s*,\s*rs\s*{num}\s+an\s+hour", raw)
    by_acre = re.fullmatch(
        rf"tractor\s+{num}\s+acres?\s+at\s+rs\s*{num}\s+an\s+acre",
        raw)
    if not hourly and not by_acre:
        raise EverydayError(
            "Write it like: tractor 5 acres, 1.5 hours an "
            "acre, ₹900 an hour — or tractor 5 acres at "
            "₹2500 an acre.")
    acres = _entered_decimal((hourly or by_acre).group(1))
    if acres <= 0 or acres > 100000:
        raise EverydayError("Enter the acres, above zero.")
    hours = None
    if hourly:
        hours_an_acre = _entered_decimal(hourly.group(2))
        if hours_an_acre <= 0 or hours_an_acre > 24:
            raise EverydayError(
                "That hours-an-acre looks like a typing "
                "slip — enter the hours one acre takes.")
        hours = acres * hours_an_acre
        total = _paise(hours * _money_in(hourly.group(3)))
        shown = (f"{_plain_number(_shown2(hours))} hours "
                 f"for {_plain_number(_shown2(acres))} acres "
                 f"— ₹{_plain_number(total)}")
    else:
        total = _paise(acres * _money_in(by_acre.group(2)))
        shown = (f"{_plain_number(_shown2(acres))} acres "
                 f"— ₹{_plain_number(total)}")
    return {"ok": True, "action": "tractor_hire",
            "acres": _shown2(acres),
            "hours": None if hours is None else _shown2(hours),
            "total": float(total),
            "output": shown + ".",
            "note": "From the acres and rate entered. Diesel, "
                    "driver, travel to the field, implement "
                    "choice and minimum-charge rules are the "
                    "owner's own — match the agreed rate."}


def _flour_mill(text: str) -> dict:
    """Flour-mill grinding charge and flour back (P39).

    "flour mill 50 kg wheat, grinding ₹4 per kg, loss 2%".
    Loss optional and the user's own entered figure; without
    it the same weight is shown back, never a guessed loss.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"(?:flour\s+mill|chakki)\s+{num}\s*kg\s+([a-z]+)\s*,\s*"
        rf"grinding\s+rs\s*{num}\s+per\s+kg"
        rf"(?:\s*,\s*loss\s+{num}\s*%)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: flour mill 50 kg wheat, grinding "
            "₹4 per kg, loss 2%.")
    kg = _entered_decimal(match.group(1))
    grain = match.group(2)
    if kg <= 0 or kg > 1000000:
        raise EverydayError(
            "Enter the grain weight in kg, above zero.")
    loss_percent = (_entered_decimal(match.group(4))
                    if match.group(4) is not None else None)
    if loss_percent is not None and not 0 <= loss_percent <= 50:
        raise EverydayError(
            "That loss looks like a typing slip — enter the "
            "loss percent you actually see, up to 50%.")
    flour_kg = (kg if loss_percent is None
                else kg * (100 - loss_percent) / 100)
    total = _paise(kg * _money_in(match.group(3)))
    per_kg_flour = _paise(total / flour_kg)
    shown = (f"Grinding {_plain_number(_shown2(kg))} kg "
             f"{grain} is ₹{_plain_number(total)}, about "
             f"{_plain_number(_shown2(flour_kg))} kg back "
             f"(₹{_plain_number(per_kg_flour)} a kg of flour)")
    return {"ok": True, "action": "flour_mill",
            "kg": _shown2(kg), "grain": grain,
            "loss_percent": (None if loss_percent is None
                             else _shown2(loss_percent)),
            "flour_kg": _shown2(flour_kg),
            "total": float(total),
            "per_kg_flour": float(per_kg_flour),
            "output": shown + ".",
            "note": "From the weight, charge and loss entered. "
                    "Cleaning, moisture and the mill's own "
                    "weighing govern what really comes back "
                    "— match the mill's slip."}


def _borewell_cost(text: str) -> dict:
    """Borewell drilling plus casing cost (P39).

    "borewell 300 feet at ₹90 per foot, casing 100 feet at
    ₹250 per foot". Casing optional, never deeper than the
    hole. Rates are the driller's entered ones.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"borewell\s+{num}\s+feet\s+at\s+rs\s*{num}\s+per\s+foot"
        rf"(?:\s*,\s*casing\s+{num}\s+feet\s+at\s+rs\s*{num}\s+"
        rf"per\s+foot)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: borewell 300 feet at ₹90 per "
            "foot, casing 100 feet at ₹250 per foot.")
    depth = _entered_decimal(match.group(1))
    if depth <= 0 or depth > 10000:
        raise EverydayError(
            "Enter the depth in feet, above zero.")
    drilling_cost = _paise(depth * _money_in(match.group(2)))
    casing_feet = casing_cost = None
    if match.group(3) is not None:
        casing_feet = _entered_decimal(match.group(3))
        if casing_feet <= 0 or casing_feet > depth:
            raise EverydayError(
                "Casing cannot be deeper than the borewell "
                "itself — check both depths.")
        casing_cost = _paise(
            casing_feet * _money_in(match.group(4)))
    total = drilling_cost + (casing_cost or 0)
    shown = (f"Drilling {_plain_number(_shown2(depth))} feet "
             f"is ₹{_plain_number(drilling_cost)}")
    if casing_cost is not None:
        shown += (f", casing "
                  f"{_plain_number(_shown2(casing_feet))} feet "
                  f"₹{_plain_number(casing_cost)}")
    shown += f" — ₹{_plain_number(total)} in all"
    return {"ok": True, "action": "borewell_cost",
            "depth_feet": _shown2(depth),
            "casing_feet": (None if casing_feet is None
                            else _shown2(casing_feet)),
            "drilling_cost": float(drilling_cost),
            "casing_cost": (None if casing_cost is None
                            else float(casing_cost)),
            "total": float(total),
            "output": shown + ".",
            "note": "From the depths and rates entered. Pump, "
                    "pipes, cable, transport, dry-hole and "
                    "water-finding rules are the driller's "
                    "own, and permission rules for drilling "
                    "are yours to check — Sangam does not "
                    "judge them."}


# P40-CREATIVE-EVERYDAY: water can, meter units, mandi sale,
# flower garland, bead necklace, flex banner, nursery trays,
# screen printing. Exact Decimal maths, paise-exact money with
# parts summing to totals, every rate/price/waste/extra the
# user's own entered number — no tariff, commission or price feed.
def _water_can(text: str) -> dict:
    """Drinking-water can refills for a month (P40).

    "water can 20 litres at ₹40, 15 cans a month, deposit ₹150".
    Deposit optional and kept apart from the monthly total: it is
    the supplier's refundable money, not a month's water.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"water\s+can\s+{num}\s+litres?\s+at\s+rs\s*{num}\s*,"
        rf"\s*(\d+)\s+cans?\s+a\s+month"
        rf"(?:\s*,\s*deposit\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: water can 20 litres at ₹40, "
            "15 cans a month, deposit ₹150.")
    litres = _entered_decimal(match.group(1))
    if litres <= 0 or litres > 100:
        raise EverydayError(
            "That can size looks like a typing slip — enter "
            "the litres in one can, from its label.")
    cans = int(match.group(3))
    if cans < 1 or cans > 1000:
        raise EverydayError(
            "Enter how many cans a month, above zero.")
    price = _money_in(match.group(2))
    monthly = _paise(cans * price)
    litres_month = litres * cans
    deposit = (_paise(_money_in(match.group(4)))
               if match.group(4) is not None else None)
    first = None if deposit is None else monthly + deposit
    shown = (f"{cans} can(s) of {_plain_number(_shown2(litres))} "
             f"litres is {_plain_number(_shown2(litres_month))} "
             f"litres a month — ₹{_plain_number(monthly)} "
             f"(₹{_plain_number(_paise(price / litres))} a litre)")
    if deposit is not None:
        shown += (f"; with the ₹{_plain_number(deposit)} "
                  f"deposit, the first payment is "
                  f"₹{_plain_number(first)}")
    return {"ok": True, "action": "water_can",
            "litres_a_can": _shown2(litres), "cans": cans,
            "litres_a_month": _shown2(litres_month),
            "per_litre": float(_paise(price / litres)),
            "monthly_total": float(monthly),
            "deposit": None if deposit is None else float(deposit),
            "first_payment": (None if first is None
                              else float(first)),
            "output": shown + ".",
            "note": "From the can size, price and count entered. "
                    "Delivery, empty-can return and deposit "
                    "refund rules are the supplier's own, and "
                    "Sangam does not judge the water itself."}


def _meter_units(text: str) -> dict:
    """Units used between two meter readings (P40).

    "meter reading 12345 to 12595, ₹7 per unit". The rate is the
    user's entered one. A backwards reading is refused plainly:
    rollover, a replaced meter and a typing slip look the same
    here, and guessing one would invent a bill.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"meter\s+reading\s+{num}\s+to\s+{num}\s*,"
        rf"\s*rs\s*{num}\s+per\s+unit", raw)
    if not match:
        raise EverydayError(
            "Write it like: meter reading 12345 to 12595, "
            "₹7 per unit.")
    before = _entered_decimal(match.group(1))
    after = _entered_decimal(match.group(2))
    if after < before:
        raise EverydayError(
            "The second reading is lower than the first. "
            "Sangam will not guess a meter rollover or "
            "replacement — check both readings on the meter "
            "and the last bill.")
    units = after - before
    if units > 1000000:
        raise EverydayError(
            "That jump looks like a typing slip — check both "
            "readings on the meter.")
    total = _paise(units * _money_in(match.group(3)))
    shown = (f"{_plain_number(_shown2(units))} unit(s) used "
             f"— ₹{_plain_number(total)} at the rate entered")
    return {"ok": True, "action": "meter_units",
            "reading_before": _shown2(before),
            "reading_after": _shown2(after),
            "units": _shown2(units), "total": float(total),
            "output": shown + ".",
            "note": "Reading difference at the rate entered "
                    "only. Slabs, fixed charges, taxes, arrears "
                    "and the reading date are the bill's own — "
                    "match the printed bill."}


def _mandi_sale(text: str) -> dict:
    """Mandi sale net after commission and charges (P40).

    "mandi sale ₹50000, commission 2%, transport ₹1500,
    labour ₹500". Transport and labour optional, in order. The
    commission percent is the user's entered one; Sangam has no
    mandi fee table and will not invent one.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"mandi\s+sale\s+rs\s*{num}\s*,\s*commission\s+{num}"
        rf"\s*%(?:\s*,\s*transport\s+rs\s*{num})?"
        rf"(?:\s*,\s*labour\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: mandi sale ₹50000, commission 2%, "
            "transport ₹1500, labour ₹500.")
    sale = _paise(_money_in(match.group(1)))
    percent = _entered_decimal(match.group(2))
    if percent < 0 or percent > 20:
        raise EverydayError(
            "That commission looks like a typing slip — enter "
            "the percent on your sale slip, up to 20%.")
    commission = _paise(sale * percent / 100)
    transport = (_paise(_money_in(match.group(3)))
                 if match.group(3) is not None else None)
    labour = (_paise(_money_in(match.group(4)))
              if match.group(4) is not None else None)
    deductions = commission + (transport or 0) + (labour or 0)
    net = sale - deductions
    if net <= 0:
        raise EverydayError(
            "The deductions eat the whole sale — check the "
            "sale amount and each charge on the slip.")
    shown = (f"Sale ₹{_plain_number(sale)}, commission "
             f"₹{_plain_number(commission)}")
    if transport is not None:
        shown += f", transport ₹{_plain_number(transport)}"
    if labour is not None:
        shown += f", labour ₹{_plain_number(labour)}"
    shown += f" — ₹{_plain_number(net)} in hand"
    return {"ok": True, "action": "mandi_sale",
            "sale": float(sale),
            "commission_percent": _shown2(percent),
            "commission_amount": float(commission),
            "transport": (None if transport is None
                          else float(transport)),
            "labour": None if labour is None else float(labour),
            "deductions": float(deductions),
            "net": float(net),
            "output": shown + ".",
            "note": "From the sale and charges entered. Weighing, "
                    "moisture or quality cuts, market fees and "
                    "payment timing are the mandi slip's own — "
                    "match the slip."}


def _flower_garland(text: str) -> dict:
    """Flowers for garlands, with entered waste (P40, creative).

    "garland 12 garlands, 80 flowers each, waste 10%, flowers
    ₹300 per 100". Waste and price optional, in order. Buying is
    rounded up to whole hundreds, as flowers are sold that way;
    without a price no total is faked.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"garland\s+(\d+)\s+garlands?\s*,\s*(\d+)\s+flowers?\s+"
        rf"each(?:\s*,\s*waste\s+{num}\s*%)?"
        rf"(?:\s*,\s*flowers\s+rs\s*{num}\s+per\s+100)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: garland 12 garlands, 80 flowers "
            "each, waste 10%, flowers ₹300 per 100.")
    garlands, each = int(match.group(1)), int(match.group(2))
    if garlands < 1 or garlands > 100000:
        raise EverydayError("Enter how many garlands, above zero.")
    if each < 1 or each > 5000:
        raise EverydayError(
            "That flowers-a-garland looks like a typing slip "
            "— count the flowers in one finished garland.")
    waste = (_entered_decimal(match.group(3))
             if match.group(3) is not None else None)
    if waste is not None and not 0 <= waste <= 50:
        raise EverydayError(
            "That waste looks like a typing slip — enter the "
            "waste percent you actually see, up to 50%.")
    needed = garlands * each
    with_waste = (needed if waste is None else math.ceil(
        needed * (100 + waste) / 100))
    hundreds = total = None
    if match.group(4) is not None:
        hundreds = math.ceil(with_waste / 100)
        total = _paise(hundreds * _money_in(match.group(4)))
    shown = (f"{garlands} garland(s) need {needed} flowers")
    if waste is not None:
        shown += f", {with_waste} with waste"
    if total is not None:
        shown += (f" — buy {hundreds} hundred(s), "
                  f"₹{_plain_number(total)}")
    return {"ok": True, "action": "flower_garland",
            "garlands": garlands, "flowers_each": each,
            "waste_percent": (None if waste is None
                              else _shown2(waste)),
            "flowers_needed": needed,
            "flowers_with_waste": with_waste,
            "hundreds_to_buy": hundreds,
            "total": None if total is None else float(total),
            "output": shown + ".",
            "note": "From the counts and waste entered. String, "
                    "leaves, tying time and how long the "
                    "flowers stay fresh are outside — buy as "
                    "close to the day as you can."}


def _bead_necklace(text: str) -> dict:
    """Beads and strands for a necklace (P40, creative).

    "bead necklace 45 cm long, bead 8 mm, strand 40 cm at ₹120".
    Strand and price optional, in order; a missing price never
    fakes a total. Bead count rounds up to whole beads.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"bead\s+necklace\s+{num}\s*cm\s+long\s*,\s*bead\s+"
        rf"{num}\s*mm(?:\s*,\s*strand\s+{num}\s*cm"
        rf"(?:\s+at\s+rs\s*{num})?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: bead necklace 45 cm long, bead "
            "8 mm, strand 40 cm at ₹120.")
    length_cm = _entered_decimal(match.group(1))
    bead_mm = _entered_decimal(match.group(2))
    if length_cm <= 0 or length_cm > 300:
        raise EverydayError(
            "Enter the necklace length in cm, above zero.")
    if bead_mm <= 0 or bead_mm > 50:
        raise EverydayError(
            "That bead size looks like a typing slip — enter "
            "one bead's width in mm.")
    beads = math.ceil(length_cm * 10 / bead_mm)
    strands = spare = total = None
    if match.group(3) is not None:
        strand_cm = _entered_decimal(match.group(3))
        if strand_cm <= 0 or strand_cm > 1000:
            raise EverydayError(
                "Enter the strand length in cm, above zero.")
        beads_a_strand = math.floor(strand_cm * 10 / bead_mm)
        if beads_a_strand < 1:
            raise EverydayError(
                "One strand is shorter than one bead — check "
                "both sizes.")
        strands = math.ceil(beads / beads_a_strand)
        spare = strands * beads_a_strand - beads
        if match.group(4) is not None:
            total = _paise(strands * _money_in(match.group(4)))
    shown = (f"A {_plain_number(_shown2(length_cm))} cm necklace "
             f"of {_plain_number(_shown2(bead_mm))} mm beads "
             f"takes {beads} beads")
    if strands is not None:
        shown += f" — {strands} strand(s), {spare} beads spare"
    if total is not None:
        shown += f", ₹{_plain_number(total)}"
    return {"ok": True, "action": "bead_necklace",
            "length_cm": _shown2(length_cm),
            "bead_mm": _shown2(bead_mm), "beads": beads,
            "strands": strands, "spare_beads": spare,
            "total": None if total is None else float(total),
            "output": shown + ".",
            "note": "Beads laid edge to edge at the sizes "
                    "entered. Clasp, knots, spacers and thread "
                    "take extra length, so the spare is a "
                    "floor, not a promise."}


def _flex_banner(text: str) -> dict:
    """Flex banner printing by the square foot (P40, creative).

    "flex banner 6 ft x 3 ft, ₹25 per sq ft, 4 banners".
    Banners optional. The rate is the print shop's entered one.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"flex\s+banner\s+{num}\s*ft\s*x\s*{num}\s*ft\s*,"
        rf"\s*rs\s*{num}\s+per\s+sq\s+ft"
        rf"(?:\s*,\s*(\d+)\s+banners?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: flex banner 6 ft x 3 ft, ₹25 "
            "per sq ft, 4 banners.")
    width = _entered_decimal(match.group(1))
    height = _entered_decimal(match.group(2))
    if width <= 0 or width > 200 or height <= 0 or height > 200:
        raise EverydayError(
            "That banner size looks like a typing slip — "
            "enter width and height in feet.")
    banners = int(match.group(4)) if match.group(4) else 1
    if banners < 1 or banners > 100000:
        raise EverydayError("Enter how many banners, above zero.")
    area = width * height
    per_banner = _paise(area * _money_in(match.group(3)))
    total = _paise(per_banner * banners)
    shown = (f"One banner is {_plain_number(_shown2(area))} "
             f"sq ft, ₹{_plain_number(per_banner)}")
    if banners > 1:
        shown += (f" — ₹{_plain_number(total)} for "
                  f"{banners} banners")
    return {"ok": True, "action": "flex_banner",
            "width_ft": _shown2(width),
            "height_ft": _shown2(height),
            "area_sq_ft": _shown2(area), "banners": banners,
            "per_banner": float(per_banner),
            "total": float(total),
            "output": shown + ".",
            "note": "Area at the rate entered. Design, frame, "
                    "eyelets, fitting and any minimum-size "
                    "charge are the print shop's own rules."}


def _nursery_trays(text: str) -> dict:
    """Seedling trays to sow, with entered extra (P40).

    "nursery 1000 seedlings, 98 cells a tray, extra 10%, tray
    ₹60". Extra and price optional, in order. The extra percent
    is the grower's own allowance for seeds that do not come
    up — Sangam recommends no germination figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"nursery\s+(\d+)\s+seedlings?\s*,\s*(\d+)\s+cells?\s+"
        rf"a\s+tray(?:\s*,\s*extra\s+{num}\s*%)?"
        rf"(?:\s*,\s*tray\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: nursery 1000 seedlings, 98 cells "
            "a tray, extra 10%, tray ₹60.")
    seedlings, cells_a_tray = int(match.group(1)), int(match.group(2))
    if seedlings < 1 or seedlings > 10000000:
        raise EverydayError(
            "Enter how many seedlings, above zero.")
    if cells_a_tray < 1 or cells_a_tray > 1000:
        raise EverydayError(
            "That cells-a-tray looks like a typing slip — "
            "count the cells in one tray.")
    extra = (_entered_decimal(match.group(3))
             if match.group(3) is not None else None)
    if extra is not None and not 0 <= extra <= 100:
        raise EverydayError(
            "That extra looks like a typing slip — enter the "
            "extra percent you sow, up to 100%.")
    to_sow = (seedlings if extra is None else math.ceil(
        seedlings * (100 + extra) / 100))
    trays = math.ceil(to_sow / cells_a_tray)
    cells = trays * cells_a_tray
    total = (_paise(trays * _money_in(match.group(4)))
             if match.group(4) is not None else None)
    shown = (f"Sow {to_sow} for {seedlings} seedlings — "
             f"{trays} tray(s), {cells - to_sow} cells spare")
    if total is not None:
        shown += f", ₹{_plain_number(total)} for the trays"
    return {"ok": True, "action": "nursery_trays",
            "seedlings": seedlings,
            "cells_a_tray": cells_a_tray,
            "extra_percent": (None if extra is None
                              else _shown2(extra)),
            "to_sow": to_sow, "trays": trays, "cells": cells,
            "spare_cells": cells - to_sow,
            "total": None if total is None else float(total),
            "output": shown + ".",
            "note": "From the counts and extra entered. Seed, "
                    "cocopeat or soil, watering and how many "
                    "actually come up are the nursery's side "
                    "— Sangam does not judge them."}


def _screen_printing(text: str) -> dict:
    """Screen printing shirts plus the screen charge (P40).

    "screen printing 100 shirts, ₹80 a shirt, screen ₹500".
    Screen charge optional; without it the per-shirt figure is
    the entered print charge alone, never a guessed setup.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"screen\s+printing\s+(\d+)\s+shirts?\s*,\s*rs\s*{num}"
        rf"\s+a\s+shirt(?:\s*,\s*screen\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: screen printing 100 shirts, ₹80 "
            "a shirt, screen ₹500.")
    shirts = int(match.group(1))
    if shirts < 1 or shirts > 1000000:
        raise EverydayError("Enter how many shirts, above zero.")
    printing = _paise(shirts * _money_in(match.group(2)))
    screen = (_paise(_money_in(match.group(3)))
              if match.group(3) is not None else None)
    total = printing + (screen or 0)
    per_shirt = _paise(total / shirts)
    shown = (f"Printing {shirts} shirt(s) is "
             f"₹{_plain_number(printing)}")
    if screen is not None:
        shown += f", screen ₹{_plain_number(screen)}"
    shown += (f" — ₹{_plain_number(total)} in all, "
              f"₹{_plain_number(per_shirt)} a shirt")
    return {"ok": True, "action": "screen_printing",
            "shirts": shirts,
            "printing_cost": float(printing),
            "screen_cost": (None if screen is None
                            else float(screen)),
            "total": float(total),
            "per_shirt": float(per_shirt),
            "output": shown + ".",
            "note": "From the counts and charges entered, for "
                    "the one screen entered. Shirts themselves, "
                    "extra colours or screens, ink and "
                    "delivery are the printer's own rules."}


# P41-CREATIVE-EVERYDAY: egg tray, tuition classes, coconut
# sale, rangoli powder, mehndi cones, agarbatti packs, diya
# batch, sugarcane juice. Exact Decimal maths, paise-exact
# money with parts summing to totals, every rate/price/count
# the user's own entered number — no price or fee feed.
def _egg_tray(text: str) -> dict:
    """Egg trays, broken eggs and cost a good egg (P41).

    "eggs 10 trays, 30 eggs a tray, ₹180 a tray, broken 12
    eggs". Broken optional. The tray price is the seller's
    entered one; broken eggs raise the cost of each good egg.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"eggs\s+(\d+)\s+trays?\s*,\s*(\d+)\s+eggs?\s+a\s+tray"
        rf"\s*,\s*rs\s*{num}\s+a\s+tray"
        rf"(?:\s*,\s*broken\s+(\d+)\s+eggs?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: eggs 10 trays, 30 eggs a tray, "
            "₹180 a tray, broken 12 eggs.")
    trays, a_tray = int(match.group(1)), int(match.group(2))
    if trays < 1 or trays > 100000:
        raise EverydayError("Enter how many trays, above zero.")
    if a_tray < 1 or a_tray > 100:
        raise EverydayError(
            "That eggs-a-tray looks like a typing slip — "
            "count the eggs in one tray.")
    eggs_total = trays * a_tray
    broken = (int(match.group(4))
              if match.group(4) is not None else None)
    if broken is not None and broken >= eggs_total:
        raise EverydayError(
            "Every egg broken leaves no good egg to price — "
            "check the trays and the broken count.")
    good = eggs_total - (broken or 0)
    total = _paise(trays * _money_in(match.group(3)))
    per_good = _paise(total / good)
    shown = (f"{trays} tray(s) is {eggs_total} eggs, "
             f"₹{_plain_number(total)}")
    if broken:
        shown += f"; {good} good after {broken} broken"
    shown += f" — ₹{_plain_number(per_good)} a good egg"
    return {"ok": True, "action": "egg_tray",
            "trays": trays, "eggs_a_tray": a_tray,
            "eggs_total": eggs_total, "broken_eggs": broken,
            "good_eggs": good, "total_cost": float(total),
            "cost_per_good_egg": float(per_good),
            "output": shown + ".",
            "note": "From the trays, price and broken count "
                    "entered. Egg size, freshness and delivery "
                    "are the seller's side — Sangam does not "
                    "judge them."}


def _tuition_classes(text: str) -> dict:
    """Tuition classes in a month, less missed ones (P41).

    "tuition 16 classes a month at ₹500 a class, missed 2
    classes". Missed optional. The class fee is the entered
    one; whether a missed class is charged is the teacher's
    rule, so the missed amount is shown apart, never assumed.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"tuition\s+(\d+)\s+classes\s+a\s+month\s+at\s+rs\s*"
        rf"{num}\s+a\s+class"
        rf"(?:\s*,\s*missed\s+(\d+)\s+classes)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: tuition 16 classes a month at "
            "₹500 a class, missed 2 classes.")
    classes = int(match.group(1))
    if classes < 1 or classes > 100:
        raise EverydayError(
            "Enter the classes in the month, above zero.")
    missed = (int(match.group(3))
              if match.group(3) is not None else None)
    if missed is not None and missed > classes:
        raise EverydayError(
            "More classes missed than there are in the month "
            "— check both counts.")
    fee = _money_in(match.group(2))
    full = _paise(classes * fee)
    missed_amount = _paise((missed or 0) * fee)
    payable = full - missed_amount
    attended = classes - (missed or 0)
    shown = (f"{classes} class(es) is ₹{_plain_number(full)}")
    if missed:
        shown += (f"; {attended} attended, "
                  f"₹{_plain_number(payable)} for those, "
                  f"₹{_plain_number(missed_amount)} for the "
                  f"{missed} missed")
    return {"ok": True, "action": "tuition_classes",
            "classes": classes, "missed": missed,
            "attended": attended,
            "full_amount": float(full),
            "missed_amount": float(missed_amount),
            "payable": float(payable),
            "output": shown + ".",
            "note": "From the classes and fee entered. Whether "
                    "a missed class is charged, made up or "
                    "refunded is the teacher's own rule — "
                    "match what was agreed."}


def _coconut_sale(text: str) -> dict:
    """Coconut sale less spoilt nuts and transport (P41).

    "coconut 500 nuts at ₹18 each, spoilt 20 nuts, transport
    ₹1000". Spoilt and transport optional, in order. The nut
    price is the entered one; Sangam has no coconut rate.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"coconut\s+(\d+)\s+nuts?\s+at\s+rs\s*{num}\s+each"
        rf"(?:\s*,\s*spoilt\s+(\d+)\s+nuts?)?"
        rf"(?:\s*,\s*transport\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: coconut 500 nuts at ₹18 each, "
            "spoilt 20 nuts, transport ₹1000.")
    nuts = int(match.group(1))
    if nuts < 1 or nuts > 1000000:
        raise EverydayError("Enter how many nuts, above zero.")
    spoilt = (int(match.group(3))
              if match.group(3) is not None else None)
    if spoilt is not None and spoilt >= nuts:
        raise EverydayError(
            "Every nut spoilt leaves nothing to sell — "
            "check both counts.")
    sellable = nuts - (spoilt or 0)
    sale = _paise(sellable * _money_in(match.group(2)))
    transport = (_paise(_money_in(match.group(4)))
                 if match.group(4) is not None else None)
    net = sale - (transport or 0)
    if net <= 0:
        raise EverydayError(
            "Transport eats the whole sale — check the nut "
            "price and the transport charge.")
    shown = f"{sellable} sellable nut(s) is ₹{_plain_number(sale)}"
    if transport is not None:
        shown += (f", transport ₹{_plain_number(transport)} "
                  f"— ₹{_plain_number(net)} in hand")
    return {"ok": True, "action": "coconut_sale",
            "nuts": nuts, "spoilt": spoilt,
            "sellable": sellable, "sale": float(sale),
            "transport": (None if transport is None
                          else float(transport)),
            "net": float(net),
            "output": shown + ".",
            "note": "From the counts, price and transport "
                    "entered. Nut size, water, husk or copra "
                    "value and weighing are the buyer's and "
                    "seller's own terms."}


def _rangoli_powder(text: str) -> dict:
    """Rangoli powder for a design area (P41, creative).

    "rangoli 3 ft x 3 ft, powder 50 g per sq ft, colours 5,
    powder ₹80 per kg". Colours and price optional, in order.
    The spread rate is the maker's own entered one — Sangam
    does not recommend how thick to lay the powder.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"rangoli\s+{num}\s*ft\s*x\s*{num}\s*ft\s*,"
        rf"\s*powder\s+{num}\s*g\s+per\s+sq\s+ft"
        rf"(?:\s*,\s*colours\s+(\d+))?"
        rf"(?:\s*,\s*powder\s+rs\s*{num}\s+per\s+kg)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: rangoli 3 ft x 3 ft, powder "
            "50 g per sq ft, colours 5, powder ₹80 per kg.")
    width = _entered_decimal(match.group(1))
    height = _entered_decimal(match.group(2))
    if width <= 0 or width > 100 or height <= 0 or height > 100:
        raise EverydayError(
            "That rangoli size looks like a typing slip — "
            "enter width and height in feet.")
    spread = _entered_decimal(match.group(3))
    if spread <= 0 or spread > 1000:
        raise EverydayError(
            "That powder spread looks like a typing slip — "
            "enter the grams you lay on one square foot.")
    area = width * height
    powder_g = area * spread
    colours = (int(match.group(4))
               if match.group(4) is not None else None)
    if colours is not None and not 1 <= colours <= 50:
        raise EverydayError("Enter how many colours, above zero.")
    per_colour = (None if colours is None
                  else powder_g / colours)
    total = (_paise(powder_g / 1000 * _money_in(match.group(5)))
             if match.group(5) is not None else None)
    shown = (f"A {_plain_number(_shown2(area))} sq ft rangoli "
             f"takes {_plain_number(_shown2(powder_g))} g "
             f"of powder")
    if per_colour is not None:
        shown += (f", about "
                  f"{_plain_number(_shown2(per_colour))} g "
                  f"a colour if split evenly")
    if total is not None:
        shown += f" — ₹{_plain_number(total)}"
    return {"ok": True, "action": "rangoli_powder",
            "width_ft": _shown2(width),
            "height_ft": _shown2(height),
            "area_sq_ft": _shown2(area),
            "powder_g": _shown2(powder_g),
            "colours": colours,
            "powder_per_colour_g": (
                None if per_colour is None
                else _shown2(per_colour)),
            "total": None if total is None else float(total),
            "output": shown + ".",
            "note": "Area at the spread rate entered, split "
                    "evenly across colours only as a guide — "
                    "a real design uses more of some colours "
                    "than others, and outlines and filled "
                    "parts spread differently."}


def _mehndi_cones(text: str) -> dict:
    """Mehndi cones from a weight of powder (P41, creative).

    "mehndi 1000 g powder, 30 g a cone, sell ₹25 a cone".
    Sell price optional; without it no sale value is faked.
    Powder a cone is the maker's own entered figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"mehndi\s+{num}\s*g\s+powder\s*,\s*{num}\s*g\s+a\s+cone"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+cone)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: mehndi 1000 g powder, 30 g a "
            "cone, sell ₹25 a cone.")
    powder_g = _entered_decimal(match.group(1))
    a_cone = _entered_decimal(match.group(2))
    if powder_g <= 0 or powder_g > 1000000:
        raise EverydayError(
            "Enter the powder in grams, above zero.")
    if a_cone <= 0 or a_cone > 500:
        raise EverydayError(
            "That powder-a-cone looks like a typing slip — "
            "enter the grams one cone takes.")
    cones = math.floor(powder_g / a_cone)
    if cones < 1:
        raise EverydayError(
            "That powder does not fill even one cone — "
            "check both weights.")
    leftover = powder_g - cones * a_cone
    sale = (_paise(cones * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    shown = (f"{_plain_number(_shown2(powder_g))} g of powder "
             f"makes {cones} cone(s), "
             f"{_plain_number(_shown2(leftover))} g left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    return {"ok": True, "action": "mehndi_cones",
            "powder_g": _shown2(powder_g),
            "grams_a_cone": _shown2(a_cone),
            "cones": cones,
            "leftover_g": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "output": shown + ".",
            "note": "From the powder weight and grams a cone "
                    "entered. Liquid, oils, cone plastic, "
                    "mixing loss and how long paste keeps "
                    "are outside — Sangam does not judge "
                    "the paste or its stain."}


def _agarbatti_packs(text: str) -> dict:
    """Agarbatti sticks into packs (P41, creative making).

    "agarbatti 1000 sticks, 20 sticks a pack, sell ₹40 a
    pack, cost ₹1200". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"agarbatti\s+(\d+)\s+sticks?\s*,\s*(\d+)\s+sticks?"
        rf"\s+a\s+pack(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+pack)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: agarbatti 1000 sticks, 20 "
            "sticks a pack, sell ₹40 a pack, cost ₹1200.")
    sticks, a_pack = int(match.group(1)), int(match.group(2))
    if sticks < 1 or sticks > 10000000:
        raise EverydayError("Enter how many sticks, above zero.")
    if a_pack < 1 or a_pack > 1000:
        raise EverydayError(
            "That sticks-a-pack looks like a typing slip — "
            "count the sticks in one pack.")
    packs, leftover = divmod(sticks, a_pack)
    if packs < 1:
        raise EverydayError(
            "Those sticks do not fill even one pack — "
            "check both counts.")
    sale = (_paise(packs * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{sticks} stick(s) make {packs} pack(s), "
             f"{leftover} stick(s) left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "agarbatti_packs",
            "sticks": sticks, "sticks_a_pack": a_pack,
            "packs": packs, "leftover_sticks": leftover,
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the counts, price and cost entered. "
                    "Packaging, fragrance, breakage and "
                    "unsold packs are outside — the margin "
                    "is only against the cost entered."}


def _diya_batch(text: str) -> dict:
    """Clay and sale value for a batch of diyas (P41, creative).

    "diyas 200 diyas, clay 100 g each, clay ₹20 per kg, sell
    ₹15 each". Clay price and sell price optional, in order;
    a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"diyas\s+(\d+)\s+diyas?\s*,\s*clay\s+{num}\s*g\s+each"
        rf"(?:\s*,\s*clay\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: diyas 200 diyas, clay 100 g "
            "each, clay ₹20 per kg, sell ₹15 each.")
    diyas = int(match.group(1))
    if diyas < 1 or diyas > 1000000:
        raise EverydayError("Enter how many diyas, above zero.")
    clay_each = _entered_decimal(match.group(2))
    if clay_each <= 0 or clay_each > 5000:
        raise EverydayError(
            "That clay-a-diya looks like a typing slip — "
            "enter the grams one diya takes.")
    clay_kg = diyas * clay_each / 1000
    clay_cost = (_paise(clay_kg * _money_in(match.group(3)))
                 if match.group(3) is not None else None)
    sale = (_paise(diyas * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or clay_cost is None
              else sale - clay_cost)
    shown = (f"{diyas} diya(s) take "
             f"{_plain_number(_shown2(clay_kg))} kg of clay")
    if clay_cost is not None:
        shown += f", ₹{_plain_number(clay_cost)}"
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the clay cost")
    return {"ok": True, "action": "diya_batch",
            "diyas": diyas,
            "clay_grams_each": _shown2(clay_each),
            "clay_kg": _shown2(clay_kg),
            "clay_cost": (None if clay_cost is None
                          else float(clay_cost)),
            "sale_value": None if sale is None else float(sale),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the count, clay and prices entered. "
                    "Drying, firing fuel, breakage, paint "
                    "and unsold diyas are outside — the "
                    "margin is only against the clay cost."}


def _sugarcane_juice(text: str) -> dict:
    """Sugarcane juice glasses, litres and sale (P41).

    "sugarcane juice 100 glasses, 250 ml a glass, ₹30 a
    glass, cane ₹2000". Cane cost optional. Glass size and
    price are the stall's entered ones.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"sugarcane\s+juice\s+(\d+)\s+glasses?\s*,\s*{num}"
        rf"\s*ml\s+a\s+glass\s*,\s*rs\s*{num}\s+a\s+glass"
        rf"(?:\s*,\s*cane\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: sugarcane juice 100 glasses, "
            "250 ml a glass, ₹30 a glass, cane ₹2000.")
    glasses = int(match.group(1))
    if glasses < 1 or glasses > 1000000:
        raise EverydayError("Enter how many glasses, above zero.")
    ml_a_glass = _entered_decimal(match.group(2))
    if ml_a_glass <= 0 or ml_a_glass > 2000:
        raise EverydayError(
            "That glass size looks like a typing slip — "
            "enter the ml in one glass.")
    litres = glasses * ml_a_glass / 1000
    sale = _paise(glasses * _money_in(match.group(3)))
    cane = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    left = None if cane is None else sale - cane
    shown = (f"{glasses} glass(es) is "
             f"{_plain_number(_shown2(litres))} litres, "
             f"₹{_plain_number(sale)}")
    if left is not None:
        shown += (f" — ₹{_plain_number(abs(left))} "
                  f"{'left after' if left >= 0 else 'short of'} "
                  f"the cane cost entered")
    return {"ok": True, "action": "sugarcane_juice",
            "glasses": glasses,
            "ml_a_glass": _shown2(ml_a_glass),
            "juice_litres": _shown2(litres),
            "sale": float(sale),
            "cane_cost": None if cane is None else float(cane),
            "left_after_cane": (None if left is None
                                else float(left)),
            "output": shown + ".",
            "note": "From the glasses, size, price and cane "
                    "cost entered. Ice, lemon, ginger, cups, "
                    "machine power and unsold juice are "
                    "outside — Sangam does not judge the "
                    "juice itself."}


# P42-CREATIVE-EVERYDAY: banana dozen, papad packs, idli
# plates, panipuri plates, masala packets, rakhi batch,
# bangle sets, mango crates. Exact Decimal maths, paise-exact
# money, every rate/price/count the user's own entered number
# — no price feed, nothing judged for quality or taste.
def _banana_bunch(text: str) -> dict:
    """Bananas by the dozen, less spoilt ones (P42).

    "banana 20 dozen, ₹60 a dozen, spoilt 15 bananas".
    Spoilt optional. The dozen price is the seller's entered
    one; spoilt fruit raises the cost of each good banana.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"banana\s+(\d+)\s+dozen\s*,\s*rs\s*{num}\s+a\s+dozen"
        rf"(?:\s*,\s*spoilt\s+(\d+)\s+bananas?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: banana 20 dozen, ₹60 a dozen, "
            "spoilt 15 bananas.")
    dozen = int(match.group(1))
    if dozen < 1 or dozen > 100000:
        raise EverydayError("Enter how many dozen, above zero.")
    total_bananas = dozen * 12
    spoilt = (int(match.group(3))
              if match.group(3) is not None else None)
    if spoilt is not None and spoilt >= total_bananas:
        raise EverydayError(
            "Every banana spoilt leaves no good one to price "
            "— check the dozen and the spoilt count.")
    good = total_bananas - (spoilt or 0)
    total = _paise(dozen * _money_in(match.group(2)))
    per_good = _paise(total / good)
    shown = (f"{dozen} dozen is {total_bananas} banana(s), "
             f"₹{_plain_number(total)}")
    if spoilt:
        shown += f"; {good} good after {spoilt} spoilt"
    shown += f" — ₹{_plain_number(per_good)} a good banana"
    return {"ok": True, "action": "banana_bunch",
            "dozen": dozen, "bananas_total": total_bananas,
            "spoilt": spoilt, "good_bananas": good,
            "total_cost": float(total),
            "cost_per_good_banana": float(per_good),
            "output": shown + ".",
            "note": "From the dozen, price and spoilt count "
                    "entered. Ripeness, size and delivery are "
                    "the seller's side — Sangam does not "
                    "judge them."}


def _papad_packs(text: str) -> dict:
    """Papads into packs (P42, creative making).

    "papad 500 papads, 10 papads a pack, sell ₹60 a pack,
    cost ₹1800". Sell price and cost optional, in order; a
    missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"papad\s+(\d+)\s+papads?\s*,\s*(\d+)\s+papads?\s+a\s+pack"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+pack)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: papad 500 papads, 10 papads a "
            "pack, sell ₹60 a pack, cost ₹1800.")
    papads, a_pack = int(match.group(1)), int(match.group(2))
    if papads < 1 or papads > 10000000:
        raise EverydayError("Enter how many papads, above zero.")
    if a_pack < 1 or a_pack > 1000:
        raise EverydayError(
            "That papads-a-pack looks like a typing slip — "
            "count the papads in one pack.")
    packs, leftover = divmod(papads, a_pack)
    if packs < 1:
        raise EverydayError(
            "Those papads do not fill even one pack — "
            "check both counts.")
    sale = (_paise(packs * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{papads} papad(s) make {packs} pack(s), "
             f"{leftover} papad(s) left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "papad_packs",
            "papads": papads, "papads_a_pack": a_pack,
            "packs": packs, "leftover_papads": leftover,
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the counts, price and cost entered. "
                    "Drying, breakage, packing material and "
                    "unsold packs are outside — the margin "
                    "is only against the cost entered."}


def _idli_plates(text: str) -> dict:
    """Idli plates from a volume of batter (P42).

    "idli 5 litres batter, 50 ml an idli, 4 idlis a plate,
    sell ₹40 a plate". Sell price optional. Batter an idli
    is the maker's own entered figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"idli\s+{num}\s+litres?\s+batter\s*,\s*{num}\s*ml\s+an\s+idli"
        rf"\s*,\s*(\d+)\s+idlis?\s+a\s+plate"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+plate)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: idli 5 litres batter, 50 ml an "
            "idli, 4 idlis a plate, sell ₹40 a plate.")
    batter_ml = _entered_decimal(match.group(1)) * 1000
    ml_an_idli = _entered_decimal(match.group(2))
    if batter_ml <= 0 or batter_ml > 10000000:
        raise EverydayError(
            "Enter the batter in litres, above zero.")
    if ml_an_idli <= 0 or ml_an_idli > 1000:
        raise EverydayError(
            "That batter-an-idli looks like a typing slip — "
            "enter the ml one idli takes.")
    a_plate = int(match.group(3))
    if a_plate < 1 or a_plate > 100:
        raise EverydayError(
            "That idlis-a-plate looks like a typing slip — "
            "count the idlis on one plate.")
    idlis = math.floor(batter_ml / ml_an_idli)
    plates, leftover_idlis = divmod(idlis, a_plate)
    if plates < 1:
        raise EverydayError(
            "That batter does not fill even one plate — "
            "check the batter and the plate count.")
    leftover_ml = batter_ml - idlis * ml_an_idli
    sale = (_paise(plates * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    shown = (f"{_plain_number(_shown2(batter_ml / 1000))} "
             f"litre(s) of batter make {idlis} idli(s), "
             f"{plates} plate(s), {leftover_idlis} idli(s) and "
             f"{_plain_number(_shown2(leftover_ml))} ml left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    return {"ok": True, "action": "idli_plates",
            "batter_litres": _shown2(batter_ml / 1000),
            "ml_an_idli": _shown2(ml_an_idli),
            "idlis": idlis, "idlis_a_plate": a_plate,
            "plates": plates, "leftover_idlis": leftover_idlis,
            "leftover_batter_ml": _shown2(leftover_ml),
            "sale_value": None if sale is None else float(sale),
            "output": shown + ".",
            "note": "From the batter, ml an idli and plate "
                    "count entered. Fermenting, steaming "
                    "loss, chutney and sambar are outside — "
                    "Sangam does not judge the idlis."}


def _panipuri_plates(text: str) -> dict:
    """Panipuri plates less broken puris (P42).

    "panipuri 600 puris, broken 24 puris, 6 puris a plate,
    ₹30 a plate". Broken optional, before the plate count.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"panipuri\s+(\d+)\s+puris?"
        rf"(?:\s*,\s*broken\s+(\d+)\s+puris?)?"
        rf"\s*,\s*(\d+)\s+puris?\s+a\s+plate"
        rf"\s*,\s*rs\s*{num}\s+a\s+plate", raw)
    if not match:
        raise EverydayError(
            "Write it like: panipuri 600 puris, broken 24 "
            "puris, 6 puris a plate, ₹30 a plate.")
    puris = int(match.group(1))
    if puris < 1 or puris > 10000000:
        raise EverydayError("Enter how many puris, above zero.")
    broken = (int(match.group(2))
              if match.group(2) is not None else None)
    if broken is not None and broken >= puris:
        raise EverydayError(
            "Every puri broken leaves no plate to sell — "
            "check both counts.")
    good = puris - (broken or 0)
    a_plate = int(match.group(3))
    if a_plate < 1 or a_plate > 100:
        raise EverydayError(
            "That puris-a-plate looks like a typing slip — "
            "count the puris on one plate.")
    plates, leftover = divmod(good, a_plate)
    if plates < 1:
        raise EverydayError(
            "Those puris do not fill even one plate — "
            "check both counts.")
    sale = _paise(plates * _money_in(match.group(4)))
    shown = f"{good} good puri(s) make {plates} plate(s)"
    if leftover:
        shown += f", {leftover} puri(s) left"
    shown += f" — ₹{_plain_number(sale)} if all sell"
    return {"ok": True, "action": "panipuri_plates",
            "puris": puris, "broken": broken,
            "good_puris": good, "puris_a_plate": a_plate,
            "plates": plates, "leftover_puris": leftover,
            "sale": float(sale),
            "output": shown + ".",
            "note": "From the counts and plate price entered. "
                    "Filling, flavoured water, plates and "
                    "unsold puris are outside — Sangam does "
                    "not judge the taste."}


def _masala_packets(text: str) -> dict:
    """Masala by weight into packets (P42, creative making).

    "masala 5 kg, 100 g a packet, sell ₹45 a packet, cost
    ₹1200". Sell price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"masala\s+{num}\s*kg\s*,\s*{num}\s*g\s+a\s+packet"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+packet)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: masala 5 kg, 100 g a packet, "
            "sell ₹45 a packet, cost ₹1200.")
    total_g = _entered_decimal(match.group(1)) * 1000
    a_packet = _entered_decimal(match.group(2))
    if total_g <= 0 or total_g > 100000000:
        raise EverydayError("Enter the masala in kg, above zero.")
    if a_packet <= 0 or a_packet > 10000:
        raise EverydayError(
            "That grams-a-packet looks like a typing slip — "
            "enter the grams in one packet.")
    packets = math.floor(total_g / a_packet)
    if packets < 1:
        raise EverydayError(
            "That masala does not fill even one packet — "
            "check both weights.")
    leftover = total_g - packets * a_packet
    sale = (_paise(packets * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(total_g / 1000))} kg "
             f"makes {packets} packet(s), "
             f"{_plain_number(_shown2(leftover))} g left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "masala_packets",
            "masala_kg": _shown2(total_g / 1000),
            "grams_a_packet": _shown2(a_packet),
            "packets": packets,
            "leftover_g": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the weight, packet size, price and "
                    "cost entered. Grinding loss, packet "
                    "material, labels and unsold packets are "
                    "outside — the blend itself is never judged."}


def _rakhi_batch(text: str) -> dict:
    """Thread and sale value for a batch of rakhis (P42).

    "rakhi 200 rakhis, thread 30 cm each, thread ₹2 per
    metre, sell ₹20 each". Thread price and sell price
    optional, in order; margin is against thread only.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"rakhi\s+(\d+)\s+rakhis?\s*,\s*thread\s+{num}\s*cm\s+each"
        rf"(?:\s*,\s*thread\s+rs\s*{num}\s+per\s+metre)?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: rakhi 200 rakhis, thread 30 cm "
            "each, thread ₹2 per metre, sell ₹20 each.")
    rakhis = int(match.group(1))
    if rakhis < 1 or rakhis > 1000000:
        raise EverydayError("Enter how many rakhis, above zero.")
    cm_each = _entered_decimal(match.group(2))
    if cm_each <= 0 or cm_each > 200:
        raise EverydayError(
            "That thread-a-rakhi looks like a typing slip — "
            "enter the cm one rakhi takes.")
    metres = rakhis * cm_each / 100
    thread_cost = (_paise(metres * _money_in(match.group(3)))
                   if match.group(3) is not None else None)
    sale = (_paise(rakhis * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or thread_cost is None
              else sale - thread_cost)
    shown = (f"{rakhis} rakhi(s) take "
             f"{_plain_number(_shown2(metres))} metre(s) "
             f"of thread")
    if thread_cost is not None:
        shown += f", ₹{_plain_number(thread_cost)}"
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the thread cost")
    return {"ok": True, "action": "rakhi_batch",
            "rakhis": rakhis,
            "thread_cm_each": _shown2(cm_each),
            "thread_metres": _shown2(metres),
            "thread_cost": (None if thread_cost is None
                            else float(thread_cost)),
            "sale_value": None if sale is None else float(sale),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the count, thread and prices "
                    "entered. Beads, motifs, knots, packing "
                    "and unsold rakhis are outside — the "
                    "margin is only against the thread cost."}


def _bangle_sets(text: str) -> dict:
    """Bangles into sets, less broken ones (P42).

    "bangles 576 bangles, broken 12 bangles, 12 bangles a
    set, sell ₹120 a set". Broken and sell price optional,
    in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"bangles\s+(\d+)\s+bangles?"
        rf"(?:\s*,\s*broken\s+(\d+)\s+bangles?)?"
        rf"\s*,\s*(\d+)\s+bangles?\s+a\s+set"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+set)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: bangles 576 bangles, broken 12 "
            "bangles, 12 bangles a set, sell ₹120 a set.")
    bangles = int(match.group(1))
    if bangles < 1 or bangles > 10000000:
        raise EverydayError("Enter how many bangles, above zero.")
    broken = (int(match.group(2))
              if match.group(2) is not None else None)
    if broken is not None and broken >= bangles:
        raise EverydayError(
            "Every bangle broken leaves no set to sell — "
            "check both counts.")
    good = bangles - (broken or 0)
    a_set = int(match.group(3))
    if a_set < 1 or a_set > 100:
        raise EverydayError(
            "That bangles-a-set looks like a typing slip — "
            "count the bangles in one set.")
    sets, leftover = divmod(good, a_set)
    if sets < 1:
        raise EverydayError(
            "Those bangles do not fill even one set — "
            "check both counts.")
    sale = (_paise(sets * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    shown = f"{good} good bangle(s) make {sets} set(s)"
    if leftover:
        shown += f", {leftover} bangle(s) left"
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    return {"ok": True, "action": "bangle_sets",
            "bangles": bangles, "broken": broken,
            "good_bangles": good, "bangles_a_set": a_set,
            "sets": sets, "leftover_bangles": leftover,
            "sale_value": None if sale is None else float(sale),
            "output": shown + ".",
            "note": "From the counts and price entered. Size "
                    "mix, colours, boxes and unsold sets are "
                    "outside — Sangam does not judge the "
                    "bangles themselves."}


def _mango_crate(text: str) -> dict:
    """Mango crates by weight, less spoilt kg (P42).

    "mango 10 crates, 10 kg a crate, ₹80 per kg, spoilt
    5 kg". Spoilt optional. The per-kg price is the entered
    one; Sangam has no mango rate.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"mango\s+(\d+)\s+crates?\s*,\s*{num}\s*kg\s+a\s+crate"
        rf"\s*,\s*rs\s*{num}\s+per\s+kg"
        rf"(?:\s*,\s*spoilt\s+{num}\s*kg)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: mango 10 crates, 10 kg a crate, "
            "₹80 per kg, spoilt 5 kg.")
    crates = int(match.group(1))
    if crates < 1 or crates > 100000:
        raise EverydayError("Enter how many crates, above zero.")
    kg_a_crate = _entered_decimal(match.group(2))
    if kg_a_crate <= 0 or kg_a_crate > 100:
        raise EverydayError(
            "That kg-a-crate looks like a typing slip — "
            "enter the kg in one crate.")
    total_kg = crates * kg_a_crate
    spoilt = (_entered_decimal(match.group(4))
              if match.group(4) is not None else None)
    if spoilt is not None and spoilt >= total_kg:
        raise EverydayError(
            "Every kilo spoilt leaves nothing to sell — "
            "check the crates and the spoilt weight.")
    sellable = total_kg - (spoilt or 0)
    sale = _paise(sellable * _money_in(match.group(3)))
    shown = (f"{crates} crate(s) is "
             f"{_plain_number(_shown2(total_kg))} kg")
    if spoilt:
        shown += (f"; {_plain_number(_shown2(sellable))} kg "
                  f"sellable after "
                  f"{_plain_number(_shown2(spoilt))} kg spoilt")
    shown += f" — ₹{_plain_number(sale)}"
    return {"ok": True, "action": "mango_crate",
            "crates": crates,
            "kg_a_crate": _shown2(kg_a_crate),
            "total_kg": _shown2(total_kg),
            "spoilt_kg": None if spoilt is None else _shown2(spoilt),
            "sellable_kg": _shown2(sellable),
            "sale": float(sale),
            "output": shown + ".",
            "note": "From the crates, weight, price and "
                    "spoilt weight entered. Variety, ripeness, "
                    "crate weight and transport are the "
                    "buyer's and seller's own terms."}

def _samosa_batch(text: str) -> dict:
    """Samosas from a weight of dough (P43, creative making).

    "samosa 10 kg dough, 50 g dough a samosa, sell ₹15 each,
    cost ₹1200". Sell price and cost optional, in order; a
    missing one never fakes a margin. Dough a samosa is the
    maker's own entered figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"samosa\s+{num}\s*kg\s+dough\s*,\s*{num}\s*g\s+dough\s+a\s+samosa"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: samosa 10 kg dough, 50 g dough a "
            "samosa, sell ₹15 each, cost ₹1200.")
    total_g = _entered_decimal(match.group(1)) * 1000
    a_samosa = _entered_decimal(match.group(2))
    if total_g <= 0 or total_g > 100000000:
        raise EverydayError("Enter the dough in kg, above zero.")
    if a_samosa <= 0 or a_samosa > 1000:
        raise EverydayError(
            "That dough-a-samosa looks like a typing slip — "
            "enter the grams of dough one samosa takes.")
    samosas = math.floor(total_g / a_samosa)
    if samosas < 1:
        raise EverydayError(
            "That dough does not make even one samosa — "
            "check both weights.")
    leftover = total_g - samosas * a_samosa
    sale = (_paise(samosas * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(total_g / 1000))} kg of "
             f"dough makes {samosas} samosa(s), "
             f"{_plain_number(_shown2(leftover))} g left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "samosa_batch",
            "dough_kg": _shown2(total_g / 1000),
            "grams_a_samosa": _shown2(a_samosa),
            "samosas": samosas,
            "leftover_dough_g": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the dough, grams a samosa, price and "
                    "cost entered. Filling, frying oil, fuel "
                    "and unsold samosas are outside — the "
                    "margin is only against the cost entered."}


def _kite_batch(text: str) -> dict:
    """Kites cut from paper sheets (P43, creative making).

    "kite 50 sheets, 4 kites a sheet, sell ₹15 each, cost
    ₹400". Sell price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"kite\s+(\d+)\s+sheets?\s*,\s*(\d+)\s+kites?\s+a\s+sheet"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: kite 50 sheets, 4 kites a sheet, "
            "sell ₹15 each, cost ₹400.")
    sheets, a_sheet = int(match.group(1)), int(match.group(2))
    if sheets < 1 or sheets > 1000000:
        raise EverydayError("Enter how many sheets, above zero.")
    if a_sheet < 1 or a_sheet > 100:
        raise EverydayError(
            "That kites-a-sheet looks like a typing slip — "
            "count the kites one sheet gives.")
    kites = sheets * a_sheet
    sale = (_paise(kites * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = f"{sheets} sheet(s) make {kites} kite(s)"
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "kite_batch",
            "sheets": sheets, "kites_a_sheet": a_sheet,
            "kites": kites,
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the sheets, kites a sheet, price and "
                    "cost entered. Sticks, string, glue, torn "
                    "sheets and unsold kites are outside — "
                    "the margin is only against the cost "
                    "entered."}


def _leaf_plates(text: str) -> dict:
    """Leaf plates (pattal) from leaves (P43, creative making).

    "leaf plates 1000 leaves, 5 leaves a plate, sell ₹3 a
    plate". Sell price optional. Leaves a plate is the
    maker's own entered count.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"leaf\s+plates\s+(\d+)\s+leaves\s*,\s*(\d+)\s+leaves\s+a\s+plate"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+plate)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: leaf plates 1000 leaves, 5 leaves "
            "a plate, sell ₹3 a plate.")
    leaves, a_plate = int(match.group(1)), int(match.group(2))
    if leaves < 1 or leaves > 100000000:
        raise EverydayError("Enter how many leaves, above zero.")
    if a_plate < 1 or a_plate > 50:
        raise EverydayError(
            "That leaves-a-plate looks like a typing slip — "
            "count the leaves in one plate.")
    plates, leftover = divmod(leaves, a_plate)
    if plates < 1:
        raise EverydayError(
            "Those leaves do not make even one plate — "
            "check both counts.")
    sale = (_paise(plates * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    shown = (f"{leaves} leaves make {plates} plate(s), "
             f"{leftover} leaves left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    return {"ok": True, "action": "leaf_plates",
            "leaves": leaves, "leaves_a_plate": a_plate,
            "plates": plates, "leftover_leaves": leftover,
            "sale_value": None if sale is None else float(sale),
            "output": shown + ".",
            "note": "From the leaves, leaves a plate and price "
                    "entered. Torn or dry leaves, stitching "
                    "pins and unsold plates are outside."}


def _broom_batch(text: str) -> dict:
    """Brooms (jhadu) from a weight of grass (P43).

    "broom 20 kg grass, 250 g a broom, sell ₹60 each, cost
    ₹700". Sell price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"broom\s+{num}\s*kg\s+grass\s*,\s*{num}\s*g\s+a\s+broom"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: broom 20 kg grass, 250 g a broom, "
            "sell ₹60 each, cost ₹700.")
    total_g = _entered_decimal(match.group(1)) * 1000
    a_broom = _entered_decimal(match.group(2))
    if total_g <= 0 or total_g > 100000000:
        raise EverydayError("Enter the grass in kg, above zero.")
    if a_broom <= 0 or a_broom > 5000:
        raise EverydayError(
            "That grams-a-broom looks like a typing slip — "
            "enter the grams one broom takes.")
    brooms = math.floor(total_g / a_broom)
    if brooms < 1:
        raise EverydayError(
            "That grass does not make even one broom — "
            "check both weights.")
    leftover = total_g - brooms * a_broom
    sale = (_paise(brooms * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(total_g / 1000))} kg of "
             f"grass makes {brooms} broom(s), "
             f"{_plain_number(_shown2(leftover))} g left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "broom_batch",
            "grass_kg": _shown2(total_g / 1000),
            "grams_a_broom": _shown2(a_broom),
            "brooms": brooms,
            "leftover_grass_g": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the grass, grams a broom, price and "
                    "cost entered. Binding, handles, drying "
                    "loss and unsold brooms are outside — "
                    "the margin is only against the cost "
                    "entered."}


def _cotton_wicks(text: str) -> dict:
    """Cotton wicks (batti) into packs (P43, creative making).

    "wicks 500 g cotton, 2 g a wick, 100 wicks a pack, sell
    ₹20 a pack". Sell price optional. Two stages: cotton into
    wicks, wicks into packs, both leftovers shown.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"wicks\s+{num}\s*g\s+cotton\s*,\s*{num}\s*g\s+a\s+wick"
        rf"\s*,\s*(\d+)\s+wicks?\s+a\s+pack"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+pack)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: wicks 500 g cotton, 2 g a wick, "
            "100 wicks a pack, sell ₹20 a pack.")
    total_g = _entered_decimal(match.group(1))
    a_wick = _entered_decimal(match.group(2))
    if total_g <= 0 or total_g > 100000000:
        raise EverydayError("Enter the cotton in grams, above zero.")
    if a_wick <= 0 or a_wick > 100:
        raise EverydayError(
            "That grams-a-wick looks like a typing slip — "
            "enter the grams one wick takes.")
    a_pack = int(match.group(3))
    if a_pack < 1 or a_pack > 10000:
        raise EverydayError(
            "That wicks-a-pack looks like a typing slip — "
            "count the wicks in one pack.")
    wicks = math.floor(total_g / a_wick)
    packs, leftover_wicks = divmod(wicks, a_pack)
    if packs < 1:
        raise EverydayError(
            "That cotton does not fill even one pack — "
            "check the cotton and the pack count.")
    leftover_g = total_g - wicks * a_wick
    sale = (_paise(packs * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    shown = (f"{_plain_number(_shown2(total_g))} g of cotton "
             f"makes {wicks} wick(s), {packs} pack(s), "
             f"{leftover_wicks} wick(s) and "
             f"{_plain_number(_shown2(leftover_g))} g left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    return {"ok": True, "action": "cotton_wicks",
            "cotton_g": _shown2(total_g),
            "grams_a_wick": _shown2(a_wick),
            "wicks": wicks, "wicks_a_pack": a_pack,
            "packs": packs, "leftover_wicks": leftover_wicks,
            "leftover_cotton_g": _shown2(leftover_g),
            "sale_value": None if sale is None else float(sale),
            "output": shown + ".",
            "note": "From the cotton, grams a wick, pack count "
                    "and price entered. Rolling loss, packet "
                    "material and unsold packs are outside."}


def _jute_bags(text: str) -> dict:
    """Jute bags from a length of cloth (P43, creative making).

    "jute bags 30 metres cloth, 0.5 metres a bag, sell ₹120
    each, cost ₹1800". Sell price and cost optional, in order.
    Cloth a bag is the maker's own entered figure, seams and
    handles included by them or not at all.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"jute\s+bags\s+{num}\s+metres?\s+cloth"
        rf"\s*,\s*{num}\s+metres?\s+a\s+bag"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: jute bags 30 metres cloth, 0.5 "
            "metres a bag, sell ₹120 each, cost ₹1800.")
    cloth = _entered_decimal(match.group(1))
    a_bag = _entered_decimal(match.group(2))
    if cloth <= 0 or cloth > 1000000:
        raise EverydayError(
            "Enter the cloth in metres, above zero.")
    if a_bag <= 0 or a_bag > 10:
        raise EverydayError(
            "That metres-a-bag looks like a typing slip — "
            "enter the metres one bag takes.")
    bags = math.floor(cloth / a_bag)
    if bags < 1:
        raise EverydayError(
            "That cloth does not make even one bag — "
            "check both lengths.")
    leftover = cloth - bags * a_bag
    sale = (_paise(bags * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(cloth))} metre(s) of "
             f"cloth make {bags} bag(s), "
             f"{_plain_number(_shown2(leftover))} metre(s) left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "jute_bags",
            "cloth_metres": _shown2(cloth),
            "metres_a_bag": _shown2(a_bag),
            "bags": bags,
            "leftover_cloth_metres": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the cloth, metres a bag, price and "
                    "cost entered. Lining, handles, stitching, "
                    "printing and unsold bags are outside — "
                    "the margin is only against the cost "
                    "entered."}


def _metro_card(text: str) -> dict:
    """Metro card balance into trips (P43).

    "metro card ₹500, ₹30 a trip, 2 trips a day". Trips a day
    optional. The fare is the user's own entered one — Sangam
    has no live fare and will not invent one. Exact paise:
    trips are whole, the leftover balance is exact.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"metro\s+card\s+rs\s*{num}\s*,\s*rs\s*{num}\s+a\s+trip"
        rf"(?:\s*,\s*(\d+)\s+trips?\s+a\s+day)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: metro card ₹500, ₹30 a trip, "
            "2 trips a day.")
    balance = _paise(_money_in(match.group(1)))
    fare = _paise(_money_in(match.group(2)))
    trips = int(balance // fare)
    if trips < 1:
        raise EverydayError(
            "That balance does not cover even one trip at "
            "the fare entered — check both amounts. Sangam "
            "has no live fare to check against.")
    leftover = balance - trips * fare
    a_day = (int(match.group(3))
             if match.group(3) is not None else None)
    if a_day is not None and (a_day < 1 or a_day > 50):
        raise EverydayError(
            "That trips-a-day looks like a typing slip — "
            "enter the trips you make in a day.")
    full_days = trips // a_day if a_day else None
    shown = (f"₹{_plain_number(balance)} at "
             f"₹{_plain_number(fare)} a trip is {trips} "
             f"trip(s), ₹{_plain_number(leftover)} left")
    if full_days is not None:
        shown += (f" — {full_days} full day(s) at "
                  f"{a_day} trip(s) a day")
    return {"ok": True, "action": "metro_card",
            "balance": float(balance), "fare": float(fare),
            "trips": trips, "leftover": float(leftover),
            "trips_a_day": a_day, "full_days": full_days,
            "output": shown + ".",
            "note": "From the balance and fare entered. Card "
                    "deposit, discounts, fare changes and "
                    "expiry are outside — Sangam has no live "
                    "fare and does not check one."}


def _filter_candle(text: str) -> dict:
    """Water filter candle cost over time (P43).

    "filter candle ₹450, lasts 6 months, 3 years". Years
    optional; without it only the a-month and a-year cost is
    shown, no total is faked. How long a candle lasts is the
    user's own entered figure — no water-safety claim is made.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"filter\s+candle\s+rs\s*{num}\s*,\s*lasts\s+(\d+)\s+months?"
        rf"(?:\s*,\s*(\d+)\s+years?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: filter candle ₹450, lasts 6 "
            "months, 3 years.")
    price = _paise(_money_in(match.group(1)))
    months = int(match.group(2))
    if months < 1 or months > 60:
        raise EverydayError(
            "That lasts-months looks like a typing slip — "
            "enter how many months one candle lasts you.")
    years = (int(match.group(3))
             if match.group(3) is not None else None)
    if years is not None and (years < 1 or years > 50):
        raise EverydayError(
            "That years looks like a typing slip — enter "
            "the years to cover.")
    a_month = _paise(price / months)
    a_year = _paise(price * 12 / months)
    needed = (math.ceil(years * 12 / months)
              if years is not None else None)
    total = (_paise(needed * price)
             if needed is not None else None)
    shown = (f"₹{_plain_number(price)} lasting {months} "
             f"month(s) is ₹{_plain_number(a_month)} a month, "
             f"₹{_plain_number(a_year)} a year")
    if needed is not None:
        shown += (f" — {needed} candle(s) cover {years} "
                  f"year(s), ₹{_plain_number(total)} in all")
    return {"ok": True, "action": "filter_candle",
            "price": float(price), "lasts_months": months,
            "years": years, "candles_needed": needed,
            "total_cost": None if total is None else float(total),
            "cost_a_month": float(a_month),
            "cost_a_year": float(a_year),
            "output": shown + ".",
            "note": "From the price and months entered. Water "
                    "quality, other filter parts and service "
                    "visits are outside — Sangam does not say "
                    "when a candle should be changed."}



def _roti_batch(text: str) -> dict:
    """Rotis from a weight of flour (P44, creative making).

    "roti 5 kg flour, 40 g flour a roti, sell ₹10 each, cost
    ₹300". Sell price and cost optional, in order; a missing
    one never fakes a margin. Flour a roti is the maker's own
    entered figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"roti\s+{num}\s*kg\s+flour\s*,\s*{num}\s*g\s+flour\s+a\s+roti"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: roti 5 kg flour, 40 g flour a "
            "roti, sell ₹10 each, cost ₹300.")
    total_g = _entered_decimal(match.group(1)) * 1000
    a_roti = _entered_decimal(match.group(2))
    if total_g <= 0 or total_g > 100000000:
        raise EverydayError("Enter the flour in kg, above zero.")
    if a_roti <= 0 or a_roti > 500:
        raise EverydayError(
            "That flour-a-roti looks like a typing slip — "
            "enter the grams of flour one roti takes.")
    rotis = math.floor(total_g / a_roti)
    if rotis < 1:
        raise EverydayError(
            "That flour does not make even one roti — "
            "check both weights.")
    leftover = total_g - rotis * a_roti
    sale = (_paise(rotis * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(total_g / 1000))} kg of "
             f"flour makes {rotis} roti(s), "
             f"{_plain_number(_shown2(leftover))} g left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "roti_batch",
            "flour_kg": _shown2(total_g / 1000),
            "grams_a_roti": _shown2(a_roti),
            "rotis": rotis,
            "leftover_flour_g": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the flour, grams a roti, price and "
                    "cost entered. Water, rolling loss, fuel "
                    "and unsold rotis are outside — the "
                    "margin is only against the cost entered."}


def _chai_cups(text: str) -> dict:
    """Chai cups from a volume of milk (P44).

    "chai 10 litres milk, 100 ml milk a cup, sell ₹20 a cup,
    cost ₹900". Sell price and cost optional, in order. Milk
    a cup is the stall's own entered figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"chai\s+{num}\s+litres?\s+milk"
        rf"\s*,\s*{num}\s*ml\s+milk\s+a\s+cup"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+cup)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: chai 10 litres milk, 100 ml milk "
            "a cup, sell ₹20 a cup, cost ₹900.")
    total_ml = _entered_decimal(match.group(1)) * 1000
    a_cup = _entered_decimal(match.group(2))
    if total_ml <= 0 or total_ml > 100000000:
        raise EverydayError("Enter the milk in litres, above zero.")
    if a_cup <= 0 or a_cup > 1000:
        raise EverydayError(
            "That milk-a-cup looks like a typing slip — "
            "enter the ml of milk one cup takes.")
    cups = math.floor(total_ml / a_cup)
    if cups < 1:
        raise EverydayError(
            "That milk does not make even one cup — "
            "check both amounts.")
    leftover = total_ml - cups * a_cup
    sale = (_paise(cups * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(total_ml / 1000))} litre(s) "
             f"of milk make {cups} cup(s), "
             f"{_plain_number(_shown2(leftover))} ml left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "chai_cups",
            "milk_litres": _shown2(total_ml / 1000),
            "ml_a_cup": _shown2(a_cup),
            "cups": cups,
            "leftover_milk_ml": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the milk, ml a cup, price and cost "
                    "entered. Tea, sugar, water, fuel and "
                    "unsold cups are outside — the margin is "
                    "only against the cost entered."}


def _paneer_batch(text: str) -> dict:
    """Paneer from milk at the entered yield (P44).

    "paneer 20 litres milk, yield 180 g per litre, sell ₹400
    per kg, cost ₹1200". Sell price and cost optional, in
    order. The yield is the maker's own entered figure —
    Sangam does not know what a litre of milk gives.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"paneer\s+{num}\s+litres?\s+milk"
        rf"\s*,\s*yield\s+{num}\s*g\s+per\s+litre"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: paneer 20 litres milk, yield 180 "
            "g per litre, sell ₹400 per kg, cost ₹1200.")
    litres = _entered_decimal(match.group(1))
    yield_g = _entered_decimal(match.group(2))
    if litres <= 0 or litres > 1000000:
        raise EverydayError("Enter the milk in litres, above zero.")
    if yield_g <= 0 or yield_g > 1000:
        raise EverydayError(
            "That yield looks like a typing slip — enter "
            "the grams of paneer one litre gives you.")
    paneer_kg = litres * yield_g / 1000
    sale = (_paise(paneer_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(litres))} litre(s) of "
             f"milk at {_plain_number(_shown2(yield_g))} g a "
             f"litre give {_plain_number(_shown2(paneer_kg))} "
             f"kg of paneer")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "paneer_batch",
            "milk_litres": _shown2(litres),
            "yield_g_per_litre": _shown2(yield_g),
            "paneer_kg": _shown2(paneer_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the milk, yield, price and cost "
                    "entered. Whey, pressing loss, chilling "
                    "and unsold paneer are outside — Sangam "
                    "does not know your yield."}


def _dung_cakes(text: str) -> dict:
    """Dung cakes (upla) into packs (P44, creative making).

    "dung cakes 50 kg dung, 500 g a cake, 10 cakes a pack,
    sell ₹100 a pack". Sell price optional. Two stages: dung
    into cakes, cakes into packs, both leftovers shown.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"dung\s+cakes\s+{num}\s*kg\s+dung\s*,\s*{num}\s*g\s+a\s+cake"
        rf"\s*,\s*(\d+)\s+cakes?\s+a\s+pack"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+pack)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: dung cakes 50 kg dung, 500 g a "
            "cake, 10 cakes a pack, sell ₹100 a pack.")
    total_g = _entered_decimal(match.group(1)) * 1000
    a_cake = _entered_decimal(match.group(2))
    if total_g <= 0 or total_g > 100000000:
        raise EverydayError("Enter the dung in kg, above zero.")
    if a_cake <= 0 or a_cake > 5000:
        raise EverydayError(
            "That grams-a-cake looks like a typing slip — "
            "enter the grams one cake takes.")
    a_pack = int(match.group(3))
    if a_pack < 1 or a_pack > 1000:
        raise EverydayError(
            "That cakes-a-pack looks like a typing slip — "
            "count the cakes in one pack.")
    cakes = math.floor(total_g / a_cake)
    packs, leftover_cakes = divmod(cakes, a_pack)
    if packs < 1:
        raise EverydayError(
            "That dung does not fill even one pack — "
            "check the dung and the pack count.")
    leftover_g = total_g - cakes * a_cake
    sale = (_paise(packs * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    shown = (f"{_plain_number(_shown2(total_g / 1000))} kg of "
             f"dung makes {cakes} cake(s), {packs} pack(s), "
             f"{leftover_cakes} cake(s) and "
             f"{_plain_number(_shown2(leftover_g))} g left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    return {"ok": True, "action": "dung_cakes",
            "dung_kg": _shown2(total_g / 1000),
            "grams_a_cake": _shown2(a_cake),
            "cakes": cakes, "cakes_a_pack": a_pack,
            "packs": packs, "leftover_cakes": leftover_cakes,
            "leftover_dung_g": _shown2(leftover_g),
            "sale_value": None if sale is None else float(sale),
            "output": shown + ".",
            "note": "From the dung, grams a cake, pack count "
                    "and price entered. Drying loss, straw or "
                    "husk mixed in and unsold packs are "
                    "outside."}


def _handloom_sarees(text: str) -> dict:
    """Handloom sarees from a length of cloth (P44).

    "handloom 60 metres cloth, 6 metres a saree, sell ₹2500
    each, cost ₹18000". Sell price and cost optional, in
    order. Metres a saree is the weaver's own entered figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"handloom\s+{num}\s+metres?\s+cloth"
        rf"\s*,\s*{num}\s+metres?\s+a\s+saree"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: handloom 60 metres cloth, 6 "
            "metres a saree, sell ₹2500 each, cost ₹18000.")
    cloth = _entered_decimal(match.group(1))
    a_saree = _entered_decimal(match.group(2))
    if cloth <= 0 or cloth > 1000000:
        raise EverydayError(
            "Enter the cloth in metres, above zero.")
    if a_saree <= 0 or a_saree > 20:
        raise EverydayError(
            "That metres-a-saree looks like a typing slip — "
            "enter the metres one saree takes.")
    sarees = math.floor(cloth / a_saree)
    if sarees < 1:
        raise EverydayError(
            "That cloth does not make even one saree — "
            "check both lengths.")
    leftover = cloth - sarees * a_saree
    sale = (_paise(sarees * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(cloth))} metre(s) of "
             f"cloth make {sarees} saree(s), "
             f"{_plain_number(_shown2(leftover))} metre(s) left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "handloom_sarees",
            "cloth_metres": _shown2(cloth),
            "metres_a_saree": _shown2(a_saree),
            "sarees": sarees,
            "leftover_cloth_metres": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the cloth, metres a saree, price "
                    "and cost entered. Loom time, dye, borders "
                    "and unsold sarees are outside — the "
                    "margin is only against the cost entered."}


def _ration_kit(text: str) -> dict:
    """Ration quantities and cost at entered figures (P44).

    "ration 5 people, rice 5 kg a person at ₹3 per kg, wheat
    2 kg a person at ₹2 per kg". Wheat optional; without it
    no wheat figure is faked. Quantities and prices are the
    user's own entered ones — Sangam does not know any card,
    state or entitlement rule and has no live price.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"ration\s+(\d+)\s+people\s*,\s*rice\s+{num}\s*kg\s+a\s+person"
        rf"\s+at\s+rs\s*{num}\s+per\s+kg"
        rf"(?:\s*,\s*wheat\s+{num}\s*kg\s+a\s+person"
        rf"\s+at\s+rs\s*{num}\s+per\s+kg)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: ration 5 people, rice 5 kg a "
            "person at ₹3 per kg, wheat 2 kg a person at "
            "₹2 per kg.")
    people = int(match.group(1))
    if people < 1 or people > 1000:
        raise EverydayError(
            "Enter how many people, above zero.")
    rice_a_person = _entered_decimal(match.group(2))
    if rice_a_person <= 0 or rice_a_person > 50:
        raise EverydayError(
            "That rice-a-person looks like a typing slip — "
            "enter the kg of rice for one person.")
    rice_kg = people * rice_a_person
    rice_cost = _paise(rice_kg * _money_in(match.group(3)))
    wheat_kg = wheat_cost = None
    if match.group(4) is not None:
        wheat_a_person = _entered_decimal(match.group(4))
        if wheat_a_person <= 0 or wheat_a_person > 50:
            raise EverydayError(
                "That wheat-a-person looks like a typing "
                "slip — enter the kg of wheat for one person.")
        wheat_kg = people * wheat_a_person
        wheat_cost = _paise(wheat_kg * _money_in(match.group(5)))
    total = rice_cost + (wheat_cost or 0)
    shown = (f"{people} people: "
             f"{_plain_number(_shown2(rice_kg))} kg of rice, "
             f"₹{_plain_number(rice_cost)}")
    if wheat_kg is not None:
        shown += (f"; {_plain_number(_shown2(wheat_kg))} kg "
                  f"of wheat, ₹{_plain_number(wheat_cost)}")
    shown += f" — ₹{_plain_number(total)} in all"
    return {"ok": True, "action": "ration_kit",
            "people": people,
            "rice_kg": _shown2(rice_kg),
            "rice_cost": float(rice_cost),
            "wheat_kg": (None if wheat_kg is None
                         else _shown2(wheat_kg)),
            "wheat_cost": (None if wheat_cost is None
                           else float(wheat_cost)),
            "total_cost": float(total),
            "output": shown + ".",
            "note": "From the people, quantities and prices "
                    "entered. Sangam does not know any card, "
                    "state or entitlement rule and has no "
                    "live ration price — check your own "
                    "card and shop."}


def _cooler_water(text: str) -> dict:
    """Desert-cooler water use and refills (P44).

    "cooler tank 40 litres, uses 5 litres an hour, run 12
    hours". The use rate is the user's own entered figure —
    Sangam does not know what a cooler uses and makes no
    cooling claim.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"cooler\s+tank\s+{num}\s+litres?\s*,\s*uses\s+{num}"
        rf"\s+litres?\s+an\s+hour\s*,\s*run\s+{num}\s+hours?",
        raw)
    if not match:
        raise EverydayError(
            "Write it like: cooler tank 40 litres, uses 5 "
            "litres an hour, run 12 hours.")
    tank = _entered_decimal(match.group(1))
    an_hour = _entered_decimal(match.group(2))
    run = _entered_decimal(match.group(3))
    if tank <= 0 or tank > 100000:
        raise EverydayError(
            "Enter the tank in litres, above zero.")
    if an_hour <= 0 or an_hour > 1000:
        raise EverydayError(
            "That litres-an-hour looks like a typing slip — "
            "enter the litres the cooler uses in an hour.")
    if run <= 0 or run > 720:
        raise EverydayError(
            "That run-hours looks like a typing slip — "
            "enter the hours to run.")
    used = an_hour * run
    tanks = math.ceil(used / tank)
    leftover = tanks * tank - used
    hours_a_tank = tank / an_hour
    shown = (f"{_plain_number(_shown2(run))} hour(s) at "
             f"{_plain_number(_shown2(an_hour))} litre(s) an "
             f"hour use {_plain_number(_shown2(used))} "
             f"litre(s) — {tanks} tank(s), {tanks - 1} "
             f"refill(s), {_plain_number(_shown2(leftover))} "
             f"litre(s) left in the last tank; one tank "
             f"lasts {_plain_number(_shown2(hours_a_tank))} "
             f"hour(s)")
    return {"ok": True, "action": "cooler_water",
            "tank_litres": _shown2(tank),
            "litres_an_hour": _shown2(an_hour),
            "run_hours": _shown2(run),
            "water_used_litres": _shown2(used),
            "tanks_needed": tanks,
            "refills": tanks - 1,
            "leftover_litres": _shown2(leftover),
            "hours_a_tank": _shown2(hours_a_tank),
            "output": shown + ".",
            "note": "From the tank, use rate and hours "
                    "entered. Pads, pump, leaks and how cool "
                    "the room gets are outside — Sangam does "
                    "not know your cooler's use rate."}


def _dry_fruit_boxes(text: str) -> dict:
    """Dry-fruit gift boxes from a weight (P44).

    "dry fruit 10 kg, 250 g a box, sell ₹600 a box, cost
    ₹4500". Sell price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"dry\s+fruit\s+{num}\s*kg\s*,\s*{num}\s*g\s+a\s+box"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+box)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: dry fruit 10 kg, 250 g a box, "
            "sell ₹600 a box, cost ₹4500.")
    total_g = _entered_decimal(match.group(1)) * 1000
    a_box = _entered_decimal(match.group(2))
    if total_g <= 0 or total_g > 100000000:
        raise EverydayError(
            "Enter the dry fruit in kg, above zero.")
    if a_box <= 0 or a_box > 5000:
        raise EverydayError(
            "That grams-a-box looks like a typing slip — "
            "enter the grams one box holds.")
    boxes = math.floor(total_g / a_box)
    if boxes < 1:
        raise EverydayError(
            "That dry fruit does not fill even one box — "
            "check both weights.")
    leftover = total_g - boxes * a_box
    sale = (_paise(boxes * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(total_g / 1000))} kg of "
             f"dry fruit fills {boxes} box(es), "
             f"{_plain_number(_shown2(leftover))} g left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "dry_fruit_boxes",
            "dry_fruit_kg": _shown2(total_g / 1000),
            "grams_a_box": _shown2(a_box),
            "boxes": boxes,
            "leftover_g": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the weight, grams a box, price and "
                    "cost entered. The mix, boxes, ribbon and "
                    "unsold boxes are outside — Sangam does "
                    "not judge freshness or quality."}



def _clay_pot_batch(text: str) -> dict:
    """Clay pots (matka) from a weight of clay (P45).

    "clay pots 100 kg clay, 4 kg clay a pot, sell ₹250 each,
    cost ₹8000". Sell price and cost optional, in order; a
    missing one never fakes a margin. Clay a pot is the
    potter's own entered figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"clay\s+pots?\s+{num}\s*kg\s+clay\s*,\s*{num}\s*kg"
        rf"\s+clay\s+a\s+pot"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: clay pots 100 kg clay, 4 kg clay "
            "a pot, sell ₹250 each, cost ₹8000.")
    clay = _entered_decimal(match.group(1))
    a_pot = _entered_decimal(match.group(2))
    if clay <= 0 or clay > 1000000:
        raise EverydayError("Enter the clay in kg, above zero.")
    if a_pot <= 0 or a_pot > 50:
        raise EverydayError(
            "That clay-a-pot looks like a typing slip — "
            "enter the kg of clay one pot takes.")
    pots = math.floor(clay / a_pot)
    if pots < 1:
        raise EverydayError(
            "That clay does not make even one pot — "
            "check both weights.")
    leftover = clay - pots * a_pot
    sale = (_paise(pots * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(clay))} kg of clay "
             f"makes {pots} pot(s), "
             f"{_plain_number(_shown2(leftover))} kg left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "clay_pot_batch",
            "clay_kg": _shown2(clay),
            "kg_a_pot": _shown2(a_pot),
            "pots": pots,
            "leftover_clay_kg": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the clay, kg a pot, price and cost "
                    "entered. Drying and firing loss, breakage "
                    "and unsold pots are outside — the margin "
                    "is only against the cost entered."}


def _notebook_bundle(text: str) -> dict:
    """Notebooks (and pens) for a class of students (P45).

    "notebooks 40 students, 6 notebooks a student at ₹45
    each, pens 2 a student at ₹10 each". Pens optional;
    without them no pen figure is faked. Prices are the
    shop's entered ones.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"notebooks?\s+(\d+)\s+students?\s*,\s*(\d+)\s+notebooks?"
        rf"\s+a\s+student\s+at\s+rs\s*{num}\s+each"
        rf"(?:\s*,\s*pens?\s+(\d+)\s+a\s+student"
        rf"\s+at\s+rs\s*{num}\s+each)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: notebooks 40 students, 6 "
            "notebooks a student at ₹45 each, pens 2 a "
            "student at ₹10 each.")
    students = int(match.group(1))
    a_student = int(match.group(2))
    if students < 1 or students > 100000:
        raise EverydayError("Enter how many students, above zero.")
    if a_student < 1 or a_student > 50:
        raise EverydayError(
            "That notebooks-a-student looks like a typing "
            "slip — enter the notebooks for one student.")
    notebooks = students * a_student
    notebook_cost = _paise(notebooks * _money_in(match.group(3)))
    pens = pen_cost = None
    if match.group(4) is not None:
        pens_a_student = int(match.group(4))
        if pens_a_student < 1 or pens_a_student > 20:
            raise EverydayError(
                "That pens-a-student looks like a typing "
                "slip — enter the pens for one student.")
        pens = students * pens_a_student
        pen_cost = _paise(pens * _money_in(match.group(5)))
    total = notebook_cost + (pen_cost or 0)
    a_student_cost = _paise(total / students)
    shown = (f"{students} student(s): {notebooks} notebook(s), "
             f"₹{_plain_number(notebook_cost)}")
    if pens is not None:
        shown += f"; {pens} pen(s), ₹{_plain_number(pen_cost)}"
    shown += (f" — ₹{_plain_number(total)} in all, "
              f"₹{_plain_number(a_student_cost)} a student")
    return {"ok": True, "action": "notebook_bundle",
            "students": students,
            "notebooks": notebooks,
            "notebook_cost": float(notebook_cost),
            "pens": pens,
            "pen_cost": (None if pen_cost is None
                         else float(pen_cost)),
            "total_cost": float(total),
            "cost_a_student": float(a_student_cost),
            "output": shown + ".",
            "note": "From the students, counts and prices "
                    "entered. Covers, labels, bags and other "
                    "stationery are outside unless they are "
                    "already in the prices entered."}


def _cycle_repair(text: str) -> dict:
    """Cycle repair estimate: parts, labour, discount (P45).

    "cycle repair parts ₹450, labour ₹200, discount 10
    percent". Discount optional. The charges are the shop's
    entered ones — Sangam does not know a fair repair price.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"cycle\s+repair\s+parts\s+rs\s*{num}\s*,\s*labour"
        rf"\s+rs\s*{num}"
        rf"(?:\s*,\s*discount\s+{num}\s*(?:percent|%))?", raw)
    if not match:
        raise EverydayError(
            "Write it like: cycle repair parts ₹450, labour "
            "₹200, discount 10 percent.")
    parts = _paise(_money_in(match.group(1)))
    labour = _paise(_money_in(match.group(2)))
    subtotal = parts + labour
    discount = None
    if match.group(3) is not None:
        percent = _entered_decimal(match.group(3))
        if percent <= 0 or percent > 100:
            raise EverydayError(
                "That discount looks like a typing slip — "
                "enter a percent above 0 and at most 100.")
        discount = _paise(subtotal * percent / 100)
    total = subtotal - (discount or 0)
    shown = (f"Parts ₹{_plain_number(parts)} and labour "
             f"₹{_plain_number(labour)} come to "
             f"₹{_plain_number(subtotal)}")
    if discount is not None:
        shown += f", less ₹{_plain_number(discount)} discount"
    shown += f" — ₹{_plain_number(total)} to pay"
    return {"ok": True, "action": "cycle_repair",
            "parts": float(parts),
            "labour": float(labour),
            "subtotal": float(subtotal),
            "discount_amount": (None if discount is None
                                else float(discount)),
            "total": float(total),
            "output": shown + ".",
            "note": "From the parts, labour and discount "
                    "entered. Tax, pickup and any extra work "
                    "found later are outside — Sangam does "
                    "not know a fair repair charge."}


def _milk_packets(text: str) -> dict:
    """Milk packets a day over a run of days (P45).

    "milk packets 2 a day, 500 ml a packet, ₹30 a packet, 30
    days, missed 2 days". Missed days optional. Packet size
    and price are the entered ones — Sangam has no live
    packet price.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"milk\s+packets?\s+(\d+)\s+a\s+day\s*,\s*{num}\s*ml"
        rf"\s+a\s+packet\s*,\s*rs\s*{num}\s+a\s+packet"
        rf"\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*missed\s+(\d+)\s+days?)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: milk packets 2 a day, 500 ml a "
            "packet, ₹30 a packet, 30 days, missed 2 days.")
    a_day = int(match.group(1))
    ml_a_packet = _entered_decimal(match.group(2))
    days = int(match.group(4))
    if a_day < 1 or a_day > 100:
        raise EverydayError(
            "That packets-a-day looks like a typing slip — "
            "enter the packets taken in a day.")
    if ml_a_packet <= 0 or ml_a_packet > 5000:
        raise EverydayError(
            "That ml-a-packet looks like a typing slip — "
            "enter the ml in one packet, from its label.")
    if days < 1 or days > 366:
        raise EverydayError("Enter the days, from 1 to 366.")
    missed = (int(match.group(5))
              if match.group(5) is not None else None)
    if missed is not None and missed >= days:
        raise EverydayError(
            "Missed days leave no day taken — check the "
            "days and the missed days.")
    taken = days - (missed or 0)
    packets = a_day * taken
    litres = packets * ml_a_packet / 1000
    price = _money_in(match.group(3))
    total = _paise(packets * price)
    cost_a_day = _paise(a_day * price)
    shown = (f"{packets} packet(s) over {taken} day(s) is "
             f"{_plain_number(_shown2(litres))} litre(s) — "
             f"₹{_plain_number(total)} in all, "
             f"₹{_plain_number(cost_a_day)} a day")
    return {"ok": True, "action": "milk_packets",
            "packets_a_day": a_day,
            "ml_a_packet": _shown2(ml_a_packet),
            "days": days,
            "missed_days": missed,
            "days_taken": taken,
            "packets": packets,
            "total_litres": _shown2(litres),
            "total_cost": float(total),
            "cost_a_day": float(cost_a_day),
            "output": shown + ".",
            "note": "From the packets, size, price, days and "
                    "missed days entered. Delivery, curd and "
                    "other extras are outside — Sangam has "
                    "no live packet price."}


def _invitation_cards(text: str) -> dict:
    """Invitation cards with envelopes and delivery (P45).

    "invitations 500 cards at ₹25 a card, envelopes ₹5 each,
    delivery ₹400". Envelopes and delivery optional, in
    order; a missing one never fakes a charge. Rates are
    the printer's entered ones.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"invitations?\s+(\d+)\s+cards?\s+at\s+rs\s*{num}"
        rf"\s+a\s+card"
        rf"(?:\s*,\s*envelopes?\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*delivery\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: invitations 500 cards at ₹25 a "
            "card, envelopes ₹5 each, delivery ₹400.")
    cards = int(match.group(1))
    if cards < 1 or cards > 1000000:
        raise EverydayError("Enter how many cards, above zero.")
    card_cost = _paise(cards * _money_in(match.group(2)))
    envelope_cost = (_paise(cards * _money_in(match.group(3)))
                     if match.group(3) is not None else None)
    delivery = (_paise(_money_in(match.group(4)))
                if match.group(4) is not None else None)
    total = card_cost + (envelope_cost or 0) + (delivery or 0)
    a_card = _paise(total / cards)
    shown = (f"{cards} card(s), ₹{_plain_number(card_cost)}")
    if envelope_cost is not None:
        shown += (f"; envelopes ₹{_plain_number(envelope_cost)}")
    if delivery is not None:
        shown += f"; delivery ₹{_plain_number(delivery)}"
    shown += (f" — ₹{_plain_number(total)} in all, "
              f"₹{_plain_number(a_card)} a card")
    return {"ok": True, "action": "invitation_cards",
            "cards": cards,
            "card_cost": float(card_cost),
            "envelope_cost": (None if envelope_cost is None
                              else float(envelope_cost)),
            "delivery": (None if delivery is None
                         else float(delivery)),
            "total_cost": float(total),
            "cost_a_card": float(a_card),
            "output": shown + ".",
            "note": "From the cards, rates and delivery "
                    "entered. Design, extra inserts, sweets "
                    "and posting are outside unless they are "
                    "already in the rates entered."}


def _seed_packets(text: str) -> dict:
    """Seed packets at the entered sprout rate (P45).

    "seed packets 20 packets, 400 seeds a packet, sprout 75
    percent, cost ₹60 a packet". Cost optional. The sprout
    rate is the entered one — Sangam does not know what a
    packet of seed will do.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"seed\s+packets?\s+(\d+)\s+packets?\s*,\s*(\d+)\s+seeds?"
        rf"\s+a\s+packet\s*,\s*sprout\s+{num}\s*(?:percent|%)"
        rf"(?:\s*,\s*cost\s+rs\s*{num}\s+a\s+packet)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: seed packets 20 packets, 400 "
            "seeds a packet, sprout 75 percent, cost ₹60 a "
            "packet.")
    packets = int(match.group(1))
    a_packet = int(match.group(2))
    if packets < 1 or packets > 100000:
        raise EverydayError("Enter how many packets, above zero.")
    if a_packet < 1 or a_packet > 1000000:
        raise EverydayError(
            "That seeds-a-packet looks like a typing slip — "
            "enter the seeds in one packet, from its label.")
    percent = _entered_decimal(match.group(3))
    if percent <= 0 or percent > 100:
        raise EverydayError(
            "That sprout percent looks like a typing slip — "
            "enter a percent above 0 and at most 100.")
    seeds = packets * a_packet
    expected = seeds * percent / 100
    if expected < 1:
        raise EverydayError(
            "That works out to less than one sprouted seed "
            "— check the packets, seeds and sprout percent.")
    total_cost = (_paise(packets * _money_in(match.group(4)))
                  if match.group(4) is not None else None)
    per_1000 = (None if total_cost is None
                else _paise(total_cost * 1000 / expected))
    shown = (f"{packets} packet(s) hold {seeds:,} seed(s); "
             f"at {_plain_number(_shown2(percent))} percent "
             f"sprouting, about "
             f"{_plain_number(_shown2(expected))} sprout")
    if total_cost is not None:
        shown += (f" — ₹{_plain_number(total_cost)} in all, "
                  f"₹{_plain_number(per_1000)} for every "
                  f"1,000 sprouted")
    return {"ok": True, "action": "seed_packets",
            "packets": packets,
            "seeds_a_packet": a_packet,
            "seeds": seeds,
            "sprout_percent": _shown2(percent),
            "expected_sprouted": _shown2(expected),
            "total_cost": (None if total_cost is None
                           else float(total_cost)),
            "cost_per_1000_sprouted": (None if per_1000 is None
                                       else float(per_1000)),
            "output": shown + ".",
            "note": "From the packets, seeds, sprout percent "
                    "and cost entered. Sangam does not know "
                    "your seed, soil or weather — the sprout "
                    "count is only the entered rate worked "
                    "out."}


def _vegetable_crates(text: str) -> dict:
    """Vegetable crates bought a crate, sold a kilo (P45).

    "vegetables 20 crates, 15 kg a crate, cost ₹600 a crate,
    sell ₹60 per kg, spoilt 10 kg". Spoilt optional. Prices
    are the entered ones — Sangam has no live vegetable rate.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"vegetables?\s+(\d+)\s+crates?\s*,\s*{num}\s*kg"
        rf"\s+a\s+crate\s*,\s*cost\s+rs\s*{num}\s+a\s+crate"
        rf"\s*,\s*sell\s+rs\s*{num}\s+per\s+kg"
        rf"(?:\s*,\s*spoilt\s+{num}\s*kg)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: vegetables 20 crates, 15 kg a "
            "crate, cost ₹600 a crate, sell ₹60 per kg, "
            "spoilt 10 kg.")
    crates = int(match.group(1))
    kg_a_crate = _entered_decimal(match.group(2))
    if crates < 1 or crates > 100000:
        raise EverydayError("Enter how many crates, above zero.")
    if kg_a_crate <= 0 or kg_a_crate > 100:
        raise EverydayError(
            "That kg-a-crate looks like a typing slip — "
            "enter the kg in one crate.")
    total_kg = crates * kg_a_crate
    spoilt = (_entered_decimal(match.group(5))
              if match.group(5) is not None else None)
    if spoilt is not None and spoilt >= total_kg:
        raise EverydayError(
            "Every kilo spoilt leaves nothing to sell — "
            "check the crates and the spoilt weight.")
    sellable = total_kg - (spoilt or 0)
    total_cost = _paise(crates * _money_in(match.group(3)))
    sale = _paise(sellable * _money_in(match.group(4)))
    margin = sale - total_cost
    shown = (f"{crates} crate(s) is "
             f"{_plain_number(_shown2(total_kg))} kg")
    if spoilt:
        shown += (f"; {_plain_number(_shown2(sellable))} kg "
                  f"sellable after "
                  f"{_plain_number(_shown2(spoilt))} kg spoilt")
    shown += (f" — ₹{_plain_number(sale)} if all sells, "
              f"₹{_plain_number(abs(margin))} "
              f"{'over' if margin >= 0 else 'short of'} "
              f"the ₹{_plain_number(total_cost)} crate cost")
    return {"ok": True, "action": "vegetable_crates",
            "crates": crates,
            "kg_a_crate": _shown2(kg_a_crate),
            "total_kg": _shown2(total_kg),
            "spoilt_kg": (None if spoilt is None
                          else _shown2(spoilt)),
            "sellable_kg": _shown2(sellable),
            "total_cost": float(total_cost),
            "sale_value": float(sale),
            "margin": float(margin),
            "output": shown + ".",
            "note": "From the crates, weight, prices and "
                    "spoilt weight entered. Transport, stall "
                    "fees, crate weight and unsold vegetables "
                    "are outside — Sangam has no live "
                    "vegetable rate."}


def _soap_bars(text: str) -> dict:
    """Soap bars from a weight of base (P45, creative making).

    "soap 5 kg base, 100 g a bar, sell ₹60 a bar, cost
    ₹1200". Sell price and cost optional, in order; a
    missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"soap\s+{num}\s*kg\s+base\s*,\s*{num}\s*g\s+a\s+bar"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+a\s+bar)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: soap 5 kg base, 100 g a bar, "
            "sell ₹60 a bar, cost ₹1200.")
    total_g = _entered_decimal(match.group(1)) * 1000
    a_bar = _entered_decimal(match.group(2))
    if total_g <= 0 or total_g > 100000000:
        raise EverydayError("Enter the base in kg, above zero.")
    if a_bar <= 0 or a_bar > 1000:
        raise EverydayError(
            "That grams-a-bar looks like a typing slip — "
            "enter the grams one bar takes.")
    bars = math.floor(total_g / a_bar)
    if bars < 1:
        raise EverydayError(
            "That base does not make even one bar — "
            "check both weights.")
    leftover = total_g - bars * a_bar
    sale = (_paise(bars * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(total_g / 1000))} kg of "
             f"base makes {bars} bar(s), "
             f"{_plain_number(_shown2(leftover))} g left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "soap_bars",
            "base_kg": _shown2(total_g / 1000),
            "grams_a_bar": _shown2(a_bar),
            "bars": bars,
            "leftover_base_g": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the base, grams a bar, price and "
                    "cost entered. Fragrance, colour, moulds, "
                    "wrapping and unsold bars are outside — "
                    "Sangam does not judge the soap itself."}

def _bamboo_baskets(text: str) -> dict:
    """Bamboo baskets from poles (P46, creative making).

    "bamboo baskets 20 poles, 2 baskets a pole, sell ₹180
    each, cost ₹1500". Sell price and cost optional, in
    order; a missing one never fakes a margin. Baskets a
    pole is the maker's own entered figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"bamboo\s+baskets?\s+(\d+)\s+poles?\s*,\s*(\d+)\s+baskets?"
        rf"\s+a\s+pole"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: bamboo baskets 20 poles, 2 "
            "baskets a pole, sell ₹180 each, cost ₹1500.")
    poles = int(match.group(1))
    a_pole = int(match.group(2))
    if poles < 1 or poles > 100000:
        raise EverydayError("Enter how many poles, above zero.")
    if a_pole < 1 or a_pole > 50:
        raise EverydayError(
            "That baskets-a-pole looks like a typing slip "
            "— enter the baskets one pole makes.")
    baskets = poles * a_pole
    sale = (_paise(baskets * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = f"{poles} pole(s) make {baskets} basket(s)"
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "bamboo_baskets",
            "poles": poles,
            "baskets_a_pole": a_pole,
            "baskets": baskets,
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the poles, baskets a pole, price "
                    "and cost entered. Splitting waste, "
                    "binding, colour and unsold baskets are "
                    "outside — the margin is only against "
                    "the cost entered."}


def _scrap_sale(text: str) -> dict:
    """Scrap (raddi) sold by weight: paper, plastic, iron (P46).

    "scrap paper 45 kg at ₹14 per kg, plastic 8 kg at ₹10
    per kg, iron 3 kg at ₹25 per kg". Plastic and iron
    optional, in order; a missing one never fakes an
    amount. Rates are the buyer's entered ones — Sangam
    has no live scrap rate.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"scrap\s+paper\s+{num}\s*kg\s+at\s+rs\s*{num}\s+per\s+kg"
        rf"(?:\s*,\s*plastic\s+{num}\s*kg\s+at\s+rs\s*{num}"
        rf"\s+per\s+kg)?"
        rf"(?:\s*,\s*iron\s+{num}\s*kg\s+at\s+rs\s*{num}"
        rf"\s+per\s+kg)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: scrap paper 45 kg at ₹14 per "
            "kg, plastic 8 kg at ₹10 per kg, iron 3 kg at "
            "₹25 per kg.")
    parts = []
    for label, kg_group, rate_group in (
            ("paper", 1, 2), ("plastic", 3, 4), ("iron", 5, 6)):
        if match.group(kg_group) is None:
            parts.append((label, None, None))
            continue
        kg = _entered_decimal(match.group(kg_group))
        if kg <= 0 or kg > 100000:
            raise EverydayError(
                f"Enter the {label} in kg, above zero.")
        amount = _paise(kg * _money_in(match.group(rate_group)))
        parts.append((label, kg, amount))
    total = sum(amount for _label, _kg, amount in parts
                if amount is not None)
    shown = "; ".join(
        f"{label} {_plain_number(_shown2(kg))} kg, "
        f"₹{_plain_number(amount)}"
        for label, kg, amount in parts if amount is not None)
    shown += f" — ₹{_plain_number(total)} in all"
    return {"ok": True, "action": "scrap_sale",
            "paper_kg": _shown2(parts[0][1]),
            "paper_amount": float(parts[0][2]),
            "plastic_kg": (None if parts[1][1] is None
                           else _shown2(parts[1][1])),
            "plastic_amount": (None if parts[1][2] is None
                               else float(parts[1][2])),
            "iron_kg": (None if parts[2][1] is None
                        else _shown2(parts[2][1])),
            "iron_amount": (None if parts[2][2] is None
                            else float(parts[2][2])),
            "total": float(total),
            "output": shown + ".",
            "note": "From the weights and per-kg rates "
                    "entered. Weighing differences and any "
                    "material not entered are outside — "
                    "Sangam has no live scrap rate."}


def _steel_utensils(text: str) -> dict:
    """Steel utensils bought by weight (P46).

    "steel utensils 12.5 kg at ₹450 per kg, making ₹800".
    Making charge optional. The per-kg rate is the shop's
    entered one — Sangam has no live steel rate.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"steel\s+utensils?\s+{num}\s*kg\s+at\s+rs\s*{num}"
        rf"\s+per\s+kg"
        rf"(?:\s*,\s*making\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: steel utensils 12.5 kg at ₹450 "
            "per kg, making ₹800.")
    kg = _entered_decimal(match.group(1))
    if kg <= 0 or kg > 10000:
        raise EverydayError(
            "That weight looks like a typing slip — enter "
            "the utensils' weight in kg.")
    metal = _paise(kg * _money_in(match.group(2)))
    making = (_paise(_money_in(match.group(3)))
              if match.group(3) is not None else None)
    total = metal + (making or 0)
    per_kg = _paise(total / kg)
    shown = (f"{_plain_number(_shown2(kg))} kg of utensils "
             f"comes to ₹{_plain_number(metal)}")
    if making is not None:
        shown += f", plus ₹{_plain_number(making)} making"
    shown += (f" — ₹{_plain_number(total)} in all, "
              f"₹{_plain_number(per_kg)} a kg")
    return {"ok": True, "action": "steel_utensils",
            "weight_kg": _shown2(kg),
            "metal_cost": float(metal),
            "making": None if making is None else float(making),
            "total_cost": float(total),
            "cost_per_kg": float(per_kg),
            "output": shown + ".",
            "note": "From the weight, per-kg rate and "
                    "making charge entered. Old-utensil "
                    "exchange, polish and brand are outside "
                    "— Sangam has no live steel rate."}


def _kulfi_batch(text: str) -> dict:
    """Kulfi from a volume of mix (P46, creative making).

    "kulfi 4.8 litres mix, 80 ml a kulfi, sell ₹30 each,
    cost ₹600". Sell price and cost optional, in order; a
    missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"kulfi\s+{num}\s*litres?\s+mix\s*,\s*{num}\s*ml"
        rf"\s+a\s+kulfi"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: kulfi 4.8 litres mix, 80 ml a "
            "kulfi, sell ₹30 each, cost ₹600.")
    total_ml = _entered_decimal(match.group(1)) * 1000
    a_kulfi = _entered_decimal(match.group(2))
    if total_ml <= 0 or total_ml > 100000000:
        raise EverydayError("Enter the mix in litres, above zero.")
    if a_kulfi <= 0 or a_kulfi > 1000:
        raise EverydayError(
            "That ml-a-kulfi looks like a typing slip — "
            "enter the ml one kulfi takes.")
    kulfis = math.floor(total_ml / a_kulfi)
    if kulfis < 1:
        raise EverydayError(
            "That mix does not make even one kulfi — "
            "check both amounts.")
    leftover = total_ml - kulfis * a_kulfi
    sale = (_paise(kulfis * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(total_ml / 1000))} "
             f"litre(s) of mix makes {kulfis} kulfi(s), "
             f"{_plain_number(_shown2(leftover))} ml left")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "kulfi_batch",
            "mix_litres": _shown2(total_ml / 1000),
            "ml_a_kulfi": _shown2(a_kulfi),
            "kulfis": kulfis,
            "leftover_ml": _shown2(leftover),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the mix, ml a kulfi, price and "
                    "cost entered. Sticks, freezing, melting "
                    "and unsold kulfis are outside — Sangam "
                    "does not judge the kulfi itself."}


def _mushroom_bags(text: str) -> dict:
    """Mushroom bags at the entered harvest a bag (P46).

    "mushroom 40 bags, harvest 2 kg a bag, sell ₹180 per
    kg, spoilt 5 kg, cost ₹3600". Spoilt and cost optional,
    in order. The harvest is the grower's entered figure —
    Sangam does not know what a bag will give.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"mushrooms?\s+(\d+)\s+bags?\s*,\s*harvest\s+{num}\s*kg"
        rf"\s+a\s+bag\s*,\s*sell\s+rs\s*{num}\s+per\s+kg"
        rf"(?:\s*,\s*spoilt\s+{num}\s*kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: mushroom 40 bags, harvest 2 kg "
            "a bag, sell ₹180 per kg, spoilt 5 kg, cost "
            "₹3600.")
    bags = int(match.group(1))
    harvest = _entered_decimal(match.group(2))
    if bags < 1 or bags > 100000:
        raise EverydayError("Enter how many bags, above zero.")
    if harvest <= 0 or harvest > 50:
        raise EverydayError(
            "That harvest-a-bag looks like a typing slip "
            "— enter the kg one bag gives, as you expect "
            "it.")
    total_kg = bags * harvest
    spoilt = (_entered_decimal(match.group(4))
              if match.group(4) is not None else None)
    if spoilt is not None and spoilt >= total_kg:
        raise EverydayError(
            "Every kilo spoilt leaves nothing to sell — "
            "check the bags, harvest and spoilt weight.")
    sellable = total_kg - (spoilt or 0)
    sale = _paise(sellable * _money_in(match.group(3)))
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = None if cost is None else sale - cost
    shown = (f"{bags} bag(s) at "
             f"{_plain_number(_shown2(harvest))} kg a bag "
             f"is {_plain_number(_shown2(total_kg))} kg")
    if spoilt:
        shown += (f"; {_plain_number(_shown2(sellable))} kg "
                  f"sellable after "
                  f"{_plain_number(_shown2(spoilt))} kg spoilt")
    shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "mushroom_bags",
            "bags": bags,
            "harvest_kg_a_bag": _shown2(harvest),
            "total_kg": _shown2(total_kg),
            "spoilt_kg": (None if spoilt is None
                          else _shown2(spoilt)),
            "sellable_kg": _shown2(sellable),
            "sale_value": float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the bags, harvest, price, spoilt "
                    "weight and cost entered. Spawn, room, "
                    "packing and unsold mushrooms are "
                    "outside — Sangam does not know what a "
                    "bag will give."}


def _saplings(text: str) -> dict:
    """Saplings with guards at the entered survive rate (P46).

    "saplings 200 saplings at ₹40 each, guards ₹60 each,
    survive 80 percent". Guards and survive optional, in
    order. The survive rate is the entered one — Sangam
    does not know the species, soil or weather.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"saplings?\s+(\d+)\s+saplings?\s+at\s+rs\s*{num}\s+each"
        rf"(?:\s*,\s*guards?\s+rs\s*{num}\s+each)?"
        rf"(?:\s*,\s*survive\s+{num}\s*(?:percent|%))?", raw)
    if not match:
        raise EverydayError(
            "Write it like: saplings 200 saplings at ₹40 "
            "each, guards ₹60 each, survive 80 percent.")
    saplings = int(match.group(1))
    if saplings < 1 or saplings > 1000000:
        raise EverydayError("Enter how many saplings, above zero.")
    sapling_cost = _paise(saplings * _money_in(match.group(2)))
    guard_cost = (_paise(saplings * _money_in(match.group(3)))
                  if match.group(3) is not None else None)
    total = sapling_cost + (guard_cost or 0)
    percent = alive = per_surviving = None
    if match.group(4) is not None:
        percent = _entered_decimal(match.group(4))
        if percent <= 0 or percent > 100:
            raise EverydayError(
                "That survive percent looks like a typing "
                "slip — enter a percent above 0 and at "
                "most 100.")
        alive = saplings * percent / 100
        if alive < 1:
            raise EverydayError(
                "That works out to less than one surviving "
                "sapling — check the saplings and survive "
                "percent.")
        per_surviving = _paise(total / alive)
    shown = (f"{saplings} sapling(s), "
             f"₹{_plain_number(sapling_cost)}")
    if guard_cost is not None:
        shown += f"; guards ₹{_plain_number(guard_cost)}"
    shown += f" — ₹{_plain_number(total)} in all"
    if alive is not None:
        shown += (f"; at "
                  f"{_plain_number(_shown2(percent))} percent "
                  f"surviving, about "
                  f"{_plain_number(_shown2(alive))} live, "
                  f"₹{_plain_number(per_surviving)} for each "
                  f"surviving one")
    return {"ok": True, "action": "saplings",
            "saplings": saplings,
            "sapling_cost": float(sapling_cost),
            "guard_cost": (None if guard_cost is None
                           else float(guard_cost)),
            "total_cost": float(total),
            "survive_percent": (None if percent is None
                                else _shown2(percent)),
            "expected_alive": (None if alive is None
                               else _shown2(alive)),
            "cost_per_surviving": (None if per_surviving is None
                                   else float(per_surviving)),
            "output": shown + ".",
            "note": "From the saplings, prices and survive "
                    "percent entered. Digging, watering and "
                    "fencing beyond the guards are outside "
                    "— Sangam does not know the species, "
                    "soil or weather."}


def _purifier_service(text: str) -> dict:
    """Water purifier service over a year (P46).

    "purifier service 4 visits a year at ₹800 a visit,
    filters ₹2400 a year". Filters optional. Charges are
    the entered ones — Sangam does not judge a service
    plan or the water.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"purifier\s+service\s+(\d+)\s+visits?\s+a\s+year"
        rf"\s+at\s+rs\s*{num}\s+a\s+visit"
        rf"(?:\s*,\s*filters?\s+rs\s*{num}\s+a\s+year)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: purifier service 4 visits a "
            "year at ₹800 a visit, filters ₹2400 a year.")
    visits = int(match.group(1))
    if visits < 1 or visits > 52:
        raise EverydayError(
            "That visits-a-year looks like a typing slip "
            "— enter the visits in one year.")
    visit_cost = _paise(visits * _money_in(match.group(2)))
    filters = (_paise(_money_in(match.group(3)))
               if match.group(3) is not None else None)
    total = visit_cost + (filters or 0)
    a_month = _paise(total / 12)
    shown = (f"{visits} visit(s) come to "
             f"₹{_plain_number(visit_cost)} a year")
    if filters is not None:
        shown += f", filters ₹{_plain_number(filters)}"
    shown += (f" — ₹{_plain_number(total)} a year, "
              f"₹{_plain_number(a_month)} a month")
    return {"ok": True, "action": "purifier_service",
            "visits_a_year": visits,
            "visit_cost": float(visit_cost),
            "filters_a_year": (None if filters is None
                               else float(filters)),
            "total_a_year": float(total),
            "cost_a_month": float(a_month),
            "output": shown + ".",
            "note": "From the visits, charge and filters "
                    "entered. Parts beyond the filters and "
                    "plan terms are outside — Sangam does "
                    "not judge the plan or the water."}


def _umbrella_stock(text: str) -> dict:
    """Umbrella stock less damaged pieces (P46).

    "umbrellas 50 umbrellas, cost ₹220 each, sell ₹350
    each, damaged 3". Damaged optional. Prices are the
    entered ones — Sangam has no live umbrella price.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"umbrellas?\s+(\d+)\s+umbrellas?\s*,\s*cost\s+rs"
        rf"\s*{num}\s+each\s*,\s*sell\s+rs\s*{num}\s+each"
        rf"(?:\s*,\s*damaged\s+(\d+))?", raw)
    if not match:
        raise EverydayError(
            "Write it like: umbrellas 50 umbrellas, cost "
            "₹220 each, sell ₹350 each, damaged 3.")
    umbrellas = int(match.group(1))
    if umbrellas < 1 or umbrellas > 1000000:
        raise EverydayError(
            "Enter how many umbrellas, above zero.")
    damaged = (int(match.group(4))
               if match.group(4) is not None else None)
    if damaged is not None and damaged >= umbrellas:
        raise EverydayError(
            "Every umbrella damaged leaves nothing to "
            "sell — check both counts.")
    sellable = umbrellas - (damaged or 0)
    total_cost = _paise(umbrellas * _money_in(match.group(2)))
    sale = _paise(sellable * _money_in(match.group(3)))
    margin = sale - total_cost
    shown = f"{umbrellas} umbrella(s)"
    if damaged:
        shown += f", {sellable} sellable after {damaged} damaged"
    shown += (f" — ₹{_plain_number(sale)} if all sellable "
              f"sell, ₹{_plain_number(abs(margin))} "
              f"{'over' if margin >= 0 else 'short of'} the "
              f"₹{_plain_number(total_cost)} cost")
    return {"ok": True, "action": "umbrella_stock",
            "umbrellas": umbrellas,
            "damaged": damaged,
            "sellable": sellable,
            "total_cost": float(total_cost),
            "sale_value": float(sale),
            "margin": float(margin),
            "output": shown + ".",
            "note": "From the umbrellas, prices and damaged "
                    "count entered. Storage, season demand "
                    "and unsold umbrellas beyond the "
                    "damaged ones are outside — Sangam has "
                    "no live umbrella price."}

def _mustard_oil(text: str) -> dict:
    """Mustard oil pressed from seed (P47, creative making).

    "mustard oil 100 kg seed, 0.35 litre a kg, sell ₹180
    per litre, cost ₹8000". Sell price and cost optional,
    in order; a missing one never fakes a margin. The
    litre-a-kg yield is the maker's own entered figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"mustard\s+oil\s+{num}\s*kg\s+seed\s*,"
        rf"\s*{num}\s*litres?\s+a\s+kg"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+litre)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: mustard oil 100 kg seed, 0.35 "
            "litre a kg, sell ₹180 per litre, cost ₹8000.")
    seed_kg = _entered_decimal(match.group(1))
    a_kg = _entered_decimal(match.group(2))
    if seed_kg <= 0 or seed_kg > 100000:
        raise EverydayError("Enter the seed in kg, above zero.")
    if a_kg <= 0 or a_kg > 1:
        raise EverydayError(
            "That litre-a-kg looks like a typing slip — "
            "a kilo of seed cannot give over a litre of oil.")
    oil = seed_kg * a_kg
    sale = (_paise(oil * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(seed_kg))} kg of seed "
             f"presses {_plain_number(_shown2(oil))} litre(s) "
             f"of oil at the entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "mustard_oil",
            "seed_kg": _shown2(seed_kg),
            "litre_a_kg": _shown2(a_kg),
            "oil_litres": _shown2(oil),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the seed, yield, price and cost "
                    "entered. Oil cake, pressing charges "
                    "beyond the cost entered and unsold oil "
                    "are outside — Sangam does not know what "
                    "your seed will press."}


def _vermicompost(text: str) -> dict:
    """Vermicompost beds at the entered harvest (P47).

    "vermicompost 10 beds, 200 kg a bed, sell ₹8 per kg,
    cost ₹5000". Sell price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"vermicompost\s+(\d+)\s+beds?\s*,"
        rf"\s*{num}\s*kg\s+a\s+bed"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: vermicompost 10 beds, 200 kg "
            "a bed, sell ₹8 per kg, cost ₹5000.")
    beds = int(match.group(1))
    a_bed = _entered_decimal(match.group(2))
    if beds < 1 or beds > 100000:
        raise EverydayError("Enter how many beds, above zero.")
    if a_bed <= 0 or a_bed > 10000:
        raise EverydayError(
            "That kg-a-bed looks like a typing slip — "
            "enter the kg one bed gives.")
    total_kg = beds * a_bed
    sale = (_paise(total_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{beds} bed(s) give "
             f"{_plain_number(_shown2(total_kg))} kg of "
             f"vermicompost at the entered harvest")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "vermicompost",
            "beds": beds,
            "kg_a_bed": _shown2(a_bed),
            "total_kg": _shown2(total_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the beds, harvest, price and cost "
                    "entered. Worms, dung, watering, sieving "
                    "and unsold compost are outside — Sangam "
                    "does not know what a bed will give."}


def _beehive_honey(text: str) -> dict:
    """Beehive honey at the entered harvest a box (P47).

    "beehives 20 boxes, 12 kg honey a box, sell ₹400 per
    kg, cost ₹30000". Sell price and cost optional.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"beehives?\s+(\d+)\s+box(?:es)?\s*,"
        rf"\s*{num}\s*kg\s+honey\s+a\s+box"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: beehives 20 boxes, 12 kg honey "
            "a box, sell ₹400 per kg, cost ₹30000.")
    boxes = int(match.group(1))
    a_box = _entered_decimal(match.group(2))
    if boxes < 1 or boxes > 100000:
        raise EverydayError("Enter how many boxes, above zero.")
    if a_box <= 0 or a_box > 500:
        raise EverydayError(
            "That kg-a-box looks like a typing slip — "
            "enter the honey one box gives.")
    total_kg = boxes * a_box
    sale = (_paise(total_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{boxes} box(es) give "
             f"{_plain_number(_shown2(total_kg))} kg of "
             f"honey at the entered harvest")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "beehive_honey",
            "boxes": boxes,
            "kg_a_box": _shown2(a_box),
            "total_kg": _shown2(total_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the boxes, harvest, price and cost "
                    "entered. Frames, feeding, extracting, "
                    "jars and unsold honey are outside — "
                    "Sangam does not know what a box will "
                    "give, and has no live honey rate."}


def _silk_cocoons(text: str) -> dict:
    """Silk cocoon trays at the entered harvest (P47).

    "silk cocoons 50 trays, 8 kg a tray, sell ₹450 per
    kg, cost ₹60000". Sell price and cost optional.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"silk\s+cocoons?\s+(\d+)\s+trays?\s*,"
        rf"\s*{num}\s*kg\s+a\s+tray"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: silk cocoons 50 trays, 8 kg "
            "a tray, sell ₹450 per kg, cost ₹60000.")
    trays = int(match.group(1))
    a_tray = _entered_decimal(match.group(2))
    if trays < 1 or trays > 100000:
        raise EverydayError("Enter how many trays, above zero.")
    if a_tray <= 0 or a_tray > 500:
        raise EverydayError(
            "That kg-a-tray looks like a typing slip — "
            "enter the cocoons one tray gives.")
    total_kg = trays * a_tray
    sale = (_paise(total_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{trays} tray(s) give "
             f"{_plain_number(_shown2(total_kg))} kg of "
             f"cocoons at the entered harvest")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "silk_cocoons",
            "trays": trays,
            "kg_a_tray": _shown2(a_tray),
            "total_kg": _shown2(total_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the trays, harvest, price and cost "
                    "entered. Leaves, rearing room, disease "
                    "loss and unsold cocoons are outside — "
                    "Sangam does not know what a tray will "
                    "give, and has no live cocoon rate."}


def _cold_storage(text: str) -> dict:
    """Cold-storage bags by the month (P47).

    "cold storage 200 bags, 6 months, rent ₹120 a bag a
    month, handling ₹30 a bag". Handling optional.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"cold\s+storage\s+(\d+)\s+bags?\s*,"
        rf"\s*(\d+)\s+months?\s*,\s*rent\s+rs\s*{num}"
        rf"\s+a\s+bag\s+a\s+month"
        rf"(?:\s*,\s*handling\s+rs\s*{num}\s+a\s+bag)?",
        raw)
    if not match:
        raise EverydayError(
            "Write it like: cold storage 200 bags, 6 "
            "months, rent ₹120 a bag a month, handling "
            "₹30 a bag.")
    bags = int(match.group(1))
    months = int(match.group(2))
    if bags < 1 or bags > 1000000:
        raise EverydayError("Enter how many bags, above zero.")
    if months < 1 or months > 120:
        raise EverydayError(
            "That months count looks like a typing slip — "
            "enter the months stored, up to 120.")
    rent_total = _paise(bags * months
                        * _money_in(match.group(3)))
    handling = (_paise(bags * _money_in(match.group(4)))
                if match.group(4) is not None else None)
    total = rent_total + (handling or 0)
    per_month = _paise(total / months)
    shown = (f"{bags} bag(s) for {months} month(s) — "
             f"₹{_plain_number(rent_total)} rent")
    if handling is not None:
        shown += f" and ₹{_plain_number(handling)} handling"
    shown += (f", ₹{_plain_number(total)} in all, "
              f"₹{_plain_number(per_month)} a month")
    return {"ok": True, "action": "cold_storage",
            "bags": bags,
            "months": months,
            "rent_total": float(rent_total),
            "handling_total": (None if handling is None
                               else float(handling)),
            "total_cost": float(total),
            "per_month": float(per_month),
            "output": shown + ".",
            "note": "From the bags, months, rent and "
                    "handling entered. Weight loss, spoilage, "
                    "transport and price changes while stored "
                    "are outside — Sangam has no live storage "
                    "rate and does not judge storing."}


def _paan_leaves(text: str) -> dict:
    """Paan leaves sold a leaf, less spoilt (P47).

    "paan 40 bundles, 100 leaves a bundle, sell ₹2 a
    leaf, spoilt 200 leaves, cost ₹3000". Spoilt and
    cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"paan\s+(\d+)\s+bundles?\s*,"
        rf"\s*(\d+)\s+leaves\s+a\s+bundle\s*,"
        rf"\s*sell\s+rs\s*{num}\s+a\s+leaf"
        rf"(?:\s*,\s*spoilt\s+(\d+)\s+leaves)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: paan 40 bundles, 100 leaves "
            "a bundle, sell ₹2 a leaf, spoilt 200 leaves, "
            "cost ₹3000.")
    bundles = int(match.group(1))
    a_bundle = int(match.group(2))
    if bundles < 1 or bundles > 100000:
        raise EverydayError(
            "Enter how many bundles, above zero.")
    if a_bundle < 1 or a_bundle > 10000:
        raise EverydayError(
            "That leaves-a-bundle looks like a typing "
            "slip — enter the leaves in one bundle.")
    leaves = bundles * a_bundle
    spoilt = (int(match.group(4))
              if match.group(4) is not None else None)
    if spoilt is not None and spoilt >= leaves:
        raise EverydayError(
            "Every leaf spoilt leaves nothing to sell — "
            "check both counts.")
    sellable = leaves - (spoilt or 0)
    sale = _paise(sellable * _money_in(match.group(3)))
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = None if cost is None else sale - cost
    shown = (f"{bundles} bundle(s) is "
             f"{_plain_number(leaves)} leaf/leaves")
    if spoilt:
        shown += (f", {_plain_number(sellable)} sellable "
                  f"after {_plain_number(spoilt)} spoilt")
    shown += f" — ₹{_plain_number(sale)} if all sellable sell"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "paan_leaves",
            "bundles": bundles,
            "leaves_a_bundle": a_bundle,
            "leaves": leaves,
            "spoilt": spoilt,
            "sellable": sellable,
            "sale_value": float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the bundles, leaves, price, spoilt "
                    "count and cost entered. Lime, kattha, "
                    "supari and unsold leaves beyond the "
                    "spoilt ones are outside — Sangam has "
                    "no live paan rate."}


def _rice_milling(text: str) -> dict:
    """Rice milling at the entered out-turn (P47).

    "rice milling 100 quintal paddy, 67 kg rice per
    quintal, sell ₹2200 per quintal, cost ₹150000".
    Sell price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"rice\s+milling\s+{num}\s+quintals?\s+paddy\s*,"
        rf"\s*{num}\s*kg\s+rice\s+per\s+quintal"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+quintal)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: rice milling 100 quintal "
            "paddy, 67 kg rice per quintal, sell ₹2200 "
            "per quintal, cost ₹150000.")
    paddy = _entered_decimal(match.group(1))
    out_turn = _entered_decimal(match.group(2))
    if paddy <= 0 or paddy > 1000000:
        raise EverydayError(
            "Enter the paddy in quintals, above zero.")
    if out_turn <= 0 or out_turn > 100:
        raise EverydayError(
            "That kg-rice-per-quintal looks like a typing "
            "slip — a quintal of paddy cannot give over "
            "100 kg of rice.")
    rice_kg = paddy * out_turn
    rice_quintal = rice_kg / 100
    sale = (_paise(rice_quintal * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(paddy))} quintal of "
             f"paddy mills {_plain_number(_shown2(rice_kg))} "
             f"kg of rice at the entered out-turn")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "rice_milling",
            "paddy_quintal": _shown2(paddy),
            "kg_rice_per_quintal": _shown2(out_turn),
            "rice_kg": _shown2(rice_kg),
            "rice_quintal": _shown2(rice_quintal),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the paddy, out-turn, price and "
                    "cost entered. Husk, bran, broken rice, "
                    "drying and unsold rice are outside — "
                    "Sangam does not know your out-turn and "
                    "has no live rice rate."}


def _gym_members(text: str) -> dict:
    """Gym members against the monthly cost (P47).

    "gym 120 members, fee ₹800 a month, cost ₹60000 a
    month". Cost optional; without it no margin is faked.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"gym\s+(\d+)\s+members?\s*,\s*fee\s+rs\s*{num}"
        rf"\s+a\s+month"
        rf"(?:\s*,\s*cost\s+rs\s*{num}\s+a\s+month)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: gym 120 members, fee ₹800 a "
            "month, cost ₹60000 a month.")
    members = int(match.group(1))
    if members < 1 or members > 1000000:
        raise EverydayError(
            "Enter how many members, above zero.")
    income = _paise(members * _money_in(match.group(2)))
    cost = (_paise(_money_in(match.group(3)))
            if match.group(3) is not None else None)
    margin = None if cost is None else income - cost
    per_member = (None if cost is None
                  else _paise(cost / members))
    shown = (f"{members} member(s) bring "
             f"₹{_plain_number(income)} a month in fees")
    if margin is not None:
        shown += (f" — ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the ₹{_plain_number(cost)} monthly cost, "
                  f"₹{_plain_number(per_member)} of cost a "
                  f"member")
    return {"ok": True, "action": "gym_members",
            "members": members,
            "income": float(income),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "cost_per_member": (None if per_member is None
                                else float(per_member)),
            "output": shown + ".",
            "note": "From the members, fee and cost "
                    "entered. Joining fees, trainers beyond "
                    "the cost entered, equipment and members "
                    "leaving are outside — Sangam has no "
                    "live gym rate."}



def _jaggery_making(text: str) -> dict:
    """Jaggery boiled from cane at the entered out-turn (P48).

    "jaggery 10 tonne cane, 100 kg jaggery per tonne,
    sell ₹60 per kg, cost ₹45000". Sell price and cost
    optional, in order; a missing one never fakes a
    margin. The kg-per-tonne is the maker's own figure.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"jaggery\s+{num}\s+tonnes?\s+cane\s*,"
        rf"\s*{num}\s*kg\s+jaggery\s+per\s+tonne"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: jaggery 10 tonne cane, 100 "
            "kg jaggery per tonne, sell ₹60 per kg, "
            "cost ₹45000.")
    cane = _entered_decimal(match.group(1))
    per_tonne = _entered_decimal(match.group(2))
    if cane <= 0 or cane > 100000:
        raise EverydayError(
            "Enter the cane in tonnes, above zero.")
    if per_tonne <= 0 or per_tonne > 1000:
        raise EverydayError(
            "That kg-per-tonne looks like a typing slip "
            "— a tonne of cane cannot give over 1000 kg "
            "of jaggery.")
    jaggery_kg = cane * per_tonne
    sale = (_paise(jaggery_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(cane))} tonne of "
             f"cane makes {_plain_number(_shown2(jaggery_kg))} "
             f"kg of jaggery at the entered out-turn")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "jaggery_making",
            "cane_tonne": _shown2(cane),
            "kg_per_tonne": _shown2(per_tonne),
            "jaggery_kg": _shown2(jaggery_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the cane, out-turn, price and "
                    "cost entered. Crushing, fuel, lime, "
                    "moulding and unsold jaggery are "
                    "outside — Sangam does not know your "
                    "out-turn and has no live jaggery rate."}


def _cashew_kernels(text: str) -> dict:
    """Cashew kernels shelled from raw nuts (P48).

    "cashew 500 kg raw nuts, 24 kg kernel per 100 kg,
    sell ₹700 per kg, cost ₹90000". Sell price and
    cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"cashew\s+{num}\s*kg\s+raw\s+nuts\s*,"
        rf"\s*{num}\s*kg\s+kernel\s+per\s+100\s*kg"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: cashew 500 kg raw nuts, 24 "
            "kg kernel per 100 kg, sell ₹700 per kg, "
            "cost ₹90000.")
    raw_kg = _entered_decimal(match.group(1))
    per_100 = _entered_decimal(match.group(2))
    if raw_kg <= 0 or raw_kg > 1000000:
        raise EverydayError(
            "Enter the raw nuts in kg, above zero.")
    if per_100 <= 0 or per_100 > 100:
        raise EverydayError(
            "That kernel-per-100-kg looks like a typing "
            "slip — 100 kg of raw nuts cannot give over "
            "100 kg of kernel.")
    kernel_kg = raw_kg * per_100 / 100
    sale = (_paise(kernel_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(raw_kg))} kg of raw "
             f"nuts shells {_plain_number(_shown2(kernel_kg))} "
             f"kg of kernel at the entered out-turn")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "cashew_kernels",
            "raw_kg": _shown2(raw_kg),
            "kernel_per_100kg": _shown2(per_100),
            "kernel_kg": _shown2(kernel_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the raw nuts, out-turn, price "
                    "and cost entered. Shelling, grading, "
                    "broken kernels and unsold kernel are "
                    "outside — Sangam does not know your "
                    "out-turn and has no live cashew rate."}


def _rubber_tapping(text: str) -> dict:
    """Rubber latex a tree a month over the season (P48).

    "rubber 400 trees, 0.4 kg latex a tree a month, 10
    months, sell ₹180 per kg, cost ₹200000". Sell
    price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"rubber\s+(\d+)\s+trees?\s*,"
        rf"\s*{num}\s*kg\s+latex\s+a\s+tree\s+a\s+month"
        rf"\s*,\s*(\d+)\s+months?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: rubber 400 trees, 0.4 kg "
            "latex a tree a month, 10 months, sell "
            "₹180 per kg, cost ₹200000.")
    trees = int(match.group(1))
    a_tree = _entered_decimal(match.group(2))
    months = int(match.group(3))
    if trees < 1 or trees > 1000000:
        raise EverydayError("Enter how many trees, above zero.")
    if a_tree <= 0 or a_tree > 50:
        raise EverydayError(
            "That kg-a-tree-a-month looks like a typing "
            "slip — enter the latex one tree gives in "
            "a month.")
    if months < 1 or months > 12:
        raise EverydayError(
            "That months count looks like a typing slip "
            "— a tapping season fits in 12 months.")
    latex_kg = trees * a_tree * months
    sale = (_paise(latex_kg * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{trees} tree(s) give "
             f"{_plain_number(_shown2(latex_kg))} kg of "
             f"latex over {months} month(s) at the "
             f"entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "rubber_tapping",
            "trees": trees,
            "kg_a_tree_a_month": _shown2(a_tree),
            "months": months,
            "latex_kg": _shown2(latex_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the trees, yield, months, "
                    "price and cost entered. Tapping "
                    "wages beyond the cost entered, rain "
                    "days, sheet making and dry-rubber "
                    "content are outside — Sangam does "
                    "not know what a tree will give and "
                    "has no live rubber rate."}


def _tea_plucking(text: str) -> dict:
    """Tea green leaf plucked a worker a day (P48).

    "tea plucking 20 workers, 25 kg green leaf a
    worker a day, 26 days, wage ₹350 a worker a day".
    Wage optional; without it no wage bill is faked.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"tea\s+plucking\s+(\d+)\s+workers?\s*,"
        rf"\s*{num}\s*kg\s+green\s+leaf\s+a\s+worker"
        rf"\s+a\s+day\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*wage\s+rs\s*{num}\s+a\s+worker"
        rf"\s+a\s+day)?", raw)
    if not match:
        raise EverydayError(
            "Write it like: tea plucking 20 workers, "
            "25 kg green leaf a worker a day, 26 days, "
            "wage ₹350 a worker a day.")
    workers = int(match.group(1))
    a_worker = _entered_decimal(match.group(2))
    days = int(match.group(3))
    if workers < 1 or workers > 100000:
        raise EverydayError(
            "Enter how many workers, above zero.")
    if a_worker <= 0 or a_worker > 500:
        raise EverydayError(
            "That kg-a-worker-a-day looks like a typing "
            "slip — enter the leaf one worker plucks "
            "in a day.")
    if days < 1 or days > 366:
        raise EverydayError(
            "That days count looks like a typing slip "
            "— enter the plucking days, up to 366.")
    leaf_kg = workers * a_worker * days
    wage_total = (_paise(workers * days
                         * _money_in(match.group(4)))
                  if match.group(4) is not None else None)
    wage_per_kg = (None if wage_total is None
                   else _paise(wage_total / leaf_kg))
    shown = (f"{workers} worker(s) pluck "
             f"{_plain_number(_shown2(leaf_kg))} kg of "
             f"green leaf over {days} day(s) at the "
             f"entered rate")
    if wage_total is not None:
        shown += (f" — ₹{_plain_number(wage_total)} in "
                  f"wages, ₹{_plain_number(wage_per_kg)} "
                  f"of wage a kg of leaf")
    return {"ok": True, "action": "tea_plucking",
            "workers": workers,
            "kg_a_worker_a_day": _shown2(a_worker),
            "days": days,
            "leaf_kg": _shown2(leaf_kg),
            "wage_total": (None if wage_total is None
                           else float(wage_total)),
            "wage_per_kg": (None if wage_per_kg is None
                            else float(wage_per_kg)),
            "output": shown + ".",
            "note": "From the workers, leaf rate, days "
                    "and wage entered. Made-tea out-turn, "
                    "factory price, baskets, transport "
                    "and lean days are outside — Sangam "
                    "does not know what a worker will "
                    "pluck and has no live tea rate."}


def _fish_pond(text: str) -> dict:
    """Fish pond harvest from the survived count (P48).

    "fish pond 5000 fingerlings, survived 4000 fish,
    0.8 kg a fish, sell ₹200 per kg, cost ₹500000".
    Sell price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"fish\s+pond\s+(\d+)\s+fingerlings?\s*,"
        rf"\s*survived\s+(\d+)\s+fish\s*,"
        rf"\s*{num}\s*kg\s+a\s+fish"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: fish pond 5000 "
            "fingerlings, survived 4000 fish, 0.8 kg "
            "a fish, sell ₹200 per kg, cost ₹500000.")
    stocked = int(match.group(1))
    survived = int(match.group(2))
    a_fish = _entered_decimal(match.group(3))
    if stocked < 1 or stocked > 10000000:
        raise EverydayError(
            "Enter how many fingerlings, above zero.")
    if survived < 1 or survived > stocked:
        raise EverydayError(
            "More fish survived than were stocked — "
            "check both counts.")
    if a_fish <= 0 or a_fish > 100:
        raise EverydayError(
            "That kg-a-fish looks like a typing slip — "
            "enter the weight one fish reaches.")
    fish_kg = survived * a_fish
    sale = (_paise(fish_kg * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{survived} fish of {stocked} stocked "
             f"give {_plain_number(_shown2(fish_kg))} kg "
             f"at the entered weight")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "fish_pond",
            "fingerlings": stocked,
            "survived": survived,
            "kg_a_fish": _shown2(a_fish),
            "fish_kg": _shown2(fish_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the stocked, survived, weight, "
                    "price and cost entered. Feed beyond "
                    "the cost entered, pond rent, "
                    "harvesting and unsold fish are "
                    "outside — Sangam does not know how "
                    "many will survive and has no live "
                    "fish rate."}


def _coir_rope(text: str) -> dict:
    """Coir rope spun from fibre, metres a kilo (P48).

    "coir rope 100 kg fibre, 12 metres rope a kg,
    sell ₹8 per metre, cost ₹6000". Sell price and
    cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"coir\s+rope\s+{num}\s*kg\s+fibre\s*,"
        rf"\s*{num}\s*metres?\s+rope\s+a\s+kg"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+metre)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: coir rope 100 kg fibre, 12 "
            "metres rope a kg, sell ₹8 per metre, "
            "cost ₹6000.")
    fibre_kg = _entered_decimal(match.group(1))
    a_kg = _entered_decimal(match.group(2))
    if fibre_kg <= 0 or fibre_kg > 1000000:
        raise EverydayError(
            "Enter the fibre in kg, above zero.")
    if a_kg <= 0 or a_kg > 1000:
        raise EverydayError(
            "That metres-a-kg looks like a typing slip "
            "— enter the rope one kilo of fibre spins.")
    rope_metres = fibre_kg * a_kg
    sale = (_paise(rope_metres * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(fibre_kg))} kg of "
             f"fibre spins "
             f"{_plain_number(_shown2(rope_metres))} "
             f"metre(s) of rope at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "coir_rope",
            "fibre_kg": _shown2(fibre_kg),
            "metres_a_kg": _shown2(a_kg),
            "rope_metres": _shown2(rope_metres),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the fibre, metres-a-kg, price "
                    "and cost entered. Retting, spinning "
                    "wages beyond the cost entered, "
                    "wastage and unsold rope are outside "
                    "— Sangam does not know your rate and "
                    "has no live coir rate."}


def _turmeric_drying(text: str) -> dict:
    """Fresh turmeric dried down at the entered rate (P48).

    "turmeric 20 quintal fresh, 18 kg dry per
    quintal, sell ₹150 per kg, cost ₹40000". Sell
    price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"turmeric\s+{num}\s+quintals?\s+fresh\s*,"
        rf"\s*{num}\s*kg\s+dry\s+per\s+quintal"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: turmeric 20 quintal fresh, "
            "18 kg dry per quintal, sell ₹150 per kg, "
            "cost ₹40000.")
    fresh = _entered_decimal(match.group(1))
    per_quintal = _entered_decimal(match.group(2))
    if fresh <= 0 or fresh > 1000000:
        raise EverydayError(
            "Enter the fresh turmeric in quintals, "
            "above zero.")
    if per_quintal <= 0 or per_quintal > 100:
        raise EverydayError(
            "That kg-dry-per-quintal looks like a "
            "typing slip — a quintal fresh cannot dry "
            "to over 100 kg.")
    dry_kg = fresh * per_quintal
    sale = (_paise(dry_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(fresh))} quintal of "
             f"fresh turmeric dries to "
             f"{_plain_number(_shown2(dry_kg))} kg at "
             f"the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "turmeric_drying",
            "fresh_quintal": _shown2(fresh),
            "kg_dry_per_quintal": _shown2(per_quintal),
            "dry_kg": _shown2(dry_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the fresh weight, drying rate, "
                    "price and cost entered. Boiling, "
                    "polishing, fingers-versus-bulbs "
                    "grading and unsold turmeric are "
                    "outside — Sangam does not know your "
                    "drying rate and has no live "
                    "turmeric rate."}


def _goat_milk(text: str) -> dict:
    """Goat milk a goat a day over the entered days (P48).

    "goat milk 15 goats, 1.2 litre a goat a day, 30
    days, sell ₹60 per litre, cost ₹20000". Sell
    price and cost optional, in order.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"goat\s+milk\s+(\d+)\s+goats?\s*,"
        rf"\s*{num}\s*litres?\s+a\s+goat\s+a\s+day"
        rf"\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+litre)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: goat milk 15 goats, 1.2 "
            "litre a goat a day, 30 days, sell ₹60 "
            "per litre, cost ₹20000.")
    goats = int(match.group(1))
    a_goat = _entered_decimal(match.group(2))
    days = int(match.group(3))
    if goats < 1 or goats > 100000:
        raise EverydayError("Enter how many goats, above zero.")
    if a_goat <= 0 or a_goat > 20:
        raise EverydayError(
            "That litre-a-goat-a-day looks like a "
            "typing slip — enter the milk one goat "
            "gives in a day.")
    if days < 1 or days > 366:
        raise EverydayError(
            "That days count looks like a typing slip "
            "— enter the milking days, up to 366.")
    milk_litres = goats * a_goat * days
    sale = (_paise(milk_litres * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{goats} goat(s) give "
             f"{_plain_number(_shown2(milk_litres))} "
             f"litre(s) over {days} day(s) at the "
             f"entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "goat_milk",
            "goats": goats,
            "litre_a_goat_a_day": _shown2(a_goat),
            "days": days,
            "milk_litres": _shown2(milk_litres),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the goats, yield, days, price "
                    "and cost entered. Feed beyond the "
                    "cost entered, dry days, kids' share "
                    "and unsold milk are outside — "
                    "Sangam does not know what a goat "
                    "will give and has no live goat-milk "
                    "rate."}


def _onion_storage(text: str) -> dict:
    """Onion kept in store at the entered loss (P49).

    "onion storage 50 quintal stored, loss 12 kg per quintal, sell ₹25
    per kg, cost ₹80000". Sell price and cost optional, in order; a
    missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"onion\s+storage\s+{num}\s+quintals?\s+stored"
        rf"\s*,\s*loss\s+{num}\s*kg\s+per\s+quintal"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: onion storage 50 quintal stored, loss 12 kg "
            "per quintal, sell ₹25 per kg, cost ₹80000.")
    quintal = _entered_decimal(match.group(1))
    loss = _entered_decimal(match.group(2))
    if quintal <= 0 or quintal > 1000000:
        raise EverydayError(
            "Enter the onion stored in quintals, above zero.")
    if loss > 100:
        raise EverydayError(
            "That loss-per-quintal looks like a typing slip — a quintal "
            "stored cannot lose over 100 kg.")
    remaining_kg = quintal * (100 - loss)
    sale = (_paise(remaining_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(quintal))} quintal of onion "
             f"stored leaves {_plain_number(_shown2(remaining_kg))} "
             f"kg at the entered loss")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "onion_storage",
            "stored_quintal": _shown2(quintal), "loss_kg_per_quintal":
            _shown2(loss), "remaining_kg": _shown2(remaining_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the quintals, loss, price and cost entered. "
                    "Store rent beyond the cost entered, sprouting, "
                    "grading and unsold onion are outside — Sangam does "
                    "not know your loss and has no live onion rate."}


def _groundnut_oil(text: str) -> dict:
    """Groundnut oil pressed from pods at the entered rate (P49).

    "groundnut oil 20 quintal pods, 28 litre oil per quintal, sell
    ₹160 per litre, cost ₹70000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"groundnut\s+oil\s+{num}\s+quintals?\s+pods"
        rf"\s*,\s*{num}\s*litres?\s+oil\s+per\s+quintal"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+litre)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: groundnut oil 20 quintal pods, 28 litre oil "
            "per quintal, sell ₹160 per litre, cost ₹70000.")
    quintal = _entered_decimal(match.group(1))
    per_quintal = _entered_decimal(match.group(2))
    if quintal <= 0 or quintal > 1000000:
        raise EverydayError(
            "Enter the pods in quintals, above zero.")
    if per_quintal <= 0 or per_quintal > 100:
        raise EverydayError(
            "That litre-per-quintal looks like a typing slip — enter "
            "the oil one quintal of pods presses.")
    oil_litres = quintal * per_quintal
    sale = (_paise(oil_litres * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(quintal))} quintal of pods "
             f"presses {_plain_number(_shown2(oil_litres))} "
             f"litre(s) of oil at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "groundnut_oil",
            "pods_quintal": _shown2(quintal), "litre_per_quintal":
            _shown2(per_quintal), "oil_litres": _shown2(oil_litres),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the pods, pressing rate, price and cost "
                    "entered. Shelling, cake value, filtering and "
                    "unsold oil are outside — Sangam does not know your "
                    "rate and has no live groundnut rate."}


def _arecanut_harvest(text: str) -> dict:
    """Arecanut dry nut a tree over the entered trees (P49).

    "arecanut 200 trees, 8 kg dry nut a tree, sell ₹450 per kg, cost
    ₹500000". Sell price and cost optional, in order; a missing one
    never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"arecanut\s+(\d+)\s+trees?"
        rf"\s*,\s*{num}\s*kg\s+dry\s+nut\s+a\s+tree"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: arecanut 200 trees, 8 kg dry nut a tree, "
            "sell ₹450 per kg, cost ₹500000.")
    trees = int(match.group(1))
    a_tree = _entered_decimal(match.group(2))
    if trees < 1 or trees > 1000000:
        raise EverydayError(
            "Enter how many trees, above zero.")
    if a_tree <= 0 or a_tree > 100:
        raise EverydayError(
            "That kg-a-tree looks like a typing slip — enter the dry "
            "nut one tree gives.")
    nut_kg = trees * a_tree
    sale = (_paise(nut_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{trees} tree(s) give "
             f"{_plain_number(_shown2(nut_kg))} kg of dry nut at "
             f"the entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "arecanut_harvest",
            "trees": trees, "kg_a_tree": _shown2(a_tree), "nut_kg":
            _shown2(nut_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the trees, yield, price and cost entered. "
                    "Harvesting, husking, drying and unsold nut are "
                    "outside — Sangam does not know what a tree will "
                    "give and has no live arecanut rate."}


def _cardamom_drying(text: str) -> dict:
    """Fresh cardamom capsules dried down at the entered rate (P49).

    "cardamom 500 kg fresh capsules, 20 kg dry per 100 kg, sell ₹1800
    per kg, cost ₹120000". Sell price and cost optional, in order; a
    missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"cardamom\s+{num}\s*kg\s+fresh\s+capsules"
        rf"\s*,\s*{num}\s*kg\s+dry\s+per\s+100\s*kg"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: cardamom 500 kg fresh capsules, 20 kg dry "
            "per 100 kg, sell ₹1800 per kg, cost ₹120000.")
    fresh_kg = _entered_decimal(match.group(1))
    per_100 = _entered_decimal(match.group(2))
    if fresh_kg <= 0 or fresh_kg > 1000000:
        raise EverydayError(
            "Enter the fresh capsules in kg, above zero.")
    if per_100 <= 0 or per_100 > 100:
        raise EverydayError(
            "That kg-dry-per-100-kg looks like a typing slip — 100 kg "
            "fresh cannot dry to over 100 kg.")
    dry_kg = fresh_kg * per_100 / 100
    sale = (_paise(dry_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(fresh_kg))} kg of fresh "
             f"capsules dries to {_plain_number(_shown2(dry_kg))} "
             f"kg at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "cardamom_drying",
            "fresh_kg": _shown2(fresh_kg), "kg_dry_per_100kg":
            _shown2(per_100), "dry_kg": _shown2(dry_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the fresh weight, drying rate, price and cost "
                    "entered. Picking rounds, curing fuel, grading and "
                    "unsold cardamom are outside — Sangam does not know "
                    "your drying rate and has no live cardamom rate."}


def _cotton_ginning(text: str) -> dict:
    """Seed cotton ginned to lint at the entered out-turn (P49).

    "cotton ginning 100 quintal seed cotton, 34 kg lint per quintal,
    sell ₹160 per kg, cost ₹450000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"cotton\s+ginning\s+{num}\s+quintals?\s+seed\s+cotton"
        rf"\s*,\s*{num}\s*kg\s+lint\s+per\s+quintal"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: cotton ginning 100 quintal seed cotton, 34 "
            "kg lint per quintal, sell ₹160 per kg, cost ₹450000.")
    quintal = _entered_decimal(match.group(1))
    per_quintal = _entered_decimal(match.group(2))
    if quintal <= 0 or quintal > 1000000:
        raise EverydayError(
            "Enter the seed cotton in quintals, above zero.")
    if per_quintal <= 0 or per_quintal > 100:
        raise EverydayError(
            "That kg-lint-per-quintal looks like a typing slip — a "
            "quintal of seed cotton cannot give over 100 kg of lint.")
    lint_kg = quintal * per_quintal
    sale = (_paise(lint_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(quintal))} quintal of seed "
             f"cotton gins {_plain_number(_shown2(lint_kg))} kg of "
             f"lint at the entered out-turn")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "cotton_ginning",
            "seed_cotton_quintal": _shown2(quintal),
            "kg_lint_per_quintal": _shown2(per_quintal), "lint_kg":
            _shown2(lint_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the seed cotton, out-turn, price and cost "
                    "entered. Ginning charges beyond the cost entered, "
                    "seed value, moisture and unsold lint are outside — "
                    "Sangam does not know your out-turn and has no live "
                    "cotton rate."}


def _buffalo_milk(text: str) -> dict:
    """Buffalo milk a buffalo a day over the entered days (P49).

    "buffalo milk 10 buffaloes, 6 litre a buffalo a day, 30 days, sell
    ₹70 per litre, cost ₹90000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"buffalo\s+milk\s+(\d+)\s+buffaloes"
        rf"\s*,\s*{num}\s*litres?\s+a\s+buffalo\s+a\s+day\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+litre)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: buffalo milk 10 buffaloes, 6 litre a "
            "buffalo a day, 30 days, sell ₹70 per litre, cost ₹90000.")
    buffaloes = int(match.group(1))
    a_buffalo = _entered_decimal(match.group(2))
    days = int(match.group(3))
    if buffaloes < 1 or buffaloes > 100000:
        raise EverydayError(
            "Enter how many buffaloes, above zero.")
    if a_buffalo <= 0 or a_buffalo > 50:
        raise EverydayError(
            "That litre-a-buffalo-a-day looks like a typing slip — "
            "enter the milk one buffalo gives in a day.")
    if days < 1 or days > 366:
        raise EverydayError(
            "That days count looks like a typing slip — enter the "
            "milking days, up to 366.")
    milk_litres = buffaloes * a_buffalo * days
    sale = (_paise(milk_litres * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{buffaloes} buffalo(es) give "
             f"{_plain_number(_shown2(milk_litres))} litre(s) over "
             f"{days} day(s) at the entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "buffalo_milk",
            "buffaloes": buffaloes, "litre_a_buffalo_a_day":
            _shown2(a_buffalo), "days": days, "milk_litres":
            _shown2(milk_litres),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the buffaloes, yield, days, price and cost "
                    "entered. Feed beyond the cost entered, dry days, "
                    "calves' share and unsold milk are outside — Sangam "
                    "does not know what a buffalo will give and has no "
                    "live buffalo-milk rate."}


def _vanilla_curing(text: str) -> dict:
    """Green vanilla pods cured down at the entered rate (P49).

    "vanilla 200 kg green pods, 18 kg cured per 100 kg, sell ₹25000
    per kg, cost ₹600000". Sell price and cost optional, in order; a
    missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"vanilla\s+{num}\s*kg\s+green\s+pods"
        rf"\s*,\s*{num}\s*kg\s+cured\s+per\s+100\s*kg"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: vanilla 200 kg green pods, 18 kg cured per "
            "100 kg, sell ₹25000 per kg, cost ₹600000.")
    green_kg = _entered_decimal(match.group(1))
    per_100 = _entered_decimal(match.group(2))
    if green_kg <= 0 or green_kg > 1000000:
        raise EverydayError(
            "Enter the green pods in kg, above zero.")
    if per_100 <= 0 or per_100 > 100:
        raise EverydayError(
            "That kg-cured-per-100-kg looks like a typing slip — 100 kg "
            "green cannot cure to over 100 kg.")
    cured_kg = green_kg * per_100 / 100
    sale = (_paise(cured_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(green_kg))} kg of green pods "
             f"cures to {_plain_number(_shown2(cured_kg))} kg at "
             f"the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "vanilla_curing",
            "green_kg": _shown2(green_kg), "kg_cured_per_100kg":
            _shown2(per_100), "cured_kg": _shown2(cured_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the green weight, curing rate, price and cost "
                    "entered. Pollination, curing months, grading and "
                    "unsold vanilla are outside — Sangam does not know "
                    "your curing rate and has no live vanilla rate."}


def _saffron_harvest(text: str) -> dict:
    """Saffron picked from flowers at the entered rate (P49).

    "saffron 50000 flowers, 6 gram per 1000 flowers, sell ₹250 per
    gram, cost ₹50000". Sell price and cost optional, in order; a
    missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"saffron\s+(\d+)\s+flowers?"
        rf"\s*,\s*{num}\s*grams?\s+per\s+1000\s+flowers"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+gram)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: saffron 50000 flowers, 6 gram per 1000 "
            "flowers, sell ₹250 per gram, cost ₹50000.")
    flowers = int(match.group(1))
    per_1000 = _entered_decimal(match.group(2))
    if flowers < 1 or flowers > 100000000:
        raise EverydayError(
            "Enter how many flowers, above zero.")
    if per_1000 <= 0 or per_1000 > 1000:
        raise EverydayError(
            "That gram-per-1000-flowers looks like a typing slip — "
            "enter the saffron 1000 flowers give.")
    saffron_gram = flowers * per_1000 / 1000
    sale = (_paise(saffron_gram * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{flowers} flower(s) give "
             f"{_plain_number(_shown2(saffron_gram))} gram(s) of "
             f"saffron at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "saffron_harvest",
            "flowers": flowers, "gram_per_1000_flowers":
            _shown2(per_1000), "saffron_gram": _shown2(saffron_gram),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the flowers, picking rate, price and cost "
                    "entered. Corms, picking wages beyond the cost "
                    "entered, drying and unsold saffron are outside — "
                    "Sangam does not know your rate and has no live "
                    "saffron rate."}


def _black_pepper(text: str) -> dict:
    """Black pepper dry berries a vine over the entered vines (P50).

    "black pepper 500 vines, 2.5 kg dry pepper a vine, sell ₹600 per kg, cost ₹400000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"black\s+pepper\s+(\d+)\s+vines?\s*,\s*{num}\s*kg\s+dry\s+pepper\s+a\s+vine"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: black pepper 500 vines, 2.5 kg dry pepper a vine, sell ₹600 per kg, cost ₹400000.")
    vines = int(match.group(1))
    a_vine = _entered_decimal(match.group(2))
    if vines < 1 or vines > 1000000:
        raise EverydayError("Enter how many vines, above zero.")
    if a_vine <= 0 or a_vine > 50:
        raise EverydayError("That kg-a-vine looks like a typing slip — enter the dry pepper one vine gives.")
    pepper_kg = vines * a_vine
    sale = (_paise(pepper_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{vines} vine(s) give {_plain_number(_shown2(pepper_kg))} kg of dry pepper at the entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "black_pepper",
            "vines": vines, "kg_a_vine": _shown2(a_vine), "pepper_kg": _shown2(pepper_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the vines, yield, price and cost entered. Picking, drying, grading and unsold pepper are outside — Sangam does not know what a vine will give and has no live pepper rate."}


def _sesame_oil(text: str) -> dict:
    """Sesame oil pressed from seed at the entered rate (P50).

    "sesame oil 10 quintal seed, 42 litre oil per quintal, sell ₹280 per litre, cost ₹90000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"sesame\s+oil\s+{num}\s+quintals?\s+seed\s*,\s*{num}\s*litres?\s+oil\s+per\s+quintal"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+litre)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: sesame oil 10 quintal seed, 42 litre oil per quintal, sell ₹280 per litre, cost ₹90000.")
    quintal = _entered_decimal(match.group(1))
    per_quintal = _entered_decimal(match.group(2))
    if quintal <= 0 or quintal > 1000000:
        raise EverydayError("Enter the seed in quintals, above zero.")
    if per_quintal <= 0 or per_quintal > 100:
        raise EverydayError("That litre-per-quintal looks like a typing slip — enter the oil one quintal of seed presses.")
    oil_litres = quintal * per_quintal
    sale = (_paise(oil_litres * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(quintal))} quintal of seed presses {_plain_number(_shown2(oil_litres))} litre(s) of oil at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "sesame_oil",
            "seed_quintal": _shown2(quintal), "litre_per_quintal": _shown2(per_quintal), "oil_litres": _shown2(oil_litres),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the seed, pressing rate, price and cost entered. Cleaning, cake value, filtering and unsold oil are outside — Sangam does not know your rate and has no live sesame rate."}


def _raisin_drying(text: str) -> dict:
    """Fresh grapes dried to raisins at the entered rate (P50).

    "raisins 1000 kg fresh grapes, 25 kg raisin per 100 kg, sell ₹220 per kg, cost ₹30000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"raisins?\s+{num}\s*kg\s+fresh\s+grapes\s*,\s*{num}\s*kg\s+raisin\s+per\s+100\s*kg"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: raisins 1000 kg fresh grapes, 25 kg raisin per 100 kg, sell ₹220 per kg, cost ₹30000.")
    fresh_kg = _entered_decimal(match.group(1))
    per_100 = _entered_decimal(match.group(2))
    if fresh_kg <= 0 or fresh_kg > 1000000:
        raise EverydayError("Enter the fresh grapes in kg, above zero.")
    if per_100 <= 0 or per_100 > 100:
        raise EverydayError("That kg-raisin-per-100-kg looks like a typing slip — 100 kg fresh cannot dry to over 100 kg.")
    raisin_kg = fresh_kg * per_100 / 100
    sale = (_paise(raisin_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(fresh_kg))} kg of fresh grapes dries to {_plain_number(_shown2(raisin_kg))} kg of raisin at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "raisin_drying",
            "fresh_kg": _shown2(fresh_kg), "kg_raisin_per_100kg": _shown2(per_100), "raisin_kg": _shown2(raisin_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the fresh weight, drying rate, price and cost entered. Dipping, drying days, grading and unsold raisin are outside — Sangam does not know your drying rate and has no live raisin rate."}


def _tamarind_pulp(text: str) -> dict:
    """Tamarind pulp from pods at the entered rate (P50).

    "tamarind 800 kg pods, 55 kg pulp per 100 kg pods, sell ₹180 per kg, cost ₹50000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"tamarind\s+{num}\s*kg\s+pods\s*,\s*{num}\s*kg\s+pulp\s+per\s+100\s*kg\s+pods"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: tamarind 800 kg pods, 55 kg pulp per 100 kg pods, sell ₹180 per kg, cost ₹50000.")
    pod_kg = _entered_decimal(match.group(1))
    per_100 = _entered_decimal(match.group(2))
    if pod_kg <= 0 or pod_kg > 1000000:
        raise EverydayError("Enter the pods in kg, above zero.")
    if per_100 <= 0 or per_100 > 100:
        raise EverydayError("That kg-pulp-per-100-kg looks like a typing slip — 100 kg of pods cannot give over 100 kg of pulp.")
    pulp_kg = pod_kg * per_100 / 100
    sale = (_paise(pulp_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(pod_kg))} kg of pods gives {_plain_number(_shown2(pulp_kg))} kg of pulp at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "tamarind_pulp",
            "pod_kg": _shown2(pod_kg), "kg_pulp_per_100kg": _shown2(per_100), "pulp_kg": _shown2(pulp_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the pods, pulp rate, price and cost entered. Shelling, seed value, packing and unsold pulp are outside — Sangam does not know your rate and has no live tamarind rate."}


def _wool_shearing(text: str) -> dict:
    """Wool shorn a sheep over the entered sheep (P50).

    "wool 200 sheep, 1.8 kg wool a sheep, sell ₹90 per kg, cost ₹20000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"wool\s+(\d+)\s+sheep\s*,\s*{num}\s*kg\s+wool\s+a\s+sheep"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: wool 200 sheep, 1.8 kg wool a sheep, sell ₹90 per kg, cost ₹20000.")
    sheep = int(match.group(1))
    a_sheep = _entered_decimal(match.group(2))
    if sheep < 1 or sheep > 1000000:
        raise EverydayError("Enter how many sheep, above zero.")
    if a_sheep <= 0 or a_sheep > 20:
        raise EverydayError("That kg-a-sheep looks like a typing slip — enter the wool one sheep gives at a shearing.")
    wool_kg = sheep * a_sheep
    sale = (_paise(wool_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{sheep} sheep give {_plain_number(_shown2(wool_kg))} kg of wool at the entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "wool_shearing",
            "sheep": sheep, "kg_a_sheep": _shown2(a_sheep), "wool_kg": _shown2(wool_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the sheep, yield, price and cost entered. Shearing wages beyond the cost entered, washing, grading and unsold wool are outside — Sangam does not know what a sheep will give and has no live wool rate."}


def _prawn_pond(text: str) -> dict:
    """Prawns harvested a pond over the entered ponds (P50).

    "prawn pond 3 ponds, 800 kg prawns a pond, sell ₹450 per kg, cost ₹700000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"prawn\s+pond\s+(\d+)\s+ponds?\s*,\s*{num}\s*kg\s+prawns\s+a\s+pond"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: prawn pond 3 ponds, 800 kg prawns a pond, sell ₹450 per kg, cost ₹700000.")
    ponds = int(match.group(1))
    a_pond = _entered_decimal(match.group(2))
    if ponds < 1 or ponds > 100000:
        raise EverydayError("Enter how many ponds, above zero.")
    if a_pond <= 0 or a_pond > 100000:
        raise EverydayError("That kg-a-pond looks like a typing slip — enter the prawns one pond harvests.")
    prawn_kg = ponds * a_pond
    sale = (_paise(prawn_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{ponds} pond(s) harvest {_plain_number(_shown2(prawn_kg))} kg of prawns at the entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "prawn_pond",
            "ponds": ponds, "kg_a_pond": _shown2(a_pond), "prawn_kg": _shown2(prawn_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the ponds, yield, price and cost entered. Seed, feed beyond the cost entered, survival, grading and unsold prawns are outside — Sangam does not know what a pond will give and has no live prawn rate."}


def _drumstick(text: str) -> dict:
    """Drumstick pods a tree over the entered trees (P50).

    "drumstick 300 trees, 18 kg pods a tree, sell ₹60 per kg, cost ₹200000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"drumstick\s+(\d+)\s+trees?\s*,\s*{num}\s*kg\s+pods\s+a\s+tree"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: drumstick 300 trees, 18 kg pods a tree, sell ₹60 per kg, cost ₹200000.")
    trees = int(match.group(1))
    a_tree = _entered_decimal(match.group(2))
    if trees < 1 or trees > 1000000:
        raise EverydayError("Enter how many trees, above zero.")
    if a_tree <= 0 or a_tree > 500:
        raise EverydayError("That kg-a-tree looks like a typing slip — enter the pods one tree gives.")
    pod_kg = trees * a_tree
    sale = (_paise(pod_kg * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{trees} tree(s) give {_plain_number(_shown2(pod_kg))} kg of drumstick pods at the entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "drumstick",
            "trees": trees, "kg_a_tree": _shown2(a_tree), "pod_kg": _shown2(pod_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the trees, yield, price and cost entered. Picking rounds, grading, transport and unsold pods are outside — Sangam does not know what a tree will give and has no live drumstick rate."}


def _tendu_leaves(text: str) -> dict:
    """Tendu leaf bundles a collector a day over the entered days (P50).

    "tendu leaves 40 collectors, 25 bundles a collector a day, 20 days, sell ₹8 per bundle, cost ₹100000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"tendu\s+leaves\s+(\d+)\s+collectors?\s*,\s*{num}\s+bundles\s+a\s+collector\s+a\s+day\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+bundle)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: tendu leaves 40 collectors, 25 bundles a collector a day, 20 days, sell ₹8 per bundle, cost ₹100000.")
    collectors = int(match.group(1))
    a_day = _entered_decimal(match.group(2))
    days = int(match.group(3))
    if collectors < 1 or collectors > 100000:
        raise EverydayError("Enter how many collectors, above zero.")
    if a_day <= 0 or a_day > 1000:
        raise EverydayError("That bundles-a-day looks like a typing slip — enter the bundles one collector gathers in a day.")
    if days < 1 or days > 366:
        raise EverydayError("That days count looks like a typing slip — enter the collection days, up to 366.")
    bundles = collectors * a_day * days
    sale = (_paise(bundles * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{collectors} collector(s) gather {_plain_number(_shown2(bundles))} bundle(s) over {days} day(s) at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "tendu_leaves",
            "collectors": collectors, "bundles_a_collector_a_day": _shown2(a_day), "days": days, "bundles": _shown2(bundles),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the collectors, rate, days, price and cost entered. Wages beyond the cost entered, drying, rejection and unsold bundles are outside — Sangam does not know your rate and has no live tendu rate."}

def _clove_harvest(text: str) -> dict:
    """Dry clove a tree over the entered trees (P51).

    "clove 200 trees, 4 kg dry clove a tree, sell ₹900 per kg, cost ₹300000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"clove\s+(\d+)\s+trees?\s*,\s*{num}\s*kg\s+dry\s+clove\s+a\s+tree"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: clove 200 trees, 4 kg dry clove a tree, sell ₹900 per kg, cost ₹300000.")
    trees = int(match.group(1))
    if trees < 1 or trees > 1000000:
        raise EverydayError("Enter how many trees, above zero.")
    a_tree = _entered_decimal(match.group(2))
    if a_tree <= 0 or a_tree > 50:
        raise EverydayError("That kg-a-tree looks like a typing slip — enter the dry clove one tree gives.")
    qty = trees * a_tree
    sale = (_paise(qty * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{trees} tree(s) give {_plain_number(_shown2(qty))} kg of dry clove at the entered yield")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "clove_harvest",
            "trees": trees, "kg_a_tree": _shown2(a_tree), "clove_kg": _shown2(qty),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the trees, yield, price and cost entered. Picking, drying, grading and unsold clove are outside — Sangam does not know what a tree will give and has no live clove rate."}


def _cocoa_beans(text: str) -> dict:
    """Dry cocoa beans from pods a tree over the entered trees (P51).

    "cocoa 300 trees, 40 pods a tree, 35 gram dry beans a pod, sell ₹250 per kg, cost ₹80000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"cocoa\s+(\d+)\s+trees?\s*,\s*{num}\s+pods\s+a\s+tree\s*,\s*{num}\s*grams?\s+dry\s+beans\s+a\s+pod"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: cocoa 300 trees, 40 pods a tree, 35 gram dry beans a pod, sell ₹250 per kg, cost ₹80000.")
    trees = int(match.group(1))
    pods = _entered_decimal(match.group(2))
    gram = _entered_decimal(match.group(3))
    if trees < 1 or trees > 1000000:
        raise EverydayError("Enter how many trees, above zero.")
    if pods <= 0 or pods > 1000:
        raise EverydayError("That pods-a-tree looks like a typing slip — enter the pods one tree gives.")
    if gram <= 0 or gram > 500:
        raise EverydayError("That gram-a-pod looks like a typing slip — enter the dry beans one pod gives.")
    bean_kg = trees * pods * gram / 1000
    sale = (_paise(bean_kg * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{trees} tree(s) give {_plain_number(_shown2(bean_kg))} kg of dry cocoa beans at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "cocoa_beans",
            "trees": trees, "pods_a_tree": _shown2(pods), "gram_a_pod": _shown2(gram), "bean_kg": _shown2(bean_kg),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the trees, pods, bean rate, price and cost entered. Harvesting, fermenting, drying and unsold beans are outside — Sangam does not know your rate and has no live cocoa rate."}


def _mahua_flowers(text: str) -> dict:
    """Mahua flowers a collector a day over the entered days (P51).

    "mahua 30 collectors, 12 kg flowers a collector a day, 25 days, sell ₹40 per kg, cost ₹150000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"mahua\s+(\d+)\s+collectors?\s*,\s*{num}\s*kg\s+flowers\s+a\s+collector\s+a\s+day\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: mahua 30 collectors, 12 kg flowers a collector a day, 25 days, sell ₹40 per kg, cost ₹150000.")
    collectors = int(match.group(1))
    if collectors < 1 or collectors > 100000:
        raise EverydayError("Enter how many collectors, above zero.")
    a_day = _entered_decimal(match.group(2))
    if a_day <= 0 or a_day > 200:
        raise EverydayError("That kg-a-day looks like a typing slip — enter the flowers one collector gathers in a day.")
    days = int(match.group(3))
    if days < 1 or days > 366:
        raise EverydayError("That days count looks like a typing slip — enter the days, up to 366.")
    qty = collectors * a_day * days
    sale = (_paise(qty * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{collectors} collector(s) gather {_plain_number(_shown2(qty))} kg of mahua flowers over {days} day(s) at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "mahua_flowers",
            "collectors": collectors, "kg_a_collector_a_day": _shown2(a_day), "days": days, "flower_kg": _shown2(qty),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the collectors, rate, days, price and cost entered. Wages beyond the cost entered, drying, spoilage and unsold flowers are outside — Sangam does not know your rate and has no live mahua rate."}


def _duck_eggs(text: str) -> dict:
    """Eggs a duck a day over the entered days (P51).

    "duck eggs 200 ducks, 0.8 eggs a duck a day, 90 days, sell ₹7 per egg, cost ₹60000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"duck\s+eggs\s+(\d+)\s+ducks?\s*,\s*{num}\s+eggs\s+a\s+duck\s+a\s+day\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+egg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: duck eggs 200 ducks, 0.8 eggs a duck a day, 90 days, sell ₹7 per egg, cost ₹60000.")
    ducks = int(match.group(1))
    if ducks < 1 or ducks > 1000000:
        raise EverydayError("Enter how many ducks, above zero.")
    a_day = _entered_decimal(match.group(2))
    if a_day <= 0 or a_day > 5:
        raise EverydayError("That eggs-a-day looks like a typing slip — enter the eggs one duck lays in a day.")
    days = int(match.group(3))
    if days < 1 or days > 366:
        raise EverydayError("That days count looks like a typing slip — enter the days, up to 366.")
    qty = ducks * a_day * days
    sale = (_paise(qty * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{ducks} duck(s) lay {_plain_number(_shown2(qty))} egg(s) over {days} day(s) at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "duck_eggs",
            "ducks": ducks, "eggs_a_duck_a_day": _shown2(a_day), "days": days, "eggs": _shown2(qty),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the ducks, laying rate, days, price and cost entered. Feed beyond the cost entered, broken eggs and unsold eggs are outside — Sangam does not know your rate and has no live egg rate."}


def _spirulina(text: str) -> dict:
    """Dry spirulina a tank a day over the entered days (P51).

    "spirulina 10 tanks, 80 gram a tank a day, 60 days, sell ₹1200 per kg, cost ₹30000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"spirulina\s+(\d+)\s+tanks?\s*,\s*{num}\s*grams?\s+a\s+tank\s+a\s+day\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: spirulina 10 tanks, 80 gram a tank a day, 60 days, sell ₹1200 per kg, cost ₹30000.")
    tanks = int(match.group(1))
    if tanks < 1 or tanks > 100000:
        raise EverydayError("Enter how many tanks, above zero.")
    a_day = _entered_decimal(match.group(2))
    if a_day <= 0 or a_day > 10000:
        raise EverydayError("That gram-a-day looks like a typing slip — enter the dry spirulina one tank gives in a day.")
    days = int(match.group(3))
    if days < 1 or days > 366:
        raise EverydayError("That days count looks like a typing slip — enter the days, up to 366.")
    qty = tanks * a_day * days / 1000
    sale = (_paise(qty * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{tanks} tank(s) give {_plain_number(_shown2(qty))} kg of dry spirulina over {days} day(s) at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "spirulina",
            "tanks": tanks, "gram_a_tank_a_day": _shown2(a_day), "days": days, "spirulina_kg": _shown2(qty),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the tanks, rate, days, price and cost entered. Nutrients beyond the cost entered, drying, testing and unsold spirulina are outside — Sangam does not know your rate and has no live spirulina rate."}


def _moringa_powder(text: str) -> dict:
    """Moringa leaf powder from fresh leaves at the entered rate (P51).

    "moringa 500 kg fresh leaves, 18 kg powder per 100 kg, sell ₹400 per kg, cost ₹20000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"moringa\s+{num}\s*kg\s+fresh\s+leaves\s*,\s*{num}\s*kg\s+powder\s+per\s+100\s*kg"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: moringa 500 kg fresh leaves, 18 kg powder per 100 kg, sell ₹400 per kg, cost ₹20000.")
    fresh_kg = _entered_decimal(match.group(1))
    if fresh_kg <= 0 or fresh_kg > 1000000:
        raise EverydayError("Enter the fresh leaves in kg, above zero.")
    per_100 = _entered_decimal(match.group(2))
    if per_100 <= 0 or per_100 > 100:
        raise EverydayError("That kg-powder-per-100-kg looks like a typing slip — 100 kg fresh cannot dry to over 100 kg.")
    qty = fresh_kg * per_100 / 100
    sale = (_paise(qty * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(fresh_kg))} kg of fresh moringa leaves dries to {_plain_number(_shown2(qty))} kg of powder at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "moringa_powder",
            "fresh_kg": _shown2(fresh_kg), "kg_powder_per_100kg": _shown2(per_100), "powder_kg": _shown2(qty),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the fresh weight, drying rate, price and cost entered. Washing, drying days, grinding and unsold powder are outside — Sangam does not know your drying rate and has no live moringa rate."}


def _chironji(text: str) -> dict:
    """Chironji kernels from fruit at the entered rate (P51).

    "chironji 1000 kg fruit, 8 kg kernels per 100 kg fruit, sell ₹900 per kg, cost ₹40000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"chironji\s+{num}\s*kg\s+fruit\s*,\s*{num}\s*kg\s+kernels\s+per\s+100\s*kg\s+fruit"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+kg)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: chironji 1000 kg fruit, 8 kg kernels per 100 kg fruit, sell ₹900 per kg, cost ₹40000.")
    fruit_kg = _entered_decimal(match.group(1))
    if fruit_kg <= 0 or fruit_kg > 1000000:
        raise EverydayError("Enter the fruit in kg, above zero.")
    per_100 = _entered_decimal(match.group(2))
    if per_100 <= 0 or per_100 > 100:
        raise EverydayError("That kg-kernels-per-100-kg looks like a typing slip — 100 kg of fruit cannot give over 100 kg of kernels.")
    qty = fruit_kg * per_100 / 100
    sale = (_paise(qty * _money_in(match.group(3)))
            if match.group(3) is not None else None)
    cost = (_paise(_money_in(match.group(4)))
            if match.group(4) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{_plain_number(_shown2(fruit_kg))} kg of chironji fruit gives {_plain_number(_shown2(qty))} kg of kernels at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "chironji",
            "fruit_kg": _shown2(fruit_kg), "kg_kernels_per_100kg": _shown2(per_100), "kernel_kg": _shown2(qty),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the fruit, kernel rate, price and cost entered. Collection, shelling, grading and unsold kernels are outside — Sangam does not know your rate and has no live chironji rate."}


def _camel_milk(text: str) -> dict:
    """Milk a camel a day over the entered days (P51).

    "camel milk 20 camels, 5 litre a camel a day, 60 days, sell ₹80 per litre, cost ₹200000". Sell price and cost optional, in
    order; a missing one never fakes a margin.
    """
    raw = _entered_raw(text)
    num = r"([\d,]+(?:\.\d+)?)"
    match = re.fullmatch(
        rf"camel\s+milk\s+(\d+)\s+camels?\s*,\s*{num}\s*litres?\s+a\s+camel\s+a\s+day\s*,\s*(\d+)\s+days?"
        rf"(?:\s*,\s*sell\s+rs\s*{num}\s+per\s+litre)?"
        rf"(?:\s*,\s*cost\s+rs\s*{num})?", raw)
    if not match:
        raise EverydayError(
            "Write it like: camel milk 20 camels, 5 litre a camel a day, 60 days, sell ₹80 per litre, cost ₹200000.")
    camels = int(match.group(1))
    if camels < 1 or camels > 100000:
        raise EverydayError("Enter how many camels, above zero.")
    a_day = _entered_decimal(match.group(2))
    if a_day <= 0 or a_day > 50:
        raise EverydayError("That litre-a-day looks like a typing slip — enter the milk one camel gives in a day.")
    days = int(match.group(3))
    if days < 1 or days > 366:
        raise EverydayError("That days count looks like a typing slip — enter the days, up to 366.")
    qty = camels * a_day * days
    sale = (_paise(qty * _money_in(match.group(4)))
            if match.group(4) is not None else None)
    cost = (_paise(_money_in(match.group(5)))
            if match.group(5) is not None else None)
    margin = (None if sale is None or cost is None
              else sale - cost)
    shown = (f"{camels} camel(s) give {_plain_number(_shown2(qty))} litre(s) of milk over {days} day(s) at the entered rate")
    if sale is not None:
        shown += f" — ₹{_plain_number(sale)} if all sells"
    if margin is not None:
        shown += (f", ₹{_plain_number(abs(margin))} "
                  f"{'over' if margin >= 0 else 'short of'} "
                  f"the cost entered")
    return {"ok": True, "action": "camel_milk",
            "camels": camels, "litre_a_camel_a_day": _shown2(a_day), "days": days, "milk_litres": _shown2(qty),
            "sale_value": None if sale is None else float(sale),
            "cost": None if cost is None else float(cost),
            "margin": None if margin is None else float(margin),
            "output": shown + ".",
            "note": "From the camels, yield, days, price and cost entered. Feed beyond the cost entered, chilling, transport and unsold milk are outside — Sangam does not know what a camel will give and has no live camel milk rate."}


def _regex_test(text: str, mode: str, pattern: str) -> dict:
    from .resource_limits import UserRegexError, user_regex_matches  # noqa: PLC0415 — bounded engine

    pattern = (pattern or "").strip("\r\n")
    if not pattern.strip():
        raise EverydayError(
            "Type the pattern to test in the second box first.")
    letters = "" if mode in _SHARED_MODES else mode
    if any(letter not in _REGEX_FLAG_LETTERS for letter in letters):
        raise EverydayError(
            "Pattern options can only use i (ignore case), m, s or x.")
    flags = 0
    for letter in letters:
        flags |= _REGEX_FLAG_LETTERS[letter]
    try:
        matches = user_regex_matches(pattern, text, flags=flags)
    except UserRegexError as exc:
        raise EverydayError(
            f"That pattern could not run: {exc}.") from exc
    shown = []
    for match in matches[:200]:
        shown.append({
            "text": match["text"][:500], "start": match["start"],
            "end": match["end"],
            "groups": [None if g is None else g[:500]
                       for g in match["groups"]]})
    lines = [f"{len(matches)} match(es)"]
    lines += [f"{m['start']}–{m['end']}: {m['text']}" for m in shown]
    note = ("Tested on this device with a time limit, so a runaway "
            "pattern stops instead of hanging Sangam.")
    if len(matches) > len(shown):
        note += f" Shown part is cut at {len(shown)} matches."
    return {"ok": True, "action": "regex", "count": len(matches),
            "matches": shown, "truncated": len(matches) > len(shown),
            "output": "\n".join(lines), "note": note}


def _code_text_tool(  # noqa: PLR0911, PLR0912, PLR0915 — job table
        action: str, text: str, mode: str, other: str) -> dict:
    """P20 code/everyday text jobs + voice prep (see text_tool)."""
    if action == "speakable":
        return _speakable(text)
    if action == "transcript":
        return _transcript(text)
    if action == "extract":
        return _extract(text, mode)
    if action == "subtitles":
        return _subtitles(text, mode)
    if action == "subtitle_shift":
        return _subtitle_shift(text, other)
    if action == "units":
        return _units(text)
    if action == "number_words":
        return _number_words(text)
    if action == "percent":
        return _percent(text)
    if action == "subtitle_check":
        return _subtitle_check(text)
    if action == "ratio":
        return _ratio(text)
    if action == "roman":
        return _roman(text)
    if action == "time_calc":
        return _time_calc(text)
    if action == "fraction":
        return _fraction(text)
    if action == "fuel":
        return _fuel(text)
    if action == "electricity":
        return _electricity(text)
    if action == "marks":
        return _marks(text)
    if action == "recipe":
        return _recipe(text)
    if action == "home":
        return _home(text)
    if action == "travel":
        return _travel(text)
    if action == "pay":
        return _pay(text)
    if action == "tip":
        return _tip(text)
    if action == "subtitle_convert":
        return _subtitle_convert(text, mode)
    if action == "print_size":
        return _print_size(text)
    if action == "fabric":
        return _fabric(text)
    if action == "knitting":
        return _knitting(text)
    if action == "garden":
        return _garden(text)
    if action == "tempo":
        return _tempo(text)
    if action == "tank":
        return _tank(text)
    if action == "unit_price":
        return _unit_price(text)
    if action == "shop":
        return _shop(text)
    if action == "cash":
        return _cash(text)
    if action == "inverter":
        return _inverter(text)
    if action == "download":
        return _download(text)
    if action == "bricks":
        return _bricks(text)
    if action == "wallpaper":
        return _wallpaper(text)
    if action == "concrete":
        return _concrete(text)
    if action == "solar":
        return _solar(text)
    if action == "appliance":
        return _appliance(text)
    if action == "field":
        return _field(text)
    if action == "list_total":
        return _list_total(text)
    if action == "numbers":
        return _numbers(text)
    if action == "music":
        return _music(text)
    if action == "rainwater":
        return _rainwater(text)
    if action == "lpg":
        return _lpg(text)
    if action == "stairs":
        return _stairs(text)
    if action == "powerbank":
        return _powerbank(text)
    if action == "video_size":
        return _video_size(text)
    if action == "typing":
        return _typing(text)
    if action == "rent_rise":
        return _rent_rise(text)
    if action == "slab_bill":
        return _slab_bill(text)
    if action == "cgpa":
        return _cgpa(text)
    if action == "steel_rod":
        return _steel_rod(text)
    if action == "plaster":
        return _plaster(text)
    if action == "ev_charge":
        return _ev_charge(text)
    if action == "recharge":
        return _recharge(text)
    if action == "grain_sale":
        return _grain_sale(text)
    if action == "dilution":
        return _dilution(text)
    if action == "gold_price":
        return _gold_price(text)
    if action == "daily_wage":
        return _daily_wage(text)
    if action == "printing_cost":
        return _printing_cost(text)
    if action == "milk_bill":
        return _milk_bill(text)
    if action == "sheet_cut":
        return _sheet_cut(text)
    if action == "yarn_balls":
        return _yarn_balls(text)
    if action == "pump_fill":
        return _pump_fill(text)
    if action == "bus_pass":
        return _bus_pass(text)
    if action == "auto_fare":
        return _auto_fare(text)
    if action == "parcel_charge":
        return _parcel_charge(text)
    if action == "catering_plates":
        return _catering_plates(text)
    if action == "fees_instalments":
        return _fees_instalments(text)
    if action == "frame_moulding":
        return _frame_moulding(text)
    if action == "timelapse":
        return _timelapse(text)
    if action == "voiceover_time":
        return _voiceover_time(text)
    if action == "chmod_calc":
        return _chmod_calc(text)
    if action == "newspaper_bill":
        return _newspaper_bill(text)
    if action == "parking_charge":
        return _parking_charge(text)
    if action == "cricket_run_rate":
        return _cricket_run_rate(text)
    if action == "sms_segments":
        return _sms_segments(text)
    if action == "candle_batch":
        return _candle_batch(text)
    if action == "baker_hydration":
        return _baker_hydration(text)
    if action == "slow_motion":
        return _slow_motion(text)
    if action == "subnet_calc":
        return _subnet_calc(text)
    if action == "tiffin_bill":
        return _tiffin_bill(text)
    if action == "coffee_brew":
        return _coffee_brew(text)
    if action == "resin_mix":
        return _resin_mix(text)
    if action == "drip_irrigation":
        return _drip_irrigation(text)
    if action == "library_fine":
        return _library_fine(text)
    if action == "excess_baggage":
        return _excess_baggage(text)
    if action == "barcode_check":
        return _barcode_check(text)
    if action == "cron_explain":
        return _cron_explain(text)
    if action == "room_rent_split":
        return _room_rent_split(text)
    if action == "maid_wage":
        return _maid_wage(text)
    if action == "water_tanker":
        return _water_tanker(text)
    if action == "spray_mix":
        return _spray_mix(text)
    if action == "poultry_feed":
        return _poultry_feed(text)
    if action == "tailor_cloth":
        return _tailor_cloth(text)
    if action == "biogas_yield":
        return _biogas_yield(text)
    if action == "chit_fund":
        return _chit_fund(text)
    if action == "laundry_bill":
        return _laundry_bill(text)
    if action == "generator_fuel":
        return _generator_fuel(text)
    if action == "tent_hire":
        return _tent_hire(text)
    if action == "crochet_blanket":
        return _crochet_blanket(text)
    if action == "pickle_jars":
        return _pickle_jars(text)
    if action == "tractor_hire":
        return _tractor_hire(text)
    if action == "flour_mill":
        return _flour_mill(text)
    if action == "borewell_cost":
        return _borewell_cost(text)
    if action == "water_can":
        return _water_can(text)
    if action == "meter_units":
        return _meter_units(text)
    if action == "mandi_sale":
        return _mandi_sale(text)
    if action == "flower_garland":
        return _flower_garland(text)
    if action == "bead_necklace":
        return _bead_necklace(text)
    if action == "flex_banner":
        return _flex_banner(text)
    if action == "nursery_trays":
        return _nursery_trays(text)
    if action == "screen_printing":
        return _screen_printing(text)
    if action == "egg_tray":
        return _egg_tray(text)
    if action == "tuition_classes":
        return _tuition_classes(text)
    if action == "coconut_sale":
        return _coconut_sale(text)
    if action == "rangoli_powder":
        return _rangoli_powder(text)
    if action == "mehndi_cones":
        return _mehndi_cones(text)
    if action == "agarbatti_packs":
        return _agarbatti_packs(text)
    if action == "diya_batch":
        return _diya_batch(text)
    if action == "sugarcane_juice":
        return _sugarcane_juice(text)
    if action == "banana_bunch":
        return _banana_bunch(text)
    if action == "papad_packs":
        return _papad_packs(text)
    if action == "idli_plates":
        return _idli_plates(text)
    if action == "panipuri_plates":
        return _panipuri_plates(text)
    if action == "masala_packets":
        return _masala_packets(text)
    if action == "rakhi_batch":
        return _rakhi_batch(text)
    if action == "bangle_sets":
        return _bangle_sets(text)
    if action == "mango_crate":
        return _mango_crate(text)
    if action == "samosa_batch":
        return _samosa_batch(text)
    if action == "kite_batch":
        return _kite_batch(text)
    if action == "leaf_plates":
        return _leaf_plates(text)
    if action == "broom_batch":
        return _broom_batch(text)
    if action == "cotton_wicks":
        return _cotton_wicks(text)
    if action == "jute_bags":
        return _jute_bags(text)
    if action == "metro_card":
        return _metro_card(text)
    if action == "filter_candle":
        return _filter_candle(text)
    if action == "roti_batch":
        return _roti_batch(text)
    if action == "chai_cups":
        return _chai_cups(text)
    if action == "paneer_batch":
        return _paneer_batch(text)
    if action == "dung_cakes":
        return _dung_cakes(text)
    if action == "handloom_sarees":
        return _handloom_sarees(text)
    if action == "ration_kit":
        return _ration_kit(text)
    if action == "cooler_water":
        return _cooler_water(text)
    if action == "dry_fruit_boxes":
        return _dry_fruit_boxes(text)
    if action == "clay_pot_batch":
        return _clay_pot_batch(text)
    if action == "notebook_bundle":
        return _notebook_bundle(text)
    if action == "cycle_repair":
        return _cycle_repair(text)
    if action == "milk_packets":
        return _milk_packets(text)
    if action == "invitation_cards":
        return _invitation_cards(text)
    if action == "seed_packets":
        return _seed_packets(text)
    if action == "vegetable_crates":
        return _vegetable_crates(text)
    if action == "soap_bars":
        return _soap_bars(text)
    if action == "bamboo_baskets":
        return _bamboo_baskets(text)
    if action == "scrap_sale":
        return _scrap_sale(text)
    if action == "steel_utensils":
        return _steel_utensils(text)
    if action == "kulfi_batch":
        return _kulfi_batch(text)
    if action == "mushroom_bags":
        return _mushroom_bags(text)
    if action == "saplings":
        return _saplings(text)
    if action == "purifier_service":
        return _purifier_service(text)
    if action == "umbrella_stock":
        return _umbrella_stock(text)
    if action == "mustard_oil":
        return _mustard_oil(text)
    if action == "vermicompost":
        return _vermicompost(text)
    if action == "beehive_honey":
        return _beehive_honey(text)
    if action == "silk_cocoons":
        return _silk_cocoons(text)
    if action == "cold_storage":
        return _cold_storage(text)
    if action == "paan_leaves":
        return _paan_leaves(text)
    if action == "rice_milling":
        return _rice_milling(text)
    if action == "gym_members":
        return _gym_members(text)
    if action == "jaggery_making":
        return _jaggery_making(text)
    if action == "cashew_kernels":
        return _cashew_kernels(text)
    if action == "rubber_tapping":
        return _rubber_tapping(text)
    if action == "tea_plucking":
        return _tea_plucking(text)
    if action == "fish_pond":
        return _fish_pond(text)
    if action == "coir_rope":
        return _coir_rope(text)
    if action == "turmeric_drying":
        return _turmeric_drying(text)
    if action == "goat_milk":
        return _goat_milk(text)
    if action == "onion_storage":
        return _onion_storage(text)
    if action == "groundnut_oil":
        return _groundnut_oil(text)
    if action == "arecanut_harvest":
        return _arecanut_harvest(text)
    if action == "cardamom_drying":
        return _cardamom_drying(text)
    if action == "cotton_ginning":
        return _cotton_ginning(text)
    if action == "buffalo_milk":
        return _buffalo_milk(text)
    if action == "vanilla_curing":
        return _vanilla_curing(text)
    if action == "saffron_harvest":
        return _saffron_harvest(text)
    if action == "black_pepper":
        return _black_pepper(text)
    if action == "sesame_oil":
        return _sesame_oil(text)
    if action == "raisin_drying":
        return _raisin_drying(text)
    if action == "tamarind_pulp":
        return _tamarind_pulp(text)
    if action == "wool_shearing":
        return _wool_shearing(text)
    if action == "prawn_pond":
        return _prawn_pond(text)
    if action == "drumstick":
        return _drumstick(text)
    if action == "tendu_leaves":
        return _tendu_leaves(text)
    if action == "clove_harvest":
        return _clove_harvest(text)
    if action == "cocoa_beans":
        return _cocoa_beans(text)
    if action == "mahua_flowers":
        return _mahua_flowers(text)
    if action == "duck_eggs":
        return _duck_eggs(text)
    if action == "spirulina":
        return _spirulina(text)
    if action == "moringa_powder":
        return _moringa_powder(text)
    if action == "chironji":
        return _chironji(text)
    if action == "camel_milk":
        return _camel_milk(text)
    if action == "regex":
        return _regex_test(text, mode, other)
    if action in ("encode", "decode"):
        if mode not in ("base64", "url", "hex"):
            raise EverydayError(
                "Choose base64, link (URL) or hex encoding.")
        try:
            if action == "encode" and mode == "base64":
                out = base64.b64encode(text.encode()).decode()
            elif action == "decode" and mode == "base64":
                out = base64.b64decode(
                    "".join(text.split()), validate=True).decode()
            elif action == "encode" and mode == "url":
                out = urllib.parse.quote(text, safe="")
            elif action == "decode" and mode == "url":
                out = urllib.parse.unquote(text)
            elif action == "encode":
                out = text.encode().hex()
            else:
                out = bytes.fromhex("".join(text.split())).decode()
        except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
            raise EverydayError(
                f"That is not valid {mode} text to decode.") from exc
        return {"ok": True, "action": action, "output": out}
    if action == "hash":
        if mode not in ("sha256", "sha1", "md5"):
            raise EverydayError("Choose SHA-256, SHA-1 or MD5.")
        digest = hashlib.new(mode, text.encode()).hexdigest()
        note = ("A fingerprint of the exact text — same text, same "
                "fingerprint.")
        if mode != "sha256":
            note += (f" {mode.upper()} is fine for checking a file "
                     "matches, not for passwords or security.")
        return {"ok": True, "action": action, "output": digest,
                "note": note}
    if action == "compare":
        if not (other or "").strip():
            raise EverydayError(
                "Paste the second text to compare against.")
        if len(other) > MAX_TEXT_CHARS:
            raise EverydayError("That second text is too large.")
        first_lines = text.splitlines()
        second_lines = other.splitlines()
        if len(first_lines) > 10000 or len(second_lines) > 10000:
            raise EverydayError(
                "Compare works on up to 10,000 lines each.")
        if text == other:
            return {"ok": True, "action": action, "output": "",
                    "identical": True, "added_lines": 0,
                    "removed_lines": 0,
                    "note": "The two texts are exactly the same."}
        # P27-PERF: 10,000 alternating lines took ~7 s CPU in
        # difflib; line_diff is exact for small texts, patience
        # beyond that (added/removed counts stay truthful).
        diff_lines = list(_fast_unified_diff(
            first_lines, second_lines, fromfile="first text",
            tofile="second text", lineterm=""))
        added = sum(1 for line in diff_lines
                    if line.startswith("+") and not line.startswith("+++"))
        removed = sum(1 for line in diff_lines
                      if line.startswith("-")
                      and not line.startswith("---"))
        output = "\n".join(diff_lines)
        truncated = len(output) > 50000
        return {"ok": True, "action": action,
                "output": output[:50000], "identical": False,
                "added_lines": added, "removed_lines": removed,
                "truncated": truncated,
                "note": f"{added} line(s) added, {removed} removed."
                        + (" Shown part is cut at 50,000 characters."
                           if truncated else "")}


def _syllable_guess(word: str) -> int:
    """Rough English syllable count for the readability estimate."""
    cleaned = re.sub(r"[^a-z]", "", word.lower())
    if not cleaned:
        return 1
    groups = len(re.findall(r"[aeiouy]+", cleaned))
    if cleaned.endswith("e") and groups > 1:
        groups -= 1
    return max(1, groups)


def text_tool(action: str, text: str = "", mode: str = "",
              other: str = "") -> dict:
    action = (action or "").strip().lower()
    mode = (mode or "").strip().lower()
    text = text or ""
    if len(text) > MAX_TEXT_CHARS:
        raise EverydayError("That text is too large for this tool.")
    if action == "count":
        word_list = re.findall(r"\S+", text)
        words = len(word_list)
        sentences = len(re.findall(r"[.!?]+(?:\s|$)", text.strip())) \
            if text.strip() else 0
        # P23-CREATIVE-EVERYDAY: how hard is this to read? A plain
        # estimate (sentence length + syllable guess, English rules)
        # so a poster/notice writer can simplify before printing.
        # Labelled an estimate; no score invented for empty text.
        parts = [p for p in re.split(r"[.!?]+", text) if p.strip()]
        sentence_words = [len(re.findall(r"\S+", p)) for p in parts]
        ease = None
        verdict = ""
        if words and sentences:
            syllables = sum(_syllable_guess(w) for w in word_list)
            ease = round(max(0.0, min(100.0,
                206.835 - 1.015 * (words / sentences)
                - 84.6 * (syllables / words))), 1)
            verdict = ("Easy to read." if ease >= 70 else
                       "Fairly easy to read." if ease >= 50 else
                       "Hard work to read — shorter sentences and "
                       "plainer words would help.")
        return {"ok": True, "action": action, "words": words,
                "characters": len(text),
                "characters_no_spaces": len(re.sub(r"\s", "", text)),
                "lines": text.count("\n") + 1 if text else 0,
                "sentences": sentences,
                "reading_minutes": round(words / 200, 1) if words else 0,
                "avg_words_per_sentence":
                    round(words / sentences, 1) if sentences else 0,
                "longest_sentence_words":
                    max(sentence_words, default=0),
                "reading_ease": ease,
                "readability": verdict,
                "note": "Reading time assumes about 200 words a "
                        "minute. Reading ease is an estimate from "
                        "sentence length and word length (English "
                        "rules) — a guide, not a judgement."}
    if not text.strip():
        raise EverydayError("Paste some text first.")
    if action == "case":
        if mode == "upper":
            out = text.upper()
        elif mode == "lower":
            out = text.lower()
        elif mode == "title":
            out = text.title()
        elif mode == "sentence":
            out = re.sub(r"(^\s*\w|[.!?]\s+\w)",
                         lambda m: m.group(0).upper(), text.lower())
        else:
            raise EverydayError(
                "Choose UPPER, lower, Title Case or Sentence case.")
        return {"ok": True, "action": action, "output": out}
    if action == "lines":
        lines = [line.rstrip() for line in text.splitlines()]
        if mode in ("sort", "sort_unique"):
            lines = sorted((line for line in lines if line.strip()),
                           key=str.casefold)
            if mode == "sort_unique":
                seen, uniq = set(), []
                for line in lines:
                    if line not in seen:
                        seen.add(line)
                        uniq.append(line)
                lines = uniq
        elif mode == "unique":
            seen, uniq = set(), []
            for line in lines:
                if line.strip() and line not in seen:
                    seen.add(line)
                    uniq.append(line)
            lines = uniq
        elif mode == "remove_blank":
            lines = [line for line in lines if line.strip()]
        elif mode == "reverse":
            lines = list(reversed(lines))
        else:
            raise EverydayError(
                "Choose sort, sort and remove repeats, remove "
                "repeats, remove blank lines, or reverse.")
        return {"ok": True, "action": action, "output": "\n".join(lines),
                "lines": len(lines)}
    if action == "slug":
        folded = unicodedata.normalize("NFKD", text) \
            .encode("ascii", "ignore").decode()
        out = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
        if not out:
            raise EverydayError(
                "Nothing usable for a link name in that text.")
        return {"ok": True, "action": action, "output": out[:200]}
    if action == "markdown_table":
        delimiter = "\t" if "\t" in text.splitlines()[0] else ","
        try:
            rows = [row for row in csv.reader(
                io.StringIO(text), delimiter=delimiter) if row]
        except csv.Error as exc:
            raise EverydayError(f"Not readable as a table: {exc}.") \
                from exc
        if len(rows) < 2:
            raise EverydayError(
                "A table needs a heading row and at least one row "
                "below it, separated by commas.")
        width = len(rows[0])
        for i, row in enumerate(rows[1:], start=2):
            if len(row) != width:
                raise EverydayError(
                    f"Row {i} has {len(row)} value(s) but the heading "
                    f"has {width} — every row must match.")
        def cell(value: str) -> str:
            return value.strip().replace("|", "\\|") \
                .replace("\n", " ")
        lines = ["| " + " | ".join(cell(c) for c in rows[0]) + " |",
                 "| " + " | ".join("---" for _ in rows[0]) + " |"]
        lines += ["| " + " | ".join(cell(c) for c in row) + " |"
                  for row in rows[1:]]
        return {"ok": True, "action": action, "output": "\n".join(lines)}
    if action in ("speakable", "encode", "decode", "hash", "compare",
                  "transcript", "extract", "subtitles", "regex",
                  "subtitle_shift", "units", "number_words",
                  "percent", "subtitle_check", "ratio", "roman",
                  "time_calc", "fraction", "fuel", "electricity",
                  "marks", "recipe", "home", "travel", "pay",
                  "tip", "subtitle_convert", "print_size",
                  "fabric", "knitting", "garden", "tempo",
                  "tank", "unit_price", "shop", "cash",
                  "inverter", "download", "bricks",
                  "wallpaper", "concrete", "solar",
                  "appliance", "field", "list_total",
                  "numbers", "music", "rainwater", "lpg",
                  "stairs", "powerbank", "video_size",
                  "typing", "rent_rise", "slab_bill",
                  "cgpa", "steel_rod", "plaster",
                  "ev_charge", "recharge", "grain_sale",
                  "dilution", "gold_price", "daily_wage",
                  "printing_cost", "milk_bill", "sheet_cut",
                  "yarn_balls", "pump_fill", "bus_pass",
                  "auto_fare", "parcel_charge",
                  "catering_plates", "fees_instalments",
                  "frame_moulding", "timelapse",
                  "voiceover_time", "chmod_calc",
                  "newspaper_bill", "parking_charge",
                  "cricket_run_rate", "sms_segments",
                  "candle_batch", "baker_hydration",
                  "slow_motion", "subnet_calc",
                  "tiffin_bill", "coffee_brew", "resin_mix",
                  "drip_irrigation", "library_fine",
                  "excess_baggage", "barcode_check",
                  "cron_explain", "room_rent_split",
                  "maid_wage", "water_tanker", "spray_mix",
                  "poultry_feed", "tailor_cloth",
                  "biogas_yield", "chit_fund", "laundry_bill",
                  "generator_fuel", "tent_hire",
                  "crochet_blanket", "pickle_jars",
                  "tractor_hire", "flour_mill",
                  "borewell_cost", "water_can",
                  "meter_units", "mandi_sale",
                  "flower_garland", "bead_necklace",
                  "flex_banner", "nursery_trays",
                  "screen_printing", "egg_tray",
                  "tuition_classes", "coconut_sale",
                  "rangoli_powder", "mehndi_cones",
                  "agarbatti_packs", "diya_batch",
                  "sugarcane_juice", "banana_bunch",
                  "papad_packs", "idli_plates",
                  "panipuri_plates", "masala_packets",
                  "rakhi_batch", "bangle_sets",
                  "mango_crate", "samosa_batch",
                  "kite_batch", "leaf_plates",
                  "broom_batch", "cotton_wicks",
                  "jute_bags", "metro_card",
                  "filter_candle", "roti_batch",
                  "chai_cups", "paneer_batch",
                  "dung_cakes", "handloom_sarees",
                  "ration_kit", "cooler_water",
                  "dry_fruit_boxes", "clay_pot_batch",
                  "notebook_bundle", "cycle_repair",
                  "milk_packets", "invitation_cards",
                  "seed_packets", "vegetable_crates",
                  "soap_bars", "bamboo_baskets",
                  "scrap_sale", "steel_utensils",
                  "kulfi_batch", "mushroom_bags",
                  "saplings", "purifier_service",
                  "umbrella_stock", "mustard_oil",
                  "vermicompost", "beehive_honey",
                  "silk_cocoons", "cold_storage",
                  "paan_leaves", "rice_milling",
                  "gym_members", "jaggery_making",
                  "cashew_kernels", "rubber_tapping",
                  "tea_plucking", "fish_pond",
                  "coir_rope", "turmeric_drying",
                  "goat_milk", "onion_storage",
                  "groundnut_oil", "arecanut_harvest",
                  "cardamom_drying", "cotton_ginning",
                  "buffalo_milk", "vanilla_curing",
                  "saffron_harvest", "black_pepper",
                  "sesame_oil", "raisin_drying",
                  "tamarind_pulp", "wool_shearing",
                  "prawn_pond", "drumstick",
                  "tendu_leaves", "clove_harvest",
                  "cocoa_beans", "mahua_flowers",
                  "duck_eggs", "spirulina",
                  "moringa_powder", "chironji",
                  "camel_milk"):
        try:
            return _code_text_tool(action, text, mode, other)
        except EverydayError:
            raise
        except (ValueError, ArithmeticError) as exc:
            # FIX22-BACKEND: a 5,000-digit number in number_words /
            # percent / ratio / roman hit Python's int-conversion
            # limit (ValueError) and 500'd. These are input tools:
            # an unworkable number is a plain refusal.
            raise EverydayError(
                "That number is too large for this tool — "
                "check it and try again.") from exc
    raise EverydayError(
        "Choose count, change case, tidy lines, link name, make a "
        "table, encode, decode, fingerprint, compare, clean "
        "for reading, tidy a transcript, pull out emails, links "
        "and phone numbers, make subtitles, move subtitles, "
        "convert units, write an amount in words, work out a "
        "percent, check subtitles, work out a ratio or picture "
        "size, convert Roman numerals, work out clock time, "
        "work out fractions, fuel and mileage, electricity "
        "units, marks and attendance, scale a recipe, paint "
        "and tiles, travel speed and time, pay, tip and "
        "split, convert subtitles, work out print size, "
        "curtain fabric, knitting gauge, a garden bed, music "
        "tempo, water-tank litres, pack unit price, shop "
        "margin and break-even, cash change into notes, "
        "inverter battery hours, download time, bricks for "
        "a wall, wallpaper rolls, concrete mix materials, "
        "solar panel yield, appliance running cost, seed and "
        "fertiliser field amounts, a shopping list total, a "
        "number summary, music scale and chord notes, "
        "rainwater from a roof, LPG cylinder days, stair "
        "steps, power bank phone charges, video file size, "
        "typing speed, rent rise year by year, a slab bill, "
        "CGPA, steel rod weight, plaster materials, EV "
        "charging, recharge cost a day, a grain sale, a "
        "dilution mix, gold price by karat, daily wage, "
        "printing cost, a milk bill, sheet cutting, yarn "
        "balls, pump fill time, bus pass or tickets, "
        "auto fare, parcel charge, catering plates, fees "
        "instalments, frame moulding, timelapse, "
        "voiceover time, chmod permissions, a newspaper "
        "bill, a parking charge, cricket run rate, SMS "
        "segments, a candle batch, bread hydration, slow "
        "motion, a subnet, a tiffin bill, a coffee brew "
        "ratio, a resin mix, drip irrigation water, a "
        "library fine, excess baggage, a barcode check "
        "digit, a cron expression, a room rent split by "
        "days stayed, a maid or cook wage, a water "
        "tanker, a spray mix, poultry feed, tailor cloth, "
        "biogas yield, a chit fund, a laundry bill, "
        "generator fuel, tent hire, a crochet blanket, "
        "pickle jars, tractor hire, a flour mill, a "
        "borewell cost, a water can month, meter units, a "
        "mandi sale, flower garlands, a bead necklace, a "
        "flex banner, nursery trays, screen printing, "
        "egg trays, tuition classes, a coconut sale, "
        "rangoli powder, mehndi cones, agarbatti packs, "
        "a diya batch, sugarcane juice, banana dozen, "
        "papad packs, idli plates, panipuri plates, "
        "masala packets, a rakhi batch, bangle sets, "
        "mango crates, a samosa batch, a kite batch, "
        "leaf plates, a broom batch, cotton wicks, "
        "jute bags, a metro card, a filter candle, "
        "a roti batch, chai cups, a paneer batch, "
        "dung cakes, handloom sarees, a ration kit, "
        "cooler water, dry-fruit boxes, clay pots, "
        "a notebook bundle, a cycle repair, milk "
        "packets, invitation cards, seed packets, "
        "vegetable crates, soap bars, "
        "bamboo baskets, a scrap sale, steel utensils, "
        "a kulfi batch, mushroom bags, saplings, "
        "purifier service, umbrella stock, mustard "
        "oil, vermicompost, beehive honey, silk "
        "cocoons, cold storage, paan leaves, rice "
        "milling, gym members, jaggery, cashew "
        "kernels, rubber tapping, tea plucking, a "
        "fish pond, coir rope, turmeric drying, goat "
        "milk, onion storage, groundnut oil, "
        "arecanut, cardamom drying, cotton ginning, "
        "buffalo milk, vanilla curing, saffron, black "
        "pepper, sesame oil, raisin drying, tamarind "
        "pulp, wool shearing, a prawn pond, drumstick, "
        "tendu leaves, clove harvest, cocoa beans, "
        "mahua flowers, duck eggs, spirulina, moringa "
        "powder, chironji, camel milk, or test a "
        "pattern.")


# ---------------------------------------------------- P18: colour
def _parse_colour(raw: str) -> tuple[int, int, int]:
    # P51B20-B: colour words ("red", "sky blue") are how a
    # person asks; they were refused with hex/rgb/hsl jargon.
    named = colour_rgb(raw or "")
    if named is not None:
        return named
    value = (raw or "").strip().lower()
    match = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6})", value)
    if match:
        hexpart = match.group(1)
        if len(hexpart) == 3:
            hexpart = "".join(c * 2 for c in hexpart)
        return tuple(int(hexpart[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    match = re.fullmatch(
        r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", value)
    if match:
        rgb = tuple(int(g) for g in match.groups())
        if all(0 <= c <= 255 for c in rgb):
            return rgb  # type: ignore[return-value]
    match = re.fullmatch(
        r"hsl\(\s*(\d{1,3})(?:deg)?\s*,\s*(\d{1,3})%\s*,\s*"
        r"(\d{1,3})%\s*\)", value)
    if match:
        hue, sat, light = (int(g) for g in match.groups())
        if hue <= 360 and sat <= 100 and light <= 100:
            r, g, b = colorsys.hls_to_rgb(
                hue % 360 / 360, light / 100, sat / 100)
            return round(r * 255), round(g * 255), round(b * 255)
    raise EverydayError(
        "That colour was not understood — try a name like red "
        "or sky blue, or a code like #ff8800.")


def _luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#" + "".join(f"{max(0, min(255, c)):02x}" for c in rgb)


# Standard colour-vision simulation matrices (Vienot/Brettel style,
# widely published constants); rows sum to 1, so greys stay grey.
_COLOUR_VISION_MATRICES = {
    "protanopia": ((0.567, 0.433, 0.0), (0.558, 0.442, 0.0),
                   (0.0, 0.242, 0.758)),
    "deuteranopia": ((0.625, 0.375, 0.0), (0.7, 0.3, 0.0),
                     (0.0, 0.3, 0.7)),
    "tritanopia": ((0.95, 0.05, 0.0), (0.0, 0.433, 0.567),
                   (0.0, 0.475, 0.525)),
}

def colour_tool(colour: str, background: str = "#ffffff") -> dict:
    rgb = _parse_colour(colour)
    bg = _parse_colour(background or "#ffffff")
    hue, light, sat = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    lum, bg_lum = _luminance(rgb), _luminance(bg)
    hi, lo = max(lum, bg_lum), min(lum, bg_lum)
    contrast = (hi + 0.05) / (lo + 0.05)

    # P20-CREATIVE-EVERYDAY: colours that go with it (harmonies from
    # the colour wheel, tints/shades by mixing) and the readable text
    # colour to put on it — plain design help, computed locally.
    def shifted(degrees: float) -> str:
        r, g, b = colorsys.hls_to_rgb(
            (hue + degrees / 360) % 1.0, light, sat)
        return _hex((round(r * 255), round(g * 255), round(b * 255)))

    def mixed(target: int, share: float) -> str:
        return _hex(tuple(round(c + (target - c) * share) for c in rgb))  # type: ignore[arg-type]

    palette = {
        "complementary": shifted(180),
        "analogous": [shifted(-30), shifted(30)],
        "triadic": [shifted(120), shifted(240)],
        "tints": [mixed(255, s) for s in (0.25, 0.5, 0.75)],
        "shades": [mixed(0, s) for s in (0.25, 0.5, 0.75)],
    }
    on_black = (lum + 0.05) / 0.05
    on_white = 1.05 / (lum + 0.05)
    best_text = "#000000" if on_black >= on_white else "#ffffff"
    # P21-CREATIVE-EVERYDAY: even steps from the colour to the
    # background (poster bands, a fade, the exact halfway mix).
    # P22-CREATIVE-EVERYDAY: how the pair looks with common colour
    # vision differences (standard simulation matrices, approximate)
    # — red/green poster pairs that collapse are caught before print.
    def simulated(rgb_value, matrix):
        return tuple(round(sum(row[i] * rgb_value[i] for i in range(3)))
                     for row in matrix)

    vision = {}
    for name, matrix in _COLOUR_VISION_MATRICES.items():
        sim_fg = simulated(rgb, matrix)
        sim_bg = simulated(bg, matrix)
        fg_lum, bg_sim_lum = _luminance(sim_fg), _luminance(sim_bg)
        sim_contrast = (max(fg_lum, bg_sim_lum) + 0.05) / \
            (min(fg_lum, bg_sim_lum) + 0.05)
        vision[name] = {
            "colour": _hex(sim_fg), "background": _hex(sim_bg),
            "contrast": round(sim_contrast, 2),
            "readable": sim_contrast >= 4.5}
    gradient = [_hex(tuple(round(c + (b - c) * step / 4)
                            for c, b in zip(rgb, bg, strict=True)))  # type: ignore[arg-type]
                for step in range(5)]
    return {
        "ok": True,
        "hex": _hex(rgb),
        "rgb": f"rgb({rgb[0]}, {rgb[1]}, {rgb[2]})",
        "hsl": f"hsl({round(hue * 360) % 360}, {round(sat * 100)}%, "
               f"{round(light * 100)}%)",
        "background": _hex(bg),
        "contrast": round(contrast, 2),
        "passes_aa": contrast >= 4.5,
        "passes_aa_large": contrast >= 3.0,
        "palette": palette,
        "gradient": gradient,
        "mix": gradient[2],
        "colour_vision": vision,
        "best_text_colour": best_text,
        "best_text_contrast": round(max(on_black, on_white), 2),
        "note": "Readable text needs at least 4.5:1 (3:1 for large "
                "headings) — the WCAG AA rule.",
    }


# ----------------------------------------------------- P18: photo
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000


def image_tool(data: bytes, fmt: str = "jpg", max_width: int = 0,
               quality: int = 85, target_kb: int = 0,
               ) -> tuple[bytes, str, dict]:
    """Resize / convert / shrink a photo, metadata stripped.

    The form-upload job: "photo under 50 KB, JPG". Stateless — the
    picture is processed in memory and never stored. EXIF (including
    location) is dropped by re-encoding; orientation is applied first
    so the picture does not come out sideways.
    """
    from PIL import Image, ImageOps
    fmt = (fmt or "jpg").strip().lower().replace("jpeg", "jpg")
    if fmt not in ("jpg", "png", "webp"):
        raise EverydayError("Choose JPG, PNG or WebP for the photo.")
    if not data:
        raise EverydayError("Choose a photo first.")
    if len(data) > MAX_IMAGE_BYTES:
        raise EverydayError(
            f"That photo is over {MAX_IMAGE_BYTES // (1024 * 1024)} MB "
            "— too large for this tool.")
    try:
        img = Image.open(io.BytesIO(data))
        # P51B124-F: pixel cap BEFORE load() inflates the raster
        # (a small file can declare 144 megapixels); the check
        # ran after load, so the huge picture was fully read
        # into memory first and only then refused.
        if img.width * img.height > MAX_IMAGE_PIXELS:
            raise EverydayError(  # noqa: TRY301 — caught below
                "That photo has too many pixels for this tool.")
        img.load()
    except EverydayError:
        raise
    except Exception as exc:  # noqa: BLE001 — plain words
        raise EverydayError(
            "That file could not be read as a photo. Try a JPG, PNG "
            "or WebP picture.") from exc
    img = ImageOps.exif_transpose(img)
    if max_width and int(max_width) > 0:
        cap = max(16, min(int(max_width), 8000))
        if img.width > cap:
            img = img.resize(
                (cap, max(1, round(img.height * cap / img.width))),
                Image.LANCZOS)
    quality = max(30, min(int(quality or 85), 95))
    target = int(target_kb or 0) * 1024

    def encode(image, q: int) -> bytes:
        work = image
        if fmt == "jpg" and work.mode not in ("RGB", "L"):
            background = Image.new("RGB", work.size, (255, 255, 255))
            if work.mode in ("RGBA", "LA", "P"):
                work = work.convert("RGBA")
                background.paste(work, mask=work.split()[-1])
                work = background
            else:
                work = work.convert("RGB")
        buf = io.BytesIO()
        if fmt == "jpg":
            work.save(buf, "JPEG", quality=q, optimize=True)
        elif fmt == "webp":
            work.save(buf, "WEBP", quality=q, method=4)
        else:
            work.save(buf, "PNG", optimize=True)
        return buf.getvalue()

    out = encode(img, quality)
    if target > 0 and len(out) > target:
        # Lower quality first (keeps size), then shrink dimensions.
        # Stop at a readable floor and report honestly if the target
        # still cannot be met — never pretend.
        current, q = img, quality
        while len(out) > target and q > 30 and fmt != "png":
            q = max(30, q - 10)
            out = encode(current, q)
        while len(out) > target and min(current.size) > 32:
            current = current.resize(
                (max(16, int(current.width * 0.8)),
                 max(16, int(current.height * 0.8))), Image.LANCZOS)
            out = encode(current, q)
            if current.width <= 32 or current.height <= 32:
                break
        img = current
    info = {"width": img.width, "height": img.height,
            "size_before": len(data), "size_after": len(out),
            "under_target": bool(target and len(out) <= target)}
    mime = {"jpg": "image/jpeg", "png": "image/png",
            "webp": "image/webp"}[fmt]
    return out, mime, info


def photo_palette(data: bytes, count: int = 6) -> dict:
    """P21-CREATIVE-EVERYDAY: the main colours of a photo, for design.

    "Make my poster match this photo" — the dominant colours with
    their share of the picture and the readable text colour for each,
    computed on this device (median-cut on a small copy; see-through
    pixels do not count). The photo is never stored.
    """
    from PIL import Image, ImageOps  # noqa: PLC0415 — lazy Pillow
    if not 2 <= int(count) <= 12:
        raise EverydayError("Ask for 2 to 12 colours from the photo.")
    if not data:
        raise EverydayError("Choose a photo first.")
    if len(data) > MAX_IMAGE_BYTES:
        raise EverydayError(
            f"That photo is over {MAX_IMAGE_BYTES // (1024 * 1024)} MB "
            "— too large for this tool.")
    try:
        img = Image.open(io.BytesIO(data))
        # P51B124-F: pixel cap BEFORE load() inflates the raster
        # (a small file can declare 144 megapixels); the check
        # ran after load, so the huge picture was fully read
        # into memory first and only then refused.
        if img.width * img.height > MAX_IMAGE_PIXELS:
            raise EverydayError(  # noqa: TRY301 — caught below
                "That photo has too many pixels for this tool.")
        img.load()
    except EverydayError:
        raise
    except Exception as exc:  # noqa: BLE001 — plain words
        raise EverydayError(
            "That file could not be read as a photo. Try a JPG, PNG "
            "or WebP picture.") from exc
    img = ImageOps.exif_transpose(img).convert("RGBA")
    width, height = img.size
    img.thumbnail((200, 200))
    opaque = [px[:3] for px in img.getdata() if px[3] >= 128]
    if not opaque:
        raise EverydayError(
            "That picture is fully see-through, so it has no colours "
            "to pick.")
    strip = Image.new("RGB", (len(opaque), 1))
    strip.putdata(opaque)
    quantized = strip.quantize(colors=int(count),
                               method=Image.MEDIANCUT)
    palette = quantized.getpalette() or []
    histogram = quantized.histogram()
    total = len(opaque)
    colours = []
    for index, pixels in sorted(enumerate(histogram),
                                key=lambda pair: -pair[1]):
        if not pixels:
            continue
        rgb = tuple(palette[index * 3:index * 3 + 3])
        lum = _luminance(rgb)  # type: ignore[arg-type]
        colours.append({
            "hex": _hex(rgb),  # type: ignore[arg-type]
            "rgb": f"rgb({rgb[0]}, {rgb[1]}, {rgb[2]})",
            "share_percent": round(100 * pixels / total, 1),
            "best_text_colour": "#000000"
            if (lum + 0.05) / 0.05 >= 1.05 / (lum + 0.05)
            else "#ffffff"})
    return {"ok": True, "colours": colours, "width": width,
            "height": height,
            "note": "Main colours picked on this device from a small "
                    "copy of the photo; shares are approximate. "
                    "The photo was not stored."}


def photo_details(data: bytes) -> dict:
    """P22-CREATIVE-EVERYDAY: check a photo before sharing it.

    Size, shape and whether hidden details ride along (where it was
    taken, camera/date tags, written text chunks) — presence only.
    The values themselves are never returned, so checking a photo
    cannot leak the very thing it warns about. Never stored.
    """
    from PIL import Image, ImageOps  # noqa: PLC0415 — lazy Pillow
    if not data:
        raise EverydayError("Choose a photo first.")
    if len(data) > MAX_IMAGE_BYTES:
        raise EverydayError(
            f"That photo is over {MAX_IMAGE_BYTES // (1024 * 1024)} MB "
            "— too large for this tool.")
    try:
        img = Image.open(io.BytesIO(data))
        # P51B124-F: pixel cap BEFORE load() inflates the raster
        # (a small file can declare 144 megapixels); the check
        # ran after load, so the huge picture was fully read
        # into memory first and only then refused.
        if img.width * img.height > MAX_IMAGE_PIXELS:
            raise EverydayError(  # noqa: TRY301 — caught below
                "That photo has too many pixels for this tool.")
        img.load()
    except EverydayError:
        raise
    except Exception as exc:  # noqa: BLE001 — plain words
        raise EverydayError(
            "That file could not be read as a photo. Try a JPG, PNG "
            "or WebP picture.") from exc
    fmt = (img.format or "").upper()
    exif = {}
    try:
        exif = dict(img.getexif() or {})
    except Exception:  # noqa: BLE001 — unreadable tags = none reported
        exif = {}
    has_location = False
    try:
        gps = img.getexif().get_ifd(0x8825)
        has_location = bool(gps)
    except Exception:  # noqa: BLE001 — no GPS block
        has_location = False
    # Make/Model/Software/DateTime and original-digitised times.
    camera_tags = {271, 272, 305, 306, 36867, 36868}
    has_camera = any(tag in exif for tag in camera_tags)
    # ImageDescription/UserComment/XPComment, or PNG text chunks.
    text_tags = {270, 37510, 40092}
    has_text = any(tag in exif for tag in text_tags) or bool(
        getattr(img, "text", None))
    shown = ImageOps.exif_transpose(img)
    warnings = []
    if has_location:
        warnings.append("it carries where it was taken (location)")
    if has_camera:
        warnings.append("it carries camera/date details")
    if has_text:
        warnings.append("it carries written text details")
    note = ("Before sharing: " + "; ".join(warnings) + ". The photo "
            "shrinker above removes these. The photo was not stored."
            if warnings else
            "No location, camera or written details found in this "
            "photo. The photo was not stored.")
    return {"ok": True, "format": fmt, "width": shown.width,
            "height": shown.height, "size_bytes": len(data),
            "has_location": has_location,
            "has_camera_details": has_camera,
            "has_text_details": has_text, "note": note}
