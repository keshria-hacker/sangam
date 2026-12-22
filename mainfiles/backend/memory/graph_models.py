"""graph_models.py — P40-PERF: the graph tables, light.

These 3 table(s) were defined in ``backend.memory.graph``
(21 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.memory.graph`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import ForeignKey
from ..tolerant_types import TolerantString as String  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base
from ..tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from ..tolerant_types import TolerantFloat as Float  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC)


class MemoryEntity(Base):
    """A named thing seen in memories / extractions."""
    __tablename__ = "memory_entities"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    kind: Mapped[str] = mapped_column(String(64), default="other")
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=_now)


class MemoryEntityAlias(Base):
    """Alias -> canonical entity. ``alias_norm`` is the lowercased,
    whitespace-collapsed alias; lookups never depend on case."""
    __tablename__ = "memory_entity_aliases"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    entity_id: Mapped[str] = mapped_column(String(32), ForeignKey("memory_entities.id"), index=True)
    alias: Mapped[str] = mapped_column(String(200))
    alias_norm: Mapped[str] = mapped_column(String(200), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class MemoryRelation(Base):
    """A (subject, predicate, object) fact with a validity window."""
    __tablename__ = "memory_relations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    subject: Mapped[str] = mapped_column(String(200), index=True)
    predicate: Mapped[str] = mapped_column(String(128), index=True)
    object: Mapped[str] = mapped_column(String(200))
    valid_from: Mapped[datetime] = mapped_column(DateTime, default=_now)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    superseded_by: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    source_ref: Mapped[str] = mapped_column(String(512), default="")
    # P3-2 (Graphify-style): how the edge was produced — "extracted"
    # (explicit in the source) or "inferred" (resolved/derived by
    # Sangam). Existing rows predate the tag and were read from
    # source text, so "extracted" is the honest backfill.
    provenance: Mapped[str] = mapped_column(String(16), default="extracted")
