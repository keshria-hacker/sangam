"""
api_routes/typed_decisions_routes.py — typed decisions API (P3-68).

* ``GET /api/decisions/engines`` — provider + local engine status.
  The local engine reports ``not-evaluated`` unless it is reachable
  AND evaluated on Sangam's own cases (no bench exists in this batch,
  so it is ``not-evaluated`` here).
* ``POST /api/decisions/ask`` — ask one typed decision via an engine;
  the routing (acted vs routed-to-human) is applied and recorded.
* ``POST /api/decisions/photo-vs-record`` — reference + target image
  (base64, the /image/describe pattern) + optional record text in, a
  ``choice`` decision (match / mismatch / can't-tell as unknown) out.
* ``GET /api/decisions`` — the caller's recent decisions.
* ``POST /api/decisions/{id}/confirm`` — the user confirms or corrects
  a decision; the ONLY way an outcome becomes known.
* ``GET /api/decisions/calibration`` — counts and rates ONLY from
  measured Sangam decisions; zero known outcomes says so, no accuracy
  is claimed, and no imajev benchmark number is quoted anywhere.
"""

import base64

from starlette.concurrency import run_in_threadpool
from typing import Any

from backend import llm
from backend.auth import get_current_user
from backend.database import get_db
from backend.single_call_once import KeyedIn, PreEffectRefusal, run_create_once
from backend.typed_decisions import (
    DEFAULT_LOCAL_BASE_URL,
    DEFAULT_LOCAL_MODEL,
    DecisionRecord,
    LocalDecisionEngine,
    LocalEngineNotEvaluated,
    ProviderDecisionEngine,
    abstain_payload,
    ask_decision,
    calibration_summary,
    confirm_decision,
    decision_to_dict,
    local_engine_status,
    validate_threshold,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .common import router

MAX_IMAGE_BYTES = 10_000_000


class AskDecisionIn(KeyedIn):
    question: str
    question_type: str = "choice"
    allowed_answers: list[str]
    evidence: dict | None = None
    threshold: float | None = None
    engine: str = "provider"
    # Score questions only: [lo, hi]; required by validation when
    # question_type is "score".
    score_range: list[float] | None = None


class PhotoVsRecordIn(KeyedIn):
    reference_image_b64: str
    target_image_b64: str
    record_text: str | None = None
    threshold: float | None = None
    engine: str = "provider"


class ConfirmDecisionIn(BaseModel):
    verdict: str


def _decode_b64(value: str | None, field: str) -> bytes:
    """Decode a base64 image (the /image/describe pattern, with a cap)."""
    if not value:
        raise HTTPException(
            status_code=422, detail=f"{field} (base64 image) is required")
    try:
        raw = base64.b64decode(value, validate=False)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=422, detail=f"{field} is not valid base64") from exc
    if len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=422, detail=f"{field} exceeds the 10 MB image cap")
    if len(raw) < 8:
        raise HTTPException(
            status_code=422, detail=f"{field} is too small to be an image")
    return raw


async def _decode_b64_async(value: str | None, field: str) -> bytes:
    """FIX14-SPEED: large base64 decodes off the event loop (see
    image_routes._decode_b64_async)."""
    if value and len(value) > 262_144:
        return await run_in_threadpool(_decode_b64, value, field)
    return _decode_b64(value, field)


def _image_part(raw: bytes) -> dict:
    """One image_url part: mime sniffed from magic bytes, never guessed."""
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        mime = "image/png"
    elif raw[:3] == b"\xff\xd8\xff":
        mime = "image/jpeg"
    else:
        mime = "image/png"
    return {"mime": mime, "data_b64": base64.b64encode(raw).decode()}


async def _image_parts_async(reference: bytes, target: bytes) -> list[dict]:
    """FIX29-B: the decode hops threads for large payloads
    (_decode_b64_async) but the re-encode for the provider payload
    ran on the loop — 2 x 10 MB measured ~83 ms here (the
    /image/describe FIX17 shape, missed here). Same threshold."""
    if len(reference) + len(target) > 262_144:
        return await run_in_threadpool(
            lambda: [_image_part(reference), _image_part(target)])
    return [_image_part(reference), _image_part(target)]


async def _resolve_engine(payload_engine: str, db: AsyncSession,
                          user: Any) -> tuple[Any, str]:
    """Build the requested engine, or 422/503 with the honest reason.

    The local engine is refused (422) while ``not-evaluated`` — it
    never serves a decision on unmeasured calibration. The provider
    engine needs a configured chat model (503 when none).
    """
    name = (payload_engine or "provider").strip().lower()
    if name == "local":
        status = await local_engine_status(
            DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL)
        if status["status"] != "available":
            raise HTTPException(status_code=422, detail=status["reason"])
        return LocalDecisionEngine(DEFAULT_LOCAL_BASE_URL,
                                   DEFAULT_LOCAL_MODEL), "local"
    if name != "provider":
        raise HTTPException(
            status_code=422,
            detail="That decision engine is not supported. Use provider or local.")  # P51B55-B plain words
    try:
        model_id = await llm.default_model_id(db, user_id=user.id)
    except Exception:  # noqa: BLE001 — a key lookup failure is "no model"
        model_id = None
    if not model_id:
        raise HTTPException(
            status_code=503,
            detail="No chat model is configured for typed decisions. "
                   "Add a provider key first.")
    return ProviderDecisionEngine(model_id, db, user.id), "provider"


@router.get("/decisions/engines")
async def get_decision_engines(db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """Provider + local engine status for the caller."""
    try:
        model_id = await llm.default_model_id(db, user_id=user.id)
    except Exception:  # noqa: BLE001
        model_id = None
    local = await local_engine_status(
        DEFAULT_LOCAL_BASE_URL, DEFAULT_LOCAL_MODEL)
    return {
        "provider": {
            "status": "available" if model_id else "unavailable",
            "model_id": model_id,
            "reason": (None if model_id else
                       "No chat model is configured for typed decisions."),
        },
        "local": local,
    }


@router.get("/decisions")
async def list_decisions(limit: int = 50,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """The caller's recent typed decisions, newest first."""
    limit = max(1, min(int(limit or 50), 100))
    rows = (await db.execute(
        select(DecisionRecord)
        .where(DecisionRecord.user_id == user.id)
        .order_by(desc(DecisionRecord.created_at),
                  desc(DecisionRecord.id))
        .limit(limit)
    )).scalars().all()
    return {"decisions": [decision_to_dict(r) for r in rows]}


async def _reserve_model(payload_engine: str, db: AsyncSession,
                         user: Any) -> str | None:
    """Model to reserve against before the claim (P42): the local
    engine is local/free (never cap-refused); the provider engine
    reserves its resolved model, or None when none is configured
    (produce then refuses pre-effect, intent unburned)."""
    name = (payload_engine or "provider").strip().lower()
    if name == "local":
        return "local::typed-decision"
    if name != "provider":
        raise HTTPException(
            status_code=422,
            detail="That decision engine is not supported. Use provider or local.")  # P51B55-B plain words
    try:
        return await llm.default_model_id(db, user_id=user.id)
    except Exception:  # noqa: BLE001 — a key lookup failure is "no model"
        return None


def _prevalidate(question: str, question_type: str,
                 allowed_answers: list[str],
                 score_range: list[float] | None) -> None:
    """Static shape refuses pre-claim, before any spend (P42)."""
    try:
        abstain_payload(
            question=question, question_type=question_type,
            allowed_answers=allowed_answers, score_range=score_range)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/decisions/ask")
async def ask_typed_decision(payload: AskDecisionIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """Ask one typed decision; the routing is applied and recorded."""
    if payload.threshold is not None:
        try:
            validate_threshold(payload.threshold)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    _prevalidate(payload.question, payload.question_type,
                 payload.allowed_answers, payload.score_range)
    model_id = await _reserve_model(payload.engine, db, user)
    shown_once: dict = {}

    async def _produce():
        try:
            engine, engine_name = await _resolve_engine(
                payload.engine, db, user)
        except HTTPException as exc:
            raise PreEffectRefusal(
                exc.status_code, str(exc.detail)) from exc
        try:
            record = await ask_decision(
                db=db, user_id=user.id, question=payload.question,
                question_type=payload.question_type,
                allowed_answers=payload.allowed_answers,
                evidence=payload.evidence, threshold=payload.threshold,
                engine=engine, engine_name=engine_name,
                score_range=payload.score_range)
        except LocalEngineNotEvaluated as exc:
            raise PreEffectRefusal(422, str(exc)) from exc
        except ValueError as exc:
            raise PreEffectRefusal(422, str(exc)) from exc
        shown_once.update(record)
        return record

    return await run_create_once(
        user.id, scope="typed-decision-ask", label="typed decision",
        kind="decision", key=payload.idempotency_key,
        produce=_produce, shown_once=shown_once, status_code=200,
        text=payload.question, model_id=model_id, output_tokens=1024)


@router.post("/decisions/photo-vs-record")
async def photo_vs_record(payload: PhotoVsRecordIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Does this target image match this reference image / record?

    Reference + target image (base64) in, a ``choice`` decision out
    (``match`` / ``mismatch``; can't-tell is the ``unknown`` mass).
    Runs through the same engine interface as every typed decision —
    no new vision pipeline, no new model. A model that cannot read
    the images abstains with the reason recorded, never guesses.
    """
    if payload.threshold is not None:
        try:
            validate_threshold(payload.threshold)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    reference = await _decode_b64_async(payload.reference_image_b64,
                            "reference_image_b64")
    target = await _decode_b64_async(payload.target_image_b64, "target_image_b64")
    model_id = await _reserve_model(payload.engine, db, user)
    evidence: dict[str, Any] = {
        "check": "photo-vs-record",
        "record_text": (payload.record_text or "")[:2000],
    }
    shown_once: dict = {}

    async def _produce():
        try:
            engine, engine_name = await _resolve_engine(
                payload.engine, db, user)
        except HTTPException as exc:
            raise PreEffectRefusal(
                exc.status_code, str(exc.detail)) from exc
        try:
            record = await ask_decision(
                db=db, user_id=user.id,
                question=("Do the reference image and the target image "
                          "show the same item described by the record?"),
                question_type="choice",
                allowed_answers=["match", "mismatch"],
                evidence=evidence,
                images=await _image_parts_async(reference, target),
                threshold=payload.threshold, engine=engine,
                engine_name=engine_name)
        except LocalEngineNotEvaluated as exc:
            raise PreEffectRefusal(422, str(exc)) from exc
        except ValueError as exc:
            raise PreEffectRefusal(422, str(exc)) from exc
        shown_once.update(record)
        return record

    return await run_create_once(
        user.id, scope="typed-decision-photo",
        label="photo decision", kind="decision",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=(payload.record_text or "")[:2000],
        model_id=model_id, output_tokens=1024)


@router.post("/decisions/{decision_id}/confirm")
async def confirm_typed_decision(decision_id: str, payload: ConfirmDecisionIn,
                                 db: AsyncSession = Depends(get_db),
                                 user=Depends(get_current_user)):
    """Confirm or correct a decision — the only way an outcome is known."""
    try:
        row = await confirm_decision(
            db, decision_id=decision_id, user_id=user.id,
            verdict=payload.verdict)
    except ValueError as exc:
        status = 409 if "already confirmed" in str(exc) else 422
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    if row is None:
        raise HTTPException(status_code=404, detail="decision not found")
    return decision_to_dict(row)


@router.get("/decisions/calibration")
async def get_calibration(db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Calibration report: counts and rates ONLY from measured decisions.

    Accuracy appears only over user-confirmed outcomes; with none
    known the report says so and claims no accuracy.
    """
    # FIX20-SPEED: grouped counts in SQL — the summary reads only
    # engine/outcome/abstained/user_verdict, but the old shape
    # loaded every record whole (question + three JSON blobs) and
    # parsed all of it (5,000 seeded: ~1.3 s median here). The
    # grouped rows carry _count weights into the same summary.
    grouped = (await db.execute(
        select(DecisionRecord.engine, DecisionRecord.outcome,
               DecisionRecord.abstained, DecisionRecord.user_verdict,
               func.count())
        .where(DecisionRecord.user_id == user.id)
        .group_by(DecisionRecord.engine, DecisionRecord.outcome,
                  DecisionRecord.abstained,
                  DecisionRecord.user_verdict))).all()
    records = [
        {"engine": engine, "outcome": outcome,
         "abstained": bool(abstained), "user_verdict": verdict,
         "_count": count}
        for engine, outcome, abstained, verdict, count in grouped]
    return calibration_summary(records)
