"""api_routes/life_routes.py — P8-LIFE-1 private life data endpoints.

Owner-scoped manual records (reminders/money/shopping/places/health),
deterministic summary, due-reminder notifications (deduped), a safe
calculator + unit converter widget, and owner JSON export. No
connected accounts, no live feeds, no purchases.
"""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..life_data import KINDS, LifeEntry, convert_unit, entry_out, summarise, validate_entry
from ..models import Notification
from .common import router


class LifeIn(BaseModel):
    kind: str = Field(max_length=16)
    title: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=2000)
    category: str = Field(default="", max_length=60)
    amount: float | None = None
    currency: str = Field(default="", max_length=8)
    due_at: str | None = Field(default=None, max_length=40)
    done: bool = False


class LifePatchIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)
    category: str | None = Field(default=None, max_length=60)
    amount: float | None = None
    currency: str | None = Field(default=None, max_length=8)
    due_at: str | None = Field(default=None, max_length=40)
    done: bool | None = None


def _parse_due(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="due_at must be an ISO date/time") from exc
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


async def _owned(db: AsyncSession, entry_id: str, user_id: str) -> LifeEntry:
    entry = await db.get(LifeEntry, entry_id)
    if entry is None or entry.user_id != user_id:
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


@router.get("/life/entries")
async def list_life_entries(kind: str | None = None, include_done: bool = True,
                            limit: int = 200, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    if kind is not None and kind not in KINDS:
        raise HTTPException(status_code=422, detail=f"kind must be one of {', '.join(KINDS)}")
    query = select(LifeEntry).where(LifeEntry.user_id == user.id)
    if kind:
        query = query.where(LifeEntry.kind == kind)
    if not include_done:
        query = query.where(LifeEntry.done.is_(False))
    rows = (await db.execute(query.order_by(desc(LifeEntry.created_at))
                             .limit(max(1, min(limit, 500))))).scalars().all()
    return {"entries": [entry_out(r) for r in rows]}


@router.post("/life/entries", status_code=201)
async def create_life_entry(payload: LifeIn, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    try:
        kind, title, amount, currency = validate_entry(
            payload.kind, payload.title, payload.amount, payload.currency)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    entry = LifeEntry(user_id=user.id, kind=kind, title=title,
                      note=payload.note.strip(), category=payload.category.strip(),
                      amount=amount, currency=currency,
                      due_at=_parse_due(payload.due_at), done=payload.done)
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return {"entry": entry_out(entry)}


@router.patch("/life/entries/{entry_id}")
async def patch_life_entry(entry_id: str, payload: LifePatchIn,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    entry = await _owned(db, entry_id, user.id)
    if payload.title is not None:
        title = " ".join(payload.title.split())[:200]
        if not title:
            raise HTTPException(status_code=422, detail="title is required")
        entry.title = title
    if payload.note is not None:
        entry.note = payload.note.strip()
    if payload.category is not None:
        entry.category = payload.category.strip()
    if payload.amount is not None or payload.currency is not None:
        try:
            _, _, entry.amount, entry.currency = validate_entry(
                entry.kind, entry.title,
                payload.amount if payload.amount is not None else entry.amount,
                payload.currency if payload.currency is not None else entry.currency)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.due_at is not None:
        entry.due_at = _parse_due(payload.due_at) if payload.due_at else None
    if payload.done is not None:
        entry.done = payload.done
    await db.commit()
    await db.refresh(entry)
    return {"entry": entry_out(entry)}


@router.delete("/life/entries/{entry_id}")
async def delete_life_entry(entry_id: str, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    entry = await _owned(db, entry_id, user.id)
    await db.delete(entry)
    await db.commit()
    return {"ok": True}


@router.get("/life/summary")
async def life_summary(db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    rows = (await db.execute(select(LifeEntry).where(
        LifeEntry.user_id == user.id).limit(2000))).scalars().all()
    return summarise(list(rows))


@router.get("/life/export")
async def life_export(db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    rows = (await db.execute(select(LifeEntry).where(LifeEntry.user_id == user.id)
                             .order_by(LifeEntry.created_at).limit(5000))).scalars().all()
    return {"format": "sangam-life-data", "version": 1,
            "entries": [entry_out(r) for r in rows]}


@router.post("/life/reminders/notify-due")
async def notify_due_reminders(db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """One deduped inbox notification per due reminder per due day."""
    now = datetime.now(UTC).replace(tzinfo=None)
    rows = (await db.execute(select(LifeEntry).where(
        LifeEntry.user_id == user.id, LifeEntry.kind == "reminder",
        LifeEntry.done.is_(False), LifeEntry.due_at.is_not(None),
        LifeEntry.due_at <= now).limit(100))).scalars().all()
    created = 0
    for entry in rows:
        dedup = f"life-reminder:{entry.id}:{entry.due_at.date().isoformat()}"
        exists = await db.scalar(select(Notification.id).where(
            Notification.dedup_key == dedup))
        if exists:
            continue
        db.add(Notification(
            user_id=user.id, dedup_key=dedup, kind="life_reminder",
            title=f"Reminder: {entry.title}",
            body=entry.note or "This reminder is due.",
            source_type="life", source_id=entry.id, read=False))
        created += 1
    if created:
        await db.commit()
    return {"ok": True, "due": len(rows), "notified": created}


class CalcIn(BaseModel):
    expression: str = Field(min_length=1, max_length=200)


@router.post("/life/calculate")
async def life_calculate(payload: CalcIn, user=Depends(get_current_user)):
    """Safe calculator: the workflow restricted-expression evaluator."""
    from ..workflows import WorkflowError, eval_code_expression

    try:
        result = eval_code_expression(payload.expression, {})
    except (WorkflowError, ZeroDivisionError, OverflowError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(result, bool) or not isinstance(result, (int, float)):
        raise HTTPException(status_code=422, detail="expression must give a number")
    return {"expression": payload.expression, "result": result}


class ConvertIn(BaseModel):
    value: float
    from_unit: str = Field(min_length=1, max_length=8)
    to_unit: str = Field(min_length=1, max_length=8)


@router.post("/life/convert")
async def life_convert(payload: ConvertIn, user=Depends(get_current_user)):
    try:
        result = convert_unit(payload.value, payload.from_unit, payload.to_unit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"value": payload.value, "from_unit": payload.from_unit.lower(),
            "to_unit": payload.to_unit.lower(), "result": result}
