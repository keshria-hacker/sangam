"""eval_suite_models.py — P39-PERF: the eval_suites tables, light.

These 6 table(s) were defined in ``backend.eval_suites``
(26 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.eval_suites`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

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


class EvalSuite(Base):
    __tablename__ = "eval_suites"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    persona: Mapped[str] = mapped_column(String(80), default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    improvement_mode: Mapped[str] = mapped_column(String(8), default="full")
    baseline_run_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalSuiteCase(Base):
    __tablename__ = "eval_suite_cases"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    suite_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    prompt: Mapped[str] = mapped_column(Text)
    system: Mapped[str] = mapped_column(Text, default="")
    expected: Mapped[str] = mapped_column(Text, default="")
    scorers_json: Mapped[str] = mapped_column(Text, default="[]")
    tags_json: Mapped[str] = mapped_column(Text, default="[]")
    source: Mapped[str] = mapped_column(String(32), default="manual")
    pass_threshold: Mapped[float] = mapped_column(Float, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalSuiteRun(Base):
    __tablename__ = "eval_suite_runs"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    suite_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    suite_version: Mapped[int] = mapped_column(Integer, default=1)
    cases_hash: Mapped[str] = mapped_column(String(64), default="")
    variant_label: Mapped[str] = mapped_column(String(80), default="")
    system_override: Mapped[str] = mapped_column(Text, default="")
    models_json: Mapped[str] = mapped_column(Text, default="[]")
    judge_model: Mapped[str] = mapped_column(String(200), default="")
    kind: Mapped[str] = mapped_column(String(16), default="model")  # model|offline
    summary_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalSuiteResult(Base):
    __tablename__ = "eval_suite_results"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    run_id: Mapped[str] = mapped_column(String(12), index=True)
    suite_id: Mapped[str] = mapped_column(String(12), index=True)
    case_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(200), default="")
    reply: Mapped[str] = mapped_column(Text, default="")
    score: Mapped[float] = mapped_column(Float, default=0.0)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    checks_json: Mapped[str] = mapped_column(Text, default="[]")
    tags_json: Mapped[str] = mapped_column(Text, default="[]")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    human_label: Mapped[str | None] = mapped_column(String(8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalSuiteGate(Base):
    __tablename__ = "eval_suite_gates"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    suite_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    baseline_run_id: Mapped[str] = mapped_column(String(12))
    candidate_run_id: Mapped[str] = mapped_column(String(12))
    verdict: Mapped[str] = mapped_column(String(8))  # pass|fail
    detail_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalSuiteProposal(Base):
    __tablename__ = "eval_suite_proposals"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    suite_id: Mapped[str] = mapped_column(String(12), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    prompt_id: Mapped[str] = mapped_column(String(12), index=True)
    title: Mapped[str] = mapped_column(String(200))
    rationale: Mapped[str] = mapped_column(Text, default="")
    candidate_text: Mapped[str] = mapped_column(Text)
    prior_text: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(32), default="manual")
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    baseline_run_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    candidate_run_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    gate_verdict: Mapped[str] = mapped_column(String(8), default="")
    override_reason: Mapped[str] = mapped_column(Text, default="")
    snapshot_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
