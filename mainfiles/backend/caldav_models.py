"""caldav_models.py — P40-PERF: the caldav_sync tables, light.

These 2 table(s) were defined in ``backend.caldav_sync``
(18 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.caldav_sync`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey, LargeBinary, UniqueConstraint
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .security import decrypt_field
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class CalDavAccount(Base):
    __tablename__ = "caldav_accounts"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120), default="CalDAV")
    collection_url: Mapped[str] = mapped_column(String(500))
    username: Mapped[str] = mapped_column(String(200))
    password_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    def password(self) -> str:
        return decrypt_field(self.password_encrypted)


class CalDavLink(Base):
    """Mapping local event <-> remote object; survives local delete as
    a tombstone (event_id NULL) so the next sync DELETEs remotely."""
    __tablename__ = "caldav_links"
    __table_args__ = (UniqueConstraint("account_id", "href",
                                       name="uq_caldav_links_account_href"),)

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("caldav_accounts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    event_id: Mapped[str | None] = mapped_column(String(12), nullable=True, index=True)
    href: Mapped[str] = mapped_column(String(1000))
    etag: Mapped[str] = mapped_column(String(300), default="")
    # Hash of the local ICS last synced; detects local edits.
    local_hash: Mapped[str] = mapped_column(String(64), default="")
