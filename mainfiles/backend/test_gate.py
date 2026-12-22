"""test_gate.py — the code-agent test gate (Phase 4 P4-E3, G-05).

Test running was a prompt instruction ("Run tests or builds after
edits") with no wired gate: the agent could report "done" without
ever running a test. This module is the gate, in Sangam's own terms:

* ``discover_test_command`` reads the workspace's DECLARED test
  command — never an invented one. Sources, first match wins:
  ``package.json`` ``scripts.test``, a ``Makefile`` ``test`` target,
  ``pyproject.toml`` ``[tool.pytest.ini_options]`` (run as the
  framework's canonical ``python -m pytest``). No match means the
  run is "untested — no command declared", never a faked pass.
* ``run_test_command`` runs that command in the workspace root and
  returns its exit code + capped output — the evidence.
* ``format_fix_task`` builds the one bounded fix iteration's task
  from the failing output.

Pure except for the subprocess run: no model calls, no I/O beyond
reading the three declaration files and running the command. The
wiring (when the gate runs, what "done" requires) lives in
``code_agent.run_code_agent`` (D-P4-E3-2/3/4).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from pathlib import Path
from typing import Any
from .python_child import no_window_kwargs

# The npm placeholder script: a project with no tests declares this,
# which is a declaration of "no tests", not a test command.
_NPM_NO_TEST = 'echo "Error: no test specified"'

# Output kept in the run record: the step content carries the verdict
# + a short tail (run_history caps step content at 2000 chars); the
# full tail rides in tool_args.
OUTPUT_TAIL_CHARS = 4000
STEP_TAIL_CHARS = 1200

# A test command that never returns is a stuck gate, not a pass.
DEFAULT_TEST_TIMEOUT_S = 300.0


def discover_test_command(workspace_root: Any) -> dict[str, str] | None:
    """Return the workspace's declared test command, or None.

    ``{"command": ..., "source": ...}`` — the source names the
    declaration the command came from, so the run record says where
    the command was read. First match wins in the order
    package.json → Makefile → pyproject.toml. A directory that is
    not a directory, or an unreadable declaration file, is skipped,
    never an error: the gate reports "no command declared".
    """
    try:
        root = Path(workspace_root)
    except (TypeError, ValueError):
        return None
    if not root.is_dir():
        return None
    found = _from_package_json(root) or _from_makefile(root) or _from_pyproject(root)
    return found


def _from_package_json(root: Path) -> dict[str, str] | None:
    try:
        data = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    scripts = data.get("scripts")
    if not isinstance(scripts, dict):
        return None
    command = scripts.get("test")
    if not isinstance(command, str):
        return None
    command = command.strip()
    if not command or command.startswith(_NPM_NO_TEST):
        return None
    return {"command": command, "source": "package.json: scripts.test"}


def _from_makefile(root: Path) -> dict[str, str] | None:
    for name in ("Makefile", "makefile", "GNUmakefile"):
        try:
            text = (root / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if re.search(r"^test\s*:", text, re.MULTILINE):
            return {"command": "make test", "source": f"{name}: test target"}
        return None
    return None


def _from_pyproject(root: Path) -> dict[str, str] | None:
    try:
        text = (root / "pyproject.toml").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    try:
        import tomllib  # noqa: PLC0415 — stdlib, imported lazily like the other parses here

        data = tomllib.loads(text)
        ini = data.get("tool", {}).get("pytest", {}).get("ini_options")
        if isinstance(ini, dict):
            return {"command": "python -m pytest", "source": "pyproject.toml: [tool.pytest]"}
    except (ValueError, AttributeError):
        pass
    # Fallback for a malformed table tomllib rejects: the section
    # header alone still declares pytest as the test framework.
    if re.search(r"^\[tool\.pytest\.ini_options\]", text, re.MULTILINE):
        return {"command": "python -m pytest", "source": "pyproject.toml: [tool.pytest]"}
    return None


async def run_test_command(
    command: str,
    workspace_root: Any,
    timeout_s: float = DEFAULT_TEST_TIMEOUT_S,
) -> dict[str, Any]:
    """Run a declared test command in the workspace root.

    Returns ``{"command", "exit_code", "passed", "output",
    "timed_out"}``. stdout+stderr merged, tail-capped. A timeout
    kills the process and reports ``timed_out`` (never a pass).
    A spawn failure reports ``exit_code`` None with the error as the
    output (never a pass, never a crash of the caller).
    """
    try:
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=str(workspace_root),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
             **no_window_kwargs(),
         )
    except Exception as exc:  # noqa: BLE001 — spawn failure is gate evidence, not a stream crash
        return {
            "command": command,
            "exit_code": None,
            "passed": False,
            "output": f"Could not run the test command: {exc}",
            "timed_out": False,
        }
    try:
        raw, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
        return {
            "command": command,
            "exit_code": None,
            "passed": False,
            "output": (f"Test command timed out after {timeout_s:g}s and was stopped."),
            "timed_out": True,
        }
    output = raw.decode("utf-8", "replace")[-OUTPUT_TAIL_CHARS:]
    exit_code = proc.returncode
    return {
        "command": command,
        "exit_code": exit_code,
        "passed": exit_code == 0,
        "output": output,
        "timed_out": False,
    }


def test_gate_status(result: dict[str, Any] | None) -> str:
    """The gate status for a run result: passed / failed / error.

    ``None`` is the no-command case ("untested"). A timeout or a
    spawn failure (exit_code None) is "error" — the command did not
    produce a verdict, so it is neither a pass nor a fail.
    """
    if result is None:
        return "untested"
    if result.get("timed_out") or result.get("exit_code") is None:
        return "error"
    return "passed" if result.get("passed") else "failed"


def test_gate_content(
    command: str, source: str, result: dict[str, Any] | None, attempt: int
) -> str:
    """The one-line verdict + output tail for a test_gate step.

    ``result`` None is the no-command case: the run is "untested —
    no command declared", stated plainly, never a pass.
    """
    if result is None:
        return (
            "Test gate: untested — no command declared "
            "(no package.json scripts.test, Makefile test target, "
            "or pyproject [tool.pytest] found in the workspace)."
        )
    status = test_gate_status(result)
    head = (
        f"Test gate (attempt {attempt}): {status} — "
        f"`{command}` ({source})"
        + (f" exited {result['exit_code']}" if result.get("exit_code") is not None else "")
        + (", timed out" if result.get("timed_out") else "")
    )
    tail = (result.get("output") or "")[-STEP_TAIL_CHARS:]
    return head + (f"\n{tail}" if tail else "")


def test_gate_tool_args(
    command: str, source: str, result: dict[str, Any] | None, attempt: int
) -> dict[str, Any]:
    """The structured evidence for a test_gate step."""
    args: dict[str, Any] = {
        "command": command,
        "source": source,
        "status": test_gate_status(result),
        "attempt": attempt,
    }
    if result is None:
        args["exit_code"] = None
        args["passed"] = False
        return args
    args["exit_code"] = result.get("exit_code")
    args["passed"] = bool(result.get("passed"))
    args["timed_out"] = bool(result.get("timed_out"))
    args["output"] = result.get("output") or ""
    return args


def format_fix_task(task: str, command: str, source: str, result: dict[str, Any]) -> str:
    """The one fix iteration's task: the failure, fed back verbatim.

    The failing output comes first, the original task after it as
    context (the fix turn is a fresh loop with no history). The
    agent fixes the observed failure instead of re-reading the
    stale original instruction first.
    """
    return (
        "The tests failed after your edits. Fix the cause of the "
        "failure.\n\n"
        f"Test command: `{command}` (declared in {source})\n"
        "Test output:\n"
        f"{result.get('output') or '(no output)'}\n\n"
        f"Original task: {task}\n\n"
        "Fix the failing tests. Make the smallest change that makes "
        "the tests pass, then summarise what you changed."
    )
