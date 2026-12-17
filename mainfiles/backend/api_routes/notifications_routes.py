"""
api_routes/notifications_routes.py — the scheduled-task notification inbox (SG-0647, D-SN-9).

``GET /notifications`` is the inbox: owner-scoped, newest first.
``POST /notifications/{id}/read`` marks one row read.
``POST /notifications/reconcile`` runs the reconciliation path
(``notifications.reconcile_scheduled_notifications``) for the caller.
"""

from fastapi import Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..models import Notification
from ..notifications import reconcile_scheduled_notifications
from ..telling_models import TellingEvent  # noqa: F401 — P47-TELLING table registration at startup
from ..undo_journal_models import UndoJournalEntry  # noqa: F401 — P48-UNDO table registration at startup
from .common import router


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
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """List the caller's scheduled-task notifications, newest first."""
    limit = max(1, min(int(limit or 50), 200))
    query = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        query = query.where(Notification.read.is_(False))
    rows = (await db.execute(
        query.order_by(desc(Notification.created_at)).limit(limit)
    )).scalars().all()
    return {"notifications": [_note_out(r) for r in rows]}


@router.post("/notifications/{note_id}/read")
async def read_notification(note_id: str, db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Mark one of the caller's notifications read."""
    note = await db.get(Notification, note_id)
    if not note or note.user_id != user.id:
        raise HTTPException(status_code=404, detail="Notification not found")
    note.read = True
    await db.commit()
    return {"ok": True, "id": note.id}


@router.post("/notifications/reconcile")
async def reconcile_notifications(db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    """Backfill notifications for the caller's runs that have none.

    The retry path for the delivery guarantee (D-SN-10): terminal
    workflow runs and pre-batch automation runs without a notification
    get one, under the same dedup keys, so re-running is a no-op.
    """
    result = await reconcile_scheduled_notifications(db, user.id)
    return {"ok": True, **result}


# ---------------------------------------------------------------------------
# P47-TELLING: proactive telling (REQ-C-V5 / REQ-I-16). Same eager
# router as the inbox: the calm strip polls GET /telling, next open
# POSTs /telling/collect first so fresh approvals/reminders/calendar/
# budget tellings are queued deterministically (no model).
# ---------------------------------------------------------------------------

from pydantic import BaseModel as _BaseModel  # noqa: E402


class _TellingSettingsIn(_BaseModel):
    settings: dict


class _TellingAckAllIn(_BaseModel):
    importance: str | None = None


class _TellingSpokenIn(_BaseModel):
    event_ids: list[str]


@router.get("/telling")
async def telling_digest(db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """What Sangam wants to tell you now: needs-you + info digest,
    quiet-hours held count, and the one sentence to speak (if any)."""
    from ..telling import digest

    payload = await digest(db, user_id=user.id)
    await db.commit()  # shown_count bookkeeping
    return payload


@router.post("/telling/collect")
async def telling_collect(db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Next-open scan: queue fresh tellings from approvals, due
    reminders, calendar-soon, budget and unread notifications, run
    the one re-tell escalation, then return the digest."""
    from ..telling import collect_sources, digest

    counts = await collect_sources(db, user_id=user.id)
    payload = await digest(db, user_id=user.id)
    await db.commit()
    return {"ok": True, "collected": counts, **payload}


@router.get("/telling/what-needs-me")
async def telling_what_needs_me(db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Plain-words digest: approvals + failures + reminders +
    deadlines. The no-model path behind "Sangam, what needs me?"."""
    from ..telling import what_needs_me

    payload = await what_needs_me(db, user_id=user.id)
    await db.commit()
    return payload


@router.post("/telling/{event_id}/ack")
async def telling_ack(event_id: str, db: AsyncSession = Depends(get_db),
                      user=Depends(get_current_user)):
    """Acknowledge one telling ("Got it"). Owner-scoped, idempotent."""
    from ..telling import acknowledge, event_out

    event = await acknowledge(db, user_id=user.id, event_id=event_id, via="strip")
    if event is None:
        raise HTTPException(status_code=404, detail="Telling not found")
    await db.commit()
    return {"ok": True, "event": event_out(event)}


@router.post("/telling/ack-all")
async def telling_ack_all(payload: _TellingAckAllIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Acknowledge every pending telling (or one importance, e.g.
    dismissing the calm info digest without touching needs-you)."""
    from ..telling import IMPORTANCE, acknowledge_all

    if payload.importance is not None and payload.importance not in IMPORTANCE:
        raise HTTPException(status_code=422, detail="Unknown importance")
    count = await acknowledge_all(
        db, user_id=user.id, via="digest", importance=payload.importance)
    await db.commit()
    return {"ok": True, "acknowledged": count}


@router.post("/telling/spoken")
async def telling_spoken(payload: _TellingSpokenIn,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """Mark tellings as spoken so Sangam never says the same thing
    twice (the one escalation re-tell resets this)."""
    from ..telling import mark_spoken

    count = await mark_spoken(db, user_id=user.id, event_ids=payload.event_ids)
    await db.commit()
    return {"ok": True, "marked": count}


@router.get("/telling/settings")
async def telling_settings(db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    from ..telling import SOURCE_LABELS, load_prefs

    prefs, _blob = await load_prefs(db, user.id)
    return {"settings": prefs, "source_labels": SOURCE_LABELS}


@router.put("/telling/settings")
async def telling_settings_put(payload: _TellingSettingsIn,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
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
async def undo_list(limit: int = 50, pending_only: bool = True,
                    db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    """Recent journal entries, newest first (no payloads)."""
    from ..undo_journal import list_entries

    entries = await list_entries(db, user.id, limit=limit,
                                 pending_only=pending_only)
    return {"entries": entries, "count": len(entries)}


@router.post("/undo/last")
async def undo_last(db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)):
    """Undo the most recent pending action."""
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
async def undo_one(entry_id: str, db: AsyncSession = Depends(get_db),
                   user=Depends(get_current_user)):
    """Undo one journal entry by id (the card Undo button)."""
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
