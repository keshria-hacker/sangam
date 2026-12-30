"""backup_models.py — P40-PERF: the backup_jobs tables, light.

These 1 table(s) were defined in ``backend.backup_jobs``
(17 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.backup_jobs`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class BackupRun(Base):
    """One backup execution (scheduled or manual), owner-scoped."""

    __tablename__ = "backup_runs"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    automation_id: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    status: Mapped[str] = mapped_column(Text, default="running")  # running|succeeded|failed
    destination: Mapped[str] = mapped_column(Text, default="")
    path: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(default=False)
    verify_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    size_bytes: Mapped[int] = mapped_column(default=0)
    pruned_count: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
