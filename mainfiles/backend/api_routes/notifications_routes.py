"""
api_routes/notifications_routes.py — the scheduled-task notification inbox (SG-0647, D-SN-9).

``GET /notifications`` is the inbox: owner-scoped, newest first.
``POST /notifications/{id}/read`` marks one row read.
``POST /notifications/reconcile`` runs the reconciliation path
(``notifications.reconcile_scheduled_notifications``) for the caller.
"""
from datetime import UTC, datetime

from fastapi import Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..models import Notification
from ..notifications import reconcile_scheduled_notifications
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
