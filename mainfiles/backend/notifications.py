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

Live external delivery: P3-66 added the Gotify push channel; P3-74
(#55) extends the hook at the end of ``record_notification`` to fan out
to Gotify + Telegram/Discord/Slack/email with per-channel event
selection and failure hygiene — see
``notify_channels.dispatch_notification``. In-app recording stays the
guarantee; a failed push is a recorded ``failed`` delivery attempt,
never a broken notification.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import exists, func, literal, select
from sqlalchemy.exc import IntegrityError

from .models import Automation, Notification, WorkflowRun
# FIX6-SPEED: security_guardrails (31 KB) loads when a notification
# is recorded, not when the eager bell routes import this module.

logger = logging.getLogger(__name__)

# Kinds by run outcome: succeeded -> *_completed, failed -> *_failed,
# anything needing the user (paused / awaiting_input / cancelled /
# interrupted) -> *_attention.
WORKFLOW_ATTENTION_STATUSES = ("paused", "awaiting_input", "cancelled", "interrupted")

# P51B127-A: inbox/push bodies used to embed the stored run
# error verbatim (raw exception, path or secret on legacy
# rows), the machine status (``awaiting_input``), the
# automation action code, a workflow id when its name was
# gone, and a raw ISO timestamp. Authored plain sentences
# are preserved; anything else becomes one plain sentence
# with the next step.
_STATUS_WORDS = {
    "paused": "paused",
    "awaiting_input": "waiting for your answer",
    "cancelled": "cancelled",
    "interrupted": "stopped before it finished",
}


def _plain_detail(detail: str | None, fallback: str) -> str:
    from .contracts import plain_failure_message  # noqa: PLC0415

    return plain_failure_message((detail or "")[:500], fallback)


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
    if status == "succeeded_with_errors":
        # Finished, but steps failed along the way — attention, not
        # a clean "completed successfully" (P11-AUTO-AGENT).
        return "workflow_attention"
    if status == "failed":
        return "workflow_failed"
    return "workflow_attention"


async def record_notification_with_created(  # noqa: PLR0913 — db + identity + content + source + run is the call's full identity; a params object would hide it (pre-existing: 9 args before P3-66 added deliver)
    db: Any, *, user_id: str, dedup_key: str, kind: str, title: str,
    body: str = "", source_type: str, source_id: str, run_id: str | None = None,
    deliver: bool = True, event_type: str | None = None,
) -> tuple[Notification | None, bool]:
    """Record one notification + its audit row, idempotently.

    Returns ``(row, created)``: the existing row with ``created``
    False when ``dedup_key`` is already recorded (P46-PERF: batch
    callers count genuinely new rows exactly, even when a concurrent
    recording wins the savepoint race), else the new row and True.
    (no second row, no second audit row). The insert runs under a
    savepoint so a concurrent duplicate fails only the savepoint, never
    the caller's transaction; the audit row is written only for a
    genuinely new notification, in the caller's transaction, so a
    rollback of the run's terminal state also rolls back its
    notification — the two can never split. Never raises for a
    duplicate; other errors propagate so the caller can decide (the
    scheduled-task paths treat a recording failure as fatal to the
    commit, never silent).

    P3-66: when ``deliver`` is True (the default) and the notification
    is genuinely new, the Gotify delivery hook
    (``gotify.maybe_deliver_for_notification``) runs after the in-app
    record is flushed, in the caller's session and transaction — the
    attempt row commits atomically with the notification, and the hook
    can never raise, so a delivery failure is a recorded ``failed``
    attempt, never a broken notification. A duplicate recording never
    re-delivers. Pass ``deliver=False`` for backfills (``reconcile_*``):
    a run that finished long ago must not push a stale alert to the
    phone. A caller rollback after a successful POST leaves no attempt
    row (the push was real but unlogged) — all call sites commit
    immediately after recording, so this is a crash-only edge.
    """
    existing = (await db.execute(
        select(Notification).where(Notification.dedup_key == dedup_key)
    )).scalars().first()
    if existing is not None:
        return existing, False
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
        return existing, False
    from .security_guardrails import audit_row

    db.add(audit_row(
        run_id=run_id or dedup_key, user_id=user_id,
        action="notification.recorded",
        summary=f"{kind} for {source_type} {source_id}"
                + (f" (run {run_id})" if run_id else "") + f": {title}",
    ))
    await db.flush()
    # P47-TELLING: every genuinely new notification also enters the
    # proactive telling queue (importance + quiet hours + ack live
    # there), in the same transaction. Best-effort: a telling failure
    # is logged, never a broken notification. Backfills
    # (deliver=False, reconciliation of old runs) do not queue: a run
    # that finished long ago must not nag now; collect_sources
    # backfills only the last 7 days of unread notifications.
    if deliver:
        try:
            from .telling import tell_from_notification

            await tell_from_notification(
                db, user_id=user_id, dedup_key=dedup_key, kind=kind,
                title=title, body=body)
        except Exception:  # noqa: BLE001 — telling never breaks recording
            logger.warning("telling hook failed for %s", dedup_key, exc_info=True)
    if deliver:
        # P3-66 Gotify hook — best-effort, never raises, in the
        # caller's session/transaction (a second session would block
        # on SQLite's single-writer lock while this transaction is
        # open). The attempt row commits atomically with the
        # notification; the POST happens while the transaction is
        # open, bounded at 10 s.
        try:
            # P40-PERF: call-time import — the channel stack
            # (notify_channels + gotify, ~50 KB) used to compile at
            # every startup via the eager notifications route,
            # although dispatch only runs when a notification is
            # actually recorded with delivery on.
            from .notify_channels import dispatch_notification

            await dispatch_notification(
                db, user_id=user_id, kind=kind, title=title, body=body,
                source_type=source_type, source_id=source_id,
                event_type=event_type)
        except Exception:  # noqa: BLE001 — delivery never breaks recording
            logger.warning("notification dispatch hook failed for %s",
                           dedup_key, exc_info=True)
    return note, True


async def record_notification(  # noqa: PLR0913 — same identity as the core above
    db: Any, *, user_id: str, dedup_key: str, kind: str, title: str,
    body: str = "", source_type: str, source_id: str, run_id: str | None = None,
    deliver: bool = True, event_type: str | None = None,
) -> Notification | None:
    """``record_notification_with_created`` without the created flag."""
    note, _created = await record_notification_with_created(
        db, user_id=user_id, dedup_key=dedup_key, kind=kind, title=title,
        body=body, source_type=source_type, source_id=source_id,
        run_id=run_id, deliver=deliver, event_type=event_type)
    return note


async def record_workflow_run_notification(
    db: Any, run: Any, workflow_name: str, *, deliver: bool = True,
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
        body = "The workflow run finished."
    elif run.status == "succeeded_with_errors":
        title = f"Workflow {workflow_name} finished with errors"
        body = ("The workflow run finished, but "
                "some steps failed. " + _plain_detail(
                    run.error,
                    "Open the run to see which step needs "
                    "attention."))
    elif kind == "workflow_failed":
        title = f"Workflow {workflow_name} failed"
        body = ("The workflow run failed. "
                + _plain_detail(
                    run.error,
                    "Open the run to see what happened, "
                    "then try again."))
    else:
        title = f"Workflow {workflow_name} needs attention"
        # RK-D: one plain sentence each — the error detail and the
        # "open the run" instruction used to both appear, twice.
        detail = _plain_detail(run.error, "") if run.error else ""
        body = (f"The workflow run is "
                f"{_STATUS_WORDS.get(run.status, 'waiting')}. "
                + (f"{detail} " if detail else "")
                + "Open the run to continue it or see "
                  "what happened.")
    return await record_notification(
        db, user_id=run.user_id,
        dedup_key=dedup_key_for_workflow_run(run.workflow_id, run.id),
        kind=kind, title=title, body=body,
        source_type="workflow", source_id=run.workflow_id, run_id=run.id,
        deliver=deliver,
    )


async def record_automation_notification(  # noqa: PLR0913 — db + automation + run identity + outcome + deliver is the call's full identity (P3-66 added deliver; was 5 args)
    db: Any, auto: Any, *, run_id: str, ok: bool, detail: str = "",
    deliver: bool = True, event_type: str | None = None,
) -> Notification | None:
    """Record the notification for one automation execution.

    Call before the commit that persists ``last_run`` / ``next_run``
    so the notification and the run state commit atomically.
    """
    kind = "automation_completed" if ok else "automation_failed"
    title = (f"Automation {auto.name} finished" if ok
             else f"Automation {auto.name} failed")
    plain = _plain_detail(detail, "") if detail else ""
    # RK-D: a manual Run-now is not scheduled — never claim it was.
    body = (f"The automation '{auto.name}' completed."
            + (f" {plain}" if plain else "")) if ok else (
        f"The automation '{auto.name}' failed. "
        + _plain_detail(
            detail,
            "Open the automation to see what happened, "
            "then try again."))
    return await record_notification(
        db, user_id=auto.user_id,
        dedup_key=dedup_key_for_automation_run(auto.id, run_id),
        kind=kind, title=title, body=body,
        source_type="automation", source_id=auto.id, run_id=run_id,
        deliver=deliver, event_type=event_type,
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
    # FIX7-SPEED: narrow columns, no node_results_json.
    # FIX29-B: the anti-join itself now runs in SQL. The old shape
    # hauled every terminal run (error text included) plus every
    # dedup key into Python to find the few missing — a no-op
    # reconcile over 3,000 runs cost ~109 ms here and grew with
    # history. NOT EXISTS on the unique dedup_key index returns
    # only missing runs (error capped at the 500 chars the body
    # uses); one count query keeps ``skipped`` exact.
    terminal = (
        WorkflowRun.user_id == user_id,
        WorkflowRun.status.in_(
            ("succeeded", "succeeded_with_errors", "failed",
             "cancelled", "interrupted",
             "paused", "awaiting_input")),
    )
    total_runs = await db.scalar(
        select(func.count()).select_from(WorkflowRun).where(*terminal))
    missing = (await db.execute(
        select(WorkflowRun.id, WorkflowRun.workflow_id,
               WorkflowRun.user_id, WorkflowRun.status,
               func.substr(WorkflowRun.error, 1, 500).label("error"))
        .where(*terminal, ~exists(select(1).where(
            Notification.dedup_key == (
                literal("workflow:") + WorkflowRun.workflow_id
                + literal(":") + WorkflowRun.id))))
    )).all()
    skipped += (total_runs or 0) - len(missing)
    workflow_names: dict[str, str] = {}
    if missing:
        from .models import Workflow

        workflow_ids = sorted({r.workflow_id for r in missing})
        for start in range(0, len(workflow_ids), 500):
            workflow_names.update((await db.execute(
                select(Workflow.id, Workflow.name).where(
                    Workflow.id.in_(workflow_ids[start:start + 500]))
            )).all())
    for run in missing:
        name = workflow_names.get(run.workflow_id) or "a workflow"
        note = await record_workflow_run_notification(db, run, name, deliver=False)
        if note is not None:
            # Mark the backfill honestly: the body gains the note, the
            # kind stays the run's own kind (a failed run backfills as
            # failed, not as attention).
            note.body = (note.body + " This note was added "
                         "later, because the run finished "
                         "before notifications were kept, or "
                         "its first notification was lost.")
            backfilled += 1
        else:  # pragma: no cover — record_* returns None only on error
            skipped += 1
    # FIX29-B: same anti-join for automations — only autos with a
    # last run, no notification and no recorded run come back;
    # the count keeps ``skipped`` exact (was: every automation +
    # two distinct-id scans hauled into Python).
    from .models import AutomationRun

    total_autos = await db.scalar(
        select(func.count()).select_from(Automation).where(
            Automation.user_id == user_id))
    due_autos = (await db.execute(
        select(Automation.id, Automation.name, Automation.last_run)
        .where(
            Automation.user_id == user_id,
            Automation.last_run.is_not(None),
            ~exists(select(1).where(
                Notification.source_type == "automation",
                Notification.source_id == Automation.id)),
            # P7-10: an automation whose runs are all recorded in
            # the run history (e.g. unchanged checks, which
            # deliberately notify nobody) is not missing one.
            ~exists(select(1).where(
                AutomationRun.automation_id == Automation.id)),
        )
    )).all()
    skipped += (total_autos or 0) - len(due_autos)
    for auto in due_autos:
        await record_notification(
            db, user_id=user_id,
            dedup_key=dedup_key_for_automation_backfill(auto.id, auto.last_run),
            kind="automation_attention",
            title=f"Automation {auto.name} needs attention",
            body=(f"Automation '{auto.name}' ran on "
                  f"{auto.last_run:%d %b %Y at %H:%M}, but "
                  "no notification was kept for that run. "
                  "Open the automation to check its last "
                  "run."),
            source_type="automation", source_id=auto.id, deliver=False,
        )
        backfilled += 1
    await db.commit()
    return {"backfilled": backfilled, "skipped": skipped}
