"""api_routes/declarative_ext_routes.py — P8-EXT-1 actions & filters.

GET/PUT /api/ext/actions-filters (the owner's declarative message
actions + inlet redact filters + their valves) and
POST /api/ext/filters/preview (try filters on sample text before
saving). Writes are session-only (PAT mutation blocklist in
``account_security``): a chat-scoped key must not weaken the
owner's redact filters.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..declarative_ext import (
    DeclarativeExtError,
    apply_filters,
    load_actions_filters,
    load_filters_strict,
    preserve_switches,
    save_actions_filters,
    validate_actions,
    validate_filters,
)
from .common import router


@router.get("/ext/actions-filters")
async def get_actions_filters(db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    return await load_actions_filters(db, user.id)


@router.put("/ext/actions-filters")
async def put_actions_filters(payload: dict[str, Any],
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    # Round W: an update omitting a switch keeps its current
    # state (matched by id); a brand-new action is born off, a
    # brand-new privacy filter born on (see declarative_ext).
    current = await load_actions_filters(db, user.id)
    try:
        actions = validate_actions(preserve_switches(
            payload.get("actions"), current["actions"],
            ("enabled", "send")))
        filters = validate_filters(preserve_switches(
            payload.get("filters"), current["filters"], ("enabled",)))
    except DeclarativeExtError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    try:
        return await save_actions_filters(db, user.id,
                                          actions=actions, filters=filters)
    except DeclarativeExtError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/ext/filters/preview")
async def preview_filters(payload: dict[str, Any],
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Try the given (or saved) filters on sample text. Nothing is
    stored and nothing leaves the machine."""
    text = payload.get("text")
    if not isinstance(text, str) or len(text) > 20_000:
        raise HTTPException(status_code=422,
                            detail="text must be a string up to 20000 characters")
    try:
        if payload.get("filters") is not None:
            filters = validate_filters(payload.get("filters"))
        else:
            # P25-AUTO-AGENT: strict read — corrupt saved filters
            # must not preview as "nothing to hide" when the send
            # path would block on them.
            filters = await load_filters_strict(db, user.id)
        # A pattern that times out on the sample is an honest 422
        # naming the filter, not a 500.
        result, applied = apply_filters(text, filters)
    except DeclarativeExtError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"result": result, "applied": applied}
