"""quality_loop_models.py — P39-PERF: the quality_loop tables, light.

These 3 table(s) were defined in ``backend.quality_loop``
(25 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.quality_loop`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


class QualityCriteria(Base):
    """One version of the per-capability eval criteria a user defined.

    A new row per change (``version`` increments per capability);
    old rows are never updated — the version a score was measured
    against is always recoverable. This is a criteria set, not an
    eval task (``eval_tasks`` are single evaluation jobs).
    """

    __tablename__ = "quality_criteria"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    capability: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(default=1)
    criteria_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class QualityDataset(Base):
    """One version of a versioned eval dataset.

    Append-only: every append batch creates a NEW row with
    ``version + 1`` holding the full entry list (old entries +
    new); an old row is never mutated, so a pinned measurement
    always reads the version it recorded. ``name`` identifies the
    dataset across versions; ``created_from`` records the provenance
    (e.g. ``collect:low-scoring``).
    """

    __tablename__ = "quality_datasets"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    version: Mapped[int] = mapped_column(default=1)
    entries_json: Mapped[str] = mapped_column(Text, default="[]")
    created_from: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class QualityMeasurement(Base):
    """One before/after improve measurement, pinned to a dataset version.

    ``before_json`` / ``after_json`` are the aggregates
    ``score_dataset_entries`` produced for that pinned version; the
    delta is stored with them so the Runs UI shows the delta with
    the version recorded.
    """

    __tablename__ = "quality_measurements"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dataset_name: Mapped[str] = mapped_column(String(120), index=True)
    dataset_version: Mapped[int] = mapped_column(default=1)
    label: Mapped[str] = mapped_column(String(200), default="")
    before_json: Mapped[str] = mapped_column(Text, default="{}")
    after_json: Mapped[str] = mapped_column(Text, default="{}")
    delta: Mapped[float] = mapped_column(default=0.0)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
