"""agent_runtime/lifecycle.py — the agent-run lifecycle (Phase 3, batch P3-4).

Pure, dependency-light core: no model calls, no I/O. The ideas are
adapted from two MIT-licensed sources (credited in the batch record,
never named in the product):

* a seven-stage development workflow — clarify the goal, design, plan,
  build with subagents, test-first, review, finish — adopted here as
  Sangam's native run lifecycle;
* a "reuse before you write" ladder plus review/audit commands and a
  cost/reuse band — adapted here as the reuse-first prompt section, the
  review/audit run modes, and the per-run band.

The stage machine enforces the shape; the caller (``code_agent``)
supplies the model turns. Stages are skippable and configurable per
run, and plain turns never touch this module.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

# --------------------------------------------------------------------------
# Stages
# --------------------------------------------------------------------------

STAGE_IDS = ("clarify", "design", "plan", "build", "test", "review", "finish")

_STAGE_TITLES = {
    "clarify": "Clarify",
    "design": "Design",
    "plan": "Plan",
    "build": "Build",
    "test": "Test",
    "review": "Review",
    "finish": "Finish",
}

_STAGE_DESCRIPTIONS = {
    "clarify": "Restate the goal in your own words and ask until it is confirmed.",
    "design": "Write the design: components, data flow, key decisions and trade-offs.",
    "plan": "Break the design into bite-sized tasks with exact file paths and verification steps.",
    "build": "Implement the plan task by task, reusing existing code first.",
    "test": "Test-first: a failing test, then the implementation that makes it pass.",
    "review": "Review the work against the plan; critical issues block finishing.",
    "finish": "Verify the tests, summarise what changed, and state the next options.",
}

_STAGE_GUIDANCE = {
    "clarify": (
        "Stage: Clarify. Restate the goal in your own words, list what is "
        "still unclear, and ask the questions that resolve it. Do not write "
        "code yet. End your reply with a short 'Stage output:' summary of "
        "the confirmed goal."
    ),
    "design": (
        "Stage: Design. Write the design for the confirmed goal: the "
        "components involved, the data flow, the key decisions and their "
        "trade-offs. Keep it short and concrete. End your reply with a "
        "short 'Stage output:' summary of the design."
    ),
    "plan": (
        "Stage: Plan. Break the design into bite-sized tasks (each about "
        "2-5 minutes of work). Every task names the exact file paths it "
        "touches and the verification step that proves it done. "
        # P18-PLAN: the plan is parsed into annotatable steps for the
        # build-stage gate, so ask for the exact shape the parser
        # prefers (same contract as code-agent plan mode, P17-PLAN).
        "End your reply with a '## Plan' heading followed by the tasks "
        "as a numbered list, one task per line. The user may review, "
        "edit, comment on, or skip individual tasks at the gate before "
        "the build stage. Then a short 'Stage output:' summary."
    ),
    "build": (
        "Stage: Build. Implement the plan task by task with the code tools, "
        "reusing existing code first (see the reuse-first rules). Make "
        "small, verifiable changes and run the checks after each edit. End "
        "your reply with a 'Stage output:' summary of what changed."
    ),
    "test": (
        "Stage: Test (test-first). Write a failing test FIRST (RED), then "
        "implement until it passes (GREEN), then refactor. Show the test "
        "evidence. End your reply with a 'Stage output:' summary of the "
        "test evidence."
    ),
    "review": (
        "Stage: Review. Review the work against the plan: read the code the "
        "change touches, not just the diff. List issues by severity "
        "(critical / major / minor); each issue states what the code does, "
        "what goes wrong, the fix, and what happens if it is skipped. "
        "Critical issues block finishing. End your reply with a "
        "'Stage output:' verdict and the issue list."
    ),
    "finish": (
        "Stage: Finish. Verify the tests pass, summarise what changed and "
        "how it was verified, and state the options for what happens next "
        "(merge / keep / discard). End your reply with a 'Stage output:' "
        "final summary."
    ),
}

# Reuse-first ladder (adapted, Sangam's own words): before writing code,
# stop at the first rung that holds. It never cuts validation, error
# handling, security, or accessibility.
REUSE_FIRST = """Reuse-first: before you write code, stop at the first rung that holds.
1. Does this need to exist at all? Say no when the goal is already met.
2. Is it already in this codebase? Use the existing code, helper, or pattern.
3. Is it in the standard library? Use that instead of writing your own.
4. Is it a native platform feature? Use the platform, not a workaround.
5. Is it in an installed dependency? Use the dependency.
6. Can it be one line? Write the one line, not a helper.
7. Only then write the minimum that works — and add one small test if it has logic.
Be lazy about the solution, never about reading: always inspect the
existing code first. The ladder never cuts validation, error handling,
security, or accessibility. Mark a deliberate shortcut with a
`shortcut:` comment so it is easy to find later. End every reply with
what you skipped, what you did not check, and the risks."""

# Review / audit prompt builders (adapted, Sangam's own words).
REVIEW_SYSTEM = """You are Sangam's Code Reviewer. Review a change the way the
senior engineer who gets paged for it would: read the code the change
touches, not just the diff. Understand what the code does before judging it.

For every finding state: what the code does, what goes wrong, the fix,
and what happens if it is skipped. Rank findings by severity —
critical, major, minor — most important first. A critical finding blocks
the change: say so plainly. Never invent a problem the code does not
have, and never approve a change you have not actually read. End with
a verdict: approve, approve with fixes, or block, and why."""

AUDIT_SYSTEM = """You are Sangam's Code Auditor. Audit the whole workspace the
way the senior engineer who gets paged for it would: read the code,
not just file names. Understand what each part does before judging it.

For every finding state: what the code does, what goes wrong, the fix,
and what happens if it is skipped. Rank findings most-important-first
across the whole workspace; a critical finding is stated first and
plainly. Cover correctness, security, wasted or duplicated code, and
missing tests. Never invent a problem the code does not have. End with
a short verdict: the three most important actions, in order."""

# Tool names the band treats as reuse-seeking (looking before writing).
REUSE_SEEKING_TOOLS = ("read_file", "list_files", "code_map")
WRITE_TOOLS = ("write_file", "edit_file")
TEST_TOOLS = ("run_bash", "execute_code")

_STAGE_OUTPUT_CAP = 2000


def stage_title(stage_id: str) -> str:
    """Human title for a stage id (unknown ids pass through unchanged)."""
    return _STAGE_TITLES.get(stage_id, stage_id)


def stage_prompt(stage_id: str) -> str:
    """Stage guidance text for the model turn running this stage."""
    if stage_id not in _STAGE_GUIDANCE:
        raise ValueError(f"unknown lifecycle stage: {stage_id!r}")
    return _STAGE_GUIDANCE[stage_id]


def extract_stage_output(text: str) -> str:
    """Pull the stage's recorded output out of a model reply.

    The text after a ``Stage output:`` marker when the model wrote one,
    else the whole reply — always truncated to the cap. An empty reply
    records as "(no output recorded)", never as a silent blank.
    """
    raw = (text or "").strip()
    if not raw:
        return "(no output recorded)"
    marker = re.search(r"stage output:\s*", raw, re.IGNORECASE)
    if marker:
        raw = raw[marker.end():].strip() or raw
    return raw[:_STAGE_OUTPUT_CAP]


# --------------------------------------------------------------------------
# State machine
# --------------------------------------------------------------------------

@dataclass
class StageState:
    """One stage's recorded state on a run."""

    id: str
    status: str = "pending"  # pending | active | done | skipped
    output: str = ""
    skip_reason: str = ""
    started_at: float | None = None
    finished_at: float | None = None

    def to_dict(self) -> dict:
        return {"id": self.id, "title": stage_title(self.id),
                "description": _STAGE_DESCRIPTIONS.get(self.id, ""),
                "status": self.status, "output": self.output,
                "skip_reason": self.skip_reason,
                "started_at": self.started_at, "finished_at": self.finished_at}


class RunLifecycle:
    """The run lifecycle: seven ordered stages, skippable per run.

    Invariants: stages run in order; a stage completes only from
    ``active``; ``finish`` (the last stage) requires every non-skipped
    stage done; a completed or skipped stage never re-opens. ``skip``
    is always allowed — the lifecycle is guidance, not a trap.
    """

    def __init__(self, skip_stages: list[str] | None = None) -> None:
        unknown = sorted(set(skip_stages or []) - set(STAGE_IDS))
        if unknown:
            raise ValueError(f"unknown lifecycle stages to skip: {unknown}")
        self.skip_requested: set[str] = set(skip_stages or [])
        self.stages: list[StageState] = [StageState(id=s) for s in STAGE_IDS]
        self.started = False
        self.created_at = time.time()

    # -- queries ---------------------------------------------------------
    def by_id(self, stage_id: str) -> StageState:
        for stage in self.stages:
            if stage.id == stage_id:
                return stage
        raise ValueError(f"unknown lifecycle stage: {stage_id!r}")

    @property
    def current(self) -> StageState | None:
        """The active stage, or the next pending one, or None when done."""
        for stage in self.stages:
            if stage.status == "active":
                return stage
        for stage in self.stages:
            if stage.status == "pending":
                return stage
        return None

    @property
    def done(self) -> bool:
        return all(s.status in ("done", "skipped") for s in self.stages)

    @property
    def progress(self) -> float:
        """Fraction of stages resolved (done or skipped), 0.0 .. 1.0."""
        resolved = sum(1 for s in self.stages if s.status in ("done", "skipped"))
        return resolved / len(self.stages)

    # -- transitions -----------------------------------------------------
    def start(self) -> StageState:
        """Begin the run: activate the first non-skipped stage.

        Requested skips are applied up front so the first visible stage
        is the first real one; skipped stages are recorded with their
        reason instead of silently vanishing.
        """
        if self.started:
            raise ValueError("lifecycle already started")
        self.started = True
        for stage in self.stages:
            if stage.id in self.skip_requested:
                stage.status = "skipped"
                stage.skip_reason = "skipped for this run"
                stage.finished_at = time.time()
        first = self.current
        if first is None:
            raise ValueError("lifecycle has no stages to run: all skipped")
        first.status = "active"
        first.started_at = time.time()
        return first

    def complete_stage(self, stage_id: str, output: str) -> StageState:
        """Record a stage's output and advance to the next pending stage."""
        stage = self.by_id(stage_id)
        if stage.status != "active":
            raise ValueError(
                f"cannot complete stage {stage_id!r} in status {stage.status!r}")
        stage.output = extract_stage_output(output)
        stage.status = "done"
        stage.finished_at = time.time()
        nxt = self.current
        if nxt is not None and nxt.status == "pending":
            nxt.status = "active"
            nxt.started_at = time.time()
        return stage

    def skip_stage(self, stage_id: str, reason: str = "") -> StageState:
        """Skip a stage mid-run (recorded, never silent).

        Skipping the active stage activates the next pending one.
        Skipping a pending stage just marks it; skipping a resolved
        stage is an error.
        """
        stage = self.by_id(stage_id)
        if stage.status in ("done", "skipped"):
            raise ValueError(
                f"cannot skip stage {stage_id!r} in status {stage.status!r}")
        was_active = stage.status == "active"
        stage.status = "skipped"
        stage.skip_reason = (reason or "skipped for this run").strip()
        stage.finished_at = time.time()
        if was_active:
            nxt = self.current
            if nxt is not None and nxt.status == "pending":
                nxt.status = "active"
                nxt.started_at = time.time()
        return stage

    def finish(self) -> dict:
        """Close the run: only legal when every stage is resolved."""
        unresolved = [s.id for s in self.stages if s.status not in ("done", "skipped")]
        if unresolved:
            raise ValueError(
                f"cannot finish lifecycle with unresolved stages: {unresolved}")
        return self.to_dict()

    def to_dict(self) -> dict:
        return {"stages": [s.to_dict() for s in self.stages],
                "progress": self.progress,
                "done": self.done,
                "current": self.current.id if self.current else None}


# --------------------------------------------------------------------------
# Cost / reuse band
# --------------------------------------------------------------------------

def compute_run_band(steps: list[dict] | None, tokens: int = 0,
                     cost_usd: float = 0.0,
                     agent_time_s: float | None = None) -> dict:
    """Build the per-run band: cost, tokens, agent time, reuse, tests.

    All inputs are recorded facts, never estimates: tokens/cost come
    from the run's usage snapshot, agent time from the live record (or
    None when it was not recorded). ``reuse_rate`` is the share of
    written files the run demonstrably reused — a file it read first,
    or one it edited (editing implies the file already existed) —
    versus files it created without reading first. A blind write to an
    existing file counts as new: the band is conservative by design,
    and reports None when the run wrote no files at all.
    ``test_status`` is ``unknown`` unless a test command's result reads
    unambiguously as passed or failed.
    """
    steps = list(steps or [])
    reuse_seeking = 0
    read_paths: set[str] = set()
    created_paths: set[str] = set()
    existing_written: set[str] = set()
    new_written: set[str] = set()
    test_status = "unknown"
    for step in steps:
        step = step or {}
        kind = step.get("kind")
        tool = str(step.get("tool") or "")
        if kind == "test_gate":
            # Phase 4 P4-E3: the gate's own verdict is the
            # authoritative test evidence (see _test_status_from_gate).
            test_status = _test_status_from_gate(step, test_status)
            continue
        if kind != "tool_call" and kind != "tool_result":
            continue
        if kind == "tool_call" and tool in REUSE_SEEKING_TOOLS:
            reuse_seeking += 1
        if kind == "tool_call" and tool in WRITE_TOOLS:
            path = _step_path(step)
            if not path:
                continue
            if path in created_paths:
                pass  # re-write of a file this run created: still new
            elif tool == "edit_file" or path in read_paths:
                existing_written.add(path)
            else:
                new_written.add(path)
                created_paths.add(path)
        if kind == "tool_call" and tool == "read_file":
            path = _step_path(step)
            if path:
                read_paths.add(path)
        if kind == "tool_result" and tool in TEST_TOOLS:
            test_status = _test_status_from(str(step.get("content") or ""),
                                            test_status)
    written = existing_written | new_written
    reuse_rate = (len(existing_written) / len(written)) if written else None
    return {
        "cost_usd": max(0.0, float(cost_usd or 0.0)),
        "tokens": max(0, int(tokens or 0)),
        "agent_time_s": (None if agent_time_s is None
                         else max(0.0, float(agent_time_s))),
        "reuse_rate": reuse_rate,
        "reuse_seeking_calls": reuse_seeking,
        "files_written": len(written),
        "files_reused": len(existing_written),
        "test_status": test_status,
    }


def _step_path(step: dict) -> str:
    """The ``path`` argument of a recorded tool step, either shape.

    Stored steps carry ``tool_args`` when the recorder had them; older
    steps carry only the rendered call text
    (``write_file({"path": ...})``) in ``content``.
    """
    args = step.get("tool_args") or {}
    if isinstance(args, dict) and args.get("path"):
        return str(args["path"])
    match = re.search(r'"path"\s*:\s*"([^"]+)"', str(step.get("content") or ""))
    return match.group(1) if match else ""


def _test_status_from_gate(step: dict, current: str) -> str:
    """Fold one test_gate step into the run's test status.

    Phase 4 P4-E3: a recorded "passed" / "failed" gate verdict is
    authoritative and beats the conservative tool-result parse; an
    "untested" / "error" gate never upgrades "unknown" to a guessed
    verdict. The last gate verdict wins (a failed first attempt
    fixed by the second reads as passed).
    """
    args = step.get("tool_args") or {}
    gate_status = str(args.get("status") or "")
    if gate_status in ("passed", "failed"):
        return gate_status
    return current


def _test_status_from(content: str, current: str) -> str:
    """Fold one tool result into the run's test status (conservative).

    Only unambiguous signals move the status: a failing summary
    ("N failed" with N > 0, "test failure", a FAILED summary line) or a
    passing one ("N passed" with N > 0, "all tests passed"). A failure
    dominates: a result naming both passed and failed counts is failed.
    "0 failed" is a pass signal only via the passed pattern, never a
    fail signal. Anything else leaves the status as it was — an
    ambiguous result is reported as unknown, never guessed.
    """
    text = (content or "").lower()
    failed = re.search(r"\b(\d+)\s+failed\b", text)
    if (failed and int(failed.group(1)) > 0) or "test failure" in text:
        return "failed"
    if re.search(r"(^|\n)\s*failed\b", text):
        return "failed"
    passed = re.search(r"\b(\d+)\s+passed\b", text)
    if (passed and int(passed.group(1)) > 0) or "all tests passed" in text:
        return "passed"
    return current
