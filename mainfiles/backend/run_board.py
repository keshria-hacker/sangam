"""run_board.py — the live run board (Phase 3, batch P3-11).

The board derives everything from the records the pipeline already
writes — the run's recorded steps plus its row fields — with no
separate reporting channel and no new table. The mechanism is adapted
from OpenMontage's Backlot live board (AGPL-3.0, credited in the batch
record): stages light up as work progresses, a storyboard gate is a
real approval gate, and a finished run replays from its timestamped
stages. Rebuilt Sangam's way; no Backlot code, no video pipelines.

Shapes
------
* Lifecycle runs (any step carries ``stage``): the seven lifecycle
  stages in order; status from the latest ``stage_status`` per stage.
* Plain loop runs (no ``stage`` steps): ``think`` / ``act`` /
  ``answer`` derived from the loop step kinds.

A stage card shows its inputs/outputs (recorded stage outputs),
the provider choice + cost so far (the run's model + cumulative
cost — cost is never split per stage, because per-step cost is not
recorded), and quality where it exists (the band's ``test_status``
on the test stage; nothing is invented when no quality data was
recorded).

Approval gates reuse the P3-3 permission inbox: a stage gate is an
``AgentApproval`` row with ``tool="stage_gate"``. This module records
that row (``record_approval_row``'s field whitelist cannot carry
stage metadata, so the row is written directly) and waits on it
(``wait_for_stage_gate``).
"""
from __future__ import annotations

import asyncio
import json
import re
from contextlib import suppress
from typing import Any

from sqlalchemy import select

from .agent_runtime.lifecycle import STAGE_IDS, compute_run_band
from .hooks import AgentApproval
from .models import AgentRun

# --------------------------------------------------------------------------
# Stage vocabularies
# --------------------------------------------------------------------------

STAGE_TITLES = {
    "clarify": "Clarify",
    "design": "Design",
    "plan": "Plan",
    "build": "Build",
    "test": "Test",
    "review": "Review",
    "finish": "Finish",
}

LOOP_STAGE_IDS = ("think", "act", "answer")

LOOP_STAGE_TITLES = {
    "think": "Think",
    "act": "Act",
    "answer": "Answer",
}

# A loop step kind lights one board stage. ``approval_needed`` lights
# nothing by itself — it marks the run waiting (see derive_run_board).
_LOOP_KIND_TO_STAGE = {
    "thought": "think",
    "tool_call": "act",
    "tool_result": "act",
    "answer": "answer",
    "done": "answer",
}

_TERMINAL_RUN_STATUSES = frozenset({
    "done", "error", "cancelled", "denied", "interrupted",
})

_STAGE_GATE_TOOL = "stage_gate"

# The decide endpoint records an approved-with-edits decision in the
# approval row's reason under this prefix; the out-of-band wait path
# parses it back out (the in-memory gate carries it directly).
EDITED_PREFIX = "Approved with edits — "

_OUTPUT_CAP = 500
_INPUT_CAP = 500


def _stage_output(content: str | None) -> str:
    """The recorded output text of a stage step, prefix stripped."""
    text = str(content or "")
    text = re.sub(r"^Stage (started|completed|skipped):\s*\S+\s*—?\s*", "", text)
    text = re.sub(r"^Lifecycle started:\s*\S+\s*", "", text)
    return text.strip()[:_OUTPUT_CAP]


def _step_ts(step: dict) -> str | None:
    ts = step.get("ts")
    return ts if isinstance(ts, str) and ts else None


def _stage_card(*, stage_id: str, title: str, status: str,  # noqa: PLR0913 — one card shape, all fields named
                inputs: str | None, outputs: str | None,
                model: str | None, cost_usd: float,
                quality: dict | None = None,
                started_ts: str | None = None,
                completed_ts: str | None = None) -> dict:
    return {
        "id": stage_id, "title": title, "status": status,
        "inputs": inputs, "outputs": outputs,
        "provider": model, "cost_usd_so_far": cost_usd,
        "quality": quality,
        "started_ts": started_ts, "completed_ts": completed_ts,
    }


def _lifecycle_stages(steps: list[dict], *, model: str | None,
                      cost_usd: float, run_status: str,
                      band: dict) -> list[dict]:
    """Derive the seven lifecycle stages from recorded stage steps."""
    latest: dict[str, dict] = {}
    for step in steps:
        if step.get("kind") != "stage":
            continue
        stage = step.get("stage")
        if isinstance(stage, str) and stage in STAGE_TITLES:
            latest[stage] = step
    stages: list[dict] = []
    previous_output: str | None = None
    for stage_id in STAGE_IDS:
        step = latest.get(stage_id)
        status = "pending"
        outputs: str | None = None
        started_ts = completed_ts = None
        if step is not None:
            stage_status = step.get("stage_status") or "started"
            started_ts = _step_ts(step)
            if stage_status == "completed":
                status = "done"
                outputs = _stage_output(step.get("content")) or None
                completed_ts = _step_ts(step)
            elif stage_status == "skipped":
                status = "skipped"
                outputs = _stage_output(step.get("content")) or None
                completed_ts = _step_ts(step)
            elif run_status in _TERMINAL_RUN_STATUSES:
                # The run ended without completing this stage: it was
                # cut short, not left running.
                status = "interrupted"
            else:
                status = "active"
        elif run_status in _TERMINAL_RUN_STATUSES:
            # P4-A4 (F-P2-27): a stage the run never started is not still
            # waiting once the run is over — it was skipped, not pending.
            status = "skipped"
        quality = None
        if stage_id == "test" and band.get("test_status") not in (None, "unknown"):
            quality = {"test_status": band["test_status"]}
        stages.append(_stage_card(
            stage_id=stage_id, title=STAGE_TITLES[stage_id],
            status=status, inputs=previous_output, outputs=outputs,
            model=model, cost_usd=cost_usd, quality=quality,
            started_ts=started_ts, completed_ts=completed_ts))
        if outputs:
            previous_output = outputs
    return stages


def _loop_stages(steps: list[dict], *, model: str | None,
                 cost_usd: float, run_status: str) -> list[dict]:
    """Derive think / act / answer from recorded loop step kinds."""
    appeared: dict[str, dict] = {}
    for step in steps:
        stage = _LOOP_KIND_TO_STAGE.get(step.get("kind"))
        if stage is not None:
            appeared[stage] = step
    last_stage = None
    for step in steps:
        stage = _LOOP_KIND_TO_STAGE.get(step.get("kind"))
        if stage is not None:
            last_stage = stage
    stages: list[dict] = []
    for stage_id in LOOP_STAGE_IDS:
        last = appeared.get(stage_id)
        if last is None:
            # P4-A4 (F-P2-27): a stage the run never reached is not still
            # waiting once the run is over. A no-tool answer records no
            # tool_call step, so Act stayed "pending" in a finished run —
            # for any provider, not just the mock: only a real tool call
            # lights Act. A live run keeps "pending" (it may still act).
            status = "skipped" if run_status in _TERMINAL_RUN_STATUSES else "pending"
            outputs = None
        elif run_status in _TERMINAL_RUN_STATUSES:
            status = "done"
            outputs = str(last.get("content") or "")[:_OUTPUT_CAP] or None
        elif stage_id == last_stage:
            status = "active"
            outputs = str(last.get("content") or "")[:_OUTPUT_CAP] or None
        else:
            status = "done"
            outputs = str(last.get("content") or "")[:_OUTPUT_CAP] or None
        stages.append(_stage_card(
            stage_id=stage_id, title=LOOP_STAGE_TITLES[stage_id],
            status=status, inputs=None, outputs=outputs,
            model=model, cost_usd=cost_usd,
            started_ts=_step_ts(last) if last is not None else None,
            completed_ts=(_step_ts(last) if last is not None
                          and status == "done" else None)))
    return stages


def _waiting_from_steps(steps: list[dict], run_status: str) -> dict | None:
    """A wait derived from the step records alone.

    The latest step is an unresolved ``approval_needed`` on a run
    that is still running. A decided gate is visible through the
    pending-approvals read instead (the row is gone from pending),
    so this only fires while the wait is genuinely open.
    """
    if run_status in _TERMINAL_RUN_STATUSES or not steps:
        return None
    last = steps[-1]
    if last.get("kind") != "approval_needed":
        return None
    tool_args = last.get("tool_args") if isinstance(
        last.get("tool_args"), dict) else {}
    return {
        "approval_id": last.get("approval_id") or None,
        "stage": last.get("stage") or None,
        "tool": last.get("tool") or None,
        "reason": str(last.get("content") or "")[:_OUTPUT_CAP],
        "detail": None,
        # P18-PLAN: annotatable plan steps, when this gate has them.
        "plan_steps": tool_args.get("plan_steps") or None,
    }


def _waiting_from_pending(pending: list[dict]) -> dict | None:
    """The open wait, from the run's pending approval rows.

    A stage gate is preferred: it names the stage and the reason the
    run is paused. Any other pending approval still counts as a wait
    (a tool call the run is blocked on).
    """
    if not pending:
        return None
    gate = next((p for p in pending if p.get("tool") == _STAGE_GATE_TOOL),
                pending[0])
    summary = gate.get("summary") or {}
    return {
        "approval_id": gate.get("id"),
        "stage": summary.get("stage"),
        "tool": gate.get("tool"),
        "reason": summary.get("reason") or gate.get("reason") or "",
        "detail": summary.get("previous_output") or None,
        # P18-PLAN: annotatable plan steps, when this gate has them.
        "plan_steps": summary.get("plan_steps") or None,
    }


def _latest_decision(steps: list[dict]) -> dict | None:
    """The latest recorded typed decision, from its recorded step.

    The code-agent loop records a ``kind="decision"`` step whose
    ``tool_args.decision`` is the full decision record dict (P3-68).
    Only that shape counts: a step without a dict decision, or one
    without a question, is not a decision record.
    """
    for step in reversed(steps):
        if step.get("kind") != "decision":
            continue
        tool_args = step.get("tool_args")
        decision = (tool_args.get("decision")
                    if isinstance(tool_args, dict) else None)
        if isinstance(decision, dict) and decision.get("question"):
            return decision
    return None


def derive_run_board(steps: list[dict] | None, *,  # noqa: PLR0913 — the board is one explicit snapshot of run + steps
                     run_id: str, kind: str, title: str,
                     model: str | None, status: str,
                     tokens: int = 0, cost_usd: float = 0.0,
                     created_at: str | None = None,
                     pending_approvals: list[dict] | None = None) -> dict:
    """Build the live board for one run from its recorded steps.

    Pure: every value comes from ``steps`` or the run row fields —
    a board built from an empty step list shows every stage pending,
    and a board that rendered stages without reading the steps would
    fail the tests (the stage set follows the steps exactly).
    """
    steps = [s for s in (steps or []) if isinstance(s, dict)]
    band = compute_run_band(steps, tokens=tokens, cost_usd=cost_usd)
    is_lifecycle = any(isinstance(s.get("stage"), str) and s.get("stage")
                       for s in steps if s.get("kind") == "stage")
    if is_lifecycle:
        shape = "lifecycle"
        stages = _lifecycle_stages(steps, model=model, cost_usd=cost_usd,
                                    run_status=status, band=band)
    else:
        shape = "loop"
        stages = _loop_stages(steps, model=model, cost_usd=cost_usd,
                              run_status=status)
    waiting = _waiting_from_pending(pending_approvals or [])
    if waiting is None:
        waiting = _waiting_from_steps(steps, status)
    if waiting is not None:
        # P3-63-68-F1 (D-S1-2): the typed decision behind the wait,
        # display-only — the gate panel shows the question,
        # probabilities, threshold and routing the live log showed,
        # so they survive once the live log is gone. When no decision
        # was consulted for the wait (the policy itself asked), no
        # decision is attached and nothing is invented.
        decision = _latest_decision(steps)
        if decision is not None:
            from .typed_decisions import decision_summary_text  # noqa: PLC0415 — lazy: keeps run_board importable without the decisions module

            waiting["decision"] = decision
            waiting["decision_text"] = decision_summary_text(decision)
    timeline = [{
        "index": i,
        "ts": _step_ts(step),
        "kind": step.get("kind"),
        "stage": step.get("stage"),
        "stage_status": step.get("stage_status"),
    } for i, step in enumerate(steps)]
    return {
        "run_id": run_id, "kind": kind, "title": title, "model": model,
        "status": status, "tokens": max(0, int(tokens or 0)),
        "cost_usd": max(0.0, float(cost_usd or 0.0)),
        "created_at": created_at,
        "shape": shape, "stages": stages, "waiting": waiting,
        "timeline": timeline,
        "replayable": status in _TERMINAL_RUN_STATUSES and len(steps) >= 1,
        "band": band,
    }


# --------------------------------------------------------------------------
# Approval gates (the P3-3 inbox, reused — no second inbox)
# --------------------------------------------------------------------------

async def record_stage_gate_row(db: Any, approval_id: str, *,  # noqa: PLR0913 — one row, all fields named
                                run_id: str, stage: str, reason: str,
                                previous_output: str | None = None,
                                plan_steps: list[dict] | None = None) -> bool:
    """Record a stage gate as a durable ``AgentApproval`` row.

    Same table, same inbox, same decide endpoint as the tool-call
    approvals — the board's gate panel and the "Needs you" inbox read
    the same rows. ``args_json`` carries the stage, the reason, and a
    preview of the previous stage's output, so the board can say
    exactly what is waiting and why without a second store. A gate
    with no run id cannot be attributed to an account, so it is not
    recorded (the live gate still pauses the run).
    """
    if db is None or run_id is None:
        return False
    summary = {
        "stage": stage,
        "reason": reason,
        "previous_output": (previous_output or "")[:_OUTPUT_CAP],
    }
    # P18-PLAN: the build gate carries the plan steps it is gating,
    # so the board can render annotation controls and the decide
    # endpoint can verify annotations against the recorded steps.
    if plan_steps:
        summary["plan_steps"] = plan_steps
    try:
        db.add(AgentApproval(
            id=approval_id, run_id=run_id, tool=_STAGE_GATE_TOOL,
            args_json=json.dumps(summary), status="pending"))
        await db.commit()
    except Exception:  # noqa: BLE001 — durability is best-effort
        with suppress(Exception):  # noqa: BLE001
            await db.rollback()
        return False
    else:
        return True


async def pending_approvals_for_run(db: Any, run_id: str) -> list[dict]:
    """The run's pending approvals, in inbox shape (stage summary parsed)."""
    if db is None:
        return []
    rows = (await db.execute(
        select(AgentApproval).where(
            AgentApproval.run_id == run_id,
            AgentApproval.status == "pending")
        .order_by(AgentApproval.created_at)
    )).scalars().all()
    out: list[dict] = []
    for row in rows:
        try:
            summary = json.loads(row.args_json or "{}")
        except (ValueError, TypeError, RecursionError):
            summary = {}
        if not isinstance(summary, dict):
            summary = {}
        out.append({
            "id": row.id, "run_id": row.run_id, "tool": row.tool,
            "status": row.status, "reason": row.reason,
            "summary": summary,
            "created_at": (row.created_at.isoformat()
                           if row.created_at else None),
        })
    return out


async def wait_for_stage_gate(gate: dict, approval_id: str, *,
                              db: Any, run_id: str | None,
                              check_interval_s: float = 5.0) -> dict:
    """Wait for a stage-gate decision.

    The live gate event wakes the wait when the decision arrives
    through ``POST /approvals/{id}/decide``. The wait is otherwise
    indefinite — a storyboard gate is a human pause point, not a tool
    call — but every ``check_interval_s`` it re-reads the durable
    row and the run row, so a decision recorded out-of-band (or a
    run cancelled via the API while the gate waits) is honoured
    instead of waiting forever. Returns ``{"decision": "approved" |
    "denied" | "cancelled", "edited_instruction": str | None,
    "reason": str | None}``.
    """
    if db is None or run_id is None:
        # No durable store to check against: the live event is the
        # only signal (unit-test / db-less loop path).
        await gate["event"].wait()
        return {
            "decision": "approved" if gate.get("decision") else "denied",
            "edited_instruction": gate.get("edited_instruction"),
            "reason": gate.get("reason"),
        }
    while True:
        try:
            await asyncio.wait_for(gate["event"].wait(),
                                   timeout=check_interval_s)
            return {
                "decision": "approved" if gate.get("decision") else "denied",
                "edited_instruction": gate.get("edited_instruction"),
                "reason": gate.get("reason"),
            }
        except TimeoutError:
            # Durable check, only on a quiet interval: the row may
            # have been decided out-of-band (resolve_approval only
            # wakes a live gate it owns).
            row = await db.get(AgentApproval, approval_id)
            if row is not None:
                await db.refresh(row)
                if row.status != "pending":
                    if row.status == "approved":
                        edited = None
                        reason = row.reason or ""
                        if reason.startswith(EDITED_PREFIX):
                            edited = reason[len(EDITED_PREFIX):] or None
                        return {"decision": "approved",
                                "edited_instruction": edited,
                                "reason": reason or None}
                    if row.status == "denied":
                        return {"decision": "denied",
                                "edited_instruction": None,
                                "reason": row.reason}
                    return {"decision": "cancelled",
                            "edited_instruction": None,
                            "reason": row.reason}
            run_row = await db.get(AgentRun, run_id)
            if run_row is not None:
                await db.refresh(run_row)
                if run_row.status == "cancelled":
                    return {"decision": "cancelled",
                            "edited_instruction": None,
                            "reason": "Run cancelled while waiting at the gate."}


def gate_reason(stage: str) -> str:
    """Why a run pauses before a stage (shown on the board)."""
    title = STAGE_TITLES.get(stage, stage)
    return (f"Approval gate before the {title} stage — this run was "
            f"configured to pause here for a human decision.")
