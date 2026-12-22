"""api_routes/learnings_routes.py — Phase 3 P3-15: learnings-as-files.

Learnings are durable recorded decisions (Trail-Code idea-level
adaptation): saved as Markdown files by ``backend.learnings``, injected
into the next run's context, and enforced by the deterministic decision
check. No new table, no migration (D-P315-1).

Endpoints (all under the shared router, all auth-gated):
  GET    /learnings                        list (scope/scope_id/kind filters)
  POST   /learnings                        save one
  GET    /learnings/{learning_id}          read one
  POST   /learnings/{learning_id}/supersede  write a replacement
  GET    /learnings/context                injection text for a run
  POST   /learnings/check                  decision check for a change
  GET    /learnings/overrides              list overrides (run_id filter)
  POST   /learnings/overrides              record an explicit override

Personal-scoped learnings are owner-only; project/team learnings are
scoped by their scope id. Writes run the defense scan (a secret-bearing
learning is refused with 422).
"""
from __future__ import annotations

from backend import learnings as lib
from backend.api_routes.common import router
from backend.auth import get_current_user
from fastapi import Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field


class LearningIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=8000)
    kind: str = "decision"
    scope: str = "personal"
    scope_id: str = ""
    applies_to: list[str] = Field(default_factory=list, max_length=32)
    contradicts: list[str] = Field(default_factory=list, max_length=32)
    reason: str = Field(default="", max_length=1000)
    source: str = Field(default="", max_length=200)


class SupersedeIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=8000)
    kind: str = ""
    scope: str = ""
    scope_id: str = ""
    applies_to: list[str] = Field(default_factory=list, max_length=32)
    contradicts: list[str] = Field(default_factory=list, max_length=32)
    reason: str = Field(default="", max_length=1000)
    source: str = Field(default="", max_length=200)


class CheckIn(BaseModel):
    files: list[str] = Field(default_factory=list, max_length=200)
    summary: str = Field(default="", max_length=8000)
    project_id: str | None = None
    team_id: str | None = None
    run_id: str | None = None


class OverrideIn(BaseModel):
    learning_id: str = Field(min_length=1, max_length=200)
    run_id: str = Field(min_length=1, max_length=200)
    change_summary: str = Field(default="", max_length=8000)
    reason: str = Field(min_length=1, max_length=2000)


# FIX29-B: every lib call below is synchronous file IO (list/context/
# check read and parse every learning file; 300 files ~12-22 ms here)
# and ran on the event loop, stalling chat/polls. All hop threads;
# arguments and answers are unchanged.
def _owner(user) -> str:
    return str(getattr(user, "id", "") or "")


@router.get("/learnings")
async def list_learnings_endpoint(scope: str | None = None,
                                  scope_id: str | None = None,
                                  kind: str | None = None,
                                  include_superseded: bool = False,
                                  user=Depends(get_current_user)):
    return {"learnings": await run_in_threadpool(
        lib.list_learnings, user_id=_owner(user), scope=scope,
        scope_id=scope_id, kind=kind,
        include_superseded=include_superseded)}


@router.post("/learnings", status_code=201)
async def create_learning(payload: LearningIn, user=Depends(get_current_user)):
    if payload.kind not in lib.LEARNING_KINDS:
        raise HTTPException(status_code=422, detail="That kind is not supported. Use decision, gotcha, or ruled-out.")  # P51B54-B plain words
    if payload.scope not in lib.LEARNING_SCOPES:
        raise HTTPException(status_code=422, detail="That scope is not supported. Use personal, project, or team.")  # P51B54-B plain words
    if payload.scope == "personal" and payload.scope_id \
            and payload.scope_id != _owner(user):
        raise HTTPException(
            status_code=422,
            detail="a personal learning belongs to its author")
    try:
        out = await run_in_threadpool(
            lib.save_learning, payload.title, payload.content,
            kind=payload.kind, scope=payload.scope,
            scope_id=payload.scope_id or _owner(user),
            decided_by=_owner(user),
            applies_to=payload.applies_to,
            contradicts=payload.contradicts,
            reason=payload.reason, source=payload.source)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return out


@router.get("/learnings/context")
async def learnings_context_endpoint(project_id: str | None = None,
                                     team_id: str | None = None,
                                     user=Depends(get_current_user)):
    return {"context": await run_in_threadpool(
        lib.learnings_context, user_id=_owner(user),
        project_id=project_id, team_id=team_id)}


@router.post("/learnings/check")
async def check_learning_endpoint(payload: CheckIn, user=Depends(get_current_user)):
    return await run_in_threadpool(
        lib.check_change, payload.files, payload.summary,
        user_id=_owner(user), project_id=payload.project_id,
        team_id=payload.team_id, run_id=payload.run_id)


@router.get("/learnings/overrides")
async def list_overrides_endpoint(run_id: str | None = None,
                                  user=Depends(get_current_user)):
    return {"overrides": await run_in_threadpool(
        lib.list_overrides, run_id=run_id, user_id=_owner(user))}


@router.post("/learnings/overrides", status_code=201)
async def record_override_endpoint(payload: OverrideIn, user=Depends(get_current_user)):
    try:
        out = await run_in_threadpool(
            lib.record_override, payload.learning_id, payload.run_id,
            payload.change_summary, payload.reason,
            user_id=_owner(user))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return out


@router.get("/learnings/{learning_id}")
async def get_learning(learning_id: str, user=Depends(get_current_user)):
    row = await run_in_threadpool(lib.read_learning, learning_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Learning not found")
    if row["scope"] == "personal" and row["scope_id"] \
            and row["scope_id"] != _owner(user):
        raise HTTPException(status_code=404, detail="Learning not found")
    return row


@router.post("/learnings/{learning_id}/supersede", status_code=201)
async def supersede_learning_endpoint(learning_id: str, payload: SupersedeIn,
                                      user=Depends(get_current_user)):
    old = await run_in_threadpool(lib.read_learning, learning_id)
    if old is None:
        raise HTTPException(status_code=404, detail="Learning not found")
    if old["scope"] == "personal" and old["scope_id"] \
            and old["scope_id"] != _owner(user):
        raise HTTPException(status_code=404, detail="Learning not found")
    try:
        out = await run_in_threadpool(
            lib.supersede_learning, learning_id, payload.title,
            payload.content, decided_by=_owner(user),
            kind=payload.kind, scope=payload.scope,
            scope_id=payload.scope_id,
            applies_to=payload.applies_to,
            contradicts=payload.contradicts, reason=payload.reason,
            source=payload.source)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return out


