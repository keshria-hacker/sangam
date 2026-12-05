"""
api_routes/compare_routes.py — parallel model comparison + Arena (Phase 6.4c).
"""
from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, UTC

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, desc
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import AsyncSessionLocal, get_db
from ..models import ArenaResult
from ..response_events import normalize_error
from .common import router


class CompareIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    models: list[str] = Field(min_length=2, max_length=4)
    max_tokens: int = Field(default=500, gt=0, le=128_000)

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
                    user_id=user.id,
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

    results = await asyncio.gather(*(_run_one(m) for m in payload.models))
    return {"results": list(results)}


@router.post("/compare/stream")
async def compare_models_stream(
    payload: CompareStreamIn,
    user=Depends(get_current_user),
):
    """Stream parallel model comparison: per-model chunks as SSE."""
    from fastapi.responses import StreamingResponse
    from ..llm import sanitize_error, stream_completion
    import json as _json

    async def _gen():
        yield f"data: {_json.dumps({'type': 'compare_start', 'models': payload.models})}\n\n"

        async def _stream_one(model_id: str, queue: asyncio.Queue):
            started = time.monotonic()
            has_reply = False
            try:
                await queue.put({"type": "model_start", "model": model_id})
                async with AsyncSessionLocal() as db:
                    async for chunk in stream_completion(
                        model_id, [{"role": "user", "content": payload.prompt}], db,
                        max_tokens=payload.max_tokens,
                        user_id=user.id,
                    ):
                        text = chunk if isinstance(chunk, str) else getattr(chunk, "text", None)
                        if text:
                            has_reply = has_reply or bool(text.strip())
                            await queue.put({"type": "model_chunk", "model": model_id, "text": text})
                if not has_reply:
                    raise ValueError("The model returned no reply.")
                await queue.put({
                    "type": "model_done", "model": model_id,
                    "elapsed_s": round(time.monotonic() - started, 2),
                })
            except Exception as exc:
                await queue.put({
                    "type": "model_error", "model": model_id,
                    "error": sanitize_error(normalize_error(exc).message)[:500],
                })
            finally:
                await queue.put(None)

        queue: asyncio.Queue = asyncio.Queue()
        tasks = [asyncio.create_task(_stream_one(m, queue)) for m in payload.models]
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
        yield f"data: {_json.dumps({'type': 'compare_done'})}\n\n"

    return StreamingResponse(_gen(), media_type="text/event-stream")


class ArenaVoteIn(BaseModel):
    prompt: str = Field(min_length=1)
    winner_model: str = Field(min_length=1)
    loser_model: str = Field(min_length=1)
    models_compared: list[str] = Field(min_length=2)
    idempotency_key: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


@router.post("/arena/vote", status_code=201)
async def arena_vote(
    payload: ArenaVoteIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Record an Arena vote (which model won)."""
    user_id = user.id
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
            raise HTTPException(status_code=409, detail="This comparison already has a saved vote.")
    return {"id": f"arena-{vote_id}"}


@router.get("/arena/leaderboard")
async def arena_leaderboard(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Get Arena leaderboard (win rates by model)."""
    results = (
        await db.execute(
            select(ArenaResult)
            .where(ArenaResult.user_id == user.id)
            .order_by(desc(ArenaResult.created_at))
            .limit(1000)
        )
    ).scalars().all()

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
