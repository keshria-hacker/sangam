"""durable_tasks.py — P3-21: durable task queue + document runtime (pi-durable).

Idea-level adaptation (no code copied, no names/branding in Sangam):
earendil-works/pi's ``pi-durable`` — a durable conversation / task /
document runtime, so work survives a process restart instead of
living only in memory.

What P3-3 already persisted (NOT duplicated here): ``AgentRun``
steps/checkpoints + startup reconcile, ``RunResumeLink``,
``ToolCallJournal`` (exactly-once), ``RunBudget``, ``RunTrigger``,
the durable ``AgentApproval`` inbox. What Sangam lacked — verified
in the tree at this batch's base: a durable task queue (the
``TaskGraph`` / ``FlowTask`` in ``agent_runtime/orchestration.py``
are in-memory; a restart loses the queue) and durable document
runtime state (``ArtifactVersion`` records finished versions only;
an in-progress document has no checkpoint that survives a restart).

One table covers both gaps: a ``document`` task IS a durable task
whose payload carries ``document_state`` (sections completed so far,
target artifact/document id) — ``save_document_progress`` /
``load_document_progress`` checkpoint it. A ``document`` task that
is claimed, interrupted by a restart, and reconciled back to
``queued`` keeps its sections; the worker resumes from the last
checkpoint instead of from scratch.

Table defined here (not in models.py — the hooks.AgentApproval /
run_guardrails precedent) registers on the shared Base metadata, so
init_db's ``Base.metadata.create_all`` creates it once this module is
imported (the durable-tasks routes import it).

Explicitly NOT built here: a background worker that executes queued
tasks (the queue is the durable store + API; execution wiring is a
future batch); durable conversation transcripts (D-P33-1 still
stands — resume re-runs from the start with the old steps as
context); an HTTP claim endpoint (claiming is a worker-internal
operation — exposing it would let any caller grab tasks).
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Text, desc, or_, select, update
from sqlalchemy.orm import Mapped, mapped_column

from .database import AsyncSessionLocal, Base
from .jsonutil import dumps_bounded_value

logger = logging.getLogger("sangam.durable_tasks")

# ------------------------------------------------------------------ model
TASK_KINDS = ("agent", "document", "general")
TASK_STATUSES = ("queued", "claimed", "done", "failed", "cancelled")

# Retry backoff: 60s x 2^attempts, capped at one hour. A task that
# fails with attempts left is re-queued at next_retry_at, never
# retried immediately — a crash loop must not spin hot.
_RETRY_BASE_S = 60
_RETRY_CAP_S = 3600

# Checkpoint caps: the document state is a progress record, not a
# transcript — sections are capped so one row cannot grow without
# bound.
_DOCUMENT_SECTIONS_CAP = 200
_PAYLOAD_JSON_CAP = 50000


class DurableTask(Base):
    """One durable queued task (pi-durable task runtime).

    ``payload_json`` is the task input (JSON object); for a
    ``document`` task it also carries ``document_state`` (see
    :func:`save_document_progress`). ``run_id`` links the
    ``AgentRun`` that executed the task, when one did. ``claimed_by``
    is the worker id that holds the claim; a claim is a lease, not
    ownership — ``reconcile_stale_tasks`` returns claims whose
    worker died back to ``queued``. ``next_retry_at`` is null except
    for a failed task awaiting its retry.
    """

    __tablename__ = "durable_tasks"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    kind: Mapped[str] = mapped_column(Text, default="general")
    title: Mapped[str] = mapped_column(Text, default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(Text, default="queued", index=True)
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=3)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    claimed_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


def task_out(row: DurableTask) -> dict:
    """Public dict for one task row (payload included — it is the
    caller's own task input, never another account's)."""
    try:
        payload = json.loads(row.payload_json or "{}")
    except (ValueError, TypeError, RecursionError):
        payload = {}
    return {
        "id": row.id,
        "kind": row.kind,
        "title": row.title,
        "payload": payload if isinstance(payload, dict) else {},
        "status": row.status,
        "run_id": row.run_id,
        "attempts": row.attempts,
        "max_attempts": row.max_attempts,
        "last_error": row.last_error,
        "claimed_by": row.claimed_by,
        "claimed_at": row.claimed_at.isoformat() if row.claimed_at else None,
        "next_retry_at": (row.next_retry_at.isoformat()
                          if row.next_retry_at else None),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _new_id() -> str:
    return f"task-{uuid.uuid4().hex[:12]}"


def _retry_delay_s(attempts: int) -> int:
    return min(_RETRY_BASE_S * (2 ** max(0, attempts)), _RETRY_CAP_S)


# -------------------------------------------------------------- lifecycle
async def enqueue_task(db: Any, *, user_id: str, kind: str,  # noqa: PLR0913 — keyword-only service signature, mirrors run_guardrails
                       title: str, payload: dict | None = None,
                       max_attempts: int = 3) -> DurableTask:
    """Enqueue a durable task. ``kind`` must be agent | document |
    general; ``max_attempts`` is at least 1. Returns the row."""
    if kind not in TASK_KINDS:
        raise ValueError(f"unknown task kind: {kind!r}")
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    # P33-STRESS: an oversized payload used to be sliced into
    # invalid JSON and silently run as {} — refuse it honestly
    # instead of queueing a task whose input is already lost.
    payload_json = json.dumps(payload or {}, default=str)
    if len(payload_json) > _PAYLOAD_JSON_CAP:
        raise ValueError(
            f"task payload is too large ({len(payload_json)} chars, "
            f"limit {_PAYLOAD_JSON_CAP})")
    row = DurableTask(
        id=_new_id(), user_id=user_id, kind=kind,
        title=(title or "")[:200],
        payload_json=payload_json,
        status="queued", max_attempts=int(max_attempts))
    db.add(row)
    await db.commit()
    return row


async def get_task(db: Any, *, task_id: str, user_id: str) -> DurableTask | None:
    """One task row, owner-scoped (another account's id is a miss)."""
    row = await db.get(DurableTask, task_id)
    if row is None or row.user_id != user_id:
        return None
    return row


async def list_tasks(db: Any, *, user_id: str,
                     status: str | None = None,
                     kind: str | None = None,
                     limit: int = 100) -> list[DurableTask]:
    """The caller's tasks, newest first, optionally filtered."""
    stmt = select(DurableTask).where(DurableTask.user_id == user_id)
    if status is not None:
        if status not in TASK_STATUSES:
            raise ValueError(f"unknown task status: {status!r}")
        stmt = stmt.where(DurableTask.status == status)
    if kind is not None:
        if kind not in TASK_KINDS:
            raise ValueError(f"unknown task kind: {kind!r}")
        stmt = stmt.where(DurableTask.kind == kind)
    stmt = stmt.order_by(desc(DurableTask.created_at)).limit(max(1, min(limit, 200)))
    return list((await db.execute(stmt)).scalars().all())


async def _conditional_transition(db: Any, row: DurableTask, *,
                                  where: list, values: dict) -> bool:
    """P37-STRESS: one conditional UPDATE from the state that was read.

    Every lifecycle transition used to be check-then-write on the ORM
    object, so concurrent actors clobbered each other: a cancel that
    read ``claimed`` could overwrite a worker's ``done`` (and the
    worker's complete could overwrite the user's ``cancelled``), two
    workers could both claim one queued task and duplicate the spend,
    and a double fail could count one failure twice. The UPDATE now
    re-checks the read state in its WHERE clause inside the same
    transaction that commits it — exactly one racer matches a row,
    the loser gets False/None and answers for the state that won.
    The local row object is mirrored only on a win, so callers in
    this session never see a state the database does not hold.
    """
    values = {**values, "updated_at": datetime.now(UTC)}
    result = await db.execute(
        update(DurableTask)
        .where(DurableTask.id == row.id,
               DurableTask.user_id == row.user_id, *where)
        .values(**values)
        .execution_options(synchronize_session=False))
    if result.rowcount != 1:
        # Commit (not rollback): nothing was written, and rollback
        # would expire the caller's row object into an async
        # lazy-load on its 409 path. Sessions here are
        # expire_on_commit=False, as the old transitions relied on.
        await db.commit()
        return False
    for key, value in values.items():
        setattr(row, key, value)
    await db.commit()
    return True


async def claim_task(db: Any, *, user_id: str, worker_id: str,
                     kinds: list[str] | None = None) -> DurableTask | None:
    """Claim the oldest queued-or-due task for a worker.

    The claim commits immediately so a crash after the claim still
    leaves the row ``claimed`` — the reconciler, not a second claim,
    is what returns it. P37-STRESS: the claim is a conditional
    transition (still queued and due at write time), so two workers
    racing the same row cannot both claim it; the loser gets None.
    Returns None when nothing is claimable.
    """
    now = datetime.now(UTC)
    stmt = select(DurableTask).where(
        DurableTask.user_id == user_id,
        DurableTask.status == "queued",
        or_(DurableTask.next_retry_at.is_(None),
            DurableTask.next_retry_at <= now))
    if kinds:
        unknown = sorted(set(kinds) - set(TASK_KINDS))
        if unknown:
            raise ValueError(f"unknown task kind(s): {unknown}")
        stmt = stmt.where(DurableTask.kind.in_(kinds))
    stmt = stmt.order_by(DurableTask.created_at).limit(1)
    row = (await db.execute(stmt)).scalars().first()
    if row is None:
        return None
    claimed = await _conditional_transition(
        db, row,
        where=[DurableTask.status == "queued",
               or_(DurableTask.next_retry_at.is_(None),
                   DurableTask.next_retry_at <= now)],
        values={"status": "claimed", "claimed_at": now,
                "claimed_by": worker_id, "next_retry_at": None})
    return row if claimed else None


async def claim_specific_task(db: Any, *, task_id: str, user_id: str,
                              worker_id: str) -> DurableTask | None:
    """Claim one queued-or-due task by id for a worker (P3-59: the
    durable-task worker claims the task it is about to execute,
    instead of racing the oldest-queued claim). Returns None when
    the row is missing, foreign, not queued, or not yet due for
    retry. P37-STRESS: conditional on still-queued-and-due at write
    time, so a concurrent cancel/claim wins exactly once."""
    row = await get_task(db, task_id=task_id, user_id=user_id)
    if row is None or row.status != "queued":
        return None
    now = datetime.now(UTC)
    if row.next_retry_at is not None:
        retry_at = row.next_retry_at
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        if retry_at > now:
            return None
    claimed = await _conditional_transition(
        db, row,
        where=[DurableTask.status == "queued",
               or_(DurableTask.next_retry_at.is_(None),
                   DurableTask.next_retry_at <= now)],
        values={"status": "claimed", "claimed_at": now,
                "claimed_by": worker_id, "next_retry_at": None})
    return row if claimed else None


async def complete_task(db: Any, *, task_id: str, user_id: str,
                        run_id: str | None = None) -> bool:
    """Mark a claimed task done (optionally linking its AgentRun).
    Returns False when the row is missing, foreign, or not claimed
    (a task is only completable from ``claimed`` — a queued task
    cannot be completed without a claim). P37-STRESS: conditional,
    so a cancel that landed first is never overwritten to done."""
    row = await get_task(db, task_id=task_id, user_id=user_id)
    if row is None or row.status != "claimed":
        return False
    values: dict = {"status": "done", "claimed_at": None,
                    "claimed_by": None}
    if run_id:
        values["run_id"] = run_id
    return await _conditional_transition(
        db, row, where=[DurableTask.status == "claimed"], values=values)


async def fail_task(db: Any, *, task_id: str, user_id: str,
                    error: str) -> str | None:
    """Record a failure for a claimed task.

    Returns the new status: ``"queued"`` when attempts remain (the
    task is re-queued at ``next_retry_at`` with backoff — it is
    claimable again once due, via the same ``claim_task`` path), or
    ``"failed"`` when attempts are exhausted (terminal; the retry
    endpoint is the only way back). Returns None when the row is
    missing, foreign, or not claimed. P37-STRESS: conditional on
    the exact attempts count read, so one failure cannot be counted
    twice by concurrent fail calls.
    """
    row = await get_task(db, task_id=task_id, user_id=user_id)
    if row is None or row.status != "claimed":
        return None
    attempts = row.attempts + 1
    if attempts >= row.max_attempts:
        status, next_retry_at = "failed", None
    else:
        status = "queued"
        next_retry_at = datetime.now(UTC) + timedelta(
            seconds=_retry_delay_s(attempts))
    won = await _conditional_transition(
        db, row,
        where=[DurableTask.status == "claimed",
               DurableTask.attempts == row.attempts],
        values={"status": status, "attempts": attempts,
                "last_error": (error or "")[:2000] or None,
                "claimed_at": None, "claimed_by": None,
                "next_retry_at": next_retry_at})
    return status if won else None


async def cancel_task(db: Any, *, task_id: str, user_id: str) -> bool:
    """Cancel a queued or claimed task. Terminal states are a no-op
    returning False (a done/failed task cannot be cancelled — retry
    it instead). P37-STRESS: conditional on the exact status read,
    so a worker completion that landed first stays done."""
    row = await get_task(db, task_id=task_id, user_id=user_id)
    if row is None or row.status not in ("queued", "claimed"):
        return False
    return await _conditional_transition(
        db, row, where=[DurableTask.status == row.status],
        values={"status": "cancelled", "claimed_at": None,
                "claimed_by": None, "next_retry_at": None})


async def retry_task(db: Any, *, task_id: str, user_id: str) -> bool:
    """Re-queue a failed or cancelled task (attempts reset — a manual
    retry is a fresh start, not a continuation of the old backoff).
    Returns False when the row is missing, foreign, or in any other
    status. P37-STRESS: conditional on the exact status read, so two
    concurrent retries re-queue exactly once."""
    row = await get_task(db, task_id=task_id, user_id=user_id)
    if row is None or row.status not in ("failed", "cancelled"):
        return False
    return await _conditional_transition(
        db, row, where=[DurableTask.status == row.status],
        values={"status": "queued", "attempts": 0, "last_error": None,
                "next_retry_at": None})


async def reconcile_stale_tasks(*, stale_after_s: int = 3600) -> int:
    """Startup reconciliation (P3-3 pattern): a task left ``claimed``
    when the process died can never still be executing, so return it
    to ``queued`` with its attempts intact — the worker re-claims it
    and resumes from its checkpointed state (for a ``document`` task:
    its saved sections). Only claims older than ``stale_after_s``
    are reconciled, so a live worker's fresh claim is never stolen
    by a restart that happens mid-run. Returns the count reconciled.
    Best-effort: never raises.
    """
    try:
        async with AsyncSessionLocal() as db:
            cutoff = datetime.now(UTC) - timedelta(seconds=stale_after_s)
            rows = (await db.execute(
                select(DurableTask).where(
                    DurableTask.status == "claimed",
                    DurableTask.claimed_at.is_not(None),
                    DurableTask.claimed_at <= cutoff,
                )
            )).scalars().all()
            reconciled = 0
            for row in rows:
                # P37-STRESS: conditional — a claim refreshed (or a
                # completion) after the read is never clobbered.
                result = await db.execute(
                    update(DurableTask)
                    .where(DurableTask.id == row.id,
                           DurableTask.status == "claimed",
                           DurableTask.claimed_at.is_not(None),
                           DurableTask.claimed_at <= cutoff)
                    .values(
                        status="queued",
                        last_error=("Task was interrupted by an "
                                    "application restart; re-queued "
                                    "from its last checkpoint."),
                        claimed_at=None, claimed_by=None,
                        updated_at=datetime.now(UTC))
                    .execution_options(synchronize_session=False))
                reconciled += 1 if result.rowcount == 1 else 0
            await db.commit()
            return reconciled
    except Exception:
        return 0


# ------------------------------------------------------- document runtime
def _document_state(payload: dict) -> dict:
    state = payload.get("document_state")
    return dict(state) if isinstance(state, dict) else {}


async def save_document_progress(db: Any, *, task_id: str, user_id: str,  # noqa: PLR0913 — keyword-only service signature, mirrors run_guardrails
                                 sections: list[dict],
                                 target_id: str | None = None,
                                 title: str | None = None) -> bool:
    """Checkpoint a document task's in-progress state (pi-durable
    document runtime): the sections completed so far, plus the
    artifact/document the work targets. The row's status is untouched
    — a claimed task stays claimed, a queued task stays queued — so
    checkpointing never changes what the queue does with the task.
    Sections are capped (200) and truncated per entry (2 000 chars of
    content); the state is a progress record, never a transcript.
    Returns False when the row is missing, foreign, or not a
    ``document`` task."""
    row = await get_task(db, task_id=task_id, user_id=user_id)
    if row is None or row.kind != "document":
        return False
    try:
        payload = json.loads(row.payload_json or "{}")
    except (ValueError, TypeError, RecursionError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    kept = []
    for section in (sections or [])[:_DOCUMENT_SECTIONS_CAP]:
        if not isinstance(section, dict):
            continue
        kept.append({
            "heading": str(section.get("heading", ""))[:200],
            "content": str(section.get("content", ""))[:2000],
        })
    state = _document_state(payload)
    state["sections"] = kept
    if target_id is not None:
        state["target_id"] = str(target_id)[:128]
    if title is not None:
        state["title"] = str(title)[:200]
    state["updated_at"] = datetime.now(UTC).isoformat()
    payload["document_state"] = state
    # P37-STRESS: conditional on the payload that was read, so a
    # concurrent checkpoint (or a cancel/complete payload write) is
    # never silently overwritten; the loser answers False (409).
    return await _conditional_transition(
        db, row,
        where=[DurableTask.kind == "document",
               DurableTask.payload_json == row.payload_json],
        values={"payload_json": dumps_bounded_value(
            payload, _PAYLOAD_JSON_CAP)})  # P33-STRESS: valid JSON


async def load_document_progress(db: Any, *, task_id: str,
                                 user_id: str) -> dict | None:
    """The checkpointed document state for a ``document`` task
    (``{"sections": [...], "target_id": ..., ...}``), or None when
    the row is missing, foreign, or not a ``document`` task. An empty
    dict means "no progress checkpointed yet", never "no such task"
    — the caller distinguishes via None."""
    row = await get_task(db, task_id=task_id, user_id=user_id)
    if row is None or row.kind != "document":
        return None
    try:
        payload = json.loads(row.payload_json or "{}")
    except (ValueError, TypeError, RecursionError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return _document_state(payload)
