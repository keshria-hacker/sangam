"""run_memory_models.py — P39-PERF: the run_memory tables, light.

These 3 table(s) were defined in ``backend.run_memory``
(35 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.run_memory`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class RunApproach(Base):
    """One successful approach, learned from one completed run."""

    __tablename__ = "run_approaches"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    # Runs carry no project id (AgentRun has none); approaches
    # recorded from a run are project-less unless a caller supplies
    # one. Retrieval filters on it only when given.
    project_id: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    goal: Mapped[str] = mapped_column(Text)
    plan_summary: Mapped[str] = mapped_column(Text, default="")
    what_worked: Mapped[str] = mapped_column(Text, default="")
    # Never empty for a stored approach: an approach with no source
    # run is never shown, and the write path refuses one.
    source_run_id: Mapped[str] = mapped_column(Text)
    # Id of the procedural mirror record in the vector memory
    # (memory/store.py), if the mirror succeeded.
    memory_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    reflector_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )


class RunSummary(Base):
    """The two-level summary of one completed run, stored with it."""

    __tablename__ = "run_summaries"

    run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    goal: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str] = mapped_column(Text, default="done")
    summary_text: Mapped[str] = mapped_column(Text, default="")
    turn_summaries_json: Mapped[str] = mapped_column(Text, default="[]")
    llm_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_source: Mapped[str] = mapped_column(Text, default="extractive")
    reflector_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class ApproachReuse(Base):
    """One reuse of an approach on a later run.

    ``outcome`` stays NULL until that run finishes; the terminal
    outcome is written by ``record_completed_run`` for the reused
    run, whatever it was — a failed reuse counts toward the stale
    flag just as a successful one counts against it.
    """

    __tablename__ = "approach_reuses"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    approach_id: Mapped[str] = mapped_column(Text, index=True)
    run_id: Mapped[str] = mapped_column(Text, index=True)
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
