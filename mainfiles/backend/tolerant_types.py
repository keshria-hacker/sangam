"""Tolerant stored-timestamp column types (FIX3-REL).

A legacy or corrupt timestamp string in any ``DateTime`` column made
SQLAlchemy's result processor raise ``ValueError: Invalid isoformat
string`` on load, so one bad row 500'd the whole list/detail surface
that contained it (measured: 112 of 288 authenticated GET list
endpoints 500 after seeding one corrupt row per owner-scoped table).
FIX2-REL fixed the chat heart path with a tolerant explicit-column
load and recorded the rest as a leftover; this closes the class.

``TolerantDateTime`` is a ``TypeDecorator`` over the plain
``DateTime`` impl, so the stored schema is byte-identical
(``DATETIME`` affinity, same bind format, Alembic ``compare_type``
sees the same impl) — only the *read* side changes:

* Values the stock processor parses pass through unchanged.
* Recoverable legacy shapes are parsed for real: epoch seconds /
  milliseconds (numeric or numeric text), date-only text, ``Z``
  suffix, and a few common ``strptime`` layouts.
* Anything else (empty text, ``"null"``, junk) reads as the epoch
  sentinel ``1970-01-01 00:00:00`` instead of raising. ``None`` was
  rejected: 156 call sites call ``.isoformat()`` directly on
  ``created_at``/``updated_at``, so ``None`` would only move the
  500. The sentinel keeps sorting/comparison/serialisation total,
  displays as an obviously-wrong 1970 date the owner can act on
  (delete/repair the row), and fails closed where it matters:
  a corrupt ``expires_at`` reads as long-expired, never as valid.
  Writing the row back heals the stored value.

``TolerantDate`` is the same treatment for the one ``Date`` column
family (habit check-in day): unparseable reads as ``1970-01-01``.
"""
from __future__ import annotations

import math as _math
from datetime import UTC, date, datetime

from sqlalchemy import Boolean as _Boolean
from sqlalchemy import Date, DateTime
from sqlalchemy import Float as _Float
from sqlalchemy import Integer as _Integer
from sqlalchemy import String as _String
from sqlalchemy import Text as _Text
from sqlalchemy.types import TypeDecorator

#: Read-back value for an unparseable stored timestamp. Naive, like
#: every value SQLite hands back for a ``DateTime`` column.
EPOCH_SENTINEL = datetime(1970, 1, 1)
EPOCH_DATE_SENTINEL = date(1970, 1, 1)

_STRPTIME_LAYOUTS = (
    "%Y-%m-%d %H:%M:%S.%f%z",
    "%Y-%m-%d %H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y",
)


def parse_stored_datetime(value: object) -> datetime:
    """Best-effort parse of a stored timestamp; never raises.

    Returns a naive datetime (aware inputs are converted to UTC and
    made naive, matching what SQLite round-trips for aware binds).
    Unrecoverable values return :data:`EPOCH_SENTINEL`.
    """
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        parsed = _from_epoch(float(value))
        if parsed is None:
            return EPOCH_SENTINEL
    elif isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in ("null", "none", "nan"):
            return EPOCH_SENTINEL
        parsed = _parse_text(text)
        if parsed is None:
            return EPOCH_SENTINEL
    else:
        return EPOCH_SENTINEL
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def _from_epoch(number: float) -> datetime | None:
    # Milliseconds since epoch are ~1.7e12 today; seconds ~1.7e9.
    # Anything beyond a sane window is junk, not a timestamp.
    if number > 10_000_000_000:  # > year 2286 in seconds: try ms
        number /= 1000.0
    if not (-62_167_219_200 <= number <= 253_402_300_799):
        return None
    try:
        return datetime.fromtimestamp(number, tz=UTC).replace(tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return None


def _parse_text(text: str) -> datetime | None:
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        return datetime.fromisoformat(candidate)
    except ValueError:
        pass
    try:
        only_date = date.fromisoformat(candidate)
        return datetime(only_date.year, only_date.month, only_date.day)
    except ValueError:
        pass
    # Numeric text: epoch seconds/milliseconds stored as text.
    try:
        return _from_epoch(float(candidate))
    except ValueError:
        pass
    for layout in _STRPTIME_LAYOUTS:
        try:
            return datetime.strptime(text, layout)
        except ValueError:
            continue
    return None


class TolerantDateTime(TypeDecorator):
    """``DateTime`` whose read side never raises on stored junk."""

    impl = DateTime
    cache_ok = True

    def result_processor(self, dialect, coltype):  # noqa: ANN001, ANN202, ARG002
        # Bypass the impl processor entirely: TypeDecorator would run
        # it first, and it is the thing that raises on stored junk.
        def process(value):  # noqa: ANN001, ANN202
            if value is None:
                return None
            return parse_stored_datetime(value)

        return process


class TolerantDate(TypeDecorator):
    """``Date`` whose read side never raises on stored junk."""

    impl = Date
    cache_ok = True

    def result_processor(self, dialect, coltype):  # noqa: ANN001, ANN202, ARG002
        def process(value):  # noqa: ANN001, ANN202
            if value is None:
                return None
            if isinstance(value, datetime):
                return value.date()
            if isinstance(value, date):
                return value
            parsed = parse_stored_datetime(value)
            return (parsed.date() if parsed != EPOCH_SENTINEL
                    else EPOCH_DATE_SENTINEL)

        return process


# FIX3-REL layer 3: numeric/boolean columns holding text. SQLite
# affinity happily stores 'junk-text!!' in an INTEGER column, and
# the stock processors hand the string back — int()/float()/
# arithmetic downstream then 500 the surface (measured 12 list
# endpoints). Same read-side-only treatment as timestamps.
#
# FIX3 seam: unparseable/non-finite numeric junk reads as a marked
# zero (JunkInt/JunkFloat), not a plain 0. List/display surfaces
# stay total exactly as before (the marker is an int/float subclass
# equal to 0), but spend-cap checks — where 0 means "no cap" —
# can still tell corruption from a real zero and fail closed,
# which the plain-0 reading silently broke (corrupt hard-stop caps
# stopped firing). Recoverable numeric text ("8", "1.5") parses to
# a plain number: that is legacy spelling, not corruption.
class JunkInt(int):
    """Stored integer junk, read as 0 but recognisable as corrupt.

    Not equal to a plain 0: corruption is not a real zero, and the
    inequality is what makes assigning a plain 0 over it dirty in
    SQLAlchemy, so fixing a corrupt cap back to 0 actually heals
    the stored text instead of silently keeping it.
    """

    def __eq__(self, other: object) -> bool:
        return isinstance(other, JunkInt) and int(self) == int(other)

    def __ne__(self, other: object) -> bool:
        return not self.__eq__(other)

    __hash__ = int.__hash__


class JunkFloat(float):
    """Stored float junk, read as 0.0 but recognisable as corrupt.

    Same not-equal-to-plain-zero rule as JunkInt (see there).
    """

    def __eq__(self, other: object) -> bool:
        return isinstance(other, JunkFloat) and float(self) == float(other)

    def __ne__(self, other: object) -> bool:
        return not self.__eq__(other)

    __hash__ = float.__hash__


def is_junk_number(value: object) -> bool:
    return isinstance(value, (JunkInt, JunkFloat))

def _parse_int(value: object) -> int:  # noqa: PLR0911
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if _math.isfinite(value) else JunkInt(0)
    if isinstance(value, str):
        text = value.strip()
        try:
            return int(text)
        except ValueError:
            pass
        try:
            number = float(text)
        except ValueError:
            return JunkInt(0)
        return int(number) if _math.isfinite(number) else JunkInt(0)
    return JunkInt(0)


def _parse_float(value: object) -> float:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return JunkFloat(0.0)
    else:
        return JunkFloat(0.0)
    # Stored Inf/NaN would poison sums and emit invalid JSON
    # (Infinity) that breaks the whole surface in the browser.
    return number if _math.isfinite(number) else JunkFloat(0.0)


_TRUE_WORDS = frozenset({"1", "true", "t", "yes", "y", "on"})
_FALSE_WORDS = frozenset({"0", "false", "f", "no", "n", "off", ""})


def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        word = value.strip().lower()
        if word in _FALSE_WORDS:
            return False
        if word in _TRUE_WORDS:
            return True
        # Unrecognised non-empty junk: keep today's truthy reading.
        # For totp_credentials.enabled / deletion_pending / used
        # flags that is the fail-closed side; guessing False would
        # silently downgrade a security flag on corrupt data.
        return True
    return bool(value)


class TolerantInteger(TypeDecorator):
    """``Integer`` whose read side never hands back text."""

    impl = _Integer
    cache_ok = True

    def result_processor(self, dialect, coltype):  # noqa: ANN001, ANN202, ARG002
        def process(value):  # noqa: ANN001, ANN202
            return None if value is None else _parse_int(value)

        return process


class TolerantFloat(TypeDecorator):
    """``Float`` whose read side is always a finite float."""

    impl = _Float
    cache_ok = True

    def result_processor(self, dialect, coltype):  # noqa: ANN001, ANN202, ARG002
        def process(value):  # noqa: ANN001, ANN202
            return None if value is None else _parse_float(value)

        return process


class TolerantBoolean(TypeDecorator):
    """``Boolean`` that understands legacy text spellings."""

    impl = _Boolean
    cache_ok = True

    def result_processor(self, dialect, coltype):  # noqa: ANN001, ANN202, ARG002
        def process(value):  # noqa: ANN001, ANN202
            return None if value is None else _parse_bool(value)

        return process


# FIX4-REL: blob bytes stored in a TEXT/VARCHAR column (the leftover
# FIX3 recorded). SQLite returns them as ``bytes``; the stock String
# processor hands bytes through, and the surface then dies at JSON
# serialisation (``UnicodeDecodeError`` / "bytes is not JSON
# serializable") — measured: one blob row 500'd quick-notes, projects,
# goals and chats list + detail + export. Same read-side-only
# treatment: bytes decode UTF-8 with replacement (the row stays
# visible and deletable, obviously damaged, never a whole-surface
# 500), stray numbers read as their text spelling. Writing the row
# back heals the stored value. ``LargeBinary`` columns are untouched:
# bytes there are the real data. The CAST(... AS VARCHAR) decode path
# is covered separately by the tolerant ``text_factory`` on the
# connection (database.py), which sqlite3 consults before any type
# processor runs.
def _parse_stored_text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode("utf-8", "replace")
    return str(value)


class TolerantString(TypeDecorator):
    """``String`` whose read side never hands back bytes."""

    impl = _String
    cache_ok = True

    def result_processor(self, dialect, coltype):  # noqa: ANN001, ANN202, ARG002
        def process(value):  # noqa: ANN001, ANN202
            return None if value is None else _parse_stored_text(value)

        return process


class TolerantText(TypeDecorator):
    """``Text`` whose read side never hands back bytes."""

    impl = _Text
    cache_ok = True

    def result_processor(self, dialect, coltype):  # noqa: ANN001, ANN202, ARG002
        def process(value):  # noqa: ANN001, ANN202
            return None if value is None else _parse_stored_text(value)

        return process
