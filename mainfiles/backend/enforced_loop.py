"""enforced_loop.py — Phase 3 P3-37: enforced-loop mechanisms.

Idea-level adaptation of the enforced loop ``plan -> test -> implement
-> review -> verify -> remember -> improve`` (MIT source, never named
in the product, no code copied). Four portable pieces, each verified
against the seam it reuses before building (see the P3-37 batch
record):

1. Fresh-context review — after the build stage, a NEW reviewer run
   whose input is ONLY the task + the changed files + the build
   output. The reviewer never sees the build conversation: the run
   starts a fresh message list, exactly like every other
   ``run_agent`` call. The verdict is parsed deterministically and
   recorded on the run; a ``block`` verdict ends the run before it
   is marked done.
2. Remember step — on run completion, deterministic, quote-backed
   lesson extraction into the P3-15 learnings-as-files store (opt-in;
   disabled stores nothing). No model call, no invented lessons.
3. Pre-flight scan — before a run executes, the prompt, the tool/MCP
   config and the planned writes are scanned for secrets, destructive
   paths and permission overreach. It REUSES the P3-7 scanner
   (``security_scan.scan_code``), the P3-3 destructive-command guard
   (``run_guardrails.classify_shell_command``) and the defense
   secret patterns (``memory.defense.scan_text`` /
   ``secret_filename``) — no second scanner, no second rule list.
4. Progressive skill disclosure — ALREADY BUILT in the loop
   (``skills.registry.progressive_injection``: descriptions for every
   fired skill, the body of exactly one, a 4 000-char budget). This
   module only MEASURES it: ``skill_disclosure_savings`` compares the
   naive full-body injection against the actual injection output on
   the real registry, so the saving claimed is the saving measured.

Nothing here is on by default: the review, the remember step and the
pre-flight scan are all opt-in, so existing flows keep their exact
behaviour unless the caller asks for the gate.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger("sangam.enforced_loop")

# ---------------------------------------------------------------------------
# 1. Fresh-context review — verdict parsing
# ---------------------------------------------------------------------------

REVIEW_VERDICTS = ("approve", "approve_with_fixes", "block", "unknown")

_VERDICT_RE = re.compile(
    r"verdict\s*:\s*(approve with fixes|approve|block)\b",
    re.IGNORECASE)
_FINDING_RE = re.compile(
    r"^\s*(?:[-*•]|\d+[.)])?\s*(critical|major|minor|blocking)\s*[:\-–]\s*(.+?)\s*$",
    re.IGNORECASE | re.MULTILINE)


def parse_review_verdict(text: str) -> dict:
    """Parse a reviewer's reply into a structured verdict.

    ``{"verdict", "findings": [{"severity", "text"}]}``. The verdict
    comes ONLY from an explicit ``verdict: <one of approve / approve
    with fixes / block>`` marker — the reviewer system prompt tells
    the model to end with one — so a reply that never states a
    verdict parses as ``unknown``, never as a guessed approval.
    Findings are ``critical:`` / ``major:`` / ``minor:`` lines
    (``blocking:`` counts as critical); they are recorded even when
    the verdict is unknown, so the evidence is visible without
    inventing a gate outcome.
    """
    raw = text or ""
    match = _VERDICT_RE.search(raw)
    verdict = (match.group(1).lower().replace(" ", "_")
               if match else "unknown")
    findings: list[dict] = []
    for level, body in _FINDING_RE.findall(raw):
        severity = level.lower()
        if severity == "blocking":
            severity = "critical"
        text = " ".join((body or "").split())[:500]
        if text:
            findings.append({"severity": severity, "text": text})
    return {"verdict": verdict, "findings": findings}


def fresh_review_blocks(verdict: str) -> bool:
    """Only an explicit ``block`` verdict blocks the run."""
    return (verdict or "") == "block"


def build_review_task(task: str, files_changed: list[str] | None,
                      build_output: str = "") -> str:
    """The reviewer's ONLY input: the task, the changed files, the
    build output. No build-conversation turns travel with it — that
    absence is what makes the review fresh-context."""
    lines = ["Review this change as a fresh reviewer. You did not "
             "write it; read the files it touches, not just the "
             "summary below, before judging it.",
             "",
             f"Task: {(task or '').strip()}"]
    files = [str(f) for f in (files_changed or []) if str(f).strip()]
    lines.append("Files changed: " + (", ".join(files) if files
                                      else "(none recorded)"))
    if (build_output or "").strip():
        lines.append("")
        lines.append("Build output:")
        lines.append((build_output or "").strip()[:4000])
    lines.append("")
    lines.append("End your reply with a verdict line: "
                 "`verdict: approve`, `verdict: approve with fixes`, "
                 "or `verdict: block`. List findings as "
                 "`critical: ...` / `major: ...` / `minor: ...` lines.")
    return "\n".join(lines)


async def run_fresh_context_review(  # noqa: PLR0913 — the reviewer needs the task, the diff, the model, the db, the owner and the runner override; callers pass them by keyword
        task: str, files_changed: list[str] | None,
        build_output: str = "", *, model_id: str, db: Any,
        user_id: str | None = None, max_iterations: int = 4,
        require_approval: list[str] | None = None,
        on_usage_detail: Any = None,
        review_runner: Any = None) -> dict:
    """Run one fresh-context review and return its parsed verdict.

    ``review_runner`` is an injectable ``run_review_agent``-shaped
    async generator (used by tests to return a canned reviewer
    reply); the default is the real ``run_review_agent``. The runner
    receives ONLY the built review task — no prior turns, no build
    transcript — so the reviewer's context is fresh by construction.
    The final reply is the last ``done``/``answer`` step; a runner
    that yields no final reply records as ``unknown`` with no
    findings, never as an approval.
    """
    from .code_agent import run_review_agent  # noqa: PLC0415 — lazy: avoids a code_agent import cycle at module load

    runner = review_runner or run_review_agent
    review_task = build_review_task(task, files_changed, build_output)
    final_answer = ""
    async for step in runner(
            review_task, model_id=model_id, db=db, user_id=user_id,
            max_iterations=max_iterations,
            require_approval=require_approval,
            on_usage_detail=on_usage_detail):
        if step.kind in ("done", "answer") and (step.content or "").strip():
            final_answer = step.content
    parsed = parse_review_verdict(final_answer)
    return {
        "verdict": parsed["verdict"],
        "findings": parsed["findings"],
        "review_text": final_answer,
        "files_reviewed": [str(f) for f in (files_changed or [])],
        "fresh_context": True,
    }


def review_step_content(result: dict) -> str:
    """The recorded ``kind="review"`` step text for a review result."""
    verdict = result.get("verdict", "unknown")
    findings = result.get("findings") or []
    blocking = sum(1 for f in findings if f.get("severity") == "critical")
    head = (f"Fresh-context review: {verdict}"
            + (f" — {blocking} blocking finding(s)"
               if blocking else f" — {len(findings)} finding(s)")
            + ("" if verdict != "unknown"
               else " (no verdict marker in the reply)"))
    lines = [head]
    for finding in findings[:10]:
        lines.append(f"- {finding.get('severity')}: {finding.get('text')}")
    return "\n".join(lines)


def latest_review_verdict(steps: list[dict] | None) -> dict | None:
    """The latest review verdict recorded on a run's steps, or None.

    A review step carries the verdict in ``tool_args`` (see
    ``review_step_content``'s call sites); older runs have no review
    step and honestly report no verdict instead of a default.
    """
    for step in reversed(list(steps or [])):
        if not isinstance(step, dict) or step.get("kind") != "review":
            continue
        args = step.get("tool_args") or {}
        if isinstance(args, dict) and args.get("verdict"):
            return {"verdict": str(args.get("verdict")),
                    "findings": args.get("findings") or [],
                    "content": str(step.get("content") or "")}
    return None


# ---------------------------------------------------------------------------
# 3. Pre-flight scan — AgentShield-style, reusing existing seams
# ---------------------------------------------------------------------------

_SENSITIVE_DIR_PARTS = {".ssh", ".aws", ".gnupg"}
_FENCE_RE = re.compile(r"```(\w*)\s*\n(.*?)```", re.DOTALL)
_CODE_FENCE_LANGS = {"python", "py", "javascript", "js", "typescript",
                    "ts", "jsx", "tsx"}
_SHELL_FENCE_LANGS = {"sh", "bash", "shell", "zsh", "console"}


def _finding(severity: str, rule: str, surface: str, evidence: str,
             recommendation: str) -> dict:
    return {"severity": severity, "rule": rule, "surface": surface,
            "evidence": evidence, "recommendation": recommendation}


def _workspace_root(workspace_root: str | None) -> Path:
    if workspace_root:
        return Path(workspace_root)
    try:
        from .config import settings  # noqa: PLC0415 — lazy: settings import at call time keeps this module importable without the app config
        return Path(settings.WORKSPACE_ROOT)
    except Exception:  # noqa: BLE001 — fall back to the working directory
        return Path.cwd()


def _scan_prompt(task: str, findings: list[dict]) -> None:
    """Secrets + fenced code/shell in the prompt text."""
    from .memory.defense import scan_text  # noqa: PLC0415 — lazy: defense import at call time

    scan = scan_text(task or "")
    for hit in scan.get("findings") or []:
        # The finding names the PATTERN only — match values are never
        # echoed back, so a scan report cannot itself leak the secret.
        severity = "block" if hit.get("severity") == "block" else "warn"
        findings.append(_finding(
            severity, f"preflight/secret-in-prompt:{hit.get('pattern')}",
            "prompt",
            f"Prompt looks like it contains a {hit.get('pattern')} credential.",
            "Remove the credential from the task and pass it through "
            "the provider-key store instead."))
    for fence_lang, block in _FENCE_RE.findall(task or ""):
        lang = (fence_lang or "").strip().lower()
        if lang in _CODE_FENCE_LANGS:
            from .security_scan import scan_code  # noqa: PLC0415 — lazy

            result = scan_code(block, language=lang)
            for item in result.get("findings") or []:
                severity = "block" if item.get("severity") == "high" else "warn"
                findings.append(_finding(
                    severity, f"preflight/{item.get('rule')}", "prompt-code",
                    str(item.get("evidence") or "")[:300],
                    str(item.get("recommendation") or "")))
        elif lang in _SHELL_FENCE_LANGS:
            from .run_guardrails import classify_shell_command  # noqa: PLC0415 — lazy

            for line in (block or "").splitlines():
                verdict = classify_shell_command(line)
                if verdict.tier == "block":
                    findings.append(_finding(
                        "block", f"preflight/shell:{verdict.rule_id}",
                        "prompt-shell", line.strip()[:300],
                        verdict.recovery_hint or ""))
                elif verdict.tier == "ask":
                    findings.append(_finding(
                        "warn", f"preflight/shell:{verdict.rule_id}",
                        "prompt-shell", line.strip()[:300],
                        verdict.recovery_hint or ""))


def _scan_planned_writes(planned_writes: list[str] | None,
                         root: Path, findings: list[dict]) -> None:
    """Planned file writes: outside the workspace, or at sensitive paths."""
    from .memory.defense import secret_filename  # noqa: PLC0415 — lazy

    root_resolved = root.resolve()
    for raw in planned_writes or []:
        path = (raw or "").strip()
        if not path:
            continue
        expanded = Path(path).expanduser()
        candidate = (expanded if expanded.is_absolute()
                     else root_resolved / expanded)
        try:
            resolved = candidate.resolve()
        except (OSError, RuntimeError):
            resolved = candidate
        parts = set(resolved.parts)
        if resolved != root_resolved and root_resolved not in resolved.parents:
            findings.append(_finding(
                "block", "preflight/write-outside-workspace",
                "planned-write", path[:300],
                "Planned writes stay inside the workspace. Scope the "
                "write to a workspace path."))
            continue
        if secret_filename(path) or resolved.name in (".netrc",):
            findings.append(_finding(
                "block", "preflight/secret-filename", "planned-write",
                path[:300],
                "That filename looks like a credential store. Do not "
                "write credentials as files; use the provider-key store."))
            continue
        if parts & _SENSITIVE_DIR_PARTS:
            findings.append(_finding(
                "block", "preflight/sensitive-path", "planned-write",
                path[:300],
                "That path is a credential directory. Do not write "
                "there from an agent run."))
            continue
        if ".git" in resolved.parts:
            findings.append(_finding(
                "warn", "preflight/write-inside-git", "planned-write",
                path[:300],
                "Writing inside .git bypasses version control. Write "
                "a tracked file instead."))


def _scan_tools(tool_names: list[str] | None,
                known_tools: Any | None, findings: list[dict]) -> None:
    """Permission overreach: tools the run asks for that the runtime
    does not offer. Unknown names are refused by the turn contract
    anyway; the scan surfaces them as a warning before the run."""
    if not tool_names:
        return
    if known_tools is None:
        try:
            from .agent_runtime.tool_registry import default_registry as _default_tool_registry  # noqa: PLC0415 — lazy
            known = set(_default_tool_registry.names())
        except Exception:  # noqa: BLE001 — an unlistable registry warns, never blocks
            return
    else:
        known = {str(t) for t in known_tools}
    for name in tool_names:
        if str(name) not in known:
            findings.append(_finding(
                "warn", "preflight/unknown-tool", "tool-config",
                f"Tool {str(name)!r} is not offered by the runtime.",
                "Remove it from the run's tool list; the turn contract "
                "would refuse it anyway."))


def _scan_mcp_config(mcp_config: Any, findings: list[dict]) -> None:
    """MCP server configs: secrets in env values, destructive server
    commands. A config that is not a dict is ignored, never guessed."""
    if not isinstance(mcp_config, dict):
        return
    from .memory.defense import scan_text  # noqa: PLC0415 — lazy
    from .run_guardrails import classify_shell_command  # noqa: PLC0415 — lazy

    for server, config in mcp_config.items():
        if not isinstance(config, dict):
            continue
        env = config.get("env") or {}
        if isinstance(env, dict):
            for key, value in env.items():
                scan = scan_text(str(value or ""))
                for hit in scan.get("findings") or []:
                    severity = "block" if hit.get("severity") == "block" else "warn"
                    findings.append(_finding(
                        severity,
                        f"preflight/mcp-secret:{hit.get('pattern')}",
                        "mcp-config",
                        f"MCP server {server!r} env {key!r} looks like it "
                        f"holds a {hit.get('pattern')} credential.",
                        "Move the value to the provider-key store and "
                        "reference it instead of inlining it."))
        command = config.get("command") or ""
        args = config.get("args") or []
        command_line = " ".join([str(command)] + [str(a) for a in args])
        if command_line.strip():
            verdict = classify_shell_command(command_line)
            if verdict.tier == "block":
                findings.append(_finding(
                    "block", f"preflight/mcp-command:{verdict.rule_id}",
                    "mcp-config", command_line[:300],
                    verdict.recovery_hint or ""))
            elif verdict.tier == "ask":
                findings.append(_finding(
                    "warn", f"preflight/mcp-command:{verdict.rule_id}",
                    "mcp-config", command_line[:300],
                    verdict.recovery_hint or ""))


def preflight_scan(task: str, tool_names: list[str] | None = None,  # noqa: PLR0913, PLR0917 — the scan takes the prompt, the tool list, the planned writes, the MCP config, the workspace root and the known-tool set; callers pass them by keyword
                   planned_writes: list[str] | None = None,
                   mcp_config: Any = None,
                   workspace_root: str | None = None,
                   known_tools: Any | None = None) -> dict:
    """Scan a run BEFORE it executes.

    Returns ``{"verdict", "blocked", "findings"}`` where verdict is
    ``block`` (a blocking finding exists — do not start the run),
    ``warn`` (warnings only — the run may proceed), or ``allow``.
    Every check reuses an existing seam (see the module docstring);
    nothing here invents a rule list. Findings never carry secret
    values — only pattern names and redacted evidence.
    """
    findings: list[dict] = []
    _scan_prompt(task or "", findings)
    _scan_planned_writes(planned_writes, _workspace_root(workspace_root),
                         findings)
    _scan_tools(tool_names, known_tools, findings)
    _scan_mcp_config(mcp_config, findings)
    if any(f["severity"] == "block" for f in findings):
        verdict = "block"
    elif findings:
        verdict = "warn"
    else:
        verdict = "allow"
    return {"verdict": verdict, "blocked": verdict == "block",
            "findings": findings}


def format_preflight_findings(scan: dict) -> str:
    """Render a scan as the text of the run's blocking/warning step."""
    findings = scan.get("findings") or []
    lines = [f"Pre-flight scan: {scan.get('verdict')} "
             f"({len(findings)} finding(s))."]
    for finding in findings:
        lines.append(
            f"- [{finding.get('severity')}] {finding.get('rule')} "
            f"({finding.get('surface')}): {finding.get('evidence')}")
        if finding.get("recommendation"):
            lines.append(f"  Fix: {finding.get('recommendation')}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 2. Remember step — deterministic, quote-backed extraction
# ---------------------------------------------------------------------------

_LEARNING_LINE_RE = re.compile(r"^\s*learning\s*:\s*(.+?)\s*$",
                               re.IGNORECASE | re.MULTILINE)
_WRITE_TOOLS = ("write_file", "edit_file")
_MAX_LESSONS_PER_RUN = 10
_QUOTE_CAP = 500


def _single_line(text: str) -> str:
    return " ".join((text or "").split())


def _touched_files(steps: list[dict]) -> list[str]:
    files: list[str] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        if step.get("kind") != "tool_call":
            continue
        if str(step.get("tool") or "") not in _WRITE_TOOLS:
            continue
        args = step.get("tool_args") or {}
        path = args.get("path") if isinstance(args, dict) else None
        if path and str(path) not in files:
            files.append(str(path))
    return files


def extract_run_lessons(task: str, steps: list[dict] | None,
                        run_id: str = "") -> list[dict]:
    """Extract candidate lessons from a finished run's steps.

    Deterministic and quote-backed — no model call, nothing invented:

    * an explicit ``Learning: ...`` line in an answer/done step
      becomes a lesson quoting that line;
    * an ``error`` step in a run that went on to finish (a later
      ``done``/``answer`` step exists) becomes a ``gotcha`` quoting
      the error — the run recovered, and what failed is worth
      remembering.

    Returns ``[{title, body, kind, quote, source_step}]``, at most 10,
    deduped by quote. A run with no Learning lines and no recovered
    error yields ``[]`` — a clean run teaches nothing, and the
    remember step stores nothing for it.
    """
    steps = [s for s in (steps or []) if isinstance(s, dict)]
    lessons: list[dict] = []
    seen_quotes: set[str] = set()

    def _add(kind: str, title: str, body: str, quote: str,
             source_step: int) -> None:
        key = _single_line(quote)[:400]
        if not key or key in seen_quotes:
            return
        seen_quotes.add(key)
        lessons.append({"title": _single_line(title)[:120] or "Run lesson",
                        "body": body, "kind": kind, "quote": quote,
                        "source_step": source_step})

    for index, step in enumerate(steps):
        if step.get("kind") not in ("answer", "done"):
            continue
        for line in _LEARNING_LINE_RE.findall(str(step.get("content") or "")):
            clean = _single_line(line)
            if not clean:
                continue
            _add("gotcha", clean,
                 f"Learning recorded from run {run_id or '(unknown)'}:\n\n"
                 f"{clean}\n\nTask: {_single_line(task)[:200]}",
                 clean, index)
    finished_at = None
    for index, step in enumerate(steps):
        if step.get("kind") in ("done", "answer"):
            finished_at = index
            break
    if finished_at is not None:
        for index, step in enumerate(steps[:finished_at]):
            if step.get("kind") != "error":
                continue
            quote = _single_line(str(step.get("content") or ""))[:_QUOTE_CAP]
            if not quote:
                continue
            _add("gotcha",
                 f"Recovered from: {quote[:80]}",
                 f"During run {run_id or '(unknown)'} this failed:\n\n"
                 f"{quote}\n\nThe run recovered and finished afterwards.",
                 quote, index)
    return lessons[:_MAX_LESSONS_PER_RUN]


async def remember_run(run_id: str, user_id: str, task: str | None = None,
                       steps: list[dict] | None = None,
                       project_id: str | None = None) -> dict:
    """Run the remember step for one finished run.

    Loads the run row (own session) when task/steps are not given;
    a missing run or a run owned by another account raises
    ValueError. Lessons already stored for this run (same
    ``source: run:<id>``) are never stored twice — the step is
    idempotent. Each candidate is saved through the existing P3-15
    ``save_learning`` (personal scope, secret-bearing bodies refused
    by that seam and reported as skipped, never stored). Returns
    ``{"run_id", "stored", "skipped"}``.
    """
    from .database import AsyncSessionLocal  # noqa: PLC0415 — lazy
    from .learnings import list_learnings, save_learning  # noqa: PLC0415 — lazy
    from .models import AgentRun  # noqa: PLC0415 — lazy

    source = f"run:{run_id}"
    if task is None or steps is None:
        async with AsyncSessionLocal() as db:
            row = await db.get(AgentRun, run_id)
            if row is None or row.user_id != user_id:
                raise ValueError("Run not found")
            task = task if task is not None else (row.title or "")
            if steps is None:
                try:
                    steps = json.loads(row.steps_json or "[]")
                except (ValueError, TypeError, RecursionError):
                    steps = []
    files = _touched_files(steps or [])

    def _store() -> dict:
        # FIX29-B: the learnings scan + saves are synchronous file
        # IO; one thread hop for the whole step (was on the loop).
        already = [row for row in list_learnings(user_id=user_id)
                   if row.get("source") == source]
        if already:
            return {"run_id": run_id, "stored": [],
                    "skipped": [{"reason": "already stored for this run",
                                 "learning_id": row.get("filename", "")}
                                for row in already]}
        candidates = extract_run_lessons(task or "", steps or [], run_id)
        stored: list[dict] = []
        skipped: list[dict] = []
        for candidate in candidates:
            try:
                saved = save_learning(
                    candidate["title"], candidate["body"],
                    kind=candidate["kind"], scope="personal",
                    scope_id=user_id, decided_by=user_id,
                    applies_to=files,
                    reason=f"Recorded from run {run_id}.",
                    source=source)
            except ValueError as exc:
                skipped.append({"title": candidate["title"],
                                "reason": str(exc)[:200]})
                continue
            stored.append({"id": saved.get("filename", ""),
                           "title": saved.get("title", ""),
                           "kind": saved.get("kind", "")})
        return {"run_id": run_id, "stored": stored, "skipped": skipped}

    import asyncio  # noqa: PLC0415 — lazy, like the imports above

    return await asyncio.to_thread(_store)


# ---------------------------------------------------------------------------
# 4. Progressive-disclosure measurement (the mechanism already exists)
# ---------------------------------------------------------------------------

def skill_disclosure_savings(skills: list[Any] | None = None) -> dict:
    """Measure what frontmatter-first skill disclosure actually saves.

    Naive injection is every fired skill's description + full body
    (what the loop used to send); progressive injection is the real
    ``progressive_injection`` output (descriptions for all, the body
    of exactly one, under the budget). Both are computed from the
    same skill objects, so the saving is measured, not estimated.
    Token figures are chars / 4, labelled approximate. ``skills``
    defaults to the live registry — the measurement runs on Sangam's
    own skills, not a fixture.
    """
    from .skills.registry import get_registry, progressive_injection  # noqa: PLC0415 — lazy

    fired = list(skills) if skills is not None else list(
        get_registry().skills.values())

    def _field(skill: Any, name: str) -> str:
        value = getattr(skill, name, None)
        if value is None and isinstance(skill, dict):
            value = skill.get(name)
        return str(value or "")

    naive = 0
    for skill in fired:
        name = _field(skill, "name") or _field(skill, "id") or "skill"
        naive += len(f"## {name}\n")
        naive += len(_field(skill, "description"))
        naive += len(_field(skill, "prompt_template")) + 2
    progressive = progressive_injection(fired)
    progressive_chars = int(progressive.get("total_chars") or 0)
    saved = max(0, naive - progressive_chars)
    return {
        "skill_count": len(fired),
        "naive_chars": naive,
        "progressive_chars": progressive_chars,
        "saved_chars": saved,
        "saved_pct": (round(100.0 * saved / naive, 1) if naive else 0.0),
        "budget_chars": int(progressive.get("budget_chars") or 0),
        "approx_naive_tokens": naive // 4,
        "approx_progressive_tokens": progressive_chars // 4,
        "approx_saved_tokens": saved // 4,
    }


__all__ = [
    "REVIEW_VERDICTS",
    "build_review_task",
    "extract_run_lessons",
    "format_preflight_findings",
    "fresh_review_blocks",
    "latest_review_verdict",
    "parse_review_verdict",
    "preflight_scan",
    "remember_run",
    "review_step_content",
    "run_fresh_context_review",
    "skill_disclosure_savings",
]
