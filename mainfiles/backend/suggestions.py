"""
suggestions.py — proactive cross-task suggestions (SG-0733, D-WF2-14).

A read-only computed view over the caller's OWN state — nothing is
scanned across accounts, nothing is written, and no model is called.
Three sources, in priority order:

1. workflow runs needing attention (failed / paused / awaiting_input /
   interrupted) — the run is resumable from its checkpoint;
2. evaluation tasks awaiting approval — the suggestion points at the
   approve gate; it never approves (creating a task is not approval
   to spend provider calls, D-EVAL-9);
3. tasks that were started but are not done (todo / in_progress /
   in_review / blocked).

Each item carries a stable id of ``kind:ref_id:status`` so the Home
surface can dismiss it client-side and a status change re-surfaces
it. Cap 10 items.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select

from .automations import OPEN_TASK_STATUSES, WORKFLOW_ATTENTION_STATUSES
from .goal_models import Task
from .models import EvalTask, Workflow, WorkflowRun

SUGGESTION_LIMIT = 10


async def compute_suggestions(db: Any, user_id: str,
                              limit: int = SUGGESTION_LIMIT) -> list[dict]:
    """Compute the caller's proactive suggestions (newest first per kind)."""
    if not user_id:
        return []
    items: list[dict] = []

    # FIX32-C: light columns — whole WorkflowRun/EvalTask/Task
    # entities hauled input/output/node-results JSON, eval prompts
    # and task descriptions for the handful of fields below.
    runs = (await db.execute(
        select(WorkflowRun.id, WorkflowRun.status, WorkflowRun.error,
               WorkflowRun.workflow_id, WorkflowRun.started_at,
               Workflow.name)
        .join(Workflow, Workflow.id == WorkflowRun.workflow_id)
        .where(WorkflowRun.user_id == user_id,
               WorkflowRun.status.in_(WORKFLOW_ATTENTION_STATUSES))
        .order_by(WorkflowRun.started_at.desc().nullslast(),
                  WorkflowRun.id.desc())
        .limit(limit)
    )).all()
    for run in runs:
        name = run.name
        items.append({
            "id": f"workflow_attention:{run.id}:{run.status}",
            "kind": "workflow_attention",
            "title": f"Workflow “{name}” needs attention",
            "detail": f"Run {run.status}" + (f": {run.error}" if run.error else "") + ". Resume it from its checkpoint.",
            "action": {"type": "open_workflow_run", "workflow_id": run.workflow_id,
                       "run_id": run.id},
            "updated_at": (run.started_at.isoformat() if run.started_at else None),
        })

    eval_tasks = (await db.execute(
        select(EvalTask.id, EvalTask.name, EvalTask.created_at)
        .where(EvalTask.user_id == user_id,
               EvalTask.approved.is_(False))
        .order_by(EvalTask.created_at.desc(), EvalTask.id.desc())
        .limit(limit)
    )).all()
    for task in eval_tasks:
        items.append({
            "id": f"eval_awaiting_approval:{task.id}",
            "kind": "eval_awaiting_approval",
            "title": f"Evaluation “{task.name}” awaits approval",
            "detail": "Approve it before any provider calls are spent on it.",
            "action": {"type": "open_eval_task", "eval_task_id": task.id},
            "updated_at": task.created_at.isoformat() if task.created_at else None,
        })

    tasks = (await db.execute(
        select(Task.id, Task.title, Task.status, Task.priority,
               Task.goal_id, Task.updated_at)
        .where(Task.user_id == user_id,
               Task.status.in_(OPEN_TASK_STATUSES))
        .order_by(Task.updated_at.desc(), Task.id.desc())
        .limit(limit)
    )).all()
    for task in tasks:
        items.append({
            "id": f"task_open:{task.id}:{task.status}",
            "kind": "task_open",
            "title": task.title,
            "detail": f"Status: {task.status}" + (
                f" · Priority: {task.priority}" if task.priority else ""),
            "action": {"type": "open_task", "task_id": task.id,
                       "goal_id": task.goal_id},
            "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        })

    # Kinds are already in priority order (workflow > eval > task);
    # within a kind the queries ordered newest-first.
    return items[:limit]
