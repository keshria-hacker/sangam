"""api_routes/life_routes.py — P8-LIFE-1 private life data endpoints.

Owner-scoped manual records (reminders/money/shopping/places/health),
deterministic summary, due-reminder notifications (deduped), a safe
calculator + unit converter widget, and owner JSON export. No
connected accounts, no live feeds, no purchases.
"""
from __future__ import annotations

import math
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..life_data import (  # noqa: TID252
    KIND_CHOICES,
    KINDS,
    LifeEntry,
    convert_unit,
    entry_out,
    summarise,
    validate_entry,
)
from .common import (
    refuse_duplicate_body_keys,
    refuse_unknown_body,
    refuse_unknown_query,
    router,
)


class LifeIn(BaseModel):
    # RAG-E: an unknown/misspelt detail ("status") was
    # silently dropped; refuse plainly instead.
    model_config = ConfigDict(extra="forbid")

    # RAZ-E: plain kinds ("hospital appointment", 20)
    # must reach validate_entry, which maps them to the
    # stored kind or refuses plainly; a 16-char cap
    # refused them as a raw field error first.
    kind: str = Field(max_length=32)
    title: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=2000)
    category: str = Field(default="", max_length=60)
    # RAA-E: Any, not float — pydantic turned amount:true into
    # 1.0 before validate_entry's bool refusal could see it.
    # validate_entry answers plainly for every wrong shape.
    amount: Any = None
    # RAT-E: "Indian rupees" (13) must reach validate_entry,
    # which maps it to INR or refuses plainly; an 8-char cap
    # refused it as a raw field error first.
    currency: str = Field(default="", max_length=20)
    due_at: str | None = Field(default=None, max_length=40)
    # RAA-E: done:"yes" silently closed the reminder.
    done: StrictBool = False


class LifePatchIn(BaseModel):
    # RAG-E: a patch "kind" change was ignored with a 200.
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)
    category: str | None = Field(default=None, max_length=60)
    amount: Any = None  # RAA-E: see LifeIn
    currency: str | None = Field(default=None, max_length=20)
    due_at: str | None = Field(default=None, max_length=40)
    done: StrictBool | None = None


def _parse_due(raw: object) -> datetime | None:
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str):
        # RAC-E: a list/dict due date 500'd the whole import.
        raise HTTPException(
            status_code=422,
            detail="That due date/time was not understood — "
                   "try 21 Dec 2026 9:00 am or "
                   "2026-12-21 09:00.")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        # P51B20-B: "21 Dec 2026 9am" is a reminder time a
        # person/model writes; ISO-only refused it as jargon.
        from ..natural_dates import parse_natural_datetime
        parsed = parse_natural_datetime(raw)
        if parsed is None:
            raise HTTPException(
                status_code=422,
                detail="That due date/time was not understood — "
                       "try 21 Dec 2026 9:00 am or "
                       "2026-12-21 09:00.") from None
    # RAC-E: no offset means wall time where Sangam runs (the
    # person's own computer, like instant commands) — storing
    # "9:00 am" as 9am UTC showed/fired it at 2:30pm in India.
    return parsed.astimezone(UTC).replace(tzinfo=None)


async def _owned(db: AsyncSession, entry_id: str, user_id: str) -> LifeEntry:
    entry = await db.get(LifeEntry, entry_id)
    if entry is None or entry.user_id != user_id:
        raise HTTPException(
            status_code=404,
            detail="That entry could not be found. "
                   "It may have been deleted.")
    return entry


_LIFE_SORTS = ("newest", "oldest", "due", "title")


@router.get("/life/entries")
async def list_life_entries(  # noqa: PLR0913, PLR0917 — FastAPI route: query + deps
                            request: Request,
                            kind: str | None = None, include_done: bool = True,
                            q: str = "", sort: str = "newest",
                            limit: int = 200, offset: int = 0,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """P19-EVERYDAY: search (title/note/category, wildcards literal),
    a plain sort choice, and limit/offset paging with an exact total
    — the list used to stop at the newest 100 in the UI with no way
    to reach or even count older entries. Filtering happens in SQL
    before the cap, and id breaks ties so pages never repeat/skip."""
    # RAI-E: a misspelt "?kindd=" silently listed everything.
    refuse_unknown_query(
        request,
        {"kind", "include_done", "q", "sort", "limit", "offset"},
        "That list detail is not understood — reload the list "
        "and try again.")
    # RAN-E: an empty filter is "all" (a picker's empty choice,
    # the RAM-judge reading), not a refusal; surrounding spaces
    # on a real choice still read as that choice.
    kind = (kind or "").strip().lower() or None
    sort = (sort or "").strip().lower() or "newest"
    if kind is not None and kind not in KINDS:
        raise HTTPException(
            status_code=422,
            detail="That kind of life entry is not supported. "
                   f"Choose {KIND_CHOICES}.")  # P51B65-B, P51B113-F
    if sort not in _LIFE_SORTS:
        raise HTTPException(status_code=422,
                            detail="That order is not supported. "
                            "Choose newest first, oldest first, "
                            "soonest due first or title order."
                            )  # P51B65-B, P51B113-F
    if offset < 0:
        raise HTTPException(
            status_code=422,
            detail="That page of the list does not exist. "
                   "Start from the beginning of the list.")
    offset = min(offset, 100_000_000)  # FIX30-BACKEND: SQLite overflow
    needle = q.strip()
    if len(needle) > 200:
        raise HTTPException(status_code=422,
                            detail="That search is too long. "
                                   "Use at most 200 characters.")
    query = select(LifeEntry).where(LifeEntry.user_id == user.id)
    if kind:
        query = query.where(LifeEntry.kind == kind)
    if not include_done:
        query = query.where(LifeEntry.done.is_(False))
    if needle:
        query = query.where(or_(
            LifeEntry.title.icontains(needle, autoescape=True),
            LifeEntry.note.icontains(needle, autoescape=True),
            LifeEntry.category.icontains(needle, autoescape=True)))
    total = await db.scalar(
        query.with_only_columns(func.count())) or 0
    order = {
        "newest": (desc(LifeEntry.created_at), desc(LifeEntry.id)),
        "oldest": (asc(LifeEntry.created_at), asc(LifeEntry.id)),
        # Soonest due first; entries with no due date go last, not first.
        "due": (asc(LifeEntry.due_at.is_(None)), asc(LifeEntry.due_at),
                asc(LifeEntry.id)),
        "title": (asc(func.lower(LifeEntry.title)), asc(LifeEntry.id)),
    }[sort]
    if limit < 1:  # RAD-E: 0 silently became 1; over-cap clamps
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 entry at a time.")
    limit = min(limit, 500)
    rows = (await db.execute(query.order_by(*order)
                             .limit(limit).offset(offset))).scalars().all()
    return {"entries": [entry_out(r) for r in rows], "total": total,
            "has_more": offset + len(rows) < total,
            "limit": limit, "offset": offset}


@router.post("/life/entries", status_code=201)
async def create_life_entry(request: Request, payload: LifeIn, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    # RAL-E: a repeated JSON key kept the last value
    # silently; refuse before any effect.
    await refuse_duplicate_body_keys(
        request,
        "That detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")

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
async def patch_life_entry(request: Request, entry_id: str, payload: LifePatchIn,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    # RAL-E: a repeated JSON key kept the last value
    # silently; refuse before any effect.
    await refuse_duplicate_body_keys(
        request,
        "That detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")

    entry = await _owned(db, entry_id, user.id)
    from ..undo_journal import journal_add, life_snapshot, state_fingerprint
    previous = life_snapshot(entry)
    if payload.title is not None:
        title = " ".join(payload.title.split())[:200]
        if not title:
            raise HTTPException(status_code=422, detail="Write a title first.")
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
    # Round N-D: an edit journals its undo like the delete beside
    # it (a mistyped money amount was permanent). No change, no
    # journal entry.
    journal_entry = None
    if life_snapshot(entry) != previous:
        journal_entry = await journal_add(
            db, user.id, action="edit_life_entry", surface="home",
            label=f"Edited {entry.kind} entry '{previous['title']}'",
            inverse_kind="life_restore",
            payload={"mode": "edit", "entry": previous,
                     "after_fingerprint": state_fingerprint(
                         life_snapshot(entry))},
            actor="user")
    await db.commit()
    await db.refresh(entry)
    out = {"entry": entry_out(entry)}
    if journal_entry is not None:
        out["undo_journal_id"] = journal_entry.id
    return out


@router.delete("/life/entries/{entry_id}")
async def delete_life_entry(entry_id: str, request: Request,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That delete detail is not understood — nothing was deleted.")
    entry = await _owned(db, entry_id, user.id)
    from ..undo_journal import journal_add, life_snapshot
    journal_entry = await journal_add(
        db, user.id, action="delete_life_entry", surface="home",
        label=f"Deleted {entry.kind} entry '{entry.title}'",
        inverse_kind="life_restore",
        payload={"entry": life_snapshot(entry)}, actor="user")
    await db.delete(entry)
    await db.commit()
    out = {"ok": True}
    if journal_entry is not None:
        out["undo_journal_id"] = journal_entry.id
    return out


@router.get("/life/summary")
async def life_summary(request: Request, tz_offset_minutes: int = 0,
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    # RAI-E: a misspelt offset silently summarised in UTC, so
    # "this month" was the wrong month near midnight IST.
    refuse_unknown_query(
        request, {"tz_offset_minutes"},
        "That summary detail is not understood — reload the "
        "page and try again.")
    # G3: minutes east of UTC for the user's device (IST = 330),
    # so "this month" follows their calendar, not UTC's.
    if not -720 <= tz_offset_minutes <= 840:
        raise HTTPException(
            status_code=422,
            detail="That timezone offset was not understood. "
                   "Reload the page and try again.")
    # P19-EVERYDAY: no silent 2,000-row stop — counts and this
    # month's money must stay exact however long the lists get
    # (single-person rows are small; the shown lists stay capped
    # inside summarise, with exact totals beside them).
    # FIX20-SPEED: light columns — summarise reads every field
    # except note, and notes (up to 2,000 chars each) are only
    # shown for the capped lists; fetch those notes in one IN
    # query after summarising (5,000 seeded: ~1.1 s median here).
    rows = (await db.execute(select(
        LifeEntry.id, LifeEntry.kind, LifeEntry.title,
        LifeEntry.category, LifeEntry.amount, LifeEntry.currency,
        LifeEntry.due_at, LifeEntry.done, LifeEntry.created_at,
        LifeEntry.updated_at).where(
        LifeEntry.user_id == user.id))).all()
    entries = [SimpleNamespace(note="", **row._mapping) for row in rows]
    from datetime import timedelta  # noqa: PLC0415

    local_now = datetime.now(UTC).replace(tzinfo=None) \
        + timedelta(minutes=tz_offset_minutes)
    month_start = local_now.replace(
        day=1, hour=0, minute=0, second=0, microsecond=0) \
        - timedelta(minutes=tz_offset_minutes)
    # RAO-E: the local month's end too — next month's money
    # (00:30 IST on the 1st is still this month in UTC) was
    # counted in this month.
    next_month = local_now.replace(
        year=local_now.year + (local_now.month == 12),
        month=local_now.month % 12 + 1, day=1,
        hour=0, minute=0, second=0, microsecond=0)
    month_end = next_month - timedelta(minutes=tz_offset_minutes)
    summary = summarise(entries, month_start=month_start,
                        month_label=local_now.strftime("%Y-%m"),
                        month_end=month_end)
    shown = [item for key in ("overdue_reminders",
                              "due_soon_reminders", "open_shopping")
             for item in summary[key]]
    if shown:
        notes = dict((await db.execute(select(
            LifeEntry.id, LifeEntry.note).where(
            LifeEntry.user_id == user.id,
            LifeEntry.id.in_([item["id"] for item in shown])))).all())
        for item in shown:
            item["note"] = notes.get(item["id"], "")
    return summary


@router.get("/life/export")
async def life_export(request: Request,
                      db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page and try again.")

    # P19-EVERYDAY: the export is the recovery copy, so it is
    # complete (no silent 5,000-row truncation) and states its total.
    rows = (await db.execute(select(LifeEntry).where(LifeEntry.user_id == user.id)
                             .order_by(LifeEntry.created_at,
                                       LifeEntry.id))).scalars().all()
    return {"format": "sangam-life-data", "version": 1,
            "total": len(rows),
            "entries": [entry_out(r) for r in rows]}


def _life_dedup_key(  # noqa: PLR0913, PLR0917 — the dedup identity fields
                    kind, title, note, category, amount, currency,
                    due_at, done):
    return (kind, title, note, category, amount, currency,
            due_at.isoformat() if due_at else None, bool(done))


@router.post("/life/import", status_code=201)
async def life_import(request: Request, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """P19-EVERYDAY: bring an export back (new laptop, restored
    account). Additive only — nothing existing is changed or deleted.
    Rows already present (same kind/title/note/category/amount/
    currency/due/done) are skipped, so importing the same file twice
    never piles up duplicates; unusable rows are skipped and counted
    in plain numbers instead of failing the whole file."""
    # RAL-E: a repeated key in the file kept the last value.
    await refuse_duplicate_body_keys(
        request,
        "That file repeats a detail, so it could not be "
        "read. Export your life data from Sangam first, "
        "then import that file. Nothing was imported.")
    try:
        payload = await request.json()
    except Exception as exc:  # noqa: BLE001 — plain refusal below
        raise HTTPException(status_code=422,
                            detail="That file is not a Sangam "
                                   "life-data file. Export your life "
                                   "data from Sangam first, then "
                                   "import that file.") from exc
    # RAQ-E: the format line with surrounding spaces/case
    # refused as not a Sangam file.
    _format = payload.get("format") if isinstance(payload, dict) \
        else None
    if not isinstance(payload, dict) \
            or not isinstance(_format, str) \
            or _format.strip().lower() != "sangam-life-data" \
            or not isinstance(payload.get("entries"), list):
        raise HTTPException(
            status_code=422,
            detail="That file is not a Sangam life-data file. "
                   "Export your life data from Sangam first, "
                   "then import that file.")
    if payload.get("version") is not None \
            and (isinstance(payload.get("version"), bool)
                 or payload.get("version") != 1):
        raise HTTPException(
            status_code=422,
            detail="That life-data file was made by a "
                   "different version of Sangam. Update "
                   "Sangam first, then import it. Nothing "
                   "was imported.")
    # RAH-E: an unknown top-level detail was silently dropped.
    if set(payload) - {"format", "version", "total", "entries"}:
        raise HTTPException(
            status_code=422,
            detail="That file is not a Sangam life-data file. "
                   "Export your life data from Sangam first, then "
                   "import that file. Nothing was imported.")
    entries = payload["entries"]
    # RAL-E: the export's stated total was ignored, so a cut
    # or padded file imported as if it were whole. A stated
    # total must be the real count; omitted stays welcome.
    if "total" in payload and (
            isinstance(payload["total"], bool)
            or not isinstance(payload["total"], int)
            or payload["total"] != len(entries)):
        raise HTTPException(
            status_code=422,
            detail="That life-data file does not add up — "
                   "its stated count is not the number of "
                   "entries in it, so nothing was imported. "
                   "Export your life data from Sangam first, "
                   "then import that file.")
    if not entries:
        raise HTTPException(
            status_code=422,
            detail="That life-data file is empty, so there "
                   "is nothing to import. Export your life "
                   "data from Sangam first, then import "
                   "that file.")
    if len(entries) > 5000:
        raise HTTPException(
            status_code=422,
            detail="That file has more than 5,000 entries. "
                   "Split it and import it in parts.")
    existing = (await db.execute(select(LifeEntry).where(
        LifeEntry.user_id == user.id))).scalars().all()
    seen = {_life_dedup_key(e.kind, e.title, e.note, e.category, e.amount,
                            e.currency, e.due_at, e.done) for e in existing}
    imported = duplicates = invalid = 0
    for raw in entries:
        if not isinstance(raw, dict):
            invalid += 1
            continue
        # RAH-E: a misspelt row key ("due", a "timezone" beside
        # a naive due_at) imported with the date dropped or
        # read as UTC. Export keys stay welcome; any other key
        # makes the row unreadable, counted plainly.
        if set(raw) - {"id", "kind", "title", "note", "category",
                       "amount", "currency", "due_at", "done",
                       "overdue", "created_at", "updated_at"}:
            invalid += 1
            continue
        try:
            kind, title, amount, currency = validate_entry(
                raw.get("kind"), raw.get("title"), raw.get("amount"),
                raw.get("currency"))
            # RAC-E: notes/categories were silently cut and
            # wrong shapes stringified on import; an unreadable
            # row is counted, never quietly changed.
            note_raw, category_raw = raw.get("note"), raw.get("category")
            if (note_raw is not None and not isinstance(note_raw, str)) \
                    or (category_raw is not None
                        and not isinstance(category_raw, str)):
                raise ValueError("note/category must be text")
            note = (note_raw or "").strip()
            category = (category_raw or "").strip()
            if len(note) > 2000 or len(category) > 60:
                raise ValueError("note/category too long")
            # RAE-E: due_at:false/0 silently imported with the
            # date dropped; a wrong shape is an unreadable row.
            # RAF-E: due_at:"" silently imported with the date
            # dropped, beside the RAE-E false/0 fix.
            if raw.get("due_at") == "" \
                    or raw.get("created_at") == "" \
                    or raw.get("updated_at") == "":
                raise ValueError("empty date")
            # RAL-E: wrong-shape id/overdue imported silently,
            # and updated_at was dropped (reset to created).
            if raw.get("id") is not None \
                    and not isinstance(raw.get("id"), str):
                raise ValueError("id must be text")
            if raw.get("overdue") is not None \
                    and not isinstance(raw.get("overdue"), bool):
                raise ValueError("overdue must be true/false")
            due_at = _parse_due(raw.get("due_at")) \
                if raw.get("due_at") is not None else None
            created_at = _parse_due(raw.get("created_at")) \
                if raw.get("created_at") is not None else None
            updated_at = _parse_due(raw.get("updated_at")) \
                if raw.get("updated_at") is not None else None
            if created_at is not None and updated_at is not None \
                    and updated_at < created_at:
                raise ValueError("updated before created")
        except (ValueError, HTTPException):
            invalid += 1
            continue
        # RAA-E: done:"false" imported as done — the reminder
        # silently closed. A wrong shape is an unreadable row,
        # counted plainly; omitted means still open.
        done = raw.get("done", False)
        if not isinstance(done, bool):
            invalid += 1
            continue
        key = _life_dedup_key(kind, title, note, category, amount,
                              currency, due_at, done)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        entry = LifeEntry(user_id=user.id, kind=kind, title=title, note=note,
                          category=category, amount=amount,
                          currency=currency, due_at=due_at, done=done)
        if created_at is not None:
            # Keep the original date so this month's money stays honest.
            entry.created_at = created_at
            entry.updated_at = updated_at or created_at
        elif updated_at is not None:
            entry.updated_at = updated_at
        db.add(entry)
        imported += 1
    if not imported and not duplicates:
        raise HTTPException(
            status_code=422,
            detail="None of the entries in that file could "
                   "be read, so nothing was imported. Export "
                   "your life data from Sangam first, then "
                   "import that file.")
    if imported:
        await db.commit()
    return {"imported": imported, "skipped_duplicates": duplicates,
            "skipped_invalid": invalid}


@router.post("/life/reminders/notify-due")
async def notify_due_reminders(request: Request,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """One deduped inbox notification per due reminder per due
    day. G3: the every-minute loop runs the same helper for all
    accounts, so this button is now a manual re-check, not the
    only way a due reminder ever tells the user."""
    await refuse_unknown_body(
        request, set(),
        "That reminder detail is not accepted here — no "
        "reminders were sent.")
    from ..life_data import notify_due_life_reminders  # noqa: PLC0415

    out = await notify_due_life_reminders(db, user.id)
    if out["notified"]:
        await db.commit()
    return {"ok": True, **out}


class CalcIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    # P51B114-A: loose on purpose — the handler refuses in
    # plain sentences, never field-name validation words
    # ("Expression is too short...").
    expression: Any = None


@router.post("/life/calculate")
async def life_calculate(request: Request, payload: CalcIn, user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    # RAL-E: a repeated JSON key kept the last value
    # silently; refuse before any effect.
    await refuse_duplicate_body_keys(
        request,
        "That detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")

    """Safe calculator: the workflow restricted-expression evaluator."""
    from ..workflows import WorkflowError, eval_code_expression

    if not isinstance(payload.expression, str) \
            or not payload.expression.strip():
        raise HTTPException(
            status_code=422,
            detail="Write a calculation first, like 2 + 3.")
    if len(payload.expression) > 200:
        raise HTTPException(
            status_code=422,
            detail="That calculation is too long. "
                   "Keep it to at most 200 characters.")
    try:
        # RAP-E: a leading space refused while a trailing
        # one worked; read the plain spelling.
        result = eval_code_expression(
            payload.expression.strip(), {})
    except (WorkflowError, ZeroDivisionError, OverflowError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if isinstance(result, bool) or not isinstance(result, (int, float)):
        raise HTTPException(
            status_code=422,
            detail="That calculation does not give a number. "
                   "Check it and try again.")
    return {"expression": payload.expression.strip(),
            "result": result}


class ConvertIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    # P51B114-A: loose on purpose (see CalcIn) — plain
    # sentences from the handler, no field names, no echo;
    # true/false is not a number to convert (it used to
    # slip through as 1). Full unit names ("kilometre",
    # "fahrenheit", P51B20-B) stay welcome up to 32 letters.
    value: Any = None
    from_unit: Any = None
    to_unit: Any = None


@router.post("/life/convert")
async def life_convert(request: Request, payload: ConvertIn, user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    # RAL-E: a repeated JSON key kept the last value
    # silently; refuse before any effect.
    await refuse_duplicate_body_keys(
        request,
        "That detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")

    value = payload.value
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            value = None
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise HTTPException(status_code=422,
                            detail="Enter a number to convert.")
    for unit in (payload.from_unit, payload.to_unit):
        if not isinstance(unit, str) or not unit.strip():
            raise HTTPException(
                status_code=422,
                detail="Choose both units first — for example, "
                       "kilometres to miles or kilograms to "
                       "pounds.")
        if len(unit.strip()) > 32:
            raise HTTPException(
                status_code=422,
                detail="That unit name is too long. Use a short "
                       "unit name like kilometres, miles or "
                       "kilograms.")
    try:
        result = convert_unit(float(value), payload.from_unit,
                              payload.to_unit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # RAP-E: echo the units plainly, not " km " as typed.
    return {"value": float(value),
            "from_unit": payload.from_unit.strip().lower(),
            "to_unit": payload.to_unit.strip().lower(),
            "result": result}
