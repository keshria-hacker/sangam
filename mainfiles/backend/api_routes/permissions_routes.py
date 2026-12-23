"""
api_routes/permissions_routes.py — per-tool permission choices (D-WF-9).

The full permission matrix (``permission_policy.PERMISSION_MATRIX``)
maps every registered built-in tool to a tier (ask / allow / deny).
This module exposes the matrix plus the account's persisted choices:

* ``GET /permissions/tools`` — every tool with its tier and the
  account's stored choice (``ask`` when unset).
* ``PUT /permissions/tools/{tool}`` — set one choice (``ask`` |
  ``allow_always`` | ``deny_always``). "Allow once" is deliberately
  not a stored choice: it is the per-call approval decision in the
  agent loop. Precedence (enforced in ``RiskPolicy.evaluate``):
  blacklist deny > stored deny_always > stored allow_always >
  whitelist > policy default; a stored allow never skips a
  blacklist denial. Choices are owner-scoped.
"""
from __future__ import annotations

import uuid
from datetime import datetime, UTC

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..models import ToolPermission
from ..permission_policy import (
    PERMISSION_MATRIX,
    TOOL_PERMISSION_CHOICES,
    reserve_tool_choice_write,
    strongest_choice,
)
from .common import router


class ToolChoiceIn(BaseModel):
    choice: str = Field(min_length=1, max_length=16)


@router.get("/permissions/tools")
async def list_tool_permissions(db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    rows = (await db.execute(
        select(ToolPermission).where(ToolPermission.user_id == user.id)
    )).scalars().all()
    # FIX5-REL: duplicate rows resolve safest-first, matching
    # load_tool_choice — the list must show what enforcement does.
    grouped: dict[str, list[str]] = {}
    for r in rows:
        grouped.setdefault(r.tool, []).append(r.choice)
    stored = {tool: strongest_choice(choices)
              for tool, choices in grouped.items()}
    return {"tools": [
        {"tool": tool, "tier": tier, "choice": stored.get(tool) or "ask"}
        for tool, tier in sorted(PERMISSION_MATRIX.items())
    ]}


@router.put("/permissions/tools/{tool}")
async def set_tool_permission(tool: str, payload: ToolChoiceIn,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    if tool not in PERMISSION_MATRIX:
        raise HTTPException(status_code=404, detail=f"Unknown tool: {tool}")
    if payload.choice not in TOOL_PERMISSION_CHOICES:
        raise HTTPException(
            status_code=422,
            detail="That permission choice is not supported. "
            "Choose how this tool may run.")  # P51B63-B plain words
    # SB-01 never-Always floor: delete/publish/spend/send tools
    # cannot be blanket-allowed; each call asks on its own.
    from ..effect_kernel import classify_tool_effect

    if payload.choice == "allow_always" and \
            classify_tool_effect(tool) is not None:
        raise HTTPException(
            status_code=422,
            detail="This tool can delete, publish, spend or send, "
                   "so it always asks for approval. It cannot be "
                   "set to always allow.")
    # FIX5-REL: reserve before upsert so concurrent writes cannot
    # both insert; collapse any duplicates already stored so the
    # one-row-per-(user, tool) contract heals on the next write.
    await reserve_tool_choice_write(db, user.id)
    rows = (await db.execute(
        select(ToolPermission).where(
            ToolPermission.user_id == user.id, ToolPermission.tool == tool)
    )).scalars().all()
    if not rows:
        row = ToolPermission(
            id=f"tperm-{uuid.uuid4().hex[:12]}",
            user_id=user.id, tool=tool, choice=payload.choice)
        db.add(row)
    else:
        row = rows[0]
        row.choice = payload.choice
        row.updated_at = datetime.now(UTC)
        for extra in rows[1:]:
            await db.delete(extra)
    await db.commit()
    await db.refresh(row)
    return {"tool": tool, "tier": PERMISSION_MATRIX[tool], "choice": row.choice}
