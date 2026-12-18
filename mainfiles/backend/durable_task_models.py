"""durable_task_models.py — P41-PERF: the durable_tasks tables, light.

These 1 table(s) were defined in ``backend.durable_tasks``
(21 KB), so table registration at startup compiled and executed
that whole module before the app could answer — and the lifespan
imported it again for its scheduler/reconcile work. The tables now
live here (the P38/P39/P40-PERF precedent); ``backend.durable_tasks``
re-exports the identical classes, so existing importers are
unchanged, and the heavy module loads in the deferred-startup
background task / on first use instead of before first paint.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy import Index
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class DurableTask(Base):
    """One durable queued task (pi-durable task runtime).

    ``payload_json`` is the task input (JSON object); for a
    ``document`` task it also carries ``document_state`` (see
    :func:`save_document_progress`). ``run_id`` links the
    ``AgentRun`` that executed the task, when one did. ``claimed_by``
    is the worker id that holds the claim; a claim is a lease, not
    ownership — ``reconcile_stale_tasks`` returns claims whose
    worker died back to ``queued``. ``next_retry_at`` is null except
    for a failed task awaiting its retry.
    """

    __tablename__ = "durable_tasks"
    # FIX17-SPEED: the worker claim asks (user, status=queued, due)
    # oldest-first and the list asks (user, newest-first); the
    # single-column user/status indexes forced a sort over every
    # task the owner ever queued (payload_json pages included).
    __table_args__ = (
        Index("ix_durable_tasks_user_status_created",
              "user_id", "status", "created_at", "id"),
        Index("ix_durable_tasks_user_created",
              "user_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    kind: Mapped[str] = mapped_column(Text, default="general")
    title: Mapped[str] = mapped_column(Text, default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(Text, default="queued", index=True)
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=3)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    claimed_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))
