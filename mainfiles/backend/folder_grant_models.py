"""folder_grant_models.py — RZ-A: owner-chosen folder grants, light.

One row per (account, folder): the owner picked a folder on this
computer and said Sangam's file tools may read it, or read and
write it. Revoking keeps the row (``revoked_at`` set) so the
record — and a later re-grant of the same folder — stays one row.
The rules live in ``backend.folder_grants``; this module only
holds the table so registration at startup stays cheap (the
undo_journal_models precedent).
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:16]


def _now() -> datetime:
    # Naive UTC, the house convention for stored instants.
    return datetime.now(UTC).replace(tzinfo=None)


class FolderGrant(Base):
    """One shared folder. ``permission`` is ``read`` or ``write``
    (write includes read). ``path`` is the resolved absolute
    folder on this computer, stored exactly as validated."""

    __tablename__ = "folder_grants"
    __table_args__ = (
        Index("ix_folder_grants_user_path", "user_id", "path",
              unique=True),
        Index("ix_folder_grants_user_revoked", "user_id",
              "revoked_at"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True,
                                    default=_new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    path: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(String(120), default="")
    permission: Mapped[str] = mapped_column(String(8), default="read")
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime,
                                                 default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now)
