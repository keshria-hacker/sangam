"""night.py — P48-NIGHT: overnight queue + morning report (REQ-I).

The SleepyToken pattern adapted inside Sangam's rules, never its
no-questions autonomy: he pins tasks for tonight, each agent task
carries an explicit budget cap he approved, Sangam runs them while
he sleeps, and in the morning Sangam *tells* him what happened
(REQ-I-16, on the P47 telling queue). Honest boundaries:

* **Pinned tasks only.** Nothing mines his notes or picks its own
  work in this slice (REQ-I-04→08 stay later). Queueing is the
  approval: from the API he queues it himself; from chat the
  ``queue_for_night`` tool is ask-tier and chat-approval-gated.
* **Caps before spend, never silent.** Per-item cap (required for
  agent items), per-item and per-night ceilings in prefs, checked
  at queue time and again at run time. Execution goes through the
  existing automation executor, so the per-run worst-case budget
  gate, the global budget reservation, run history, notifications
  and the agent approval tiers all apply unchanged — a sensitive
  step at 3 a.m. still waits for his Allow and lands in the report
  as needs-you, it is never auto-approved. Nothing here activates,
  publishes, sends or pushes anything.
* **No other vendor's quota.** Sangam runs its own agents/models
  (local or his API routes) inside those caps. It does not drive
  consumer subscriptions or claim free quota (REQ-I-03).
* **Exactly once.** A conditional UPDATE claims a queued item;
  only the winner runs it. A run whose process died is marked
  interrupted and reported, never silently re-run (re-running
  could spend twice).
* **Quiet hours govern telling.** Default start is tonight's
  quiet-hours start (telling prefs); the morning report telling is
  held until quiet ends by the telling engine itself. An explicit
  start time he set is honoured as given.
* The runner rides the existing opt-in scheduler
  (``SANGAM_RUN_TRIGGERS=1``); without it, queued items wait and
  ``POST /night/run-due`` (or the report read) says so plainly.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import math
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from .night_models import NightItem, NightReport

logger = logging.getLogger(__name__)

KINDS = ("agent", "briefing", "backup", "chat")
DETERMINISTIC_KINDS = ("briefing", "backup", "chat")
STATUSES = ("queued", "running", "done", "failed", "needs_you",
            "cancelled", "interrupted")
TERMINAL = ("done", "failed", "needs_you", "cancelled", "interrupted")
# A running item older than this belongs to a dead process.
STALE_RUNNING = timedelta(hours=2)
# FIX3-CHAT: items executing in THIS process — stale recovery must
# never interrupt a legitimately long run that is still alive here.
_ACTIVE_RUNS: set[str] = set()
# FIX3-CHAT: cap check + claim serialised per (user, night) so two
# concurrent runners cannot both pass the item/budget caps.
_CAP_LOCKS: dict[tuple[str, str], asyncio.Lock] = {}


def _release_cap_lock(key: tuple[str, str], lock: asyncio.Lock) -> None:
    """Release a cap lock and forget it when nobody waits on it
    (FIX5-REL: the dict otherwise grew one entry per user-night
    forever). A waiter registers before parking, and the fetch +
    acquire in _run_one has no await between them, so an unlocked
    lock with no waiters has no other holder-to-be."""
    lock.release()
    if (not lock.locked() and not getattr(lock, "_waiters", None)
            and _CAP_LOCKS.get(key) is lock):
        _CAP_LOCKS.pop(key, None)


async def _reserve_user_write_lock(db: Any, user_id: str) -> None:
    """Atomic cap reserve across sessions/processes (FIX5-REL).

    The per-process cap lock cannot serialise two Sangam processes
    (or two sessions whose counts cannot see each other's
    uncommitted rows) sharing one database: both read "under cap"
    and both inserted/claimed. A no-op UPDATE of the owner's row
    takes SQLite's write lock for this transaction (the
    record_turn_failure precedent), so a competing reserve waits
    (bounded busy timeout) and then counts the winner's committed
    row. The caller must commit/rollback promptly — queue callers
    commit immediately, the run path commits at claim/needs-you.
    A missing user row reserves nothing; owner-scoped checks still
    refuse downstream."""
    from .models import User  # noqa: PLC0415 — lazy: import cycle

    await db.execute(
        update(User).where(User.id == user_id)
        .values(username=User.username)
        .execution_options(synchronize_session=False))

DEFAULT_PREFS: dict[str, Any] = {
    "enabled": True,
    "max_items_per_night": 6,
    "max_budget_usd_per_item": 1.0,
    "max_budget_usd_per_night": 2.0,
}

_NIGHT_TASK_NOTE = (
    "\n\n[Night task: the user queued this for overnight with an "
    "explicit budget cap and is asleep. Do the work inside Sangam. "
    "Do not delete, publish, send, spend beyond the cap, or turn "
    "anything on; if a step needs the user's approval, stop and say "
    "plainly what needs them in the morning.]"
)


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


def scheduler_enabled() -> bool:
    """Env-only check kept for sync callers; user-facing truth is
    ``scheduler_enabled_async`` (env OR the owner's UI switch)."""
    from .scheduled_runs import env_enabled

    return env_enabled()


async def scheduler_enabled_async(db: Any) -> bool:
    from .scheduled_runs import enabled

    return await enabled(db)


# ---------------------------------------------------------------------------
# Prefs (settings blob's backend-owned "night" key, telling precedent)
# ---------------------------------------------------------------------------

def validate_prefs(payload: Any) -> dict[str, Any]:
    """Normalise night prefs or raise ValueError, plainly. Unknown
    keys are refused, never stored; caps fail closed."""
    if not isinstance(payload, dict):
        raise ValueError("Night settings must be an object.")  # noqa: TRY004 — ValueError is the 422 contract
    unknown = set(payload) - set(DEFAULT_PREFS)
    if unknown:
        # FIX11-CHAT: non-string keys crashed sorted() with
        # TypeError, escaping _prefs_from_blob's fail-closed salvage
        # (telling FIX10 parity).
        raise ValueError("One of those night settings is not recognised. "
                         "Nothing was changed.")
    prefs = dict(DEFAULT_PREFS)
    if "enabled" in payload:
        if not isinstance(payload["enabled"], bool):
            raise ValueError("Night work on/off must be on or off.")
        prefs["enabled"] = payload["enabled"]
    if "max_items_per_night" in payload:
        value = payload["max_items_per_night"]
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 1 <= value <= 24:
            raise ValueError("Most tasks in one night must be a whole number from 1 to 24.")
        prefs["max_items_per_night"] = value
    for key, label in (("max_budget_usd_per_item", "Most one task may spend"),
                       ("max_budget_usd_per_night", "Most one night may spend")):
        if key in payload:
            value = payload[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(float(value)) \
                    or not 0 <= float(value) <= 10_000:
                raise ValueError(f"{label} must be an amount from $0 to $10,000.")
            prefs[key] = float(value)
    if prefs["max_budget_usd_per_item"] > prefs["max_budget_usd_per_night"] \
            and prefs["max_budget_usd_per_night"] > 0:
        raise ValueError(
            "The per-item budget cap cannot be above the per-night cap.")
    return prefs


def _prefs_from_blob(blob: dict) -> dict[str, Any]:
    stored = blob.get("night") if isinstance(blob, dict) else None
    if not isinstance(stored, dict):
        return validate_prefs({})
    try:
        return validate_prefs(stored)
    except ValueError:
        # FIX4-JARVIS: damaged stored caps fail CLOSED. Calm defaults
        # silently widened a lowered cap (0.10 -> 1.00/2.00) and
        # re-enabled night work he may have switched off.
        return {"enabled": False, "max_items_per_night": 1,
                "max_budget_usd_per_item": 0.0,
                "max_budget_usd_per_night": 0.0}


async def load_prefs(db: Any, user_id: str) -> tuple[dict[str, Any], dict]:
    from .models import UserPreference  # noqa: PLC0415 — lazy: avoids import cycle / startup cost
    from .settings_blob import parse_settings_blob  # noqa: PLC0415 — lazy: avoids import cycle / startup cost

    pref = await db.get(UserPreference, user_id)
    blob = parse_settings_blob(pref.settings_json if pref else None)
    return _prefs_from_blob(blob), blob


async def _load_prefs_fresh(db: Any, user_id: str) -> dict[str, Any]:
    """Prefs read past the session identity map (FIX5-REL): after
    waiting on the cap reserve, a cap lowered by another session
    must apply — db.get would return the cached row."""
    from .models import UserPreference  # noqa: PLC0415
    from .settings_blob import parse_settings_blob  # noqa: PLC0415

    raw = (await db.execute(select(UserPreference.settings_json).where(
        UserPreference.user_id == user_id))).scalar()
    return _prefs_from_blob(parse_settings_blob(raw))


async def save_prefs(db: Any, user_id: str, payload: Any) -> dict[str, Any]:
    from .models import UserPreference  # noqa: PLC0415 — lazy: avoids import cycle / startup cost
    from .settings_blob import (  # noqa: PLC0415 — lazy: avoids import cycle / startup cost
        SettingsBlobCorrupt,
        parse_settings_blob,
        settings_write_lock,
    )

    if not isinstance(payload, dict):
        raise ValueError("Night settings must be an object.")
    async with settings_write_lock(user_id):
        pref = await db.get(UserPreference, user_id)
        if pref is None:
            pref = UserPreference(user_id=user_id)
            db.add(pref)
        try:
            blob = parse_settings_blob(pref.settings_json, for_write=True)
        except SettingsBlobCorrupt as exc:
            raise ValueError(str(exc)) from None
        # FIX4-JARVIS: partial save merges onto current caps; before,
        # PUT {"enabled": false} reset lowered budget caps to the
        # wider defaults.
        stored = blob.get("night")
        current = _prefs_from_blob(blob) if isinstance(stored, dict) \
            and stored else validate_prefs({})
        prefs = validate_prefs({**current, **payload})
        blob["night"] = prefs
        pref.settings_json = json.dumps(blob)
        await db.commit()
    return prefs


# ---------------------------------------------------------------------------
# When is "tonight"?
# ---------------------------------------------------------------------------

def night_date_for(moment_utc: datetime, zone: ZoneInfo) -> str:
    """The evening date a moment belongs to: 23:00 → today, 02:00 →
    yesterday (the night that started yesterday evening)."""
    local = moment_utc.replace(tzinfo=UTC).astimezone(zone)
    return (local - timedelta(hours=12)).strftime("%Y-%m-%d")


def default_run_after(telling_prefs: dict, now: datetime) -> datetime:
    """Tonight's quiet-hours start (naive UTC); now if already in
    quiet hours; 23:00 local when quiet hours are switched off."""
    from .telling import (  # noqa: PLC0415 — lazy: avoids import cycle / startup cost
        in_quiet_hours,
        parse_quiet_time,
    )

    if in_quiet_hours(telling_prefs, now):
        return now
    zone = _zone(telling_prefs.get("timezone"))
    start_raw = telling_prefs.get("quiet_start") or "23:00"
    # FIX36-BACKEND: equal times spelled differently ("22:00 "
    # vs "22:00", "7:00" vs "07:00") skipped the legacy
    # equal-times rule (telling.quiet_window twin).
    def _hhmm(value: object) -> tuple[int, int] | None:
        # FIX37-BACKEND: single-digit minute twin (telling).
        # FIX38-BACKEND: one parser — "10pm"/"22.00"/"22"/
        # "2200" spellings read the same here as in telling.
        parsed = parse_quiet_time(value)
        return (parsed.hour, parsed.minute) if parsed else None

    if _hhmm(telling_prefs.get("quiet_start")) is not None \
            and _hhmm(telling_prefs.get("quiet_start")) \
            == _hhmm(telling_prefs.get("quiet_end")):
        start_raw = "23:00"  # legacy equal times = no quiet hours
    # FIX35-BACKEND: a corrupt quiet_start crashed here with
    # ValueError/AttributeError (telling.quiet_window twin);
    # fall back to the 23:00 default like quiet-off.
    if _hhmm(start_raw) is None:
        start_raw = "23:00"
    hour, minute = _hhmm(start_raw) or (23, 0)
    local = now.replace(tzinfo=UTC).astimezone(zone)
    start_local = local.replace(hour=hour, minute=minute, second=0,
                                microsecond=0)
    if start_local <= local:
        start_local += timedelta(days=1)
    return start_local.astimezone(UTC).replace(tzinfo=None)


def _parse_run_after(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return _naive_utc(raw)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("That start time could not be read. Pick a date and time.")
    try:
        parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("That start time could not be read. Pick a date and time.") from None
    return _naive_utc(parsed)


# ---------------------------------------------------------------------------
# Queue
# ---------------------------------------------------------------------------

def _bounded_limit(limit: Any, default: int, maximum: int) -> int:
    """FIX6-JARVIS: int(inf)/int(nan) crashed list/run-due."""
    try:
        value = int(limit or default)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(1, min(value, maximum))


def _scrub_detail(text: Any) -> str:
    # FIX9-JARVIS: failure detail is executor/provider error text
    # stored, reported in the morning and told aloud — scrub it
    # like every other telling surface.
    from .agent_runtime.approval import _scrub_preview_text

    return _scrub_preview_text(str(text or ""))[:2000]


def item_out(item: NightItem) -> dict[str, Any]:
    return {
        "id": item.id, "kind": item.kind, "title": item.title,
        "task": item.task, "model": item.model,
        "budget_usd_cap": item.budget_usd_cap, "status": item.status,
        "night_date": item.night_date,
        "run_after": item.run_after.isoformat() if item.run_after else None,
        "automation_id": item.automation_id,
        "detail": _scrub_detail(item.detail),
        "model_invoked": bool(item.model_invoked),
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "started_at": item.started_at.isoformat() if item.started_at else None,
        "finished_at": item.finished_at.isoformat() if item.finished_at else None,
    }


async def queue_item(  # noqa: PLR0912, PLR0913 — envelope validation branches
    db: Any, *, user_id: str, kind: str, title: str, task: str = "",
    model: str = "", budget_usd_cap: Any = None, run_after: Any = None,
    dedupe_key: str = "", now: datetime | None = None,
) -> tuple[NightItem, bool]:
    """Queue one night task. Returns (item, created).

    The approval envelope is enforced here, before anything is
    stored: agent items need an explicit positive cap inside the
    per-item/per-night ceilings; deterministic kinds carry no cap
    and make no model call. Never commits — the caller owns the
    transaction (telling precedent)."""
    from .telling import load_prefs as load_telling_prefs  # noqa: PLC0415 — lazy: avoids import cycle / startup cost

    moment = _naive_utc(now)
    if kind not in KINDS:
        raise ValueError(
            "That kind of night task is not recognised.")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("A night task needs a title.")
    if not isinstance(task, str):
        raise ValueError("Write what Sangam should do, in words.")  # noqa: TRY004 — ValueError is the 422 contract
    if kind in ("agent", "chat") and not task.strip():
        raise ValueError(
            "An agent night task needs task text saying what to do."
            if kind == "agent" else
            "A chat night task needs the message text to deliver.")
    if not isinstance(model, str):
        raise ValueError("That model choice could not be read. Pick a model again.")  # noqa: TRY004 — ValueError is the 422 contract
    # FIX6-JARVIS: overlong title/task/model were silently cut at
    # storage — an agent task truncated mid-instruction ran anyway.
    if len(title.strip()) > 200:
        raise ValueError("A night task title is at most 200 characters.")
    if len(task.strip()) > 8000:
        raise ValueError("A night task is at most 8000 characters.")
    if len(model.strip()) > 200:
        raise ValueError("That model name is too long.")
    prefs, _blob = await load_prefs(db, user_id)
    if not prefs["enabled"]:
        raise ValueError(
            "Night work is switched off in night settings; "
            "nothing was queued.")
    if kind == "agent":
        if budget_usd_cap is None:
            raise ValueError(
                "An agent night task needs an explicit budget cap "
                "(budget_usd_cap) — Sangam never spends overnight "
                "without one.")
        if isinstance(budget_usd_cap, bool) \
                or not isinstance(budget_usd_cap, (int, float)) \
                or not math.isfinite(float(budget_usd_cap)) \
                or float(budget_usd_cap) <= 0:
            raise ValueError("The budget cap for this task must be above $0.")
        cap = float(budget_usd_cap)
        if cap > prefs["max_budget_usd_per_item"]:
            raise ValueError(
                f"That cap (${cap:.2f}) is above your per-item night "
                f"cap (${prefs['max_budget_usd_per_item']:.2f}). "
                "Lower it, or raise the cap in night settings.")
        if cap > prefs["max_budget_usd_per_night"]:
            raise ValueError(
                f"That cap (${cap:.2f}) is above your per-night cap "
                f"(${prefs['max_budget_usd_per_night']:.2f}).")
    else:
        if budget_usd_cap not in (None, 0, 0.0):
            raise ValueError(
                f"A {kind} night task makes no model call, so it "
                "takes no budget cap.")
        cap = 0.0

    telling_prefs, _tb = await load_telling_prefs(db, user_id)
    explicit = run_after is not None
    start = _parse_run_after(run_after) if explicit else \
        default_run_after(telling_prefs, moment)
    if explicit:
        # FIX5-JARVIS: an explicit past start ran at the next
        # tick (immediately, in daytime) inside a night approval;
        # a far-future start parked work under a distant night.
        if start < moment - timedelta(minutes=5):
            raise ValueError(
                "That start time is already past, so nothing was "
                "queued. Give a time tonight or later.")
        if start > moment + timedelta(days=7):
            raise ValueError(
                "Night work can be queued at most 7 days ahead, "
                "so nothing was queued.")
    zone = _zone(telling_prefs.get("timezone"))
    night_date = night_date_for(start, zone)

    # FIX5-REL: atomic reserve before dedupe + cap count, so two
    # sessions/processes cannot both pass the per-night cap (the
    # count below now sees every committed winner). Caps are
    # re-read fresh after the wait; the caller commits promptly.
    await _reserve_user_write_lock(db, user_id)
    prefs = await _load_prefs_fresh(db, user_id)
    if not prefs["enabled"]:
        raise ValueError(
            "Night work is switched off in night settings; "
            "nothing was queued.")
    if kind == "agent" and (
            cap > prefs["max_budget_usd_per_item"]
            or cap > prefs["max_budget_usd_per_night"]):
        raise ValueError(
            "That cap is above your night cap now, so nothing was "
            "queued. Lower it, or raise the cap in night settings.")

    key = None
    if dedupe_key:
        # FIX4-JARVIS: hash-suffix long keys; truncation collided
        # distinct keys sharing a 200-char prefix.
        full = f"{user_id}:{dedupe_key}"
        key = full if len(full) <= 200 else (
            f"{full[:183]}:"
            f"{hashlib.sha256(full.encode()).hexdigest()[:16]}")
    if key:
        existing = (await db.execute(select(NightItem).where(
            NightItem.dedupe_key == key))).scalars().first()
        if existing is not None and existing.status in ("queued", "running"):
            # FIX5-JARVIS: model/start differences silently
            # returned the existing item (different spend/time).
            if (existing.kind != kind
                    or existing.task != task.strip()[:8000]
                    or float(existing.budget_usd_cap or 0) != cap
                    or (existing.model or "") != model.strip()[:200]
                    or (explicit and existing.run_after != start)):
                raise ValueError(
                    "That dedupe key is already queued with a "
                    "different task, so nothing new was queued. "
                    "Use a new key for a different task.")
            return existing, False
        if existing is not None:
            # A finished item with the same key is history; queueing
            # again is a new decision, under a fresh key.
            # FIX6-JARVIS: slicing the suffixed key back to 200
            # chars dropped the suffix for a full-length key, so
            # the insert collided and the finished item was
            # returned as if deduped — nothing was re-queued.
            suffix = f":{uuid.uuid4().hex[:8]}"
            key = key[:200 - len(suffix)] + suffix

    queued_count = (await db.execute(select(func.count()).where(
        NightItem.user_id == user_id,
        NightItem.night_date == night_date,
        NightItem.status != "cancelled",
    ))).scalar() or 0
    if queued_count >= prefs["max_items_per_night"]:
        raise ValueError(
            f"Tonight already has {queued_count} task(s) "
            f"(your cap is {prefs['max_items_per_night']} a night). "
            "Cancel one, or raise the cap in night settings.")

    item = NightItem(
        user_id=user_id, kind=kind, title=title.strip()[:200],
        task=task.strip()[:8000], model=model.strip()[:200],
        budget_usd_cap=cap, status="queued", night_date=night_date,
        run_after=start, run_after_explicit=explicit, dedupe_key=key,
        created_at=moment, updated_at=moment)
    db.add(item)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError:
        # FIX4-JARVIS: concurrent queue with the same dedupe key
        # 500'd; the winner's item is the answer (telling precedent).
        if key:
            existing = (await db.execute(select(NightItem).where(
                NightItem.dedupe_key == key))).scalars().first()
            if existing is not None:
                return existing, False
        raise
    return item, True


async def list_items(db: Any, *, user_id: str, night_date: str = "",
                     limit: int = 50, offset: int = 0,
                     status: str = "") -> list[NightItem]:
    query = select(NightItem).where(NightItem.user_id == user_id)
    if night_date:
        query = query.where(NightItem.night_date == night_date)
    if status:
        # FIX4-JARVIS: filter in the query — filtering after LIMIT
        # hid queued items behind older history.
        query = query.where(NightItem.status == status)
    # RAL-E: offset pages past the first page has_more
    # promised; id breaks ties so pages never repeat/skip.
    try:
        offset = max(0, min(int(offset or 0), 100_000_000))
    except (TypeError, ValueError, OverflowError):
        offset = 0
    rows = (await db.execute(
        query.order_by(NightItem.run_after, NightItem.created_at,
                       NightItem.id)
        .limit(_bounded_limit(limit, 50, 200))
        .offset(offset))).scalars().all()
    return list(rows)


async def cancel_item(db: Any, *, user_id: str, item_id: str,
                      now: datetime | None = None) -> NightItem | None:
    """Cancel a still-queued item (owner-scoped, idempotent). A
    running item cannot be cancelled from here — it finishes and
    the report says what happened."""
    item = await db.get(NightItem, item_id)
    if item is None or item.user_id != user_id:
        return None
    if item.status == "queued":
        # FIX3-CHAT: conditional update — a runner claiming the item
        # between our read and write must win; cancelling a running
        # item would report "cancelled" for work that still ran/spent.
        moment = _naive_utc(now)
        result = await db.execute(
            update(NightItem)
            .where(NightItem.id == item_id,
                   NightItem.user_id == user_id,
                   NightItem.status == "queued")
            .values(status="cancelled",
                    detail="Cancelled before it started.",
                    finished_at=moment, updated_at=moment))
        await db.flush()
        if not result.rowcount:
            await db.refresh(item)
            return item
        item.status = "cancelled"
        item.detail = "Cancelled before it started."
        item.finished_at = moment
        item.updated_at = moment
    return item


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

async def _recover_stale(db: Any, now: datetime) -> int:
    """Running items whose process died: interrupted, reported,
    never silently re-run."""
    query = (update(NightItem)
        .where(NightItem.status == "running",
               # FIX4-JARVIS: a running row with NULL started_at
               # (corrupt/legacy) was never recovered and blocked
               # its morning report forever.
               or_(NightItem.started_at.is_(None),
                   NightItem.started_at < now - STALE_RUNNING)))
    if _ACTIVE_RUNS:
        query = query.where(NightItem.id.notin_(_ACTIVE_RUNS))
    result = await db.execute(query
        .values(status="interrupted", finished_at=now, updated_at=now,
                detail=("Sangam stopped while this was running, so it "
                        "did not finish. It was not re-run "
                        "automatically, because re-running could "
                        "spend twice — queue it again if you still "
                        "want it.")))
    return int(result.rowcount or 0)


async def _night_started(db: Any, user_id: str, night_date: str) -> list[NightItem]:
    rows = (await db.execute(select(NightItem).where(
        NightItem.user_id == user_id,
        NightItem.night_date == night_date,
        NightItem.started_at.is_not(None),
    ))).scalars().all()
    return list(rows)


def _automation_for(item: NightItem) -> Any:
    """The one-shot automation that executes this item: disabled (the
    scheduler never fires it), max one run, per-run budget ceiling =
    the approved cap. All spend gates/history/notifications are the
    automation executor's, unchanged."""
    from .models import Automation  # noqa: PLC0415 — lazy: avoids import cycle / startup cost

    config: dict[str, Any] = {
        "night_item_id": item.id,
        "max_runs": 1,
        "max_model_runs": 1,
    }
    if item.kind == "agent":
        config["task"] = item.task + _NIGHT_TASK_NOTE
        config["budget_usd_per_run"] = item.budget_usd_cap
        if item.model:
            config["model"] = item.model
    elif item.kind == "chat":
        config["task"] = item.task
        config["message"] = item.task
    return Automation(
        id=f"night-{uuid.uuid4().hex[:12]}", user_id=item.user_id,
        name=f"Night: {item.title}"[:200], trigger="daily",
        action=item.kind, config_json=json.dumps(config), enabled=False,
        created_at=datetime.now(UTC))


async def _run_one(  # noqa: PLR0915 — claim, caps, execute, report in one place
        db: Any, item: NightItem, now: datetime) -> dict[str, Any]:
    """Claim (exactly once) and execute one due item."""
    from .automations import execute_automation  # noqa: PLC0415 — lazy: avoids import cycle / startup cost

    item_id, user_id, night_date = item.id, item.user_id, item.night_date
    title, kind, cap = item.title, item.kind, item.budget_usd_cap
    prefs, _blob = await load_prefs(db, user_id)

    async def _needs_you(detail: str) -> dict[str, Any]:
        # Only a still-queued item can be parked; a concurrent claim
        # winner owns it otherwise.
        result = await db.execute(
            update(NightItem)
            .where(NightItem.id == item_id, NightItem.status == "queued")
            .values(status="needs_you", detail=detail,
                    finished_at=now, updated_at=now))
        await db.commit()
        return {"id": item_id, "title": title, "status": "needs_you"
                if result.rowcount else "already_claimed",
                "detail": detail}

    lock = _CAP_LOCKS.setdefault((user_id, night_date), asyncio.Lock())
    await lock.acquire()
    try:
        return await _run_one_locked(db, item, now, prefs)
    finally:
        _release_cap_lock((user_id, night_date), lock)


async def _run_one_locked(db: Any, item: NightItem, now: datetime,
                          prefs: dict) -> dict[str, Any]:
    """Cap checks + exactly-once claim + execute (cap lock held by
    the caller only through the claim — released in _run_one after
    this returns, so execution itself is serialised per night too:
    caps count started items, and serial execution is the honest
    overnight behaviour on a weak laptop)."""
    from .automations import execute_automation  # noqa: PLC0415

    item_id, user_id, night_date = item.id, item.user_id, item.night_date
    title, kind, cap = item.title, item.kind, item.budget_usd_cap
    # FIX5-REL: atomic reserve across sessions/processes before the
    # cap check + claim (the asyncio cap lock only serialises this
    # process). Held until the claim / needs-you commit below, so a
    # competing runner then counts this item as started.
    await _reserve_user_write_lock(db, user_id)
    # FIX4-JARVIS: prefs/item captured before the cap lock can go
    # stale while waiting behind a long run — a cap lowered (or
    # night work switched off) in the meantime must still apply.
    fresh = await db.get(NightItem, item_id)
    if fresh is not None:
        await db.refresh(fresh)
        title, kind, cap = fresh.title, fresh.kind, fresh.budget_usd_cap
        night_date = fresh.night_date
    prefs = await _load_prefs_fresh(db, user_id)

    async def _needs_you(detail: str) -> dict[str, Any]:
        result = await db.execute(
            update(NightItem)
            .where(NightItem.id == item_id, NightItem.status == "queued")
            .values(status="needs_you", detail=detail,
                    finished_at=now, updated_at=now))
        await db.commit()
        return {"id": item_id, "title": title, "status": "needs_you"
                if result.rowcount else "already_claimed",
                "detail": detail}

    if not prefs["enabled"]:
        return await _needs_you(
            "Night work was switched off before this ran, so it did "
            "not run. Turn it back on in night settings and queue it "
            "again if you still want it.")
    started = await _night_started(db, user_id, night_date)
    if len(started) >= prefs["max_items_per_night"]:
        return await _needs_you(
            f"Tonight's task cap ({prefs['max_items_per_night']}) was "
            "already reached, so this did not run.")
    if kind == "agent":
        # FIX4-JARVIS: caps are re-checked at run time as documented:
        # a cap lowered after queueing, or a corrupt stored item cap
        # (junk/NaN/negative reads as 0 = "no cap" downstream), must
        # not spend at the old envelope.
        from .tolerant_types import is_junk_number

        if is_junk_number(cap) or not isinstance(cap, (int, float)) \
                or isinstance(cap, bool) or not math.isfinite(float(cap)) \
                or float(cap) <= 0:
            return await _needs_you(
                "This task's budget cap is not a valid amount, so "
                "the model was not called. Queue it again with an "
                "explicit cap.")
        if float(cap) > prefs["max_budget_usd_per_item"]:
            return await _needs_you(
                f"Your per-item night cap "
                f"(${prefs['max_budget_usd_per_item']:.2f}) is now "
                f"below this task's cap (${float(cap):.2f}), so it "
                "did not run. Queue it again inside the new cap.")
        # FIX6-JARVIS: a corrupt negative stored cap subtracted
        # from tonight's committed total, widening the night cap.
        committed = sum(float(row.budget_usd_cap) for row in started
                        if row.kind == "agent"
                        and isinstance(row.budget_usd_cap, (int, float))
                        and not isinstance(row.budget_usd_cap, bool)
                        and math.isfinite(float(row.budget_usd_cap))
                        and float(row.budget_usd_cap) > 0)
        if committed + cap > prefs["max_budget_usd_per_night"]:
            return await _needs_you(
                f"Tonight's budget cap "
                f"(${prefs['max_budget_usd_per_night']:.2f}) would be "
                f"passed by this task's cap (${cap:.2f}; "
                f"${committed:.2f} already committed tonight), so "
                "the model was not called.")

    token = uuid.uuid4().hex
    claimed = await db.execute(
        update(NightItem)
        .where(NightItem.id == item_id, NightItem.status == "queued")
        .values(status="running", claim_token=token, started_at=now,
                updated_at=now))
    await db.commit()
    if not claimed.rowcount:
        return {"id": item_id, "title": title, "status": "already_claimed",
                "detail": "Another runner claimed this task; it runs once."}

    _ACTIVE_RUNS.add(item_id)
    try:
        return await _execute_claimed(db, item_id, user_id, night_date,
                                      title, kind, token)
    except Exception as exc:  # noqa: BLE001 — terminal record must land
        # FIX4-JARVIS: a failure outside execute_automation's own
        # handling (automation row write, approval scan) left the
        # item "running" for 2h, blocking the morning report, while
        # run_due reported it failed.
        logger.warning("night item %s execution failed: %s", item_id, exc)
        with contextlib.suppress(Exception):
            await db.rollback()
            await db.execute(
                update(NightItem)
                .where(NightItem.id == item_id,
                       NightItem.status == "running",
                       NightItem.claim_token == token)
                .values(status="failed",
                        detail=_scrub_detail(f"It did not finish: {exc}"),
                        finished_at=_naive_utc(None),
                        updated_at=_naive_utc(None)))
            await db.commit()
        # FIX31-BACKEND: returned detail scrubbed like stored.
        return {"id": item_id, "title": title, "status": "failed",
                "detail": _scrub_detail(
                    f"It did not finish: {str(exc)[:400]}"),
                "night_date": night_date}
    finally:
        _ACTIVE_RUNS.discard(item_id)


async def _execute_claimed(db: Any, item_id: str, user_id: str,
                           night_date: str, title: str, kind: str,
                           token: str) -> dict[str, Any]:
    from .automations import execute_automation  # noqa: PLC0415

    fresh = await db.get(NightItem, item_id)
    auto = _automation_for(fresh)
    db.add(auto)
    fresh.automation_id = auto.id
    await db.commit()
    await db.refresh(auto)

    # Approvals already waiting are not this item's doing; new ones
    # after the run are its needs-you.
    from .agent_runtime.approval import CHANNEL  # noqa: PLC0415 — lazy: avoids import cycle / startup cost

    approvals_before = {entry.id for entry in
                        CHANNEL.pending(owner_id=user_id, filter_owner=True)}
    status, detail, model_invoked = "done", "", kind == "agent"
    try:
        result = await execute_automation(auto, db)
        run_status = str(result.get("status") or "completed")
        model_invoked = bool(result.get("model_invoked"))
        if run_status in ("budget_blocked", "capped"):
            status = "needs_you"
            detail = str(result.get("detail") or
                         "A budget cap stopped this before any spend.")
        elif not result.get("ok", True):
            status = "failed"
            detail = str(result.get("detail") or result.get("error") or
                         "It did not finish.")
        else:
            detail = _done_detail(kind, result)
    except Exception as exc:  # noqa: BLE001 — plain failure, reported
        status = "failed"
        detail = (_scrub_detail(f"It did not finish: {exc}")
                  if str(exc)
                  else "It did not finish.")
        with contextlib.suppress(Exception):
            await db.rollback()
    new_approvals = [entry for entry in
                     CHANNEL.pending(owner_id=user_id, filter_owner=True)
                     if entry.id not in approvals_before]
    if new_approvals and status == "done":
        status = "needs_you"
        tools = ", ".join(sorted({entry.tool for entry in new_approvals}))
        detail = (f"{detail} It stopped at a step that needs your "
                  f"approval ({tools}) — nothing was approved for you; "
                  "decide in the approval strip.").strip()
    # FIX31-BACKEND: scrub once, before both the stored write
    # and the returned result — the stored detail was scrubbed
    # but the run-due response carried the automation's raw
    # detail/error (provider errors can embed keys) verbatim.
    detail = _scrub_detail(detail)
    # Terminal write only if the claim is still ours.
    await db.execute(
        update(NightItem)
        .where(NightItem.id == item_id, NightItem.status == "running",
               NightItem.claim_token == token)
        .values(status=status, detail=detail,
                model_invoked=model_invoked, finished_at=_naive_utc(None),
                updated_at=_naive_utc(None)))
    await db.commit()
    return {"id": item_id, "title": title, "status": status,
            "detail": detail, "night_date": night_date}


def _done_detail(kind: str, result: dict) -> str:
    if kind == "agent":
        return "Finished. The result is in Automations run history " \
               f"({result.get('run_id') or 'night run'})."
    if kind == "briefing":
        return "Morning briefing prepared in chat."
    if kind == "backup":
        return "Backup finished and recorded in Automations history."
    if kind == "chat":
        return "Message delivered to a new chat."
    return "Finished."


async def run_due(db: Any, *, now: datetime | None = None, limit: int = 20,
                  force: bool = False,
                  user_id: str | None = None) -> dict[str, Any]:
    """Run due queued items (the scheduler tick and the manual
    run-due route share this). Quiet-hours hold: a default-timed
    item only starts inside quiet hours (or when quiet hours are
    off); an explicit start time, or ``force`` from the user who is
    present, overrides the hold — caps are never overridden."""
    from .telling import in_quiet_hours  # noqa: PLC0415 — lazy: avoids import cycle / startup cost
    from .telling import load_prefs as load_telling_prefs  # noqa: PLC0415 — lazy: avoids import cycle / startup cost

    moment = _naive_utc(now)
    recovered = await _recover_stale(db, moment)
    await db.commit()
    query = select(NightItem).where(
        NightItem.status == "queued", NightItem.run_after <= moment)
    if user_id:
        query = query.where(NightItem.user_id == user_id)
    # FIX3-CHAT: page through due items in batches — quiet-held items
    # used to consume the whole batch, starving explicit-time items
    # behind them forever.
    batch_size = _bounded_limit(limit, 20, 100)
    rows: list[NightItem] = []
    held = 0
    offset = 0
    prefs_cache: dict[str, dict] = {}
    while len(rows) < batch_size:
        batch = (await db.execute(
            query.order_by(NightItem.run_after, NightItem.created_at)
            .offset(offset).limit(batch_size))).scalars().all()
        if not batch:
            break
        offset += len(batch)
        for candidate in batch:
            if not force and not candidate.run_after_explicit:
                if candidate.user_id not in prefs_cache:
                    prefs_cache[candidate.user_id], _b = \
                        await load_telling_prefs(db, candidate.user_id)
                tp = prefs_cache[candidate.user_id]
                # Legacy equal quiet times mean no quiet hours; they
                # held default items forever.
                if tp.get("quiet_start") \
                        and tp.get("quiet_start") != tp.get("quiet_end") \
                        and not in_quiet_hours(tp, moment):
                    held += 1
                    continue
            rows.append(candidate)
            if len(rows) >= batch_size:
                break
        if len(batch) < batch_size:
            break
    results: list[dict[str, Any]] = []
    for item in rows:
        if not force and not item.run_after_explicit:
            if item.user_id not in prefs_cache:
                prefs_cache[item.user_id], _b = await load_telling_prefs(
                    db, item.user_id)
            telling_prefs = prefs_cache[item.user_id]
            if telling_prefs.get("quiet_start") \
                    and telling_prefs.get("quiet_start") \
                    != telling_prefs.get("quiet_end") \
                    and not in_quiet_hours(telling_prefs, moment):
                continue  # counted during paging above
        try:
            results.append(await _run_one(db, item, moment))
        except Exception as exc:  # noqa: BLE001 — one item never stops the night
            logger.warning("night item %s failed to run: %s", item.id, exc)
            with contextlib.suppress(Exception):
                await db.rollback()
            results.append({"id": item.id, "title": item.title,
                            "status": "failed",
                            "detail": _scrub_detail(
                    f"It did not finish: {exc}")})
    reports = await _tell_finished_nights(db, moment)
    return {"ran": results, "held_for_quiet_hours": held,
            "recovered_interrupted": recovered, "reports_told": reports,
            "scheduler_enabled": await scheduler_enabled_async(db)}


# ---------------------------------------------------------------------------
# Morning report
# ---------------------------------------------------------------------------

def _report_signature(items: list[NightItem]) -> str:
    """Identity of one night's outcome: which items, in which
    states — order-independent, counts alone are not identity."""
    # FIX7-JARVIS: detail/title are part of the outcome — a
    # changed failure reason with the same status was never
    # re-told.
    material = sorted(
        f"{i.id}:{i.status}:{getattr(i, 'title', '')}:"
        f"{getattr(i, 'detail', '') or ''}" for i in items)
    return hashlib.sha256(
        "\n".join(material).encode("utf-8")).hexdigest()[:16]


def _report_payload(items: list[NightItem], night_date: str) -> dict[str, Any]:
    done = [i for i in items if i.status == "done"]
    failed = [i for i in items if i.status in ("failed", "interrupted")]
    needs = [i for i in items if i.status == "needs_you"]
    queued = [i for i in items if i.status in ("queued", "running")]
    cancelled = [i for i in items if i.status == "cancelled"]
    # Committed = actually started; a cap-parked needs-you item
    # never started and committed nothing.
    agent_items = [i for i in items if i.kind == "agent"
                   and i.started_at is not None]
    # FIX5-JARVIS: a junk/None stored cap crashed the report.
    cap_committed = round(sum(
        float(i.budget_usd_cap) for i in agent_items
        if isinstance(i.budget_usd_cap, (int, float))
        and not isinstance(i.budget_usd_cap, bool)
        and math.isfinite(float(i.budget_usd_cap))
        and float(i.budget_usd_cap) > 0), 4)
    parts = []
    if needs:
        parts.append(f"{len(needs)} need(s) you")
    if failed:
        parts.append(f"{len(failed)} did not finish")
    if done:
        parts.append(f"{len(done)} done")
    if queued:
        parts.append(f"{len(queued)} still queued")
    summary = ("Morning report for the night of "
               f"{night_date}: " + (", ".join(parts) if parts
                                    else "nothing was queued") + ".")
    return {
        "night_date": night_date, "summary": summary,
        "counts": {"done": len(done), "failed": len(failed),
                   "needs_you": len(needs), "queued": len(queued),
                   "cancelled": len(cancelled)},
        "budget": {
            "cap_committed_usd": cap_committed,
            "agent_items_started": len(agent_items),
            "model_invoked_items": sum(1 for i in items if i.model_invoked),
            "note": ("Caps are ceilings checked before the model "
                     "call, not actual spend; actual spend is in "
                     "your budget status. Sangam runs its own "
                     "models inside these caps — it does not use "
                     "other apps' subscriptions or quotas."),
        },
        "needs_you": [item_out(i) for i in needs + failed],
        "done": [item_out(i) for i in done],
        "still_queued": [item_out(i) for i in queued],
        "cancelled": [item_out(i) for i in cancelled],
    }


async def morning_report(db: Any, *, user_id: str, night_date: str = "",
                         now: datetime | None = None,
                         tell_user: bool = False) -> dict[str, Any]:
    """Build (and store) the morning report for one night — default
    the most recent night with items. With ``tell_user``, also
    queue it on the telling queue (held until quiet hours end by
    the telling engine). Never commits; the caller owns it."""
    from .telling import load_prefs as load_telling_prefs  # noqa: PLC0415 — lazy: avoids import cycle / startup cost
    from .telling import tell  # noqa: PLC0415 — lazy: avoids import cycle / startup cost

    moment = _naive_utc(now)
    if night_date:
        # FIX4-JARVIS: a garbage date created a stored report row
        # (and a telling) for a night that never existed.
        try:
            parsed = datetime.strptime(night_date, "%Y-%m-%d")
        except (ValueError, TypeError):
            raise ValueError(
                "That night date could not be read. Use a date like 2026-12-17.") from None
        if parsed.strftime("%Y-%m-%d") != night_date:
            raise ValueError("That night date could not be read. Use a date like 2026-12-17.")
    telling_prefs, _tb = await load_telling_prefs(db, user_id)
    zone = _zone(telling_prefs.get("timezone"))
    if not night_date:
        # Default: the most recent night that has items (last night
        # in the morning, tonight once he starts queueing), else
        # last night by the clock.
        latest = (await db.execute(
            select(NightItem.night_date)
            .where(NightItem.user_id == user_id)
            .order_by(NightItem.night_date.desc()).limit(1))).scalar()
        night_date = latest or night_date_for(
            moment - timedelta(hours=12), zone)
    items = await list_items(db, user_id=user_id, night_date=night_date,
                             limit=200)
    payload = _report_payload(items, night_date)
    payload["signature"] = _report_signature(items)
    sched = await scheduler_enabled_async(db)
    payload["scheduler_enabled"] = sched
    if not sched:
        payload["scheduler_note"] = (
            "Scheduled runs are off, so queued night tasks only "
            "run when you press run-due while Sangam is open — "
            "or turn scheduled runs on in Automations.")
    row = (await db.execute(select(NightReport).where(
        NightReport.user_id == user_id,
        NightReport.night_date == night_date))).scalars().first()
    if row is None:
        row = NightReport(user_id=user_id, night_date=night_date,
                          created_at=moment, updated_at=moment)
        db.add(row)
    row.summary_json = json.dumps(payload)
    row.updated_at = moment
    await db.flush()
    if tell_user and items:
        counts = payload["counts"]
        importance = "needs-you" if counts["needs_you"] or counts["failed"] \
            else "info"
        lines = [payload["summary"]]
        for entry in payload["needs_you"][:5]:
            lines.append(f"Needs you: {entry['title']} — {entry['detail']}")
        for entry in payload["done"][:5]:
            lines.append(f"Done: {entry['title']}")
        # FIX6-JARVIS: counts-only signature — a night whose items
        # changed but whose counts did not (one failure swapped
        # for another) was never re-told.
        signature = _report_signature(items)
        _event, _created, _reason = await tell(
            db, user_id=user_id, source="night", importance=importance,
            title=payload["summary"][:200], body="\n".join(lines)[:2000],
            dedupe_key=f"night-report:{night_date}:{signature}",
            surface="work", now=moment, prefs=telling_prefs)
        # FIX7-JARVIS: an already-acknowledged telling is not
        # told again; counting it as told lied and updated
        # told_at on every report read.
        payload["told"] = bool(
            _event is not None and _event.status == "pending")
        if payload["told"]:
            row.told_at = moment
            await db.flush()
    return payload


async def _tell_finished_nights(db: Any, now: datetime) -> int:
    """After a tick: nights with terminal items and nothing left
    queued/running get their morning report told (the telling
    engine holds it until quiet hours end)."""
    # FIX4-JARVIS: bounded to the last week — every tick scanned
    # every finished night in history, forever.
    since = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    # FIX13-PERF: one conditional-aggregate scan + one report preload
    # for the whole tick (measured: 7 finished nights were 15
    # queries — open count, ran count and report per night).
    def _count(statuses):
        return func.coalesce(func.sum(case(
            (NightItem.status.in_(statuses), 1), else_=0)), 0)

    rows = (await db.execute(
        select(NightItem.user_id, NightItem.night_date,
               _count(TERMINAL), _count(("queued", "running")),
               _count(("done", "failed", "needs_you", "interrupted")))
        .where(NightItem.night_date >= since)
        .group_by(NightItem.user_id, NightItem.night_date)
    )).all()
    candidates = [(user_id, night_date)
                  for user_id, night_date, terminal, open_count, ran
                  in rows if terminal and not open_count and ran]
    # A night where everything was cancelled before starting needs
    # no morning telling (ran == 0 above).
    reports: dict[tuple[str, str], NightReport] = {}
    if candidates:
        for report in (await db.execute(select(NightReport).where(
                NightReport.night_date >= since))).scalars().all():
            reports.setdefault((report.user_id, report.night_date), report)
    told = 0
    for user_id, night_date in candidates:
        report = reports.get((user_id, night_date))
        if report is not None and report.told_at is not None:
            # Re-tell only if the counts changed since (signature
            # dedupe inside morning_report decides).
            try:
                stored = json.loads(report.summary_json or "{}")
            except (ValueError, TypeError, RecursionError):
                stored = {}  # P48 seam: deep/corrupt blob degrades, re-tell
            if not isinstance(stored, dict):
                stored = {}
            items = await list_items(db, user_id=user_id,
                                     night_date=night_date, limit=200)
            if stored.get("counts") == _report_payload(
                    items, night_date)["counts"] and \
                    stored.get("signature") == _report_signature(items):
                continue
        payload = await morning_report(
            db, user_id=user_id, night_date=night_date, now=now,
            tell_user=True)
        # FIX3-CHAT: count only reports actually told (telling off /
        # night source off suppresses the telling; counting it lied
        # and retried every tick).
        if payload.get("told"):
            told += 1
    await db.commit()
    return told


# Re-exported for route/tool layers that need a plain local "tonight".
def tonight(telling_prefs: dict, now: datetime | None = None) -> str:
    return night_date_for(_naive_utc(now), _zone(telling_prefs.get("timezone")))


__all__ = [
    "KINDS", "DETERMINISTIC_KINDS", "STATUSES", "DEFAULT_PREFS",
    "validate_prefs", "load_prefs", "save_prefs", "queue_item",
    "list_items", "cancel_item", "run_due", "morning_report",
    "item_out", "scheduler_enabled", "night_date_for",
    "default_run_after", "tonight",
]
