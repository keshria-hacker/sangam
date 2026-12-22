"""deep_research_models.py — P40-PERF: the deep_research tables, light.

These 2 table(s) were defined in ``backend.research.deep_research``
(81 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.research.deep_research`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from ..tolerant_types import TolerantString as String  # FIX4-REL
from ..tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base
from ..tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from ..tolerant_types import TolerantInteger as Integer  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC)


class ResearchJob(Base):
    """One deep-research run. Tables live here, following the Batch 4
    precedent: importing the route module registers this table."""

    __tablename__ = "research_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    notebook_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    question: Mapped[str] = mapped_column(Text)
    breadth: Mapped[int] = mapped_column(Integer, default=4)
    depth: Mapped[int] = mapped_column(Integer, default=2)
    word_budget: Mapped[int] = mapped_column(Integer, default=2000)
    # P3-40: depth dial + domain scope. ``depth_mode`` is one of
    # speed/balanced/deep (see research.depth_widgets.DEPTH_MODES);
    # ``domains_json`` is the domain allow-list (empty = all web).
    # New columns — no Alembic revision by the worker; the
    # coordinator adds it (live path is startup ``create_all``).
    depth_mode: Mapped[str] = mapped_column(String(16), default="balanced")
    domains_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(16), default="planned")
    plan_json: Mapped[str] = mapped_column(Text, default="[]")
    queries_json: Mapped[str] = mapped_column(Text, default="[]")
    sources_json: Mapped[str] = mapped_column(Text, default="[]")
    learnings_json: Mapped[str] = mapped_column(Text, default="[]")
    report_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    citations_json: Mapped[str] = mapped_column(Text, default="[]")
    # SG-0301 (D-RV-3): one {level, sufficient, sources, words, reason}
    # entry per round searched, so the sufficiency-gated depth loop is
    # inspectable after the run instead of only acted on.
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class ResearchRunLedger(Base):
    """P3-8: one row per research job holding the pipeline-upgrade
    metadata. A NEW table (not new columns on ResearchJob); the
    Alembic revision ``eb6226b27b00`` mirrors it (the live path is
    still startup ``create_all``). Every column is a JSON blob; a job
    with no ledger row (created before P3-8, or a failed run)
    degrades to the pre-P3-8 shape."""

    __tablename__ = "research_run_ledger"

    job_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    mode: Mapped[str] = mapped_column(String(16), default="standard")
    planner: Mapped[str] = mapped_column(String(16), default="template")
    sub_questions_json: Mapped[str] = mapped_column(Text, default="[]")
    sections_json: Mapped[str] = mapped_column(Text, default="[]")
    cost_json: Mapped[str] = mapped_column(Text, default="{}")
    filter_json: Mapped[str] = mapped_column(Text, default="{}")
    claims_json: Mapped[str] = mapped_column(Text, default="[]")
    deep_tree_json: Mapped[str] = mapped_column(Text, default="[]")
    resume_json: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
