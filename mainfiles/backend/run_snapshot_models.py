"""run_snapshot_models.py — P40-PERF: the run_file_snapshots tables, light.

These 1 table(s) were defined in ``backend.run_file_snapshots``
(19 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.run_file_snapshots`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import LargeBinary, UniqueConstraint
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


class RunFileSnapshot(Base):
    """One file's pre-run state for one run.

    ``content`` is the file's exact pre-run bytes (null when the file
    did not exist before the run, or when it was over the cap).
    ``existed`` + ``content`` decide the restore action: existed with
    bytes → write them back (or recreate the file); not existed →
    delete the file the run created. ``git_head`` is the workspace
    HEAD at snapshot time when the workspace is a git repo, else null
    — informational only, never a restore input.
    """

    __tablename__ = "run_file_snapshots"
    __table_args__ = (UniqueConstraint("run_id", "path", name="uq_run_file_snapshot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(Text, index=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    path: Mapped[str] = mapped_column(Text)  # workspace-relative, posix
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    existed: Mapped[bool] = mapped_column(Boolean, default=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    too_large: Mapped[bool] = mapped_column(Boolean, default=False)
    git_head: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
