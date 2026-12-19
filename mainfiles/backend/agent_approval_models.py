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


async def pending_approvals_etag(db, user_id: str) -> str:
    """Validator for the pending-approval polls (FIX46-D).

    The strip (15 s fallback + live-event refresh) and the Runs
    inbox built the whole payload to earn their 304: SQL
    json_extract over every pending row's args_json (200 x 50 KB
    in the bench: ~44-76 ms and ~0.4 MB peak per unchanged
    tick). Fingerprint light columns instead — id/run/tool/
    created_at/run title, never args_json. A new approval, a
    decision (the row leaves the pending set) or a title change
    is a different validator and answers the full body in the
    same response; args_json itself is written once at creation
    and no writer edits it in place (transitions touch only
    status/reason/decided_at, none of which the payload shows
    for a pending row).
    """
    from sqlalchemy import desc, select

    from .conditional_json import light_fingerprint_etag
    from .models import AgentRun

    rows = (await db.execute(
        select(AgentApproval.id, AgentApproval.run_id,
               AgentApproval.tool, AgentApproval.created_at,
               AgentRun.title)
        .join(AgentRun, AgentRun.id == AgentApproval.run_id)
        .where(AgentApproval.status == "pending",
               AgentRun.user_id == user_id)
        .order_by(desc(AgentApproval.created_at),
                  AgentApproval.id))).all()
    return light_fingerprint_etag(
        [value for row in rows for value in row])
