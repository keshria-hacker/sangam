"""
goal_models.py — Wave-2 deep-knowledge: Goal + Task threads
(the runs mirror port, single-user scope only).

Sangam previously could not represent "work that remains open": the
only "goals" were free-text strings on a spec payload. These tables
are the structural fix. They live here — NOT in models.py, per the
coordination rules — and are registered on Base.metadata when this
module (or goals_routes) is imported.

* Goal tree: self-referential ``parent_id``, status lifecycle
  planned -> active -> done | cancelled.
* Task tree: self-referential ``parent_id`` (subtasks), optional
  ``goal_id``, status lifecycle backlog -> todo -> in_progress ->
  in_review -> blocked -> done | cancelled (any listed status is
  accepted on update; the lifecycle is a convention, not a locked
  state machine — blocked tasks must be reachable from any state).
* ``work_ref`` bridge: ``work_ref_type`` + ``work_ref_id`` point at
  things Sangam already has — a team-run id, a workflow id, or a
  notebook id — so a task links to the run that closed it.
* ``status_version`` is an optimistic-concurrency counter, bumped
  on every status change (the runs mirror's ``statusVersion``).

Deliberately NOT ported: companies, multi-user, budgets, org chart.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey, desc, select
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL

GOAL_STATUSES = ("planned", "active", "done", "cancelled")
TASK_STATUSES = ("backlog", "todo", "in_progress", "in_review", "blocked",
                 "done", "cancelled")
WORK_REF_TYPES = ("team_run", "workflow", "notebook", "run", "tool", "other")
# FIX16: the one priority vocabulary (tools/workflows already used
# low/medium/high; the HTTP routes accepted anything, e.g. "bogus").
TASK_PRIORITIES = ("low", "medium", "high")


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    parent_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("goals.id"), nullable=True, default=None)
    status: Mapped[str] = mapped_column(String(16), default="planned")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    goal_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("goals.id"), nullable=True, default=None)
    # SG-0093 (D-WS2-6): optional project scope — a task can belong to
    # a project instead of (or as well as) a goal. Nullable: existing
    # goal tasks and goal-less tasks stay unscoped. A deleted project
    # nulls this link (delete_project); the task itself survives.
    project_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("projects.id"), nullable=True, default=None)
    parent_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("tasks.id"), nullable=True, default=None)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="backlog")
    status_version: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    assignee_team: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    work_ref_type: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    work_ref_id: Mapped[str | None] = mapped_column(String(128), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


def goal_out(row: Goal) -> dict:
    return {
        "id": row.id, "title": row.title, "description": row.description,
        "parent_id": row.parent_id, "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def task_out(row: Task) -> dict:
    return {
        "id": row.id, "goal_id": row.goal_id, "project_id": row.project_id,
        "parent_id": row.parent_id,
        "title": row.title, "description": row.description,
        "status": row.status, "status_version": row.status_version,
        "priority": row.priority, "assignee_team": row.assignee_team,
        "work_ref_type": row.work_ref_type, "work_ref_id": row.work_ref_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


# FIX39-D: light task-list columns/out. The hub and project task
# screens show title/status/priority (+ goal link) and never the
# description, but every list row hauled and shipped it whole
# (write-capped at 10,000 chars; 200 rows = 2.07 MB bench).
# ``description`` is omitted, not emptied; search still matches it
# in SQL and GET /tasks/{id} (task_out) stays whole.
TASK_LIST_COLUMNS = (
    Task.id, Task.goal_id, Task.project_id, Task.parent_id,
    Task.title, Task.status, Task.status_version, Task.priority,
    Task.assignee_team, Task.work_ref_type, Task.work_ref_id,
    Task.created_at, Task.updated_at,
)


def task_list_out(row) -> dict:
    return {
        "id": row.id, "goal_id": row.goal_id,
        "project_id": row.project_id, "parent_id": row.parent_id,
        "title": row.title,
        "status": row.status, "status_version": row.status_version,
        "priority": row.priority, "assignee_team": row.assignee_team,
        "work_ref_type": row.work_ref_type,
        "work_ref_id": row.work_ref_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


# FIX43-D: light goal-list columns/out. The hub goal list shows
# title/status/counts plus the description as a one-line hint, but
# every list row hauled and shipped the description whole
# (write-capped at 10,000 chars; 100 goals = 1.02 MB bench) — the
# task list got this treatment in FIX39-D, goals did not.
# ``description`` is a 201-char SQL preview with
# ``description_truncated`` saying when it is not the whole text;
# search still matches the full description in SQL and the goal
# tree detail (goal_out) stays whole.
def goal_list_columns():
    from sqlalchemy import func

    return (
        Goal.id, Goal.title,
        func.substr(Goal.description, 1, 201).label("description"),
        (func.length(func.coalesce(Goal.description, "")) > 201)
        .label("description_truncated"),
        Goal.parent_id, Goal.status, Goal.created_at, Goal.updated_at,
    )


def goal_list_out(row) -> dict:
    return {
        "id": row.id, "title": row.title,
        "description": row.description or "",
        "description_truncated": bool(row.description_truncated),
        "parent_id": row.parent_id, "status": row.status,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def set_task_status(row: Task, status: str) -> None:
    """Apply a status change, bumping the concurrency counter only
    when the status actually changes."""
    if status not in TASK_STATUSES:
        raise ValueError(f"Unknown task status: {status}")
    if row.status != status:
        row.status = status
        row.status_version = (row.status_version or 0) + 1
        row.updated_at = _now()


def set_goal_status(row: Goal, status: str) -> None:
    if status not in GOAL_STATUSES:
        raise ValueError(f"Unknown goal status: {status}")
    row.status = status
    row.updated_at = _now()


async def goal_tree(db: AsyncSession, user_id: str, goal_id: str) -> dict | None:
    """A goal with its whole nested tree: subgoals and tasks at
    every depth. RAN-E: only one level was expanded, so a
    third-level task was counted in task_count but shown
    nowhere and a sub-subgoal vanished entirely — a silent cut.
    Returns None when missing/foreign. A legacy cycle or a
    parent outside the fetched set can never hide a row: cycle
    members are visited once and orphans surface at top level."""
    goal = await db.get(Goal, goal_id)
    if goal is None or goal.user_id != user_id:
        return None
    out = goal_out(goal)
    # Every descendant goal, level by level (single-person scale).
    descendants: list[Goal] = []
    frontier = [goal.id]
    seen = {goal.id}
    while frontier:
        children = (await db.execute(
            select(Goal).where(Goal.user_id == user_id,
                               Goal.parent_id.in_(frontier))
            .order_by(Goal.created_at, Goal.id)
        )).scalars().all()
        frontier = []
        for child in children:
            if child.id in seen:
                continue
            seen.add(child.id)
            descendants.append(child)
            frontier.append(child.id)
    nodes = {goal.id: out}
    for child in descendants:
        nodes[child.id] = goal_out(child)
    for node in nodes.values():
        node["subgoals"] = []
    for child in descendants:
        parent = nodes.get(child.parent_id)
        if parent is not None and child.parent_id != child.id:
            parent["subgoals"].append(nodes[child.id])
        elif child.id != goal.id:
            out["subgoals"].append(nodes[child.id])

    def _count(node: dict, guard: set) -> int:
        total = 0
        for sub in node["subgoals"]:
            if sub["id"] in guard:
                continue
            guard.add(sub["id"])
            total += 1 + _count(sub, guard)
        node["subgoal_count"] = total
        return total

    _count(out, {goal.id})
    tasks = (await db.execute(
        select(Task).where(Task.user_id == user_id, Task.goal_id == goal.id)
        .order_by(Task.created_at, Task.id)
    )).scalars().all()
    task_nodes = {t.id: task_out(t) for t in tasks}
    for node in task_nodes.values():
        node["subtasks"] = []
    top_tasks: list[dict] = []
    for t in tasks:
        node = task_nodes[t.id]
        parent = task_nodes.get(t.parent_id) \
            if t.parent_id and t.parent_id != t.id else None
        if parent is not None:
            parent["subtasks"].append(node)
        else:
            top_tasks.append(node)
    # A legacy parent cycle would otherwise hide its members.
    reachable: set = set()
    stack = list(top_tasks)
    while stack:
        node = stack.pop()
        if node["id"] in reachable:
            continue
        reachable.add(node["id"])
        stack.extend(node["subtasks"])
    for t in tasks:
        if t.id not in reachable:
            top_tasks.append(task_nodes[t.id])
            reachable.add(t.id)
    out["tasks"] = top_tasks
    out["task_count"] = len(tasks)
    out["open_task_count"] = sum(
        1 for t in tasks if t.status not in ("done", "cancelled"))
    return out


async def open_tasks(db: AsyncSession, user_id: str, goal_id: str | None = None,
                     project_id: str | None = None) -> list[Task]:
    """Tasks that remain open (not done/cancelled), optionally
    scoped to one goal or one project — the "what needs me" list for the Work tab."""
    stmt = select(Task).where(
        Task.user_id == user_id,
        Task.status.notin_(("done", "cancelled")),
    ).order_by(desc(Task.created_at), desc(Task.id))
    if goal_id is not None:
        stmt = stmt.where(Task.goal_id == goal_id)
    if project_id is not None:
        stmt = stmt.where(Task.project_id == project_id)
    rows = (await db.execute(stmt)).scalars().all()
    return list(rows)
