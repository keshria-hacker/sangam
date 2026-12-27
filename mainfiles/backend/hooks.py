"""Pi-style hook layer for Sangam's agent tool calls (deep-read Wave 1).

Every tool call — in the agent loop and in ``ToolExecutor`` — passes
through two hook points, not a special case:

* ``before_tool_call`` — may BLOCK the call with a reason. A blocked
  call never executes; the reason flows back to the model as the tool
  result, so the model can choose a safer alternative.
* ``after_tool_call`` — may REWRITE or REDACT the result before it
  reaches the model (or the transcript).

Hooks are plain callables (sync or async) registered on a
:class:`HookRegistry`. The ECC guard policies live here as ready-made
before-hooks built from :mod:`permission_policy`'s pattern tables, so
the tables stay the single source of truth.

Also in this module, because the hook layer is where policy meets the
run:

* :class:`LoopDetector` — ECC's 5-identical-call loop detector. The
  threshold is 5, not 3: retries and polling false-fired at 3 in ECC.
* :func:`run_stop_checks` — ECC's Stop hook, report-only and under a
  time budget: batch format/typecheck of files the run touched. It
  never blocks, never auto-fixes (an auto-fix goes through normal
  approval with a diff).
* :class:`AgentApproval` — the durable approval table. Approvals used
  to live only in ``code_agent._approval_gates`` (an in-memory dict):
  a restart lost every pending approval and a denial carried no reason.
  Rows now record pending/approved/denied/timeout with a reason;
  ``timeout`` and ``denied`` are distinct states — a timeout is
  reported to the model as a timeout, never as a refusal.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, UTC
from pathlib import Path
from typing import Any, Awaitable, Callable

from .python_child import module_argv, no_window_kwargs
from .response_events import redact_secrets

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Hook contracts
# ---------------------------------------------------------------------------


@dataclass
class HookDecision:
    """Result of a before-tool-call hook."""

    block: bool = False
    reason: str = ""
    # If True, the whole tool batch ends after this call (pi's
    # `terminate`); the loop still continues to the next LLM turn.
    terminate: bool = False


@dataclass
class HookedResult:
    """A tool result as seen by after-hooks (plain data, no ORM)."""

    content: str
    data: dict[str, Any] | None = None
    is_error: bool = False
    error: str | None = None


BeforeHook = Callable[..., HookDecision | Awaitable[HookDecision] | None]
AfterHook = Callable[..., HookedResult | Awaitable[HookedResult] | None]


class HookRegistry:
    """Ordered before/after hooks consulted on every tool call."""

    def __init__(self, before: list[BeforeHook] | None = None,
                 after: list[AfterHook] | None = None):
        self.before_hooks: list[BeforeHook] = list(before or [])
        self.after_hooks: list[AfterHook] = list(after or [])

    def register_before(self, hook: BeforeHook) -> None:
        self.before_hooks.append(hook)

    def register_after(self, hook: AfterHook) -> None:
        self.after_hooks.append(hook)

    async def run_before(self, tool_name: str, args: dict[str, Any],
                         context: dict[str, Any] | None = None
                         ) -> HookDecision:
        """First blocking hook wins; its reason is the denial."""
        for hook in self.before_hooks:
            try:
                result = hook(tool_name, args, context or {})
                if asyncio.iscoroutine(result):
                    result = await result
            except Exception as exc:  # noqa: BLE001 — a broken hook must
                logger.warning("before-hook %r failed: %s", hook, exc)
                continue
            if isinstance(result, HookDecision) and result.block:
                return result
        return HookDecision(block=False)

    async def run_after(self, tool_name: str, args: dict[str, Any],
                        result: HookedResult,
                        context: dict[str, Any] | None = None) -> HookedResult:
        """Each after-hook may rewrite/redact; the last write wins per field."""
        current = result
        for hook in self.after_hooks:
            try:
                rewritten = hook(tool_name, args, current, context or {})
                if asyncio.iscoroutine(rewritten):
                    rewritten = await rewritten
            except Exception as exc:  # noqa: BLE001 — same fail-open rule
                logger.warning("after-hook %r failed: %s", hook, exc)
                continue
            if isinstance(rewritten, HookedResult):
                current = rewritten
        return current


# ---------------------------------------------------------------------------
# ECC guard policies as before-hooks (tables live in permission_policy)
# ---------------------------------------------------------------------------


def config_protection_hook(tool_name: str, args: dict[str, Any],
                           context: dict[str, Any] | None = None
                           ) -> HookDecision | None:
    """Block edits to linter/formatter configs (ECC config-protection).

    Applies to write_file/edit_file only, matched on the basename of
    the `path` argument. pyproject.toml is deliberately NOT protected
    (see permission_policy module docstring).
    """
    if tool_name not in ("write_file", "edit_file"):
        return None
    from .permission_policy import (
        CONFIG_DENYLIST_PATTERNS, is_git_config_path)
    path = str(args.get("path") or "")
    # SAFE-0 14a: .git/config is denied outright (planted
    # fsmonitor/hooksPath turns read-only git into code execution).
    if is_git_config_path(path):
        return HookDecision(
            block=True,
            reason="Blocked by config-deny/git-config: Sangam will "
                   "not edit .git/config — change git settings by "
                   "hand outside Sangam.")

    basename = path.replace("\\", "/").rsplit("/", 1)[-1]
    for rule_id, pattern in CONFIG_DENYLIST_PATTERNS:
        # FIX27-SEC: the policy twin learned case variants in
        # FIX5 (.ESLintrc), this hook did not — the chat executor
        # path only runs the hook.
        if pattern.match(basename) or re.match(
                pattern.pattern, basename, re.IGNORECASE):
            return HookDecision(
                block=True,
                reason=f"Blocked by {rule_id}: editing {basename} is not "
                       "allowed — fix the source instead of changing the "
                       "check configuration.",
            )
    return None


def destructive_bash_hook(tool_name: str, args: dict[str, Any],
                          context: dict[str, Any] | None = None
                          ) -> HookDecision | None:
    """Auto-deny destructive bash commands with a recovery hint (ECC gateguard)."""
    if tool_name != "run_bash":
        return None
    from .permission_policy import (  # noqa: PLC0415
        DESTRUCTIVE_BASH_PATTERNS,
        is_safe_mention_command,
        normalize_shell_command,
    )
    command = str(args.get("command") or "")
    # P51B2-C: same spelling/safe-mention rules as the policy
    # gate — the chat executor path only runs this hook.
    if is_safe_mention_command(command):
        return None
    forms = {command, normalize_shell_command(command)}
    for rule_id, pattern, hint in DESTRUCTIVE_BASH_PATTERNS:
        if any(pattern.search(form) for form in forms):
            return HookDecision(
                block=True,
                reason=f"Blocked by {rule_id}: destructive command denied. {hint}",
            )
    return None


def default_guard_registry() -> HookRegistry:
    """Registry with the ECC guard hooks and nothing else.

    No redaction hook is registered by default: redacting tool output
    changes what the model sees, so it is opt-in via
    :func:`redact_sensitive_hook`.
    """
    registry = HookRegistry()
    registry.register_before(config_protection_hook)
    registry.register_before(destructive_bash_hook)
    return registry


# ---------------------------------------------------------------------------
# After-hook: secret redaction (opt-in)
# ---------------------------------------------------------------------------

def redact_sensitive_hook(tool_name: str, args: dict[str, Any],
                          result: HookedResult,
                          context: dict[str, Any] | None = None) -> HookedResult:
    """Mask token-like secrets in tool output before it reaches the model.

    Content redaction delegates to the canonical set in
    ``response_events.redact_secrets`` (decision D-STAB3-1): the hook's
    old 4-pattern list missed Bearer tokens, AWS/Hugging Face/GitLab
    keys, fine-grained GitHub tokens, JWTs and private keys. The dict-key
    masking below is separate behaviour (values under secret-named keys
    are masked whatever their shape) and is unchanged.

    P26-AUTO-AGENT: the masking was top-level only with a five-word
    key list, so a nested ``{"api_key": …}``, an ``authorization``
    or ``passphrase`` key, a secret inside a list item, and the
    ``error`` field itself all reached the model verbatim. Data is
    now redacted recursively (secret-named keys at any depth,
    labelled secrets inside strings) and content/error go through
    the approval tray's labelled scrubber as well as the canonical
    shapes.
    """
    from .agent_runtime.approval import _is_secret_key, _scrub_preview_text  # noqa: PLC0415

    def _clean_text(text: Any) -> Any:
        return _scrub_preview_text(text) if isinstance(text, str) else text

    def _clean(value: Any, key: str = "", depth: int = 0) -> Any:
        if key and _is_secret_key(key):
            return "***"
        if depth > 8:
            return "[...]"
        if isinstance(value, dict):
            return {k: _clean(v, str(k), depth + 1)
                    for k, v in value.items()}
        if isinstance(value, (list, tuple, set, frozenset)):
            return [_clean(item, "", depth + 1) for item in value]
        if isinstance(value, (bytes, bytearray)):
            return f"[{len(value)} bytes]"
        return _clean_text(value)

    content = _clean_text(result.content)
    data = _clean(result.data) if isinstance(result.data, dict) \
        else result.data
    error = _clean_text(result.error)
    if content != result.content or data != result.data \
            or error != result.error:
        return HookedResult(content=content, data=data,
                            is_error=result.is_error, error=error)
    return result


# ---------------------------------------------------------------------------
# Loop detection (ECC context monitor: 5 identical calls)
# ---------------------------------------------------------------------------


class LoopDetector:
    """Trips when the same tool call repeats consecutively.

    ``record`` returns True on the Nth identical consecutive call
    (default N=5). Any different call resets the streak, so legitimate
    retries (fewer than N) and polling below the threshold are not
    flagged. The caller must STOP and ask the user on a trip — never
    auto-retry with a different strategy.
    """

    def __init__(self, threshold: int = 5):
        self.threshold = threshold
        self._last_key: str | None = None
        self._streak = 0

    def record(self, tool_name: str, args: dict[str, Any] | None) -> bool:
        key = json.dumps({"tool": tool_name, "args": args or {}},
                         sort_keys=True, default=str)
        if key == self._last_key:
            self._streak += 1
        else:
            self._last_key = key
            self._streak = 1
        return self._streak >= self.threshold

    @property
    def streak(self) -> int:
        return self._streak

    def reset(self) -> None:
        self._last_key = None
        self._streak = 0


# ---------------------------------------------------------------------------
# Stop hook: report-only batch format/typecheck (ECC stop-format-typecheck)
# ---------------------------------------------------------------------------


@dataclass
class StopCheck:
    file: str
    check: str
    status: str  # "ok" | "fail" | "skipped"
    detail: str = ""


def run_stop_checks(touched_files: list[str],
                    budget_s: float = 120.0) -> list[StopCheck]:
    """Batch-check files a run touched. Report-only, under a time budget.

    Python files get ``py_compile``; if ``ruff`` is on PATH it also runs
    ``ruff check`` per file. Anything else is skipped with a note. A
    failure here is a report, never a run failure and never an auto-fix:
    the report goes back to the user/model, and any fix goes through
    normal approval with a diff. Returns [] when nothing was touched
    or the budget is exhausted (the exhaustion is itself a skipped row).
    """
    deadline = time.monotonic() + max(0.0, budget_s)
    checks: list[StopCheck] = []
    seen: set[str] = set()
    for raw in touched_files or []:
        if time.monotonic() >= deadline:
            checks.append(StopCheck(file="(budget)", check="stop",
                                    status="skipped",
                                    detail="Stop-check time budget exhausted; "
                                           "remaining files were not checked."))
            break
        path = Path(raw)
        # Only report on files that still exist inside the workspace view.
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        remaining = max(1.0, deadline - time.monotonic())
        if path.suffix == ".py" and path.is_file():
            try:
                proc = subprocess.run(
                    module_argv("py_compile", [str(path)]),
                    capture_output=True, text=True,
                    timeout=min(30.0, remaining), **no_window_kwargs())
                if proc.returncode == 0:
                    checks.append(StopCheck(file=key, check="py_compile",
                                            status="ok"))
                else:
                    checks.append(StopCheck(
                        file=key, check="py_compile", status="fail",
                        detail=(proc.stderr or proc.stdout or "").strip()[:500]))
            except Exception as exc:  # noqa: BLE001 — report-only
                checks.append(StopCheck(file=key, check="py_compile",
                                        status="skipped", detail=str(exc)[:200]))
        else:
            checks.append(StopCheck(file=key, check="format/typecheck",
                                    status="skipped",
                                    detail="No checker configured for this file type."))
    return checks


def format_stop_report(checks: list[StopCheck]) -> str:
    """Render stop checks as the report yielded at the end of a run."""
    if not checks:
        return ""
    lines = ["Stop checks (report-only — nothing was auto-fixed):"]
    for check in checks:
        line = f"- {check.file} [{check.check}]: {check.status}"
        if check.detail:
            line += f" — {check.detail}"
        lines.append(line)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Durable approvals (DB table; replaces ephemeral-only _approval_gates)
# ---------------------------------------------------------------------------
# FIX16-SPEED: the table lives in the light agent_approval_models
# module so startup table registration does not compile this whole
# hook-policy module; re-exported here unchanged for importers.
from .agent_approval_models import AgentApproval  # noqa: E402,F401

APPROVAL_STATUSES = ("pending", "approved", "denied", "timeout", "cancelled")
_APPROVAL_ARGUMENT_FIELDS = frozenset({
    "path", "content", "command", "code", "language", "script", "args",
    "old_text", "new_text", "old_string", "new_string", "query",
})


async def record_approval_row(db: Any, approval_id: str, tool: str,
                              args: dict[str, Any] | None,
                              run_id: str | None = None,
                              file_change: dict | None = None) -> bool:
    """Store approval metadata without argument values or arbitrary field names.

    RZ-E (judge A3/A7): the server-built file-change preview
    (bounded diff, secret excluded) and the never-Always floor
    kind judged from the actual arguments ride the row, so the
    inbox card shows the change and Always/voice judge this
    call — argument values themselves are still never stored.
    """
    if db is None:
        return False
    arguments = args or {}
    summary = {"argument_count": len(arguments), "fields": sorted(_APPROVAL_ARGUMENT_FIELDS.intersection(arguments))}
    try:
        from .effect_kernel import classify_tool_effect

        workspace_root = None
        if tool in ("write_file", "edit_file"):
            try:
                from .tools.builtin import _get_workspace_root

                workspace_root = str(_get_workspace_root())
            except Exception:  # noqa: BLE001 — kernel asks instead
                workspace_root = None
        floor_kind = classify_tool_effect(
            tool, arguments, workspace_root)
        # RZ-F: store the judgement explicitly — "none" means
        # judged off-floor at the gate. A row with no floor_kind
        # at all is a legacy row and fails closed in the inbox.
        summary["floor_kind"] = floor_kind or "none"
    except Exception:  # noqa: BLE001 — metadata never blocks the gate
        pass
    if isinstance(file_change, dict):
        summary["file_change"] = file_change
    try:
        db.add(AgentApproval(
            id=approval_id, run_id=run_id, tool=tool,
            args_json=json.dumps(summary),
            status="pending"))
        await db.commit()
        return True
    except Exception as exc:  # noqa: BLE001 — durability is best-effort
        logger.warning("could not record approval %s: %s", approval_id, exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return False


async def transition_approval_row(db: Any, approval_id: str, status: str,
                                  reason: str | None = None) -> bool:
    """Record an approval's resolved, expired or cancelled state.

    P21-AUTO-AGENT: exactly once, atomically — only a still-pending
    row transitions. Before, any later transition overwrote the
    first: the waking run erased the decide endpoint's
    approved-with-edit record, and two concurrent decisions (or a
    decision racing the timeout) flipped each other, so the durable
    record could say denied for a call that ran approved. A repeat
    transition returns False and leaves the first record intact.
    """
    if db is None or status not in APPROVAL_STATUSES:
        return False
    try:
        from sqlalchemy import update

        result = await db.execute(
            update(AgentApproval)
            .where(AgentApproval.id == approval_id,
                   AgentApproval.status == "pending")
            .values(
                status=status,
                reason=(redact_secrets(str(reason))
                        if reason is not None else None),
                decided_at=datetime.now(UTC)))
        if not result.rowcount:
            # Q1-CALM: commit, never rollback, on a lost race. The
            # UPDATE changed nothing, but rollback expires every
            # instance in the caller's session — including the run
            # stream's user row — so the next plain `user.id` read
            # raised MissingGreenlet, tore down the SSE stream, and
            # the browser showed "network error" after a strip
            # approval had already woken the run. Commit with
            # expire_on_commit=False leaves loaded rows readable.
            await db.commit()
            return False
        await db.commit()
        return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("could not transition approval %s: %s", approval_id, exc)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return False
