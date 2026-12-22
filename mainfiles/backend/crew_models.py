"""crew_models.py — P41-PERF: the crew tables, light.

These 1 table(s) were defined in ``backend.crew``
(50 KB), so table registration at startup compiled and executed
that whole module before the app could answer — and the lifespan
imported it again for its scheduler/reconcile work. The tables now
live here (the P38/P39/P40-PERF precedent); ``backend.crew``
re-exports the identical classes, so existing importers are
unchanged, and the heavy module loads in the deferred-startup
background task / on first use instead of before first paint.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class CrewRun(Base):
    """One crew run: the coordinator's plan, workers, and merge.

    ``workers_json`` is the whole worker list (each worker: id, index,
    subtask, run_id, worktree {path, rel, branch, name}, status, result,
    error, tokens, cost_usd, diff {files, diff, truncated}, review_notes,
    reruns, previous_results). Workers are never queried independently —
    always via their crew — so a JSON list is the right shape, not a
    second table.
    """

    __tablename__ = "crew_runs"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    coordinator_run_id: Mapped[str] = mapped_column(Text, index=True)
    repo: Mapped[str] = mapped_column(Text)
    task: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="running")
    workers_json: Mapped[str] = mapped_column(Text, default="[]")
    synthesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    synthesis_source: Mapped[str] = mapped_column(Text, default="")
    tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    token_budget: Mapped[int] = mapped_column(default=0)
    cost_budget_usd: Mapped[float] = mapped_column(default=0.0)
    decomposition: Mapped[str] = mapped_column(Text, default="explicit")
    keep_worktrees: Mapped[bool] = mapped_column(default=False)
    partial: Mapped[bool] = mapped_column(default=False)
    partial_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))

    def workers(self) -> list[dict]:
        try:
            parsed = json.loads(self.workers_json or "[]")
        except (ValueError, TypeError, RecursionError):
            return []
        # P41-STRESS corrupt sweep: a list of non-dicts used to
        # crash every consumer doing worker.get(...).
        if not isinstance(parsed, list):
            return []
        return [w for w in parsed if isinstance(w, dict)]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "coordinator_run_id": self.coordinator_run_id,
            "repo": self.repo,
            "task": self.task,
            "status": self.status,
            "workers": self.workers(),
            "synthesis": self.synthesis,
            "synthesis_source": self.synthesis_source,
            "tokens": self.tokens,
            "cost_usd": self.cost_usd,
            "token_budget": self.token_budget,
            "cost_budget_usd": self.cost_budget_usd,
            "decomposition": self.decomposition,
            "keep_worktrees": self.keep_worktrees,
            "partial": self.partial,
            "partial_reason": self.partial_reason,
            "error": self.error,
            "created_at": (self.created_at.isoformat()
                           if self.created_at else None),
            "updated_at": (self.updated_at.isoformat()
                           if self.updated_at else None),
        }
