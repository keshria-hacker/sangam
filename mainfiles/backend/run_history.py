"""
run_history.py — record agent-loop runs to the durable run history.

OPT-5 (D-OPT5-2, F-OPT3): ``POST /runs`` is a manual "record a completed
run" ledger, and only research jobs auto-recorded — agent and code-agent
runs never appeared in Activity even though the Agents hub Runs tab claims
"All runs ... live in one place: Activity". The three agent-loop SSE
endpoints call ``begin_run`` when the stream starts and ``close_run``
when it ends (``finish_run`` is the low-level closer ``close_run``
shields), so a run that fails mid-way is visible (row exists from
the start, terminal status at the end) and a run killed by a client
disconnect is recorded as ``cancelled``.

Recording never breaks the stream: both helpers swallow their own
failures (log line, ``begin_run`` returns None) and use their own
``AsyncSessionLocal()`` session — the route's request-scoped ``db`` is
busy inside ``run_agent``. A process crash mid-run used to leave a
stale ``running`` row; P3-3 reconciles those on startup to
``interrupted`` (``reconcile_interrupted_agent_runs``, mirroring
D-WF-5) and checkpoints steps mid-run (``checkpoint_run``), so the
last checkpoint survives a reload. The checkpoint covers RUN state
only — never the unsent composer prompt (D-P33-1).
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from anyio import CancelScope

from .contracts import RunState, run_store
from .database import AsyncSessionLocal
from .jsonutil import dumps_bounded_list
from .models import AgentRun

logger = logging.getLogger("sangam.run_history")

# Same caps as the manual POST /runs handler (runs_routes.record_run).
_STEPS_JSON_CAP = 50000
_STEP_CONTENT_CAP = 2000
_ERROR_CAP = 2000

# Step kinds worth keeping in the durable record. The routes' own
# "usage" / "end" markers are not loop steps (tokens/cost come from
# the CostMeter snapshot instead). "stage" is the P3-4 lifecycle step:
# its stage id / status travel with the step so the Runs UI can render
# the lifecycle from the stored steps alone. "denied" / "cancelled"
# are the P3-11 gate outcomes: a run stopped at an approval gate
# (denied by the reviewer) or cancelled while waiting at one.
_RECORDED_STEP_KINDS = frozenset({
    "thought", "tool_call", "tool_result", "answer", "done", "error",
    "approval_needed", "recipient", "stage", "denied", "cancelled",
    # Phase 3 P3-37: the fresh-context review verdict step — the
    # run's recorded review, read back by GET /runs/{id}.
    "review",
    # Phase 3 P3-56: the reuse-ladder rung step — the run's recorded
    # rung, read back by GET /runs/{id}.
    "reuse_ladder",
    # Phase 3 P3-43: the independent post-run verification verdict
    # step — the run's recorded verification, read back by
    # GET /runs/{id}.
    "verification",
    # Phase 3 P3-60: the behaviour-contract close-out step — the
    # run's recorded assumptions / success criteria / changed-lines
    # traceability, read back by GET /runs/{id}.
    "behaviour_contract",
    # Phase 3 P3-68: the typed-decision step — the run's recorded
    # decision (probabilities, threshold, outcome), read back by
    # GET /runs/{id}. Every routing is recorded, never silent.
    "decision",
    # Phase 4 P4-E1: the file-restore step — the run's recorded
    # restore outcome, read back by GET /runs/{id} (the restore
    # endpoint appends it after the run finished).
    "restore",
    # Phase 4 P4-E3: the test-gate step — the run's recorded test
    # evidence (declared command, source, exit code, verdict),
    # read back by GET /runs/{id}. A run is "done" only with this
    # step (or an honest "untested" one) before its "done" step.
    "test_gate",
    # Phase 17 P17-PLAN: the annotatable plan step (parsed steps +
    # task in tool_args) and the user's decision on it. The decide
    # endpoint reads the plan back from this record (owner-scoped,
    # exactly-once), so both kinds must survive recording.
    "plan", "plan_decision",
})

_RUNNING = "running"
_DONE = "done"
_ERROR = "error"
_CANCELLED = "cancelled"
_DENIED = "denied"

_LIVE_STATE = {
    _DONE: RunState.SUCCEEDED,
    _ERROR: RunState.FAILED,
    _CANCELLED: RunState.CANCELLED,
    # P3-11: a run denied at an approval gate is a user-stopped run
    # on the live plane (CANCELLED); the durable row keeps "denied".
    _DENIED: RunState.CANCELLED,
}


def step_to_dict(step: Any) -> dict:
    """Build the SSE + recording dict for one loop step.

    Shared by the three agent-loop stream sites so stage steps and
    tool arguments travel identically to the client and the recorder.
    """
    data: dict[str, Any] = {"kind": step.kind, "content": step.content}
    if getattr(step, "tool_name", ""):
        data["tool"] = step.tool_name
    if getattr(step, "tool_args", None):
        data["tool_args"] = step.tool_args
    if getattr(step, "approval_id", ""):
        data["approval_id"] = step.approval_id
    if getattr(step, "stage", ""):
        data["stage"] = step.stage
    if getattr(step, "stage_status", ""):
        data["stage_status"] = step.stage_status
    return data


def append_step(steps: list[dict], data: dict) -> None:
    """Append one streamed step to the in-memory record.

    Content is truncated per step; the list itself is capped by the
    JSON serialisation in ``finish_run``. Non-step markers ("usage",
    "end") are ignored so the detail view shows the loop, not the
    transport.
    """
    if not isinstance(data, dict) or data.get("kind") not in _RECORDED_STEP_KINDS:
        return
    entry: dict[str, Any] = {
        "kind": data.get("kind"),
        "content": str(data.get("content") or "")[:_STEP_CONTENT_CAP],
        # P3-11: the recorded timestamp. Replay scrubs over these;
        # steps recorded before this batch have no "ts" and replay
        # falls back to index order for them (never invented times).
        "ts": datetime.now(UTC).isoformat(),
    }
    if data.get("tool"):
        entry["tool"] = data["tool"]
    if data.get("tool_args"):
        entry["tool_args"] = data["tool_args"]
    if data.get("approval_id"):
        entry["approval_id"] = data["approval_id"]
    if data.get("stage"):
        entry["stage"] = data["stage"]
    if data.get("stage_status"):
        entry["stage_status"] = data["stage_status"]
    steps.append(entry)


async def checkpoint_run(run_id: str | None, user_id: str,
                       steps: list[dict], tokens: int = 0,
                       cost_usd: float = 0.0) -> None:
    """Persist a run's in-flight progress (P3-3 resumable runs).

    Writes the steps seen so far plus the latest token/cost totals
    onto the durable row, so a reload or a process crash loses at
    most the steps since the last checkpoint instead of the whole
    run. Best-effort and silent: recording never breaks the stream.
    Boundary (D-P33-1): this persists RUN state only — never the
    unsent composer prompt, which the pinned no-save contract still
    leaves undecided.
    """
    if run_id is None:
        return
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(AgentRun, run_id)
            if row is not None and row.user_id == user_id \
                    and row.status == _RUNNING:
                row.steps_json = dumps_bounded_list(steps or [], _STEPS_JSON_CAP)
                row.tokens = max(0, int(tokens or 0))
                row.cost_usd = max(0.0, float(cost_usd or 0.0))
                await db.commit()
    except Exception:  # noqa: BLE001 — checkpointing never breaks the run
        logger.warning("Could not checkpoint run %s", run_id, exc_info=True)


async def reconcile_interrupted_agent_runs() -> int:
    """Startup reconciliation (P3-3, mirroring D-WF-5 for workflows):
    runs left ``running`` when the process died can never still be
    executing, so mark them ``interrupted`` with a recoverable error
    instead of letting a stale ``running`` row lie forever. The
    checkpointed steps stay on the row, so the Runs UI can offer
    review / resume / cancel. Returns the count reconciled.
    Best-effort: never raises.
    """
    try:
        from sqlalchemy import select

        async with AsyncSessionLocal() as db:
            rows = (await db.execute(
                select(AgentRun).where(AgentRun.status == _RUNNING)
            )).scalars().all()
            for run in rows:
                run.status = "interrupted"
                run.error = ("Run was interrupted by an application restart; "
                             "review its checkpointed steps or resume it to "
                             "run the task again.")
            await db.commit()
            return len(rows)
    except Exception:
        return 0


async def begin_run(*, user_id: str, kind: str, title: str,
                    model: str | None = None,
                    agent_id: str | None = None) -> str | None:
    """Create the durable row (status ``running``) + live-plane record.

    Returns the run id, or None when recording itself failed — the
    caller streams on regardless.
    """
    run_id = f"run-{uuid.uuid4().hex[:12]}"
    try:
        async with AsyncSessionLocal() as db:
            db.add(AgentRun(
                id=run_id, user_id=user_id, kind=kind,
                title=(title or "")[:200], model=model, status=_RUNNING,
                agent_id=agent_id,
                tokens=0, cost_usd=0.0, steps_json="[]",
                created_at=datetime.now(UTC),
            ))
            await db.commit()
    except Exception:  # noqa: BLE001 — recording never breaks the run
        logger.warning("Could not record run %s start", run_id, exc_info=True)
        return None
    # Mirror onto the live run plane so the durable history and the
    # live view agree on id/kind/state (same pattern as record_run).
    try:
        record = run_store.create(kind=kind, owner_id=user_id,
                                  title=(title or "")[:200], run_id=run_id)
        record.transition(RunState.RUNNING, progress=0.0)
    except Exception:  # noqa: BLE001 — live mirror never breaks recording
        logger.warning("Could not mirror run %s to live plane", run_id, exc_info=True)
    return run_id


@dataclass(frozen=True)
class RunOutcome:
    """The terminal record for a run started by ``begin_run``.

    One object (instead of a long keyword list) so the close call
    stays a single statement at the three stream call sites.
    ``status`` is ``done`` | ``error`` | ``cancelled``.
    """
    status: str
    error: str | None = None
    steps: list[dict] = field(default_factory=list)
    tokens: int = 0
    cost_usd: float = 0.0


async def finish_run(*, run_id: str, user_id: str,
                     outcome: RunOutcome) -> None:
    """Close a run started by ``begin_run`` with its terminal status.

    The durable row and the live-plane record are updated together;
    either side failing is logged, never raised. Unknown ``run_id``
    (a row deleted or a ``begin_run`` that failed) is a no-op.
    """
    status = outcome.status
    if status not in _LIVE_STATE:
        raise ValueError(f"Unknown terminal run status: {status!r}")
    error = outcome.error
    steps = outcome.steps
    tokens = outcome.tokens
    cost_usd = outcome.cost_usd
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(AgentRun, run_id)
            if row is not None and row.user_id == user_id:
                row.status = status
                row.error = (error or "")[:_ERROR_CAP] or None
                row.tokens = max(0, int(tokens or 0))
                row.cost_usd = max(0.0, float(cost_usd or 0.0))
                row.steps_json = dumps_bounded_list(steps or [], _STEPS_JSON_CAP)
                await db.commit()
    except Exception:  # noqa: BLE001 — recording never breaks the run
        logger.warning("Could not record run %s finish (%s)", run_id, status, exc_info=True)
    try:
        record = run_store.get(run_id)
        if record is not None and not record.state.is_terminal:
            record.tokens = max(0, int(tokens or 0))
            record.cost_usd = max(0.0, float(cost_usd or 0.0))
            if record.state == RunState.PENDING:
                # begin_run's mirror never reached RUNNING; walk the
                # legal path instead of attempting PENDING -> terminal.
                run_store.transition(run_id, RunState.RUNNING)
            run_store.transition(run_id, _LIVE_STATE[status],
                                 error=(error or "")[:_ERROR_CAP] or None)
    except Exception:  # noqa: BLE001 — live mirror never breaks recording
        logger.warning("Could not mirror run %s finish to live plane", run_id, exc_info=True)
    # Phase 3 P3-64 (THE run-memory seam — the one call line this batch
    # adds to finish_run): record the completed run (approach +
    # summaries + reflector note, once; reuse close-out for any
    # terminal outcome). Best-effort and shielded by the callee:
    # recording never breaks the finish.
    try:
        from backend.run_memory import record_completed_run  # noqa: PLC0415 — lazy: same trap as the models above

        await record_completed_run(run_id=run_id, user_id=user_id,
                                   steps=steps, outcome_status=status)
    except Exception:  # noqa: BLE001 — run-memory never breaks the finish
        logger.warning("Could not record run-memory for run %s", run_id, exc_info=True)


async def close_run(run_id: str | None, user_id: str,
                    outcome: RunOutcome, usage: dict | None = None) -> None:
    """Shielded terminal recording for a run started by ``begin_run``.

    The single statement the three stream ``finally`` blocks call:
    builds the outcome's tokens/cost from the route's CostMeter
    snapshot, no-ops when ``begin_run`` failed (``run_id`` None), and
    shields the finish commit so a client disconnect mid-cleanup
    cannot lose the terminal record. Never raises.
    """
    if run_id is None:
        return
    outcome = RunOutcome(
        status=outcome.status, error=outcome.error, steps=outcome.steps,
        tokens=int((usage or {}).get("total_tokens") or 0),
        cost_usd=float((usage or {}).get("cost_usd") or 0.0))
    with CancelScope(shield=True):
        await finish_run(run_id=run_id, user_id=user_id, outcome=outcome)
