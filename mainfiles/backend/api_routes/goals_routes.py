"""
api_routes/goals_routes.py — Wave-2 deep-knowledge: Goal + Task API.

Surfaced in the Work tab via API (frontend wiring is the parent's;
this module + goal_models.py are the endpoints + data model).

  POST   /goals                        create goal (tree via parent_id)
  GET    /goals                        goals with task counts
  GET    /goals/{id}                   goal tree (subgoals + tasks)
  PATCH  /goals/{id}                   title/description/status
  POST   /goals/{id}/tasks             create task under a goal
  GET    /goals/{id}/tasks             tasks of a goal
  GET    /tasks                        open tasks (or all with ?open=false; ?goal_id= / ?project_id= scope)
  GET    /tasks/{id}                   one task
  PATCH  /tasks/{id}                   status/priority/work_ref/assignee

Importing this module registers the handlers on the shared router
AND the goals/tasks tables on Base.metadata. The parent wires it by
importing this module from api.py (routes are not self-mounting).
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..goal_models import (
    GOAL_STATUSES,
    TASK_PRIORITIES,
    TASK_STATUSES,
    WORK_REF_TYPES,
    Goal,
    Task,
    TASK_LIST_COLUMNS,
    goal_list_columns,
    goal_list_out,
    goal_out,
    goal_tree,
    set_goal_status,
    set_task_status,
    task_list_out,
    task_out,
)
from ..single_call_once import KeyedIn, rollback_on_error, run_create_once
from .common import refuse_duplicate_body_keys, refuse_unknown_query, router


async def _goal_guards(request: Request, allowed_query: set) -> None:
    """RAM-E: goals/tasks never got the neighbours' guards — an
    unknown/repeated query key (?confirm=false on a delete, a
    misspelt ?open= widening the task list) and a repeated JSON
    key acted anyway. Refuse before any effect."""
    refuse_unknown_query(
        request, allowed_query,
        "That detail is not understood — reload the page "
        "and try again, so nothing was changed.")
    await refuse_duplicate_body_keys(
        request,
        "That detail repeats, so it was not understood "
        "— reload the page and try again, so nothing "
        "was changed.")


def _clean_title(value: str, label: str) -> str:
    # FIX16: min_length=1 let a whitespace-only title save as a
    # blank goal/task row (project/chat titles already refuse).
    title = value.strip()
    if not title:
        raise HTTPException(status_code=422,
                            detail=f"Enter a {label} title.")
    return title


# P51B21-B: plain words a person actually types ("In Progress",
# "urgent", "completed") map to the stored vocabulary; junk
# still refuses plainly naming the choices.
_PRIORITY_WORDS = {"urgent": "high", "important": "high",
                   "normal": "medium", "minor": "low",
                   # RAT-E: plain priority spellings.
                   "high priority": "high",
                   "low priority": "low",
                   "normal priority": "medium",
                   "medium priority": "medium",
                   "very important": "high",
                   "top priority": "high",
                   # RAU-E: plain priority spellings.
                   "most important": "high",
                   "not important": "low",
                   # RAV-E: plain priority spellings.
                   "highest priority": "high",
                   "very urgent": "high",
                   "least important": "low",
                   # RAW-E: plain priority spellings
                   # ("not urgent" names no one level).
                   "most urgent": "high", "critical": "high",
                   "first priority": "high",
                   "very high": "high", "very low": "low",
                   "moderate priority": "medium",
                   # RAX-E: plain priority spellings
                   # ("highest"/"lowest" alone name no scale).
                   "extremely urgent": "high",
                   "lowest priority": "low",
                   "least urgent": "low",
                   "moderate": "medium",
                   # RAY-E: plain priority spellings
                   # ("not urgent"/"major" name no level).
                   "super urgent": "high",
                   "critical priority": "high",
                   "urgent priority": "high",
                   "regular priority": "medium",
                   "can wait": "low",
                   # RAZ-E: plain priority spellings
                   # ("whenever possible"/"sometime"/
                   # "later" name no one level).
                   "do first": "high", "do it first": "high",
                   "as soon as possible": "high",
                   "asap": "high", "when free": "low",
                   "no hurry": "low",
                   "not in a hurry": "low",
                   "take your time": "low",
                   "high importance": "high",
                   "medium importance": "medium",
                   "low importance": "low",
                   "normal importance": "medium",
                   "average priority": "medium",
                   "standard priority": "medium",
                   "priority high": "high",
                   "priority medium": "medium",
                   "priority low": "low",
                   # RBA-E: plain priority spellings
                   # ("first"/"sometime" name no level).
                   "do it now": "high", "do now": "high",
                   "right now": "high",
                   "immediately": "high", "at once": "high",
                   "topmost priority": "high",
                   "number one priority": "high",
                   "highest importance": "high",
                   "do last": "low", "do it last": "low",
                   "last priority": "low",
                   "lowest importance": "low",
                   "medium level": "medium",
                   "normal level": "medium",
                   "average importance": "medium",
                   "standard importance": "medium",
                   "priority: high": "high",
                   "priority: medium": "medium",
                   "priority: low": "low"}
# RAS-E: the refusal's own words ("being worked on",
# "waiting to start", "being checked") and plain "doing" /
# "not started" refused ("paused"/"waiting"/"open" name no
# one stored state and stay refused).
_GOAL_STATUS_WORDS = {"in progress": "active", "in_progress": "active",
                      "started": "active", "todo": "planned",
                      "to do": "planned", "completed": "done",
                      "complete": "done", "finished": "done",
                      "canceled": "cancelled",
                      "being worked on": "active",
                      "doing": "active",
                      "not started": "planned",
                      # RAT-E: plain status spellings
                      # ("blocked" names no goal state).
                      "ongoing": "active", "underway": "active",
                      "yet to start": "planned",
                      "not yet started": "planned",
                      # RAU-E: plain status spellings
                      # ("pending" names no one state).
                      "work in progress": "active",
                      "to be done": "planned",
                      # RAV-E: plain status spellings
                      # ("almost done" is no stored state).
                      "currently doing": "active",
                      "still to do": "planned",
                      # RAW-E: plain status spellings
                      # ("for review" is no goal state).
                      "currently working": "active",
                      "working on it": "active",
                      "yet to do": "planned",
                      "left to do": "planned",
                      "all done": "done",
                      # RAX-E: plain status spellings
                      # ("remaining to do" names no one state).
                      "under way": "active",
                      "work started": "active",
                      "still working": "active",
                      "fully done": "done",
                      # RAY-E: plain status spellings
                      # ("almost finished" is no state).
                      "in the works": "active",
                      "work ongoing": "active",
                      "actively working": "active",
                      "started working": "active",
                      "not begun": "planned",
                      "yet to begin": "planned",
                      "completely done": "done",
                      # RAZ-E: plain status spellings
                      # ("on hold"/"stuck" name no goal
                      # state; "on track" is a judgement).
                      "work is ongoing": "active",
                      "work is in progress": "active",
                      "currently in progress": "active",
                      "being done": "active",
                      "under progress": "active",
                      "progressing": "active",
                      "started already": "active",
                      "already started": "active",
                      "begun": "active", "has begun": "active",
                      "work begun": "active",
                      "now working": "active",
                      "not yet begun": "planned",
                      "yet to be done": "planned",
                      "to be started": "planned",
                      "waiting to begin": "planned",
                      "upcoming": "planned",
                      "done already": "done",
                      "already done": "done",
                      "finished already": "done",
                      "work done": "done",
                      "work finished": "done",
                      "completed already": "done",
                      "all finished": "done",
                      "dropped": "cancelled",
                      "abandoned": "cancelled",
                      "called off": "cancelled",
                      # RBA-E: plain status spellings
                      # ("paused"/"reviewing" name no
                      # goal state).
                      "currently ongoing": "active",
                      "now in progress": "active",
                      "in progress now": "active",
                      "work underway": "active",
                      "started work": "active",
                      "work has started": "active",
                      "has started": "active",
                      "just started": "active",
                      "not started yet": "planned",
                      "still not started": "planned",
                      "yet to commence": "planned",
                      "to commence": "planned",
                      "waiting to start work": "planned",
                      "planned already": "planned",
                      "already planned": "planned",
                      "done fully": "done",
                      "fully finished": "done",
                      "finished fully": "done",
                      "completed fully": "done",
                      "fully completed": "done",
                      "work completed": "done",
                      "cancelled already": "cancelled",
                      "already cancelled": "cancelled",
                      "no longer needed": "cancelled",
                      "will not do": "cancelled",
                      "won't do": "cancelled"}
_TASK_STATUS_WORDS = {"in progress": "in_progress",
                      "in review": "in_review", "to do": "todo",
                      "completed": "done", "complete": "done",
                      "finished": "done", "canceled": "cancelled",
                      "waiting to start": "backlog",
                      "being checked": "in_review",
                      "doing": "in_progress",
                      "not started": "backlog",
                      # RAT-E: plain status spellings
                      # ("ready" names no one state).
                      "started": "in_progress",
                      "underway": "in_progress",
                      "ongoing": "in_progress",
                      "under review": "in_review",
                      "awaiting review": "in_review",
                      "yet to start": "backlog",
                      "not yet started": "backlog",
                      "work in progress": "in_progress",
                      "to be done": "todo",
                      # RAV-E: plain status spellings.
                      "currently doing": "in_progress",
                      "still to do": "todo",
                      # RAW-E: plain status spellings.
                      "currently working": "in_progress",
                      "working on it": "in_progress",
                      "yet to do": "todo",
                      "left to do": "todo",
                      "being reviewed": "in_review",
                      "for review": "in_review",
                      "all done": "done",
                      # RAX-E: plain status spellings
                      # ("not done yet" names no one state).
                      "under way": "in_progress",
                      "work started": "in_progress",
                      "still working": "in_progress",
                      "waiting for review": "in_review",
                      "ready for review": "in_review",
                      "fully done": "done",
                      # RAY-E: plain status spellings.
                      "in the works": "in_progress",
                      "work ongoing": "in_progress",
                      "actively working": "in_progress",
                      "started working": "in_progress",
                      "not begun": "backlog",
                      "yet to begin": "backlog",
                      "sent for review": "in_review",
                      "submitted for review": "in_review",
                      "completely done": "done",
                      # RAZ-E: plain status spellings
                      # ("getting done" names no one
                      # state).
                      "work is ongoing": "in_progress",
                      "work is in progress": "in_progress",
                      "currently in progress": "in_progress",
                      "being done": "in_progress",
                      "under progress": "in_progress",
                      "progressing": "in_progress",
                      "started already": "in_progress",
                      "already started": "in_progress",
                      "begun": "in_progress",
                      "has begun": "in_progress",
                      "work begun": "in_progress",
                      "now working": "in_progress",
                      "not yet begun": "backlog",
                      "yet to be done": "backlog",
                      "to be started": "backlog",
                      "waiting to begin": "backlog",
                      "upcoming": "backlog",
                      "done already": "done",
                      "already done": "done",
                      "finished already": "done",
                      "work done": "done",
                      "work finished": "done",
                      "completed already": "done",
                      "all finished": "done",
                      "dropped": "cancelled",
                      "abandoned": "cancelled",
                      "called off": "cancelled",
                      "under checking": "in_review",
                      "checking": "in_review",
                      "review pending": "in_review",
                      "pending review": "in_review",
                      "ready to review": "in_review",
                      "awaiting checking": "in_review",
                      "stuck": "blocked",
                      "cannot proceed": "blocked",
                      "can't proceed": "blocked",
                      "on hold": "blocked",
                      # RBA-E: plain status spellings.
                      "currently ongoing": "in_progress",
                      "now in progress": "in_progress",
                      "in progress now": "in_progress",
                      "work underway": "in_progress",
                      "started work": "in_progress",
                      "work has started": "in_progress",
                      "has started": "in_progress",
                      "just started": "in_progress",
                      "not started yet": "backlog",
                      "still not started": "backlog",
                      "yet to commence": "backlog",
                      "to commence": "backlog",
                      "waiting to start work": "backlog",
                      "planned already": "backlog",
                      "already planned": "backlog",
                      "done fully": "done",
                      "fully finished": "done",
                      "finished fully": "done",
                      "completed fully": "done",
                      "fully completed": "done",
                      "work completed": "done",
                      "cancelled already": "cancelled",
                      "already cancelled": "cancelled",
                      "no longer needed": "cancelled",
                      "will not do": "cancelled",
                      "won't do": "cancelled",
                      "reviewing": "in_review",
                      "under review now": "in_review",
                      "being checked now": "in_review",
                      "waiting checking": "in_review",
                      "check pending": "in_review",
                      "pending checking": "in_review",
                      "blocked now": "blocked",
                      "cannot move": "blocked",
                      "can't move": "blocked",
                      "stuck now": "blocked",
                      "paused work": "blocked",
                      "work paused": "blocked"}


# P51B113-F: choices in words, never an echo of the typed
# value or stored codes like in_progress / in_review.
_STATUS_WORDS = {"planned": "planned", "active": "being worked on",
                 "backlog": "waiting to start", "todo": "to do",
                 "in_progress": "in progress",
                 "in_review": "being checked",
                 "blocked": "blocked", "done": "done",
                 "cancelled": "cancelled"}


def _clean_status(value: str, allowed, words, label: str) -> str:
    # RAQ-E: "in-progress"/"in-review"/"to-do" refused while
    # "in progress"/"in_progress" worked — same choice.
    status = " ".join(
        value.strip().lower().replace("-", " ").split())
    status = words.get(status, status)
    if status not in allowed:
        choices = ", ".join(_STATUS_WORDS[s] for s in allowed)
        raise HTTPException(
            status_code=422,
            detail=f"Choose where this {label} stands: {choices}.")
    return status


def _clean_priority(value: str | None) -> str:
    if value is None:
        return "medium"
    priority = " ".join(
        value.strip().lower().replace("-", " ").split())
    if not priority:
        # RAN-E: priority:"" silently reset a high priority to
        # medium on edit; an empty choice refuses plainly
        # (omitting it is how "leave it / medium" is said).
        raise HTTPException(
            status_code=422,
            detail="Choose how important the task is: "
                   "low, medium or high.")
    priority = _PRIORITY_WORDS.get(priority, priority)
    if priority not in TASK_PRIORITIES:
        raise HTTPException(
            status_code=422,
            detail="Choose how important the task is: "
                   "low, medium or high.")
    return priority

__all__ = [
    "create_goal", "list_goals", "get_goal", "update_goal",
    "create_task", "list_goal_tasks", "list_tasks", "get_task",
    "update_task",
]

def _new_goal_id() -> str:
    from ..goal_models import _new_id

    return _new_id("goal")


def _new_task_id() -> str:
    from ..goal_models import _new_id

    return _new_id("task")


async def _get_goal(db: AsyncSession, user_id: str, goal_id: str) -> Goal:
    row = await db.get(Goal, goal_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(
            status_code=404,
            detail="That goal could not be found. "
                   "It may have been deleted.")
    return row


async def _get_task(db: AsyncSession, user_id: str, task_id: str) -> Task:
    row = await db.get(Task, task_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(
            status_code=404,
            detail="That task could not be found. "
                   "It may have been deleted.")
    return row


# FIX21-BACKEND: description was unbounded — a 2 MB goal
# description saved whole and rode every goals-list response
# (200 rows). Generous cap, plain refusal, nothing half-saved.
MAX_DESCRIPTION = 10_000


class ChecklistStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: str = Field(min_length=1, max_length=200)
    done: bool = False
    tool: str | None = Field(default=None, max_length=128,
                             pattern=r"^[a-z]+\.[a-z][a-z0-9-]*$")


class GoalChecklist(KeyedIn):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=128, pattern=r"^\S+$")
    steps: list[ChecklistStep] = Field(min_length=1, max_length=3)


class GoalIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=MAX_DESCRIPTION)
    parent_id: str | None = None
    checklist: GoalChecklist | None = None


class GoalUpdateIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None,
                                    max_length=MAX_DESCRIPTION)
    status: str | None = Field(default=None, max_length=32)


def _clean_parent(value: str | None, label: str) -> str | None:
    """RAM judge: "" means no larger goal/task (the email
    account "" reading), not a deleted one; spaces-only is
    neither, so it refuses plainly instead of a misleading
    404."""
    if value is not None and value and not value.strip():
        raise HTTPException(
            status_code=422,
            detail=f"Choose the larger {label} from the list, "
                   "or leave it empty — nothing was saved.")
    # RAQ-E: a real parent id with surrounding spaces 404'd
    # as a deleted goal/task.
    return value.strip() if value else None


@router.post("/goals", status_code=201)
async def create_goal(
    request: Request, payload: GoalIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await _goal_guards(request, set())
    parent_id = _clean_parent(payload.parent_id, "goal")
    title = _clean_title(payload.title, "goal")
    checklist = payload.checklist
    steps = [(_clean_title(step.title, "task"), step.done, step.tool)
             for step in checklist.steps] if checklist else []
    owner = user.id

    async def create():
        if parent_id is not None:
            await _get_goal(db, owner, parent_id)
        row = Goal(id=_new_goal_id(), user_id=owner, title=title,
                   description=payload.description or "", parent_id=parent_id)
        db.add(row)
        if steps:
            await db.flush()
            # Tasks lists are newest first. Insert the first step last.
            db.add_all([
                Task(id=_new_task_id(), user_id=owner, goal_id=row.id,
                     title=name, status="done" if done else "todo",
                     work_ref_type="tool" if tool else None, work_ref_id=tool)
                for name, done, tool in reversed(steps)
            ])
        await db.commit()
        await db.refresh(row)
        return goal_out(row)

    return await _create_once(
        db, owner, checklist.idempotency_key if checklist else None,
        "goal-checklist-create", "checklist", create)


async def _create_once(db, owner, key, scope, label, create):
    if not key:
        return await create()

    # Keep free-form titles and descriptions out of the replay record.
    shown_once = {}

    async def save():
        shown_once.update(await create())
        return {"id": shown_once["id"]}

    return await run_create_once(
        owner, scope=scope, label=label, kind="goal",
        key=key, produce=rollback_on_error(db, save),
        shown_once=shown_once)


def _page(limit: int, offset: int) -> tuple[int, int]:
    """P19-EVERYDAY paging guard shared by goals/tasks lists.

    FIX30-BACKEND: also clamps a huge offset (SQLite INTEGER
    overflow 500'd the list; PaginationParams clamps at 100M)."""
    if offset < 0:
        raise HTTPException(
            status_code=422,
            detail="That page of the list does not exist. "
                   "Start from the beginning of the list.")
    if limit < 1:  # RAM-E: 0 silently became 1
        raise HTTPException(
            status_code=422,
            detail="Show at least 1 at a time.")
    return min(limit, 200), min(offset, 100_000_000)


@router.get("/goals")
async def list_goals(
    request: Request,
    q: str = Query(default="", max_length=200),
    limit: int = 100, offset: int = 0,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    # P15-CAPABILITY: q searches title + description (case-insensitive,
    # wildcards literal); goals/tasks had no search at all.
    # P19-EVERYDAY: limit/offset paging with an exact total (the list
    # was unbounded), and task counts come from one grouped query for
    # the page instead of one query per goal (weak-laptop friendly).
    await _goal_guards(request, {"q", "limit", "offset"})
    limit, offset = _page(limit, offset)
    # FIX43-D: light columns (see goal_models.goal_list_columns);
    # the q search below still matches description in SQL.
    stmt = select(*goal_list_columns()).where(Goal.user_id == user.id)
    if needle := q.strip():
        stmt = stmt.where(or_(
            Goal.title.icontains(needle, autoescape=True),
            Goal.description.icontains(needle, autoescape=True)))
    total = await db.scalar(
        stmt.with_only_columns(func.count())) or 0
    goals = (await db.execute(
        stmt.order_by(desc(Goal.created_at), desc(Goal.id))
        .limit(limit).offset(offset)
    )).all()
    counts: dict[str, tuple[int, int]] = {}
    if goals:
        rows = (await db.execute(
            select(Task.goal_id, func.count(),
                   func.sum(case((Task.status.notin_(("done", "cancelled")), 1),
                                 else_=0)))
            .where(Task.user_id == user.id,
                   Task.goal_id.in_([g.id for g in goals]))
            .group_by(Task.goal_id))).all()
        counts = {gid: (n, int(open_n or 0)) for gid, n, open_n in rows}
    out = []
    for g in goals:
        item = goal_list_out(g)
        item["task_count"], item["open_task_count"] = counts.get(g.id, (0, 0))
        out.append(item)
    return {"goals": out, "total": total,
            "has_more": offset + len(out) < total,
            "limit": limit, "offset": offset}


@router.get("/goals/{goal_id}")
async def get_goal(
    request: Request, goal_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await _goal_guards(request, set())
    tree = await goal_tree(db, user.id, goal_id)
    if tree is None:
        raise HTTPException(
            status_code=404,
            detail="That goal could not be found. "
                   "It may have been deleted.")
    return tree


@router.patch("/goals/{goal_id}")
async def update_goal(
    request: Request, goal_id: str, payload: GoalUpdateIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    await _goal_guards(request, set())
    row = await _get_goal(db, user.id, goal_id)
    # Clean every value before changing anything, so a refusal
    # leaves the goal exactly as it was.
    title = _clean_title(payload.title, "goal") \
        if payload.title is not None else None
    status = _clean_status(
        payload.status, GOAL_STATUSES, _GOAL_STATUS_WORDS, "goal") \
        if payload.status is not None else None
    # RAO-E: an edit journals its undo like the delete beside
    # it (and life/calendar/automation/draft edits) — a mistyped
    # goal edit was permanent. No change, no journal entry.
    from ..undo_journal import (
        goal_snapshot, journal_add, state_fingerprint)
    previous = goal_snapshot(row)
    if title is not None:
        row.title = title
    if payload.description is not None:
        row.description = payload.description
    if status is not None:
        set_goal_status(row, status)
    journal_entry = None
    if goal_snapshot(row) != previous:
        journal_entry = await journal_add(
            db, user.id, action="edit_goal", surface="home",
            label=f"Edited goal '{previous['title']}'",
            inverse_kind="goal_restore",
            payload={"mode": "edit", "goal": previous,
                     "after_fingerprint": state_fingerprint(
                         goal_snapshot(row))},
            actor="user")
    await db.commit()
    await db.refresh(row)
    out = goal_out(row)
    if journal_entry is not None:
        out["undo_journal_id"] = journal_entry.id
    return out


class TaskIn(KeyedIn):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=MAX_DESCRIPTION)
    parent_id: str | None = None
    priority: str = Field(default="medium", max_length=32)
    assignee_team: str | None = Field(default=None, max_length=120)
    work_ref_type: str | None = Field(default=None, max_length=64)
    work_ref_id: str | None = Field(default=None, max_length=200)


class TaskUpdateIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None,
                                    max_length=MAX_DESCRIPTION)
    status: str | None = Field(default=None, max_length=32)
    priority: str | None = Field(default=None, max_length=32)
    assignee_team: str | None = Field(default=None, max_length=120)
    work_ref_type: str | None = Field(default=None, max_length=64)
    work_ref_id: str | None = Field(default=None, max_length=200)


def _clean_optional(value: str | None) -> str | None:
    """RAN-E: an empty link/team picker means "none" — a
    spaces-only value was saved as if it were a real team/link,
    and work_ref_type:"" refused instead of meaning unlinked."""
    return (value or "").strip() or None


def _check_work_ref(payload_work_ref_type: str | None) -> None:
    if payload_work_ref_type is not None and payload_work_ref_type not in WORK_REF_TYPES:
        raise HTTPException(
            status_code=422,
            detail="Choose what this task is linked to: "
                   "a team run, a workflow, a notebook, "
                   "a run, a tool, or something else.")


@router.post("/goals/{goal_id}/tasks", status_code=201)
async def create_task(
    request: Request, goal_id: str, payload: TaskIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    await _goal_guards(request, set())
    goal = await _get_goal(db, user.id, goal_id)
    _check_work_ref(_clean_optional(payload.work_ref_type))
    parent_id = _clean_parent(payload.parent_id, "task")
    if parent_id is not None:
        parent = await _get_task(db, user.id, parent_id)
        if parent.goal_id != goal.id:
            raise HTTPException(
                status_code=422,
                detail="That larger task belongs to a different "
                       "goal. Choose a task from this goal, or "
                       "add this task on its own.")
    row = Task(id=_new_task_id(), user_id=user.id, goal_id=goal.id,
               parent_id=parent_id,
               title=_clean_title(payload.title, "task"),
               description=payload.description or "",
               priority=_clean_priority(payload.priority),
               assignee_team=_clean_optional(payload.assignee_team),
               work_ref_type=_clean_optional(payload.work_ref_type),
               work_ref_id=_clean_optional(payload.work_ref_id))

    async def create():
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return task_out(row)

    return await _create_once(
        db, user.id, payload.idempotency_key,
        f"goal-task-create:{goal.id}", "goal task", create)


@router.get("/goals/{goal_id}/tasks")
async def list_goal_tasks(
    request: Request, goal_id: str, limit: int = 100, offset: int = 0,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    # P19-EVERYDAY: paged with an exact total, like every other list.
    await _goal_guards(request, {"limit", "offset"})
    limit, offset = _page(limit, offset)
    goal = await _get_goal(db, user.id, goal_id)
    # FIX39-D: light columns (see goal_models.task_list_out).
    stmt = select(*TASK_LIST_COLUMNS).where(
        Task.user_id == user.id, Task.goal_id == goal.id)
    total = await db.scalar(
        stmt.with_only_columns(func.count())) or 0
    rows = (await db.execute(
        stmt.order_by(Task.created_at, Task.id)
        .limit(limit).offset(offset)
    )).all()
    return {"goal_id": goal.id,
            "tasks": [task_list_out(r) for r in rows],
            "total": total, "has_more": offset + len(rows) < total,
            "limit": limit, "offset": offset}


@router.get("/tasks")
async def list_tasks(
    request: Request,
    goal_id: str | None = None, project_id: str | None = None,
    open_only: bool = True, status: str | None = None,
    q: str = Query(default="", max_length=200),
    limit: int = 100, offset: int = 0,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    # P15-CAPABILITY: q searches title + description, composing with
    # open_only / goal / project scoping (never widening it).
    # P19-EVERYDAY: one SQL path for open/all (search used to filter
    # in Python after fetching every open task), a server-side status
    # filter (the view filtered client-side over the whole list), and
    # limit/offset paging with an exact total. ``status`` composes
    # with ``open_only``: done + open-only is honestly empty.
    await _goal_guards(request, {"goal_id", "project_id",
                                 "open_only", "status", "q",
                                 "limit", "offset"})
    limit, offset = _page(limit, offset)
    # RAM judge: an empty filter is "all" (a picker's empty
    # choice), not a scope that silently empties the list.
    goal_id = (goal_id or "").strip() or None
    project_id = (project_id or "").strip() or None
    status = (status or "").strip() or None
    if status is not None:
        status = _clean_status(
            status, TASK_STATUSES, _TASK_STATUS_WORDS, "task")
    # FIX39-D: light columns (see goal_models.task_list_out);
    # the q search below still matches description in SQL.
    stmt = select(*TASK_LIST_COLUMNS).where(Task.user_id == user.id)
    if open_only:
        stmt = stmt.where(Task.status.notin_(("done", "cancelled")))
    if status is not None:
        stmt = stmt.where(Task.status == status)
    if goal_id is not None:
        stmt = stmt.where(Task.goal_id == goal_id)
    if project_id is not None:
        stmt = stmt.where(Task.project_id == project_id)
    if needle := q.strip():
        stmt = stmt.where(or_(
            Task.title.icontains(needle, autoescape=True),
            Task.description.icontains(needle, autoescape=True)))
    total = await db.scalar(
        stmt.with_only_columns(func.count())) or 0
    rows = (await db.execute(
        stmt.order_by(desc(Task.created_at), desc(Task.id))
        .limit(limit).offset(offset))).all()
    return {"tasks": [task_list_out(r) for r in rows], "total": total,
            "has_more": offset + len(rows) < total,
            "limit": limit, "offset": offset}


@router.get("/tasks/{task_id}")
async def get_task(
    request: Request, task_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await _goal_guards(request, set())
    return task_out(await _get_task(db, user.id, task_id))


@router.patch("/tasks/{task_id}")
async def update_task(
    request: Request, task_id: str, payload: TaskUpdateIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    await _goal_guards(request, set())
    row = await _get_task(db, user.id, task_id)
    _check_work_ref(_clean_optional(payload.work_ref_type))
    # Clean every value before changing anything, so a refusal
    # leaves the task exactly as it was.
    title = _clean_title(payload.title, "task") \
        if payload.title is not None else None
    status = _clean_status(
        payload.status, TASK_STATUSES, _TASK_STATUS_WORDS, "task") \
        if payload.status is not None else None
    priority = _clean_priority(payload.priority) \
        if payload.priority is not None else None
    # RAO-E: an edit journals its undo like the delete beside
    # it — a mistyped task edit was permanent. No change, no
    # journal entry.
    from ..undo_journal import (
        journal_add, state_fingerprint, task_snapshot)
    previous = task_snapshot(row)
    if title is not None:
        row.title = title
    if payload.description is not None:
        row.description = payload.description
    if status is not None:
        set_task_status(row, status)
    if priority is not None:
        row.priority = priority
    if payload.assignee_team is not None:
        row.assignee_team = _clean_optional(payload.assignee_team)
    if payload.work_ref_type is not None:
        row.work_ref_type = _clean_optional(payload.work_ref_type)
    if payload.work_ref_id is not None:
        row.work_ref_id = _clean_optional(payload.work_ref_id)
    journal_entry = None
    if task_snapshot(row) != previous:
        journal_entry = await journal_add(
            db, user.id, action="edit_task", surface="home",
            label=f"Edited task '{previous['title']}'",
            inverse_kind="task_restore",
            payload={"mode": "edit", "task": previous,
                     "after_fingerprint": state_fingerprint(
                         task_snapshot(row))},
            actor="user")
    await db.commit()
    await db.refresh(row)
    out = task_out(row)
    if journal_entry is not None:
        out["undo_journal_id"] = journal_entry.id
    return out


# P10-AGENT: owner-scoped deletes so agent-created goals/tasks have a
# real Undo (tools/undo.py) and the user can remove them too. Deleting
# a goal detaches its tasks (goal_id nulled) rather than deleting work
# the user may still want; deleting a task removes just that task.
@router.delete("/goals/{goal_id}")
async def delete_goal(
    request: Request, goal_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await _goal_guards(request, set())
    row = await _get_goal(db, user.id, goal_id)
    tasks = (await db.execute(
        select(Task).where(Task.user_id == user.id,
                           Task.goal_id == goal_id)
    )).scalars().all()
    for task in tasks:
        task.goal_id = None
    # FIX16: subgoals kept parent_id pointing at the deleted goal,
    # so the FK refused the delete with a misleading generic 409
    # ("already exists… nothing new was saved") and the goal could
    # never be removed. Detach subgoals like tasks; undo relinks
    # exactly the ones detached here and still unlinked.
    subgoals = (await db.execute(
        select(Goal).where(Goal.user_id == user.id,
                           Goal.parent_id == goal_id)
    )).scalars().all()
    for subgoal in subgoals:
        subgoal.parent_id = None
    # P49-UNDO: snapshot + the exact tasks this delete unlinked,
    # so undo brings the goal back and relinks them (only ones
    # still unlinked).
    from ..undo_journal import goal_snapshot, journal_add
    entry = await journal_add(
        db, user.id, action="delete_goal", surface="home",
        label=f"Deleted goal '{row.title}'",
        inverse_kind="goal_restore",
        payload={"goal": goal_snapshot(row),
                 "relink_task_ids": [t.id for t in tasks],
                 "relink_subgoal_ids": [s.id for s in subgoals]},
        actor="user")
    await db.delete(row)
    await db.commit()
    out = {"ok": True, "detached_tasks": len(tasks),
           "detached_subgoals": len(subgoals)}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.delete("/tasks/{task_id}")
async def delete_task(
    request: Request, task_id: str,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await _goal_guards(request, set())
    row = await _get_task(db, user.id, task_id)
    # FIX16: subtasks kept parent_id pointing at the deleted task,
    # so the FK refused the delete with a misleading generic 409
    # and a parent task could never be removed. Detach subtasks
    # (they survive as top-level tasks); undo relinks exactly the
    # ones detached here and still unlinked.
    subtasks = (await db.execute(
        select(Task).where(Task.user_id == user.id,
                           Task.parent_id == task_id)
    )).scalars().all()
    for subtask in subtasks:
        subtask.parent_id = None
    from ..undo_journal import journal_add, task_snapshot
    entry = await journal_add(
        db, user.id, action="delete_task", surface="home",
        label=f"Deleted task '{row.title}'",
        inverse_kind="task_restore",
        payload={"mode": "recreate", "task": task_snapshot(row),
                 "relink_subtask_ids": [s.id for s in subtasks]},
        actor="user")
    await db.delete(row)
    await db.commit()
    out = {"ok": True, "detached_subtasks": len(subtasks)}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out
