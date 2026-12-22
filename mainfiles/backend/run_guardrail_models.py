"""run_guardrail_models.py — P38-PERF: the run-guardrail tables, light.

These six tables were defined in ``backend.run_guardrails``
(85 KB), which startup compiled only transitively (team_pipeline
imported its shell classifier at top level) — deferring
team_pipeline would have dropped them from import-time metadata
(184 -> 178 tables). The tables now live here (the habit_models
precedent) and register explicitly in both lists;
``backend.run_guardrails`` re-exports the identical classes.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import UniqueConstraint
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class RunBudget(Base):
    """One spend budget scoped to an agent, a project, or the account.

    ``scope_id`` is the agent id / project id, or "" for the global
    scope. Caps of 0 mean "no cap" on that axis. ``spent_*`` is the
    ledger: accumulated at run close (see ``record_run_spend``), never
    estimated. ``warn_fraction`` (0..1) is the spend ratio that raises
    a warning step; ``hard_stop`` True stops the run at the cap, False
    only warns and keeps going (the warning is still recorded).
    """

    __tablename__ = "run_budgets"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    scope: Mapped[str] = mapped_column(Text)  # agent | project | global
    scope_id: Mapped[str] = mapped_column(Text, default="")
    token_cap: Mapped[int] = mapped_column(default=0)
    cost_cap_usd: Mapped[float] = mapped_column(default=0.0)
    warn_fraction: Mapped[float] = mapped_column(default=0.8)
    hard_stop: Mapped[bool] = mapped_column(default=True)
    spent_tokens: Mapped[int] = mapped_column(default=0)
    spent_cost_usd: Mapped[float] = mapped_column(default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


class BudgetReservation(Base):
    """One in-flight run's worst-case hold against a RunBudget."""

    __tablename__ = "budget_reservations"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    budget_id: Mapped[str] = mapped_column(Text, index=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    reserved_tokens: Mapped[int] = mapped_column(default=0)
    reserved_cost_usd: Mapped[float] = mapped_column(default=0.0)
    # active -> settled (exactly once); expiry is by created_at,
    # never a status the settler must race.
    status: Mapped[str] = mapped_column(Text, default="active")
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    settled_at: Mapped[datetime | None] = mapped_column(nullable=True)


class RunIdempotencyClaim(Base):
    """One client intent's claim on a new-run entry path (P32)."""

    __tablename__ = "run_idempotency_claims"
    __table_args__ = (
        UniqueConstraint("user_id", "scope", "key_hash",
                         name="uq_run_idempotency_claim"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    scope: Mapped[str] = mapped_column(Text)
    key_hash: Mapped[str] = mapped_column(Text)
    # The run this intent started (automation run / agent run /
    # crew id), once known. Crew claims carry it from the start
    # (the route mints the crew id), so a replay during
    # decomposition already names the crew.
    resource_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    # running -> done | failed (exactly once, conditional update).
    status: Mapped[str] = mapped_column(Text, default="running")
    # The operation's own outcome word (automation status, crew
    # status, delegated status) + a scrubbed plain detail, so a
    # replay can answer truthfully even if the run row itself was
    # later deleted with its parent.
    outcome: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


class ToolCallJournal(Base):
    """One journaled tool call, keyed by an idempotency key.

    ``key`` is ``{run_id}:{tool_call_id}`` — unique per call, so a
    recovery that finds a ``completed`` entry returns the stored
    result instead of re-executing, and a recovery that finds a
    ``started`` entry knows the call may have run and must NOT be
    re-executed blindly. ``args_hash`` is a SHA-256 of the canonical
    arguments JSON (never the arguments themselves — no secret
    material in the journal).
    """

    __tablename__ = "tool_call_journal"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    run_id: Mapped[str] = mapped_column(Text, index=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    tool: Mapped[str] = mapped_column(Text)
    args_hash: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(Text, default="started")
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)


class RunResumeLink(Base):
    """One resume edge: ``new_run_id`` was started as the resume of
    ``old_run_id``. The old run is never mutated back to live; its
    steps stay as the checkpoint the new run started from."""

    __tablename__ = "run_resume_links"

    new_run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    old_run_id: Mapped[str] = mapped_column(Text, index=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))


class RunTrigger(Base):
    """One scheduled routine trigger.

    ``kind`` is cron (fires on a schedule), webhook (fires on an
    authenticated POST) or api (fires on an authenticated manual
    call). ``target_kind`` is ``automation`` (run an existing
    Automation via ``execute_automation``) or ``agent_task`` (run an
    inline agent task from ``config_json``). ``enabled`` defaults to
    False — a trigger never fires until the user turns it on, and the
    scheduler itself is env-gated off by default, so there are no
    silent background runs. ``webhook_token_hash`` stores only the
    hash; the raw token is returned once at creation.
    """

    __tablename__ = "run_triggers"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)  # cron | webhook | api
    target_kind: Mapped[str] = mapped_column(Text, default="automation")
    target_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    cron_expr: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    concurrency_policy: Mapped[str] = mapped_column(Text, default="skip")
    catchup_policy: Mapped[str] = mapped_column(Text, default="skip")
    webhook_token_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_fired_at: Mapped[datetime | None] = mapped_column(nullable=True)
    next_fire_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
