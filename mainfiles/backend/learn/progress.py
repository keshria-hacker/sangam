"""learn/progress.py — P8-RESEARCH-1 (C23): learner progress.

One owner-scoped record per (user, kind, topic): position (reading /
playback seconds or step), completion, last score. Upsert semantics
so background sync from the UI is idempotent; completion is sticky
(finishing once is not undone by a later position update).
"""
from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import Float, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base

KINDS = ("lesson", "quiz", "scenario", "slides", "pbl", "roundtable")


class LearnerProgress(Base):
    __tablename__ = "learner_progress"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    kind: Mapped[str] = mapped_column(Text, default="lesson")
    topic_key: Mapped[str] = mapped_column(Text, default="")
    topic: Mapped[str] = mapped_column(Text, default="")
    position: Mapped[float] = mapped_column(Float, default=0.0)
    position_label: Mapped[str] = mapped_column(Text, default="")
    completed: Mapped[int] = mapped_column(default=0)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


def topic_key(topic: str) -> str:
    return re.sub(r"\s+", " ", (topic or "").strip().lower())[:200]


def progress_out(row: LearnerProgress) -> dict:
    return {"id": row.id, "kind": row.kind, "topic": row.topic,
            "position": row.position, "position_label": row.position_label,
            "completed": bool(row.completed), "score": row.score,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None}


async def record_progress(db, *, user_id: str, kind: str, topic: str,
                          position: float = 0.0, position_label: str = "",
                          completed: bool = False,
                          score: float | None = None) -> LearnerProgress:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    key = topic_key(topic)
    if not key:
        raise ValueError("topic must not be empty")
    row = await db.scalar(select(LearnerProgress).where(
        LearnerProgress.user_id == user_id,
        LearnerProgress.kind == kind,
        LearnerProgress.topic_key == key))
    if row is None:
        row = LearnerProgress(id=f"lp-{uuid.uuid4().hex[:12]}",
                              user_id=user_id, kind=kind, topic_key=key)
        db.add(row)
    row.topic = topic.strip()[:500]
    row.position = max(0.0, float(position or 0.0))
    row.position_label = (position_label or "")[:200]
    if completed:
        row.completed = 1  # sticky: never un-complete by syncing back
    if score is not None:
        row.score = max(0.0, min(1.0, float(score)))
    row.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(row)
    return row


async def list_progress(db, *, user_id: str, limit: int = 50) -> list[LearnerProgress]:
    rows = (await db.scalars(select(LearnerProgress).where(
        LearnerProgress.user_id == user_id,
    ).order_by(LearnerProgress.updated_at.desc(),
               LearnerProgress.id).limit(max(1, min(limit, 200))))).all()
    return list(rows)


def progress_summary(rows: list[LearnerProgress]) -> dict:
    total = len(rows)
    done = sum(1 for r in rows if r.completed)
    scored = [r.score for r in rows if r.score is not None]
    resume = [progress_out(r) for r in rows if not r.completed][:5]
    return {
        "total": total, "completed": done,
        "completion_rate": round(done / total, 3) if total else None,
        "average_score": round(sum(scored) / len(scored), 3) if scored else None,
        "by_kind": {k: {"total": sum(1 for r in rows if r.kind == k),
                        "completed": sum(1 for r in rows
                                         if r.kind == k and r.completed)}
                    for k in KINDS if any(r.kind == k for r in rows)},
        "resume": resume,
        "note": "Your progress on this account only; completion is "
                "sticky once recorded.",
    }
