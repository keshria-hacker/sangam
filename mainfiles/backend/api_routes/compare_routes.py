"""
api_routes/compare_routes.py — parallel model comparison + Arena (Phase 6.4c).

P35-AUTO-AGENT: the compare family spent the model (up to 4 legs,
plus synthesis and review) with no client idempotency key and no
global budget reservation — a double-click, a lost response, or a
restored draft ran and spent again (the P34 leftover). All four
spend endpoints now reserve the worst case against the global
budget first (a refusal burns no intent and tells no concurrent
twin a phantom run started), then claim the intent; a replay
returns the original stored result, secret-scrubbed (blind runs:
letters only, same blind run id, mapping never stored), from the
durable run record (kind="compare"). Usage is not reported by the
completer, so reservations settle at zero (team/debate precedent)
— the gate bounds the start; no spend numbers are invented.
"""
from __future__ import annotations

import asyncio
import json
import random
import time
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from ..auth import get_current_user
from ..database import AsyncSessionLocal, get_db
from ..models import ArenaResult, BlindPreference
from ..response_events import normalize_error
from ..run_guardrails import (
    claim_run_idempotency,
    clean_client_idempotency_key,
    complete_run_idempotency,
    release_run_idempotency,
    reserve_budget,
    settle_and_release_claim,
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

_ModelId = Annotated[str, StringConstraints(min_length=1, max_length=200)]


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


# ---------------------------------------------------------------- P35 claim
# Reserve first, then claim (P34 debate/council pattern): a budget
# refusal burns no intent and a concurrent same-key twin is never
# told a run started that then refuses; the twin that loses the
# claim settles its own reservation at zero and replays the winner.
# A claim that cannot be decided fails closed (503).
async def _reserve_compare(user_id: str, text: str,
                           model_ids: list[str],
                           output_tokens: int) -> tuple:
    """One worst-case reservation per model leg (prices differ)."""
    reservation_ids: list[str] = []
    for model_id in model_ids:
        estimate = worst_case_estimate(
            text, steps=1, model_id=model_id,
            output_tokens_per_step=max(1, output_tokens))
        verdict = await reserve_budget(
            user_id, "global", None,
            estimated_tokens=estimate["estimated_tokens"],
            estimated_cost_usd=estimate["estimated_cost_usd"])
        if not verdict.allowed:
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            raise HTTPException(status_code=429, detail=verdict.reason)
        reservation_ids.extend(verdict.reservation_ids)
    return tuple(reservation_ids)


async def _claim_compare(user_id: str, scope: str, key: str | None,
                         resource_id: str, reservation_ids):
    if not key:
        return None, True
    try:
        return await claim_run_idempotency(
            user_id, scope, key, resource_id=resource_id)
    except RuntimeError as exc:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        raise HTTPException(status_code=503, detail=str(exc)) from exc


_STORED_CHUNK = 1800


def _stored_steps(tool: str, payload: dict) -> list[dict]:
    """Chunk one result dict into recorded steps for stored replay.

    Scrubbed BEFORE chunking: a labelled secret split across a
    chunk boundary would otherwise reassemble on replay. Blind
    payloads carry letters + the blind run id only — the mapping
    itself is never stored, so the record cannot un-blind a run."""
    text = scrub_replay_value(json.dumps(payload, default=str))
    steps: list[dict] = []
    for start in range(0, len(text), _STORED_CHUNK):
        append_step(steps, {"kind": "tool_result", "tool": tool,
                            "content": text[start:start + _STORED_CHUNK]})
    return steps


async def _load_stored(user_id: str, run_id: str | None,
                       tool: str) -> tuple[dict | None, dict | None]:
    """(stored payload, run record) for a replay, owner-scoped."""
    run = await load_replay_run(user_id, run_id)
    if not run:
        return None, None
    chunks = [s.get("content") or "" for s in run.get("steps", [])
              if s.get("tool") == tool]
    if not chunks:
        return None, run
    try:
        payload = json.loads("".join(chunks))
    except (ValueError, TypeError):
        return None, run
    return (payload if isinstance(payload, dict) else None), run


async def _replay_compare(user_id: str, claim: dict, tool: str,
                          label: str):
    """Answer a replayed compare intent from the original record."""
    stored, run = await _load_stored(
        user_id, claim.get("resource_id"), tool)
    if stored is not None:
        # A blind payload's run_id is the blind run (vote/synthesis
        # address it); the durable record id rides alongside.
        return {**stored,
                "run_id": stored.get("run_id")
                or claim.get("resource_id"),
                "record_id": claim.get("resource_id"),
                "deduplicated": True,
                "detail": f"This {label} already ran, so it was not "
                          "run again. Showing the original."}
    status = (run or {}).get("status") or claim.get("outcome") or (
        "error" if claim.get("status") == "failed" else "running")
    if status == "running":
        # Plain 409, not a fake empty result: the draft is kept and
        # the same intent key replays the stored result once it lands.
        return JSONResponse(status_code=409, content={
            "deduplicated": True, "status": "running",
            "run_id": claim.get("resource_id"),
            "detail": f"This {label} already started, so it was not "
                      "started again. Try again in a moment to see "
                      "its result."})
    return JSONResponse(status_code=502, content={
        "deduplicated": True, "status": status,
        "run_id": claim.get("resource_id"),
        "detail": (run or {}).get("error") or claim.get("detail")
        or f"This {label} already ran and did not finish, so it "
           "was not run again."})


async def _finish_compare(claim_id, reservation_ids, run_id: str,  # noqa: PLR0913 — all inputs named
                          user_id: str, *, status: str,
                          error: str | None, payload: dict | None,
                          tool: str) -> None:
    """Close the durable record + claim; settle the hold at zero
    (usage unreported — team/debate precedent)."""
    await close_run(
        run_id, user_id,
        RunOutcome(status=status, error=error,
                   steps=_stored_steps(tool, payload)
                   if payload is not None else []), {})
    await settle_budget_reservations(reservation_ids, 0, 0.0)
    await complete_run_idempotency(
        claim_id, "done" if status == "done" else "failed",
        resource_id=run_id, outcome=status, detail=error or "")


class CompareIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    models: list[_ModelId] = Field(min_length=2, max_length=4)
    max_tokens: int = Field(default=500, gt=0, le=128_000)
    # P3-35 (blind compare, D-P335-9): blind runs use exactly two
    # models and return letter-labelled outputs with NO model or
    # provider identity anywhere in the response.
    blind: StrictBool = False  # FIX50-B
    # P35: one key per user intent; a replay returns the original
    # comparison instead of spending every leg again.
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)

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

    models: list[_ModelId] = Field(min_length=1, max_length=4)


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

    # P35: reserve the worst case per leg, then claim the intent.
    reservation_ids = await _reserve_compare(
        user.id, payload.prompt, list(payload.models),
        payload.max_tokens)
    minted_run_id = f"run-{uuid.uuid4().hex[:12]}"
    claim, is_new = await _claim_compare(
        user.id, "compare", payload.idempotency_key,
        minted_run_id, reservation_ids)
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        return await _replay_compare(
            user.id, claim, "compare-result", "comparison")
    claim_id = claim["id"] if claim else None
    await begin_run(user_id=user.id, kind="compare",
                    title=f"Compare — {payload.prompt}",
                    model=None, run_id=minted_run_id)
    status, error, out = "done", None, None
    try:
        if payload.blind:
            # P3-35 (D-P335-2/D-P335-12): blind runs are
            # non-streaming — SSE frames carry model ids by design
            # — and the server, not the client, shuffles the models
            # into letter slots (the client picked the models, so a
            # client-side shuffle would still let it know the
            # mapping). The response carries only letters; the
            # mapping stays in _BLIND_RUNS until the vote. P35:
            # registered only for the claim winner, so a replay
            # never re-rolls the mapping.
            blind_run_id, run, order, letter_of = _new_blind_run(
                payload, user)
            results = await asyncio.gather(
                *(_run_one(m) for m in order))
            blind_results = [{
                "letter": letter_of[model],
                "output": _scrub_blind_text(res["output"], run),
                "elapsed_s": res["elapsed_s"],
                "error": _scrub_blind_text(res["error"], run)
                if res["error"] else None,
            } for model, res in zip(order, results, strict=True)]
            out = {"blind": True, "run_id": blind_run_id,
                   "results": blind_results}
        else:
            results = await asyncio.gather(
                *(_run_one(m) for m in payload.models))
            out = {"results": list(results)}
    except Exception as exc:  # legs record their own errors; this
        # is the gather/record shell failing — recorded, then plain.
        from ..contracts import plain_failure_message  # noqa: PLC0415

        status, error = "error", plain_failure_message(
            exc, "That comparison could not finish. Your prompt was "
            "kept — try again, or pick another model.")
        raise HTTPException(status_code=502, detail=error) from exc
    finally:
        await _finish_compare(
            claim_id, reservation_ids, minted_run_id, user.id,
            status=status, error=error, payload=out,
            tool="compare-result")
    return {**out, "run_id": out.get("run_id") or minted_run_id,
            "record_id": minted_run_id, "deduplicated": False}


@router.post("/compare/stream")
async def compare_models_stream(  # noqa: PLR0915 — claim + replay + legs in one route
    payload: CompareStreamIn,
    user=Depends(get_current_user),
):
    """Stream parallel model comparison: per-model chunks as SSE.

    P3-76 (D-P3-76-2): ``blind=true`` streams letter slots end-to-end
    — frames carry ``letter`` (A/B), never a model id, and chunk/error
    text is scrubbed of identities. The mapping is registered in
    ``_BLIND_RUNS`` before streaming so vote/synthesis work unchanged.

    P35: reserve + claim before any leg starts; a replay re-streams
    the original stored legs (scrubbed) with a plain deduplicated
    marker instead of spending again. A stream that is never
    iterated settles the hold and releases the still-running claim
    in the response background, so the intent can retry for real.
    """
    import json as _json

    from fastapi.responses import StreamingResponse

    from ..llm import sanitize_error, stream_completion

    reservation_ids = await _reserve_compare(
        user.id, payload.prompt, list(payload.models),
        payload.max_tokens)
    minted_run_id = f"run-{uuid.uuid4().hex[:12]}"
    claim, is_new = await _claim_compare(
        user.id, "compare-stream", payload.idempotency_key,
        minted_run_id, reservation_ids)
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        stored, run = await _load_stored(
            user.id, claim.get("resource_id"), "compare-stream-result")
        status = (run or {}).get("status") or claim.get("outcome") or (
            "error" if claim.get("status") == "failed" else "running")

        async def _replay_gen():
            yield "data: " + _json.dumps({
                "type": "deduplicated", "deduplicated": True,
                "run_id": (stored or {}).get("run_id")
                or claim.get("resource_id"),
                "record_id": claim.get("resource_id"),
                "status": "done" if stored is not None else status,
                "detail": "This comparison already ran, so it was "
                          "not run again. Showing the original."
                          if stored is not None else
                          "This comparison already started, so it "
                          "was not started again. Try again in a "
                          "moment to see its result."
                          if status == "running" else
                          "This comparison already ran and did not "
                          "finish, so it was not run again."}) + "\n\n"
            if stored is not None:
                blind = bool(stored.get("blind"))
                if blind:
                    yield "data: " + _json.dumps({
                        "type": "compare_start", "blind": True,
                        "run_id": stored.get("run_id"),
                        "letters": [r.get("letter")
                                    for r in stored.get("results", [])],
                    }) + "\n\n"
                for res in stored.get("results", []):
                    ident = ({"letter": res.get("letter")} if blind
                             else {"model": res.get("model")})
                    yield "data: " + _json.dumps(
                        {"type": "model_start", **ident}) + "\n\n"
                    if res.get("error"):
                        yield "data: " + _json.dumps({
                            "type": "model_error", **ident,
                            "error": res["error"]}) + "\n\n"
                    else:
                        if res.get("output"):
                            yield "data: " + _json.dumps({
                                "type": "model_chunk", **ident,
                                "text": res["output"]}) + "\n\n"
                        yield "data: " + _json.dumps({
                            "type": "model_done", **ident,
                            "elapsed_s": res.get("elapsed_s", 0),
                        }) + "\n\n"
            done = {"type": "compare_done", "deduplicated": True,
                    "status": "done" if stored is not None else status}
            if stored is not None and stored.get("blind"):
                done.update({"blind": True,
                             "run_id": stored.get("run_id")})
            yield f"data: {_json.dumps(done)}\n\n"

        return StreamingResponse(_replay_gen(),
                                 media_type="text/event-stream")
    claim_id = claim["id"] if claim else None

    blind_run = None
    blind_run_id = None
    order = list(payload.models)
    letter_of: dict[str, str] = {}
    if payload.blind:
        blind_run_id, blind_run, order, letter_of = _new_blind_run(
            payload, user)

    def _frame(event: dict, model_id: str) -> dict:
        return _blind_frame(event, model_id, blind_run, letter_of)

    async def _gen():  # noqa: PLR0915 — recorded legs ride the stream
        # Recorded legs for stored replay (letters only when blind).
        legs: dict[str, dict] = {}
        completed = False
        await begin_run(user_id=user.id, kind="compare",
                        title=f"Compare — {payload.prompt}",
                        model=None, run_id=minted_run_id)
        try:
            yield _compare_start_frame(
                payload, blind_run, blind_run_id, letter_of)

            async def _stream_one(model_id: str, queue: asyncio.Queue):
                started = time.monotonic()
                has_reply = False
                parts: list[str] = []
                try:
                    await queue.put(_frame(
                        {"type": "model_start", "model": model_id},
                        model_id))
                    async with AsyncSessionLocal() as db:
                        async for chunk in stream_completion(
                            model_id,
                            [{"role": "user",
                              "content": payload.prompt}], db,
                            max_tokens=payload.max_tokens,
                            user_id=user.id, routing_rules=False,
                        ):
                            text = chunk if isinstance(chunk, str) \
                                else getattr(chunk, "text", None)
                            if text:
                                has_reply = has_reply or bool(
                                    text.strip())
                                parts.append(text)
                                await queue.put(_frame({
                                    "type": "model_chunk",
                                    "model": model_id, "text": text},
                                    model_id))
                    if not has_reply:
                        raise ValueError("The model returned no reply.")
                    elapsed = round(time.monotonic() - started, 2)
                    output = "".join(parts)
                    if blind_run is not None:
                        legs[model_id] = {
                            "letter": letter_of[model_id],
                            "output": _scrub_blind_text(
                                output, blind_run),
                            "elapsed_s": elapsed, "error": None}
                    else:
                        legs[model_id] = {
                            "model": model_id, "output": output,
                            "elapsed_s": elapsed, "error": None}
                    await queue.put(_frame({
                        "type": "model_done", "model": model_id,
                        "elapsed_s": elapsed,
                    }, model_id))
                except Exception as exc:
                    error = sanitize_error(
                        normalize_error(exc).message)[:500]
                    if blind_run is not None:
                        legs[model_id] = {
                            "letter": letter_of[model_id], "output": "",
                            "elapsed_s": round(
                                time.monotonic() - started, 2),
                            "error": _scrub_blind_text(
                                error, blind_run)}
                    else:
                        legs[model_id] = {
                            "model": model_id, "output": "",
                            "elapsed_s": round(
                                time.monotonic() - started, 2),
                            "error": error}
                    await queue.put(_frame({
                        "type": "model_error", "model": model_id,
                        "error": error,
                    }, model_id))
                finally:
                    await queue.put(None)

            queue: asyncio.Queue = asyncio.Queue()
            tasks = [asyncio.create_task(_stream_one(m, queue))
                     for m in order]
            active = len(tasks)
            try:
                while active:
                    event = await queue.get()
                    if event is None:
                        active -= 1
                        continue
                    yield f"data: {_json.dumps(event)}\n\n"
                completed = True
            finally:
                for t in tasks:
                    if not t.done():
                        t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            done = {"type": "compare_done", "deduplicated": False,
                    "record_id": minted_run_id}
            if blind_run is not None:
                done.update({"blind": True, "run_id": blind_run_id})
            yield f"data: {_json.dumps(done)}\n\n"
        finally:
            # Only a stream whose legs all settled stores a result;
            # a cancelled stream records the cancellation, so its
            # replay never shows a partial as the original.
            out = None
            if completed and len(legs) == len(order):
                out = {"results": [legs[m] for m in order]}
                if blind_run is not None:
                    out.update({"blind": True,
                                "run_id": blind_run_id})
            await _finish_compare(
                claim_id, reservation_ids, minted_run_id, user.id,
                status="done" if out is not None else "cancelled",
                error=None if out is not None else
                "The comparison stream was stopped before it finished.",
                payload=out, tool="compare-stream-result")

    return StreamingResponse(
        _gen(), media_type="text/event-stream",
        background=BackgroundTask(
            settle_and_release_claim, reservation_ids, claim_id))


class SynthesizeReplyIn(BaseModel):
    model: _ModelId
    output: str = Field(min_length=1, max_length=8000)


class SynthesizeIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    replies: list[SynthesizeReplyIn] = Field(min_length=2, max_length=4)
    synthesis_model: _ModelId
    max_tokens: int = Field(default=500, gt=0, le=128_000)
    # P3-35 (blind compare): when set, the replies' ``model`` fields
    # are the blind run's letters (A/B) and ``synthesis_model`` is a
    # letter too; the server resolves both through the run mapping.
    blind_run_id: str | None = Field(
        default=None, min_length=1, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)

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
    reviewer_model: _ModelId
    original_prompt: str | None = Field(default=None, min_length=1, max_length=8000)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def _key_not_reserved(cls, value):
        return clean_client_idempotency_key(value)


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
async def synthesize_compare(  # noqa: PLR0912, PLR0915 — blind + claim paths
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

    P35: reserve + claim exactly once; a replay returns the stored
    synthesis (scrubbed) instead of spending again, and a recorded
    failure replays as that failure.
    """
    from ..llm import sanitize_error

    blind_run = None
    model_id = payload.synthesis_model
    synth_label = payload.synthesis_model
    if payload.blind_run_id:
        # P3-35 (D-P335-10): blind synthesis. The replies and the
        # synthesis model arrive as letters; the prompt never asks
        # for model names, and the returned text is scrubbed of any
        # model id/name the synthesis model wrote anyway — a
        # "Based on:" line must not leak identities before the vote.
        try:
            blind_run = _get_blind_run(payload.blind_run_id, user.id)
        except HTTPException:
            if not payload.idempotency_key:
                raise
            # The blind run may have expired after the original
            # synthesis landed: a replay still answers from the
            # stored record instead of a bare 404 (and never
            # re-spends). A fresh intent releases and 404s plainly.
            reservation_ids = await _reserve_compare(
                user.id, payload.prompt, [payload.synthesis_model],
                payload.max_tokens)
            minted = f"run-{uuid.uuid4().hex[:12]}"
            claim, is_new = await _claim_compare(
                user.id, "compare-synthesize", payload.idempotency_key,
                minted, reservation_ids)
            await settle_budget_reservations(reservation_ids, 0, 0.0)
            if not is_new:
                return await _replay_compare(
                    user.id, claim, "compare-synthesize-result",
                    "synthesis")
            await release_run_idempotency(claim["id"] if claim else None)
            raise
        mapping = blind_run["mapping"]
        letters = []
        for reply in payload.replies:
            letter = reply.model.strip().upper()
            if letter not in mapping:
                raise HTTPException(
                    status_code=422,
                    detail="Replies must be labelled with the blind run's letters (A, B).",
                )
            letters.append(letter)
        synth_label = payload.synthesis_model.strip().upper()
        if synth_label not in mapping:
            raise HTTPException(
                status_code=422,
                detail="Choose the synthesis model by its letter (A or B).",
            )
        model_id = mapping[synth_label]
        sources = [{"letter": letter, "chars": len(reply.output)}
                   for letter, reply in zip(
                       letters, payload.replies, strict=True)]
        joined = "\n\n".join(
            f"--- Reply {letter} ---\n{reply.output}"
            for letter, reply in zip(
                letters, payload.replies, strict=True)
        )
        instruction = (
            "Combine the following model replies to the user's prompt into "
            "one synthesised answer. Keep the strongest points from each "
            "reply, resolve contradictions by stating them. Refer to the "
            "replies only as Reply A and Reply B — do not name any model. "
            "End with a short 'Based on: Reply A and Reply B.' line.\n\n"
            f"User prompt: {payload.prompt}\n\n{joined}"
        )
    else:
        sources = [
            {"model": reply.model, "chars": len(reply.output)}
            for reply in payload.replies
        ]
        joined = "\n\n".join(
            f"--- Reply from {reply.model} ---\n{reply.output}"
            for reply in payload.replies
        )
        instruction = (
            "Combine the following model replies to the user's prompt into "
            "one synthesised answer. Keep the strongest points from each "
            "reply, resolve contradictions by stating them, and end with a "
            "short 'Based on:' line naming the models that contributed.\n\n"
            f"User prompt: {payload.prompt}\n\n{joined}"
        )
    messages = [{"role": "user", "content": instruction}]

    reservation_ids = await _reserve_compare(
        user.id, instruction, [model_id], payload.max_tokens)
    minted_run_id = f"run-{uuid.uuid4().hex[:12]}"
    claim, is_new = await _claim_compare(
        user.id, "compare-synthesize", payload.idempotency_key,
        minted_run_id, reservation_ids)
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        return await _replay_compare(
            user.id, claim, "compare-synthesize-result", "synthesis")
    claim_id = claim["id"] if claim else None
    await begin_run(user_id=user.id, kind="compare",
                    title=f"Compare synthesis — {payload.prompt}",
                    model=None, run_id=minted_run_id)
    status, error, out = "done", None, None
    try:
        synthesis = await _collect_completion(
            model_id, messages, user.id, payload.max_tokens)
        if not synthesis.strip():
            raise ValueError("The synthesis model returned no reply.")  # noqa: TRY301
        out = {
            "synthesis": (_scrub_blind_text(synthesis, blind_run)
                          if blind_run is not None else synthesis),
            "synthesis_model": synth_label,
            "sources": sources,
            "error": None,
        }
        if blind_run is not None:
            out["blind"] = True
    except Exception as exc:
        from ..llm import InvalidModelIdError

        status = "error"
        if isinstance(exc, InvalidModelIdError):
            # FIX18-BACKEND: unusable model id = client input (422),
            # not a provider failure (502). FIX17 learn precedent.
            error = ("That model is not available. Pick a model in "
                     "Settings and try again.")
            raise HTTPException(status_code=422, detail=error) from exc
        error = sanitize_error(normalize_error(exc).message)[:500] \
            if not isinstance(exc, ValueError) else str(exc)
        raise HTTPException(status_code=502, detail=error) from exc
    finally:
        await _finish_compare(
            claim_id, reservation_ids, minted_run_id, user.id,
            status=status, error=error, payload=out,
            tool="compare-synthesize-result")
    return {**out, "run_id": minted_run_id, "deduplicated": False}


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

    P35: reserve + claim exactly once; a replay returns the stored
    verdict/critique (scrubbed) instead of spending again.
    """
    from ..llm import sanitize_error

    context = (
        f"Original user prompt: {payload.original_prompt}\n\n"
        if payload.original_prompt
        else ""
    )
    instruction = (
        "Review the following response independently. Check it for "
        "factual errors, missing steps, and claims it does not support. "
        "Begin your reply with exactly one line: 'Verdict: sound' if "
        "the response is correct and complete, 'Verdict: issues' if it "
        "has errors or gaps, or 'Verdict: uncertain' if you cannot tell. "
        "Then give your critique.\n\n"
        f"{context}Response to review:\n{payload.response}"
    )
    messages = [{"role": "user", "content": instruction}]
    reservation_ids = await _reserve_compare(
        user.id, instruction, [payload.reviewer_model], 500)
    minted_run_id = f"run-{uuid.uuid4().hex[:12]}"
    claim, is_new = await _claim_compare(
        user.id, "compare-review", payload.idempotency_key,
        minted_run_id, reservation_ids)
    if not is_new:
        await settle_budget_reservations(reservation_ids, 0, 0.0)
        return await _replay_compare(
            user.id, claim, "compare-review-result", "review")
    claim_id = claim["id"] if claim else None
    await begin_run(user_id=user.id, kind="compare",
                    title="Compare review", model=None,
                    run_id=minted_run_id)
    status, error, out = "done", None, None
    try:
        critique = await _collect_completion(
            payload.reviewer_model, messages, user.id, 500)
        if not critique.strip():
            raise ValueError("The reviewer returned no reply.")  # noqa: TRY301
        out = {
            "verdict": _parse_review_verdict(critique),
            "critique": critique,
            "reviewer_model": payload.reviewer_model,
        }
    except Exception as exc:
        from ..llm import InvalidModelIdError

        status = "error"
        if isinstance(exc, InvalidModelIdError):
            # FIX18-BACKEND: unusable model id = client input (422),
            # not a provider failure (502). FIX17 learn precedent.
            error = ("That model is not available. Pick a model in "
                     "Settings and try again.")
            raise HTTPException(status_code=422, detail=error) from exc
        error = sanitize_error(normalize_error(exc).message)[:500] \
            if not isinstance(exc, ValueError) else str(exc)
        raise HTTPException(status_code=502, detail=error) from exc
    finally:
        await _finish_compare(
            claim_id, reservation_ids, minted_run_id, user.id,
            status=status, error=error, payload=out,
            tool="compare-review-result")
    return {**out, "run_id": minted_run_id, "deduplicated": False}


class ArenaVoteIn(BaseModel):
    # P35 flood bounds at the door (prompt/models were unbounded;
    # storage already truncated the prompt to 500).
    prompt: str = Field(min_length=1, max_length=8000)
    # Open vote: winner/loser model ids. Blind vote: these stay
    # empty and the pick arrives as blind_run_id + winner_letter
    # instead — the server resolves the letter through the run
    # mapping (P3-35, D-P335-2).
    winner_model: _ModelId | None = None
    loser_model: _ModelId | None = None
    models_compared: list[_ModelId] = Field(min_length=2, max_length=4)
    idempotency_key: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    blind_run_id: str | None = Field(
        default=None, min_length=1, max_length=64)
    winner_letter: str | None = Field(default=None, min_length=1, max_length=1)

    # P51B23-B: a whitespace prompt / blank or repeated model ids
    # used to save a vote that polluted the leaderboard. Name the
    # blank plainly, like the compare prompt already does.
    @field_validator("prompt")
    @classmethod
    def _prompt_not_blank(cls, prompt: str) -> str:
        if not (prompt := prompt.strip()):
            raise ValueError("Enter the prompt that was compared.")
        return prompt

    @field_validator("models_compared")
    @classmethod
    def _compared_distinct(cls, models: list[str]) -> list[str]:
        cleaned = [model.strip() for model in models]
        if any(not model for model in cleaned) \
                or len(set(cleaned)) != len(cleaned):
            raise ValueError("Choose distinct model IDs.")
        return cleaned

    @field_validator("winner_model", "loser_model")
    @classmethod
    def _pick_stripped(cls, value):
        return value.strip() if isinstance(value, str) else value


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
    # P51B23-B: the same model winning and losing, or a pick that
    # was never compared, saved a nonsense leaderboard row.
    if payload.winner_model == payload.loser_model:
        raise HTTPException(
            status_code=422,
            detail="The winner and loser must be different models.")
    if payload.winner_model not in payload.models_compared \
            or payload.loser_model not in payload.models_compared:
        raise HTTPException(
            status_code=422,
            detail="Pick the winner and loser from the models "
                   "that were compared.")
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
    # FIX34-D: two columns — the board counts winner/loser only;
    # hydrating 1,000 vote rows whole dragged each prompt and
    # models_compared list along for nothing.
    if blind:
        results = (
            await db.execute(
                select(BlindPreference.winner_model,
                       BlindPreference.loser_model)
                .where(BlindPreference.user_id == user.id)
                .order_by(desc(BlindPreference.created_at))
                .limit(1000)
            )
        ).all()
        board = _leaderboard_from(results)
        board["blind"] = True
        return board

    results = (
        await db.execute(
            select(ArenaResult.winner_model, ArenaResult.loser_model)
            .where(ArenaResult.user_id == user.id)
            .order_by(desc(ArenaResult.created_at))
            .limit(1000)
        )
    ).all()
    return _leaderboard_from(results)
