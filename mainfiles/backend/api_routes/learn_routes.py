"""
api_routes/learn_routes.py — learning mode API (the classroom classroom pattern).

Stateless lesson/feedback flow, gated end-to-end by FEATURE_LEARNING.
The frontend keeps the current lesson in memory and sends it back with
the learner's answer.

P37-AUTO-AGENT: the learn spend family (lesson/feedback/outline/
quiz/roundtable/slides/scenario/interactive/PBL create+review — the
roundtable alone is up to 10 model calls) had no client idempotency
key and no global budget reservation, so a double-click, a lost
response, or a restored draft spent again and a hard-stopped account
could still spend via Learn. Each spend now reserves the worst case
against the global budget first (a refusal, incl. a corrupt cap,
burns no intent), then claims the client intent (reusing P32
``run_idempotency_claims`` — no new table/routes/tools/settings, no
Alembic migration); a replay returns the original stored result,
secret-scrubbed, with plain deduplicated words. PBL milestone
submit/review are conditional transitions (applied once; concurrent
reviews of one milestone spend once via a per-milestone active
claim). Usage is not reported by the completer, so reservations
settle at zero (compare/eval precedent) — the gate bounds the start;
no spend numbers are invented.
"""
from __future__ import annotations

import json
import uuid
from typing import Annotated

from backend.kb_sync import WatchedFolder
from backend.learn.classmates import run_roundtable
from backend.learn.interactive import generate_interactive, validate_interactive
from backend.learn.progress import LearnerProgress  # noqa: F401 — registers table
from backend.learn.pbl import (
    create_pbl_session,
    get_pbl_session,
    list_pbl_sessions,
    pbl_session_out,
    review_milestone,
    submit_milestone,
)
from backend.learn.scenario import (
    advance_scenario,
    generate_scenario,
    validate_scenario,
)
from backend.learn.slides import generate_slides
from backend.learn.teaching_profile import load_teaching_profile, save_teaching_profile
from backend.models import UploadedFile
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..feature_flags import is_enabled
from ..learn import LearnError, start_lesson, tutor_feedback
from ..llm import recipient_for_model
from ..run_guardrails import (
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    release_run_idempotency,
    reserve_budget,
    settle_budget_reservations,
    worst_case_estimate,
)
from ..run_history import (
    RunOutcome,
    append_step,
    begin_run,
    close_run,
    load_replay_run,
    scrub_replay_value,
)
from .common import router

_ModelId = Annotated[str, StringConstraints(max_length=200)]


class _KeyedIn(BaseModel):
    # P37: one key per user intent; a replay returns the original
    # result instead of spending again.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


def _require_learn() -> None:
    if not is_enabled("learning"):
        raise HTTPException(status_code=404, detail="Learning mode is not enabled")


# RI-C: slides/scenario already validate the teacher's structured
# reply strictly; quiz/outline returned whatever parsed. A weak
# local model replying with valid JSON but broken items (a question
# with no options, an answer that is not one of the options) reached
# the learner as an unanswerable quiz, and an unparseable reply was
# reported in jargon ("not JSON"). Validate here, in plain words:
# usable items are kept (capped at what was asked for), the rest are
# dropped, and nothing usable is an honest, actionable error.
def _clean_quiz_questions(raw: object, limit: int) -> list[dict]:
    if not isinstance(raw, list):
        raise LearnError(
            "The teacher's reply could not be read as a quiz. "
            "Try again — a stronger model usually fixes this.")
    questions: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question") or "").strip()
        options: list[str] = []
        for option in item.get("options") or []:
            text = str(option or "").strip()
            if text and text not in options:
                options.append(text[:500])
        options = options[:6]
        answer = str(item.get("answer") or "").strip()
        # The correct answer must be one of the choices the learner
        # can actually pick; a case-only difference still counts.
        match = next((o for o in options if o == answer), None) or next(
            (o for o in options if o.lower() == answer.lower()), None)
        if not question or len(options) < 2 or match is None:
            continue
        questions.append({
            "question": question[:1000],
            "options": options,
            "answer": match,
            "explanation": str(item.get("explanation") or "").strip()[:1000],
        })
        if len(questions) >= limit:
            break
    if not questions:
        raise LearnError(
            "The teacher's reply could not be read as a quiz. "
            "Try again — a stronger model usually fixes this.")
    return questions


def _clean_outline_sections(raw: object) -> list[dict]:
    if not isinstance(raw, list):
        raise LearnError(
            "The teacher's reply could not be read as an outline. "
            "Try again — a stronger model usually fixes this.")
    sections: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        points = [str(p).strip()[:250] for p in item.get("points") or []
                  if str(p or "").strip()][:6]
        try:
            minutes = int(item.get("duration_min") or 5)
        except (TypeError, ValueError):
            minutes = 5
        sections.append({
            "title": title[:160],
            "points": points,
            "duration_min": min(60, max(1, minutes)),
        })
        if len(sections) >= 12:
            break
    if not sections:
        raise LearnError(
            "The teacher's reply could not be read as an outline. "
            "Try again — a stronger model usually fixes this.")
    return sections


class LessonOutlineSection(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    points: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]] = Field(
        default_factory=list, max_length=6,
    )
    duration_min: int = Field(default=5, ge=1, le=60)


class LessonIn(_KeyedIn):
    topic: str = Field(min_length=1, max_length=500)
    model: _ModelId | None = None
    outline: list[LessonOutlineSection] = Field(default_factory=list, max_length=12)
    # P3-61: "@folder:<id>" / "@file:<id>" scope, or a bare
    # "folder:<id>" / "file:<id>". An unknown scope is a 400, never a
    # silent fall-back to unscoped retrieval.
    scope: str | None = Field(default=None, max_length=100)


class FeedbackIn(_KeyedIn):
    topic: str = Field(min_length=1, max_length=500)
    lesson: str = Field(min_length=1, max_length=20000)
    answer: str = Field(min_length=1, max_length=5000)
    model: _ModelId | None = None


class OutlineIn(_KeyedIn):
    topic: str = Field(min_length=1, max_length=500)
    model: _ModelId | None = None


class RoundtableIn(_KeyedIn):
    topic: str = Field(min_length=1, max_length=500)
    question: str | None = Field(default=None, max_length=1000)
    rounds: int = Field(default=1, ge=1, le=3)
    model: _ModelId | None = None


class SlidesIn(_KeyedIn):
    topic: str = Field(min_length=1, max_length=500)
    lesson: str = Field(default="", max_length=20000)
    model: _ModelId | None = None


class ScenarioIn(_KeyedIn):
    topic: str = Field(min_length=1, max_length=500)
    model: _ModelId | None = None


class ScenarioAdvanceIn(BaseModel):
    scenario: dict
    state: dict[str, str] = Field(default_factory=dict)
    step_id: str = Field(min_length=1, max_length=100)
    choice: str = Field(min_length=1, max_length=200)


class PBLIn(_KeyedIn):
    topic: str = Field(min_length=1, max_length=500)
    model: _ModelId | None = None


class MilestoneSubmitIn(_KeyedIn):
    text: str = Field(min_length=1, max_length=5000)


class MilestoneReviewIn(_KeyedIn):
    model: _ModelId | None = None


class QuizIn(_KeyedIn):
    topic: str = Field(min_length=1, max_length=500)
    lesson: str = Field(min_length=1, max_length=20000)
    num_questions: int = Field(default=5, ge=1, le=10)
    model: _ModelId | None = None


class GradeIn(_KeyedIn):
    topic: str = Field(min_length=1, max_length=500)
    questions: list[dict] = Field(min_length=1, max_length=100)
    answers: list[str] = Field(min_length=1, max_length=100)
    model: _ModelId | None = None


async def _model_id(model: str | None, db: AsyncSession, user_id: str | None = None) -> str:
    from ..llm import default_model_id

    model_id = model or await default_model_id(db, user_id=user_id)
    if not model_id:
        raise HTTPException(status_code=400, detail="No model available.")
    return model_id


# ---------------------------------------------------------------- P37 claim
# Reserve first, then claim (P34/P35/P36 pattern): a budget refusal
# burns no intent and a concurrent same-key twin is never told a run
# started that then refuses; the twin that loses the claim settles
# its own reservation at zero and replays the winner's stored result.
# A claim that cannot be decided fails closed (503, nothing starts).
_STORED_CHUNK = 1800


def _scrubbed(out: dict) -> dict:
    """Model output secret-scrubbed before it is returned or stored:
    a teacher echoing a labelled credential must not persist it in
    the replay record (or ride back out on the first answer)."""
    # Scrub the parsed structure, never the JSON text: the labelled-
    # secret pattern would eat the closing quote and corrupt it.
    scrubbed = scrub_replay_value(out)
    return scrubbed if isinstance(scrubbed, dict) else out


def _stored_steps(tool: str, payload: dict) -> list[dict]:
    """Chunk one result dict into recorded steps for stored replay.
    Scrubbed BEFORE chunking: a labelled secret split across a chunk
    boundary would otherwise reassemble on replay."""
    text = json.dumps(_scrubbed(payload), default=str)
    steps: list[dict] = []
    for start in range(0, len(text), _STORED_CHUNK):
        append_step(steps, {"kind": "tool_result", "tool": tool,
                            "content": text[start:start + _STORED_CHUNK]})
    return steps


async def _replay_learn(user_id: str, claim: dict, tool: str, label: str):
    """Answer a replayed learn intent from the original record."""
    run = await load_replay_run(user_id, claim.get("resource_id"))
    chunks = [s.get("content") or "" for s in (run or {}).get("steps", [])
              if s.get("tool") == tool]
    if chunks:
        try:
            stored = json.loads("".join(chunks))
        except (ValueError, TypeError):
            stored = None
        if isinstance(stored, dict):
            return {**stored, "deduplicated": True,
                    "record_id": claim.get("resource_id"),
                    "detail": f"This {label} already ran, so it was "
                              "not run again. Showing the original."}
    status = (run or {}).get("status") or claim.get("outcome") or (
        "error" if claim.get("status") == "failed" else "running")
    if status == "running":
        return JSONResponse(status_code=409, content={
            "deduplicated": True, "status": "running",
            "record_id": claim.get("resource_id"),
            "detail": f"This {label} already started, so it was not "
                      "started again. Try again in a moment to see "
                      "its result."})
    return JSONResponse(status_code=502, content={
        "deduplicated": True, "status": status,
        "record_id": claim.get("resource_id"),
        "detail": scrub_replay_value(
            ((run or {}).get("error") or claim.get("detail") or "")
            + f" This {label} already ran and did not finish, so it "
              "was not run again.")})


class _PreEffectRefusal(Exception):
    """A refusal before any spend/effect: the intent is released,
    not burned, so fixing the cause and retrying runs for real."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


async def _learn_once(user, *, scope: str, label: str,  # noqa: PLR0912, PLR0913, PLR0915 — claim + replay + guard in one helper, all inputs named
                      key: str | None, text: str, model_id: str | None,
                      calls: int, output_tokens: int, produce,
                      guard=None):
    """Run one learn spend exactly once.

    ``produce`` is an async callable returning the result dict.
    ``guard`` (optional) runs after the claim, before any spend, and
    may raise ``_PreEffectRefusal`` (intent released) — the PBL
    review mutex rides it. A ``LearnError``/HTTP failure from
    ``produce`` is a recorded failure: a same-key replay answers
    that failure instead of spending again.
    """
    reservation_ids: tuple = ()
    if model_id is not None:
        estimate = worst_case_estimate(
            text, steps=max(1, calls), model_id=model_id,
            output_tokens_per_step=max(1, output_tokens))
        verdict = await reserve_budget(
            user.id, "global", None,
            estimated_tokens=estimate["estimated_tokens"],
            estimated_cost_usd=estimate["estimated_cost_usd"])
        if not verdict.allowed:
            raise HTTPException(status_code=429, detail=verdict.reason)
        reservation_ids = tuple(verdict.reservation_ids)
    minted_run_id = f"run-{uuid.uuid4().hex[:12]}"
    try:
        claim, is_new = await claim_run_idempotency(
            user.id, scope, key, resource_id=minted_run_id)
    except RuntimeError as exc:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    tool = f"{scope}-result"
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        return await _replay_learn(user.id, claim, tool, label)
    claim_id = claim["id"] if claim else None
    release_guard = None
    try:
        if guard is not None:
            release_guard = await guard()
    except _PreEffectRefusal as exc:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=exc.status_code,
                            detail=exc.detail) from exc
    except Exception:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise
    # Generic title: the topic is the user's words and may carry a
    # labelled secret — it never rides into the durable record.
    await begin_run(user_id=user.id, kind="learn",
                    title=f"Learn — {label}", model=None,
                    run_id=minted_run_id)
    status, error, out = "done", None, None
    recorded = False
    try:
        out = _scrubbed(await produce())
    except _PreEffectRefusal as exc:
        # No spend/effect happened (e.g. a conditional transition
        # that lost): release the intent, record the refusal.
        recorded = True
        await close_run(minted_run_id, user.id,
                        RunOutcome(status="error", error=exc.detail), {})
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        await release_run_idempotency(claim_id)
        raise HTTPException(status_code=exc.status_code,
                            detail=exc.detail) from exc
    except HTTPException as exc:
        status, error = "error", scrub_replay_value(str(exc.detail))
        raise
    except LearnError as exc:
        status, error = "error", scrub_replay_value(str(exc))
        raise HTTPException(status_code=400, detail=error) from exc
    except Exception as exc:  # noqa: BLE001 — recorded, then plain
        from ..contracts import redact_error_message
        from ..llm import InvalidModelIdError

        status, error = "error", redact_error_message(str(exc))
        # FIX17-BACKEND: an unusable model id is client input, not
        # a provider outage — plain 422, not 502.
        if isinstance(exc, InvalidModelIdError):
            raise HTTPException(
                status_code=422,
                detail=(f"That model is not available ({model_id}). "
                        "Pick a model in Settings and try again.")) from exc
        raise HTTPException(status_code=502, detail=error) from exc
    finally:
        if release_guard is not None:
            await release_guard()
        if not recorded:
            await close_run(
                minted_run_id, user.id,
                RunOutcome(status=status, error=error,
                           steps=_stored_steps(tool, out)
                           if out is not None else []), {})
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            await complete_run_idempotency(
                claim_id, "done" if status == "done" else "failed",
                resource_id=minted_run_id, outcome=status,
                detail=error or "")
    return {**out, "deduplicated": False, "record_id": minted_run_id}


@router.post("/learn/lesson")
async def create_lesson(
    payload: LessonIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Teacher agent produces a structured lesson on the topic."""
    _require_learn()
    # P51B21-B: a spaces-only topic is the person's fixable
    # mistake; say so before blaming the missing model.
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Empty topic.")
    # SG-0139 (D-SN-13): resolve the recipient ONCE; the same id is
    # passed to start_lesson and returned as the recipient, so the
    # record names the model the topic was actually sent to.
    model_id = await _model_id(payload.model, db, user_id=user.id)
    # Pre-effect check: an unknown scope refuses before any claim,
    # so fixing the scope and retrying the same intent runs.
    from ..learn.scoping import (  # noqa: PLC0415 — lazy: scoping pulls retrieval stack
        parse_lesson_scope, parse_scope, resolve_scope_files)

    try:
        _topic, _mentioned = parse_lesson_scope(payload.topic)
        _scope = parse_scope(payload.scope) if payload.scope is not None \
            else _mentioned
        if _scope is not None:
            await resolve_scope_files(_scope, db, user.id)
        if not _topic.strip():
            raise LearnError("Empty topic.")  # noqa: TRY301
    except LearnError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    async def _produce():
        lesson = await start_lesson(
            payload.topic, model_id, db,
            outline=[section.model_dump() for section in payload.outline],
            scope=payload.scope,
            user_id=user.id,
        )
        from ..analytics import events as _ae
        from ..analytics import optional_user_id
        from ..analytics import record_event as _record

        await _record(db, await optional_user_id(request, db),
                      _ae.LESSON_STARTED, {})
        return {"topic": lesson.topic, "lesson": lesson.content,
                "scope": lesson.scope, "sources": lesson.sources,
                "recipient": recipient_for_model(model_id)}

    return await _learn_once(
        user, scope="learn-lesson", label="lesson",
        key=payload.idempotency_key,
        text=payload.topic + json.dumps(
            [sec.model_dump() for sec in payload.outline]),
        model_id=model_id, calls=1, output_tokens=1500,
        produce=_produce)


@router.post("/learn/feedback")
async def answer_feedback(
    payload: FeedbackIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Tutor agent gives Socratic feedback on the learner's answer."""
    _require_learn()
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Empty topic.")
    if not payload.lesson.strip():
        raise HTTPException(status_code=400, detail="Empty lesson.")
    if not payload.answer.strip():
        raise HTTPException(status_code=400, detail="Empty answer.")
    model_id = await _model_id(payload.model, db, user_id=user.id)

    async def _produce():
        fb = await tutor_feedback(
            payload.topic, payload.lesson, payload.answer,
            model_id, db,
        )
        return {"feedback": fb.feedback,
                "recipient": recipient_for_model(model_id)}

    return await _learn_once(
        user, scope="learn-feedback", label="feedback",
        key=payload.idempotency_key,
        text=payload.topic + payload.lesson + payload.answer,
        model_id=model_id, calls=1, output_tokens=1500,
        produce=_produce)


@router.post("/learn/outline")
async def create_outline(
    payload: OutlineIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Generate an editable lesson outline from a topic."""
    _require_learn()
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Empty topic.")
    from ..llm import stream_completion

    model_id = await _model_id(payload.model, db, user_id=user.id)
    prompt = f"""Create a structured lesson outline for the topic: {payload.topic}

Return a JSON array of sections, each with:
- "title": section title
- "points": array of 2-4 key points to cover
- "duration_min": estimated minutes

Example:
[{{"title": "Introduction", "points": ["What it is", "Why it matters"], "duration_min": 5}}]

Return ONLY the JSON array, no other text."""
    async def _produce():
        parts = []
        async for chunk in stream_completion(
            model_id,
            [{"role": "user", "content": prompt}],
            db,
            max_tokens=2000,
            temperature=0.7,
            user_id=user.id,
        ):
            text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
            if text:
                parts.append(text)
        import re
        raw = "".join(parts)
        # Extract JSON array from response
        match = re.search(r'\[.*\]', raw, re.DOTALL)
        try:
            outline = json.loads(match.group(0) if match else raw)
        except ValueError as exc:
            raise LearnError(
                "The teacher's reply could not be read as an outline. "
                "Try again — a stronger model usually fixes this."
            ) from exc
        return {"topic": payload.topic,
                "outline": _clean_outline_sections(outline),
                "recipient": recipient_for_model(model_id)}

    return await _learn_once(
        user, scope="learn-outline", label="outline",
        key=payload.idempotency_key, text=prompt,
        model_id=model_id, calls=1, output_tokens=2000,
        produce=_produce)


@router.post("/learn/quiz")
async def create_quiz(
    payload: QuizIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Generate a quiz from a lesson."""
    _require_learn()
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Empty topic.")
    if not payload.lesson.strip():
        raise HTTPException(status_code=400, detail="Empty lesson.")
    from ..llm import stream_completion

    model_id = await _model_id(payload.model, db, user_id=user.id)
    prompt = f"""Based on this lesson about "{payload.topic}", create {payload.num_questions} quiz questions.

Lesson:
{payload.lesson[:8000]}

Return a JSON array, each with:
- "question": the question text
- "options": array of 4 options (for multiple choice)
- "answer": the correct option (exact text from options)
- "explanation": brief explanation of why it's correct

Return ONLY the JSON array, no other text."""
    async def _produce():
        parts = []
        async for chunk in stream_completion(
            model_id,
            [{"role": "user", "content": prompt}],
            db,
            max_tokens=2000,
            temperature=0.7,
            user_id=user.id,
        ):
            text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
            if text:
                parts.append(text)
        import re
        raw = "".join(parts)
        match = re.search(r'\[.*\]', raw, re.DOTALL)
        try:
            questions = json.loads(match.group(0) if match else raw)
        except ValueError as exc:
            raise LearnError(
                "The teacher's reply could not be read as a quiz. "
                "Try again — a stronger model usually fixes this."
            ) from exc
        return {"topic": payload.topic,
                "questions": _clean_quiz_questions(
                    questions, payload.num_questions),
                "recipient": recipient_for_model(model_id)}

    return await _learn_once(
        user, scope="learn-quiz", label="quiz",
        key=payload.idempotency_key, text=prompt,
        model_id=model_id, calls=1, output_tokens=2000,
        produce=_produce)


@router.post("/learn/grade")
async def grade_quiz(payload: GradeIn, db: AsyncSession = Depends(get_db)):
    """Grade quiz answers. Returns score and per-question feedback."""
    _require_learn()
    if len(payload.questions) != len(payload.answers):
        raise HTTPException(status_code=400, detail="Questions and answers count mismatch")

    # P51B21-B: substring grading marked "a" correct for
    # "Paris", "I don't know" correct for "no", and a blank
    # answer correct against a blank expected answer (100%).
    # Honest grading: normalised exact match, or the whole
    # expected phrase as whole words inside a longer answer
    # ("Paris" in "Paris, France"). A question with no correct
    # answer to grade against refuses plainly — no invented mark.
    import re as _re

    def _norm(value) -> str:
        text = _re.sub(r"[^\w\s]", " ", str(value or "").lower())
        return " ".join(text.split())

    results = []
    correct = 0
    for index, (q, ans) in enumerate(
            zip(payload.questions, payload.answers), start=1):
        expected = _norm(q.get("answer"))
        if not expected:
            raise HTTPException(
                status_code=422,
                detail=f"Question {index} has no correct answer "
                       "to grade against.")
        given = _norm(ans)
        is_correct = bool(given) and (
            given == expected
            or f" {expected} " in f" {given} ")
        if is_correct:
            correct += 1
        results.append({
            "question": q.get("question"),
            "your_answer": ans,
            "correct_answer": q.get("answer"),
            "explanation": q.get("explanation"),
            "correct": is_correct,
        })

    total = len(payload.questions)
    return {
        "score": correct,
        "total": total,
        "percentage": round(correct / total * 100, 1) if total else 0,
        "results": results,
    }


# ------------------------------------------------- P3-61: multi-agent classroom

@router.get("/learn/scopes")
async def list_learn_scopes(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Mentionable knowledge scopes for lessons: the caller's watched
    folders (``folder:<id>``) and Library files (``file:<id>``)."""
    _require_learn()
    # FIX19-SPEED: light columns — the scope list shows names only;
    # the full UploadedFile entity hauled extracted_text (Text) for
    # 50 files per call (seeded probe ~5.0 -> ~1.1 ms median).
    folders = (await db.execute(
        select(WatchedFolder.id, WatchedFolder.name, WatchedFolder.path)
        .where(WatchedFolder.user_id == user.id)
        .order_by(WatchedFolder.created_at, WatchedFolder.id).limit(50)
    )).all()
    files = (await db.execute(
        select(UploadedFile.id, UploadedFile.filename,
               UploadedFile.extension)
        .where(UploadedFile.owner_id == user.id)
        .order_by(UploadedFile.created_at, UploadedFile.id).limit(50)
    )).all()
    return {
        "scopes": [
            {"kind": "folder", "scope": f"folder:{f.id}", "label": f"@{f.id}",
             "name": f.name or f.path, "detail": f.path}
            for f in folders
        ] + [
            {"kind": "file", "scope": f"file:{f.id}", "label": f"@{f.id}",
             "name": f.filename, "detail": f.extension}
            for f in files
        ],
    }


@router.post("/learn/roundtable")
async def create_roundtable(
    payload: RoundtableIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Teacher-moderated roundtable: Sceptic → Applier → Questioner per
    round (max 3), then a teacher summary."""
    _require_learn()
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Empty topic.")
    model_id = await _model_id(payload.model, db, user_id=user.id)

    async def _produce():
        table = await run_roundtable(
            payload.topic, payload.question, model_id, db,
            rounds=payload.rounds)
        return {**table.as_dict(),
                "recipient": recipient_for_model(model_id)}

    # 3 classmates per round + the teacher summary: reserve all.
    return await _learn_once(
        user, scope="learn-roundtable", label="roundtable",
        key=payload.idempotency_key,
        text=payload.topic + (payload.question or ""),
        model_id=model_id, calls=3 * payload.rounds + 1,
        output_tokens=1500, produce=_produce)


@router.post("/learn/slides")
async def create_slides(
    payload: SlidesIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Teacher produces a slide deck (≤10 slides) from a lesson/topic."""
    _require_learn()
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Empty topic.")
    model_id = await _model_id(payload.model, db, user_id=user.id)

    async def _produce():
        deck = await generate_slides(
            payload.topic, payload.lesson, model_id, db)
        return {**deck.as_dict(),
                "recipient": recipient_for_model(model_id)}

    return await _learn_once(
        user, scope="learn-slides", label="slide deck",
        key=payload.idempotency_key,
        text=payload.topic + payload.lesson[:8000],
        model_id=model_id, calls=1, output_tokens=1500,
        produce=_produce)


@router.post("/learn/scenario")
async def create_scenario(
    payload: ScenarioIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Teacher produces one deterministic guided scenario for a topic."""
    _require_learn()
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Empty topic.")
    model_id = await _model_id(payload.model, db, user_id=user.id)

    async def _produce():
        scenario = await generate_scenario(payload.topic, model_id, db)
        return {**scenario.as_dict(),
                "recipient": recipient_for_model(model_id)}

    return await _learn_once(
        user, scope="learn-scenario", label="guided scenario",
        key=payload.idempotency_key, text=payload.topic,
        model_id=model_id, calls=1, output_tokens=1500,
        produce=_produce)


@router.post("/learn/scenario/advance")
async def advance_guided_scenario(payload: ScenarioAdvanceIn):
    """Deterministic scenario transition — no model call. The scenario
    JSON is validated first, so a hand-edited scenario cannot smuggle
    in an impossible transition."""
    _require_learn()
    try:
        scenario = validate_scenario(payload.scenario)
        return advance_scenario(
            scenario, dict(payload.state), payload.step_id, payload.choice)
    except LearnError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class InteractiveIn(_KeyedIn):
    type: str = Field(min_length=1, max_length=30)
    topic: str = Field(default="", max_length=500)
    material: str = Field(default="", max_length=20000)
    spec: dict | None = None
    model: _ModelId | None = None


@router.post("/learn/interactive")
async def create_interactive(
    payload: InteractiveIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Five-type Deep Interactive set (P3-76): simulation, visualization,
    game, mind_map, programming. A supplied spec is validated
    deterministically (no model call); otherwise the teacher generates
    one grounded in the supplied material, using the owner's teaching
    profile."""
    _require_learn()
    if payload.spec is None and not payload.topic.strip():
        raise HTTPException(status_code=400,
                            detail="Give a topic or supply a spec.")
    from backend.learn.interactive import INTERACTIVE_TYPES  # noqa: PLC0415

    if payload.type not in INTERACTIVE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown interactive type: {payload.type!r} "
                   f"(use {', '.join(INTERACTIVE_TYPES)})")
    if payload.spec is not None:
        # Deterministic validation, no model call: nothing to claim.
        try:
            return validate_interactive(payload.type, payload.spec,
                                        material=payload.material)
        except LearnError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    model_id = await _model_id(payload.model, db, user_id=user.id)
    profile = await load_teaching_profile(db, user.id)

    async def _produce():
        spec = await generate_interactive(
            payload.type, payload.topic, model_id, db,
            material=payload.material, profile=profile)
        return {**spec, "recipient": recipient_for_model(model_id)}

    return await _learn_once(
        user, scope="learn-interactive", label="interactive activity",
        key=payload.idempotency_key,
        text=payload.topic + payload.material[:6000],
        model_id=model_id, calls=1, output_tokens=1500,
        produce=_produce)


class TeachingProfileIn(BaseModel):
    level: str | None = None
    pace: str | None = None
    example_style: str | None = None
    concept_callouts: bool | None = None


@router.get("/learn/teaching-profile")
async def get_teaching_profile(db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """The caller's per-owner teaching profile (P3-76)."""
    return {"profile": await load_teaching_profile(db, user.id)}


@router.put("/learn/teaching-profile")
async def put_teaching_profile(payload: TeachingProfileIn,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    try:
        profile = await save_teaching_profile(
            db, user.id, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"profile": profile}


@router.post("/learn/pbl")
async def create_pbl(
    payload: PBLIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Teacher proposes a project-based learning session for a topic."""
    _require_learn()
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="Empty topic.")
    model_id = await _model_id(payload.model, db, user_id=user.id)

    async def _produce():
        row = await create_pbl_session(
            payload.topic, model_id, db, user.id)
        return {**pbl_session_out(row),
                "recipient": recipient_for_model(model_id)}

    return await _learn_once(
        user, scope="learn-pbl-create", label="project",
        key=payload.idempotency_key, text=payload.topic,
        model_id=model_id, calls=1, output_tokens=1500,
        produce=_produce)


@router.get("/learn/pbl")
async def list_pbl(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """The caller's PBL sessions, newest first."""
    _require_learn()
    rows = await list_pbl_sessions(db, user_id=user.id)
    return {"sessions": [pbl_session_out(row) for row in rows]}


@router.get("/learn/pbl/{session_id}")
async def get_pbl(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """One PBL session — owner-scoped (another account's id is a 404)."""
    _require_learn()
    row = await get_pbl_session(db, session_id=session_id, user_id=user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="PBL session not found")
    return pbl_session_out(row)


@router.post("/learn/pbl/{session_id}/milestones/{milestone_id}/submit")
async def submit_pbl_milestone(
    session_id: str,
    milestone_id: str,
    payload: MilestoneSubmitIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Learner submits text for a milestone (todo/needs-work → submitted).

    P37: exactly once per intent (a same-key retry replays the
    original instead of erroring on the already-submitted milestone);
    the transition itself is conditional in ``submit_milestone``, so
    a different intent cannot overwrite a submitted/done milestone —
    that refusal is pre-effect and burns no intent."""
    _require_learn()

    async def _produce():
        try:
            row = await submit_milestone(
                db, session_id=session_id, milestone_id=milestone_id,
                text=payload.text, user_id=user.id)
        except LearnError as exc:
            raise _PreEffectRefusal(400, str(exc)) from exc
        return pbl_session_out(row)

    return await _learn_once(
        user, scope="learn-pbl-submit", label="milestone submission",
        key=payload.idempotency_key, text=payload.text,
        model_id=None, calls=0, output_tokens=0, produce=_produce)


@router.post("/learn/pbl/{session_id}/milestones/{milestone_id}/review")
async def review_pbl_milestone(
    session_id: str,
    milestone_id: str,
    payload: MilestoneReviewIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Tutor reviews a submitted milestone: done / needs-work + hint.

    P37: reserve + claim exactly once, plus a per-milestone active
    claim across intents so concurrent reviews spend once (the
    losers get a plain 409 and their intent is released, not
    burned); the verdict write is conditional in
    ``review_milestone``."""
    _require_learn()
    model_id = await _model_id(payload.model, db, user_id=user.id)
    # Estimate text from the stored submission when it exists.
    existing = await get_pbl_session(
        db, session_id=session_id, user_id=user.id)
    estimate_text = existing.topic if existing is not None else session_id
    if existing is not None:
        for m in pbl_session_out(existing)["milestones"]:
            if m.get("id") == milestone_id:
                estimate_text += str(m.get("submission") or "")

    async def _guard():
        try:
            active, active_new = await claim_run_idempotency(
                user.id, "learn-pbl-review-active",
                f"{session_id}:{milestone_id}")
        except RuntimeError as exc:
            raise _PreEffectRefusal(503, str(exc)) from exc
        if not active_new:
            raise _PreEffectRefusal(
                409, "This milestone is already being reviewed, so "
                     "it was not started again. Try again in a moment.")
        active_id = active["id"] if active else None
        # Fresh state check under the mutex: only a submitted
        # milestone spends; anything else refuses pre-effect.
        row = existing
        if row is not None:
            await db.refresh(row)
        milestone = None
        if row is not None:
            milestone = next(
                (m for m in pbl_session_out(row)["milestones"]
                 if m.get("id") == milestone_id), None)
        if milestone is None or milestone.get("status") != "submitted":
            await release_run_idempotency(active_id)
            raise _PreEffectRefusal(
                400, "Only a submitted milestone can be reviewed."
                if milestone is not None else "Unknown PBL session.")

        async def _release():
            await release_run_idempotency(active_id)

        return _release

    async def _produce():
        row = await review_milestone(
            db, session_id=session_id, milestone_id=milestone_id,
            model_id=model_id, user_id=user.id)
        return {**pbl_session_out(row),
                "recipient": recipient_for_model(model_id)}

    return await _learn_once(
        user, scope="learn-pbl-review", label="milestone review",
        key=payload.idempotency_key, text=estimate_text,
        model_id=model_id, calls=1, output_tokens=1500,
        produce=_produce, guard=_guard)


# ------------------------------------------- P8-RESEARCH-1 (C23 depth)

class ProgressIn(BaseModel):
    kind: str = Field(default="lesson", max_length=30)
    topic: str = Field(min_length=1, max_length=500)
    # FIX32-BACKEND: inf (1e999) passed ge=0, stored as REAL
    # infinity and rode back out as invalid JSON.
    position: float = Field(default=0.0, ge=0, le=1e12,
                            allow_inf_nan=False)
    position_label: str = Field(default="", max_length=200)
    completed: bool = False
    score: float | None = Field(default=None, ge=0, le=1,
                                allow_inf_nan=False)


@router.post("/learn/progress")
async def record_learner_progress(payload: ProgressIn,
                                  db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    """Record/sync learner progress (position, completion, score).
    Idempotent upsert; completion is sticky."""
    _require_learn()
    from backend.learn.progress import progress_out, record_progress

    try:
        row = await record_progress(
            db, user_id=str(user.id), kind=payload.kind,
            topic=payload.topic, position=payload.position,
            position_label=payload.position_label,
            completed=payload.completed, score=payload.score)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return progress_out(row)


@router.get("/learn/progress")
async def learner_progress(db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """Progress list + completion summary + resume candidates."""
    _require_learn()
    from backend.learn.progress import (
        list_progress, progress_out, progress_summary)

    rows = await list_progress(db, user_id=str(user.id))
    return {"progress": [progress_out(r) for r in rows],
            "summary": progress_summary(rows)}
