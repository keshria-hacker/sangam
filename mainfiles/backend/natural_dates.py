"""natural_dates.py — dates as people write them (P51B20-B).

Calendar events, life reminders and the everyday date tool only
accepted ISO text, so "21 Dec 2026 9am", "21/12/2026" (the
Indian day-first form documents/Analyze/sheet already read) and
"21 disambar 2026" were refused with ISO jargon — exactly the
forms a person, a voice note or a small local model produces.
One leaf parser so the three surfaces agree. Impossible dates
("31 Feb 2026", "21 Dec 2026 13pm") return None: no invented
day or time. Ambiguous slash dates stay day-first, the house
convention everywhere else in Sangam.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11,
    "december": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4,
    "jun": 6, "jul": 7, "aug": 8, "sept": 9, "sep": 9,
    "oct": 10, "nov": 11, "dec": 12,
    # Hinglish spellings (documents already read these).
    "janvari": 1, "farvari": 2, "maarch": 3, "aprail": 4,
    "mai": 5, "julai": 7, "agast": 8, "sitambar": 9,
    "sitamber": 9, "aktubar": 10, "navambar": 11,
    "disambar": 12,
    # Devanagari month names.
    "जनवरी": 1, "फ़रवरी": 2, "फरवरी": 2, "मार्च": 3,
    "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8,
    "सितंबर": 9, "सितम्बर": 9, "अक्टूबर": 10, "अक्तूबर": 10,
    "नवंबर": 11, "नवम्बर": 11, "दिसंबर": 12, "दिसम्बर": 12,
}
_MONTH_ALT = "|".join(sorted(_MONTHS, key=len, reverse=True))
_ORDINAL = r"(?:st|nd|rd|th)?"
_TIME = (
    r"(?:\s+(?:at\s+)?(?P<hour>\d{1,2})"
    r"(?::(?P<minute>\d{2}))?(?::(?P<second>\d{2}))?"
    r"\s*(?P<ampm>am|pm|a\.m\.|p\.m\.)?)?"
)
_DAY_FIRST = re.compile(
    rf"^(?P<day>\d{{1,2}}){_ORDINAL}[\s\-/]+(?P<month>{_MONTH_ALT})"
    rf"\.?,?[\s\-/]+(?P<year>\d{{4}}){_TIME}$", re.IGNORECASE)
_MONTH_FIRST = re.compile(
    rf"^(?P<month>{_MONTH_ALT})\.?[\s\-/]+(?P<day>\d{{1,2}})"
    rf"{_ORDINAL},?[\s\-/]+(?P<year>\d{{4}}){_TIME}$", re.IGNORECASE)
_NUMERIC = re.compile(
    rf"^(?P<day>\d{{1,2}})[/\-.](?P<month>\d{{1,2}})"
    rf"[/\-.](?P<year>\d{{4}}){_TIME}$", re.IGNORECASE)
_ISO_LIKE = re.compile(
    rf"^(?P<year>\d{{4}})[/\-.](?P<month>\d{{1,2}})"
    rf"[/\-.](?P<day>\d{{1,2}}){_TIME}$", re.IGNORECASE)


def _build(day: int, month: int, year: int,
           groups: dict) -> datetime | None:
    hour = groups.get("hour")
    minute = int(groups.get("minute") or 0)
    second = int(groups.get("second") or 0)
    if minute > 59 or second > 59:
        return None
    if hour is None:
        clock = time.min
    else:
        hour = int(hour)
        ampm = (groups.get("ampm") or "").replace(".", "").lower()
        if ampm:
            if not 1 <= hour <= 12:
                return None
            if ampm == "pm" and hour != 12:
                hour += 12
            elif ampm == "am" and hour == 12:
                hour = 0
        elif hour > 23:
            return None
        clock = time(hour, minute, second)
    try:
        return datetime.combine(date(year, month, day), clock)
    except ValueError:
        return None


def parse_natural_datetime(raw: object) -> datetime | None:
    """Naive datetime from a plain-words date[/time], else None.

    A date with no time is midnight (the bare-date precedent);
    the caller decides which timezone that wall time lives in.
    """
    if not isinstance(raw, str):
        return None
    text = " ".join(raw.strip().split())
    if not text or len(text) > 60:
        return None
    for pattern in (_DAY_FIRST, _MONTH_FIRST):
        match = pattern.match(text)
        if match:
            groups = match.groupdict()
            return _build(int(groups["day"]),
                          _MONTHS[groups["month"].lower()],
                          int(groups["year"]), groups)
    for pattern in (_NUMERIC, _ISO_LIKE):
        match = pattern.match(text)
        if match:
            groups = match.groupdict()
            return _build(int(groups["day"]), int(groups["month"]),
                          int(groups["year"]), groups)
    return None


def parse_natural_date(raw: object) -> date | None:
    parsed = parse_natural_datetime(raw)
    return parsed.date() if parsed is not None else None
