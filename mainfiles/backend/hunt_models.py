"""hunt_models.py — P38-PERF: the hunt-campaign tables, light.

These seven tables were defined in ``backend.hunt_campaign``
(36 KB of stage-machine/gate logic), so table registration at
startup compiled and executed that whole module before the app
could answer — even though its only route module is lazy. The
tables now live here (the habit_models precedent);
``backend.hunt_campaign`` re-exports the identical classes.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class HuntCampaign(Base):
    """A durable hunt campaign: scope record + stage machine state."""

    __tablename__ = "hunt_campaigns"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(256))
    scope_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(32), default="active")
    # active | paused | done | needs-human
    current_stage: Mapped[str] = mapped_column(String(32), default="new")
    run_id: Mapped[str] = mapped_column(String(32), default="")
    report_json: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

class HuntCampaignStage(Base):
    """One completed campaign stage (also a run step via append_step)."""

    __tablename__ = "hunt_campaign_stages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    stage: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="done")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

class HuntBrainEndpoint(Base):
    """One in-scope surface in the campaign's persistent brain.

    Identity is (kind, normalized identifier); re-adding an existing
    endpoint returns the existing row, never a duplicate (D-P67-4).
    """

    __tablename__ = "hunt_brain_endpoints"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    identifier: Mapped[str] = mapped_column(String(512))
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

class HuntCampaignFinding(Base):
    """A campaign finding. The findings store stays P3-7's
    ``SecurityFinding`` table (D-P67-3); campaign findings reference
    it by ``duplicate_of`` when they duplicate one, they do not fork
    it. ``status`` is candidate | gated | reportable | duplicate |
    submitted; ``validation_status`` is the P3-14 PoC verdict
    (candidate | validated | unvalidated).
    """

    __tablename__ = "hunt_campaign_findings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(512))
    rule: Mapped[str] = mapped_column(String(128), default="")
    file: Mapped[str] = mapped_column(String(512), default="")
    line: Mapped[int] = mapped_column(default=0)
    severity: Mapped[str] = mapped_column(String(32), default="unknown")
    evidence: Mapped[str] = mapped_column(Text, default="")
    recommendation: Mapped[str] = mapped_column(Text, default="")
    validation_status: Mapped[str] = mapped_column(String(32), default="candidate")
    gate_status: Mapped[str] = mapped_column(String(32), default="untriaged")
    gate_failed_json: Mapped[str] = mapped_column(Text, default="[]")
    # Extra gate inputs the scanner cannot know (privileged-access
    # need, known behaviour, never-submit class, excluded impact):
    # stored JSON, merged into the gate evidence at triage time.
    gate_evidence_json: Mapped[str] = mapped_column(Text, default="{}")
    duplicate_of: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(32), default="candidate")
    cvss_score: Mapped[float | None] = mapped_column(default=None)
    owasp_category: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

class HuntChain(Base):
    """An A->B analytic path over validated findings.

    Chains are never executed: there is no execution path for them
    anywhere in this module (``analytic_only`` is always True and no
    ``execute_chain`` function exists). A chain is only as strong as
    its weakest link — it carries the minimum severity and the
    minimum confidence of its links, stated honestly.
    """

    __tablename__ = "hunt_chains"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    link_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    severity: Mapped[str] = mapped_column(String(32), default="unknown")
    confidence: Mapped[float | None] = mapped_column(default=None)
    analytic_only: Mapped[bool] = mapped_column(default=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

class HuntLearnRecord(Base):
    """One approach + outcome recorded at the campaign's learn stage."""

    __tablename__ = "hunt_learn_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    approach: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str] = mapped_column(String(32), default="")
    run_memory_recorded: Mapped[bool] = mapped_column(default=False)
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

class HuntDryRunPlan(Base):
    """A binding dry-run plan for destructive campaign operations.

    The plan object executed is the plan object shown (D-P67-5):
    execution takes a ``plan_id`` and executes exactly the stored
    operations, in order. Executing without a plan, with a plan from
    another campaign, or with a plan already executed is a 422.
    """

    __tablename__ = "hunt_dry_run_plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    campaign_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("hunt_campaigns.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    operations_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(32), default="planned")
    # planned | executed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    executed_at: Mapped[datetime | None] = mapped_column(default=None)
