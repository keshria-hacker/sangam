"""distribution_models.py — P39-PERF: the distribution tables, light.

These 6 table(s) were defined in ``backend.distribution``
(17 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.distribution`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import Index
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL
from .tolerant_types import TolerantFloat as Float  # FIX3-REL
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC)


class PublishedPage(Base):
    """One revocable public snapshot of an artifact or note."""

    __tablename__ = "published_pages"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # artifact | note
    source_id: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(300), default="")
    content_type: Mapped[str] = mapped_column(String(32), default="text")
    language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    content: Mapped[str] = mapped_column(Text, default="")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    view_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class EmbedWidget(Base):
    """One embeddable chat widget for the owner's own sites."""

    __tablename__ = "embed_widgets"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(100))
    agent_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    pat_id: Mapped[str] = mapped_column(String(64))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    origins_json: Mapped[str] = mapped_column(Text, default="[]")
    daily_message_limit: Mapped[int] = mapped_column(Integer, default=100)
    daily_usd_cap: Mapped[float] = mapped_column(Float, default=1.0)
    max_tokens: Mapped[int] = mapped_column(Integer, default=800)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class EmbedUsage(Base):
    """Per-widget per-day reserved usage (the hard daily bound)."""

    __tablename__ = "embed_usage"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    widget_id: Mapped[str] = mapped_column(String(12), index=True)
    day: Mapped[str] = mapped_column(String(10))  # UTC YYYY-MM-DD
    messages: Mapped[int] = mapped_column(Integer, default=0)
    est_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)

    __table_args__ = (Index("ix_embed_usage_unique", "widget_id", "day", unique=True),)


class EvalDataset(Base):
    """Annotation-derived eval dataset; unapproved until the owner says so."""

    __tablename__ = "annotation_eval_datasets"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120))
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    source_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalCase(Base):
    """One case: the original prompt + what the owner said about the reply."""

    __tablename__ = "annotation_eval_cases"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    dataset_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    prompt: Mapped[str] = mapped_column(Text)
    reference_reply: Mapped[str] = mapped_column(Text, default="")
    correction: Mapped[str] = mapped_column(Text, default="")
    expected_contains: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rating: Mapped[int] = mapped_column(Integer, default=0)  # +1 | -1
    source_kind: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalCaseResult(Base):
    """One scored model run against one annotation case."""

    __tablename__ = "annotation_eval_results"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    case_id: Mapped[str] = mapped_column(String(12), index=True)
    dataset_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(200))
    score: Mapped[float] = mapped_column(Float, default=0.0)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    reply: Mapped[str] = mapped_column(Text, default="")
    checks_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
