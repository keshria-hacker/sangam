"""api_routes/context_efficiency_routes.py — P7-7 efficiency API.

Owner-scoped: stats, raw-original retrieval behind compression
markers, exact-cache invalidation, and a compression preview that
measures savings + proves exact recovery on caller-supplied text.
See ``backend/context_efficiency.py`` for the decisions.
"""
from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..auth import get_current_user
from ..context_efficiency import (
    compress_messages,
    efficiency_stats,
    fidelity_check,
    load_config,
    raw_store,
    response_cache,
)
from ..database import get_db
from .common import router


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=500_000)
    role: str = Field(default="tool", pattern="^(tool|user|assistant)$")


class InvalidateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str | None = Field(default=None, max_length=300)


def _owner(user: Any) -> str:
    return str(getattr(user, "id", user))


@router.get("/context-efficiency/stats")
async def context_efficiency_stats(
    user: Any = Depends(get_current_user), db: Any = Depends(get_db),
) -> dict[str, Any]:
    config = await load_config(db, _owner(user))
    return {
        "config": {
            "compression": config.compression,
            "response_cache": config.response_cache,
            "cache_ttl_seconds": config.cache_ttl_seconds,
            "prompt_cache_affinity": config.prompt_cache_affinity,
            "context_relay": config.context_relay,
        },
        **efficiency_stats(_owner(user)),
    }


@router.get("/context-efficiency/raw/{raw_id}")
async def context_efficiency_raw(
    raw_id: str, user: Any = Depends(get_current_user),
) -> dict[str, Any]:
    """The retained original behind a ``[sangam:raw id=…]`` marker.
    Another account's id is indistinguishable from an absent one."""
    entry = raw_store.get(_owner(user), raw_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Raw original not found or expired")
    return entry


@router.post("/context-efficiency/cache/invalidate")
async def context_efficiency_cache_invalidate(
    body: InvalidateIn, user: Any = Depends(get_current_user),
) -> dict[str, Any]:
    removed = response_cache.invalidate(_owner(user), body.model)
    return {"removed": removed, "model": body.model}


@router.post("/context-efficiency/preview")
async def context_efficiency_preview(
    body: PreviewIn, user: Any = Depends(get_current_user),
) -> dict[str, Any]:
    """Measure compression on supplied text (a trailing user turn is
    appended so the sample is not the protected final instruction)
    and prove exact recovery before reporting savings."""
    owner = _owner(user)
    original = [
        {"role": body.role, "content": body.text},
        {"role": "user", "content": "preview"},
    ]
    compressed, report = compress_messages(original, owner, record=False)
    return {
        **report,
        "fidelity_exact": fidelity_check(original, compressed, owner),
        "compressed_preview": str(compressed[0].get("content", ""))[:2000],
    }
