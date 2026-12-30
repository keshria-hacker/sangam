"""api_routes/everyday_routes.py — P17-CAPABILITY everyday tools.

PDF merge/split/rotate/shrink, JSON/CSV/XML tidy+check, password
maker, bill splitter (all stateless: processed in memory, never
stored) and owner-scoped habits. Focus timer and QR are client-side
in the Calendar page. No AI, no network.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

from fastapi import (
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import case, delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..everyday import (
    MAX_PDF_BYTES,
    EverydayError,
    Habit,
    HabitCheckin,
    format_data,
    habit_out,
    make_password,
    pdf_tool,
    photo_details,
    photo_palette,
    split_expenses,
)
from .common import refuse_duplicate_body_keys, refuse_unknown_query, router


async def _refuse_stray_details(request: Request) -> None:
    # RAP-E: the stateless everyday tools silently dropped
    # unknown/misspelt body keys, repeated JSON keys and
    # unknown query keys, so a misspelt detail was believed
    # used. Refuse plainly like every neighbouring door.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    await refuse_duplicate_body_keys(
        request,
        "That detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")


@router.post("/everyday/pdf")
async def everyday_pdf(
        operation: str = Form(...), pages: str = Form(""),
        angle: int = Form(90),
        files: list[UploadFile] = File(...),
        user=Depends(get_current_user)):
    payload: list[tuple[str, bytes]] = []
    for upload in files:
        # Read one byte past the cap so an oversize file is refused
        # plainly instead of being loaded whole into memory.
        data = await upload.read(MAX_PDF_BYTES + 1)
        payload.append((upload.filename or "file.pdf", data))
    try:
        out, page_count, size_before = await asyncio.to_thread(
            pdf_tool, operation, payload, pages, angle)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    names = {"merge": "merged.pdf", "split": "pages.pdf",
              "rotate": "rotated.pdf", "compress": "smaller.pdf"}
    return Response(
        content=out, media_type="application/pdf",
        headers={
            "Content-Disposition":
                f'attachment; filename="{names.get(operation, "result.pdf")}"',
            "X-Sangam-Pages": str(page_count),
            "X-Sangam-Size-Before": str(size_before),
            "X-Sangam-Size-After": str(len(out)),
            "Cache-Control": "no-store",
        })


class FormatIn(BaseModel):
    # RAP-E: unknown/misspelt keys refuse plainly instead
    # of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(max_length=8)
    action: str = Field(max_length=16)
    text: str = Field(default="", max_length=2_100_000)


@router.post("/everyday/format")
async def everyday_format(request: Request, payload: FormatIn,
                          user=Depends(get_current_user)):
    await _refuse_stray_details(request)
    return await asyncio.to_thread(
        format_data, payload.kind, payload.action, payload.text)


class PasswordIn(BaseModel):
    # RAP-E: unknown/misspelt keys refuse plainly instead
    # of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    length: int = Field(default=16, ge=1, le=512)
    lower: StrictBool = True  # FIX50-B
    upper: StrictBool = True  # FIX50-B
    digits: StrictBool = True  # FIX50-B
    symbols: StrictBool = True  # FIX50-B
    avoid_ambiguous: StrictBool = False  # FIX50-B


@router.post("/everyday/password")
async def everyday_password(request: Request, payload: PasswordIn,
                            user=Depends(get_current_user)):
    await _refuse_stray_details(request)
    try:
        return make_password(
            length=payload.length, lower=payload.lower, upper=payload.upper,
            digits=payload.digits, symbols=payload.symbols,
            avoid_ambiguous=payload.avoid_ambiguous)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class SplitIn(BaseModel):
    # RAP-E: unknown/misspelt keys refuse plainly instead
    # of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    people: list = Field(default_factory=list, max_length=60)
    expenses: list = Field(default_factory=list, max_length=220)
    currency: str = Field(default="INR", max_length=8)


@router.post("/everyday/split")
async def everyday_split(request: Request, payload: SplitIn,
                         user=Depends(get_current_user)):
    await _refuse_stray_details(request)
    try:
        return split_expenses(payload.people, payload.expenses,
                              payload.currency)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------- habits
class HabitIn(BaseModel):
    # RAM-E: an extra/misspelt detail was silently dropped.
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=120)


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # RAO-E: room for surrounding spaces on a real date
    # (" 2026-12-28 "), read as that date below.
    day: str | None = Field(default=None, max_length=20)


async def _habit_guards(request: Request, allowed_query: set) -> None:
    """RAM-E: habits never got the neighbours' guards — an
    unknown/repeated query key (?confirm=false on a delete) and
    a repeated JSON key acted anyway. Refuse before any effect."""
    refuse_unknown_query(
        request, allowed_query,
        "That habit detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    await refuse_duplicate_body_keys(
        request,
        "That habit detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")


async def _owned_habit(db: AsyncSession, habit_id: str, user_id: str) -> Habit:
    habit = await db.get(Habit, habit_id)
    if habit is None or habit.user_id != user_id:
        raise HTTPException(status_code=404, detail="Habit not found")
    return habit


async def _habit_summaries(db: AsyncSession, habit_ids: list[str],
                           today: date) -> dict:
    """Per-habit {total, checked_today, last7, streak} from SQL.

    FIX49-D: the list hauled every check-in day ever recorded
    (20 habits x 3,650 days in the bench: 73,000 rows, ~23 MB
    peak, 8.6 s on this VM) to compute a count, seven flags and
    a streak. Counts/flags aggregate in one GROUP BY; the
    streak is a gaps-and-islands window count anchored at
    today (or yesterday when today is pending — streak_for's
    rule), so only one row per habit leaves SQLite. Answers
    are identical, future-dated legacy rows included in the
    total only, exactly as the set-based code did.
    """
    summaries = {hid: {"total": 0, "checked_today": False,
                       "last7": [False] * 7, "streak": 0}
                 for hid in habit_ids}
    if not habit_ids:
        return summaries
    last7_days = [today - timedelta(days=offset)
                  for offset in range(6, -1, -1)]
    rows = (await db.execute(select(
        HabitCheckin.habit_id, func.count(func.distinct(HabitCheckin.day)),
        *[func.sum(case((HabitCheckin.day == day, 1), else_=0))
          for day in last7_days]).where(
        HabitCheckin.habit_id.in_(habit_ids))
        .group_by(HabitCheckin.habit_id))).all()
    anchors = {}
    for row in rows:
        summary = summaries[row[0]]
        summary["total"] = int(row[1] or 0)
        summary["last7"] = [bool(v) for v in row[2:]]
        summary["checked_today"] = summary["last7"][-1]
        anchors[row[0]] = today if summary["checked_today"] \
            else today - timedelta(days=1)
    if anchors:
        values = ", ".join(f"(:h{i}, :a{i})" for i in range(len(anchors)))
        params = {}
        for i, (hid, anchor) in enumerate(anchors.items()):
            params[f"h{i}"] = hid
            params[f"a{i}"] = anchor.isoformat()
        streaks = (await db.execute(text(
            f"WITH anchors(habit_id, anchor) AS (VALUES {values}) "
            "SELECT habit_id, COUNT(*) FROM ("
            "SELECT habit_id, day, anchor, ROW_NUMBER() OVER ("
            "PARTITION BY habit_id ORDER BY day DESC) AS rn FROM ("
            "SELECT DISTINCT c.habit_id AS habit_id, c.day AS day, "
            "a.anchor AS anchor FROM habit_checkins c "
            "JOIN anchors a ON a.habit_id = c.habit_id "
            "WHERE c.day <= a.anchor)) "
            "WHERE julianday(anchor) - julianday(day) = rn - 1 "
            "GROUP BY habit_id"), params)).all()
        for hid, streak in streaks:
            summaries[hid]["streak"] = int(streak or 0)
    return summaries


def _habit_summary_out(habit, summary: dict) -> dict:
    return {
        "id": habit.id, "title": habit.title,
        "checked_today": summary["checked_today"],
        "streak": summary["streak"],
        "total_checkins": summary["total"],
        "last7": summary["last7"],
        "created_at": habit.created_at.isoformat() + "Z"
        if habit.created_at else None,
    }


def _local_today(raw: str | None) -> date:
    """The user's own calendar day (G3): an IST user at 00:30 is
    already on the next date while UTC is still yesterday, so
    'today' must come from the device. A real timezone date is
    never more than one day from the UTC date; anything further
    is refused in plain words instead of silently shifting
    streaks."""
    utc_today = datetime.now(UTC).date()
    if raw is not None and not raw.strip():
        # RAM judge: ?today= silently used the UTC day — after
        # IST midnight that is yesterday, so streaks lied.
        raise HTTPException(
            status_code=422,
            detail="That date was not understood. "
                   "Use a date like 2026-12-26.")
    if not raw:
        return utc_today
    try:
        # RAO-E: surrounding spaces on a real date are that date.
        day = date.fromisoformat(raw.strip())
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="That date was not understood. "
                   "Use a date like 2026-12-26.") from None
    if abs((day - utc_today).days) > 1:
        raise HTTPException(
            status_code=422,
            detail="That date is not today where you are. "
                   "Check the date on this device and try again.")
    return day


@router.get("/everyday/habits")
async def list_habits(request: Request, today: str | None = None,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    await _habit_guards(request, {"today"})
    # RAM-E: state the exact total beside the 100-row cap, and
    # break created-at ties so the shown set is stable.
    total = await db.scalar(select(func.count(Habit.id)).where(
        Habit.user_id == user.id)) or 0
    habits = (await db.execute(select(
        Habit.id, Habit.title, Habit.created_at).where(
        Habit.user_id == user.id)
        .order_by(Habit.created_at, Habit.id)
        .limit(100))).all()
    today = _local_today(today)
    summaries = await _habit_summaries(db, [h.id for h in habits], today)
    return {"habits": [_habit_summary_out(h, summaries[h.id])
                       for h in habits],
            "total": total, "has_more": len(habits) < total}


@router.post("/everyday/habits", status_code=201)
async def create_habit(request: Request, payload: HabitIn,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    await _habit_guards(request, set())
    title = " ".join(payload.title.split())[:120]
    if not title:
        raise HTTPException(status_code=422, detail="Give the habit a name.")
    count = len((await db.execute(select(Habit.id).where(
        Habit.user_id == user.id).limit(101))).scalars().all())
    if count >= 100:
        raise HTTPException(
            status_code=422,
            detail="That is 100 habits already — delete one first.")
    habit = Habit(user_id=user.id, title=title)
    db.add(habit)
    await db.commit()
    await db.refresh(habit)
    return {"habit": habit_out(habit, set(), datetime.now(UTC).date())}


@router.post("/everyday/habits/{habit_id}/check")
async def check_habit(request: Request, habit_id: str, payload: CheckIn,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    await _habit_guards(request, set())
    habit = await _owned_habit(db, habit_id, user.id)
    utc_today = datetime.now(UTC).date()
    today = utc_today
    if payload.day is not None and not payload.day.strip():
        # RAN-E: day:"" silently ticked today — an empty date
        # is not "today" (omitting the day is), so refuse
        # plainly and tick nothing.
        raise HTTPException(
            status_code=422,
            detail="That date was not understood. "
                   "Use a date like 2026-12-26.")
    if payload.day:
        try:
            # RAO-E: surrounding spaces on a real date are that date.
            day = date.fromisoformat(payload.day.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail="That date was not understood. "
                       "Use a date like 2026-12-26.") from exc
        # G3: the device's local today can be one day ahead of
        # UTC (IST after midnight) — that is today, not future.
        if day > utc_today + timedelta(days=1) \
                or day < utc_today - timedelta(days=366):
            raise HTTPException(
                status_code=422,
                detail="You can only tick today or a day in the past year.")
        if abs((day - utc_today).days) <= 1:
            today = day
    else:
        day = today
    # FIX17-BACKEND: toggle is read-check-write; two concurrent
    # taps could both see "none" and both insert, and the loser
    # died on the (habit_id, day) unique constraint as a 500.
    # Retry the toggle once against the winner's row instead.
    for attempt in range(2):
        existing = (await db.execute(select(HabitCheckin).where(
            HabitCheckin.habit_id == habit.id,
            HabitCheckin.day == day))).scalars().first()
        if existing is not None:
            await db.delete(existing)  # tapping again un-ticks (mistake-safe)
        else:
            db.add(HabitCheckin(habit_id=habit.id, user_id=user.id, day=day))
        try:
            await db.commit()
            break
        except IntegrityError:
            await db.rollback()
            if attempt == 1:
                raise HTTPException(
                    status_code=409,
                    detail="That habit changed while you were tapping "
                           "it. Try again.") from None
    summary = (await _habit_summaries(db, [habit.id], today))[habit.id]
    return {"habit": _habit_summary_out(habit, summary)}


@router.patch("/everyday/habits/{habit_id}")
async def rename_habit(request: Request, habit_id: str, payload: HabitIn,
                       today: str | None = None,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    """G3: renaming used to mean delete + recreate, losing the
    tick history and streak. Rename keeps both."""
    await _habit_guards(request, {"today"})
    habit = await _owned_habit(db, habit_id, user.id)
    title = " ".join(payload.title.split())[:120]
    if not title:
        raise HTTPException(status_code=422, detail="Give the habit a name.")
    # Round N-D: a rename journals its undo like the delete does.
    journal_entry = None
    if title != habit.title:
        from ..undo_journal import journal_add
        journal_entry = await journal_add(
            db, user.id, action="rename_habit", surface="home",
            label=f"Renamed habit '{habit.title}'",
            inverse_kind="habit_restore",
            payload={"mode": "rename",
                     "habit": {"id": habit.id, "title": habit.title},
                     "after_title": title},
            actor="user")
    habit.title = title
    await db.commit()
    await db.refresh(habit)
    summary = (await _habit_summaries(
        db, [habit.id], _local_today(today)))[habit.id]
    out = {"habit": _habit_summary_out(habit, summary)}
    if journal_entry is not None:
        out["undo_journal_id"] = journal_entry.id
    return out


@router.delete("/everyday/habits/{habit_id}")
async def delete_habit(request: Request, habit_id: str,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    await _habit_guards(request, set())
    habit = await _owned_habit(db, habit_id, user.id)
    # RJ-F: journal the habit + tick history in the same transaction
    # (the life-entry precedent) — this delete used to be permanent
    # while the entries beside it on the same screen restore.
    checkins = (await db.execute(
        select(HabitCheckin).where(HabitCheckin.habit_id == habit.id)
        .order_by(HabitCheckin.day))).scalars().all()
    from ..undo_journal import habit_snapshot, journal_add
    entry = await journal_add(
        db, user.id, action="delete_habit", surface="home",
        label=f"Deleted habit '{habit.title}'",
        inverse_kind="habit_restore",
        payload={"habit": habit_snapshot(habit, checkins)},
        actor="user")
    await db.execute(delete(HabitCheckin).where(
        HabitCheckin.habit_id == habit.id))
    await db.delete(habit)
    await db.commit()
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


# ------------------------------------------- P18-EVERYDAY depth
class MoneyIn(BaseModel):
    # RAP-E: unknown/misspelt keys refuse plainly instead
    # of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    action: str = Field(max_length=16)
    amount: float = 0
    rate_percent: float = 0
    months: int = Field(default=12, ge=-1, le=10000)
    rate: float = 0
    from_currency: str = Field(default="", max_length=8)
    to_currency: str = Field(default="", max_length=8)


@router.post("/everyday/money")
async def everyday_money(request: Request, payload: MoneyIn,
                         user=Depends(get_current_user)):
    await _refuse_stray_details(request)
    from ..everyday import money_tool
    try:
        return money_tool(payload.action, payload.amount,
                          payload.rate_percent, payload.months,
                          payload.rate, payload.from_currency,
                          payload.to_currency)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class DatesIn(BaseModel):
    # RAP-E: unknown/misspelt keys refuse plainly instead
    # of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    action: str = Field(max_length=16)
    # P51B20-B: plain dates ("20 December 2026") are longer
    # than ISO; the 10-char cap refused them before parsing.
    start: str = Field(default="", max_length=40)
    end: str = Field(default="", max_length=40)
    days: int = 0
    weeks: int = 0
    months: int = 0
    years: int = 0


@router.post("/everyday/dates")
async def everyday_dates(request: Request, payload: DatesIn,
                         user=Depends(get_current_user)):
    await _refuse_stray_details(request)
    from ..everyday import date_tool
    try:
        return date_tool(payload.action, payload.start, payload.end,
                         payload.days, payload.weeks, payload.months,
                         payload.years)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class TextIn(BaseModel):
    # RAP-E: unknown/misspelt keys refuse plainly instead
    # of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    action: str = Field(max_length=16)
    text: str = Field(default="", max_length=2_100_000)
    mode: str = Field(default="", max_length=16)
    # P20-CREATIVE-EVERYDAY: second text for the compare job.
    other: str = Field(default="", max_length=2_100_000)


@router.post("/everyday/text")
async def everyday_text(request: Request, payload: TextIn,
                        user=Depends(get_current_user)):
    await _refuse_stray_details(request)
    from ..everyday import text_tool
    try:
        return await asyncio.to_thread(
            text_tool, payload.action, payload.text, payload.mode,
            payload.other)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class ColourIn(BaseModel):
    # RAP-E: unknown/misspelt keys refuse plainly instead
    # of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    colour: str = Field(max_length=40)
    background: str = Field(default="#ffffff", max_length=40)


@router.post("/everyday/colour")
async def everyday_colour(request: Request, payload: ColourIn,
                          user=Depends(get_current_user)):
    await _refuse_stray_details(request)
    from ..everyday import colour_tool
    try:
        return colour_tool(payload.colour, payload.background)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/everyday/image")
async def everyday_image(
        file: UploadFile = File(...), format: str = Form("jpg"),
        max_width: int = Form(0), quality: int = Form(85),
        target_kb: int = Form(0), job: str = Form("shrink"),
        user=Depends(get_current_user)):
    from ..everyday import MAX_IMAGE_BYTES, image_tool
    data = await file.read(MAX_IMAGE_BYTES + 1)
    if job == "details":
        # P22-CREATIVE-EVERYDAY: check before sharing (JSON, presence
        # only — hidden values are never returned, photo not stored).
        try:
            return await asyncio.to_thread(photo_details, data)
        except EverydayError as exc:
            raise HTTPException(status_code=422,
                                detail=str(exc)) from exc
    if job == "palette":
        # P21-CREATIVE-EVERYDAY: main colours of the photo (JSON),
        # same stateless upload; the photo is never stored.
        try:
            return await asyncio.to_thread(photo_palette, data)
        except EverydayError as exc:
            raise HTTPException(status_code=422,
                                detail=str(exc)) from exc
    try:
        out, mime, info = await asyncio.to_thread(
            image_tool, data, format, max_width, quality, target_kb)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    ext = {"image/jpeg": "jpg", "image/png": "png",
           "image/webp": "webp"}[mime]
    return Response(
        content=out, media_type=mime,
        headers={
            "Content-Disposition":
                f'attachment; filename="sangam-photo.{ext}"',
            "X-Sangam-Width": str(info["width"]),
            "X-Sangam-Height": str(info["height"]),
            "X-Sangam-Size-Before": str(info["size_before"]),
            "X-Sangam-Size-After": str(info["size_after"]),
            "X-Sangam-Under-Target": "1" if info["under_target"] else "0",
            "Cache-Control": "no-store",
        })
