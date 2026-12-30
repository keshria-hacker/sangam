"""agent_runtime/orchestration.py — one run-shape engine (Batch 10).

Converges the three parallel orchestration systems onto single,
testable primitives. No model calls here — the caller supplies a
``review`` callable / task runner; this module owns the shape.

* :class:`TaskGraph` — the task graph §12 + mattpocock §14 subagent-per-
  task: tasks with blocking edges, a ready frontier (tasks whose deps
  are done), fresh context per task (the caller creates it — the graph
  never reuses a task's context for another task), a review gate per
  task, and a branch review at the end. ``four_stop_rule`` encodes
  the task graph' only-4-stop-reasons contract (irreversible/destructive,
  security-sensitive, side-effect outside the worktree, plan broken).
* Hive mode (the teams design §11): :func:`drain_inbox` (an agent drains
  its inbox before finishing) and :func:`escalate_critical_only`
  (routine traffic is resolved by the coordinator; only destructive /
  spend / scope / conflict items reach the human tray).
* teams §10 typed nodes: :class:`AskNode` (blocking question with a
  timeout) and :class:`GateNode` (human-or-rule decision before an edge
  proceeds); :func:`handoff_to_worktree` moves ownership to a fresh
  worktree + fresh context (not a subagent call in the same context).
* the eval proposer §6: :func:`propose_from_eval` — after a cassette/replay run,
  PROPOSE (never silently apply) a model/prompt change with the eval
  delta as evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


# ------------------------------------------------------------ task graph
FOUR_STOP_REASONS = (
    "irreversible-or-destructive",
    "security-sensitive",
    "side-effect-outside-worktree",
    "plan-too-broken-to-proceed",
)


def four_stop_rule(reason: str) -> dict:
    """the task graph 'rulings, not stalls': only 4 reasons may stop a run.

    Anything else must be recorded as a decision and the run continues.
    Returns {stop: bool, reason, ruling}.
    """
    if reason in FOUR_STOP_REASONS:
        return {"stop": True, "reason": reason,
                "ruling": f"Run stops: {reason}."}
    return {"stop": False, "reason": reason,
            "ruling": f"Recorded as a decision, run continues: {reason}."}


@dataclass
class FlowTask:
    id: str
    title: str
    depends_on: list[str] = field(default_factory=list)
    status: str = "pending"  # pending | ready | running | review | done | failed
    review: dict | None = None  # per-task review gate outcome


class TaskGraph:
    """Ticket graph with blocking edges + ready-frontier execution."""

    def __init__(self, tasks: list[dict | FlowTask]) -> None:
        self.tasks: dict[str, FlowTask] = {}
        for raw in tasks or []:
            if isinstance(raw, FlowTask):
                task = raw
            elif isinstance(raw, dict):
                # FIX25-BE: depends_on as one string is one
                # dependency, not one per character; other shapes
                # refuse plainly instead of iterating dict keys.
                raw_deps = raw.get("depends_on")
                if raw_deps is None:
                    deps: list[str] = []
                elif isinstance(raw_deps, str):
                    deps = [raw_deps]
                elif isinstance(raw_deps, (list, tuple)):
                    deps = [str(d) for d in raw_deps]
                else:
                    raise ValueError(
                        "flow task depends_on must be a list of task ids")
                task = FlowTask(
                    id=str(raw.get("id", "")),
                    title=str(raw.get("title", "")), depends_on=deps)
            else:
                raise ValueError("flow tasks must be objects with an id")
            if not task.id:
                raise ValueError("flow task without an id")
            if task.id in self.tasks:
                raise ValueError(f"duplicate flow task id: {task.id!r}")
            self.tasks[task.id] = task
        for task in self.tasks.values():
            for dep in task.depends_on:
                if dep not in self.tasks:
                    raise ValueError(
                        f"task {task.id!r} depends on unknown task {dep!r}")
                if dep == task.id:
                    raise ValueError(f"task {task.id!r} depends on itself")
        self._check_cycles()

    def _check_cycles(self) -> None:
        # FIX25-BE: iterative DFS — the recursive version hit
        # RecursionError on a long dependency chain (a few thousand
        # tasks, well inside the request body cap), and the route
        # only translates ValueError, so it surfaced as a 500-class
        # failure instead of an order or a plain refusal.
        done: set[str] = set()
        for root in self.tasks:
            if root in done:
                continue
            visiting = {root}
            stack: list[tuple[str, int]] = [(root, 0)]
            while stack:
                task_id, index = stack[-1]
                deps = self.tasks[task_id].depends_on
                if index >= len(deps):
                    stack.pop()
                    visiting.discard(task_id)
                    done.add(task_id)
                    continue
                stack[-1] = (task_id, index + 1)
                dep = deps[index]
                if dep in done:
                    continue
                if dep in visiting:
                    raise ValueError(
                        f"ticket-graph cycle involving {dep!r}")
                visiting.add(dep)
                stack.append((dep, 0))

    def frontier(self) -> list[FlowTask]:
        """Ready frontier: pending tasks whose blockers are all done."""
        return [t for t in self.tasks.values()
                if t.status == "pending"
                and all(self.tasks[d].status == "done" for d in t.depends_on)]

    def execution_order(self) -> list[str]:
        """Deterministic topological order (frontier order, stable).

        FIX25-BE: Kahn level-by-level, O(tasks + edges). The old
        loop rescanned every pending task per level — quadratic on
        a long chain (20k tasks ≈ 400M checks on the event loop).
        Same output: each level sorted, a task joins the first
        level after all its dependencies.
        """
        indegree = {tid: len(t.depends_on)
                    for tid, t in self.tasks.items()}
        dependents: dict[str, list[str]] = {tid: [] for tid in self.tasks}
        for tid, task in self.tasks.items():
            for dep in task.depends_on:
                dependents[dep].append(tid)
        order: list[str] = []
        level = sorted(tid for tid, deg in indegree.items() if deg == 0)
        while level:
            order.extend(level)
            nxt: list[str] = []
            for tid in level:
                for child in dependents[tid]:
                    indegree[child] -= 1
                    if indegree[child] == 0:
                        nxt.append(child)
            level = sorted(nxt)
        if len(order) != len(self.tasks):
            raise ValueError("ticket-graph cycle: no ready task remains")
        return order

    def mark(self, task_id: str, status: str) -> FlowTask:
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError(f"unknown task: {task_id!r}")
        if status not in ("pending", "ready", "running", "review", "done", "failed"):
            raise ValueError(f"unknown task status: {status!r}")
        task.status = status
        return task

    def review_task(self, task_id: str, review: dict) -> FlowTask:
        """Per-task review gate: a task reaches done only via review.

        ``review`` must carry ``verdict`` in {"approve", "request-changes"}.
        On request-changes the task returns to pending with the review
        attached (fresh context on retry — the caller re-runs it).
        """
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError(f"unknown task: {task_id!r}")
        verdict = (review or {}).get("verdict")
        if verdict not in ("approve", "request-changes"):
            raise ValueError("review verdict must be 'approve' or 'request-changes'")
        task.review = dict(review)
        task.status = "done" if verdict == "approve" else "pending"
        return task

    def branch_review(self) -> dict:
        """Final branch review: only meaningful when every task is done."""
        unfinished = sorted(tid for tid, t in self.tasks.items()
                            if t.status != "done")
        return {"complete": not unfinished, "unfinished": unfinished,
                "tasks": len(self.tasks),
                "done": sum(1 for t in self.tasks.values() if t.status == "done")}

    def to_dict(self) -> dict:
        return {"tasks": [{"id": t.id, "title": t.title,
                           "depends_on": t.depends_on, "status": t.status,
                           "review": t.review} for t in self.tasks.values()],
                "frontier": [t.id for t in self.frontier()]}


# ------------------------------------------------------------------- hive
CRITICAL_KEYWORDS = ("destructive", "delete", "drop", "spend", "cost",
                     "payment", "scope", "conflict", "secret", "credential",
                     "production", "deploy")


def drain_inbox(inbox: list[dict]) -> dict:
    """Hive inbox-drain: an agent finishes only after draining its inbox.

    Returns {drained: [...ids in order...], remaining: [...]}. ``inbox``
    items are dicts with at least ``id``; items without an id are
    reported as remaining (never silently dropped).
    """
    drained: list[str] = []
    remaining: list[dict] = []
    for item in inbox or []:
        item_id = (item or {}).get("id")
        if item_id:
            drained.append(str(item_id))
        else:
            remaining.append(item)
    return {"drained": drained, "remaining": remaining,
            "finished": not remaining}


def escalate_critical_only(items: list[dict]) -> dict:
    """God-orchestrator escalation contract (the teams design).

    Routine items are resolved by the coordinator (``handled``);
    only items matching destructive / spend / scope / conflict /
    secret / production keywords escalate to the human tray.
    """
    handled: list[dict] = []
    escalated: list[dict] = []
    for item in items or []:
        text = f"{item.get('title', '')} {item.get('body', '')}".lower()
        if any(k in text for k in CRITICAL_KEYWORDS):
            escalated.append(item)
        else:
            handled.append(item)
    return {"handled": handled, "escalated": escalated}


# ------------------------------------------------------------ ask/gate nodes
@dataclass
class AskNode:
    """teams blocking ask: coordinator/worker question with a timeout."""

    id: str
    question: str
    timeout_s: float = 300.0
    answer: str | None = None

    def answer_question(self, answer: str) -> dict:
        if not (answer or "").strip():
            raise ValueError("ask answer must not be empty")
        self.answer = answer.strip()
        return {"id": self.id, "answered": True, "answer": self.answer}

    def to_dict(self) -> dict:
        return {"id": self.id, "question": self.question,
                "timeout_s": self.timeout_s, "answered": self.answer is not None,
                "answer": self.answer}


@dataclass
class GateNode:
    """teams decision gate: a DAG edge proceeds only on an explicit pass."""

    id: str
    rule: str  # human-readable rule, e.g. "human approves the plan"
    decision: str | None = None  # None | "pass" | "block"
    decided_by: str = ""  # "human" | "rule"

    def decide(self, decision: str, decided_by: str = "human") -> dict:
        if decision not in ("pass", "block"):
            raise ValueError("gate decision must be 'pass' or 'block'")
        if decided_by not in ("human", "rule"):
            raise ValueError("gate decided_by must be 'human' or 'rule'")
        self.decision = decision
        self.decided_by = decided_by
        return {"id": self.id, "decision": decision, "decided_by": decided_by}

    @property
    def open(self) -> bool:
        return self.decision == "pass"


def handoff_to_worktree(repo: str | Path, parent_dir: str | Path,
                        name: str, branch: str | None = None) -> dict:
    """teams ownership handoff: move work to a FRESH worktree + context.

    This is not a subagent call in the same context: the caller gets a
    new worktree path and must start a fresh context there. Raises
    WorktreeError (surfaced, not hidden) when git cannot create it.
    """
    from ..worktrees import create_worktree
    wt = create_worktree(repo, parent_dir, name, branch=branch)
    return {"worktree": str(wt.path), "branch": branch or "",
            "fresh_context_required": True,
            "detail": "Ownership moved: continue only in the new worktree "
                      "with a fresh context; the old context must not "
                      "write to the original checkout for this task."}


# --------------------------------------------------------- optimise from evals
def propose_from_eval(eval_before: dict, eval_after: dict,
                      change: dict) -> dict:
    """the eval proposer optimisation loop, proposal-only (never silently applied).

    ``eval_before``/``eval_after`` are {score, cases, passed} style
    summaries from a cassette/replay run; ``change`` describes the
    proposed model/prompt change. Returns the proposal with the eval
    delta as evidence and ``applied: False`` — application is a human
    act (Settings), never this function's side effect.
    """
    def _score(e: dict) -> float:
        # FIX31-BACKEND: a string cases count 500'd (float()
        # outside the try), and inf/nan scores produced a
        # nan delta that serialises as invalid JSON. Junk reads
        # as no score, like a missing one.
        import math

        def _finite(value: object) -> float | None:
            if isinstance(value, bool) or not isinstance(
                    value, (int, float, str)):
                return None
            try:
                number = float(value)
            except ValueError:
                return None
            return number if math.isfinite(number) else None

        score = _finite(e.get("score"))
        if score is not None:
            return score
        passed = _finite(e.get("passed"))
        cases = _finite(e.get("cases"))
        if passed is not None and cases:
            return passed / cases
        return 0.0

    before, after = _score(eval_before or {}), _score(eval_after or {})
    return {"applied": False,
            "change": dict(change or {}),
            "eval_before": dict(eval_before or {}),
            "eval_after": dict(eval_after or {}),
            "delta": after - before,
            "recommendation": ("adopt" if after > before else
                               "reject — no measured improvement"),
            "evidence": f"eval delta {after - before:+.3f} "
                        f"({before:.3f} -> {after:.3f})"}
