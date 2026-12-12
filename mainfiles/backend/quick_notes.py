"""quick_notes.py — P8-GAP-2 quick notes, owner share-note, activity feed.

Plain owner-scoped notes (pin/search). Sharing is opt-in per note: a
random token is shown once, only its SHA-256 hash is stored, it expires
and can be revoked; the public page is read-only escaped text.
Activity feed aggregates the owner's own recent items (chats, notes,
calendar events, egress records) — metadata/titles only, no bodies.
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Boolean, DateTime, Index, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

MAX_TITLE = 200
MAX_BODY = 20000


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class QuickNote(Base):
    __tablename__ = "quick_notes"
    __table_args__ = (Index("ix_quick_notes_user_updated", "user_id", "updated_at"),)

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    share_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    share_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


def note_out(note: QuickNote) -> dict:
    shared = bool(note.share_token_hash and note.share_expires_at
                  and note.share_expires_at > _now())
    return {"id": note.id, "title": note.title, "body": note.body,
            "pinned": bool(note.pinned), "shared": shared,
            "share_expires_at": (note.share_expires_at.isoformat() + "Z"
                                 if shared else None),
            "created_at": note.created_at.isoformat() + "Z" if note.created_at else None,
            "updated_at": note.updated_at.isoformat() + "Z" if note.updated_at else None}


def validate_note(title: object, body: object) -> tuple[str, str]:
    title_s = " ".join(str(title or "").split())[:MAX_TITLE]
    body_s = str(body or "")[:MAX_BODY]
    if not title_s and not body_s.strip():
        raise ValueError("A note needs a title or some text.")
    return title_s or body_s.strip().splitlines()[0][:MAX_TITLE], body_s


def make_share(note: QuickNote, days: int) -> str:
    if not 1 <= days <= 90:
        raise ValueError("Share links last between 1 and 90 days.")
    token = secrets.token_urlsafe(32)
    note.share_token_hash = hashlib.sha256(token.encode()).hexdigest()
    note.share_expires_at = _now() + timedelta(days=days)
    return token


async def note_for_share_token(db, token: str) -> QuickNote | None:
    if not token or len(token) > 200:
        return None
    digest = hashlib.sha256(token.encode()).hexdigest()
    note = await db.scalar(select(QuickNote).where(
        QuickNote.share_token_hash == digest))
    if note is None or not note.share_expires_at or note.share_expires_at <= _now():
        return None
    return note


async def activity_feed(db, user_id: str, limit: int = 30) -> list[dict]:
    """Owner's recent activity, newest first. Titles/metadata only."""
    limit = max(1, min(limit, 100))
    items: list[dict] = []
    notes = (await db.execute(select(QuickNote).where(
        QuickNote.user_id == user_id).order_by(
        QuickNote.updated_at.desc()).limit(limit))).scalars().all()
    items += [{"kind": "note", "title": n.title, "ref": n.id,
               "at": n.updated_at} for n in notes if n.updated_at]
    try:
        from .models import Chat  # noqa: PLC0415 — lazy: models is heavy
        chats = (await db.execute(select(Chat).where(
            Chat.owner_id == user_id).order_by(
            Chat.updated_at.desc()).limit(limit))).scalars().all()
        items += [{"kind": "chat", "title": c.title or "Chat", "ref": c.id,
                   "at": c.updated_at} for c in chats if c.updated_at]
    except Exception:  # noqa: BLE001 — feed degrades per source, never fails
        pass
    try:
        from .calendar_events import CalendarEvent  # noqa: PLC0415
        events = (await db.execute(select(CalendarEvent).where(
            CalendarEvent.user_id == user_id).order_by(
            CalendarEvent.created_at.desc()).limit(limit))).scalars().all()
        items += [{"kind": "calendar", "title": e.title, "ref": e.id,
                   "at": e.created_at} for e in events if e.created_at]
    except Exception:  # noqa: BLE001
        pass
    try:
        from .ledgers import EgressEvent  # noqa: PLC0415
        rows = (await db.execute(select(EgressEvent).where(
            EgressEvent.user_id == user_id).order_by(
            EgressEvent.created_at.desc()).limit(limit))).scalars().all()
        for r in rows:
            at = r.created_at.replace(tzinfo=None) if r.created_at else None
            if at:
                items.append({"kind": "egress",
                              "title": f"Data sent: {r.destination_label or r.run_kind}",
                              "ref": r.run_ref, "at": at})
    except Exception:  # noqa: BLE001
        pass
    items.sort(key=lambda i: i["at"], reverse=True)
    return [{**i, "at": i["at"].isoformat() + "Z"} for i in items[:limit]]
