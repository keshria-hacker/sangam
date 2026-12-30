"""observation_models.py — P40-PERF: the observations tables, light.

These 1 table(s) were defined in ``backend.memory.observations``
(10 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.memory.observations`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from ..tolerant_types import TolerantString as String  # FIX4-REL
from ..tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base
from ..tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from ..tolerant_types import TolerantInteger as Integer  # FIX3-REL
from ..tolerant_types import TolerantFloat as Float  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC)


class Observation(Base):
    """A consolidated, evidence-backed belief. Tables live here (not
    models.py), following the Batch 4 precedent in memory/graph.py:
    importing the route module registers this table."""

    __tablename__ = "observations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="fact")
    claim: Mapped[str] = mapped_column(Text)
    claim_norm: Mapped[str] = mapped_column(Text, index=True)
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    refinement_history_json: Mapped[str] = mapped_column(Text, default="[]")
    proof_count: Mapped[int] = mapped_column(Integer, default=0)
    strength: Mapped[float] = mapped_column(Float, default=0.5)
    status: Mapped[str] = mapped_column(String(16), default="open")
    superseded_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
