"""team_mailbox.py — team mailbox + kanban board + live per-agent monitor
(Phase 3, batch P3-31, reference #21 HarnessMD/munder-difflin, MIT, ADAPT).

What this builds (D-P331-2): the gap the survey sketch left after P3-3.
Slice (1) — per-agent token caps, circuit breaker (loop / error-storm /
spend ceiling) and the "Ask me" permission inbox — is ALREADY BUILT by
P3-3 (``run_guardrails.CircuitBreaker`` + ``check_budget`` /
``tightest_token_cap`` + ``/approvals/pending`` + ``/approvals/{id}/decide``);
verified by reading that module before writing this one, nothing rebuilt.

Slices (2) + (3), built here:

* **Mailbox** — DB rows, not files (D-P331-3): one ``TeamMessage`` row
  per message, owner-scoped (``user_id``), with sender / recipient agent,
  subject / body, unread/read status, and an optional link to the
  originating ``AgentRun``. Delivery is synchronous (D-P331-4 scope:
  no background worker). Inbox shows only messages addressed to the
  requesting agent; outbox only messages that agent sent.
* **Kanban board** — one ``TeamTask`` row per card, per team, columns
  ``todo / doing / blocked / done`` with an owner agent (D-P331-5).
  Moving a card updates the underlying task row — never cosmetic-only —
  and is refused with a reason when the move cannot hold: a card linked
  to a still-running run cannot move to ``done`` (the run is not finished),
  and a card linked to a finished run cannot move back to ``doing``
  (start a new task instead). ``blocked`` cannot jump straight to
  ``done`` — unblock it first.
* **Monitor** — a view over data Sangam already records (D-P331-6):
  one row per agent in a team or crew run — state, tokens so far,
  context %, model. Crew rows read the worker's real ``AgentRun`` row
  (tokens recorded by ``crew._run_single_worker``); team rows read the
  live specialist registry (``teams.streaming._LIVE_TASKS``) while a
  run is in flight plus the latest recorded run per agent after it.
  Context % comes from the model catalog's ``context_window`` via
  ``llm.list_models``; a model with no known window reports
  ``context_pct: null`` (unknown, never invented). Switch-model persists
  a per-agent model override (``TeamAgentModel``) that the next
  restart/retry uses; restart re-runs through the existing seams —
  a team specialist via ``teams.runner._run_specialist`` (and records
  a NEW ``AgentRun`` row, kind ``team``), a crew worker via
  ``crew.rerun_worker_with_notes`` (which creates its own new run row).

Scope: a ``team_id`` is either a built-in team (``teams.definitions``)
or a crew id owned by the caller. Agent ids are the team's specialists
+ ``coordinator`` (team) or the crew's workers + ``coordinator`` (crew);
anything else is a 422 — a message can never be addressed to an agent
that does not exist in that scope.

No Alembic revision is added here (the coordinator adds one afterwards
if these tables land — the P3-8/P3-16/P3-21/P3-28 lesson). No office-floor
visual metaphor anywhere (D-P331-4): board + monitor use Sangam tokens
only.
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Text, desc, select
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import AgentRun

# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------

_COLUMNS = ("todo", "doing", "blocked", "done")
_COLUMN_TITLES = {"todo": "To do", "doing": "Doing",
                  "blocked": "Blocked", "done": "Done"}

# Moves the board allows. ``done`` cannot jump back to ``blocked`` and
# ``blocked`` cannot jump straight to ``done`` — unblock first, then finish.
_ALLOWED_MOVES: dict[str, set[str]] = {
    "todo": {"doing", "blocked", "done"},
    "doing": {"todo", "blocked", "done"},
    "blocked": {"todo", "doing"},
    "done": {"todo", "doing"},
}

_TERMINAL_RUN_STATUSES = frozenset({
    "done", "error", "cancelled", "denied", "interrupted",
})


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class TeamMessage(Base):
    """One inter-agent message in a team's mailbox (D-P331-3)."""

    __tablename__ = "team_messages"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    team_id: Mapped[str] = mapped_column(Text, index=True)
    sender_agent: Mapped[str] = mapped_column(Text)
    recipient_agent: Mapped[str] = mapped_column(Text, index=True)
    subject: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(Text, default="unread")
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "team_id": self.team_id,
            "sender_agent": self.sender_agent,
            "recipient_agent": self.recipient_agent,
            "subject": self.subject, "body": self.body,
            "status": self.status, "run_id": self.run_id,
            "created_at": (self.created_at.isoformat()
                           if self.created_at else None),
        }


class TeamTask(Base):
    """One kanban card: a team task, optionally linked to a run (D-P331-5)."""

    __tablename__ = "team_tasks"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    team_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text)
    owner_agent: Mapped[str] = mapped_column(Text, index=True)
    column: Mapped[str] = mapped_column(Text, default="todo")
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "team_id": self.team_id, "title": self.title,
            "owner_agent": self.owner_agent, "column": self.column,
            "run_id": self.run_id,
            "created_at": (self.created_at.isoformat()
                           if self.created_at else None),
            "updated_at": (self.updated_at.isoformat()
                           if self.updated_at else None),
        }


class TeamAgentModel(Base):
    """A persisted per-agent model override for one team (monitor switch).

    ``(user_id, team_id, agent_id)`` is the key; the monitor's restart
    uses this model for the agent until it is switched again.
    """

    __tablename__ = "team_agent_models"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    team_id: Mapped[str] = mapped_column(Text, primary_key=True)
    agent_id: Mapped[str] = mapped_column(Text, primary_key=True)
    model: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


class TeamMailboxError(RuntimeError):
    """A mailbox/board/monitor operation the caller can act on.

    ``status`` is the HTTP status the route should answer with.
    """

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------
# Scope resolution
# ---------------------------------------------------------------------------

async def _resolve_scope(db: Any, user_id: str, team_id: str) -> tuple[str, Any]:
    """``(kind, scope)`` for a team id: built-in team or an owned crew.

    Returns ``("team", TeamDefinition)`` or ``("crew", CrewRun)``.
    Raises :class:`TeamMailboxError` (404) for anything else — a scope
    the caller does not own, or that does not exist, is indistinguishable.
    """
    from .teams.definitions import get_team

    team = get_team(team_id)
    if team is not None:
        return "team", team
    if db is not None:
        from .crew import CrewRun

        row = await db.get(CrewRun, team_id)
        if row is not None and row.user_id == user_id:
            return "crew", row
    raise TeamMailboxError(f"Team not found: {team_id}", status=404)


def _agents_for_scope(kind: str, scope: Any) -> list[dict[str, str]]:
    """The agents that exist in a scope: specialists/workers + coordinator."""
    if kind == "team":
        agents = [{"id": s.id, "role": s.role} for s in scope.specialists]
    else:
        agents = [{"id": w.get("id"), "role": w.get("subtask", "")[:60]}
                  for w in scope.workers() if w.get("id")]
    agents.append({"id": "coordinator", "role": "Coordinator"})
    return agents


def _check_agent(agent_id: str, agents: list[dict[str, str]]) -> None:
    if agent_id not in {a["id"] for a in agents}:
        raise TeamMailboxError(f"Unknown agent in this team: {agent_id}")


async def _check_run_link(db: Any, user_id: str, run_id: str | None) -> AgentRun | None:
    """The linked run when one is named — it must belong to the caller."""
    if not run_id:
        return None
    if db is None:
        raise TeamMailboxError("A run link needs a database session")
    run = await db.get(AgentRun, run_id)
    if run is None or run.user_id != user_id:
        raise TeamMailboxError(f"Run not found: {run_id}", status=404)
    return run


# ---------------------------------------------------------------------------
# Mailbox
# ---------------------------------------------------------------------------

async def send_message(db: Any, *, user_id: str, team_id: str,  # noqa: PLR0913 — one message, all fields named
                       sender_agent: str, recipient_agent: str,
                       subject: str, body: str,
                       run_id: str | None = None) -> TeamMessage:
    """Post one message into the recipient agent's inbox (synchronous)."""
    kind, scope = await _resolve_scope(db, user_id, team_id)
    agents = _agents_for_scope(kind, scope)
    _check_agent(sender_agent, agents)
    _check_agent(recipient_agent, agents)
    if sender_agent == recipient_agent:
        raise TeamMailboxError("An agent cannot message itself")
    subject = (subject or "").strip()[:200]
    body = (body or "").strip()
    if not body:
        raise TeamMailboxError("Message body must not be empty")
    if len(body) > 8000:
        raise TeamMailboxError("Message body is too long (max 8000 characters)")
    await _check_run_link(db, user_id, run_id)
    msg = TeamMessage(
        id=_new_id("msg"), user_id=user_id, team_id=team_id,
        sender_agent=sender_agent, recipient_agent=recipient_agent,
        subject=subject, body=body, status="unread", run_id=run_id,
        created_at=datetime.now(UTC))
    db.add(msg)
    await db.commit()
    return msg


async def list_inbox(db: Any, *, user_id: str, team_id: str,
                     agent_id: str) -> tuple[list[TeamMessage], int]:
    """The agent's inbox, newest first, plus its unread count.

    Owner-scoped twice over: the caller's rows only, and only rows
    addressed to this agent — another agent's inbox is never visible.
    """
    kind, scope = await _resolve_scope(db, user_id, team_id)
    _check_agent(agent_id, _agents_for_scope(kind, scope))
    rows = (await db.execute(
        select(TeamMessage).where(
            TeamMessage.user_id == user_id,
            TeamMessage.team_id == team_id,
            TeamMessage.recipient_agent == agent_id)
        .order_by(desc(TeamMessage.created_at))
    )).scalars().all()
    unread = sum(1 for r in rows if r.status == "unread")
    return list(rows), unread


async def list_outbox(db: Any, *, user_id: str, team_id: str,
                      agent_id: str) -> list[TeamMessage]:
    """The messages this agent sent, newest first."""
    kind, scope = await _resolve_scope(db, user_id, team_id)
    _check_agent(agent_id, _agents_for_scope(kind, scope))
    rows = (await db.execute(
        select(TeamMessage).where(
            TeamMessage.user_id == user_id,
            TeamMessage.team_id == team_id,
            TeamMessage.sender_agent == agent_id)
        .order_by(desc(TeamMessage.created_at))
    )).scalars().all()
    return list(rows)


async def mark_message_read(db: Any, *, user_id: str, team_id: str,
                            message_id: str, agent_id: str) -> TeamMessage:
    """Mark one inbox message read — only its recipient may do so."""
    msg = await db.get(TeamMessage, message_id)
    if (msg is None or msg.user_id != user_id or msg.team_id != team_id
            or msg.recipient_agent != agent_id):
        raise TeamMailboxError("Message not found", status=404)
    if msg.status != "read":
        msg.status = "read"
        await db.commit()
    return msg


# ---------------------------------------------------------------------------
# Kanban board
# ---------------------------------------------------------------------------

async def create_task(db: Any, *, user_id: str, team_id: str,  # noqa: PLR0913 — one task, all fields named
                      title: str, owner_agent: str,
                      column: str = "todo",
                      run_id: str | None = None) -> TeamTask:
    """Create one board card (a team task, optionally linked to a run)."""
    kind, scope = await _resolve_scope(db, user_id, team_id)
    _check_agent(owner_agent, _agents_for_scope(kind, scope))
    title = (title or "").strip()
    if not title:
        raise TeamMailboxError("Task title must not be empty")
    if len(title) > 500:
        raise TeamMailboxError("Task title is too long (max 500 characters)")
    if column not in _COLUMNS:
        raise TeamMailboxError(f"Unknown column: {column}")
    await _check_run_link(db, user_id, run_id)
    task = TeamTask(
        id=_new_id("task"), user_id=user_id, team_id=team_id,
        title=title, owner_agent=owner_agent, column=column,
        run_id=run_id, created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC))
    db.add(task)
    await db.commit()
    return task


async def board_for_team(db: Any, *, user_id: str,
                         team_id: str) -> dict[str, Any]:
    """The board: four columns, each with its cards in creation order."""
    await _resolve_scope(db, user_id, team_id)
    rows = (await db.execute(
        select(TeamTask).where(
            TeamTask.user_id == user_id, TeamTask.team_id == team_id)
        .order_by(TeamTask.created_at)
    )).scalars().all()
    columns = {c: {"id": c, "title": _COLUMN_TITLES[c], "cards": []}
               for c in _COLUMNS}
    for row in rows:
        columns[row.column]["cards"].append(row.to_dict())
    return {"team_id": team_id,
            "columns": [columns[c] for c in _COLUMNS]}


async def move_task(db: Any, *, user_id: str, team_id: str,
                    task_id: str, column: str) -> TeamTask:
    """Move a card: updates the underlying task row (D-P331-5).

    Refused with a reason when the move cannot hold — a card linked to
    a still-running run cannot be marked done, and a card linked to a
    finished run cannot go back to doing. Moving to the column the card
    is already in is a no-op success.
    """
    if column not in _COLUMNS:
        raise TeamMailboxError(f"Unknown column: {column}")
    task = await db.get(TeamTask, task_id)
    if task is None or task.user_id != user_id or task.team_id != team_id:
        raise TeamMailboxError("Task not found", status=404)
    if column == task.column:
        return task
    if column not in _ALLOWED_MOVES[task.column]:
        raise TeamMailboxError(
            f"Cannot move a card from {_COLUMN_TITLES[task.column]} to "
            f"{_COLUMN_TITLES[column]} — unblock it first" if task.column == "blocked"
            else f"Cannot move a card from {_COLUMN_TITLES[task.column]} to "
                 f"{_COLUMN_TITLES[column]}")
    if task.run_id:
        run = await _check_run_link(db, user_id, task.run_id)
        if run is not None:
            if column == "done" and run.status not in _TERMINAL_RUN_STATUSES:
                raise TeamMailboxError(
                    f"Cannot mark done: the linked run is still {run.status}",
                    status=409)
            if column == "doing" and run.status in _TERMINAL_RUN_STATUSES:
                raise TeamMailboxError(
                    f"Cannot move back to doing: the linked run already "
                    f"finished ({run.status}); create a new task to redo it",
                    status=409)
    task.column = column
    task.updated_at = datetime.now(UTC)
    await db.commit()
    return task


# ---------------------------------------------------------------------------
# Monitor
# ---------------------------------------------------------------------------

def _context_pct(tokens: int | None, context_window: int | None) -> float | None:
    """Tokens used as a % of the model's context window, or None unknown."""
    if tokens is None or not context_window or context_window <= 0:
        return None
    return round(min(100.0, 100.0 * max(0, int(tokens)) / context_window), 1)


async def _model_context_window(db: Any, model_id: str | None,
                                user_id: str) -> int | None:
    """The catalog's context window for a model id, or None when unknown."""
    if not model_id:
        return None
    try:
        from .llm import list_models

        for info in await list_models(db, user_id=user_id):
            if info.id == model_id and info.context_window:
                return int(info.context_window)
    except Exception:  # noqa: BLE001 — catalog failure means unknown, never a guess
        return None
    return None


async def _model_known(db: Any, model_id: str, user_id: str) -> bool:
    """True when the model id is in the selectable catalog."""
    try:
        from .llm import list_models

        return any(info.id == model_id
                   for info in await list_models(db, user_id=user_id))
    except Exception:  # noqa: BLE001 — catalog failure: cannot verify
        return False


async def _agent_model_override(db: Any, *, user_id: str, team_id: str,
                                agent_id: str) -> str | None:
    row = await db.get(TeamAgentModel, (user_id, team_id, agent_id))
    return row.model if row is not None else None


async def set_agent_model(db: Any, *, user_id: str, team_id: str,
                          agent_id: str, model: str) -> dict[str, Any]:
    """Switch an agent's model (monitor control, D-P331-6).

    The model must be in the selectable catalog — switching to a model
    Sangam cannot run would strand the next restart. The override is
    persisted and the next restart/retry of this agent uses it.
    """
    kind, scope = await _resolve_scope(db, user_id, team_id)
    _check_agent(agent_id, _agents_for_scope(kind, scope))
    model = (model or "").strip()
    if not model:
        raise TeamMailboxError("Model must not be empty")
    if not await _model_known(db, model, user_id):
        raise TeamMailboxError(f"Unknown model: {model}")
    row = await db.get(TeamAgentModel, (user_id, team_id, agent_id))
    if row is None:
        row = TeamAgentModel(user_id=user_id, team_id=team_id,
                             agent_id=agent_id, model=model)
        db.add(row)
    else:
        row.model = model
        row.updated_at = datetime.now(UTC)
    await db.commit()
    return {"team_id": team_id, "agent_id": agent_id, "model": model}


async def _latest_team_agent_run(db: Any, *, user_id: str, team_id: str,
                                 agent_id: str) -> AgentRun | None:
    """The latest run a monitor restart recorded for one specialist.

    Restart titles are written as ``Team {team} — {agent}: {task}``,
    so the latest row with that prefix is this agent's last restart.
    """
    prefix = f"Team {team_id} — {agent_id}:"
    rows = (await db.execute(
        select(AgentRun).where(
            AgentRun.user_id == user_id, AgentRun.kind == "team")
        .order_by(desc(AgentRun.created_at)).limit(50)
    )).scalars().all()
    for row in rows:
        if (row.title or "").startswith(prefix):
            return row
    return None


async def monitor_rows_for_team(db: Any, *, user_id: str, team_id: str,
                                run_id: str | None = None) -> dict[str, Any]:
    """One monitor row per agent in a built-in team.

    State is live while a run is in flight (the streaming registry
    holds the specialist's producer task) and falls back to the
    agent's latest recorded run afterwards; tokens/model come from
    that recorded run, so a row never shows numbers no run produced.
    """
    from .teams.definitions import get_team
    from .teams.streaming import _LIVE_TASKS

    team = get_team(team_id)
    if team is None:
        raise TeamMailboxError(f"Team not found: {team_id}", status=404)
    try:
        from .llm import default_model_id

        default_model = await default_model_id(db, user_id=user_id)
    except Exception:  # noqa: BLE001 — default model is best-effort
        default_model = None
    rows: list[dict[str, Any]] = []
    for spec in team.specialists:
        live = bool(run_id) and (user_id, run_id, spec.id) in _LIVE_TASKS
        last = await _latest_team_agent_run(
            db, user_id=user_id, team_id=team_id, agent_id=spec.id)
        override = await _agent_model_override(
            db, user_id=user_id, team_id=team_id, agent_id=spec.id)
        model = override or (last.model if last is not None else None) \
            or default_model
        tokens = last.tokens if last is not None else None
        window = await _model_context_window(db, model, user_id)
        rows.append({
            "agent_id": spec.id, "role": spec.role,
            "state": "running" if live else (
                last.status if last is not None else "idle"),
            "run_id": last.id if last is not None else None,
            "tokens": tokens, "model": model,
            "context_pct": _context_pct(tokens, window),
            "context_window": window,
        })
    # The coordinator synthesizes; it has no standalone run row, so its
    # row reports the team's latest recorded run as the team total.
    latest_team = (await db.execute(
        select(AgentRun).where(
            AgentRun.user_id == user_id, AgentRun.kind == "team")
        .order_by(desc(AgentRun.created_at)).limit(1)
    )).scalars().first()
    coord_tokens = latest_team.tokens if latest_team is not None else None
    coord_model = (await _agent_model_override(
        db, user_id=user_id, team_id=team_id, agent_id="coordinator")
        or (latest_team.model if latest_team is not None else None)
        or default_model)
    coord_window = await _model_context_window(db, coord_model, user_id)
    rows.append({
        "agent_id": "coordinator", "role": "Coordinator",
        "state": (latest_team.status if latest_team is not None else "idle"),
        "run_id": latest_team.id if latest_team is not None else None,
        "tokens": coord_tokens, "model": coord_model,
        "context_pct": _context_pct(coord_tokens, coord_window),
        "context_window": coord_window,
    })
    return {"team_id": team_id, "run_id": run_id, "agents": rows}


async def monitor_rows_for_crew(db: Any, *, user_id: str,
                                crew_id: str) -> dict[str, Any]:
    """One monitor row per worker in a crew run.

    Tokens/model/state come from the worker's real ``AgentRun`` row
    when one exists (the crew engine creates it before the worker
    starts); the worker record's own counters are the fallback while
    no run row exists yet. Nothing here is a fixture constant.
    """
    from .crew import CrewRun

    crew = await db.get(CrewRun, crew_id)
    if crew is None or crew.user_id != user_id:
        raise TeamMailboxError(f"Crew not found: {crew_id}", status=404)
    rows: list[dict[str, Any]] = []
    for worker in crew.workers():
        run_row = None
        if worker.get("run_id"):
            run_row = await db.get(AgentRun, worker["run_id"])
            if run_row is not None and run_row.user_id != user_id:
                run_row = None
        tokens = run_row.tokens if run_row is not None \
            else int(worker.get("tokens") or 0)
        model = run_row.model if run_row is not None else None
        state = run_row.status if run_row is not None \
            else str(worker.get("status") or "pending")
        window = await _model_context_window(db, model, user_id)
        rows.append({
            "agent_id": worker.get("id"), "role": worker.get("subtask", ""),
            "state": state,
            "run_id": worker.get("run_id"),
            "tokens": tokens, "model": model,
            "context_pct": _context_pct(tokens, window),
            "context_window": window,
            "reruns": int(worker.get("reruns") or 0),
        })
    coord = await db.get(AgentRun, crew.coordinator_run_id) \
        if crew.coordinator_run_id else None
    if coord is not None and coord.user_id != user_id:
        coord = None
    coord_model = coord.model if coord is not None else None
    coord_window = await _model_context_window(db, coord_model, user_id)
    rows.append({
        "agent_id": "coordinator", "role": "Coordinator",
        "state": coord.status if coord is not None else crew.status,
        "run_id": crew.coordinator_run_id,
        "tokens": coord.tokens if coord is not None else crew.tokens,
        "model": coord_model,
        "context_pct": _context_pct(
            coord.tokens if coord is not None else crew.tokens, coord_window),
        "context_window": coord_window,
        "reruns": 0,
    })
    return {"team_id": crew_id, "crew_id": crew_id,
            "crew_status": crew.status, "agents": rows}


# ---------------------------------------------------------------------------
# Restart (through the existing seams, D-P331-6)
# ---------------------------------------------------------------------------

async def restart_team_agent(db: Any, *, user_id: str, team_id: str,  # noqa: PLR0913 — one restart, all fields named
                             agent_id: str, task: str,
                             model: str | None = None) -> dict[str, Any]:
    """Restart one team specialist on a task; records a NEW run row.

    The specialist re-runs through ``teams.runner._run_specialist``
    (the same call the team engine uses). The new ``AgentRun`` row
    (kind ``team``) is the restart's durable record — its id differs
    from any earlier run for this agent, and its status is the real
    outcome (``done`` with output, or ``error``). A specialist call
    is not token-metered, so the row records tokens 0 rather than
    inventing a count.
    """
    from .teams.definitions import get_team
    from .teams.runner import _run_specialist

    team = get_team(team_id)
    if team is None:
        raise TeamMailboxError(f"Team not found: {team_id}", status=404)
    spec = next((s for s in team.specialists if s.id == agent_id), None)
    if spec is None:
        raise TeamMailboxError(
            "Only a specialist can be restarted this way — the "
            "coordinator synthesizes, it has no standalone task",
            status=409)
    task = (task or "").strip()
    if not task:
        raise TeamMailboxError("Restart needs a task")
    if len(task) > 8000:
        raise TeamMailboxError("Task is too long (max 8000 characters)")
    if model:
        if not await _model_known(db, model, user_id):
            raise TeamMailboxError(f"Unknown model: {model}")
    else:
        model = await _agent_model_override(
            db, user_id=user_id, team_id=team_id, agent_id=agent_id)
        if not model:
            try:
                from .llm import default_model_id

                model = await default_model_id(db, user_id=user_id)
            except Exception:  # noqa: BLE001 — no default is a 400 below
                model = None
    if not model:
        raise TeamMailboxError("No model available.", status=400)
    result = await _run_specialist(spec, task, model, db, user_id=user_id)
    run = AgentRun(
        id=_new_id("run"), user_id=user_id, kind="team",
        title=f"Team {team_id} — {agent_id}: {task[:120]}",
        model=model, status="done" if result.ok else "error",
        tokens=0, cost_usd=0.0,
        steps_json=json.dumps([{"kind": "answer", "content": result.output[:2000]}]
                              if result.output else []),
        error=result.error, created_at=datetime.now(UTC))
    db.add(run)
    await db.commit()
    return {"agent_id": agent_id, "run_id": run.id,
            "status": run.status, "model": model,
            "output": result.output, "error": result.error,
            "elapsed_s": round(result.elapsed_s, 2)}


async def restart_crew_worker(db: Any, *, user_id: str, crew_id: str,  # noqa: PLR0913 — one restart, all fields named
                              worker_id: str, model: str | None = None,
                              worker_runner: Any = None,
                              completer: Any = None) -> dict[str, Any]:
    """Restart one crew worker through the P3-16 rerun seam.

    ``crew.rerun_worker_with_notes`` with no notes re-runs the worker
    in its own worktree and creates a NEW ``AgentRun`` row (kind
    ``crew-worker``); the worker record keeps the previous result in
    ``previous_results``. The worktree must still exist (409 when it
    was cleaned up after the merge).
    """
    from .crew import CrewError, CrewRun, rerun_worker_with_notes
    from .llm import default_model_id

    crew = await db.get(CrewRun, crew_id)
    if crew is None or crew.user_id != user_id:
        raise TeamMailboxError(f"Crew not found: {crew_id}", status=404)
    worker = next((w for w in crew.workers() if w.get("id") == worker_id),
                  None)
    if worker is None:
        raise TeamMailboxError(f"Worker not found: {worker_id}", status=404)
    old_run_id = worker.get("run_id")
    if model:
        if not await _model_known(db, model, user_id):
            raise TeamMailboxError(f"Unknown model: {model}")
    else:
        model = await _agent_model_override(
            db, user_id=user_id, team_id=crew_id, agent_id=worker_id)
        if not model:
            coord = await db.get(AgentRun, crew.coordinator_run_id) \
                if crew.coordinator_run_id else None
            model = (coord.model if coord is not None else None) \
                or await default_model_id(db, user_id=user_id)
    if not model:
        raise TeamMailboxError("No model available.", status=400)
    try:
        out = await rerun_worker_with_notes(
            crew_id=crew_id, worker_id=worker_id, notes=[],
            model_id=model, db=db, user_id=user_id,
            worker_runner=worker_runner, completer=completer)
    except CrewError as exc:
        raise TeamMailboxError(str(exc), status=409) from exc
    return {"agent_id": worker_id, "crew_id": crew_id,
            "old_run_id": old_run_id,
            "run_id": out["worker"].get("run_id"),
            "status": out["worker"].get("status"),
            "tokens": out.get("tokens"), "cost_usd": out.get("cost_usd"),
            "reruns": int(out["worker"].get("reruns") or 0)}
