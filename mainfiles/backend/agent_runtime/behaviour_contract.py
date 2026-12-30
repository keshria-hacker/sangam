"""Behaviour contract for the agent loop (Phase 3 P3-60).

Adapted, in Sangam's own words, from the four principles of the
surveyed Karpathy-guidelines source (MIT; credited in
THIRD_PARTY_NOTICES.md + the adapted-code register — no Karpathy
name or branding anywhere in the product). The principles land as
Sangam's own run contract: the loop prompt carries them, every run
closes with a recorded contract step, and the diff review step
flags changed lines that do not trace to the request.

The contract biases toward caution over speed, exactly as the
source warns — so trivial tasks take a lite path (D-P60-4) instead
of the full ceremony. Nothing here is model judgement where a
deterministic check will do: the completion parse reads the
model's own close-out sections, and the surgical flag is a
keyword-overlap check over the unified diff.
"""

from __future__ import annotations

import re
from typing import Any

# --------------------------------------------------------------------------
# The contract, in Sangam's own words (D-P60-1)
# --------------------------------------------------------------------------

BEHAVIOUR_CONTRACT = """Behaviour contract — how this agent works:
1. Think before coding. State your assumptions up front, name the
   interpretations when the request is ambiguous, and push back or
   stop when you are confused — never assume silently and never hide
   confusion.
2. Simplest change that works. Write the minimum code that solves
   the problem and nothing speculative. No new abstraction for code
   used once; if 200 lines could be 50, rewrite it to 50. A senior
   engineer reading the diff should not call it overcomplicated.
3. Surgical changes only. Touch only what the request needs. Do not
   "improve" adjacent code, comments, or formatting. Match the
   existing style. Mention unrelated dead code; do not delete it.
   Clean up only the orphans your own changes created. Every
   changed line must trace to the request.
4. Goals you can verify. Turn the request into success criteria
   before you start, one line each: `[step] → verify: [check]`.
   Loop until the checks pass; do not report done on a feeling.

Close every run with these three sections, in this shape:
Assumptions:
- <one assumption per line>
Success criteria:
- [step] → verify: [check]
Changed lines:
- <file>:<line> — <why this line traces to the request>"""

# The surgical rule, carried into the review prompt (D-P60-3).
# The deterministic flag runs alongside it when a diff is supplied.
SURGICAL_REVIEW_RULE = """Surgical-changes rule: every changed line must trace to the
request. Flag any changed line that does not — a drive-by
"improvement", a reformat, an unrelated deletion — and say what
it is. A flagged line is surfaced for a human to judge; it is
never silently reverted."""


# --------------------------------------------------------------------------
# Trivial-task lite path (D-P60-4)
# --------------------------------------------------------------------------

_TRIVIAL_WORDS = (
    "typo",
    "spelling",
    "wording",
    "comment",
    "docstring",
    "docs",
    "rename",
    "typo-fix",
)
_CHANGE_VERBS = (
    "add",
    "fix",
    "implement",
    "refactor",
    "build",
    "create",
    "change",
    "update",
    "remove",
    "delete",
    "write",
    "move",
    "migrate",
)
_QUESTION_WORDS = ("what", "why", "how", "which", "where", "when")


def is_trivial_task(task: str) -> bool:
    """True when the task is small enough for the lite contract.

    ≤ 12 words AND (matches a trivial pattern — typo / spelling /
    wording / comment / docs-only / single rename — or asks a
    question with no code-change verb). Anything bigger takes the
    full ceremony. The lite path still records a contract step
    (``lite: true``); it only relaxes how much the step must hold.
    """
    text = (task or "").strip()
    words = re.findall(r"[a-z0-9]+", text.lower())
    if not words or len(words) > 12:
        return False
    lowered = text.lower()
    if any(word in lowered for word in _TRIVIAL_WORDS):
        return True
    if text.endswith("?") or words[0] in _QUESTION_WORDS:
        return not any(verb in words for verb in _CHANGE_VERBS)
    return False


# --------------------------------------------------------------------------
# Completion-contract parsing (D-P60-2)
# --------------------------------------------------------------------------

_SECTION_RES = {
    "assumptions": re.compile(r"^\s*(?:#{1,3}\s*)?assumptions\s*:\s*$", re.IGNORECASE),
    "criteria": re.compile(r"^\s*(?:#{1,3}\s*)?success criteria\s*:\s*$", re.IGNORECASE),
    "changed_lines": re.compile(r"^\s*(?:#{1,3}\s*)?changed lines\s*:\s*$", re.IGNORECASE),
}
_BULLET_RE = re.compile(r"^\s*(?:[-*]|\d+[.)])\s+(.*\S)\s*$")
_CRITERION_RE = re.compile(r"^(.*?)\s*(?:→|->)\s*verify\s*:\s*(.+)$", re.IGNORECASE)
_VERIFY_ONLY_RE = re.compile(r"^(.*?)\s*verify\s*:\s*(.+)$", re.IGNORECASE)
_CHANGED_LINE_RE = re.compile(r"^(.+?):(\d+)\s*(?:[—–\-:]\s*)?(.*)$")


def _section_lines(text: str, section: str) -> list[str]:
    """Bullet lines under one close-out section (empty when absent)."""
    current = None
    found: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        for name, pattern in _SECTION_RES.items():
            if pattern.match(line):
                current = name
                break
        else:
            if current == section:
                match = _BULLET_RE.match(raw)
                if match:
                    found.append(match.group(1).strip())
                elif line and not line.startswith("#"):
                    # A non-bullet line ends the section list.
                    current = None
            continue
        if current != section:
            continue
    return found


def _parse_criterion(line: str) -> dict[str, str]:
    """One success-criteria line → ``{"step": ..., "verify": ...}``."""
    match = _CRITERION_RE.match(line) or _VERIFY_ONLY_RE.match(line)
    if match:
        return {"step": match.group(1).strip(), "verify": match.group(2).strip()}
    return {"step": line.strip(), "verify": ""}


def _parse_changed_line(line: str) -> dict[str, Any] | None:
    """One changed-line entry → ``{"file", "line", "reason"}``."""
    match = _CHANGED_LINE_RE.match(line)
    if not match:
        return None
    try:
        number = int(match.group(2))
    except ValueError:
        return None
    return {"file": match.group(1).strip(), "line": number, "reason": match.group(3).strip()}


def parse_run_contract(
    answer: str, task: str = "", touched_files: list[str] | None = None
) -> dict[str, Any]:
    """Parse a run's close-out sections into the contract record.

    Never invents fields: a section the model did not state records
    as an empty list and ``contract_complete`` is False. ``lite``
    follows :func:`is_trivial_task`. A full run is complete when it
    states assumptions, at least one criterion with a real check,
    and a changed-line trace for every file it touched (a run that
    touched nothing has nothing to trace). A lite run is complete
    with a single verified criterion.
    """
    assumptions = _section_lines(answer, "assumptions")
    criteria = [_parse_criterion(line) for line in _section_lines(answer, "criteria")]
    changed = [
        entry
        for line in _section_lines(answer, "changed_lines")
        if (entry := _parse_changed_line(line)) is not None
    ]
    touched = list(touched_files or [])
    lite = is_trivial_task(task)
    verified = [c for c in criteria if c["verify"]]
    if lite:
        complete = len(verified) >= 1
    else:
        traced = {entry["file"] for entry in changed}
        complete = (
            len(assumptions) >= 1
            and len(verified) >= 1
            and all(
                any(t == f or t.endswith("/" + f) or f.endswith("/" + t) for f in traced)
                for t in touched
            )
        )
    return {
        "assumptions": assumptions,
        "criteria": criteria,
        "changed_lines": changed,
        "touched_files": touched,
        "lite": lite,
        "contract_complete": complete,
    }


def format_contract_step(contract: dict[str, Any]) -> str:
    """Human-readable content for the recorded contract step."""
    mode = "lite" if contract.get("lite") else "full"
    assumptions = contract.get("assumptions") or []
    criteria = contract.get("criteria") or []
    changed = contract.get("changed_lines") or []
    lines = [
        f"Behaviour contract ({mode}): {len(assumptions)} assumption(s), "
        f"{len(criteria)} success criteria, {len(changed)} changed "
        f"line(s) traced."
    ]
    if assumptions:
        lines.append("Assumptions:")
        lines.extend(f"- {item}" for item in assumptions)
    if criteria:
        lines.append("Success criteria:")
        for item in criteria:
            check = f" → verify: {item['verify']}" if item.get("verify") else ""
            lines.append(f"- {item.get('step', '')}{check}")
    if changed:
        lines.append("Changed lines:")
        for entry in changed:
            reason = f" — {entry['reason']}" if entry.get("reason") else ""
            lines.append(f"- {entry['file']}:{entry['line']}{reason}")
    if not contract.get("contract_complete"):
        missing = []
        if not assumptions:
            missing.append("assumptions")
        if not any(c.get("verify") for c in criteria):
            missing.append("a success criterion with a check")
        if not contract.get("lite") and contract.get("touched_files") and not changed:
            missing.append("changed-lines traceability")
        lines.append(
            "Contract incomplete: missing " + (", ".join(missing) if missing else "unknown") + "."
        )
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Surgical-changes flag (D-P60-3)
# --------------------------------------------------------------------------

_STOPWORDS = frozenset(
    {
        "that",
        "with",
        "from",
        "this",
        "have",
        "will",
        "when",
        "then",
        "into",
        "your",
        "their",
        "there",
        "about",
        "after",
        "before",
        "should",
        "would",
        "could",
        "please",
        "under",
        "over",
        "also",
        "make",
        "take",
        "give",
        "just",
        "more",
        "than",
        "them",
        "they",
        "been",
        "were",
        "what",
        "code",
        "file",
        "line",
        "change",
    }
)
_FILE_RE = re.compile(r"^\+\+\+ b/(.+)$")
_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def _request_keywords(request: str) -> set[str]:
    """Words that tie a changed line to the request (≥ 4 chars)."""
    words = {
        w
        for w in re.findall(r"[a-z0-9]+", (request or "").lower())
        if len(w) >= 4 and w not in _STOPWORDS
    }
    return words


def _path_tokens(path: str) -> set[str]:
    """Word tokens from a file path (``behaviour_contract.py`` → both)."""
    return {t for t in re.split(r"[^a-z0-9]+", path.lower()) if len(t) >= 4 and t not in _STOPWORDS}


def _is_noise_line(line: str) -> bool:
    """Blank or comment-only added lines carry no behaviour."""
    stripped = line.strip()
    return (
        not stripped or stripped.startswith(("#", "//", "*", "<!--")) or stripped in ("*/", "-->")
    )


def flag_untraced_lines(request: str, diff_text: str) -> dict[str, Any]:
    """Flag added diff lines that do not trace to the request.

    Deterministic keyword overlap: an added line traces when a
    request keyword appears in the line, or when a request keyword
    exactly equals a token of the file path (the change is in a
    file the request names). Blank and comment-only lines are never
    flagged. The result is a surface-only flag — nothing here
    reverts or blocks. Returns ``{"checked": n, "flags":
    [{"file", "line", "text"}]}``.
    """
    keywords = _request_keywords(request)
    checked = 0
    flags: list[dict[str, Any]] = []
    current_file = ""
    new_line = 0
    for raw in (diff_text or "").splitlines():
        file_match = _FILE_RE.match(raw)
        if file_match:
            current_file = file_match.group(1).strip()
            continue
        hunk_match = _HUNK_RE.match(raw)
        if hunk_match:
            new_line = int(hunk_match.group(1))
            continue
        if raw.startswith("+++") or raw.startswith("---"):
            continue
        if raw.startswith("+"):
            text = raw[1:]
            if not _is_noise_line(text):
                checked += 1
                line_traces = any(token in text.lower() for token in keywords)
                path_traces = bool(keywords & _path_tokens(current_file))
                if not line_traces and not path_traces:
                    flags.append(
                        {"file": current_file, "line": new_line, "text": text.strip()[:200]}
                    )
            new_line += 1
        elif raw.startswith("-"):
            continue
        else:
            new_line += 1
    return {"checked": checked, "flags": flags}


def format_surgical_review(result: dict[str, Any]) -> str:
    """Human-readable content for the recorded surgical review step."""
    flags = result.get("flags") or []
    checked = result.get("checked") or 0
    if not flags:
        return (
            f"Surgical-changes check: all {checked} added line(s) "
            "trace to the request. No drive-by changes found."
        )
    lines = [
        f"Surgical-changes check: {len(flags)} of {checked} added "
        "line(s) do not trace to the request — flagged for review "
        "only, nothing was reverted:"
    ]
    lines.extend(f"- {flag['file']}:{flag['line']}: {flag['text']}" for flag in flags)
    return "\n".join(lines)
