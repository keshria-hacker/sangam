"""
memory/standing.py — Phase 3 batch P3-2 (Hindsight-style precomputed
memory: mental models / standing answers).

Hindsight's structural idea: a *mental model* is a standing answer
to a fixed question about a bank ("What are this user's
preferences?"). The answer is written once, rewritten in the
background as the bank learns more, and reading it is a plain
database read — no retrieval, no LLM call — so an agent boots with
a page of settled knowledge instead of re-deriving it every
session. Sangam's agents re-derived settled knowledge every session
at full retrieval cost; this module is the Sangam-native version:

- ``define_standing_question`` — register a standing question per
  account (deduplicated by normalized question text).
- ``get_standing_answer`` — the boot-read surface: one SELECT by
  (user, question). No retrieval, no LLM call. Returns None when
  the question is not defined.
- ``refresh_standing_answer`` — maintain the answer in the
  background. With an explicit ``answer`` it stores it (caller =
  background job or user). Without one it refreshes EXTRACTIVELY
  from the strongest open observations matching the question
  (top claims joined with their observation ids as citations) —
  deterministic and cheap, no LLM. A refresh with no matching
  observations leaves the stored answer untouched (revision
  unchanged) instead of inventing one.
- ``standing_context_block`` — the boot block for a chat/run: the
  strongest standing answers as one prompt block, with ids for
  provenance (mirrors ``observations.observation_context_block``).

Answers are stored as ordinary rows, readable and auditable like
any other record. ``revision`` bumps on every stored change so a
caller can tell whether the answer moved since boot.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Integer, String, Text, desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base
from ..jsonutil import loads_or

MAX_SOURCES = 5
MAX_CLAIMS_IN_ANSWER = 3


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return f"sa-{uuid.uuid4().hex[:12]}"


def normalize_question(question: str) -> str:
    """Dedup key: trimmed, whitespace-collapsed, lowercased,
    trailing punctuation stripped (same rule as
    ``observations.normalize_claim``)."""
    text = re.sub(r"\s+", " ", (question or "").strip()).lower()
    return text.rstrip(".!?")


def _content_words(text: str) -> set[str]:
    return {
        w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(w) >= 4
    }


class StandingAnswer(Base):
    """A standing answer to a fixed question. ``revision`` 0 means
    defined but never refreshed (no answer stored yet)."""

    __tablename__ = "standing_answers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    question: Mapped[str] = mapped_column(Text)
    question_norm: Mapped[str] = mapped_column(Text, index=True)
    answer: Mapped[str] = mapped_column(Text, default="")
    source_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    revision: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


def standing_answer_out(row: StandingAnswer) -> dict:
    return {
        "id": row.id,
        "question": row.question,
        "answer": row.answer,
        "source_ids": loads_or(row.source_ids_json, []),
        "revision": row.revision,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def define_standing_question(
    db: AsyncSession, user_id: str, question: str,
) -> tuple[StandingAnswer, bool]:
    """Register a standing question (idempotent by normalized text).
    Returns (row, created_flag). A new question starts with an empty
    answer and revision 0 — it has no answer until refreshed."""
    question = (question or "").strip()
    if not question:
        raise ValueError("question must not be empty")
    norm = normalize_question(question)
    existing = (await db.execute(
        select(StandingAnswer).where(
            StandingAnswer.user_id == user_id,
            StandingAnswer.question_norm == norm,
        )
    )).scalars().first()
    if existing is not None:
        return existing, False
    row = StandingAnswer(
        id=_new_id(), user_id=user_id, question=question,
        question_norm=norm, answer="", source_ids_json="[]", revision=0,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row, True


async def get_standing_answer(
    db: AsyncSession, user_id: str, question: str,
) -> StandingAnswer | None:
    """Plain DB read of one standing answer. No retrieval, no LLM
    call — this is the boot-read surface. Returns None when the
    question is not defined."""
    norm = normalize_question(question)
    if not norm:
        return None
    return (await db.execute(
        select(StandingAnswer).where(
            StandingAnswer.user_id == user_id,
            StandingAnswer.question_norm == norm,
        )
    )).scalars().first()


async def list_standing_answers(
    db: AsyncSession, user_id: str, limit: int = 50,
) -> list[StandingAnswer]:
    rows = (await db.execute(
        select(StandingAnswer).where(StandingAnswer.user_id == user_id)
        .order_by(desc(StandingAnswer.updated_at))
        .limit(min(max(1, limit), 200))
    )).scalars().all()
    return list(rows)


async def refresh_standing_answer(
    db: AsyncSession, user_id: str, question: str,
    answer: str | None = None, source_ids: list[str] | None = None,
) -> StandingAnswer | None:
    """Maintain one standing answer.

    With an explicit ``answer``: store it (verbatim), bump the
    revision, record ``source_ids`` (observation/memory ids the
    caller cites). Without one: refresh extractively from the
    strongest open observations whose claims share content words
    with the question — the top claims, joined with their ids as
    citations. With neither an explicit answer nor a matching
    observation, the stored answer is left untouched (revision
    unchanged) — a refresh never invents an answer. Returns None
    when the question is not defined.
    """
    row = await get_standing_answer(db, user_id, question)
    if row is None:
        return None
    if answer is None:
        answer, source_ids = await _extractive_answer(db, user_id, question)
        if answer is None:
            return row  # nothing to refresh from — leave it alone
    answer = (answer or "").strip()
    if not answer:
        return row
    if answer == row.answer and (source_ids or []) == loads_or(row.source_ids_json, []):
        return row  # no change — no revision bump for a no-op refresh
    row.answer = answer
    row.source_ids_json = json.dumps(list(source_ids or [])[:MAX_SOURCES])
    row.revision = int(row.revision) + 1
    row.updated_at = _now()
    await db.commit()
    await db.refresh(row)
    return row


async def _extractive_answer(
    db: AsyncSession, user_id: str, question: str,
) -> tuple[str | None, list[str]]:
    """Build an answer from open observations matching the question.

    Scores each open observation by shared content words with the
    question (ties broken by strength, then recency); the top claims
    are joined as ``[obs-id] claim`` lines. Returns (None, []) when
    nothing matches — the caller must not store an empty answer."""
    from .observations import list_observations  # noqa: PLC0415 — lazy: observations is a heavy import

    words = _content_words(question)
    if not words:
        return None, []
    rows = await list_observations(db, user_id, limit=50)
    scored: list[tuple[int, float, object]] = []
    for obs in rows:
        shared = words & _content_words(obs.claim)
        if shared:
            scored.append((len(shared), float(obs.strength), obs))
    if not scored:
        return None, []
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    top = scored[:MAX_CLAIMS_IN_ANSWER]
    lines = [f"[{obs.id}] {obs.claim}" for _, _, obs in top]  # type: ignore[attr-defined]
    return "\n".join(lines), [obs.id for _, _, obs in top]  # type: ignore[attr-defined]


async def standing_context_block(
    db: AsyncSession, user_id: str, limit: int = 5,
) -> tuple[str, list[str]]:
    """Boot block: standing answers with a stored answer, newest
    refresh first, as one prompt block plus the ids used. Empty
    block + empty ids when there is nothing settled to boot with."""
    rows = [r for r in await list_standing_answers(db, user_id, limit=limit)
            if (r.answer or "").strip()]
    if not rows:
        return "", []
    lines = [f"Q: {r.question}\nA: {r.answer}" for r in rows]
    ids: list[str] = []
    for r in rows:
        ids.append(r.id)
        ids.extend(loads_or(r.source_ids_json, []))
    return ("[Standing answers — settled knowledge, read from storage "
            "at boot]\n" + "\n\n".join(lines)), ids


__all__ = [
    "MAX_CLAIMS_IN_ANSWER",
    "MAX_SOURCES",
    "StandingAnswer",
    "define_standing_question",
    "get_standing_answer",
    "list_standing_answers",
    "normalize_question",
    "refresh_standing_answer",
    "standing_answer_out",
    "standing_context_block",
]
