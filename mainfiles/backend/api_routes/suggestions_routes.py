"""
api_routes/suggestions_routes.py — proactive suggestions (SG-0733, D-WF2-14).

GET /suggestions returns the caller's cross-task suggestions computed
by backend/suggestions.py: workflow runs needing attention, eval
tasks awaiting approval, and started-but-unfinished tasks. Read-only,
owner-scoped, no model call.
"""
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..suggestions import compute_suggestions
from .common import router


@router.get("/suggestions")
async def list_suggestions(db: AsyncSession = Depends(get_db),
                           current_user=Depends(get_current_user)):
    """List the caller's proactive next-step suggestions."""
    return {"suggestions": await compute_suggestions(db, current_user.id)}
