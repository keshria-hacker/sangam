"""agent_approval_models.py — FIX16-SPEED: the agent_approvals table, light.

The table was defined in ``backend.hooks`` (19 KB of hook policy,
subprocess stop-checks and response-event redaction), so table
registration at startup compiled and executed that whole module
before the app could answer — although nothing at first paint runs
a hook. The table now lives here (the hook_models / P38-PERF
precedent); ``backend.hooks`` re-exports the identical class, so
existing importers are unchanged.

FIX16-SPEED also adds the (status, run_id) index: the approvals
strip / run board ask "pending approvals for these runs" on every
poll, which was a full scan of a table that grows with every tool
approval ever recorded (seeded 20,000 rows: SCAN ~1.18 ms/query ->
SEARCH ~0.02 ms/query here).
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Index
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantText as Text  # FIX4-REL


class AgentApproval(Base):
    """One durable approval decision for one agent tool call."""

    __tablename__ = "agent_approvals"
    __table_args__ = (
        Index("ix_agent_approvals_status_run", "status", "run_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool: Mapped[str] = mapped_column(Text)
    args_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(Text, default="pending")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    decided_at: Mapped[datetime | None] = mapped_column(nullable=True)
