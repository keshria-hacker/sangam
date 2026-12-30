"""spec_chain_models.py — P39-PERF: the spec_chain tables, light.

These 4 table(s) were defined in ``backend.spec_chain``
(23 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.spec_chain`` re-exports the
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


class SpecChainArtifact(Base):
    __tablename__ = "spec_chain_artifacts"
    # FIX17-SPEED: artifacts are read per (pipeline, stage) in
    # position order; no index existed.
    __table_args__ = (
        Index("ix_spec_chain_artifacts_pipeline_stage_position",
              "pipeline_id", "stage", "position"),
    )

    id = Column(String, primary_key=True)
    pipeline_id = Column(String, ForeignKey("engineering_pipelines.id"), nullable=False)
    stage = Column(String, nullable=False)
    artifact = Column(Text, nullable=False, default="")
    position = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class PipelineTaskRun(Base):
    """Per-task agent-run ledger: real run, real diff, test evidence.

    A row is written for every task run attempt. The chain may advance
    past implement only when the LATEST row per task has
    test_passed=True. Rows are append-only; a fix round appends a new
    row with a higher ``fix_round`` instead of overwriting history.
    """
    __tablename__ = "pipeline_task_runs"
    # FIX17-SPEED: task runs are read per pipeline in created order;
    # no index existed (diff/test_output text pages scanned whole).
    __table_args__ = (
        Index("ix_pipeline_task_runs_pipeline_created",
              "pipeline_id", "created_at", "id"),
    )

    id = Column(String, primary_key=True)
    pipeline_id = Column(String, ForeignKey("engineering_pipelines.id"), nullable=False)
    task_id = Column(String, nullable=False)
    brief = Column(Text, nullable=False, default="")
    agent_source = Column(String, nullable=False, default="agent")  # agent|mock
    diff = Column(Text, nullable=False, default="")
    test_command = Column(String, nullable=False, default="")
    test_passed = Column(Integer, nullable=False, default=0)  # 0/1
    test_output = Column(Text, nullable=False, default="")
    fix_round = Column(Integer, nullable=False, default=0)
    fresh_context = Column(Integer, nullable=False, default=0)  # 0/1
    error = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class ReviewPackage(Base):
    """BASE/HEAD diff package for two-stage review.

    base_ref hashes the pre-implement snapshot (the tasks artifact);
    head_ref hashes the concatenated per-task diffs. Reviews must
    reference this package id; pasted text alone never satisfies finish.
    """
    __tablename__ = "pipeline_review_packages"
    # FIX17-SPEED: packages are read per pipeline; no index existed.
    __table_args__ = (
        Index("ix_pipeline_review_packages_pipeline_created",
              "pipeline_id", "created_at", "id"),
    )

    id = Column(String, primary_key=True)
    pipeline_id = Column(String, ForeignKey("engineering_pipelines.id"), nullable=False)
    base_ref = Column(String, nullable=False, default="")
    head_ref = Column(String, nullable=False, default="")
    diff = Column(Text, nullable=False, default="")
    fix_rounds = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class ChainReview(Base):
    __tablename__ = "pipeline_chain_reviews"
    # FIX17-SPEED: reviews are read per pipeline; no index existed.
    __table_args__ = (
        Index("ix_pipeline_chain_reviews_pipeline_created",
              "pipeline_id", "created_at", "id"),
    )

    id = Column(String, primary_key=True)
    pipeline_id = Column(String, ForeignKey("engineering_pipelines.id"), nullable=False)
    axis = Column(String, nullable=False)  # spec | quality
    verdict = Column(String, nullable=False)  # pass | fail
    review_package_id = Column(String, nullable=False)
    artifact = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
