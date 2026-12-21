"""
backend/subscription_clis.py — chat via subscription CLIs (P8-MISC-1).

Drive a coding CLI the user already installed and signed into
(Claude Code / Codex / Gemini CLI) for a one-shot answer, no API
key. Honesty + safety rules:
- Allowlisted binaries only, argv-only (never a shell), prompt as
  one argv element, bounded timeout, output capped.
- Environment is scrubbed to a minimal set (PATH/HOME/locale) so
  Sangam's provider keys never leak into the child.
- Working directory is the code workspace; no permission-bypass
  flags are ever passed — the CLI's own defaults apply.
- Absent binary = honest unavailable with install hint. Sangam
  installs nothing and stores no subscription credentials.
- Asking requires explicit confirm at the route (it spends the
  user's subscription quota).
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .python_child import no_window_kwargs

MAX_OUTPUT_CHARS = 100_000
CLIS: dict[str, dict] = {
    "claude": {
        "label": "Claude Code CLI",
        "binary": "claude",
        "argv": lambda prompt: ["-p", prompt],
        "hint": "Install Claude Code and sign in, then retry.",
    },
    "codex": {
        "label": "Codex CLI",
        "binary": "codex",
        "argv": lambda prompt: ["exec", prompt],
        "hint": "Install the Codex CLI and sign in, then retry.",
    },
    "gemini": {
        "label": "Gemini CLI",
        "binary": "gemini",
        "argv": lambda prompt: ["-p", prompt],
        "hint": "Install the Gemini CLI and sign in, then retry.",
    },
    # P8-CODE-2 external coding-agent breadth: same rules — user
    # installs + signs in, argv-only, no bypass flags, no stored creds.
    "aider": {
        "label": "Aider",
        "binary": "aider",
        "argv": lambda prompt: ["--message", prompt, "--no-auto-commits"],
        "hint": "Install Aider and configure your model, then retry.",
    },
    "goose": {
        "label": "Goose",
        "binary": "goose",
        "argv": lambda prompt: ["run", "-t", prompt],
        "hint": "Install Goose and configure a provider, then retry.",
    },
    "opencode": {
        "label": "OpenCode",
        "binary": "opencode",
        "argv": lambda prompt: ["run", prompt],
        "hint": "Install OpenCode and sign in, then retry.",
    },
    "qwen": {
        "label": "Qwen Code CLI",
        "binary": "qwen",
        "argv": lambda prompt: ["-p", prompt],
        "hint": "Install the Qwen Code CLI and sign in, then retry.",
    },
    "copilot": {
        "label": "GitHub Copilot CLI",
        "binary": "copilot",
        "argv": lambda prompt: ["-p", prompt],
        "hint": "Install the Copilot CLI and sign in, then retry.",
    },
}


class SubscriptionCliError(RuntimeError):
    pass


def detect_subscription_clis() -> list[dict]:
    out = []
    for cli_id, spec in CLIS.items():
        path = shutil.which(spec["binary"])
        out.append({"id": cli_id, "label": spec["label"],
                    "binary": spec["binary"], "available": bool(path),
                    "path": path, "hint": spec["hint"],
                    # Prerequisites card shape (P8-CODE-2).
                    "prerequisites": {
                        "installed": bool(path),
                        "sign_in": "your own account, in the CLI itself",
                        "sangam_stores_credentials": False}})
    return out


def _scrubbed_env() -> dict:
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "TERM", "USER",
            "SYSTEMROOT", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP")
    return {k: os.environ[k] for k in keep if k in os.environ}


def ask_subscription_cli(cli_id: str, prompt: str, cwd: Path | None = None,
                         timeout_s: int = 300,
                         runner=subprocess.run) -> dict:
    spec = CLIS.get(cli_id)
    if spec is None:
        raise SubscriptionCliError(
            f"Unknown subscription CLI {cli_id!r}. "
            f"Use one of: {', '.join(sorted(CLIS))}")
    if not prompt.strip() or len(prompt) > 32000:
        raise SubscriptionCliError("Prompt must be 1-32000 characters.")
    binary = shutil.which(spec["binary"])
    if not binary:
        # P51B17-B: the not-installed state named PATH —
        # plain words and the next step instead.
        raise SubscriptionCliError(
            f"{spec['label']} is not installed on this "
            f"computer yet. {spec['hint']}")
    argv = [binary, *spec["argv"](prompt)]
    try:
        proc = runner(argv, capture_output=True, text=True,
                      timeout=max(5, min(timeout_s, 900)),
                      cwd=str(cwd) if cwd else None,
                      env=_scrubbed_env(), **no_window_kwargs())
    except subprocess.TimeoutExpired as exc:
        raise SubscriptionCliError(
            f"{spec['label']} timed out after {timeout_s}s.") from exc
    except OSError as exc:
        raise SubscriptionCliError(
            f"Could not start {spec['label']}: {exc}") from exc
    output = (proc.stdout or "")[:MAX_OUTPUT_CHARS]
    if proc.returncode != 0:
        detail = (proc.stderr or output or "").strip()[:500]
        raise SubscriptionCliError(
            f"{spec['label']} exited {proc.returncode}: {detail}")
    return {"cli": cli_id, "label": spec["label"],
            "output": output.strip(),
            "note": ("Answered by your signed-in subscription CLI; "
                     "no Sangam provider key was used.")}
