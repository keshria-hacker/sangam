"""ledger_models.py — P38-PERF: the ledger tables, light.

These four tables were defined in ``backend.ledgers`` (44 KB of
proof/egress/abstention logic), so table registration at startup
compiled and executed that whole module before the app could
answer — even though its route module is lazy and every other
importer is call-time. The tables now live here (the habit_models
precedent); ``backend.ledgers`` re-exports the identical classes.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class EgressEvent(Base):
    __tablename__ = "egress_events"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    run_kind: Mapped[str] = mapped_column(Text, default="chat")
    run_ref: Mapped[str] = mapped_column(Text, default="", index=True)
    destination_kind: Mapped[str] = mapped_column(Text, default="provider")
    destination_label: Mapped[str] = mapped_column(Text, default="")
    host: Mapped[str] = mapped_column(Text, default="")
    locality: Mapped[str] = mapped_column(Text, default="unknown")
    # JSON {category: {"count": n, "bytes_approx": n}} — metadata only.
    categories_json: Mapped[str] = mapped_column(Text, default="{}")
    bytes_approx: Mapped[int] = mapped_column(default=0)
    redactions_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))

class AbstentionDecision(Base):
    __tablename__ = "abstention_decisions"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    gate: Mapped[str] = mapped_column(Text, index=True)
    subject_ref: Mapped[str] = mapped_column(Text, default="", index=True)
    confidence: Mapped[float] = mapped_column(default=0.0)
    threshold: Mapped[float] = mapped_column(default=0.0)
    acted: Mapped[bool] = mapped_column(default=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    detail_json: Mapped[str] = mapped_column(Text, default="{}")
    # User verdict on whether the decision (act or abstain) was right.
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))

class ImprovementProposal(Base):
    __tablename__ = "improvement_proposals"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(Text, default="trace_mining")
    # JSON {"key", "from", "to"} — a threshold diff.
    change_json: Mapped[str] = mapped_column(Text, default="{}")
    # JSON pinned eval cases: [{"confidence", "outcome"}...]
    eval_cases_json: Mapped[str] = mapped_column(Text, default="[]")
    eval_result_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(Text, default="proposed")
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))

class LedgerState(Base):
    """Applied improvement values the gates read, with the prior value
    kept for exact rollback. One row per (user, key)."""

    __tablename__ = "ledger_state"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, default="null")
    prior_json: Mapped[str] = mapped_column(Text, default="null")
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))
