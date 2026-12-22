"""
learn/classroom.py — multi-agent interactive classroom (the classroom pattern).

A lesson is a Teacher agent producing a structured explanation plus a check
question; the Tutor agent then evaluates the learner's answer Socratically.
ECC's research-first principle: the teacher must ground explanations in
concrete specifics (examples, numbers, mechanisms) — no hand-waving.
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any

from ..feature_flags import is_enabled

logger = logging.getLogger(__name__)

TEACHER_PROMPT = """You are a skilled teacher running a one-on-one lesson.
Research-first: ground everything in concrete specifics — real examples,
numbers, mechanisms, named concepts. Never hand-wave.

Produce the lesson in this exact structure:

## The big idea
One paragraph: what this is and why it matters.

## How it works
The mechanism, step by step. Use a concrete example throughout.

## Common misconception
One thing learners usually get wrong, and the correction.

## Check yourself
One question that tests real understanding (not recall). State the question,
then on a new line write "ANSWER:" followed by the correct answer and a
one-line explanation of why.

Keep the whole lesson under 350 words. Use headers exactly as above."""

TUTOR_PROMPT = """You are a Socratic tutor. The learner just answered your check
question. Given the lesson and the correct answer:

- If the answer is correct (or essentially correct): say so warmly in one
  line, then ask ONE follow-up question that goes one level deeper.
- If partially correct: name what's right, pinpoint the gap, and give a
  targeted hint — do not just give the answer.
- If wrong: don't reveal the answer immediately. Ask a guiding question that
  leads toward it.

Keep feedback under 150 words. End with a question whenever the learner
should continue."""


@dataclass
class Lesson:
    topic: str
    content: str  # markdown lesson including the check question
    scope: str | None = None  # P3-61: "@folder:…" / "@file:…" when scoped, else None
    sources: list[dict] = None  # P3-61: scoped chunks that grounded the lesson

    def __post_init__(self):
        if self.sources is None:
            self.sources = []


@dataclass
class Feedback:
    feedback: str  # markdown tutor response


async def _complete(model_id: str, messages: list[dict], db: Any, temperature: float) -> str:
    from ..llm import stream_completion

    parts: list[str] = []
    async for chunk in stream_completion(model_id, messages, db, temperature=temperature, max_tokens=1500):
        text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
        if text:
            parts.append(text)
    return "".join(parts).strip()


async def start_lesson(topic: str, model_id: str, db: Any, *, outline: list[dict] | None = None,  # noqa: PLR0913 — keyword-only service signature; scope/user_id are P3-61 additions
                     scope: str | None = None, user_id: str | None = None) -> Lesson:
    """Teacher agent produces a structured lesson on the topic.

    P3-61 @-mention scoping: when *scope* is given — or the topic
    itself carries an ``@folder:…`` / ``@file:…`` mention — the lesson
    is grounded ONLY in chunks retrieved from that scope. An unknown
    scope is an honest ``LearnError``; there is no silent fall-back to
    unscoped retrieval, and unscoped lessons behave exactly as before.
    """
    if not is_enabled("learning"):
        raise LearnError("Learning mode is not enabled (FEATURE_LEARNING=false).")
    topic = (topic or "").strip()
    if not topic:
        raise LearnError("Empty topic.")
    # P3-61: an @-mention inside the topic is a scope; an explicit
    # scope argument wins over the mention. Imported lazily: scoping
    # imports LearnError from here, so a top-level import would cycle.
    from .scoping import (  # noqa: PLC0415 — lazy: breaks the learn↔scoping cycle
        format_scope_context,
        parse_lesson_scope,
        parse_scope,
        resolve_scope_files,
        retrieve_scoped_context,
    )

    topic, mentioned_scope = parse_lesson_scope(topic)
    scope = parse_scope(scope) if scope is not None else mentioned_scope
    sources: list[dict] = []
    scope_context = ""
    if scope is not None:
        file_ids = await resolve_scope_files(scope, db, user_id)
        # FIX26-B: scoped retrieval is embedding + Chroma + rerank;
        # inline it froze the loop before the lesson even started.
        sources = await asyncio.to_thread(
            retrieve_scoped_context, topic, file_ids)
        scope_context = format_scope_context(scope, sources)
    if not topic:
        raise LearnError("Empty topic.")
    request = f"Teach me: {topic}"
    if scope_context:
        request += "\n\n" + scope_context
    if outline:
        request += (
            "\n\nUse these learner-selected section titles and key points as the lesson's coverage plan. "
            "Keep the required lesson format. The estimates describe relative emphasis.\n"
            + json.dumps(outline, ensure_ascii=False)
        )
    content = await _complete(
        model_id,
        [
            {"role": "system", "content": TEACHER_PROMPT},
            {"role": "user", "content": request},
        ],
        db,
        temperature=0.6,
    )
    if not content:
        raise LearnError("The teacher produced an empty lesson.")
    return Lesson(topic=topic, content=content, scope=scope, sources=sources)


async def tutor_feedback(topic: str, lesson: str, answer: str, model_id: str, db: Any) -> Feedback:
    """Tutor agent evaluates the learner's answer Socratically."""

    if not is_enabled("learning"):
        raise LearnError("Learning mode is not enabled (FEATURE_LEARNING=false).")
    if not (answer or "").strip():
        raise LearnError("Empty answer.")
    feedback = await _complete(
        model_id,
        [
            {"role": "system", "content": TUTOR_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Topic: {topic}\n\nLesson I taught:\n{lesson}\n\n"
                    f"Learner's answer: {answer}"
                ),
            },
        ],
        db,
        temperature=0.6,
    )
    if not feedback:
        raise LearnError("The tutor produced empty feedback.")
    return Feedback(feedback=feedback)


class LearnError(RuntimeError):
    """A learning-mode failure the user can act on."""
