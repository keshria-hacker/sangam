"""crawl_models.py — P39-PERF: the crawl_job tables, light.

These 3 table(s) were defined in ``backend.crawl_job``
(24 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.crawl_job`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import ForeignKey
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL

DEFAULT_MAX_DEPTH = 2
DEFAULT_MAX_PAGES = 20


def _now() -> datetime:
    return datetime.now(UTC)


class CrawlJob(Base):
    __tablename__ = "crawl_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    seed_url: Mapped[str] = mapped_column(String(512))
    max_depth: Mapped[int] = mapped_column(Integer, default=DEFAULT_MAX_DEPTH)
    max_pages: Mapped[int] = mapped_column(Integer, default=DEFAULT_MAX_PAGES)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    pages_indexed: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CrawlPage(Base):
    __tablename__ = "crawl_pages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(32), ForeignKey("crawl_jobs.id"), index=True)
    url: Mapped[str] = mapped_column(String(512))
    parent_url: Mapped[str] = mapped_column(String(512), default="")
    depth: Mapped[int] = mapped_column(Integer, default=0)
    file_id: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CrawlResumeState(Base):
    """P3-8: persisted crawl frontier for one crawl job. A NEW table
    (mirrored by Alembic revision ``eb6226b27b00`` — see
    ResearchRunLedger). When a crawl ends cancelled or
    page-budget-exhausted with frontier left, the route saves the
    state here; a resume re-runs the SAME job row from the saved
    frontier instead of restarting, and no page is re-fetched (the
    visited set is restored)."""

    __tablename__ = "crawl_resume_states"

    job_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    frontier_json: Mapped[str] = mapped_column(Text, default="[]")
    visited_json: Mapped[str] = mapped_column(Text, default="[]")
    pages_json: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
