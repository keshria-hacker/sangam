"""typed_decision_models.py — P41-PERF: the typed_decisions table, light.

``decision_records`` was defined in ``backend.typed_decisions``
(40 KB) and reached startup only transitively (crew -> code_agent
-> typed_decisions); when P41 deferred crew, the table would have
vanished from startup metadata. It now lives here (the
P38/P39/P40-PERF precedent), registered explicitly in both lists;
``backend.typed_decisions`` re-exports the identical class.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantFloat as Float  # FIX3-REL


class DecisionRecord(Base):
    """One typed decision: question, distribution, threshold, outcome.

    ``probabilities_json`` carries the full distribution INCLUDING
    ``unknown``; ``unknown_probability`` duplicates it so the
    can't-tell mass is queryable without parsing JSON. ``user_verdict``
    is None until the user confirms or corrects the decision — an
    outcome is ``known`` only then, never assumed (scope (f)).
    ``score_value`` is NULL for abstained score decisions (no number
    is invented for a question the engine could not answer).
    """

    __tablename__ = "decision_records"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    question: Mapped[str] = mapped_column(Text)
    question_type: Mapped[str] = mapped_column(Text)
    allowed_answers_json: Mapped[str] = mapped_column(Text, default="[]")
    probabilities_json: Mapped[str] = mapped_column(Text, default="{}")
    unknown_probability: Mapped[float] = mapped_column(Float)
    abstained: Mapped[bool] = mapped_column(default=False)
    confidence: Mapped[float] = mapped_column(Float)
    threshold_applied: Mapped[float] = mapped_column(Float)
    engine: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text, default="pending")
    score_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_range_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_json: Mapped[str] = mapped_column(Text, default="{}")
    user_verdict: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    decided_at: Mapped[datetime | None] = mapped_column(nullable=True)
