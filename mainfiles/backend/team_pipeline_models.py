"""team_pipeline_models.py — P38-PERF: the team-pipeline tables, light.

These five tables were defined in ``backend.team_pipeline``
(47 KB, pulling the teams/run-guardrails web), so table
registration at startup compiled and executed that whole module
before the app could answer — even though its route modules are
lazy and every other importer is call-time. The tables now live
here (the habit_models precedent); ``backend.team_pipeline``
re-exports the identical classes.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


def _new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


class TeamVerdict(Base):
    """One structured reviewer verdict, first-class (D-P65-2)."""

    __tablename__ = "team_verdicts"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: _new_id("tv-"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    run_ref: Mapped[str] = mapped_column(String(32), index=True)
    stage: Mapped[str] = mapped_column(String(32), default="verify")
    reviewer_role: Mapped[str] = mapped_column(String(64), default="reviewer")
    verdict: Mapped[str] = mapped_column(String(16))
    findings_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))

class TeamGoalArtifact(Base):
    """One durable goal/checkpoint/evidence artifact (D-P65-4)."""

    __tablename__ = "team_goal_artifacts"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: _new_id("tga-"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    run_ref: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    goal: Mapped[str] = mapped_column(Text, default="")
    checkpoints_json: Mapped[str] = mapped_column(Text, default="[]")
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))

class TeamLookoutScan(Base):
    """One stored pre-flight scan (D-P65-5). The briefing text is
    never stored — only its hash ref and the redacted signals."""

    __tablename__ = "team_lookout_scans"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: _new_id("tls-"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    briefing_ref: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))
    signals_json: Mapped[str] = mapped_column(Text, default="[]")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))

class TeamSkillProposal(Base):
    """One skill-extraction proposal (D-P65-5: proposed, never installed)."""

    __tablename__ = "team_skill_proposals"

    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=lambda: _new_id("tsp-"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    run_ref: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(64))
    scope: Mapped[str] = mapped_column(Text, default="")
    trigger: Mapped[str] = mapped_column(Text, default="")
    pattern: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="proposed")
    skill_draft: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))

class TeamPipelineRun(Base):
    """The pipeline-mode run record: fix-loop count + bound + terminal
    status, carried here (not on ``AgentRun`` — that table gains no
    columns in-batch, so the run record for a team run is this row
    joined by run id)."""

    __tablename__ = "team_pipeline_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32), default="team-pipeline")
    status: Mapped[str] = mapped_column(String(16), default="running")
    fix_iterations: Mapped[int] = mapped_column(default=0)
    fix_bound: Mapped[int] = mapped_column(default=3)
    unmet_goals_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
