"""security_models.py — FIX16-SPEED: the security_* tables, light.

These five tables were defined in ``backend.security_guardrails``
(32 KB of scope checks, download guards and subprocess/docker
runners), so table registration at startup compiled and executed
that whole module before the app could answer — although its route
module is lazy and every other importer is call-time. The tables
now live here (the hook_models / P38-PERF precedent);
``backend.security_guardrails`` re-exports the identical classes,
so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL


def _now() -> datetime:
    return datetime.now(UTC)


class SecurityAllowlistTarget(Base):
    """One user-declared in-scope target: exact host or *.domain."""
    __tablename__ = "security_allowlist_targets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    host_pattern: Mapped[str] = mapped_column(String(255))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SecurityRun(Base):
    """A security run: created PENDING, executed only via approve.

    phase walks Recon -> Vuln-hunter -> Validator -> Reporter as plain
    strings on this row (no separate tabs); browser modes each need
    their own approval flag on this row.
    """
    __tablename__ = "security_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str] = mapped_column(String(512))
    scope: Mapped[str] = mapped_column(Text, default="")
    tool_class: Mapped[str] = mapped_column(String(64), default="recon")
    status: Mapped[str] = mapped_column(String(32), default="pending")
    phase: Mapped[str] = mapped_column(String(32), default="recon")
    isolation: Mapped[str] = mapped_column(String(32), default="")
    isolation_warning: Mapped[str] = mapped_column(Text, default="")
    image_used: Mapped[str] = mapped_column(String(255), default="")
    browser_automation_approved: Mapped[bool] = mapped_column(default=False)
    browser_security_approved: Mapped[bool] = mapped_column(default=False)
    # SG-0655 (D-BR-6): True once a browser invocation on this run was
    # cancelled (stop after the current action, partial results kept).
    # The run itself is never "cancelled" (status is unchanged); this
    # column makes the invocation state queryable from the run record
    # without scanning the audit rows.
    browser_cancelled: Mapped[bool] = mapped_column(default=False)
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SecurityFinding(Base):
    """A finding on a run. Severity is a band derived from CVSS."""
    __tablename__ = "security_findings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("security_runs.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(512))
    severity: Mapped[str] = mapped_column(String(32), default="unknown")
    cvss_score: Mapped[float | None] = mapped_column(default=None)
    owasp_category: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(String(32), default="candidate")
    validation_verdict: Mapped[str] = mapped_column(String(32), default="")
    validation_notes: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[str] = mapped_column(Text, default="")
    patch_diff: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SecurityAudit(Base):
    """Durable audit row for every security action."""
    __tablename__ = "security_audit"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(128))
    summary: Mapped[str] = mapped_column(Text, default="")
    poc_reference: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class SecurityCatalogSetting(Base):
    """Per-user enable/disable override for one catalog entry."""
    __tablename__ = "security_catalog_settings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    entry_name: Mapped[str] = mapped_column(String(64), index=True)
    enabled: Mapped[bool] = mapped_column(default=True)
