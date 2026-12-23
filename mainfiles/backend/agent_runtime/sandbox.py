"""agent_runtime/sandbox.py — per-run sandbox/worktree default (Batch 10).

the worktree sandbox portable idea, Sangam-native: a code-agent run's DEFAULT
execution context is an isolated context, not the bare workspace.

* :func:`default_execution_context` — given a workspace, prefer a
  git worktree for the run (via ``backend.worktrees``) when the
  workspace is a git repo; otherwise fall back to the workspace
  itself with an explicit ``workspace-fallback`` warning. The
  fallback is recorded on every result — never silent.
* :func:`detect_test_command` — the verify-style exit gate: find the
  project's OWN test command (package.json ``test`` script, pytest
  via pyproject, ``make test``, ``npm test``) without inventing one.
  Returns None when no test command is discoverable — a run with no
  discoverable command reports "no test command found", never a fake
  pass.
* :func:`run_verify_gate` — run the detected (or caller-supplied)
  command through ``security_guardrails.run_isolated_command`` so
  Docker isolation is used when a daemon is actually present and the
  workspace fallback + warning is used otherwise. Docker isolation is
  NOT claimed as verified live on machines without Docker.

No shell is used anywhere here: commands are argv lists only.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from ..python_child import no_window_kwargs


@dataclass
class SandboxContext:
    """The execution context a code-agent run should use."""

    mode: str  # "worktree" | "workspace-fallback"
    path: str
    warning: str = ""
    worktree_name: str = ""
    repo: str = ""

    def to_dict(self) -> dict:
        return {"mode": self.mode, "path": self.path,
                "warning": self.warning,
                "worktree_name": self.worktree_name, "repo": self.repo}


def _is_git_repo(path: Path) -> bool:
    return (path / ".git").exists() or bool(
        shutil.which("git") and _git_ok(path))


def _git_ok(path: Path) -> bool:
    import subprocess
    try:
        proc = subprocess.run(
            ["git", "--no-pager", "--no-optional-locks",
             "-c", "core.fsmonitor=", "-c", "core.pager=cat",
             "-C", str(path), "rev-parse", "--git-dir"],
            capture_output=True, text=True, timeout=15,
            **no_window_kwargs())
        return proc.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def default_execution_context(workspace: str | Path, run_id: str,
                              worktrees_parent: str | Path | None = None) -> SandboxContext:
    """Return the DEFAULT execution context for a code-agent run.

    Git repo + worktrees parent available -> a fresh detached worktree
    named after the run (ownership handoff primitive, teams §10). Any
    failure creating the worktree falls back to the workspace with a
    warning that names the failure — the run never silently runs
    un-sandboxed while claiming otherwise.
    """
    ws = Path(workspace)
    ws.mkdir(parents=True, exist_ok=True)
    parent = Path(worktrees_parent) if worktrees_parent else ws.parent / ".sangam-worktrees"
    if _is_git_repo(ws):
        try:
            from ..worktrees import create_worktree
            name = f"run-{run_id}"[:64]
            wt = create_worktree(ws, parent, name)
            return SandboxContext(
                mode="worktree", path=str(wt.path),
                worktree_name=name, repo=str(ws),
                # SAFE-0 14a: a worktree separates edits, it does
                # not isolate execution — say so every time.
                warning="Running in a separate worktree folder, "
                        "not a sandbox: code still runs with your "
                        "account's permissions and can reach your "
                        "files and the network.")
        except Exception as exc:  # noqa: BLE001 — fallback is the designed path
            return SandboxContext(
                mode="workspace-fallback", path=str(ws), repo=str(ws),
                warning=f"Worktree creation failed ({exc}); running in the "
                        "workspace itself. Changes land directly in the workspace.")
    return SandboxContext(
        mode="workspace-fallback", path=str(ws), repo="",
        warning="Workspace is not a git repo: no worktree could be created, "
                "so the run executes in the workspace itself. Commit or copy "
                "results before trusting them.")


def detect_test_command(workspace: str | Path) -> dict:
    """Detect the project's own test command. Never invents one.

    Order: package.json ``scripts.test`` -> pyproject with pytest/dev
    dependency -> Makefile ``test:`` target -> None (honest absence).
    Returns {command: [argv...] | None, source: str}.
    """
    ws = Path(workspace)

    def _read_capped(path: Path, limit: int = 256 * 1024) -> str:
        # FIX25-BE: detection only needs a prefix; reading a whole
        # (possibly huge/generated) file into memory was unbounded.
        with path.open("rb") as handle:
            return handle.read(limit).decode("utf-8", errors="replace")

    pkg = ws / "package.json"
    if pkg.is_file():
        try:
            # package.json must parse whole; allow a generous cap.
            data = json.loads(_read_capped(pkg, 2 * 1024 * 1024))
            # FIX25-BE: a corrupt package.json that parses to a
            # list/string (or scripts as a list) crashed detection
            # with AttributeError instead of falling through.
            scripts = data.get("scripts") if isinstance(data, dict) else None
            test_script = scripts.get("test") \
                if isinstance(scripts, dict) else None
            if isinstance(test_script, str) and test_script.strip():
                # npm test runs the declared script; argv stays shell-free
                # by invoking npm itself (the script's own content is the
                # project's, not Sangam's — it runs under the sandbox).
                return {"command": ["npm", "test"], "source": "package.json scripts.test"}
        except (OSError, ValueError, RecursionError):
            pass
    pyproject = ws / "pyproject.toml"
    if pyproject.is_file():
        try:
            if "pytest" in _read_capped(pyproject):
                return {"command": ["python", "-m", "pytest", "-q"],
                        "source": "pyproject.toml (pytest)"}
        except OSError:
            pass
    if (ws / "test_pytest.py").exists() or (ws / "tests").is_dir():
        return {"command": ["python", "-m", "pytest", "-q"],
                "source": "tests/ directory present"}
    makefile = ws / "Makefile"
    if makefile.is_file():
        try:
            if any(line.startswith("test:") for line in
                   _read_capped(makefile).splitlines()):
                return {"command": ["make", "test"], "source": "Makefile test target"}
        except OSError:
            pass
    return {"command": None, "source": "no test command discoverable"}


def run_verify_gate(workspace: str | Path, command: list[str] | None = None,
                    timeout: float = 300.0, docker_present: bool | None = None) -> dict:
    """Verify-style exit gate: run the project's own test command.

    ``command`` overrides detection only when the caller explicitly
    supplies it (the route requires confirm=true for overrides).
    Returns {passed, command, source, isolation, warning, stdout_tail,
    stderr_tail, returncode}. ``passed`` is False — never None-as-pass —
    when no command is discoverable or the command fails.
    """
    ws = Path(workspace)
    detected = detect_test_command(ws)
    cmd = list(command) if command else detected["command"]
    source = "caller-supplied" if command else detected["source"]
    if not cmd:
        return {"passed": False, "command": None, "source": source,
                "isolation": "", "warning": "",
                "detail": "No test command discoverable in this workspace; "
                          "the verify gate cannot pass without one.",
                "stdout_tail": "", "stderr_tail": "", "returncode": None}
    from ..security_guardrails import run_isolated_command
    result = run_isolated_command(cmd, ws, timeout=timeout,
                                  docker_present=docker_present)
    return {"passed": result.returncode == 0, "command": cmd,
            "source": source, "isolation": result.isolation,
            "warning": result.warning or "",
            "stdout_tail": (result.stdout or "")[-2000:],
            "stderr_tail": (result.stderr or "")[-1000:],
            "returncode": result.returncode}
