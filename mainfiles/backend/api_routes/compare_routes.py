"""
api_routes/compare_routes.py — parallel model comparison + Arena (Phase 6.4c).
"""
from __future__ import annotations

import asyncio
import json
import random
import time
import uuid
from datetime import datetime, UTC

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, desc
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import AsyncSessionLocal, get_db
from ..models import ArenaResult, BlindPreference
from ..response_events import normalize_error
from .common import router


# P3-35 (blind compare): server-side blind runs. The mapping
# letter -> real model id lives ONLY here, keyed by run id + owner
# — the client never receives it until it votes, so no model name,
# provider name, or distinguishing metadata can leak into the blind
# response or the DOM. Runs expire after 30 minutes; the store is
# in-memory like fit_routes._PULLS (single-process app).
_BLIND_RUN_TTL_S = 30 * 60
_BLIND_RUNS: dict[str, dict] = {}
_MAX_BLIND_RUNS = 512
_BLIND_LETTERS = ["A", "B", "C", "D"]


def _prune_blind_runs(now: float | None = None) -> None:
    now = time.monotonic() if now is None else now
    for run_id in [rid for rid, run in _BLIND_RUNS.items()
                   if now - run["created_monotonic"] > _BLIND_RUN_TTL_S]:
        del _BLIND_RUNS[run_id]


def _get_blind_run(run_id: str, user_id: str) -> dict:
    """A blind run, only for its owner — another account gets the
    same 404 as an unknown id (SG-0010 precedent)."""
    _prune_blind_runs()
    run = _BLIND_RUNS.get(run_id)
    if run is None or run["user_id"] != user_id:
        raise HTTPException(status_code=404, detail="Unknown blind run")
    return run


def _scrub_blind_text(text: str, run: dict) -> str:
    """Replace any occurrence of the run's model ids/names with the
    letter label (D-P335-10): a synthesis model asked to name its
    sources — or a provider error naming the model — must not leak
    identities into a blind response. Longest identifiers first;
    bare tails shorter than 3 chars are skipped (too generic)."""
    for letter, model in run["mapping"].items():
        label = f"Model {letter}"
        idents = {model, model.rsplit("::", 1)[-1], model.rsplit("/", 1)[-1]}
        for ident in sorted((i for i in idents if i and len(i) >= 3),
                            key=len, reverse=True):
            text = text.replace(ident, label)
    return text


def _leaderboard_from(results) -> dict:
    """Win rates from vote rows (ArenaResult or BlindPreference)."""
    wins: dict[str, int] = {}
    losses: dict[str, int] = {}
    for r in results:
        wins[r.winner_model] = wins.get(r.winner_model, 0) + 1
        losses[r.loser_model] = losses.get(r.loser_model, 0) + 1
    leaderboard = []
    for model in set(list(wins.keys()) + list(losses.keys())):
        w = wins.get(model, 0)
        l = losses.get(model, 0)
        total = w + l
        leaderboard.append({
            "model": model,
            "wins": w,
            "losses": l,
            "win_rate": round(w / total, 3) if total else 0,
        })
    leaderboard.sort(key=lambda x: x["win_rate"], reverse=True)
    return {"leaderboard": leaderboard, "total_votes": len(results)}


def _new_blind_run(payload, user) -> tuple[str, dict, list, dict]:
    """Register a blind run (P3-76 shared by /compare and
    /compare/stream): server shuffles models into letter slots; the
    mapping stays in _BLIND_RUNS until the vote."""
    order = list(payload.models)
    random.SystemRandom().shuffle(order)
    letters = _BLIND_LETTERS[:len(order)]
    mapping = dict(zip(letters, order, strict=True))
    run = {"user_id": user.id, "mapping": mapping,
           "models": list(payload.models), "prompt": payload.prompt,
           "created_monotonic": time.monotonic()}
    run_id = uuid.uuid4().hex[:16]
    _prune_blind_runs()
    # P9-BACKEND: TTL alone does not bound a burst inside the window.
    while len(_BLIND_RUNS) >= _MAX_BLIND_RUNS:
        _BLIND_RUNS.pop(next(iter(_BLIND_RUNS)), None)
    _BLIND_RUNS[run_id] = run
    return run_id, run, order, {m: letter for letter, m in mapping.items()}


def _blind_frame(event: dict, model_id: str, blind_run, letter_of: dict) -> dict:
    """One stream frame: blind runs carry the letter, never the model,
    and text/error are scrubbed of identities (P3-76)."""
    if blind_run is None:
        return event
    event = {k: v for k, v in event.items() if k != "model"}
    event["letter"] = letter_of[model_id]
    if event.get("text"):
        event["text"] = _scrub_blind_text(event["text"], blind_run)
    if event.get("error"):
        event["error"] = _scrub_blind_text(event["error"], blind_run)
    return event


def _compare_start_frame(payload, blind_run, blind_run_id, letter_of) -> str:
    """The compare_start SSE frame: letters only when blind."""
    if blind_run is not None:
        event = {"type": "compare_start", "blind": True,
                 "run_id": blind_run_id, "letters": sorted(letter_of.values())}
    else:
        event = {"type": "compare_start", "models": payload.models}
    return f"data: {json.dumps(event)}\n\n"


class CompareIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    models: list[str] = Field(min_length=2, max_length=4)
    max_tokens: int = Field(default=500, gt=0, le=128_000)
    # P3-35 (blind compare, D-P335-9): blind runs use exactly two
    # models and return letter-labelled outputs with NO model or
    # provider identity anywhere in the response.
    blind: bool = False

    @field_validator("prompt")
    @classmethod
    def strip_prompt(cls, prompt: str) -> str:
        if not (prompt := prompt.strip()):
            raise ValueError("Enter a prompt.")
        return prompt

    @field_validator("models")
    @classmethod
    def require_distinct_models(cls, models: list[str]) -> list[str]:
        if any(not model or model != model.strip() for model in models) or len(set(models)) != len(models):
            raise ValueError("Choose distinct model IDs.")
        return models

    @model_validator(mode="after")
    def blind_needs_two(self):
        if self.blind and len(self.models) != 2:
            raise ValueError("Blind comparison uses exactly two models.")
        return self


class CompareStreamIn(CompareIn):
    """Stream payload for one-model retries of a failed leg (SG-0388, D-CR-13).

    The non-streaming /compare keeps CompareIn (min 2): a comparison needs
    at least two models. A retry of one failed leg is not a new comparison,
    so the stream endpoint accepts a single model; the per-model framing
    already handles any number of models.
    """

    models: list[str] = Field(min_length=1, max_length=4)


@router.post("/compare")
async def compare_models(
    payload: CompareIn,
    user=Depends(get_current_user),
):
    """Run the same prompt against multiple models in parallel (non-streaming)."""
    from ..llm import sanitize_error, stream_completion

    async def _run_one(model_id: str) -> dict:
        started = time.monotonic()
        parts = []
        try:
            async with AsyncSessionLocal() as db:
                async for chunk in stream_completion(
                    model_id, [{"role": "user", "content": payload.prompt}], db,
                    max_tokens=payload.max_tokens,
                    user_id=user.id, routing_rules=False,
                ):
                    text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
                    if text:
                        parts.append(text)
            if not "".join(parts).strip():
                raise ValueError("The model returned no reply.")
            return {
                "model": model_id,
                "output": "".join(parts),
                "elapsed_s": round(time.monotonic() - started, 2),
                "error": None,
            }
        except Exception as exc:
            return {
                "model": model_id,
                "output": "",
                "elapsed_s": round(time.monotonic() - started, 2),
                "error": sanitize_error(normalize_error(exc).message)[:500],
            }

    if payload.blind:
        # P3-35 (D-P335-2/D-P335-12): blind runs are non-streaming —
        # SSE frames carry model ids by design — and the server, not
        # the client, shuffles the models into letter slots (the
        # client picked the models, so a client-side shuffle would
        # still let it know the mapping). The response carries only
        # letters; the mapping stays in _BLIND_RUNS until the vote.
        run_id, run, order, letter_of = _new_blind_run(payload, user)
        results = await asyncio.gather(*(_run_one(m) for m in order))
        blind_results = [{
            "letter": letter_of[model],
            "output": _scrub_blind_text(res["output"], run),
            "elapsed_s": res["elapsed_s"],
            "error": _scrub_blind_text(res["error"], run) if res["error"] else None,
        } for model, res in zip(order, results, strict=True)]
        return {"blind": True, "run_id": run_id, "results": blind_results}

    results = await asyncio.gather(*(_run_one(m) for m in payload.models))
    return {"results": list(results)}


@router.post("/compare/stream")
async def compare_models_stream(
    payload: CompareStreamIn,
    user=Depends(get_current_user),
):
    """Stream parallel model comparison: per-model chunks as SSE.

    P3-76 (D-P3-76-2): ``blind=true`` streams letter slots end-to-end
    — frames carry ``letter`` (A/B), never a model id, and chunk/error
    text is scrubbed of identities. The mapping is registered in
    ``_BLIND_RUNS`` before streaming so vote/synthesis work unchanged.
    """
    from fastapi.responses import StreamingResponse
    from ..llm import sanitize_error, stream_completion
    import json as _json

    blind_run = None
    blind_run_id = None
    order = list(payload.models)
    letter_of: dict[str, str] = {}
    if payload.blind:
        blind_run_id, blind_run, order, letter_of = _new_blind_run(payload, user)

    def _frame(event: dict, model_id: str) -> dict:
        return _blind_frame(event, model_id, blind_run, letter_of)

    async def _gen():
        yield _compare_start_frame(payload, blind_run, blind_run_id, letter_of)

        async def _stream_one(model_id: str, queue: asyncio.Queue):
            started = time.monotonic()
            has_reply = False
            try:
                await queue.put(_frame({"type": "model_start", "model": model_id}, model_id))
                async with AsyncSessionLocal() as db:
                    async for chunk in stream_completion(
                        model_id, [{"role": "user", "content": payload.prompt}], db,
                        max_tokens=payload.max_tokens,
                        user_id=user.id, routing_rules=False,
                    ):
                        text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
                        if text:
                            has_reply = has_reply or bool(text.strip())
                            await queue.put(_frame({"type": "model_chunk", "model": model_id, "text": text}, model_id))
                if not has_reply:
                    raise ValueError("The model returned no reply.")
                await queue.put(_frame({
                    "type": "model_done", "model": model_id,
                    "elapsed_s": round(time.monotonic() - started, 2),
                }, model_id))
            except Exception as exc:
                await queue.put(_frame({
                    "type": "model_error", "model": model_id,
                    "error": sanitize_error(normalize_error(exc).message)[:500],
                }, model_id))
            finally:
                await queue.put(None)

        queue: asyncio.Queue = asyncio.Queue()
        tasks = [asyncio.create_task(_stream_one(m, queue)) for m in order]
        active = len(tasks)
        try:
            while active:
                event = await queue.get()
                if event is None:
                    active -= 1
                    continue
                yield f"data: {_json.dumps(event)}\n\n"
        finally:
            for t in tasks:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        done = {"type": "compare_done"}
        if blind_run is not None:
            done.update({"blind": True, "run_id": blind_run_id})
        yield f"data: {_json.dumps(done)}\n\n"

    return StreamingResponse(_gen(), media_type="text/event-stream")


class SynthesizeReplyIn(BaseModel):
    model: str = Field(min_length=1)
    output: str = Field(min_length=1, max_length=8000)


class SynthesizeIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    replies: list[SynthesizeReplyIn] = Field(min_length=2, max_length=4)
    synthesis_model: str = Field(min_length=1)
    max_tokens: int = Field(default=500, gt=0, le=128_000)
    # P3-35 (blind compare): when set, the replies' ``model`` fields
    # are the blind run's letters (A/B) and ``synthesis_model`` is a
    # letter too; the server resolves both through the run mapping.
    blind_run_id: str | None = Field(default=None, min_length=1)

    @field_validator("replies")
    @classmethod
    def require_distinct_reply_models(cls, replies: list[SynthesizeReplyIn]) -> list[SynthesizeReplyIn]:
        if len({r.model for r in replies}) != len(replies):
            raise ValueError("Each reply must come from a distinct model.")
        return replies


class AnalyzeIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    replies: list[SynthesizeReplyIn] = Field(min_length=2, max_length=4)

    @field_validator("replies")
    @classmethod
    def require_distinct_reply_models(cls, replies: list[SynthesizeReplyIn]) -> list[SynthesizeReplyIn]:
        if len({r.model for r in replies}) != len(replies):
            raise ValueError("Each reply must come from a distinct model.")
        return replies


@router.post("/compare/analyze")
async def analyze_compare(
    payload: AnalyzeIn,
    user=Depends(get_current_user),
):
    """Deterministic comparative analysis (SG-0230, D-VC-8).

    Compares the replies from a Compare run without any model call:
    per-reply stats, shared vs unique claims, disagreements (numeric
    conflicts, opposite verdicts), cited-source comparison, and a
    deterministic summary. Model-written synthesis stays a separate,
    live-model step (``/compare/synthesize``); this endpoint never
    calls a model and never substitutes a synthesis.
    """
    from ..compare_analysis import analyze_comparison

    return {"analysis": analyze_comparison(
        payload.prompt, [reply.model_dump() for reply in payload.replies])}


class ReviewIn(BaseModel):
    response: str = Field(min_length=1, max_length=8000)
    reviewer_model: str = Field(min_length=1)
    original_prompt: str | None = Field(default=None, min_length=1, max_length=8000)


def _parse_review_verdict(text: str) -> str:
    """Deterministic verdict parse (D-EVAL-4): first 'Verdict: X' line wins."""
    import re as _re

    for line in (text or "").splitlines():
        match = _re.match(r"\s*verdict\s*:\s*(sound|issues|uncertain)\b", line, _re.IGNORECASE)
        if match:
            return match.group(1).lower()
    match = _re.search(r"\bverdict\s*:\s*(sound|issues|uncertain)\b", text or "", _re.IGNORECASE)
    return match.group(1).lower() if match else "uncertain"


async def _collect_completion(model_id: str, messages: list[dict], user_id: str, max_tokens: int) -> str:
    """Collect one full completion (same chunk handling as /compare)."""
    from ..llm import stream_completion

    parts: list[str] = []
    async with AsyncSessionLocal() as db:
        async for chunk in stream_completion(
            model_id, messages, db, max_tokens=max_tokens, user_id=user_id, routing_rules=False,
        ):
            text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
            if text:
                parts.append(text)
    return "".join(parts)


@router.post("/compare/synthesize")
async def synthesize_compare(
    payload: SynthesizeIn,
    user=Depends(get_current_user),
):
    """Ensemble synthesis (SG-0713, D-EVAL-3): one model combines N replies.

    Uses the replies the caller already has (the Compare UI passes the
    streamed outputs — no model re-run). A failed synthesis call is a
    502 with the pinned error envelope (D-STAB7-3): the synthesis is
    the whole response of this endpoint, so the review endpoint's rule
    governs it — the old 200-with-``synthesis: null`` + ``error``
    body could not be told apart from a success without knowing this
    endpoint. No stitched-together fake synthesis is substituted.
    """
    from ..llm import sanitize_error

    if payload.blind_run_id:
        # P3-35 (D-P335-10): blind synthesis. The replies and the
        # synthesis model arrive as letters; the prompt never asks
        # for model names, and the returned text is scrubbed of any
        # model id/name the synthesis model wrote anyway — a
        # "Based on:" line must not leak identities before the vote.
        run = _get_blind_run(payload.blind_run_id, user.id)
        mapping = run["mapping"]
        letters = []
        for reply in payload.replies:
            letter = reply.model.strip().upper()
            if letter not in mapping:
                raise HTTPException(
                    status_code=422,
                    detail="Replies must be labelled with the blind run's letters (A, B).",
                )
            letters.append(letter)
        synth_letter = payload.synthesis_model.strip().upper()
        if synth_letter not in mapping:
            raise HTTPException(
                status_code=422,
                detail="Choose the synthesis model by its letter (A or B).",
            )
        sources = [{"letter": letter, "chars": len(reply.output)}
                   for letter, reply in zip(letters, payload.replies, strict=True)]
        joined = "\n\n".join(
            f"--- Reply {letter} ---\n{reply.output}"
            for letter, reply in zip(letters, payload.replies, strict=True)
        )
        messages = [{
            "role": "user",
            "content": (
                "Combine the following model replies to the user's prompt into "
                "one synthesised answer. Keep the strongest points from each "
                "reply, resolve contradictions by stating them. Refer to the "
                "replies only as Reply A and Reply B — do not name any model. "
                "End with a short 'Based on: Reply A and Reply B.' line.\n\n"
                f"User prompt: {payload.prompt}\n\n{joined}"
            ),
        }]
        try:
            synthesis = await _collect_completion(
                mapping[synth_letter], messages, user.id, payload.max_tokens,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=sanitize_error(normalize_error(exc).message)[:500],
            ) from exc
        if not synthesis.strip():
            raise HTTPException(
                status_code=502,
                detail="The synthesis model returned no reply.",
            )
        return {
            "synthesis": _scrub_blind_text(synthesis, run),
            "synthesis_model": synth_letter,
            "sources": sources,
            "blind": True,
            "error": None,
        }

    sources = [
        {"model": reply.model, "chars": len(reply.output)}
        for reply in payload.replies
    ]
    joined = "\n\n".join(
        f"--- Reply from {reply.model} ---\n{reply.output}"
        for reply in payload.replies
    )
    messages = [{
        "role": "user",
        "content": (
            "Combine the following model replies to the user's prompt into "
            "one synthesised answer. Keep the strongest points from each "
            "reply, resolve contradictions by stating them, and end with a "
            "short 'Based on:' line naming the models that contributed.\n\n"
            f"User prompt: {payload.prompt}\n\n{joined}"
        ),
    }]
    try:
        synthesis = await _collect_completion(
            payload.synthesis_model, messages, user.id, payload.max_tokens,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=sanitize_error(normalize_error(exc).message)[:500],
        ) from exc
    if not synthesis.strip():
        raise HTTPException(
            status_code=502,
            detail="The synthesis model returned no reply.",
        )
    return {
        "synthesis": synthesis,
        "synthesis_model": payload.synthesis_model,
        "sources": sources,
        "error": None,
    }


@router.post("/compare/review")
async def review_response(
    payload: ReviewIn,
    user=Depends(get_current_user),
):
    """Independent review (SG-0714, D-EVAL-4): a second model critiques a reply.

    The reviewer must begin with ``Verdict: sound|issues|uncertain``;
    the verdict is parsed deterministically from that line (unparseable
    -> ``uncertain``). A failed reviewer call is a 502 — the review is
    the whole response here; synthesis follows the same rule since
    D-STAB7-3 (its 200-with-error body is retired).
    """
    from ..llm import sanitize_error

    context = (
        f"Original user prompt: {payload.original_prompt}\n\n"
        if payload.original_prompt
        else ""
    )
    messages = [{
        "role": "user",
        "content": (
            "Review the following response independently. Check it for "
            "factual errors, missing steps, and claims it does not support. "
            "Begin your reply with exactly one line: 'Verdict: sound' if "
            "the response is correct and complete, 'Verdict: issues' if it "
            "has errors or gaps, or 'Verdict: uncertain' if you cannot tell. "
            "Then give your critique.\n\n"
            f"{context}Response to review:\n{payload.response}"
        ),
    }]
    try:
        critique = await _collect_completion(
            payload.reviewer_model, messages, user.id, 500,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=sanitize_error(normalize_error(exc).message)[:500],
        ) from exc
    if not critique.strip():
        raise HTTPException(status_code=502, detail="The reviewer returned no reply.")
    return {
        "verdict": _parse_review_verdict(critique),
        "critique": critique,
        "reviewer_model": payload.reviewer_model,
    }


class ArenaVoteIn(BaseModel):
    prompt: str = Field(min_length=1)
    # Open vote: winner/loser model ids. Blind vote: these stay
    # empty and the pick arrives as blind_run_id + winner_letter
    # instead — the server resolves the letter through the run
    # mapping (P3-35, D-P335-2).
    winner_model: str | None = Field(default=None, min_length=1)
    loser_model: str | None = Field(default=None, min_length=1)
    models_compared: list[str] = Field(min_length=2)
    idempotency_key: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    blind_run_id: str | None = Field(default=None, min_length=1)
    winner_letter: str | None = Field(default=None, min_length=1, max_length=1)


@router.post("/arena/vote", status_code=201)
async def arena_vote(
    payload: ArenaVoteIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Record an Arena vote (which model won).

    Blind vote (P3-35): pass ``blind_run_id`` + ``winner_letter``
    instead of model ids. The letter is resolved server-side through
    the run's mapping, stored as a BlindPreference row for the owner
    only (D-P335-7 — blind picks never touch the open Arena
    leaderboard), and the response reveals the mapping so the UI can
    un-blind the cards.
    """
    user_id = user.id
    if payload.blind_run_id:
        return await _arena_blind_vote(payload, db, user_id)
    if not payload.winner_model or not payload.loser_model:
        raise HTTPException(
            status_code=422, detail="Choose a winner and a loser model.")
    vote_id = uuid.uuid4().hex[:12]
    if payload.idempotency_key:
        vote_id = uuid.uuid5(
            uuid.NAMESPACE_URL, f"sangam:arena:{user_id}:{payload.idempotency_key}",
        ).hex[:26]
    prompt = payload.prompt[:500]
    compared = ",".join(payload.models_compared)
    result = ArenaResult(
        id=f"arena-{vote_id}",
        user_id=user_id,
        prompt=prompt,
        winner_model=payload.winner_model,
        loser_model=payload.loser_model,
        models_compared=compared,
        created_at=datetime.now(UTC),
    )
    db.add(result)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        if not payload.idempotency_key:
            raise
        saved = await db.get(ArenaResult, f"arena-{vote_id}")
        if saved is None or saved.user_id != user_id:
            raise
        if (saved.prompt, saved.winner_model, saved.loser_model, saved.models_compared) != (
            prompt, payload.winner_model, payload.loser_model, compared,
        ):
            raise HTTPException(status_code=409, detail="This comparison already has a saved vote.") from None
    return {"id": f"arena-{vote_id}"}


async def _arena_blind_vote(payload: ArenaVoteIn, db: AsyncSession, user_id: str) -> dict:
    """Blind vote (P3-35): resolve the letter through the run's
    mapping and store a BlindPreference row for the owner only."""
    run = _get_blind_run(payload.blind_run_id, user_id)
    letter = (payload.winner_letter or "").strip().upper()
    mapping = run["mapping"]
    if letter not in mapping:
        raise HTTPException(
            status_code=422, detail="Pick a winner: A or B.")
    winner = mapping[letter]
    loser = next(m for m in run["models"] if m != winner)
    compared = ",".join(run["models"])
    prompt = payload.prompt[:500]
    vote_id = uuid.uuid4().hex[:12]
    if payload.idempotency_key:
        vote_id = uuid.uuid5(
            uuid.NAMESPACE_URL, f"sangam:blind:{user_id}:{payload.idempotency_key}",
        ).hex[:26]
    result = BlindPreference(
        id=f"blind-{vote_id}",
        user_id=user_id,
        prompt=prompt,
        winner_model=winner,
        loser_model=loser,
        models_compared=compared,
        created_at=datetime.now(UTC),
    )
    db.add(result)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        if not payload.idempotency_key:
            raise
        saved = await db.get(BlindPreference, f"blind-{vote_id}")
        if saved is None or saved.user_id != user_id:
            raise
        if (saved.prompt, saved.winner_model, saved.loser_model, saved.models_compared) != (
            prompt, winner, loser, compared,
        ):
            raise HTTPException(status_code=409, detail="This comparison already has a saved vote.") from None
    return {"id": f"blind-{vote_id}", "blind": True,
            "winner_model": winner, "loser_model": loser,
            "reveal": dict(mapping)}


@router.get("/arena/leaderboard")
async def arena_leaderboard(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
    blind: bool = False,
):
    """Get Arena leaderboard (win rates by model).

    ``blind=true`` (P3-35) returns the caller's BLIND win rates from
    their BlindPreference rows instead — the per-account routing
    preference signal, visible but kept apart from the open board
    (D-P335-7).
    """
    if blind:
        results = (
            await db.execute(
                select(BlindPreference)
                .where(BlindPreference.user_id == user.id)
                .order_by(desc(BlindPreference.created_at))
                .limit(1000)
            )
        ).scalars().all()
        board = _leaderboard_from(results)
        board["blind"] = True
        return board

    results = (
        await db.execute(
            select(ArenaResult)
            .where(ArenaResult.user_id == user.id)
            .order_by(desc(ArenaResult.created_at))
            .limit(1000)
        )
    ).scalars().all()
    return _leaderboard_from(results)
