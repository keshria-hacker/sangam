"""durable_worker.py — Phase 3 P3-59 (pi-durable): execute durable tasks.

P3-21 built the durable task queue + document runtime and explicitly
left the executor: "the queue is the durable store + API; execution
wiring is a future batch". This module is that wiring, for the one
kind that has an executor: ``agent`` tasks run through the agent
loop (``code_agent.run_agent``), their steps drained into a fresh
durable AgentRun record, and the task completed with the run linked
(or failed with retry/backoff).

An interrupted agent task resumes from its conversation checkpoint:
the worker records the in-progress ``run_id`` on the task row when
the run starts, and on re-execution loads the checkpoint for that
run and passes it to ``run_agent`` as ``initial_messages`` — the
resumed run continues the recorded conversation instead of
re-running from scratch. Honest boundary: the tool-call journal is
keyed per run, so a call interrupted mid-execution in a previous
attempt is re-issued by the model in the resumed run (the loop's
error-storm / loop-trip breakers still bound it); cross-run
exactly-once journaling is a future batch.

``document`` / ``general`` tasks have no executor — the worker
leaves them queued and reports ``unsupported_kind`` (a document
task's progress is checkpointable, but its execution engine does
not exist yet). Claiming stays worker-internal: there is no HTTP
claim endpoint (P3-21's reason stands) and no run-due endpoint (a
long-running agent loop inside a request handler needs the
scheduler design first) — the worker is library-only, driven by
the probe and by future scheduler wiring.
"""
from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger("sangam.durable_worker")

_WORKER_KIND = "agent"


def _agent_task_params(payload: Any,
                       model_id: str | None) -> tuple[str, str,
                                                      list[str] | None,
                                                      int]:
    """Parse an agent-task payload.

    Returns ``(task_text, model-or-"", tool_names, max_iterations)``.
    Raises ValueError when the payload has no task text — a malformed
    task, which the caller fails (it consumes a retry attempt).
    """
    if not isinstance(payload, dict):
        payload = {}
    task_text = str(payload.get("task") or "").strip()
    if not task_text:
        raise ValueError("Durable task payload has no 'task' text.")
    model = str(payload.get("model") or "") or (model_id or "")
    tool_names = payload.get("tool_names")
    if not isinstance(tool_names, list) or not tool_names:
        tool_names = None
    else:
        tool_names = [str(t) for t in tool_names]
    try:
        max_iterations = max(1, min(int(payload.get("max_iterations") or 8),
                                    15))
    except (TypeError, ValueError):
        max_iterations = 8
    return task_text, model, tool_names, max_iterations


async def _run_agent_task(db: Any, *, user_id: str, task_text: str,  # noqa: PLR0913 — the run's inputs are its eight named parameters (db + user + task + model + tools + iterations + resume + task row); a params object would hide them
                          model: str, tool_names: list[str] | None,
                          max_iterations: int,
                          initial_messages: list[dict] | None,
                          task_row: Any = None) -> tuple[
                              str | None, str, str | None, list[dict]]:
    """Run one agent task through the loop and record the run.

    Returns ``(run_id, status, error, steps)`` — ``status`` is
    ``"done"`` or ``"error"``. The run is recorded on a fresh
    AgentRun row (``begin_run`` / ``finish_run``); the conversation
    is checkpointed per turn (``persist_conversation``) so an
    interrupted run can resume. A loop raise is a failed run, never
    a worker crash. When ``task_row`` is given, the run id is linked
    onto it RIGHT AFTER ``begin_run`` — before the loop starts — so
    a crash mid-run still leaves the link for resume (reconcile
    re-queues the task; the next execution finds this run_id).
    """
    # Lazy imports: the loop + run history are heavy, and the worker
    # must stay importable without them (same pattern as the loop).
    from .code_agent import run_agent  # noqa: PLC0415
    from .run_history import (  # noqa: PLC0415
        RunOutcome,
        append_step,
        begin_run,
        finish_run,
        step_to_dict,
    )

    run_id = await begin_run(user_id=user_id, kind="agent",
                             title=task_text[:200], model=model)
    if run_id and task_row is not None:
        try:
            task_row.run_id = run_id
            await db.commit()
        except Exception:  # noqa: BLE001 — the link is bookkeeping, never fatal
            logger.warning("durable worker: could not link run %s to task",
                           run_id, exc_info=True)
    steps: list[dict] = []
    status = "done"
    error: str | None = None
    usage: dict = {}
    try:
        # RAA-F+G judge F1: durable work is unattended; never
        # inherit an owner-session tool context.
        from .auth import unattended_tool_context

        with unattended_tool_context():
            async for step in run_agent(
                    task_text, model, db, user_id=user_id,
                    tool_names=tool_names, max_iterations=max_iterations,
                    run_id=run_id, persist_conversation=True,
                    initial_messages=initial_messages,
                    on_usage_detail=usage.update):
                data = step_to_dict(step)
                append_step(steps, data)
                if step.kind == "error":
                    status = "error"
                    error = step.content
    except Exception as exc:  # noqa: BLE001 — a loop raise is a failed run, not a worker crash
        status = "error"
        error = str(exc)
    if run_id:
        await finish_run(
            run_id=run_id, user_id=user_id,
            outcome=RunOutcome(
                status=status, error=error, steps=steps,
                tokens=int(usage.get("total_tokens") or 0),
                cost_usd=float(usage.get("cost_usd") or 0.0)))
    return run_id, status, error, steps


async def execute_task(db: Any, *, task_id: str, user_id: str,  # noqa: PLR0912, PLR0911 — one early-return per claim/validate failure (not_found / unsupported_kind / not_claimable / empty_task / no_model); splitting would scatter the fail_task mapping
                       worker_id: str,
                       model_id: str | None = None) -> dict:
    """Execute one durable task (claim → run → complete/fail).

    ``agent`` tasks only. Payload: ``{"task": <text>, "model": ?,
    "tool_names": ?, "max_iterations": ?}`` — ``task`` is required;
    a task without it is failed (it consumes a retry attempt — a
    malformed task is a task failure, not a worker failure). The
    run's steps are recorded on a fresh AgentRun row and the task
    is completed with that run linked; a failed run fails the task
    with retry/backoff via ``fail_task``. A task already claimed by
    this worker (the ``execute_due_task`` path) proceeds without
    re-claiming. Returns a small result dict (``ok`` + ``reason`` /
    ``run_id`` / ``status``); never raises for a task-level problem.
    """
    # Lazy imports: the task store is light; the loop is heavy and
    # is imported by _run_agent_task instead.
    from .durable_conversations import load_conversation_checkpoint  # noqa: PLC0415
    from .durable_tasks import (  # noqa: PLC0415
        claim_specific_task,
        complete_task,
        fail_task,
        get_task,
    )

    row = await get_task(db, task_id=task_id, user_id=user_id)
    if row is None:
        return {"ok": False, "reason": "not_found", "task_id": task_id}
    if row.kind != _WORKER_KIND:
        return {"ok": False, "reason": "unsupported_kind",
                "kind": row.kind, "task_id": task_id}
    if row.status == "queued":
        claimed = await claim_specific_task(
            db, task_id=task_id, user_id=user_id, worker_id=worker_id)
        if claimed is None:
            return {"ok": False, "reason": "not_claimable",
                    "task_id": task_id}
        row = claimed
    elif not (row.status == "claimed" and row.claimed_by == worker_id):
        return {"ok": False, "reason": "not_claimable",
                "status": row.status, "task_id": task_id}

    try:
        payload = json.loads(row.payload_json or "{}")
    except (ValueError, TypeError, RecursionError):
        payload = {}
    try:
        task_text, model, tool_names, max_iterations = _agent_task_params(
            payload, model_id)
    except ValueError as exc:
        new_status = await fail_task(
            db, task_id=task_id, user_id=user_id, error=str(exc),
            worker_id=worker_id)
        return {"ok": False, "reason": "empty_task", "task_id": task_id,
                "task_status": new_status}
    if not model:
        try:
            from .llm import default_model_id  # noqa: PLC0415

            model = await default_model_id(db, user_id=user_id) or ""
        except Exception:  # noqa: BLE001 — no model is a task failure, not a crash
            model = ""
    if not model:
        new_status = await fail_task(
            db, task_id=task_id, user_id=user_id,
            error="No model available for durable task execution.",
            worker_id=worker_id)
        return {"ok": False, "reason": "no_model", "task_id": task_id,
                "task_status": new_status}

    # Resume: a previous attempt left a conversation checkpoint
    # under the run it started — continue it instead of re-running
    # from scratch. A first attempt has no run_id and starts fresh.
    initial_messages = None
    if row.run_id:
        try:
            initial_messages = await load_conversation_checkpoint(
                db, run_id=row.run_id, user_id=user_id)
        except Exception:  # noqa: BLE001 — a checkpoint failure degrades to a fresh run
            logger.warning("durable worker: checkpoint load failed for %s",
                           row.run_id, exc_info=True)
            initial_messages = None
        if not initial_messages:
            initial_messages = None

    run_id, status, error, _steps = await _run_agent_task(
        db, user_id=user_id, task_text=task_text, model=model,
        tool_names=tool_names, max_iterations=max_iterations,
        initial_messages=initial_messages, task_row=row)
    if status == "done":
        done = await complete_task(db, task_id=task_id, user_id=user_id,
                                   run_id=run_id, worker_id=worker_id)
        return {"ok": bool(done), "run_id": run_id, "status": "done",
                "task_id": task_id}
    new_status = await fail_task(
        db, task_id=task_id, user_id=user_id,
        error=error or "Agent run failed.", worker_id=worker_id)
    return {"ok": False, "reason": "run_error", "run_id": run_id,
            "task_id": task_id, "task_status": new_status,
            "error": error}


async def execute_due_task(db: Any, *, user_id: str, worker_id: str,
                           model_id: str | None = None) -> dict:
    """Claim the oldest due task and execute it (``execute_task``).

    Returns ``{"ok": False, "reason": "no_due_task"}`` when nothing
    is claimable. The claim commits before execution, so a crash
    after the claim still leaves the row ``claimed`` — the
    reconciler, not a second claim, is what returns it.
    """
    from .durable_tasks import claim_task  # noqa: PLC0415 — lazy: same reason as above

    claimed = await claim_task(db, user_id=user_id, worker_id=worker_id)
    if claimed is None:
        return {"ok": False, "reason": "no_due_task"}
    return await execute_task(db, task_id=claimed.id, user_id=user_id,
                              worker_id=worker_id, model_id=model_id)
