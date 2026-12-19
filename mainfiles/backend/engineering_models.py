"""engineering_models.py — P40-PERF: the engineering_pipeline tables, light.

These 2 table(s) were defined in ``backend.engineering_pipeline``
(10 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.engineering_pipeline`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Column, ForeignKey, Index
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL


class EngineeringPipeline(Base):
    """P5-C: scoped per account. ``user_id`` is NULL for pipelines
    created before scoping (legacy rows stay readable by every
    account, the single-owner-legacy precedent — no guessed owners,
    no bulk backfill); every pipeline created now is stamped with
    its owner and visible only to that account."""

    __tablename__ = "engineering_pipelines"

    id = Column(String, primary_key=True)
    user_id = Column(String(64), index=True, default=None)
    title = Column(String, nullable=False)
    goal = Column(Text, nullable=False, default="")
    current_stage = Column(String, nullable=False, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class EngineeringStage(Base):
    __tablename__ = "engineering_stages"
    # FIX17-SPEED: stages are always read per pipeline in position
    # order; the table had no index (20,000-row probe: SCAN + temp
    # B-tree ~18 ms -> SEARCH ~0.08 ms).
    __table_args__ = (
        Index("ix_engineering_stages_pipeline_position",
              "pipeline_id", "position"),
    )

    id = Column(String, primary_key=True)
    pipeline_id = Column(String, ForeignKey("engineering_pipelines.id"), nullable=False)
    stage = Column(String, nullable=False)
    artifact = Column(Text, nullable=False, default="")
    verdict = Column(String, nullable=True)
    source = Column(String, nullable=False, default="user")  # user|team|handoff
    position = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
