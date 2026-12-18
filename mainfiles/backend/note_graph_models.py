"""note_graph_models.py — P40-PERF: the note_graph tables, light.

These 1 table(s) were defined in ``backend.note_graph``
(22 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.note_graph`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantString as String  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC)


class NoteLinkIndex(Base):
    """One row per link occurrence in a note. target_note_id NULL
    means dangling (no note with that title exists yet)."""
    __tablename__ = "note_link_index"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    notebook_id: Mapped[str] = mapped_column(String(32), index=True)
    source_note_id: Mapped[str] = mapped_column(String(32), index=True)
    target_title: Mapped[str] = mapped_column(String(200), index=True)
    target_note_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(16))  # wikilink | piped | markdown
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
