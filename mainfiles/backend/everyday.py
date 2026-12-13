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

import csv
import io
import json
import math
import secrets
import string
import uuid
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import Date, DateTime, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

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
                picked.extend(range(lo, hi + 1))
            else:
                picked.append(int(part))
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
def format_data(kind: str, action: str, text: str) -> dict:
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
    return {"ok": False,
            "error": "Choose JSON, CSV or XML."}


def _load_json(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise EverydayError(
            f"Not valid JSON: {exc.msg} at line {exc.lineno}, "
            f"column {exc.colno}.") from exc
    except RecursionError as exc:
        raise EverydayError("That JSON is nested too deeply.") from exc


def _format_json(action: str, text: str) -> dict:
    value = _load_json(text)
    if action == "validate":
        return {"ok": True, "output": "",
                "note": f"Valid JSON ({type(value).__name__})."}
    if action == "pretty":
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
        fields: list[str] = []
        for row in value:
            for key in row:
                if key not in fields:
                    fields.append(key)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in value:
            writer.writerow({
                k: (json.dumps(v, ensure_ascii=False)
                    if isinstance(v, (dict, list)) else v)
                for k, v in row.items()})
        return {"ok": True, "output": buf.getvalue().rstrip("\r\n")}
    raise EverydayError("For JSON choose tidy, minify, check or make CSV.")


def _read_csv(text: str) -> tuple[list[str], list[list[str]]]:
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
        records = [dict(zip(header, row, strict=True)) for row in rows]
        return {"ok": True,
                "output": json.dumps(records, indent=2, ensure_ascii=False)}
    if action == "pretty":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([h.strip() for h in header])
        writer.writerows([[c.strip() for c in row] for row in rows])
        return {"ok": True, "output": buf.getvalue().rstrip("\r\n")}
    raise EverydayError("For CSV choose tidy, check or make JSON.")


def _format_xml(action: str, text: str) -> dict:
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        return {"ok": False,
                "error": "XML with a DOCTYPE or ENTITY is refused here — "
                         "it can hide unsafe expansions. Remove that part "
                         "and try again."}
    try:
        root = ET.fromstring(text)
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
            ET.indent(root, space="  ")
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
    for person in people or []:
        name = " ".join(str(person or "").split())[:60]
        if name and name not in names:
            names.append(name)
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
        payer = " ".join(str(expense.get("payer") or "").split())
        if payer not in balance:
            raise EverydayError(
                f"Expense {i}: “{payer or '(nobody)'}” is not in the "
                "people list.")
        try:
            amount = float(expense.get("amount"))
        except (TypeError, ValueError) as exc:
            raise EverydayError(f"Expense {i} needs an amount.") from exc
        if not math.isfinite(amount) or amount <= 0 or amount > 1e12:
            raise EverydayError(f"Expense {i} amount is out of range.")
        among_raw = expense.get("among") or names
        among: list[str] = []
        for person in among_raw:
            name = " ".join(str(person or "").split())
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
def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Habit(Base):
    __tablename__ = "habits"
    __table_args__ = (Index("ix_habits_user", "user_id"),)

    id: Mapped[str] = mapped_column(String(12), primary_key=True,
                                    default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class HabitCheckin(Base):
    __tablename__ = "habit_checkins"
    __table_args__ = (
        UniqueConstraint("habit_id", "day", name="uq_habit_checkin_day"),
        Index("ix_habit_checkins_habit", "habit_id"),
    )

    id: Mapped[str] = mapped_column(String(12), primary_key=True,
                                    default=_new_id)
    habit_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    day: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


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
