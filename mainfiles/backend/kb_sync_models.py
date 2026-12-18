"""kb_sync_models.py — P41-PERF: the kb_sync tables, light.

These 2 table(s) were defined in ``backend.kb_sync``
(52 KB), so table registration at startup compiled and executed
that whole module before the app could answer — and the lifespan
imported it again for its scheduler/reconcile work. The tables now
live here (the P38/P39/P40-PERF precedent); ``backend.kb_sync``
re-exports the identical classes, so existing importers are
unchanged, and the heavy module loads in the deferred-startup
background task / on first use instead of before first paint.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import ForeignKey, LargeBinary
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC)


class WatchedFolder(Base):
    """One watched folder source, owned by one account.

    The sync-status row lives here: last sync time plus the counts of
    the most recent sync (added / changed / removed / unchanged /
    skipped) and the last error string, so the Knowledge tab can show
    per-source status without a second table.
    """

    __tablename__ = "watched_folders"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    path: Mapped[str] = mapped_column(String(1024))
    enabled: Mapped[bool] = mapped_column(default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_added: Mapped[int] = mapped_column(Integer, default=0)
    last_changed: Mapped[int] = mapped_column(Integer, default=0)
    last_removed: Mapped[int] = mapped_column(Integer, default=0)
    last_unchanged: Mapped[int] = mapped_column(Integer, default=0)
    last_skipped: Mapped[int] = mapped_column(Integer, default=0)
    files_seen: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    # P3-76 (D-P3-76-1): source kind + auto-poll + stale-marking.
    kind: Mapped[str] = mapped_column(String(16), default="folder")
    poll_interval_minutes: Mapped[int] = mapped_column(Integer, default=0)
    stale_count: Mapped[int] = mapped_column(Integer, default=0)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source_ref: Mapped[str] = mapped_column(String(200), default="")
    # P8-CONN-1: GitHub repo-scope sync (branch + path prefix; the
    # optional PAT is Fernet-encrypted, never returned or logged).
    remote_branch: Mapped[str] = mapped_column(String(200), default="")
    remote_path: Mapped[str] = mapped_column(String(512), default="")
    token_encrypted: Mapped[bytes] = mapped_column(LargeBinary, default=b"")


class WatchedFile(Base):
    """Per-file sync state for one watched folder: the hash the last
    successful sync ingested, and the ``UploadedFile`` it produced."""

    __tablename__ = "watched_files"

    source_id: Mapped[str] = mapped_column(
        ForeignKey("watched_folders.id", ondelete="CASCADE"), primary_key=True)
    rel_path: Mapped[str] = mapped_column(String(1024), primary_key=True)
    file_id: Mapped[str] = mapped_column(String(12))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
