"""hook_models.py — P40-PERF: the hook_monitor tables, light.

These 1 table(s) were defined in ``backend.hook_monitor``
(17 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.hook_monitor`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC)


class HookApprovalRow(Base):
    """Durable row for one queued external-agent approval (lan_pairing
    pattern: the row is the fallback a fresh process hydrates from).
    No secrets are stored here — only capped previews."""

    __tablename__ = "hook_approvals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(128), default="")
    agent: Mapped[str] = mapped_column(String(64), default="")
    tool: Mapped[str] = mapped_column(String(128), default="")
    command_preview: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="pending")
    decision: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
