"""
api_routes/notifications_routes.py — the scheduled-task notification inbox (SG-0647, D-SN-9).

``GET /notifications`` is the inbox: owner-scoped, newest first.
``POST /notifications/{id}/read`` marks one row read.
``POST /notifications/reconcile`` runs the reconciliation path
(``notifications.reconcile_scheduled_notifications``) for the caller.
"""

import hashlib
import json

from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..conditional_json import conditional_json, presented_etags
from ..database import get_db
from ..models import Notification
from ..notifications import reconcile_scheduled_notifications
from ..telling_models import TellingEvent  # noqa: F401 — P47-TELLING table registration at startup
from ..undo_journal_models import UndoJournalEntry  # noqa: F401 — P48-UNDO table registration at startup
from .common import (
    refuse_duplicate_body_keys,
    refuse_unknown_body,
    refuse_unknown_query,
    router,
)


def _note_out(note: Notification) -> dict:
    return {
        "id": note.id,
        "kind": note.kind,
        "title": note.title,
        "body": note.body,
        "source_type": note.source_type,
        "source_id": note.source_id,
        "run_id": note.run_id,
        "read": note.read,
        "created_at": note.created_at.isoformat() if note.created_at else None,
    }


@router.get("/notifications")
async def list_notifications(unread_only: bool = False, limit: int = 50,
                             offset: int = 0,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user),
                             request: Request = None):
    """List the caller's scheduled-task notifications, newest first.

    FIX2-PERF: reopening the bell re-downloaded the whole inbox
    (50 rows) even when nothing changed; the answer now revalidates
    by ETag (304/0 B unchanged, full body in the same response when
    anything changed — freshness unchanged, P40 pattern)."""
    # RAJ judge: a misspelt query key (?limt=) was ignored and
    # the default page returned, unlike the lane-E neighbours.
    if request is not None:
        refuse_unknown_query(
            request, {"unread_only", "limit", "offset"},
            "That detail is not understood — reload the page "
            "and try again.")
    if limit < 1 or offset < 0:  # RAK-E/RAL-E: plain refusal
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 notification at a time, "
                   "from the beginning of the list or later.")
    limit = min(limit, 200)
    offset = min(offset, 100_000_000)
    where = [Notification.user_id == user.id]
    if unread_only:
        where.append(Notification.read.is_(False))
    # RAK-E: state the exact total beside the page. RAL-E: the
    # total counted read mail too, so the unread page claimed
    # more waiting; count the filtered list, and offset pages
    # to the tail the has_more promised.
    total = await db.scalar(select(func.count(Notification.id))
                            .where(*where)) or 0
    # FIX43-D: fingerprint first (background-turns precedent) — an
    # unchanged bell reopen hauled every body (50 x 2,000 chars),
    # built and hashed the whole payload just to earn its 304
    # (bench: 56 ms, 436 KB peak per unchanged poll). Title/body
    # are immutable after recording (only ``read`` flips), so id +
    # every shown field + body length decides the payload. A
    # changed poll loads the shown columns only (dedup_key and
    # user_id never ride the list).
    etag = None
    if request is not None:
        light = (await db.execute(select(
            Notification.id, Notification.kind, Notification.title,
            func.length(func.coalesce(Notification.body, "")),
            Notification.source_type, Notification.source_id,
            Notification.run_id, Notification.read,
            Notification.created_at).where(*where)
            .order_by(desc(Notification.created_at),
                      desc(Notification.id))
            .limit(limit).offset(offset))).all()
        fingerprint = json.dumps(
            [total, limit, offset, unread_only] + [[value.isoformat() if hasattr(value, "isoformat")
              else value for value in row] for row in light],
            ensure_ascii=False, separators=(",", ":"), default=str)
        etag = '"' + hashlib.sha256(
            fingerprint.encode()).hexdigest()[:32] + '"'
        presented = presented_etags(request)
        if etag in presented or "*" in presented:
            return Response(status_code=304, headers={
                "ETag": etag, "Cache-Control": "private, no-cache"})
    rows = (await db.execute(select(
        Notification.id, Notification.kind, Notification.title,
        Notification.body, Notification.source_type,
        Notification.source_id, Notification.run_id,
        Notification.read, Notification.created_at).where(*where)
        .order_by(desc(Notification.created_at),
                  desc(Notification.id))
        .limit(limit).offset(offset))).all()
    return conditional_json(
        request, {"notifications": [_note_out(r) for r in rows],
                  "total": total,
                  "has_more": offset + len(rows) < total,
                  "limit": limit, "offset": offset},
        etag=etag)


@router.post("/notifications/{note_id}/read")
async def read_notification(request: Request, note_id: str, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Mark one of the caller's notifications read."""
    # RAK-E: junk body keys were ignored and this ran anyway.
    await refuse_unknown_body(request, set(), "That notification detail is not accepted here — nothing was marked read.")
    note = await db.get(Notification, note_id)
    if not note or note.user_id != user.id:
        raise HTTPException(
            status_code=404,
            detail="That notification could not be found. "
                   "It may have been deleted. Refresh "
                   "the list and try again.")
    note.read = True
    await db.commit()
    return {"ok": True, "id": note.id}


@router.post("/notifications/reconcile")
async def reconcile_notifications(request: Request, db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Backfill notifications for the caller's runs that have none.

    The retry path for the delivery guarantee (D-SN-10): terminal
    workflow runs and pre-batch automation runs without a notification
    get one, under the same dedup keys, so re-running is a no-op.
    """
    # RAK-E: junk body keys were ignored and this ran anyway.
    await refuse_unknown_body(request, set(), "That detail is not accepted here — nothing was changed.")
    result = await reconcile_scheduled_notifications(db, user.id)
    return {"ok": True, **result}


# ---------------------------------------------------------------------------
# P47-TELLING: proactive telling (REQ-C-V5 / REQ-I-16). Same eager
# router as the inbox: the calm strip polls GET /telling, next open
# POSTs /telling/collect first so fresh approvals/reminders/calendar/
# budget tellings are queued deterministically (no model).
# ---------------------------------------------------------------------------

from pydantic import BaseModel as _BaseModel  # noqa: E402
from pydantic import ConfigDict as _ConfigDict  # noqa: E402
from pydantic import Field as _Field  # noqa: E402
from pydantic import StrictBool  # noqa: E402


class _TellingSettingsIn(_BaseModel):
    # RAK-E: a misspelt key was silently dropped (ack-all
    # acknowledged everything; run_aftr queued tonight).
    model_config = _ConfigDict(extra="forbid")

    settings: dict


class _TellingAckAllIn(_BaseModel):
    # RAK-E: a misspelt key was silently dropped (ack-all
    # acknowledged everything; run_aftr queued tonight).
    model_config = _ConfigDict(extra="forbid")

    importance: str | None = None


class _TellingSpokenIn(_BaseModel):
    # RAK-E: a misspelt key was silently dropped (ack-all
    # acknowledged everything; run_aftr queued tonight).
    model_config = _ConfigDict(extra="forbid")

    # FIX20-BACKEND: bounded like every other list input; the
    # digest's own speak batch fits far inside this.
    event_ids: list[str] = _Field(max_length=1000)


@router.get("/telling")
async def telling_digest(db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user),
                         request: Request = None):
    """What Sangam wants to tell you now: needs-you + info digest,
    quiet-hours held count, and the one sentence to speak (if any).

    P48-UI41: the strip polls this every 60 s forever, so an
    unchanged digest revalidates by ETag (304, no body — the P40
    pattern). While a speak sentence is pending the full body
    still answers every poll, so a failed voice attempt retries
    exactly as before instead of being 304'd away.
    """
    if request is not None:  # RAK-E: misspelt key ignored
        refuse_unknown_query(
            request, set(),
            "That detail is not understood — reload the page "
            "and try again.")
    from ..telling import digest, digest_fingerprint, load_prefs  # noqa: PLC0415, TID252 — lazy: telling engine loads on first poll

    # FIX23-SPEED: fingerprint from light columns first — an
    # unchanged poll answers 304 without hydrating/scrubbing/
    # serialising the whole queue to earn it. A pending speak
    # sentence still answers the full body every poll.
    prefs = blob = None
    etag = None
    if request is not None:
        prefs, blob = await load_prefs(db, user.id)
        etag, speakable = await digest_fingerprint(
            db, user.id, prefs, blob)
        presented = presented_etags(request)
        if not speakable and (etag in presented or "*" in presented):
            return Response(status_code=304, headers={
                "ETag": etag, "Cache-Control": "private, no-cache"})
    payload = await digest(db, user_id=user.id, prefs=prefs, blob=blob)
    await db.commit()  # shown_count bookkeeping
    if (payload.get("speak") or {}).get("text"):
        return payload
    if request is not None:
        # Suite Y1: the validator must describe THIS representation
        # (fresh_count included via shown_count in the fingerprint).
        # Handing out the post-marking etag made two different
        # payloads (fresh 5, then fresh 0) share one validator.
        return conditional_json(request, payload, etag=etag)
    return conditional_json(request, payload)


@router.post("/telling/collect")
async def telling_collect(request: Request, db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Next-open scan: queue fresh tellings from approvals, due
    reminders, calendar-soon, budget and unread notifications, run
    the one re-tell escalation, then return the digest."""
    # RAK-E: junk body keys were ignored and this ran anyway.
    await refuse_unknown_body(request, set(), "That detail is not accepted here — nothing was collected.")
    from ..telling import collect_sources, digest

    counts = await collect_sources(db, user_id=user.id)
    payload = await digest(db, user_id=user.id)
    await db.commit()
    return {"ok": True, "collected": counts, **payload}


@router.get("/telling/what-needs-me")
async def telling_what_needs_me(request: Request,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    refuse_unknown_query(  # RAK-E: misspelt key was ignored
        request, set(),
        "That detail is not understood — reload the page "
        "and try again.")
    """Plain-words digest: approvals + failures + reminders +
    deadlines. The no-model path behind "Sangam, what needs me?"."""
    from ..telling import what_needs_me

    payload = await what_needs_me(db, user_id=user.id)
    await db.commit()
    return payload


@router.post("/telling/{event_id}/ack")
async def telling_ack(request: Request, event_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Acknowledge one telling ("Got it"). Owner-scoped, idempotent."""
    # RAK-E: junk body keys were ignored and this ran anyway.
    await refuse_unknown_body(request, set(), "That detail is not accepted here — nothing was acknowledged.")
    from ..telling import acknowledge, event_out

    event = await acknowledge(db, user_id=user.id, event_id=event_id, via="strip")
    if event is None:
        raise HTTPException(
            status_code=404,
            detail="That message from Sangam could not "
                   "be found. It may already have been "
                   "dismissed. Refresh and try again.")
    await db.commit()
    return {"ok": True, "event": event_out(event)}


@router.post("/telling/ack-all")
async def telling_ack_all(request: Request, payload: _TellingAckAllIn,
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

    """Acknowledge every pending telling (or one importance, e.g.
    dismissing the calm info digest without touching needs-you)."""
    from ..telling import IMPORTANCE, acknowledge_all

    if payload.importance is not None and payload.importance not in IMPORTANCE:
        raise HTTPException(
            status_code=422,
            detail="That importance level is not "
                   "available here. Choose info, "
                   "needs-you or urgent, then try again.")
    count = await acknowledge_all(
        db, user_id=user.id, via="digest", importance=payload.importance)
    await db.commit()
    return {"ok": True, "acknowledged": count}


@router.post("/telling/spoken")
async def telling_spoken(request: Request, payload: _TellingSpokenIn,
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

    """Mark tellings as spoken so Sangam never says the same thing
    twice (the one escalation re-tell resets this)."""
    from ..telling import mark_spoken

    count = await mark_spoken(db, user_id=user.id, event_ids=payload.event_ids)
    await db.commit()
    return {"ok": True, "marked": count}


@router.get("/telling/settings")
async def telling_settings(request: Request,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    refuse_unknown_query(  # RAK-E: misspelt key was ignored
        request, set(),
        "That detail is not understood — reload the page "
        "and try again.")
    from ..telling import SOURCE_LABELS, load_prefs

    prefs, _blob = await load_prefs(db, user.id)
    return {"settings": prefs, "source_labels": SOURCE_LABELS}


@router.put("/telling/settings")
async def telling_settings_put(request: Request, payload: _TellingSettingsIn,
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

    """Quiet hours, per-source toggles, spoken-urgent opt-in."""
    from ..telling import save_prefs

    try:
        prefs = await save_prefs(db, user.id, payload.settings)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"ok": True, "settings": prefs}


# ---------------------------------------------------------------------------
# P48-UNDO: the persistent undo journal (REQ-C §7/§10). Same eager
# router as the inbox/telling: the chat card's Undo button POSTs
# /undo/{id}; list + undo-last serve a history view and "undo that".
# Owner-scoped; exactly once; plain-words errors.
# ---------------------------------------------------------------------------

@router.get("/undo")
async def undo_list(request: Request, limit: int = 50,
                    offset: int = 0, pending_only: bool = True,
                    db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    """Recent journal entries, newest first (no payloads)."""
    # RAJ-E: a misspelt query key was ignored, so this
    # read/delete silently widened, cut or ran anyway.
    refuse_unknown_query(
        request, {"limit", "offset", "pending_only"},
        "That detail is not understood — reload the page and try again.")

    if limit < 1 or offset < 0:  # RAK-E/RAL-E: plain refusal
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 undo entry at a time, "
                   "from the beginning of the list or later.")
    offset = min(offset, 100_000_000)
    from ..undo_journal import RETENTION_NOTE, list_entries
    from ..undo_journal_models import UndoJournalEntry

    # RAK-E: the page cap cut older entries silently; state
    # the exact total beside the page.
    where = [UndoJournalEntry.user_id == user.id]
    if pending_only:
        where.append(UndoJournalEntry.status == "pending")
    total = await db.scalar(
        select(func.count(UndoJournalEntry.id)).where(*where)) or 0
    entries = await list_entries(db, user.id, limit=limit,
                                 offset=offset,
                                 pending_only=pending_only)
    # P49-UNDO: pruning is stated, never silent. RAL-E: offset
    # reaches the tail has_more promised.
    return {"entries": entries, "count": len(entries),
            "total": total,
            "has_more": offset + len(entries) < total,
            "limit": min(limit, 200), "offset": offset,
            "retention": RETENTION_NOTE}


@router.post("/undo/last")
async def undo_last(request: Request,
                    db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Undo the most recent pending action."""
    # RAJ-E: unknown keys were ignored and the one undo ran
    # anyway; refuse before consuming it.
    await refuse_unknown_body(
        request, set(),
        "That undo detail is not accepted here — nothing was "
        "undone.")
    from ..undo_journal import UndoError, \
        apply_restored_setting_effects, undo_entry

    try:
        result = await undo_entry(db, user.id, None, via="api")
    except UndoError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    if result.get("setting_key"):
        await apply_restored_setting_effects(user.id,
                                             result["setting_key"])
    return result


@router.post("/undo/{entry_id}")
async def undo_one(entry_id: str, request: Request,
                   db: AsyncSession = Depends(get_db),
                   user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    """Undo one journal entry by id (the card Undo button)."""
    # RAJ-E: unknown keys were ignored and the one undo ran
    # anyway; refuse before consuming it.
    await refuse_unknown_body(
        request, set(),
        "That undo detail is not accepted here — nothing was "
        "undone.")
    from ..undo_journal import UndoError, \
        apply_restored_setting_effects, undo_entry

    try:
        result = await undo_entry(db, user.id, entry_id, via="api")
    except UndoError as exc:
        # Not found / another account's entry reads as 404-shaped
        # plain words; already-undone and conflicts as 409.
        status = 404 if "not found" in str(exc) else 409
        raise HTTPException(status_code=status,
                            detail=str(exc)) from None
    if result.get("setting_key"):
        await apply_restored_setting_effects(user.id,
                                             result["setting_key"])
    return result
# P48-NIGHT: overnight queue + morning report (REQ-I). Same eager
# router as telling: queue pinned tasks for tonight inside explicit
# caps, run due items, read the morning report. Queueing here is the
# user himself approving the envelope for that item.
# ---------------------------------------------------------------------------

from ..night_models import NightItem as _NightItem  # noqa: E402,F401 — table registration


class _NightQueueIn(_BaseModel):
    # RAK-E: a misspelt key was silently dropped (ack-all
    # acknowledged everything; run_aftr queued tonight).
    model_config = _ConfigDict(extra="forbid")

    kind: str = "agent"
    title: str
    task: str = ""
    model: str = ""
    # RAL-E: Any, not float — pydantic turned true into a
    # $1.00 cap and "0.5" into $0.50 before queue_item's
    # wrong-shape refusal could see them.
    budget_usd_cap: object = None
    run_after: str | None = None
    dedupe_key: str = ""


class _NightRunDueIn(_BaseModel):
    # RAK-E: a misspelt key was silently dropped (ack-all
    # acknowledged everything; run_aftr queued tonight).
    model_config = _ConfigDict(extra="forbid")

    force: StrictBool = False  # FIX49-B


class _NightSettingsIn(_BaseModel):
    # RAK-E: a misspelt key was silently dropped (ack-all
    # acknowledged everything; run_aftr queued tonight).
    model_config = _ConfigDict(extra="forbid")

    settings: dict


@router.post("/night/queue")
async def night_queue(request: Request, payload: _NightQueueIn,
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

    """Queue one task for tonight. Agent tasks need an explicit
    budget cap; deterministic kinds (briefing/backup/chat) spend
    nothing. Nothing runs until its time, inside the caps."""
    from ..night import item_out, queue_item, scheduler_enabled_async

    try:
        item, created = await queue_item(
            db, user_id=user.id, kind=payload.kind, title=payload.title,
            task=payload.task, model=payload.model,
            budget_usd_cap=payload.budget_usd_cap,
            run_after=payload.run_after, dedupe_key=payload.dedupe_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    await db.commit()
    sched = await scheduler_enabled_async(db)
    return {"ok": True, "created": created, "item": item_out(item),
            "scheduler_enabled": sched,
            "note": ("Queued for tonight inside your caps."
                     if sched else
                     "Queued. Scheduled runs are off, so it runs "
                     "when you press run-due while Sangam is open — "
                     "or turn scheduled runs on in Automations.")}


@router.get("/night/queue")
async def night_queue_list(request: Request, night_date: str = "",
                           limit: int = 50, offset: int = 0,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    refuse_unknown_query(  # RAK-E: ?limt= silently widened
        request, {"night_date", "limit", "offset"},
        "That detail is not understood — reload the page "
        "and try again.")
    if limit < 1 or offset < 0:  # RAK-E/RAL-E: plain refusal
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 night task at a time, "
                   "from the beginning of the list or later.")
    offset = min(offset, 100_000_000)
    from ..night import item_out, list_items, scheduler_enabled_async
    from ..night_models import NightItem

    # RAK-E: the page cap cut older items silently; state total.
    where = [NightItem.user_id == user.id]
    if night_date:
        where.append(NightItem.night_date == night_date)
    total = await db.scalar(select(func.count(NightItem.id))
                            .where(*where)) or 0
    items = await list_items(db, user_id=user.id, night_date=night_date,
                             limit=limit, offset=offset)
    return {"items": [item_out(i) for i in items],
            "total": total,
            "has_more": offset + len(items) < total,
            "limit": min(limit, 200), "offset": offset,
            "scheduler_enabled": await scheduler_enabled_async(db)}


@router.post("/night/queue/{item_id}/cancel")
async def night_queue_cancel(request: Request, item_id: str,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    # RAK-E: an unknown query key (?confirm=false) was
    # ignored and this still acted; refuse before any effect.
    refuse_unknown_query(
        request, set(),
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")

    # RAK-E: junk body keys were ignored and this ran anyway.
    await refuse_unknown_body(
        request, set(),
        "That detail is not accepted here — nothing was cancelled.")
    from ..night import cancel_item, item_out

    item = await cancel_item(db, user_id=user.id, item_id=item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Night task not found")
    await db.commit()
    # FIX20-BACKEND: a task that had just started (or already
    # finished) answered ok, and the screen toasted "Cancelled —
    # it will not run tonight" for work that still ran/spent.
    # The Jarvis cancel tool already says this plainly; the
    # route now matches. Already-cancelled stays idempotent.
    if item.status == "running":
        raise HTTPException(
            status_code=409,
            detail="That night task is already running, so it "
                   "cannot be cancelled from here. It will "
                   "finish inside its cap and the morning "
                   "report will say what happened.")
    if item.status != "cancelled":
        raise HTTPException(
            status_code=409,
            detail="That night task already finished, so there "
                   "is nothing to cancel.")
    return {"ok": True, "item": item_out(item)}


@router.post("/night/run-due")
async def night_run_due(request: Request, payload: _NightRunDueIn | None = None,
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

    """Run the caller's due night tasks now (the scheduler tick does
    the same when enabled). ``force`` = he is present and wants due
    items started outside quiet hours; caps still apply."""
    from ..night import run_due

    result = await run_due(db, user_id=user.id,
                           force=bool(payload and payload.force))
    return {"ok": True, **result}


@router.get("/night/report")
async def night_report(request: Request, night_date: str = "",
                       db: AsyncSession = Depends(get_db),
                       user=Depends(get_current_user)):
    refuse_unknown_query(  # RAK-E: misspelt key was ignored
        request, {"night_date"},
        "That detail is not understood — reload the page "
        "and try again.")
    """The morning report: done / failed / needs-you for one night
    (default the most recent night with tasks)."""
    from ..night import morning_report

    try:
        payload = await morning_report(db, user_id=user.id,
                                       night_date=night_date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    await db.commit()
    return {"ok": True, "report": payload}


@router.get("/night/settings")
async def night_settings(request: Request,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    refuse_unknown_query(  # RAK-E: misspelt key was ignored
        request, set(),
        "That detail is not understood — reload the page "
        "and try again.")
    from ..night import load_prefs, scheduler_enabled_async

    prefs, _blob = await load_prefs(db, user.id)
    return {"settings": prefs, "scheduler_enabled": await scheduler_enabled_async(db)}


@router.put("/night/settings")
async def night_settings_put(request: Request, payload: _NightSettingsIn,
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

    """Night envelope caps: on/off, max tasks a night, per-item and
    per-night budget ceilings."""
    from ..night import save_prefs

    try:
        prefs = await save_prefs(db, user.id, payload.settings)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"ok": True, "settings": prefs}


@router.get("/night/suggestions")
async def night_suggestions(request: Request,
                            lookback_days: int = 21, limit: int = 6,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    refuse_unknown_query(  # RAK-E: ?limt= silently widened
        request, {"lookback_days", "limit"},
        "That detail is not understood — reload the page "
        "and try again.")
    if limit < 1 or lookback_days < 1:
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 suggestion and look back "
                   "at least 1 day.")
    """P49-NIGHT idea mining: ranked suggestions from his open
    tasks/goals/notes/chat marker lines. Read-only — nothing is
    queued or spent until he confirms one via POST /night/queue
    with an explicit budget cap he typed."""
    from ..night import scheduler_enabled_async
    from ..night_mining import mine_suggestions

    result = await mine_suggestions(
        db, user_id=user.id, lookback_days=lookback_days, limit=limit)
    return {"ok": True, **result,
            "scheduler_enabled": await scheduler_enabled_async(db)}
