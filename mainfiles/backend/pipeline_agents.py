"""
pipeline_agents.py — real per-task agent runs for the engineering pipeline.

Path taken (per the Wave-1 brief): the EXISTING agent-runner interface
``code_agent.run_agent`` — the generalized loop that ``run_code_agent``
wraps. ``run_code_agent`` itself is NOT used here because it hard-codes
the default approval gates (write/edit/bash block on a user approval
that never arrives in a pipeline run); the pipeline's explicit stage
advances are the ask-before-act pause points, so the run is invoked
with ``require_approval=[]`` and the code-agent toolset + TDD system
text. No synthesis shortcut: if the agent run fails, the ledger row
records the error and test_passed=False — it never invents output.

Diff discipline: before the run, the current content of the task's
target files is snapshotted; after the run, a real unified diff
(line_diff) is computed per changed/created file, plus any further files
the agent touched via write_file/edit_file tool calls. BASE/HEAD refs
in the review package are hashes of the pre-run snapshot and the
post-run diff — scoped to the task's files, never a repo-wide git diff
(other workers share this checkout, so a repo-wide diff would attribute
their changes to this pipeline).
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# P28-PERF: line_diff, not difflib — workspace files are read whole
# for the snapshot diff and difflib is quadratic on alternating
# edits (7.0 s CPU measured at 8k lines); small diffs stay
# byte-identical to difflib.
from .line_diff import unified_diff
from .python_child import no_window_kwargs


@dataclass
class TaskAgentResult:
    task_id: str
    diff: str = ""
    answer: str = ""
    error: str = ""
    tool_steps: list[dict] = field(default_factory=list)
    touched_files: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.error


def build_diff_from_snapshots(before: dict[str, str | None],
                              after: dict[str, str | None]) -> str:
    """Unified diff over snapshotted files. None = file did not exist."""
    chunks = []
    for path in sorted(set(before) | set(after)):
        old = before.get(path)
        new = after.get(path)
        if old == new:
            continue
        old_lines = (old or "").splitlines(keepends=True)
        new_lines = (new or "").splitlines(keepends=True)
        diff = "".join(unified_diff(
            old_lines, new_lines,
            fromfile=f"a/{path}", tofile=f"b/{path}"))
        if diff:
            chunks.append(diff)
    return "\n".join(chunks)


def _workspace_root() -> Path:
    from .config import settings
    return Path(settings.WORKSPACE_ROOT).resolve()


def _read_workspace(path: str) -> str | None:
    root = _workspace_root()
    target = (root / path).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None
    if not target.is_file():
        return None
    try:
        return target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


async def run_task_agent(task_id: str, brief: str, model_id: str, db: Any,
                         files: list[str] | None = None,
                         fresh_context: bool = False,
                         user_id: str | None = None) -> TaskAgentResult:
    """Run a REAL code-agent run for one task. Returns its diff.

    fresh_context (fix rounds 4-5): the brief carries no prior-run
    transcript — only the task, the review findings are the caller's
    responsibility to include in the brief, and no step history is
    reused, because each call builds a fresh message list anyway.
    """
    from .code_agent import CODE_AGENT_SYSTEM, CODE_AGENT_TOOLS, run_agent

    files = list(files or [])
    before = {f: _read_workspace(f) for f in files}
    touched: list[str] = []
    steps: list[dict] = []
    answer = ""
    error = ""
    try:
        extra = (
            "TDD MODE (enforced, not a suggestion): write a failing test "
            "FIRST (RED), then implement until it passes (GREEN), then "
            "refactor. Show test evidence in your final answer.")
        if fresh_context:
            extra += (" This is a fresh-context fix round: do not rely on "
                      "any prior run's transcript; work from this brief alone.")
        # RAA-F+G judge F1: unattended run — clear any
        # inherited owner-session tool context.
        from .auth import unattended_tool_context

        with unattended_tool_context():
            async for step in run_agent(
                brief, model_id, db,
                user_id=user_id,
                tool_names=CODE_AGENT_TOOLS,
                system_prompt=CODE_AGENT_SYSTEM,
                max_iterations=12,
                extra_system=extra,
                require_approval=[],
            ):
                steps.append({"kind": step.kind, "content": step.content,
                              "tool": step.tool_name, "args": step.tool_args})
                if step.kind in ("answer", "done") and step.content:
                    answer = step.content
                if step.kind == "error":
                    error = step.content
                if step.kind == "tool_call" and step.tool_name in (
                        "write_file", "edit_file"):
                    p = (step.tool_args or {}).get("path")
                    if p and p not in touched:
                        touched.append(p)
    except Exception as exc:  # noqa: BLE001 — recorded, never synthesized
        error = f"agent run failed: {exc}"
    watched = sorted(set(files) | set(touched))
    after = {f: _read_workspace(f) for f in watched}
    for f in watched:
        if f not in before:
            before[f] = None
    diff = build_diff_from_snapshots(before, after)
    return TaskAgentResult(task_id=task_id, diff=diff, answer=answer,
                           error=error, tool_steps=steps,
                           touched_files=watched)


_DRIVE_PATH_RE = re.compile(r"(?:^|[\s\"'])[A-Za-z]:[\\/]")


def split_test_command(command: str,
                       windows: bool | None = None) -> list[str]:
    """Split a recorded test command into argv (no shell).

    P43-AUTO-AGENT Windows trap: POSIX ``shlex.split`` eats
    backslashes, so ``python C:\\Users\\me\\test_x.py`` became
    ``C:Usersmetest_x.py`` and the check could never run on the
    user's Windows laptop. Windows splitting keeps backslashes
    and only strips the surrounding quotes of a quoted path. A
    drive-letter path counts as Windows on any host (the command
    was recorded for the machine that runs it); ordinary POSIX
    quoting is unchanged.
    """
    if windows is None:
        windows = os.name == "nt" or bool(_DRIVE_PATH_RE.search(command))
    if not windows:
        return shlex.split(command)
    argv = []
    for raw in shlex.split(command, posix=False):
        token = raw[1:-1] if len(raw) >= 2 and raw[0] == raw[-1] \
            and raw[0] in "\"'" else raw
        argv.append(token)
    return argv


def run_tests(command: str, timeout: int = 300) -> tuple[bool, str]:
    """Run a test command (no shell) and return (passed, output).

    Empty command = no test evidence = not passed: TDD enforcement
    requires a real test command, not an assumption. Output is
    secret-scrubbed at the source (P43): every caller stores or
    returns it (bug-fix rows, convergence ledger, chain runs), so
    a labelled secret printed by a test never rides into a record.
    """
    command = (command or "").strip()
    if not command:
        return False, "no test command supplied: no test evidence recorded"
    try:
        argv = split_test_command(command)
    except ValueError as exc:
        return False, f"unparseable test command: {exc}"
    try:
        proc = subprocess.run(
            argv, cwd=str(_workspace_root()), capture_output=True,
            text=True, timeout=timeout, **no_window_kwargs())
    except FileNotFoundError as exc:
        return False, f"test command not found: {exc}"
    except subprocess.TimeoutExpired:
        return False, f"test command timed out after {timeout}s"
    out = (proc.stdout or "") + (proc.stderr or "")
    from .run_history import scrub_replay_value  # noqa: PLC0415

    return proc.returncode == 0, scrub_replay_value(out[-4000:])
