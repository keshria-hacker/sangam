"""undo_journal_models.py — P48-UNDO: the undo journal table, light.

One row per reversible action Sangam took (agent tool or the user's
own click): what happened in plain words, and the inverse payload
that puts the previous state back for real — previous setting value,
previous note/document/workflow snapshot, a deleted thing's full
snapshot (soft-delete: the row goes, the journal keeps the way
back), or a file's pre-write snapshot. The engine in
``backend.undo_journal`` owns scrubbing, recording and exactly-once
undo; this module only holds the table so registration at startup
stays cheap (the telling_models / P47 precedent).
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import Index
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:16]


def _now() -> datetime:
    # Naive UTC, the house convention for stored instants.
    return datetime.now(UTC).replace(tzinfo=None)


class UndoJournalEntry(Base):
    """One reversible action. ``payload_json`` is the inverse
    operation, secret-scrubbed before it is stored (never a key,
    token, password or share secret). ``status`` moves
    pending -> undoing (the exactly-once claim) -> undone; a failed
    restore returns to pending with ``error`` in plain words."""

    __tablename__ = "undo_journal"
    __table_args__ = (
        Index("ix_undo_journal_user_status", "user_id", "status"),
        Index("ix_undo_journal_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True,
                                    default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    # The tool or route that acted: set_setting, delete_note, ...
    action: Mapped[str] = mapped_column(String(64), index=True)
    # Manifest surface id where the action lives (settings, ...).
    surface: Mapped[str] = mapped_column(String(32), default="")
    # Plain words for the person: "Deleted note 'Shopping'".
    label: Mapped[str] = mapped_column(String(200), default="")
    # setting_restore | note_delete | note_restore |
    # artifact_delete | artifact_restore | workflow_delete |
    # workflow_restore | automation_restore | file_restore
    inverse_kind: Mapped[str] = mapped_column(String(32))
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    # pending | undoing | undone
    status: Mapped[str] = mapped_column(String(16), default="pending",
                                        index=True)
    # agent | user | api — who took the original action.
    actor: Mapped[str] = mapped_column(String(16), default="agent")
    # tool | api — how the undo was asked for.
    undone_via: Mapped[str] = mapped_column(String(16), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # FIX3-CHAT: claim/transition time, so an undo orphaned by a dead
    # process (stuck "undoing") can be recovered instead of lost.
    updated_at: Mapped[datetime | None] = mapped_column(DateTime,
                                                       nullable=True)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime,
                                                       nullable=True)
