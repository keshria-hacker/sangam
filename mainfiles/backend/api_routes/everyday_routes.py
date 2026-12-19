"""api_routes/everyday_routes.py — P17-CAPABILITY everyday tools.

PDF merge/split/rotate/shrink, JSON/CSV/XML tidy+check, password
maker, bill splitter (all stateless: processed in memory, never
stored) and owner-scoped habits. Focus timer and QR are client-side
in the Calendar page. No AI, no network.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta

from fastapi import Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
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
from .common import router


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
    kind: str = Field(max_length=8)
    action: str = Field(max_length=16)
    text: str = Field(default="", max_length=2_100_000)


@router.post("/everyday/format")
async def everyday_format(payload: FormatIn,
                          user=Depends(get_current_user)):
    return await asyncio.to_thread(
        format_data, payload.kind, payload.action, payload.text)


class PasswordIn(BaseModel):
    length: int = Field(default=16, ge=1, le=512)
    lower: bool = True
    upper: bool = True
    digits: bool = True
    symbols: bool = True
    avoid_ambiguous: bool = False


@router.post("/everyday/password")
async def everyday_password(payload: PasswordIn,
                            user=Depends(get_current_user)):
    try:
        return make_password(
            length=payload.length, lower=payload.lower, upper=payload.upper,
            digits=payload.digits, symbols=payload.symbols,
            avoid_ambiguous=payload.avoid_ambiguous)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class SplitIn(BaseModel):
    people: list = Field(default_factory=list, max_length=60)
    expenses: list = Field(default_factory=list, max_length=220)
    currency: str = Field(default="INR", max_length=8)


@router.post("/everyday/split")
async def everyday_split(payload: SplitIn, user=Depends(get_current_user)):
    try:
        return split_expenses(payload.people, payload.expenses,
                              payload.currency)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------- habits
class HabitIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class CheckIn(BaseModel):
    day: str | None = Field(default=None, max_length=10)


async def _owned_habit(db: AsyncSession, habit_id: str, user_id: str) -> Habit:
    habit = await db.get(Habit, habit_id)
    if habit is None or habit.user_id != user_id:
        raise HTTPException(status_code=404, detail="Habit not found")
    return habit


async def _habit_days(db: AsyncSession, habit_ids: list[str]) -> dict:
    days: dict[str, set] = {hid: set() for hid in habit_ids}
    if not habit_ids:
        return days
    rows = (await db.execute(select(
        HabitCheckin.habit_id, HabitCheckin.day).where(
        HabitCheckin.habit_id.in_(habit_ids)))).all()
    for habit_id, day in rows:
        days[habit_id].add(day)
    return days


@router.get("/everyday/habits")
async def list_habits(db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    habits = (await db.execute(select(Habit).where(
        Habit.user_id == user.id).order_by(Habit.created_at)
        .limit(100))).scalars().all()
    days = await _habit_days(db, [h.id for h in habits])
    today = datetime.now(UTC).date()
    return {"habits": [habit_out(h, days[h.id], today) for h in habits]}


@router.post("/everyday/habits", status_code=201)
async def create_habit(payload: HabitIn, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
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
async def check_habit(habit_id: str, payload: CheckIn,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    habit = await _owned_habit(db, habit_id, user.id)
    today = datetime.now(UTC).date()
    if payload.day:
        try:
            day = date.fromisoformat(payload.day)
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="day must look like 2026-12-14") from exc
        if day > today or day < today - timedelta(days=366):
            raise HTTPException(
                status_code=422,
                detail="You can only tick today or a day in the past year.")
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
    days = (await _habit_days(db, [habit.id]))[habit.id]
    return {"habit": habit_out(habit, days, today)}


@router.delete("/everyday/habits/{habit_id}")
async def delete_habit(habit_id: str, db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    habit = await _owned_habit(db, habit_id, user.id)
    await db.execute(delete(HabitCheckin).where(
        HabitCheckin.habit_id == habit.id))
    await db.delete(habit)
    await db.commit()
    return {"ok": True}


# ------------------------------------------- P18-EVERYDAY depth
class MoneyIn(BaseModel):
    action: str = Field(max_length=16)
    amount: float = 0
    rate_percent: float = 0
    months: int = Field(default=12, ge=-1, le=10000)
    rate: float = 0
    from_currency: str = Field(default="", max_length=8)
    to_currency: str = Field(default="", max_length=8)


@router.post("/everyday/money")
async def everyday_money(payload: MoneyIn, user=Depends(get_current_user)):
    from ..everyday import money_tool
    try:
        return money_tool(payload.action, payload.amount,
                          payload.rate_percent, payload.months,
                          payload.rate, payload.from_currency,
                          payload.to_currency)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class DatesIn(BaseModel):
    action: str = Field(max_length=16)
    start: str = Field(default="", max_length=10)
    end: str = Field(default="", max_length=10)
    days: int = 0
    weeks: int = 0
    months: int = 0
    years: int = 0


@router.post("/everyday/dates")
async def everyday_dates(payload: DatesIn, user=Depends(get_current_user)):
    from ..everyday import date_tool
    try:
        return date_tool(payload.action, payload.start, payload.end,
                         payload.days, payload.weeks, payload.months,
                         payload.years)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class TextIn(BaseModel):
    action: str = Field(max_length=16)
    text: str = Field(default="", max_length=2_100_000)
    mode: str = Field(default="", max_length=16)
    # P20-CREATIVE-EVERYDAY: second text for the compare job.
    other: str = Field(default="", max_length=2_100_000)


@router.post("/everyday/text")
async def everyday_text(payload: TextIn, user=Depends(get_current_user)):
    from ..everyday import text_tool
    try:
        return await asyncio.to_thread(
            text_tool, payload.action, payload.text, payload.mode,
            payload.other)
    except EverydayError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class ColourIn(BaseModel):
    colour: str = Field(max_length=40)
    background: str = Field(default="#ffffff", max_length=40)


@router.post("/everyday/colour")
async def everyday_colour(payload: ColourIn,
                          user=Depends(get_current_user)):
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
