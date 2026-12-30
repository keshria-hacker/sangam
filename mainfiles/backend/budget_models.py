"""budget_models.py — P39-PERF: the budgets tables, light.

These 2 table(s) were defined in ``backend.budgets``
(33 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.budgets`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey, Index
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL
from .tolerant_types import TolerantFloat as Float  # FIX3-REL


class AccountBudget(Base):
    """One account's budget policy (absent row = no budget)."""

    __tablename__ = "account_budgets"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    daily_soft_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    daily_hard_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    monthly_soft_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    monthly_hard_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    on_hard_cap: Mapped[str] = mapped_column(String(16), default="refuse")
    unknown_price: Mapped[str] = mapped_column(String(16), default="allow")
    # {"<provider>": {"daily_hard_usd": x, "monthly_hard_usd": y}}
    per_provider_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # {"<model id>": {"daily_hard_usd": x, "monthly_hard_usd": y}}
    per_model_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


class UsageLedgerEntry(Base):
    """One recorded model/media call for one account. No content."""

    __tablename__ = "usage_ledger"
    __table_args__ = (
        Index("ix_usage_ledger_user_created", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True,
                                   default=lambda: uuid.uuid4().hex)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    modality: Mapped[str] = mapped_column(String(16), index=True)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cached_input_tokens: Mapped[int | None] = mapped_column(
        Integer, nullable=True)
    # None = price unknown (honest), never a fabricated rate.
    estimated_cost_usd: Mapped[float | None] = mapped_column(
        Float, nullable=True)
    # Worst-case estimate made before the call (estimate vs actual).
    worst_case_cost_usd: Mapped[float | None] = mapped_column(
        Float, nullable=True)
    # Input price at record time, so cache savings can be measured.
    input_price_per_token_usd: Mapped[float | None] = mapped_column(
        Float, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_category: Mapped[str | None] = mapped_column(
        String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), index=True)
