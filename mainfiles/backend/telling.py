"""telling.py — P47-TELLING: the proactive telling engine (REQ-C-V5, REQ-I-16).

Sangam is two-way: *"Sangam also telling us. I am also telling Sangam.
Sangam also telling me."* Until this batch the pieces existed —
notifications inbox, approval strip, deterministic briefings, calendar
reminders — but nothing decided what is worth telling him, when, how
loudly, or whether he acknowledged it. This module is that decision,
and it is fully deterministic: no model call anywhere, so telling
works with no model, no money and a weak laptop.

Rules (never nag):

* Every telling is one ``telling_events`` row with an importance:
  ``info`` (calm digest), ``needs-you`` (shown in the strip),
  ``urgent`` (shown at once, spoken only if he enabled that).
* Quiet hours (default 22:00–07:00 in his timezone) hold info and
  needs-you until quiet ends; they wait in the next-open digest.
  Urgent is shown immediately but is spoken in quiet hours only when
  he explicitly enabled spoken urgent tellings.
* Per-source toggles: job, approval, reminder, calendar, automation,
  budget. A source he switched off produces no telling at all.
* Dedupe: one row per dedupe key. A repeat scan bumps the repeat
  count; an acknowledged telling is not re-created while its row
  is retained (FIX5-REL/FIX6-JARVIS: acknowledged rows prune after
  90 days / beyond 5,000 per user, stale pending info after 90
  days; pending needs-you/urgent prune only after a year with no
  re-tell, or beyond 5,000 pending per user, oldest needs-you
  first — a still-live source re-creates its telling on the next
  collect, so bounding never silences a live need).
* Acknowledgement is tracked (when + how). An unacknowledged
  needs-you/urgent telling is re-told **once** after a wait
  (escalation), then left alone — REQ-I-16's "re-told once, never
  nagging".
* Spoken only when a voice session is active (``voiceAutoSpeak`` on:
  he is already in a spoken conversation) for needs-you/urgent, or
  for urgent when he enabled ``speak_urgent``. The server decides and
  hands the frontend one calm sentence plus the event ids; the
  frontend speaks it through the existing TTS controller and marks
  the events spoken, so nothing is said twice.

Producers: ``notifications.record_notification`` forwards every
recorded notification here (job/automation/reminder/backup/background
results), and :func:`collect_sources` deterministically scans the
live sources that have no producer hook — pending approvals, due
reminders, calendar events starting soon, budget caps — on next open,
on ``what_needs_me()``, and before a briefing is composed, so the
daily briefing is fed from the same queue.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from collections import OrderedDict
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import case, delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError

from .telling_models import TellingEvent

logger = logging.getLogger(__name__)

SOURCES = ("job", "approval", "reminder", "calendar", "automation", "budget",
           "night")  # P48-NIGHT morning report
SOURCE_LABELS = {
    "job": "Jobs finishing or failing",
    "approval": "Approvals waiting for you",
    "reminder": "Reminders due",
    "calendar": "Calendar starting soon",
    "automation": "Automation results",
    "budget": "Budget warnings",
    "night": "Morning report from night work",  # P48-NIGHT
}
IMPORTANCE = ("info", "needs-you", "urgent")
_RANK = {name: i for i, name in enumerate(IMPORTANCE)}
SURFACES = ("", "chat", "work", "calendar", "life", "settings", "approvals")

# An unacknowledged telling is re-told once after this wait (and only
# outside quiet hours), then never again.
ESCALATE_AFTER = {"needs-you": timedelta(hours=4), "urgent": timedelta(hours=1)}
# Calendar events starting within this window are worth telling.
CALENDAR_SOON = timedelta(minutes=60)
# Notification backfill window for collect_sources.
BACKFILL_WINDOW = timedelta(days=7)
# FIX5-REL retention (bounded, honest): acknowledged tellings and
# stale pending *info* tellings are pruned after this long, and
# acknowledged rows are hard-capped per user. Pruning an
# acknowledged row ends its dedupe-forever guarantee after 90 days:
# a source still live then (an overdue reminder, a crossed budget
# cap) may be told once more — that is stated, not hidden. The
# 7-day notification backfill cannot resurrect a 90-day-old telling.
# FIX6-JARVIS: pending needs-you/urgent were never pruned, so a
# year of ignored failures grew the queue (and every digest read)
# without bound. They now prune only when BOTH stamps are over a
# year old — a live source re-tells on every collect and refreshes
# updated_at, so a live need is never pruned — and pending
# important rows are hard-capped per user (oldest needs-you first,
# urgent last; a pruned live-source telling is re-created by the
# next collect because its dedupe row is gone).
ACK_RETENTION = timedelta(days=90)
PENDING_INFO_RETENTION = timedelta(days=90)
ACK_MAX_PER_USER = 5000
PENDING_IMPORTANT_RETENTION = timedelta(days=365)
PENDING_IMPORTANT_MAX_PER_USER = 5000

DEFAULT_PREFS: dict[str, Any] = {
    "enabled": True,
    "quiet_start": "22:00",
    "quiet_end": "07:00",
    "timezone": "UTC",
    "speak_urgent": False,
    "sources": {source: True for source in SOURCES},
}

# FIX36-BACKEND: a single-digit hour ("7:00", what a time field
# or a hand-edited blob holds) was refused/corrupt while
# "07:00" worked; both are the same quiet time, stored
# zero-padded by validate_prefs.
# FIX37-BACKEND: a single-digit minute ("7:5") was refused/
# corrupt while "7:05" worked — the minute twin of the
# single-digit hour above; stored zero-padded the same way.
_TIME_RE = re.compile(r"^([0-9]|[01]\d|2[0-3]):([0-5]\d|[0-9])$")
# FIX38-BACKEND: the spellings a person actually types —
# "10pm" / "9:30 pm" / "9.30pm" (the 22:00 twin), "22.00"
# (dot clock), a bare hour "22" and "2200" — were refused by
# validate_prefs and read as corrupt (no quiet hours, tellings
# at night) by quiet_window/night, while "7:5" worked. One
# parser for all three, stored zero-padded "HH:MM" as before.
# "22:00:00" stays corrupt (FIX35 pin), as do 24:00 / 23:60.
_TIME_ALT_RE = re.compile(
    r"^(?:(?P<h1>[0-9]|[01]\d|2[0-3])[:.](?P<m1>[0-5]\d|[0-9])"
    r"|(?P<h2>[0-9]|[01]\d|2[0-3])"
    r"|(?P<h3>[01]\d|2[0-3])(?P<m3>[0-5]\d)"
    # FIX40-BACKEND: a zero-padded meridiem hour ("07:30am")
    # was refused/corrupt while "7:30am" and "0730am" worked.
    r"|(?P<h4>1[0-2]|0[1-9]|[1-9])"
    r"(?:[:.](?P<m4>[0-5]\d|[0-9]))?"
    r"\s*(?P<meridiem>[ap]m)"
    # FIX40-BACKEND: a bare three-digit clock ("730" /
    # "700") was refused/corrupt while "0730" and "730am"
    # worked.
    r"|(?P<h6>[0-9])(?P<m6>[0-5]\d)"
    # FIX39-BACKEND: the compact meridiem clock ("730am" /
    # "0700am" / "1230pm") was refused/corrupt while "7:30am"
    # and bare "0730" worked.
    r"|(?P<h5>1[0-2]|0?[1-9])(?P<m5>[0-5]\d)"
    r"\s*(?P<meridiem5>[ap]m))$",
    re.IGNORECASE)


def parse_quiet_time(value: Any) -> time | None:
    """A quiet-hours time in any accepted spelling, or None."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    # FIX42-C: "noon" / "12 noon" / "midnight" / "12 midnight"
    # and "10 o'clock" / "10 oclock pm" (the instant-reminder
    # spellings) were refused/corrupt while "12:00"/"00:00"/
    # "10pm" worked, as were "22h30min", "22:00 hrs" and a
    # trailing-dot "7am.". Normalise to those spellings;
    # "13 o'clock" / "25 o'clock pm" stay corrupt downstream.
    lowered = text.lower().rstrip(".")
    # P51B12-B: Hindi quiet times ("रात 10 बजे", "subah 7
    # baje", "shaam 7:30 baje", Devanagari digits "१०:००")
    # were refused/corrupt while "10pm" / "22:00" worked, so
    # a Hindi user setting quiet hours by voice/API got
    # tellings at night. Period word fixes am/pm; रात 12 बजे
    # is midnight, दोपहर 12 बजे is noon.
    lowered = lowered.translate(
        {0x0966 + i: str(i) for i in range(10)})
    _periods = {"subah": "am", "सुबह": "am", "dopahar": "pm",
                "दोपहर": "pm", "shaam": "pm", "शाम": "pm",
                "raat": "pm", "रात": "pm"}
    _hindi = re.match(
        r"^(subah|सुबह|dopahar|दोपहर|shaam|शाम|raat|रात)\s+"
        r"(\d{1,2})(?:[:.](\d{2}))?\s*(?:baje|बजे)$", lowered) \
        or re.match(
            r"^(\d{1,2})(?:[:.](\d{2}))?\s*(?:baje|बजे)\s+"
            r"(subah|सुबह|dopahar|दोपहर|shaam|शाम|raat|रात)$",
            lowered)
    if _hindi:
        _groups = _hindi.groups()
        if _groups[0] in _periods:
            _period, _hour_s, _min_s = _groups
        else:
            _hour_s, _min_s, _period = _groups
        _hour = int(_hour_s)
        if not 1 <= _hour <= 12:
            return None
        if _periods[_period] == "pm" and _hour != 12:
            _hour += 12
        elif _period in ("raat", "रात") and _hour == 12:
            _hour = 0
        elif _periods[_period] == "am" and _hour == 12:
            _hour = 0
        return time(_hour, int(_min_s or 0))
    if lowered in ("noon", "12 noon"):
        return time(12, 0)
    if lowered in ("midnight", "12 midnight"):
        return time(0, 0)
    oclock = re.match(r"^(\d{1,2})\s*o'?clock\s*([ap]m)?$",
                      lowered)
    if oclock:
        if not 1 <= int(oclock.group(1)) <= 12:
            return None
        text = oclock.group(1) + (oclock.group(2) or "")
    else:
        text = lowered
    text = re.sub(r"\s*hrs?$", "", text)
    if text.endswith(".") and re.search(r"[ap]m\.$", text):
        text = text[:-1]
    # FIX39-BACKEND: "10 p.m." / "7 a.m." (dotted meridiem),
    # "22h30" / "22h" (h clock) and "22 : 00" (spaced colon)
    # were refused by validate_prefs and read as corrupt (no
    # quiet hours) by quiet_window/night, while "10pm" /
    # "22:30" / "22:00" worked. Normalise to those spellings;
    # "22:00:00" / "24:00" / "13pm" stay corrupt.
    text = re.sub(r"\s*:\s*", ":", text)
    text = re.sub(r"([ap])\.m\.?", r"\1m", text,
                  flags=re.IGNORECASE)
    text = re.sub(r"^(\d{1,2})h(\d{2})$", r"\1:\2", text,
                  flags=re.IGNORECASE)
    text = re.sub(r"^(\d{1,2})h$", r"\1", text,
                  flags=re.IGNORECASE)
    # FIX40-BACKEND: "22h30m" / "10h30pm" (h clock with the
    # minute unit / a meridiem) and the dash clock
    # ("22-00" / "10-30pm") were refused/corrupt while
    # "22h30" and "22:00" worked. Normalise to those
    # spellings; "25-00" / "10-60pm" / "00:30am" stay
    # corrupt downstream.
    text = re.sub(r"^(\d{1,2})h(\d{2})(?:m|min)?\s*([ap]m)?$",
                  lambda m: f"{m.group(1)}:{m.group(2)}"
                            f"{m.group(3) or ''}",
                  text, flags=re.IGNORECASE)
    text = re.sub(r"^(\d{1,2})h\s*([ap]m)$", r"\1\2", text,
                  flags=re.IGNORECASE)
    text = re.sub(r"^(\d{1,2})-(\d{2})\s*([ap]m)?$",
                  lambda m: f"{m.group(1)}:{m.group(2)}"
                            f"{m.group(3) or ''}",
                  text, flags=re.IGNORECASE)
    match = _TIME_RE.match(text) or _TIME_ALT_RE.match(text)
    if not match:
        return None
    groups = match.groupdict() if match.re is _TIME_ALT_RE else {}
    if groups.get("meridiem") or groups.get("meridiem5"):
        meridiem = groups.get("meridiem") or groups["meridiem5"]
        hour = int(groups.get("h4") or groups["h5"]) % 12
        if meridiem.lower() == "pm":
            hour += 12
        return time(hour, int(groups.get("m4")
                              or groups.get("m5") or 0))
    if groups.get("h1") is not None:
        return time(int(groups["h1"]), int(groups["m1"]))
    if groups.get("h2") is not None:
        return time(int(groups["h2"]), 0)
    if groups.get("h3") is not None:
        return time(int(groups["h3"]), int(groups["m3"]))
    if groups.get("h6") is not None:
        return time(int(groups["h6"]), int(groups["m6"]))
    return time(int(match.group(1)), int(match.group(2)))


def _naive_utc(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(UTC).replace(tzinfo=None)
    if now.tzinfo is not None:
        return now.astimezone(UTC).replace(tzinfo=None)
    return now


def _zone(name: Any) -> ZoneInfo:
    try:
        return ZoneInfo(str(name or "UTC"))
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def validate_prefs(payload: Any) -> dict[str, Any]:
    """Normalise a telling-preferences payload or raise ValueError
    with a plain message. Unknown keys are refused, never stored."""
    if not isinstance(payload, dict):
        raise ValueError(
            "Those telling settings could not be read. "
            "Choose them again, then save.")
    unknown = set(payload) - set(DEFAULT_PREFS)
    if unknown:
        # Never echo the typed names back (P51B127-A).
        raise ValueError(
            "One of those telling settings is not "
            "available here. Choose from the settings "
            "shown, then save again.")
    prefs: dict[str, Any] = {
        "enabled": DEFAULT_PREFS["enabled"],
        "quiet_start": DEFAULT_PREFS["quiet_start"],
        "quiet_end": DEFAULT_PREFS["quiet_end"],
        "timezone": DEFAULT_PREFS["timezone"],
        "speak_urgent": DEFAULT_PREFS["speak_urgent"],
        "sources": dict(DEFAULT_PREFS["sources"]),
    }
    for key in ("enabled", "speak_urgent"):
        if key in payload:
            if not isinstance(payload[key], bool):
                raise ValueError(
                    "That telling switch must be on or "
                    "off. Choose again, then save.")
            prefs[key] = payload[key]
    for key in ("quiet_start", "quiet_end"):
        if key in payload:
            value = payload[key]
            parsed = parse_quiet_time(value)
            if value is not None and parsed is None:
                raise ValueError(
                    "Quiet hours need a time like 22:00, "
                    "or leave them empty for no quiet "
                    "hours. Check the time, then save "
                    "again.")
            # FIX36-BACKEND: normalise " 7:00 " to "07:00" so
            # equality/storage never depend on spelling.
            prefs[key] = (None if parsed is None else
                          f"{parsed.hour:02d}:{parsed.minute:02d}")
    if (prefs["quiet_start"] is None) != (prefs["quiet_end"] is None):
        raise ValueError(
            "Set both quiet-hours times, or leave both "
            "empty, then save again.")
    if prefs["quiet_start"] is not None \
            and prefs["quiet_start"] == prefs["quiet_end"]:
        # FIX4-JARVIS: equal start/end was silently "no quiet hours"
        # here but "quiet hours configured" in the night runner, so
        # default night tasks were held forever. Refuse plainly.
        raise ValueError(
            "Quiet hours need different start and end "
            "times, or leave both empty for no quiet "
            "hours. Check them, then save again.")
    if "timezone" in payload:
        value = payload["timezone"]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(
                "Choose a timezone like Asia/Kolkata, "
                "then save again.")
        # RAI-F: plain spellings the calendar and automations
        # already read ("IST", "India", "India Standard Time",
        # "asia/kolkata", "Asia / Kolkata") were refused here,
        # the one place a beginner types a zone by hand. Store
        # the canonical name so the reading is never hidden.
        from .calendar_events import canonical_zone_name

        canonical = canonical_zone_name(value.strip())
        try:
            ZoneInfo(canonical)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(
                "That timezone could not be recognised. "
                "Choose one like Asia/Kolkata, then "
                "save again.") from None
        prefs["timezone"] = canonical
    if "sources" in payload:
        sources = payload["sources"]
        if not isinstance(sources, dict):
            raise ValueError(
                "Those telling choices could not be "
                "read. Choose them again, then save.")
        unknown_sources = set(sources) - set(SOURCES)
        if unknown_sources:
            # Never echo the typed names back (P51B127-A;
            # non-string keys also crashed the old join).
            raise ValueError(
                "One of those telling choices is not "
                "available here. Choose from the list "
                "shown, then save again.")
        for source, value in sources.items():
            if not isinstance(value, bool):
                raise ValueError(
                    "Each telling choice must be on or "
                    "off. Choose again, then save.")
            prefs["sources"][source] = value
    return prefs


def _prefs_from_blob(blob: dict) -> dict[str, Any]:
    stored = blob.get("telling") if isinstance(blob, dict) else None
    if not isinstance(stored, dict):
        return validate_prefs({})
    try:
        return validate_prefs(stored)
    except ValueError:
        # FIX5-JARVIS: one corrupt field re-enabled telling (and
        # every source) even when he had switched it off. Salvage
        # the explicit off switches; defaults for the rest.
        # FIX7-JARVIS: salvage every valid field, not only the
        # switches — one corrupt quiet_start discarded a valid
        # timezone/quiet pair, so tellings held/released at the
        # wrong local time.
        prefs = validate_prefs({})
        if isinstance(stored.get("enabled"), bool):
            prefs["enabled"] = stored["enabled"]
        if isinstance(stored.get("speak_urgent"), bool):
            prefs["speak_urgent"] = stored["speak_urgent"]
        quiet = {key: stored.get(key)
                 for key in ("quiet_start", "quiet_end")}
        try:
            salvaged = validate_prefs(quiet)
            prefs["quiet_start"] = salvaged["quiet_start"]
            prefs["quiet_end"] = salvaged["quiet_end"]
        except ValueError:
            pass  # corrupt/incomplete pair: defaults, never half
        timezone = stored.get("timezone")
        if isinstance(timezone, str) and timezone.strip():
            try:
                prefs["timezone"] = validate_prefs(
                    {"timezone": timezone})["timezone"]
            except ValueError:
                pass
        sources = stored.get("sources")
        if isinstance(sources, dict):
            for name, value in sources.items():
                if name in prefs["sources"] \
                        and isinstance(value, bool):
                    prefs["sources"][name] = value
        return prefs


async def load_prefs(db: Any, user_id: str) -> tuple[dict[str, Any], dict]:
    """(telling prefs, full settings blob) for one account."""
    from .models import UserPreference
    from .settings_blob import parse_settings_blob

    pref = await db.get(UserPreference, user_id)
    blob = parse_settings_blob(pref.settings_json if pref else None)
    return _prefs_from_blob(blob), blob


async def save_prefs(db: Any, user_id: str, payload: Any) -> dict[str, Any]:
    """Validate and store telling prefs in the settings blob's
    backend-owned ``telling`` key (survives PUT /user/settings via
    INTERNAL_SETTINGS_KEYS). Fails closed on a corrupt blob."""
    from .models import UserPreference
    from .settings_blob import (
        SettingsBlobCorrupt,
        parse_settings_blob,
        settings_write_lock,
    )

    if not isinstance(payload, dict):
        raise ValueError(
            "Those telling settings could not be read. "
            "Choose them again, then save.")
    async with settings_write_lock(user_id):
        pref = await db.get(UserPreference, user_id)
        if pref is None:
            pref = UserPreference(user_id=user_id)
            db.add(pref)
        try:
            blob = parse_settings_blob(pref.settings_json, for_write=True)
        except SettingsBlobCorrupt as exc:
            raise ValueError(str(exc)) from None
        # FIX4-JARVIS: a partial save merges onto the current rules.
        # Before, PUT {"enabled": false} silently reset quiet hours,
        # timezone and every source toggle to defaults.
        current = _prefs_from_blob(blob)
        merged = {**current, **payload,
                  "sources": {**current["sources"],
                              **(payload.get("sources")
                                 if isinstance(payload.get("sources"), dict)
                                 else {})}}
        if "sources" in payload and not isinstance(payload["sources"], dict):
            merged["sources"] = payload["sources"]  # validator refuses
        prefs = validate_prefs(merged)
        blob["telling"] = prefs
        pref.settings_json = json.dumps(blob)
        await db.commit()
    return prefs


def _parse_hhmm(value: str) -> time:
    parsed = parse_quiet_time(value)
    assert parsed is not None  # callers check the spelling first
    return parsed


def quiet_window(prefs: dict, now: datetime | None = None) -> tuple[bool, datetime | None]:
    """(in quiet hours now, naive-UTC instant quiet ends or None)."""
    # FIX35-BACKEND: a corrupt quiet time ("junk", 2200,
    # "22:00:00") crashed the scheduler tick with ValueError/
    # AttributeError instead of reading as no quiet hours (the
    # equal-times legacy rule); stored prefs are validated, but
    # a direct caller must not take the night runner down.
    if not isinstance(prefs, dict):
        return False, None
    start, end = prefs.get("quiet_start"), prefs.get("quiet_end")
    if parse_quiet_time(start) is None \
            or parse_quiet_time(end) is None:
        return False, None
    start, end = start.strip(), end.strip()
    # FIX36-BACKEND: equal times spelled with padding spaces
    # ("22:00 " vs "22:00") skipped the equal-times rule and
    # read as quiet hours all day, holding tellings.
    if _parse_hhmm(start) == _parse_hhmm(end):
        return False, None
    zone = _zone(prefs.get("timezone"))
    local = _naive_utc(now).replace(tzinfo=UTC).astimezone(zone)
    start_t, end_t = _parse_hhmm(start), _parse_hhmm(end)
    local_t = local.timetz().replace(tzinfo=None)
    if start_t < end_t:  # same-day window, e.g. 13:00–15:00
        inside = start_t <= local_t < end_t
        end_local = local.replace(hour=end_t.hour, minute=end_t.minute,
                                  second=0, microsecond=0)
    else:  # overnight window, e.g. 22:00–07:00
        inside = local_t >= start_t or local_t < end_t
        end_local = local.replace(hour=end_t.hour, minute=end_t.minute,
                                  second=0, microsecond=0)
        if local_t >= start_t:
            end_local += timedelta(days=1)
    if not inside:
        return False, None
    end_utc = end_local.astimezone(UTC)
    # FIX35-BACKEND: a quiet end inside the spring-forward gap
    # (02:30 on the night clocks jump 02:00->03:00) does not
    # exist; the naive conversion held tellings until 03:30
    # local, half an hour past the jump that already passed
    # the end. Quiet ends at the jump instant itself.
    if end_utc.astimezone(zone).replace(tzinfo=None) != \
            end_local.replace(tzinfo=None):
        for _ in range(300):
            earlier = end_utc - timedelta(minutes=1)
            if earlier.astimezone(zone).replace(tzinfo=None) < \
                    end_local.replace(tzinfo=None):
                break
            end_utc = earlier
    return True, end_utc.replace(tzinfo=None)


def in_quiet_hours(prefs: dict, now: datetime | None = None) -> bool:
    return quiet_window(prefs, now)[0]


def _deliver_after(prefs: dict, importance: str, now: datetime) -> datetime:
    if importance == "urgent":
        return now  # shown at once; speaking is gated separately
    inside, ends = quiet_window(prefs, now)
    return ends if inside and ends is not None else now


def _dedupe_key(user_id: str, dedupe_key: str) -> str:
    """Owner-prefixed dedupe key inside the 200-char column.

    FIX4-JARVIS: plain truncation made two different long keys with
    a shared 200-char prefix collide into one telling (the second
    silently suppressed / overwriting the first's words). A hash
    suffix keeps distinct keys distinct."""
    full = f"{user_id}:{dedupe_key}"
    if len(full) <= 200:
        return full
    digest = hashlib.sha256(full.encode("utf-8")).hexdigest()[:16]
    return f"{full[:183]}:{digest}"


def _is_deliverable(event: TellingEvent, prefs: dict,
                    moment: datetime) -> bool:
    """Whether a pending telling may be shown at ``moment``.

    FIX4-JARVIS: the hold is decided by the quiet hours in force
    NOW, not only by the ``deliver_after`` stamped at creation. A
    telling created at 21:59 was shown all night once quiet hours
    began, and one held for a quiet window he then shortened stayed
    hidden until the old end. Urgent is always shown (speaking is
    gated separately). ``deliver_after`` in the future only ever
    meant a quiet hold, so outside quiet hours it no longer hides
    the telling."""
    if event.importance == "urgent":
        return True
    return not in_quiet_hours(prefs, moment)


async def tell(  # noqa: PLR0913 — one telling's full identity
    db: Any, *, user_id: str, source: str, importance: str, title: str,
    body: str = "", dedupe_key: str, surface: str = "",
    now: datetime | None = None, prefs: dict | None = None,
) -> tuple[TellingEvent | None, bool, str]:
    """Queue one telling. Returns (event, created, suppressed_reason).

    Never commits: the caller owns the transaction, so a telling
    recorded beside a run's terminal state commits with it. A
    suppressed telling (engine off / source off) creates no row.
    """
    if source not in SOURCES:
        raise ValueError(
            "That kind of telling is not available "
            "here. Choose one from the list shown.")
    if importance not in IMPORTANCE:
        raise ValueError(
            "That importance level is not available "
            "here. Choose info, needs-you or urgent.")
    if surface not in SURFACES:
        surface = ""
    if prefs is None:
        prefs, _blob = await load_prefs(db, user_id)
    if not prefs["enabled"]:
        return None, False, "telling is switched off"
    if not prefs["sources"].get(source, True):
        return None, False, f"{source} tellings are switched off"
    moment = _naive_utc(now)
    # FIX9-JARVIS: telling words are shown on the strip, spoken
    # aloud and sent to a paired phone, yet title/body were stored
    # verbatim — a job failure carrying api_key=… was told whole.
    # The source row keeps the user's words; the telling copy is
    # scrubbed (approval-preview precedent).
    from .agent_runtime.approval import _scrub_preview_text

    title = _scrub_preview_text(str(title or ""))
    body = _scrub_preview_text(str(body or ""))
    key = _dedupe_key(user_id, str(dedupe_key))
    existing = (await db.execute(
        select(TellingEvent).where(TellingEvent.dedupe_key == key)
    )).scalars().first()
    if existing is not None:
        upgraded = _RANK[importance] > _RANK.get(existing.importance, 0)
        if existing.status == "pending" or upgraded:
            # FIX4-JARVIS: an acknowledged telling that later becomes
            # MORE important reopens — he acked the soft budget
            # warning, not the hard-cap urgent that followed, and a
            # reminder acked on its due day still goes urgent when a
            # day overdue. Same-importance repeats stay acked.
            # FIX42-C: atomic increment — two concurrent
            # repeat scans both read repeat_count=N and both
            # wrote N+1, losing a repeat (the escalate claim
            # already increments in SQL).
            existing.repeat_count = func.coalesce(
                TellingEvent.repeat_count, 1) + 1
            existing.updated_at = moment
            # FIX3-CHAT: a repeat scan freshens the words — a calendar
            # telling created at "in 60 minutes" must not still say so
            # at T-5, and a reminder whose note changed says the new note.
            if existing.title != title[:200] or existing.body != body[:2000]:
                existing.title = title[:200]
                existing.body = body[:2000]
            if upgraded:
                # The same thing got more important (e.g. a budget
                # warning crossing the hard cap): raise it, let
                # urgent through quiet hours, and treat the raised
                # level as freshly told (its own shown/spoken/one
                # re-tell), not as an old telling due to escalate
                # the moment it appears.
                existing.importance = importance
                existing.title = title[:200]
                existing.body = body[:2000]
                existing.status = "pending"
                existing.acknowledged_at = None
                existing.ack_via = ""
                existing.escalated_at = None
                existing.spoken = False
                existing.shown_count = 0
                existing.created_at = moment
                existing.deliver_after = _deliver_after(
                    prefs, importance, moment)
            await db.flush()
            # The atomic increment leaves repeat_count expired;
            # reload it here so callers reading it do not hit
            # lazy IO outside the async context.
            await db.refresh(existing, ["repeat_count"])
        return existing, False, ""
    event = TellingEvent(
        user_id=user_id, source=source, importance=importance,
        title=title[:200], body=body[:2000], dedupe_key=key,
        surface=surface, status="pending",
        deliver_after=_deliver_after(prefs, importance, moment),
        created_at=moment, updated_at=moment)
    db.add(event)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError:
        existing = (await db.execute(
            select(TellingEvent).where(TellingEvent.dedupe_key == key)
        )).scalars().first()
        return existing, False, ""
    return event, True, ""


# Notification kind -> (source, importance, surface). Kinds not listed
# (external ingress, decision routing, automation_changed) are inbox
# records, not things Sangam proactively tells him about.
NOTIFICATION_TELLING: dict[str, tuple[str, str, str]] = {
    "workflow_completed": ("job", "info", "work"),
    "workflow_failed": ("job", "needs-you", "work"),
    "workflow_attention": ("job", "needs-you", "work"),
    "automation_completed": ("automation", "info", "work"),
    "automation_failed": ("automation", "needs-you", "work"),
    "automation_attention": ("automation", "needs-you", "work"),
    "background_turn_done": ("job", "info", "chat"),
    "background_turn_failed": ("job", "needs-you", "chat"),
    # P48-DELEGATE: a delegated agent finishing is told, two-way —
    # done/cancelled quietly, failed as needs-you.
    "delegated_run_completed": ("job", "info", "work"),
    "delegated_run_cancelled": ("job", "info", "work"),
    "delegated_run_failed": ("job", "needs-you", "work"),
    "background_turn_interrupted": ("job", "needs-you", "chat"),
    "backup_completed": ("job", "info", "settings"),
    "backup_failed": ("job", "needs-you", "settings"),
    "life_reminder": ("reminder", "needs-you", "life"),
    "system_alert": ("automation", "urgent", "work"),
}


async def tell_from_notification(
    db: Any, *, user_id: str, dedup_key: str, kind: str, title: str,
    body: str = "", now: datetime | None = None,
) -> TellingEvent | None:
    """Forward one recorded notification into the telling queue.
    Best-effort by contract: the caller (record_notification) treats
    a failure here as a logged warning, never a broken notification."""
    mapping = NOTIFICATION_TELLING.get(kind)
    if mapping is None:
        return None
    source, importance, surface = mapping
    event, _created, _reason = await tell(
        db, user_id=user_id, source=source, importance=importance,
        title=title, body=body, dedupe_key=f"notif:{dedup_key}",
        surface=surface, now=now)
    return event


async def acknowledge(
    db: Any, *, user_id: str, event_id: str, via: str = "strip",
    now: datetime | None = None,
) -> TellingEvent | None:
    """Mark one of the caller's tellings acknowledged. Owner-scoped:
    another account's event reads as unknown. Idempotent."""
    event = await db.get(TellingEvent, event_id)
    if event is None or event.user_id != user_id:
        return None
    if event.status != "acknowledged":
        # FIX26-SEC: conditional on the importance that was read —
        # a telling upgraded to urgent between the strip render
        # and this ack (budget hard cap, reminder a day overdue)
        # was acknowledged unseen at its new level. The upgraded
        # row stays pending and this returns it as it now stands.
        moment = _naive_utc(now)
        result = await db.execute(
            update(TellingEvent)
            .where(TellingEvent.id == event_id,
                   TellingEvent.user_id == user_id,
                   TellingEvent.status == "pending",
                   TellingEvent.importance == event.importance)
            .values(status="acknowledged", acknowledged_at=moment,
                    ack_via=via[:32], updated_at=moment)
            .execution_options(synchronize_session=False))
        await db.flush()
        if result.rowcount:
            event.status = "acknowledged"
            event.acknowledged_at = moment
            event.ack_via = via[:32]
            event.updated_at = moment
        else:
            try:
                await db.refresh(event)
            except Exception:  # noqa: BLE001 — row pruned mid-ack
                return None
    return event


def _set_committed(event: Any, **values: Any) -> None:
    """Sync in-memory fields after a bulk conditional update
    WITHOUT marking the ORM object dirty (FIX27-B: plain attribute
    assignment made the next flush re-UPDATE every row the bulk
    statement had just written — 500 tellings cost 1,001 queries).
    Non-ORM stand-ins (tests) take plain assignment."""
    try:
        from sqlalchemy.orm import attributes

        for key, value in values.items():
            attributes.set_committed_value(event, key, value)
    except Exception:  # noqa: BLE001 — stand-in object, not ORM
        for key, value in values.items():
            setattr(event, key, value)


async def acknowledge_all(
    db: Any, *, user_id: str, via: str = "digest",
    now: datetime | None = None, importance: str | None = None,
) -> int:
    # FIX4-JARVIS: ack-all dismisses what he can see. Tellings held
    # by quiet hours were acknowledged unseen, so the morning digest
    # silently lost them.
    prefs, _blob = await load_prefs(db, user_id)
    moment = _naive_utc(now)
    # FIX13-CHAT: telling/source switched off hides tellings in
    # the digest, but ack-all still dismissed them unseen.
    if not prefs["enabled"]:
        return 0
    # FIX30-C: id/source/importance only — ack-all hauled every
    # pending telling's title/body (2,000 x 5 KB in the bench) to
    # decide eligibility from those three fields.
    rows = (await db.execute(select(
        TellingEvent.id, TellingEvent.source,
        TellingEvent.importance).where(
        TellingEvent.user_id == user_id,
        TellingEvent.status == "pending",
    ))).all()
    # FIX23-SPEED: deliverability depends only on urgent-or-not-quiet,
    # so the timezone window is computed once, not per row (the old
    # per-event quiet_window cost ~17 us x every pending row).
    quiet = in_quiet_hours(prefs, moment)
    eligible = [
        event for event in rows
        if (importance is None or event.importance == importance)
        and prefs["sources"].get(event.source, True)
        and not (quiet and event.importance != "urgent")]
    # FIX27-B: one conditional UPDATE per (importance, 200 ids)
    # instead of one per row (plus the flush re-writing each row).
    # FIX26-SEC guard preserved: the importance each row was read
    # at is in the WHERE, so a row upgraded since the read is not
    # dismissed unseen; RETURNING names the actual winners.
    by_importance: dict[str, list] = {}
    for event in eligible:
        by_importance.setdefault(event.importance, []).append(event)
    winners: set[str] = set()
    for level, events in by_importance.items():
        for start in range(0, len(events), 200):
            chunk = events[start:start + 200]
            result = await db.execute(
                update(TellingEvent)
                .where(TellingEvent.id.in_([e.id for e in chunk]),
                       TellingEvent.user_id == user_id,
                       TellingEvent.status == "pending",
                       TellingEvent.importance == level)
                .values(status="acknowledged", acknowledged_at=moment,
                        ack_via=via[:32], updated_at=moment)
                .returning(TellingEvent.id)
                .execution_options(synchronize_session=False))
            winners.update(result.scalars().all())
    await db.flush()
    return len(winners)


async def mark_spoken(db: Any, *, user_id: str, event_ids: list[str]) -> int:
    # FIX8-PERF: one IN lookup for the batch (was a db.get per id on
    # the voice path); duplicate ids still count once, owner scope
    # unchanged.
    # FIX20-BACKEND: the old silent [:50] cap left every spoken
    # telling past the fiftieth unmarked, so Sangam said the
    # same batch again on the next poll. Mark them all, in
    # bounded IN chunks.
    ids = list(dict.fromkeys(str(event_id) for event_id in event_ids))
    count = 0
    # FIX30-C: one conditional UPDATE per chunk (RETURNING counts
    # the newly spoken exactly, NULL spoken included as before) —
    # the old path hydrated every telling whole, body included,
    # then ORM-flushed one UPDATE per row.
    for start in range(0, len(ids), 200):
        result = await db.execute(
            update(TellingEvent)
            .where(TellingEvent.id.in_(ids[start:start + 200]),
                   TellingEvent.user_id == user_id,
                   or_(TellingEvent.spoken.is_(False),
                       TellingEvent.spoken.is_(None)))
            .values(spoken=True, updated_at=_naive_utc(None))
            .returning(TellingEvent.id)
            .execution_options(synchronize_session=False))
        count += len(result.scalars().all())
    await db.flush()
    return count


async def escalate_due(
    db: Any, *, user_id: str, prefs: dict, now: datetime | None = None,
) -> list[TellingEvent]:
    """Re-tell each unacknowledged needs-you/urgent event once after
    its wait, outside quiet hours. Returns the re-told events; the
    caller surfaces them again (strip + spoken rules apply as usual,
    with ``spoken`` reset so the re-tell can actually be heard)."""
    moment = _naive_utc(now)
    if in_quiet_hours(prefs, moment):
        return []
    # FIX30-C: light scan (id/importance/stamps) — every pending
    # needs-you/urgent body was hauled on each digest poll to find
    # the few due; full rows are fetched for winners only below.
    rows = (await db.execute(select(
        TellingEvent.id, TellingEvent.importance,
        TellingEvent.created_at, TellingEvent.deliver_after).where(
        TellingEvent.user_id == user_id,
        TellingEvent.status == "pending",
        TellingEvent.escalated_at.is_(None),
        TellingEvent.importance.in_(tuple(ESCALATE_AFTER)),
    ))).all()
    # The wait counts from when he could first see it: a telling held
    # by quiet hours must not escalate the moment quiet ends. A
    # deliver_after still in the future (quiet window since
    # shortened) counts from now, never from the stale stamp;
    # corrupt/None stamps degrade to the creation time.
    def _base(row: Any) -> datetime:
        created = row.created_at or moment
        deliver = row.deliver_after or created
        return max(created, min(deliver, moment))

    due = [row for row in rows
           if _base(row) + ESCALATE_AFTER[row.importance] <= moment]
    # FIX26-SEC: claim each escalation conditionally — two polls
    # racing (strip + phone) both read escalated_at NULL and both
    # re-told, breaking re-told-once. Only the winner returns it.
    # FIX27-B: the claim is one conditional UPDATE per (importance,
    # 200 ids) with RETURNING naming winners, not one per row plus
    # a flush re-writing each claimed row.
    by_importance: dict[str, list] = {}
    for row in due:
        by_importance.setdefault(row.importance, []).append(row)
    winner_ids: set[str] = set()
    for level, events in by_importance.items():
        for start in range(0, len(events), 200):
            chunk = events[start:start + 200]
            result = await db.execute(
                update(TellingEvent)
                .where(TellingEvent.id.in_([e.id for e in chunk]),
                       TellingEvent.user_id == user_id,
                       TellingEvent.status == "pending",
                       TellingEvent.escalated_at.is_(None),
                       TellingEvent.importance == level)
                .values(escalated_at=moment,
                        repeat_count=func.coalesce(
                            TellingEvent.repeat_count, 1) + 1,
                        spoken=False, updated_at=moment)
                .returning(TellingEvent.id)
                .execution_options(synchronize_session=False))
            winner_ids.update(result.scalars().all())
    if not winner_ids:
        return []
    # Full rows for the winners only, in due order, refreshed past
    # any stale identity-map copy (the claim UPDATE bypassed it).
    full = {}
    winner_list = [row.id for row in due if row.id in winner_ids]
    for start in range(0, len(winner_list), 200):
        for event in (await db.execute(
                select(TellingEvent).where(
                    TellingEvent.id.in_(winner_list[start:start + 200]))
                .execution_options(populate_existing=True))
        ).scalars().all():
            full[event.id] = event
    won = [full[row_id] for row_id in winner_list if row_id in full]
    if won:
        await db.flush()
    return won


async def _resolve_stale_approvals(db: Any, user_id: str, pending_ids: set[str],
                                   now: datetime) -> int:
    """An approval telling whose approval was decided (allowed or
    denied) anywhere — strip, chat, paired phone — is done: close it
    as resolved instead of nagging about a decision already made."""
    rows = (await db.execute(select(TellingEvent).where(
        TellingEvent.user_id == user_id,
        TellingEvent.source == "approval",
        TellingEvent.status == "pending",
    ))).scalars().all()
    closed = 0
    for row in rows:
        approval_id = row.dedupe_key.rsplit("approval:", 1)[-1]
        if approval_id not in pending_ids:
            row.status = "acknowledged"
            row.acknowledged_at = now
            row.ack_via = "resolved"
            row.updated_at = now
            closed += 1
    if closed:
        await db.flush()
    return closed


async def _resolve_stale_sources(db: Any, user_id: str, now: datetime) -> int:
    """FIX3-CHAT: reminder/calendar/notification tellings whose source
    moved on resolve instead of nagging (the approval precedent).
    A reminder done/deleted/rescheduled, a calendar event gone, moved
    out of the soon window or long started, and a notification read
    in the inbox are all done being told."""
    from .calendar_models import CalendarEvent
    from .life_models import LifeEntry
    from .models import Notification

    rows = (await db.execute(select(TellingEvent).where(
        TellingEvent.user_id == user_id,
        TellingEvent.status == "pending",
        TellingEvent.source.in_(("reminder", "calendar", "job",
                                 "automation")),
    ))).scalars().all()
    # FIX8-PERF: parse every key first, then one batched IN lookup
    # per source kind (chunked under SQLite's variable limit). This
    # runs on the phone poll path; it was one db.get per pending
    # telling (46 SQL for 30 reminders measured).
    parsed: list[tuple[Any, str, str, str]] = []
    for row in rows:
        key = row.dedupe_key
        if ":reminder:" in key:
            entry_id, _, due = key.rsplit(":reminder:", 1)[-1].partition(":")
            # FIX4-JARVIS: a hashed long dedupe key does not parse
            # back to an entry/date — never close a telling on a
            # parse that cannot be the real one.
            # FIX5-JARVIS: new keys carry the exact due instant
            # (same-day reschedule after ack re-tells); old
            # date-only keys still parse.
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due or ""):
                try:
                    datetime.fromisoformat(due)
                except (ValueError, TypeError):
                    continue
            parsed.append((row, "reminder", entry_id, due))
        elif ":calendar:" in key:
            event_id, _, starts = key.rsplit(":calendar:", 1)[-1].partition(":")
            try:
                datetime.fromisoformat(starts)
            except (ValueError, TypeError):
                continue
            parsed.append((row, "calendar", event_id, starts))
        elif ":notif:" in key:
            parsed.append((row, "notif",
                           key.rsplit(":notif:", 1)[-1], ""))

    async def _by_id(model, ids):
        found = {}
        unique = [i for i in dict.fromkeys(ids) if i]
        for start in range(0, len(unique), 500):
            chunk = unique[start:start + 500]
            for item in (await db.execute(select(model).where(
                    model.id.in_(chunk)))).scalars().all():
                found[item.id] = item
        return found

    entries = await _by_id(
        LifeEntry, [p[2] for p in parsed if p[1] == "reminder"])
    events = await _by_id(
        CalendarEvent, [p[2] for p in parsed if p[1] == "calendar"])
    notes: dict[str, Any] = {}
    dedups = [p[2] for p in parsed if p[1] == "notif"]
    for start in range(0, len(dedups), 500):
        chunk = dedups[start:start + 500]
        if not chunk:
            continue
        for note in (await db.execute(select(Notification).where(
                Notification.user_id == user_id,
                Notification.dedup_key.in_(chunk)))).scalars().all():
            notes.setdefault(note.dedup_key, note)

    closed = 0
    for row, kind, source_id, stamp in parsed:
        key = row.dedupe_key
        stale = False
        if kind == "reminder":
            due = stamp
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", due or ""):
                due_match = lambda e, d=due: e.due_at.date().isoformat() == d  # noqa: E731
            else:
                due_match = lambda e, d=due: e.due_at.isoformat() == d  # noqa: E731
            entry = entries.get(source_id) if source_id else None
            stale = (entry is None or entry.user_id != user_id or entry.done
                     or entry.due_at is None
                     or not due_match(entry)
                     or entry.due_at > now)
        elif kind == "calendar":
            starts = stamp
            event = events.get(source_id) if source_id else None
            occurrence = datetime.fromisoformat(starts)
            # FIX5-JARVIS: a recurring occurrence start never
            # equals the series start, so its telling resolved
            # itself stale at once.
            stale = (event is None or event.user_id != user_id
                     or event.starts_at is None
                     or (not event.recurrence_json
                         and event.starts_at.isoformat() != starts)
                     or occurrence <= now - timedelta(minutes=15))
        elif kind == "notif":
            note = notes.get(source_id)
            # FIX6-JARVIS: a deleted/pruned inbox row left its
            # needs-you telling pending forever. Source gone =
            # resolved — but only when the key really parses back
            # (a hashed 200-char key does not, FIX4 precedent).
            stale = (bool(note.read) if note is not None
                     else len(key) < 200)
        if stale:
            row.status = "acknowledged"
            row.acknowledged_at = now
            row.ack_via = "resolved"
            row.updated_at = now
            closed += 1
    if closed:
        await db.flush()
    return closed


async def prune_tellings(
    db: Any, *, user_id: str, now: datetime | None = None,
) -> int:
    """Bounded retention (FIX5-REL/FIX6-JARVIS). Returns rows pruned.

    Deletes, owner-scoped only: acknowledged tellings older than
    ACK_RETENTION (a corrupt row with no ack stamp ages by its
    update/create stamp), pending *info* tellings older than
    PENDING_INFO_RETENTION, acknowledged rows beyond
    ACK_MAX_PER_USER (oldest first), pending needs-you/urgent rows
    whose create AND update stamps are both older than
    PENDING_IMPORTANT_RETENTION (a live source refreshes the
    update stamp on every collect, so it is never pruned), and
    pending important rows beyond PENDING_IMPORTANT_MAX_PER_USER
    (oldest needs-you first, urgent last). Never commits — the
    caller owns the transaction (telling precedent)."""
    moment = _naive_utc(now)
    ack_age = func.coalesce(
        TellingEvent.acknowledged_at, TellingEvent.updated_at,
        TellingEvent.created_at)
    pruned = 0
    result = await db.execute(delete(TellingEvent).where(
        TellingEvent.user_id == user_id,
        TellingEvent.status == "acknowledged",
        ack_age < moment - ACK_RETENTION,
    ).execution_options(synchronize_session=False))
    pruned += result.rowcount or 0
    result = await db.execute(delete(TellingEvent).where(
        TellingEvent.user_id == user_id,
        TellingEvent.status == "pending",
        TellingEvent.importance == "info",
        func.coalesce(TellingEvent.created_at,
                      TellingEvent.updated_at)
        < moment - PENDING_INFO_RETENTION,
    ).execution_options(synchronize_session=False))
    pruned += result.rowcount or 0
    important_age = func.coalesce(
        TellingEvent.updated_at, TellingEvent.created_at)
    result = await db.execute(delete(TellingEvent).where(
        TellingEvent.user_id == user_id,
        TellingEvent.status == "pending",
        TellingEvent.importance.in_(("needs-you", "urgent")),
        func.coalesce(TellingEvent.created_at,
                      TellingEvent.updated_at)
        < moment - PENDING_IMPORTANT_RETENTION,
        important_age < moment - PENDING_IMPORTANT_RETENTION,
    ).execution_options(synchronize_session=False))
    pruned += result.rowcount or 0
    important_count = (await db.execute(select(func.count()).where(
        TellingEvent.user_id == user_id,
        TellingEvent.status == "pending",
        TellingEvent.importance.in_(("needs-you", "urgent")),
    ))).scalar() or 0
    excess_important = important_count - PENDING_IMPORTANT_MAX_PER_USER
    if excess_important > 0:
        # Oldest needs-you first; urgent rows go only when the cap
        # cannot be met from needs-you rows alone.
        oldest = (await db.execute(
            select(TellingEvent.id).where(
                TellingEvent.user_id == user_id,
                TellingEvent.status == "pending",
                TellingEvent.importance.in_(("needs-you", "urgent")),
            ).order_by(
                # needs-you (rank 1) before urgent (rank 2)
                case((TellingEvent.importance == "urgent", 1),
                          else_=0),
                important_age).limit(excess_important))).scalars().all()
        if oldest:
            result = await db.execute(delete(TellingEvent).where(
                TellingEvent.id.in_(oldest),
            ).execution_options(synchronize_session=False))
            pruned += result.rowcount or 0
    ack_count = (await db.execute(select(func.count()).where(
        TellingEvent.user_id == user_id,
        TellingEvent.status == "acknowledged",
    ))).scalar() or 0
    excess = ack_count - ACK_MAX_PER_USER
    if excess > 0:
        oldest = (await db.execute(
            select(TellingEvent.id).where(
                TellingEvent.user_id == user_id,
                TellingEvent.status == "acknowledged",
            ).order_by(ack_age).limit(excess))).scalars().all()
        if oldest:
            result = await db.execute(delete(TellingEvent).where(
                TellingEvent.id.in_(oldest),
            ).execution_options(synchronize_session=False))
            pruned += result.rowcount or 0
    if pruned:
        await db.flush()
    return pruned


async def collect_sources(
    db: Any, *, user_id: str, now: datetime | None = None,
    prefs: dict | None = None,
) -> dict[str, int]:
    """Deterministic scan of the live sources into the queue.

    Idempotent (dedupe keys), no model, owner-scoped. Returns counts
    of newly created tellings per source plus ``resolved``. Never
    commits — the caller owns the transaction.
    """
    moment = _naive_utc(now)
    if prefs is None:
        prefs, _blob = await load_prefs(db, user_id)
    counts = {source: 0 for source in SOURCES}
    counts["resolved"] = 0
    # FIX5-REL: retention runs on every collect (next open / digest
    # / briefing), even when telling is switched off — switching it
    # off must not freeze unbounded growth in place.
    counts["pruned"] = await prune_tellings(
        db, user_id=user_id, now=moment)
    if not prefs["enabled"]:
        return counts

    async def _tell(source: str, importance: str, title: str, body: str,
                    dedupe_key: str, surface: str) -> bool:
        """True when this telling is live (created or still pending);
        False when suppressed or already acknowledged. Paging below
        uses it so acknowledged rows cannot starve newer sources."""
        event, created, _reason = await tell(
            db, user_id=user_id, source=source, importance=importance,
            title=title, body=body, dedupe_key=dedupe_key,
            surface=surface, now=moment, prefs=prefs)
        if created:
            counts[source] += 1
        return event is not None and event.status == "pending"

    async def _page(query, *, batch: int, target: int, handle) -> None:
        # FIX4-JARVIS: page past acknowledged/suppressed rows (bounded
        # scan). A fixed first-N window starved every source past N
        # already-acknowledged rows forever: 50 acked old reminders
        # hid the 51st, newly due one.
        live = scanned = offset = 0
        while live < target and scanned < 500:
            rows = (await db.execute(
                query.offset(offset).limit(batch))).scalars().all()
            if not rows:
                break
            offset += len(rows)
            scanned += len(rows)
            for row in rows:
                if await handle(row):
                    live += 1
                    if live >= target:
                        break
            if len(rows) < batch:
                break

    # Approvals waiting (the in-memory tray; decided ones resolve).
    from .agent_runtime.approval import CHANNEL

    pending = CHANNEL.pending(owner_id=user_id, filter_owner=True)
    counts["resolved"] += await _resolve_stale_approvals(
        db, user_id, {item.id for item in pending}, moment)
    counts["resolved"] += await _resolve_stale_sources(db, user_id, moment)
    for item in pending:
        await _tell(
            "approval", "needs-you",
            f"Approval waiting: {item.tool}",
            "Sangam is waiting for your Allow or Deny before it "
            f"continues. {item.args_preview}".strip(),
            f"approval:{item.id}", "approvals")

    # Recorded notifications not yet told (pre-batch rows, or a hook
    # that was suppressed then and enabled now). Read inbox rows are
    # already seen; acknowledged tellings dedupe away.
    from .models import Notification

    async def _note(note) -> bool:
        mapping = NOTIFICATION_TELLING.get(note.kind)
        if mapping is None:
            return False
        source, importance, surface = mapping
        return await _tell(source, importance, note.title,
                           note.body or "",
                           f"notif:{note.dedup_key}", surface)

    # FIX3-CHAT: newest first — oldest-first starved every notification
    # past the first 100 unread forever (they were never reached).
    await _page(
        select(Notification).where(
            Notification.user_id == user_id,
            Notification.read.is_(False),
            Notification.created_at >= moment - BACKFILL_WINDOW,
        ).order_by(Notification.created_at.desc()),
        batch=100, target=100, handle=_note)

    # Reminders due (and other dated life entries as deadlines).
    from .life_models import LifeEntry

    async def _reminder(entry) -> bool:
        overdue = moment - entry.due_at
        importance = "urgent" if overdue >= timedelta(days=1) else "needs-you"
        return await _tell(
            "reminder", importance,
            f"Reminder due: {entry.title or 'Reminder'}",
            entry.note or "This reminder is due.",
            f"reminder:{entry.id}:{entry.due_at.isoformat()}", "life")

    await _page(
        select(LifeEntry).where(
            LifeEntry.user_id == user_id,
            LifeEntry.done.is_(False),
            LifeEntry.due_at.is_not(None),
            LifeEntry.due_at <= moment,
        ).order_by(LifeEntry.due_at),
        batch=50, target=50, handle=_reminder)

    # Calendar starting soon. FIX5-JARVIS: base starts_at only —
    # a recurring series whose first occurrence was long past
    # never told for today's occurrence. Expand occurrences.
    from .calendar_events import list_occurrences

    zone = _zone(prefs.get("timezone"))
    occurrences = await list_occurrences(
        db, user_id,
        (moment - timedelta(minutes=15)).replace(tzinfo=UTC),
        (moment + CALENDAR_SOON).replace(tzinfo=UTC))
    told = 0
    for occ in occurrences:
        if told >= 20:
            break
        starts = datetime.fromisoformat(
            occ["occurrence_start"].replace("Z", "+00:00")) \
            .replace(tzinfo=None)
        if starts <= moment - timedelta(minutes=15):
            continue
        starts_local = starts.replace(tzinfo=UTC).astimezone(zone)
        minutes = max(0, int((starts - moment).total_seconds() // 60))
        when = "now" if minutes == 0 else f"in {minutes} minutes"
        live = await _tell(
            "calendar", "needs-you",
            f"Starting {when}: {occ['title']}",
            f"{starts_local.strftime('%H:%M')}"
            + (f" · {occ['location']}" if occ.get("location") else ""),
            f"calendar:{occ['event_id']}:{starts.isoformat()}",
            "calendar")
        if live:
            told += 1

    # Budget warnings: soft cap crossed, 80% of hard, hard reached.
    try:
        from .budgets import load_policy, spend_status

        policy = await load_policy(db, user_id)
        spend = await spend_status(db, user_id, now=moment.replace(tzinfo=UTC))
        live_budget_keys = set()
        for window in ("daily", "monthly"):
            # FIX4-JARVIS: the monthly warning dedupes per MONTH, not
            # per day — acking it re-told him every morning all month.
            period = (moment.date().isoformat() if window == "daily"
                      else moment.strftime("%Y-%m"))
            key = f"budget:{window}:{period}"
            try:
                spent = float((spend.get(window) or {}).get("spent_usd") or 0)
                soft, hard = policy.get(f"{window}_soft_usd"), policy.get(f"{window}_hard_usd")
                soft = float(soft) if soft is not None else None
                hard = float(hard) if hard is not None else None
            except (TypeError, ValueError):
                continue  # corrupt cap/spend: no invented warning
            level = None
            if hard is not None and spent >= hard:
                level = ("urgent", f"{window} budget cap reached",
                         f"You have spent ${spent:.2f} of your ${hard:.2f} "
                         f"{window} cap. Paid calls will be refused or ask first.")
            elif hard is not None and spent >= 0.8 * hard:
                level = ("needs-you", f"{window} budget nearly used",
                         f"You have spent ${spent:.2f} of your ${hard:.2f} "
                         f"{window} cap.")
            elif soft is not None and spent >= soft:
                level = ("needs-you", f"{window} budget warning",
                         f"You have spent ${spent:.2f}, past your ${soft:.2f} "
                         f"{window} soft cap.")
            if level is not None:
                live_budget_keys.add(_dedupe_key(user_id, key))
                importance, title, body = level
                await _tell(
                    "budget", importance, title.capitalize(), body,
                    key, "settings")
        # FIX4-JARVIS: a budget telling from a finished period (or a
        # level that no longer applies) resolves instead of nagging
        # forever beside its successor.
        stale_budget = (await db.execute(select(TellingEvent).where(
            TellingEvent.user_id == user_id,
            TellingEvent.source == "budget",
            TellingEvent.status == "pending"))).scalars().all()
        for row in stale_budget:
            if row.dedupe_key not in live_budget_keys:
                row.status = "acknowledged"
                row.acknowledged_at = moment
                row.ack_via = "resolved"
                row.updated_at = moment
                counts["resolved"] += 1
        await db.flush()
    except Exception:  # noqa: BLE001 — a budget read must not break telling
        logger.warning("telling budget scan failed", exc_info=True)

    await escalate_due(db, user_id=user_id, prefs=prefs, now=moment)
    return counts


# FIX23-SPEED: the 60 s strip poll re-scrubbed every pending
# title/body through ~160 secret regexes (~0.2-1.3 ms per text;
# 5,000 deliverable tellings measured ~12.7 s per digest). Stored
# words are already scrubbed at write time (FIX9-JARVIS); the read
# scrub stays as the legacy-row defence, but its result is a pure
# function of the text, so cache it keyed by the text hash (the
# original words are never retained) in a bounded LRU. A changed
# telling is a different hash and is scrubbed fresh.
_SCRUB_CACHE_MAX = 2048
_scrub_cache: OrderedDict[bytes, str] = OrderedDict()
_scrub_cache_lock = threading.Lock()


def _scrub_cached(text: str) -> str:
    if not text or len(text) > 4096:
        from .agent_runtime.approval import _scrub_preview_text

        return _scrub_preview_text(text or "")
    key = hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest()
    with _scrub_cache_lock:
        hit = _scrub_cache.get(key)
        if hit is not None:
            _scrub_cache.move_to_end(key)
            return hit
    from .agent_runtime.approval import _scrub_preview_text

    scrubbed = _scrub_preview_text(text)
    with _scrub_cache_lock:
        _scrub_cache[key] = scrubbed
        _scrub_cache.move_to_end(key)
        while len(_scrub_cache) > _SCRUB_CACHE_MAX:
            _scrub_cache.popitem(last=False)
    return scrubbed


def event_out(event: TellingEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "source": event.source,
        "importance": event.importance,
        "title": _scrub_cached(event.title or ""),
        "body": _scrub_cached(event.body or ""),
        "surface": event.surface,
        "status": event.status,
        "repeat_count": event.repeat_count,
        "escalated": event.escalated_at is not None,
        "spoken": bool(event.spoken),
        "deliver_after": event.deliver_after.isoformat() if event.deliver_after else None,
        "created_at": event.created_at.isoformat() if event.created_at else None,
        "acknowledged_at": (event.acknowledged_at.isoformat()
                            if event.acknowledged_at else None),
        "ack_via": event.ack_via,
    }


async def pending_events(db: Any, user_id: str) -> list[TellingEvent]:
    rows = (await db.execute(select(TellingEvent).where(
        TellingEvent.user_id == user_id,
        TellingEvent.status == "pending",
    ).order_by(TellingEvent.created_at))).scalars().all()
    return sorted(rows, key=lambda e: (
        -_RANK.get(e.importance, 0), e.created_at or datetime.min))


def _plain_lines(events: list[TellingEvent]) -> list[str]:
    return [f"- {_scrub_cached(event.title or '')}"
            + (f" — {_scrub_cached(event.body)}"
               if event.body else "")
            for event in events]


async def _digest_pending(
    db: Any, user_id: str, prefs: dict, moment: datetime,
) -> tuple[list[TellingEvent], int, bool]:
    """(deliverable rows, held count, quiet) for the digest poll.

    FIX23-SPEED: the old digest hydrated every pending row whole,
    filtered sources in Python, and ran the timezone quiet-window
    twice per row — then discarded the held rows except for their
    count. Deliverability is urgent-or-not-quiet, so: telling off
    reads no rows at all (FIX3-CHAT silence preserved), source-off
    filtering rides the query, and in quiet hours only urgent rows
    hydrate while the held remainder is one SQL count. Payload
    fields and ordering are unchanged.
    """
    quiet = in_quiet_hours(prefs, moment)
    if not prefs["enabled"]:
        return [], 0, quiet
    conditions = [
        TellingEvent.user_id == user_id,
        TellingEvent.status == "pending",
    ]
    disabled = [source for source, on in prefs["sources"].items()
                if not on]
    if disabled:
        conditions.append(or_(
            TellingEvent.source.is_(None),
            TellingEvent.source.notin_(disabled)))
    held_count = 0
    if quiet:
        held_count = (await db.execute(
            select(func.count()).select_from(TellingEvent).where(
                *conditions,
                or_(TellingEvent.importance.is_(None),
                    TellingEvent.importance != "urgent")))).scalar() or 0
        conditions.append(TellingEvent.importance == "urgent")
    rows = (await db.execute(select(TellingEvent).where(
        *conditions).order_by(TellingEvent.created_at))).scalars().all()
    deliverable = sorted(rows, key=lambda e: (
        -_RANK.get(e.importance, 0), e.created_at or datetime.min))
    return deliverable, held_count, quiet


async def digest_fingerprint(
    db: Any, user_id: str, prefs: dict, blob: dict,
    moment: datetime | None = None,
) -> tuple[str, bool]:
    """(ETag, speakable) for the digest poll, from light columns.

    FIX23-SPEED: the 60 s poll built the whole payload (hydration
    + scrub + serialise, seconds at a few thousand pending) only
    to hash it for a 304. Title/body words change only through
    ``tell()``, which bumps repeat_count + updated_at, so id +
    every mutable/payload field + word lengths decide the payload
    (the FIX21 background-turn fingerprint precedent). One SQL
    aggregate concatenates the light fields in id order, so no
    row hydrates in Python. Speakable is reported separately: a
    pending speak sentence must never be 304'd away.
    """
    moment = _naive_utc(moment)
    quiet = in_quiet_hours(prefs, moment)
    material_rows = ""
    speakable = False
    if prefs["enabled"]:
        disabled = [source for source, on in prefs["sources"].items()
                    if not on]
        params: dict[str, Any] = {
            "user_id": user_id,
            "speak_urgent": 1 if prefs["speak_urgent"] else 0,
            "voice": 1 if blob.get("voiceAutoSpeak") and not quiet else 0,
        }
        source_clause = ""
        if disabled:
            names = []
            for index, source in enumerate(disabled):
                key = f"disabled_{index}"
                params[key] = source
                names.append(f":{key}")
            source_clause = (
                " AND (source IS NULL OR source NOT IN ("
                + ", ".join(names) + "))")
        row = (await db.execute(text(
            "SELECT group_concat(x, char(10)), coalesce(sum(sp), 0)"
            " FROM (SELECT"
            " id || char(31) || coalesce(source, '')"
            " || char(31) || coalesce(importance, '')"
            " || char(31) || coalesce(length(title), 0)"
            " || char(31) || coalesce(length(body), 0)"
            " || char(31) || coalesce(surface, '')"
            " || char(31) || coalesce(repeat_count, 0)"
            " || char(31) || coalesce(escalated_at, '')"
            " || char(31) || coalesce(spoken, 0)"
            " || char(31) || coalesce(deliver_after, '')"
            " || char(31) || coalesce(created_at, '')"
            " || char(31) || coalesce(acknowledged_at, '')"
            " || char(31) || coalesce(ack_via, '')"
            " || char(31) || coalesce(shown_count, 0)"
            " || char(31) || coalesce(updated_at, '') AS x,"
            " CASE WHEN coalesce(spoken, 0) = 0 AND ("
            " (importance = 'urgent' AND :speak_urgent = 1)"
            " OR (importance IN ('needs-you', 'urgent')"
            " AND :voice = 1)) THEN 1 ELSE 0 END AS sp"
            " FROM telling_events"
            " WHERE user_id = :user_id AND status = 'pending'"
            + source_clause
            + " ORDER BY id)"), params)).first()
        if row is not None:
            material_rows = row[0] or ""
            speakable = bool(row[1])
    head = json.dumps(
        [prefs, bool(blob.get("voiceAutoSpeak")), quiet],
        ensure_ascii=False, separators=(",", ":"), default=str,
        sort_keys=True)
    digest_hash = hashlib.sha256(head.encode())
    digest_hash.update(material_rows.encode())
    return '"' + digest_hash.hexdigest()[:32] + '"', speakable

async def digest(
    db: Any, *, user_id: str, now: datetime | None = None,
    prefs: dict | None = None, blob: dict | None = None,
) -> dict[str, Any]:
    """The calm in-app payload: what to show now, what is held by
    quiet hours, and the one sentence to speak (if any).

    Showing is recorded (``shown_count``) so the next-open digest can
    honestly say "while you were away" for never-shown items.
    """
    moment = _naive_utc(now)
    if prefs is None or blob is None:
        loaded_prefs, loaded_blob = await load_prefs(db, user_id)
        prefs = prefs or loaded_prefs
        blob = blob if blob is not None else loaded_blob
    # FIX3-CHAT: switching telling (or a source) off silences what is
    # already queued too — before, a pending urgent telling was still
    # shown and spoken after he turned it off. _digest_pending keeps
    # that silence without hydrating the queue to discard it.
    deliverable, held_count, quiet = await _digest_pending(
        db, user_id, prefs, moment)
    needs = [e for e in deliverable if e.importance in ("needs-you", "urgent")]
    info = [e for e in deliverable if e.importance == "info"]
    fresh = [e for e in deliverable if not e.shown_count]
    # P48-PERF: only never-shown events are written. shown_count is
    # read nowhere except as this fresh/seen boolean (event_out does
    # not carry it), yet every 60 s strip poll rewrote every
    # deliverable row and committed — a write transaction a minute,
    # forever, on the weak laptop/phone path. Marking 0 -> 1 keeps
    # fresh_count and every payload field identical; the stored
    # count now caps at 1 instead of counting polls.
    # FIX23-SPEED: one bulk UPDATE per 500 fresh rows instead of an
    # ORM dirty-flush UPDATE per row; committed values are set on
    # the in-session objects without re-dirtying them.
    if fresh:
        from sqlalchemy.orm.attributes import set_committed_value

        fresh_ids = [e.id for e in fresh]
        for start in range(0, len(fresh_ids), 500):
            await db.execute(
                update(TellingEvent).where(
                    TellingEvent.id.in_(fresh_ids[start:start + 500]),
                    or_(TellingEvent.shown_count.is_(None),
                        TellingEvent.shown_count == 0))
                .values(shown_count=1)
                .execution_options(synchronize_session=False))
        for event in fresh:
            set_committed_value(event, "shown_count", 1)

    # Spoken rules: voice session active (voiceAutoSpeak) hears
    # needs-you/urgent outside quiet hours; urgent is also spoken
    # when he enabled speak_urgent, even in quiet hours. Each event
    # is spoken once (escalation resets the flag for the one re-tell).
    voice_session = bool(blob.get("voiceAutoSpeak"))
    speakable = []
    for event in needs:
        if event.spoken:
            continue
        if event.importance == "urgent" and prefs["speak_urgent"]:
            speakable.append(event)
        elif voice_session and not quiet:
            speakable.append(event)
    speak_text = ""
    if speakable:
        titles = "; ".join(_scrub_cached(event.title or "")
                           for event in speakable[:3])
        more = len(speakable) - 3
        speak_text = titles + (f"; and {more} more waiting for you." if more > 0 else ".")

    return {
        "enabled": prefs["enabled"],
        "quiet_now": quiet,
        "needs_you": [event_out(e) for e in needs],
        "info": [event_out(e) for e in info],
        "held_count": held_count,
        "fresh_count": len(fresh),
        "counts": {
            "urgent": sum(1 for e in needs if e.importance == "urgent"),
            "needs_you": sum(1 for e in needs if e.importance == "needs-you"),
            "info": len(info),
            "held": held_count,
        },
        "speak": {"text": speak_text,
                  "event_ids": [e.id for e in speakable]},
        "settings": prefs,
    }


async def what_needs_me(
    db: Any, *, user_id: str, now: datetime | None = None,
) -> dict[str, Any]:
    """The ``what_needs_me()`` digest: approvals + failures +
    reminders + deadlines in plain words, from the same queue.
    Deterministic, no model. Collects fresh sources first."""
    moment = _naive_utc(now)
    prefs, blob = await load_prefs(db, user_id)
    await collect_sources(db, user_id=user_id, now=moment, prefs=prefs)
    pending = await pending_events(db, user_id)
    if not prefs["enabled"]:
        pending = []
    else:
        pending = [e for e in pending if prefs["sources"].get(e.source, True)]
    quiet = in_quiet_hours(prefs, moment)
    deliverable = [e for e in pending
                   if not quiet or e.importance == "urgent"]
    held = [e for e in pending
            if quiet and e.importance != "urgent"]
    sections: dict[str, list[TellingEvent]] = {
        "approvals": [e for e in deliverable if e.source == "approval"],
        "failures": [e for e in deliverable
                     if e.importance in ("needs-you", "urgent")
                     and e.source in ("job", "automation", "budget")],
        "reminders": [e for e in deliverable if e.source == "reminder"],
        "deadlines": [e for e in deliverable if e.source == "calendar"],
        # FIX13-CHAT: an info reminder/calendar/approval listed
        # in its own section AND Updates, double-counted.
        "updates": [e for e in deliverable if e.importance == "info"
                    and e.source not in ("approval", "reminder",
                                         "calendar")],
    }
    labels = {
        "approvals": "Waiting for your approval",
        "failures": "Needs your attention",
        "reminders": "Reminders due",
        "deadlines": "Coming up soon",
        "updates": "Finished while you were away",
    }
    lines: list[str] = []
    for key in ("approvals", "failures", "reminders", "deadlines", "updates"):
        if sections[key]:
            lines.append(f"{labels[key]}:")
            lines += _plain_lines(sections[key][:10])
    if held:
        lines.append(
            f"{len(held)} more thing(s) are held until quiet hours end.")
    if not lines:
        lines = ["Nothing needs you right now. All clear."]
    return {
        "ok": True,
        "summary": "\n".join(lines),
        "counts": {key: len(value) for key, value in sections.items()},
        "held_count": len(held),
        "quiet_now": quiet,
        "items": [event_out(e) for e in deliverable],
    }


async def briefing_lines(
    db: Any, *, user_id: str, now: datetime | None = None,
) -> tuple[list[str], int]:
    """Telling section for the daily briefing, fed from the same
    queue (REQ-C §8). Collects first; returns (lines, count)."""
    moment = _naive_utc(now)
    prefs, _blob = await load_prefs(db, user_id)
    await collect_sources(db, user_id=user_id, now=moment, prefs=prefs)
    pending = await pending_events(db, user_id)
    if not prefs["enabled"]:
        pending = []
    else:
        pending = [e for e in pending if prefs["sources"].get(e.source, True)]
    quiet = in_quiet_hours(prefs, moment)
    deliverable = [e for e in pending
                   if not quiet or e.importance == "urgent"]
    if not deliverable:
        return ["What needs you:", "- Nothing needs you right now.", ""], 0
    lines = ["What needs you:"] + _plain_lines(deliverable[:10])
    if len(deliverable) > 10:
        lines.append(f"- …and {len(deliverable) - 10} more in notifications.")
    lines.append("")
    return lines, len(deliverable)
