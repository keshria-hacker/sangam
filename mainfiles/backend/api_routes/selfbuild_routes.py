"""
api_routes/selfbuild_routes.py — the self-build rule (Phase 3 P3-43).

POST /selfbuild/corrections records one user correction and, on
the second occurrence of the same correction, proposes exactly one
smallest durable helper on TRIAL. GET /selfbuild/helpers lists the
caller's helpers; POST .../apply applies a trial helper (the user's
explicit approval — nothing is ever auto-applied); POST .../undo is
the one-click undo. All owner-scoped, no model call.
"""
from fastapi import Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..selfbuild import apply_helper, list_helpers, record_correction, undo_helper
from .common import router


class CorrectionIn(BaseModel):
    text: str
    context: str | None = None


@router.post("/selfbuild/corrections", status_code=201)
async def record_correction_endpoint(payload: CorrectionIn,
                                     user=Depends(get_current_user)):
    """Record one user correction.

    On the second occurrence of the same correction this proposes
    exactly one trial helper (returned as ``proposal``); recording
    never applies anything. Later occurrences return the already
    open helper, never a duplicate.
    """
    try:
        return record_correction(user.id, payload.text,
                                 context=payload.context)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/selfbuild/helpers")
async def list_helpers_endpoint(status: str | None = None,
                                user=Depends(get_current_user)):
    """List the caller's self-build helpers, trial first."""
    if status is not None and status not in ("trial", "applied",
                                             "undone"):
        raise HTTPException(status_code=422,
                            detail="Unknown helper status")
    return {"helpers": list_helpers(user.id, status=status)}


@router.post("/selfbuild/helpers/{helper_id}/apply")
async def apply_helper_endpoint(helper_id: str,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Apply a TRIAL helper — the user's explicit approval.

    Creates the durable artifact (a learning, a saved prompt, or a
    disabled routine trigger) and marks the helper applied. Only a
    trial helper can be applied.
    """
    try:
        result = await apply_helper(user.id, helper_id, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await db.commit()
    return result


@router.post("/selfbuild/helpers/{helper_id}/undo")
async def undo_helper_endpoint(helper_id: str,
                               db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """One-click undo: withdraw a trial helper, or reverse an
    applied one (learning superseded, prompt/trigger row deleted).
    Idempotent — undoing an already-undone helper is a no-op.
    """
    try:
        result = await undo_helper(user.id, helper_id, db=db)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await db.commit()
    return result
