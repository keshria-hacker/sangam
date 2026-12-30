"""api_routes/run_memory_routes.py — run-memory API (Phase 3 P3-64).

* ``GET /runs/{run_id}/summary`` — the stored two-level summary +
  successful approach for one run (also carried on ``GET /runs/{id}``
  as ``run_summary`` / ``approach``).
* ``GET /runs/approaches?goal=...`` — approaches similar to a new
  task's goal, with their source run, reuse stats, stale flag, and
  any embedding-consistency warning.
* ``POST /runs/{run_id}/reuse-approach`` — mark an approach as
  reused on a run; the run's terminal outcome updates the record
  when that run finishes.
* ``GET /memory/embedding-consistency`` — the embedding guard status.
* ``POST /memory/embedding-reembed`` — record that a re-embed pass
  completed (clears a model-change block).

All routes are owner-scoped; run-memory never raises.
"""

from __future__ import annotations

from backend.api_routes.common import router
from backend.auth import get_current_user
from backend.embedding_guard import get_consistency_status, record_reembed
from backend.run_memory import (
    get_run_memory,
    mark_approach_reused,
    retrieve_approaches,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel


class ReuseApproachIn(BaseModel):
    approach_id: str


class ReembedIn(BaseModel):
    model: str | None = None
    version: str | None = None


@router.get("/runs/{run_id}/summary")
async def get_run_summary(run_id: str, user=Depends(get_current_user)):
    """The stored run summary + approach for one run (None when the
    run never recorded one — never a default summary)."""
    return await get_run_memory(run_id=run_id, user_id=user.id)


@router.get("/runs/approaches")
async def list_approaches(
    goal: str, project_id: str | None = None, top_k: int = 5, user=Depends(get_current_user)
):
    """Approaches similar to a new task's goal.

    Every returned approach carries its source run id and reuse
    stats; an approach with no source run is never returned.
    """
    return await retrieve_approaches(
        user_id=user.id, goal=goal, project_id=project_id, top_k=max(1, min(20, top_k))
    )


@router.post("/runs/{run_id}/reuse-approach")
async def reuse_approach(run_id: str, payload: ReuseApproachIn, user=Depends(get_current_user)):
    """Mark an approach as reused on this run.

    The reuse is pending until the run finishes; its terminal
    outcome is then written onto the approach's record.
    """
    ok = await mark_approach_reused(approach_id=payload.approach_id, user_id=user.id, run_id=run_id)
    if not ok:
        raise HTTPException(status_code=404, detail="That saved approach could not be found.")
    return {"ok": True, "approach_id": payload.approach_id, "run_id": run_id}


@router.get("/memory/embedding-consistency")
async def embedding_consistency(user=Depends(get_current_user)):  # noqa: ARG001 — auth scope only
    """The embedding-consistency guard status (D-P64-5)."""
    return await get_consistency_status()


@router.post("/memory/embedding-reembed")
async def embedding_reembed(payload: ReembedIn, user=Depends(get_current_user)):  # noqa: ARG001 — auth scope only
    """Record that a re-embed pass completed.

    The operator runs the re-embed pass first (re-embed every stored
    vector with the new model), then calls this to record it and
    clear a model-change block.
    """
    return await record_reembed(model=payload.model, version=payload.version)
