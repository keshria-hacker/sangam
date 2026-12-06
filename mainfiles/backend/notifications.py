"""notifications.py — durable scheduled-task notifications (SG-0647, D-SN-6–D-SN-10).

The delivery guarantee for scheduled tasks, defined:

* At-least-once inbox recording with a dedup key: every scheduled-task
  execution (automation run, workflow scheduler run, manual/background
  workflow run, startup-reconciled interrupted run) records exactly one
  ``notifications`` row AND one ``security_audit`` row
  (``notification.recorded``), in the same transaction as the run's
  terminal state — even when the run fails, the worker restarts, or
  delivery is retried.
* The dedup key is unique: a second recording attempt for the same
  execution is a no-op (insert-or-ignore under a savepoint, so a
  duplicate never fails the caller's transaction). Retries therefore
  can never duplicate a notification.
* Reconciliation (``reconcile_scheduled_notifications``) is the retry
  path: it backfills a notification for any terminal run or any
  pre-batch automation run that has none, under the same key scheme,
  so re-running it is also a no-op.

Live external delivery (email/push) is out of scope: the inbox row +
its audit row IS the guarantee.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .models import Automation, Notification, WorkflowRun
from .security_guardrails import audit_row

logger = logging.getLogger(__name__)

# Kinds by run outcome: succeeded -> *_completed, failed -> *_failed,
# anything needing the user (paused / awaiting_input / cancelled /
# interrupted) -> *_attention.
WORKFLOW_ATTENTION_STATUSES = ("paused", "awaiting_input", "cancelled", "interrupted")


def dedup_key_for_workflow_run(workflow_id: str, run_id: str) -> str:
    """Dedup key for one workflow run (D-SN-8).

    The run row is durable, so the same key is derivable at execution
    time and at reconciliation — a backfill can never duplicate a
    notification the executor already recorded.
    """
    return f"workflow:{workflow_id}:{run_id}"


def dedup_key_for_workflow_slot(workflow_id: str, due_at: datetime | str) -> str:
    """Dedup key for a scheduler slot that produced no run row (D-SN-8).

    Used when ``run_workflow_row`` raises before creating a run row:
    ``due_at`` is the workflow's ``next_run`` before recompute, so a
    re-tick of the same due slot dedups against the first recording.
    """
    slot = due_at.isoformat() if isinstance(due_at, datetime) else str(due_at)
    return f"workflow:{workflow_id}:slot:{slot}"


def dedup_key_for_automation_run(automation_id: str, run_id: str) -> str:
    """Dedup key for one automation execution (D-SN-8).

    ``run_id`` is a fresh per-execution id generated in
    ``execute_automation`` and returned in the result dict.
    """
    return f"automation:{automation_id}:run:{run_id}"


def dedup_key_for_automation_backfill(automation_id: str, last_run: datetime | str) -> str:
    """Dedup key for a reconciliation backfill (D-SN-8).

    A distinct key from real executions, so a backfill can never
    collide with a real run's notification, and re-running
    reconciliation is a no-op.
    """
    slot = last_run.isoformat() if isinstance(last_run, datetime) else str(last_run)
    return f"automation:{automation_id}:reconciled:{slot}"


def workflow_kind_for_status(status: str) -> str:
    """Notification kind for a workflow run's terminal status."""
    if status == "succeeded":
        return "workflow_completed"
    if status == "failed":
        return "workflow_failed"
    return "workflow_attention"


async def record_notification(
    db: Any, *, user_id: str, dedup_key: str, kind: str, title: str,
    body: str = "", source_type: str, source_id: str, run_id: str | None = None,
) -> Notification | None:
    """Record one notification + its audit row, idempotently.

    Returns the existing row when ``dedup_key`` is already recorded
    (no second row, no second audit row). The insert runs under a
    savepoint so a concurrent duplicate fails only the savepoint, never
    the caller's transaction; the audit row is written only for a
    genuinely new notification, in the caller's transaction, so a
    rollback of the run's terminal state also rolls back its
    notification — the two can never split. Never raises for a
    duplicate; other errors propagate so the caller can decide (the
    scheduled-task paths treat a recording failure as fatal to the
    commit, never silent).
    """
    existing = (await db.execute(
        select(Notification).where(Notification.dedup_key == dedup_key)
    )).scalars().first()
    if existing is not None:
        return existing
    note = Notification(
        user_id=user_id, dedup_key=dedup_key, kind=kind, title=title[:200],
        body=body[:2000], source_type=source_type, source_id=source_id,
        run_id=run_id,
    )
    db.add(note)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError:
        # A concurrent recording won the race: return the winner.
        existing = (await db.execute(
            select(Notification).where(Notification.dedup_key == dedup_key)
        )).scalars().first()
        return existing
    db.add(audit_row(
        run_id=run_id or dedup_key, user_id=user_id,
        action="notification.recorded",
        summary=f"{kind} for {source_type} {source_id}"
                + (f" (run {run_id})" if run_id else "") + f": {title}",
    ))
    await db.flush()
    return note


async def record_workflow_run_notification(
    db: Any, run: Any, workflow_name: str,
) -> Notification | None:
    """Record the notification for one finished workflow run.

    Call before the commit that persists the run's terminal state so
    the notification and the terminal state commit atomically. The
    kind follows the run status; attention kinds name what the user
    must do (resume a paused/interrupted run, answer an awaiting-input
    run, or inspect a cancelled one).
    """
    kind = workflow_kind_for_status(run.status)
    if kind == "workflow_completed":
        title = f"Workflow {workflow_name} finished"
        body = "The scheduled workflow run completed successfully."
    elif kind == "workflow_failed":
        title = f"Workflow {workflow_name} failed"
        body = f"The scheduled workflow run failed: {(run.error or 'unknown error')[:500]}"
    else:
        title = f"Workflow {workflow_name} needs attention"
        body = (f"The workflow run is {run.status}"
                + (f": {(run.error or '')[:500]}" if run.error else "")
                + ". Resume it from its checkpoint or inspect the run.")
    return await record_notification(
        db, user_id=run.user_id,
        dedup_key=dedup_key_for_workflow_run(run.workflow_id, run.id),
        kind=kind, title=title, body=body,
        source_type="workflow", source_id=run.workflow_id, run_id=run.id,
    )


async def record_automation_notification(
    db: Any, auto: Any, *, run_id: str, ok: bool, detail: str = "",
) -> Notification | None:
    """Record the notification for one automation execution.

    Call before the commit that persists ``last_run`` / ``next_run``
    so the notification and the run state commit atomically.
    """
    kind = "automation_completed" if ok else "automation_failed"
    title = (f"Automation {auto.name} finished" if ok
             else f"Automation {auto.name} failed")
    body = (f"The scheduled automation '{auto.name}' ({auto.action}) completed."
            + (f" {detail}" if detail else "")) if ok else (
        f"The scheduled automation '{auto.name}' ({auto.action}) failed: "
        f"{(detail or 'unknown error')[:500]}")
    return await record_notification(
        db, user_id=auto.user_id,
        dedup_key=dedup_key_for_automation_run(auto.id, run_id),
        kind=kind, title=title, body=body,
        source_type="automation", source_id=auto.id, run_id=run_id,
    )


async def reconcile_scheduled_notifications(db: Any, user_id: str) -> dict[str, int]:
    """Backfill notifications for runs that have none (D-SN-10).

    The retry path for any recording lost to a crash — unreachable in
    new code, where the notification commits with the terminal state —
    and for every pre-batch row, which predates notification
    recording. (i) Every terminal ``WorkflowRun`` of the caller's
    workflows with no notification for its run key gets a backfilled
    notification of the matching kind. (ii) Every ``Automation`` of
    the caller with ``last_run`` set and no notification at all for
    that automation gets one ``automation_attention`` backfill whose
    body states the run outcome was not captured. Re-running is a
    no-op: the same keys dedup. Returns ``{"backfilled": n,
    "skipped": n}``.
    """
    backfilled = 0
    skipped = 0
    runs = (await db.execute(
        select(WorkflowRun).where(
            WorkflowRun.user_id == user_id,
            WorkflowRun.status.in_(
                ("succeeded", "failed", "cancelled", "interrupted",
                 "paused", "awaiting_input")),
        )
    )).scalars().all()
    for run in runs:
        key = dedup_key_for_workflow_run(run.workflow_id, run.id)
        existing = (await db.execute(
            select(Notification).where(Notification.dedup_key == key)
        )).scalars().first()
        if existing is not None:
            skipped += 1
            continue
        from .models import Workflow

        wf = await db.get(Workflow, run.workflow_id)
        name = wf.name if wf is not None else run.workflow_id
        kind = workflow_kind_for_status(run.status)
        note = await record_workflow_run_notification(db, run, name)
        if note is not None:
            # Mark the backfill honestly: the body gains the note, the
            # kind stays the run's own kind (a failed run backfills as
            # failed, not as attention).
            note.body = (note.body + " [Recorded by reconciliation — the run "
                         "finished before notification recording existed, or "
                         "its original notification was lost.]")
            backfilled += 1
        else:  # pragma: no cover — record_* returns None only on error
            skipped += 1
    autos = (await db.execute(
        select(Automation).where(Automation.user_id == user_id)
    )).scalars().all()
    for auto in autos:
        if not auto.last_run:
            skipped += 1
            continue
        any_note = (await db.execute(
            select(Notification).where(
                Notification.source_type == "automation",
                Notification.source_id == auto.id,
            )
        )).scalars().first()
        if any_note is not None:
            skipped += 1
            continue
        await record_notification(
            db, user_id=user_id,
            dedup_key=dedup_key_for_automation_backfill(auto.id, auto.last_run),
            kind="automation_attention",
            title=f"Automation {auto.name} needs attention",
            body=(f"Automation '{auto.name}' ran at {auto.last_run.isoformat()} "
                  "but no notification was recorded for that run — it predates "
                  "notification recording. Check the automation's last run."),
            source_type="automation", source_id=auto.id,
        )
        backfilled += 1
    await db.commit()
    return {"backfilled": backfilled, "skipped": skipped}
