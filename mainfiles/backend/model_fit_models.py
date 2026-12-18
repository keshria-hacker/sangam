"""model_fit_models.py — P39-PERF: the model_fit tables, light.

These 1 table(s) were defined in ``backend.model_fit``
(46 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.model_fit`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL
from .tolerant_types import TolerantFloat as Float  # FIX3-REL


class ModelBenchmark(Base):
    """One stored benchmark run (Batch 2 precedent: small table in-module)."""

    __tablename__ = "model_benchmarks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    # FIX7-SEC: owner of the run. The stored prompt is the user's
    # words, so list/aggregate reads are owner-scoped; legacy rows
    # (NULL, pre-fix) are hidden rather than shown to everyone —
    # a benchmark is re-runnable, a leaked prompt is not.
    user_id: Mapped[str | None] = mapped_column(
        String(64), index=True, default=None)
    model_id: Mapped[str] = mapped_column(String(256), index=True)
    prompt: Mapped[str] = mapped_column(Text, default="")
    ttft_s: Mapped[float | None] = mapped_column(Float, default=None)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    tok_per_s: Mapped[float] = mapped_column(Float, default=0.0)
    token_source: Mapped[str] = mapped_column(String(32), default="estimated-words")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
