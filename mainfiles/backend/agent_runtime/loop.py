"""agent_runtime/loop.py — pi + the turn contract loop primitives (Batch 10).

Pure, dependency-light building blocks the existing ``run_agent`` loop
can adopt incrementally. Nothing here calls a model.

pi imports
----------
* :class:`SteeringQueue` — user messages injected mid-run. ``steer()``
  appends; ``drain()`` returns and clears them in order; ``abort()``
  sets a flag the loop checks between steps (abort semantics: the run
  stops at the next step boundary, it never kills a tool mid-call —
  a mid-call kill would leave files half-written).
* :func:`plan_tool_calls` — parallel by default; a call is sequential
  when it declares it reads another call's output (``reads`` lists the
  ids it depends on). Returns ordered groups; each group runs in
  parallel, groups run in order. A dependency on an unknown id is an
  error, never silently dropped (the turn contract no-substitution discipline).
* :func:`compact` / :class:`BranchStore` — compaction emits a structured
  summary plus the read/modified file lists, and a branch can be
  resumed later (session-tree navigation). Summaries are deterministic
  templates over the supplied transcript slice — no model call, so no
  invented content; the summary quotes only supplied text.

the turn contract imports
----------------
* :class:`TurnContract` — frozen at run start: ``required <= offered
  <= executable``. ``check(tool)`` returns ``("ok", ...)``,
  ``("unavailable", ...)`` (required but not offered/executable: stop
  and say so, never substitute another tool), or ``("denied", ...)``
  (offered but not executable: policy refusal). The frozen snapshot is
  a plain dict copy, so later registry changes cannot widen a turn.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field


# ---------------------------------------------------------------- steering
class SteeringQueue:
    """Mid-run user messages + abort flag (pi steering)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._messages: list[str] = []
        self._aborted = False
        self._abort_reason = ""

    # FIX30-BACKEND: size bound, not only count — 100 queued
    # messages of body-cap size retained ~800 MiB per queue.
    MAX_MESSAGE_CHARS = 8000

    def steer(self, message: str) -> dict:
        """Inject a user message into a running run. Returns its position."""
        text = (message or "").strip()
        if not text:
            raise ValueError("steering message must not be empty")
        if len(text) > self.MAX_MESSAGE_CHARS:
            raise ValueError(
                f"steering message is too long "
                f"({self.MAX_MESSAGE_CHARS} characters max)")
        with self._lock:
            if len(self._messages) >= 100:  # P5-C: bounded queue
                raise ValueError("steering queue is full (100 messages)")
            self._messages.append(text)
            return {"queued": len(self._messages), "message": text}

    def drain(self) -> list[str]:
        """Return queued steering messages in order and clear the queue."""
        with self._lock:
            out = list(self._messages)
            self._messages.clear()
            return out

    def pending(self) -> list[str]:
        with self._lock:
            return list(self._messages)

    def abort(self, reason: str = "") -> None:
        with self._lock:
            self._aborted = True
            # FIX30-BACKEND: retained + echoed; cap like other reasons.
            self._abort_reason = (reason or "aborted by user")[:500]

    @property
    def aborted(self) -> bool:
        with self._lock:
            return self._aborted

    @property
    def abort_reason(self) -> str:
        with self._lock:
            return self._abort_reason

    def check_abort(self) -> None:
        """Raise at a step boundary when aborted (loop checks this)."""
        if self.aborted:
            raise RunAborted(self.abort_reason)


class RunAborted(RuntimeError):
    """Raised at a step boundary when the user aborted the run."""


# ------------------------------------------------------- tool-call planning
@dataclass
class PlannedCall:
    """One model tool call with its dependency declaration."""

    id: str
    name: str
    args: dict = field(default_factory=dict)
    reads: list[str] = field(default_factory=list)  # ids this call reads

    @property
    def sequential(self) -> bool:
        return bool(self.reads)


def plan_tool_calls(calls: list[dict | PlannedCall]) -> list[list[PlannedCall]]:
    """Group tool calls into parallel groups honouring ``reads`` edges.

    * No ``reads`` -> every call lands in the first group (parallel).
    * A call with ``reads`` lands in a later group than every call it
      reads (sequential when a tool declares it reads another's output).
    * Duplicate ids or a dependency on an unknown id raise ValueError
      (never silently dropped); a dependency cycle raises ValueError.

    Returns a list of groups; groups run in order, calls inside one
    group may run in parallel.
    """
    planned: list[PlannedCall] = []
    seen: set[str] = set()
    for raw in calls or []:
        if isinstance(raw, PlannedCall):
            call = raw
        elif isinstance(raw, dict):
            # P20-AUTO-AGENT: reads as one id string is one dependency,
            # not one per character; malformed shapes refuse plainly.
            raw_reads = raw.get("reads")
            if raw_reads is None:
                reads = []
            elif isinstance(raw_reads, str):
                reads = [raw_reads]
            elif isinstance(raw_reads, (list, tuple)):
                reads = [str(r) for r in raw_reads]
            else:
                raise ValueError(  # noqa: TRY004 — planner refusal type
                    "tool call reads must be a list of call ids")
            raw_args = raw.get("args") or {}
            if not isinstance(raw_args, dict):
                raise ValueError("tool call args must be an object")
            call = PlannedCall(
                id=str(raw.get("id", "")),
                name=str(raw.get("name", "")),
                args=dict(raw_args),
                reads=reads,
            )
        else:
            raise ValueError(  # noqa: TRY004 — planner refusal type
                "tool calls must be objects with id, name and args")
        if not call.id:
            raise ValueError("tool call without an id cannot be planned")
        if call.id in seen:
            raise ValueError(f"duplicate tool call id: {call.id!r}")
        seen.add(call.id)
        planned.append(call)
    by_id = {c.id: c for c in planned}
    for call in planned:
        for dep in call.reads:
            if dep not in by_id:
                raise ValueError(
                    f"tool call {call.id!r} reads unknown call {dep!r}: "
                    "refusing to run with a dropped dependency")
            if dep == call.id:
                raise ValueError(f"tool call {call.id!r} reads itself")
    # Longest-path layering (Kahn): layer = 1 + max(layer of deps).
    # FIX25-BE: iterative — recursive depth() hit RecursionError on
    # a long reads-chain instead of planning it (or refusing a cycle
    # plainly); the route only translates ValueError.
    layer: dict[str, int] = {}
    indegree = {c.id: len(c.reads) for c in planned}
    dependents: dict[str, list[str]] = {c.id: [] for c in planned}
    for call in planned:
        for dep in call.reads:
            dependents[dep].append(call.id)
    level = [c.id for c in planned if indegree[c.id] == 0]
    depth_no = 1
    while level:
        nxt: list[str] = []
        for call_id in level:
            layer[call_id] = depth_no
            for child in dependents[call_id]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    nxt.append(child)
        level = nxt
        depth_no += 1
    if len(layer) != len(planned):
        stuck = next(c.id for c in planned if c.id not in layer)
        raise ValueError(f"tool-call dependency cycle involving {stuck!r}")
    groups: dict[int, list[PlannedCall]] = {}
    for call in planned:
        groups.setdefault(layer[call.id], []).append(call)
    return [groups[k] for k in sorted(groups)]


def independent_calls(calls: list[dict | PlannedCall],
                      blocked_ids: set[str]) -> list[PlannedCall]:
    """Calls that may proceed while ``blocked_ids`` wait (async approval).

    A call is independent when neither it nor anything it reads is
    blocked. Used by the async approval channel: the run continues with
    exactly these calls while a risky call waits in the tray.
    """
    # P20-AUTO-AGENT: same weak-shape normalisation as the planner;
    # a malformed entry is treated as blocked, never crashes the run
    # and never proceeds while its dependencies are unknown.
    planned = []
    for c in calls or []:
        if isinstance(c, PlannedCall):
            # Same weak-shape normalisation for a directly-built call:
            # reads as one string is one dependency, anything else
            # unusable is blocked, never iterated per character.
            raw = c.reads
            if raw is None:
                reads = []
            elif isinstance(raw, str):
                reads = [raw]
            elif isinstance(raw, (list, tuple)):
                reads = [str(r) for r in raw]
            else:
                reads = ["\0blocked"]
            planned.append(PlannedCall(
                id=str(c.id or ""), name=str(c.name or ""),
                args=dict(c.args) if isinstance(c.args, dict) else {},
                reads=reads))
        elif isinstance(c, dict):
            raw_reads = c.get("reads")
            reads = [raw_reads] if isinstance(raw_reads, str) else \
                [str(r) for r in raw_reads] \
                if isinstance(raw_reads, (list, tuple)) else []
            raw_args = c.get("args") or {}
            planned.append(PlannedCall(
                id=str(c.get("id", "")), name=str(c.get("name", "")),
                args=dict(raw_args) if isinstance(raw_args, dict) else {},
                reads=reads))
        else:
            planned.append(PlannedCall(id="", name="", reads=["\0blocked"]))
    blocked = set(blocked_ids or set())
    blocked |= _unsatisfiable_ids(planned, blocked)
    # Transitive: a call reading a blocked call is itself blocked.
    changed = True
    while changed:
        changed = False
        for call in planned:
            if call.id not in blocked and any(d in blocked for d in call.reads):
                blocked.add(call.id)
                changed = True
    return [c for c in planned if c.id not in blocked]


def _unsatisfiable_ids(planned: list[PlannedCall],
                       blocked: set[str]) -> set[str]:
    """Ids whose declared dependency can never be satisfied.

    P21-AUTO-AGENT: unknown id, self-read, or a dependency cycle is
    blocked, not independent — proceeding would run a call whose
    declared input cannot arrive (the planner refuses these shapes
    outright; the approval-wait path must be at least as careful).
    Cycle members are found by pruning calls whose dependencies are
    all satisfiable; whatever remains is in or downstream of a cycle
    (or downstream of an already-blocked call).
    """
    known_ids = {c.id for c in planned if c.id}
    bad = {c.id for c in planned
           if not c.id or any(d not in known_ids or d == c.id
                              for d in c.reads)}
    satisfiable: set[str] = set()
    remaining = [c for c in planned
                 if c.id not in blocked and c.id not in bad]
    progressed = True
    while progressed:
        progressed = False
        still = []
        for call in remaining:
            if all(d in satisfiable for d in call.reads):
                satisfiable.add(call.id)
                progressed = True
            else:
                still.append(call)
        remaining = still
    return bad | {c.id for c in remaining}


# ------------------------------------------------------------ turn contract
@dataclass
class TurnContract:
    """Frozen per-turn tool contract (the turn contract AGENT_TURN_CONTRACT).

    Invariant enforced at construction: required <= offered <=
    executable. ``offered`` is what the turn may use; ``executable``
    is what the runtime can actually run (tool exists + policy allows).
    """

    required: list[str] = field(default_factory=list)
    offered: list[str] = field(default_factory=list)
    executable: list[str] = field(default_factory=list)
    tool_schemas: dict[str, dict] = field(default_factory=dict)  # frozen copies

    def __post_init__(self) -> None:
        self.required = list(self.required)
        self.offered = list(self.offered)
        self.executable = list(self.executable)
        self.tool_schemas = {k: dict(v) for k, v in (self.tool_schemas or {}).items()}
        req, off, exe = set(self.required), set(self.offered), set(self.executable)
        if not req <= off:
            raise ValueError(
                f"contract violated at freeze: required not subset of offered: "
                f"{sorted(req - off)}")
        if not off <= exe:
            raise ValueError(
                f"contract violated at freeze: offered not subset of executable: "
                f"{sorted(off - exe)}")

    def check(self, tool: str) -> tuple[str, str]:
        """Return (status, detail) for one tool call in this turn.

        * ``ok`` — the tool is offered and executable.
        * ``unavailable`` — required by the task but not in the frozen
          set: the run must STOP and say so, never substitute.
        * ``denied`` — not offered/executable in this turn.
        """
        if tool in self.executable and tool in self.offered:
            return "ok", ""
        if tool in self.required:
            return ("unavailable",
                    f"Tool {tool!r} is required by this task but is not "
                    "available in this turn's frozen tool set; refusing to "
                    "substitute a different tool.")
        return "denied", f"Tool {tool!r} is not offered in this turn."

    def to_dict(self) -> dict:
        return {"required": self.required, "offered": self.offered,
                "executable": self.executable,
                "tools": sorted(self.tool_schemas)}


# ---------------------------------------------------------------- compaction
_STOPWORDS = {"the", "and", "for", "with", "this", "that", "from", "into",
              "your", "you", "are", "was", "were", "have", "has", "will",
              "about", "after", "before", "when", "what", "which", "then"}


@dataclass
class CompactionSummary:
    """Structured compaction output (pi branch summarisation)."""

    branch_id: str
    parent_branch_id: str | None
    summary: str
    read_files: list[str] = field(default_factory=list)
    modified_files: list[str] = field(default_factory=list)
    message_count: int = 0
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {"branch_id": self.branch_id,
                "parent_branch_id": self.parent_branch_id,
                "summary": self.summary,
                "read_files": self.read_files,
                "modified_files": self.modified_files,
                "message_count": self.message_count,
                "created_at": self.created_at}


def compact(messages: list[dict], read_files: list[str] | None = None,
            modified_files: list[str] | None = None,
            parent_branch_id: str | None = None,
            max_chars: int = 2000) -> CompactionSummary:
    """Compact a transcript slice into a structured, quotable summary.

    Deterministic and honest: the summary lists the task (first user
    message, truncated), the last assistant conclusion (truncated), and
    counts — it never invents outcomes. File lists are deduplicated,
    sorted, and capped at 200 entries each.
    """
    # FIX31-BACKEND: one pass keeping only the first user text
    # and last assistant text (each truncated before retention) —
    # the old shape stringified every message whole, so a
    # body-cap transcript was copied several times on the loop.
    # Non-text content is named, never repr'd whole. A junk
    # max_chars degrades to the default instead of crashing.
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) \
            or max_chars < 0:
        max_chars = 2000
    total = user_count = asst_count = tool_msgs = 0
    task = conclusion = None
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        total += 1
        role = message.get("role")
        if role == "tool":
            tool_msgs += 1
            continue
        if role not in ("user", "assistant"):
            continue
        content = message.get("content", "")
        text = content if isinstance(content, str) else (
            "" if content is None else "(non-text content)")
        if role == "user":
            user_count += 1
            if task is None:
                task = text[:300]
        elif text.strip():
            asst_count += 1
            conclusion = text[:300]
    task = task if task is not None else "(no user task recorded)"
    conclusion = conclusion if conclusion is not None \
        else "(no conclusion yet)"
    summary = (
        f"Task: {task}\n"
        f"Messages compacted: {total} "
        f"({user_count} user, {asst_count} assistant, {tool_msgs} tool)\n"
        f"Files read: {len(read_files or [])}; files modified: {len(modified_files or [])}\n"
        f"Latest conclusion: {conclusion}"
    )[:max_chars]
    # FIX30-BACKEND: cap each retained name too — 200 entries of
    # unbounded length x 256 branches was body-cap sized memory.
    def _names(values) -> list[str]:
        return sorted({str(v)[:512] for v in (values or [])})[:200]

    return CompactionSummary(
        branch_id=f"br-{uuid.uuid4().hex[:12]}",
        parent_branch_id=parent_branch_id,
        summary=summary,
        read_files=_names(read_files),
        modified_files=_names(modified_files),
        message_count=total)


class BranchStore:
    """In-memory session tree: compactions keyed by branch id.

    A branch resumes by id; resuming from a compaction creates a child
    branch whose parent is the resumed one (session-tree navigation).
    This store is intentionally in-memory for a single run — durable
    session persistence stays with the existing Runs centre.
    """

    MAX_BRANCHES = 256  # P5-C: bounded in-memory store, oldest evicted

    def __init__(self) -> None:
        self._branches: dict[str, CompactionSummary] = {}
        self._owners: dict[str, str | None] = {}
        # FIX30-BACKEND: save/resume/list can run on different
        # threads (route + worker); eviction racing a list/resume
        # could KeyError or resurrect an evicted owner row.
        self._lock = threading.Lock()

    def _evict(self) -> None:
        while len(self._branches) > self.MAX_BRANCHES:
            oldest = next(iter(self._branches))
            del self._branches[oldest]
            self._owners.pop(oldest, None)

    def save(self, summary: CompactionSummary,
             owner_id: str | None = None) -> CompactionSummary:
        with self._lock:
            self._branches[summary.branch_id] = summary
            self._owners[summary.branch_id] = owner_id
            self._evict()
        return summary

    def get(self, branch_id: str) -> CompactionSummary | None:
        with self._lock:
            return self._branches.get(branch_id)

    def list_branches(self, owner_id: str | None = None,
                      *, filter_owner: bool = False) -> list[dict]:
        """Branches, optionally only ``owner_id``'s (P5-C: the API
        always filters, so one account never lists another's
        compaction summaries)."""
        with self._lock:
            return [b.to_dict() for bid, b in self._branches.items()
                    if not filter_owner or self._owners.get(bid) == owner_id]

    def resume(self, branch_id: str, new_messages: list[dict] | None = None,  # noqa: PLR0913
               read_files: list[str] | None = None,
               modified_files: list[str] | None = None,
               owner_id: str | None = None, 
               *, filter_owner: bool = False) -> CompactionSummary:
        """Resume a branch: compact new messages as its child branch.
        With ``filter_owner``, another account's branch is unknown."""
        with self._lock:
            parent = self._branches.get(branch_id)
            parent_owner = self._owners.get(branch_id)
        if parent is None or (filter_owner and parent_owner != owner_id):
            raise ValueError(f"unknown branch: {branch_id!r}")
        merged_read = list(parent.read_files) + list(read_files or [])
        merged_mod = list(parent.modified_files) + list(modified_files or [])
        child = compact(new_messages or [], read_files=merged_read,
                        modified_files=merged_mod, parent_branch_id=branch_id)
        # FIX30-BACKEND: the parent summary was prepended whole, so
        # each resume grew the summary by ~2k without bound (and
        # every list/response carried it). Keep a bounded parent
        # excerpt; the child's own summary stays whole.
        parent_excerpt = parent.summary[:1500]
        child.summary = (f"Resumed from branch {branch_id}.\n"
                         f"Parent summary:\n{parent_excerpt}\n---\n"
                         f"{child.summary}")[:4000]
        with self._lock:
            self._branches[child.branch_id] = child
            self._owners[child.branch_id] = parent_owner
            self._evict()
        return child
