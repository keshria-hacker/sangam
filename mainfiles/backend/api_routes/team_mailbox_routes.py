"""
api_routes/team_mailbox_routes.py — team mailbox + kanban board + live
per-agent monitor API (Phase 3 P3-31, reference #21).

Gated end-to-end by FEATURE_MULTI_AGENT, like the rest of the teams API.
All endpoints are owner-scoped: a team id is a built-in team or a crew
the caller owns, and mailbox reads are per-agent (an agent sees only
its own inbox). Delivery is synchronous — no background worker.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from backend.conditional_json import conditional_json
from ..database import get_db
from ..feature_flags import is_enabled
from ..team_mailbox import (
    TeamMailboxError,
    board_for_team,
    create_task,
    list_inbox,
    list_outbox,
    mark_message_read,
    monitor_rows_for_crew,
    monitor_rows_for_team,
    move_task,
    restart_crew_worker,
    restart_team_agent,
    send_message,
    set_agent_model,
)
from .common import router


def _require_teams() -> None:
    if not is_enabled("multi_agent"):
        raise HTTPException(status_code=404, detail="Multi-agent teams are not enabled")


def _as_http(exc: TeamMailboxError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


class MessageIn(BaseModel):
    sender_agent: str = Field(min_length=1)
    recipient_agent: str = Field(min_length=1)
    subject: str = Field(default="", max_length=200)
    body: str = Field(min_length=1, max_length=8000)
    run_id: str | None = None


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    owner_agent: str = Field(min_length=1)
    column: str = Field(default="todo")
    run_id: str | None = None


class MoveIn(BaseModel):
    column: str = Field(min_length=1)


class SwitchModelIn(BaseModel):
    model: str = Field(min_length=1)


class RestartIn(BaseModel):
    task: str = Field(min_length=1, max_length=8000)
    model: str | None = None


class CrewRestartIn(BaseModel):
    model: str | None = None


# ---------------------------------------------------------------------------
# Mailbox
# ---------------------------------------------------------------------------

@router.post("/teams/{team_id}/mailbox/messages", status_code=201)
async def post_team_message(team_id: str, payload: MessageIn,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Post a message into another agent's inbox (synchronous delivery)."""
    _require_teams()
    try:
        msg = await send_message(
            db, user_id=user.id, team_id=team_id,
            sender_agent=payload.sender_agent,
            recipient_agent=payload.recipient_agent,
            subject=payload.subject, body=payload.body,
            run_id=payload.run_id)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc
    return msg.to_dict()


@router.get("/teams/{team_id}/mailbox/inbox")
async def get_team_inbox(team_id: str, agent_id: str,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """One agent's inbox (its messages only) + unread count."""
    _require_teams()
    try:
        rows, unread = await list_inbox(
            db, user_id=user.id, team_id=team_id, agent_id=agent_id)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc
    return {"team_id": team_id, "agent_id": agent_id,
            "unread_count": unread,
            "messages": [r.to_dict() for r in rows]}


@router.get("/teams/{team_id}/mailbox/outbox")
async def get_team_outbox(team_id: str, agent_id: str,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """The messages one agent sent."""
    _require_teams()
    try:
        rows = await list_outbox(
            db, user_id=user.id, team_id=team_id, agent_id=agent_id)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc
    return {"team_id": team_id, "agent_id": agent_id,
            "messages": [r.to_dict() for r in rows]}


@router.post("/teams/{team_id}/mailbox/messages/{message_id}/read")
async def read_team_message(team_id: str, message_id: str, agent_id: str,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Mark one inbox message read (recipient only)."""
    _require_teams()
    try:
        msg = await mark_message_read(
            db, user_id=user.id, team_id=team_id,
            message_id=message_id, agent_id=agent_id)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc
    return msg.to_dict()


# ---------------------------------------------------------------------------
# Kanban board
# ---------------------------------------------------------------------------

@router.get("/teams/{team_id}/board")
async def get_team_board(team_id: str,
                         db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    """The team's kanban board: four columns of real task cards."""
    _require_teams()
    try:
        return await board_for_team(db, user_id=user.id, team_id=team_id)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc


@router.post("/teams/{team_id}/board/tasks", status_code=201)
async def create_board_task(team_id: str, payload: TaskIn,
                            db: AsyncSession = Depends(get_db),
                            user=Depends(get_current_user)):
    """Create a board card (a team task, optionally linked to a run)."""
    _require_teams()
    try:
        task = await create_task(
            db, user_id=user.id, team_id=team_id, title=payload.title,
            owner_agent=payload.owner_agent, column=payload.column,
            run_id=payload.run_id)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc
    return task.to_dict()


@router.post("/teams/{team_id}/board/tasks/{task_id}/move")
async def move_board_task(team_id: str, task_id: str, payload: MoveIn,
                          db: AsyncSession = Depends(get_db),
                          user=Depends(get_current_user)):
    """Move a card: updates the underlying task state (never cosmetic).

    Refused with a reason when the move cannot hold (a card linked to
    a still-running run cannot be marked done; a finished run's card
    cannot go back to doing).
    """
    _require_teams()
    try:
        task = await move_task(db, user_id=user.id, team_id=team_id,
                               task_id=task_id, column=payload.column)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc
    return task.to_dict()


# ---------------------------------------------------------------------------
# Live per-agent monitor
# ---------------------------------------------------------------------------

@router.get("/teams/{team_id}/monitor")
async def get_team_monitor(team_id: str, run_id: str | None = None,
                           request: Request = None,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """One live row per agent in a team: state, tokens, context %, model.

    Pass the streaming ``run_id`` while a team run is in flight and the
    rows show live ``running`` state from the specialist registry.
    """
    _require_teams()
    try:
        # P41-PERF: 5 s monitor poll revalidates by ETag (P40 pattern).
        return conditional_json(request, await monitor_rows_for_team(
            db, user_id=user.id, team_id=team_id, run_id=run_id))
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc


@router.post("/teams/{team_id}/monitor/{agent_id}/switch-model")
async def switch_team_agent_model(team_id: str, agent_id: str,
                                  payload: SwitchModelIn,
                                  db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    """Switch one agent's model; the next restart uses it."""
    _require_teams()
    try:
        return await set_agent_model(
            db, user_id=user.id, team_id=team_id, agent_id=agent_id,
            model=payload.model)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc


@router.post("/teams/{team_id}/monitor/{agent_id}/restart")
async def restart_team_agent_endpoint(team_id: str, agent_id: str,
                                      payload: RestartIn,
                                      db: AsyncSession = Depends(get_db),
                                      user=Depends(get_current_user)):
    """Restart one specialist on a task; creates a NEW run row."""
    _require_teams()
    try:
        return await restart_team_agent(
            db, user_id=user.id, team_id=team_id, agent_id=agent_id,
            task=payload.task, model=payload.model)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc


@router.get("/crew/runs/{crew_id}/monitor")
async def get_crew_monitor(crew_id: str,
                           request: Request = None,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    """One live row per worker in a crew run: state, tokens, context %, model.

    Tokens come from each worker's real ``AgentRun`` row — never a fixture.
    """
    _require_teams()
    try:
        # FIX11-PERF: same conditional pattern as the team monitor —
        # an unchanged crew revalidates 304/0 B on re-poll.
        return conditional_json(request, await monitor_rows_for_crew(
            db, user_id=user.id, crew_id=crew_id))
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc


@router.post("/crew/runs/{crew_id}/monitor/{worker_id}/restart")
async def restart_crew_worker_endpoint(crew_id: str, worker_id: str,
                                       payload: CrewRestartIn,
                                       db: AsyncSession = Depends(get_db),
                                       user=Depends(get_current_user)):
    """Restart one crew worker in its worktree; creates a NEW run row."""
    _require_teams()
    try:
        return await restart_crew_worker(
            db, user_id=user.id, crew_id=crew_id, worker_id=worker_id,
            model=payload.model)
    except TeamMailboxError as exc:
        raise _as_http(exc) from exc


__all__ = [
    "post_team_message", "get_team_inbox", "get_team_outbox",
    "read_team_message", "get_team_board", "create_board_task",
    "move_board_task", "get_team_monitor", "switch_team_agent_model",
    "restart_team_agent_endpoint", "get_crew_monitor",
    "restart_crew_worker_endpoint",
]
