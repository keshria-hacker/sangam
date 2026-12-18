"""entity_models.py — P40-PERF: the entities tables, light.

These 1 table(s) were defined in ``backend.memory.entities``
(8 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.memory.entities`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from ..tolerant_types import TolerantString as String  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base
from ..tolerant_types import TolerantDateTime as DateTime  # FIX3-REL


class MemoryEntityLink(Base):
    """(memory_id, entity_id) link. Idempotent: one row per pair.

    The reference is soft (no FK): a link survives an entity row
    being removed, the same way ``linked_memory_ids`` in Chroma
    metadata survives a memory being deleted."""

    __tablename__ = "memory_entity_links"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    memory_id: Mapped[str] = mapped_column(String(32), index=True)
    entity_id: Mapped[str] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
