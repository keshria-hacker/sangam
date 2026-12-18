"""workflow_models.py — P41-PERF: the workflows table, light.

The ``workflow_versions`` table was defined at the end of
``backend.workflows`` (266 KB, the largest backend module), so table
registration at startup compiled and executed that whole module
before the app could answer — and the lifespan imported it again
for the scheduler/reconcile work. The table now lives here (the
P38/P39/P40-PERF precedent); ``backend.workflows`` re-exports the
identical class, so existing importers are unchanged, and the heavy
module loads in the deferred-startup background task / on first use
instead of before first paint.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL


def _version_id() -> str:
    return uuid.uuid4().hex[:12]


class WorkflowVersion(Base):
    """Previous definition snapshot taken on every update."""

    __tablename__ = "workflow_versions"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_version_id)
    workflow_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    name: Mapped[str] = mapped_column(String(200), default="")
    definition_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC).replace(tzinfo=None))
