"""agent_runtime/ponytail.py — Phase 3 P3-56: reuse ladder + review/audit/debt.

Pure, deterministic core (no model calls, no I/O beyond a read-only
workspace grep). Adapted from the DietrichGebert/ponytail mechanisms
(MIT, adapted as Sangam run modes/skills, no wholesale import — the
band + board and their benchmark numbers are explicitly NOT adopted).

What lives here (D-P56-1..D-P56-6):

* The reuse ladder as a decision function (``decide_rung``): before
  writing code, stop at the first rung that holds — 1. does this need
  to exist, 2. already in this codebase, 3. standard library, 4.
  native platform feature, 5. installed dependency, 6. can it be one
  line, 7. only then the minimum that works (+ one small test if it
  has logic). The ladder runs AFTER understanding the problem and
  NEVER cuts validation, error handling, security, or accessibility
  (D-P56-2): a cheap rung that would cut one of those is rejected and
  the decision falls through to rung 7 with the safeguard kept.
* ``ladder_precheck`` — the only part a run can decide without a
  model: task keywords grepped against the workspace (rung 2) or
  nothing found (undecided — rungs 3-7 are the model's job in the
  run, and the recorded step says so honestly, D-P56-5).
* Modes lite/full/ultra/off (D-P56-3): off is the current behaviour
  (no ladder step, no mode note); lite = ladder only; full = ladder
  + review; ultra = ladder + review + audit hooks.
* Review/audit findings with the ponytail shape — what the code does,
  what goes wrong, the fix, what happens if skipped — ranked
  most-important-first, plus a best-effort parser for model review
  text written in that shape.
* Debt harvest: ``shortcut:`` comments scanned out of the tree,
  ranked rot-first, each with a resolve task that links to the fix
  (a code-agent task naming file + line + ceiling + trigger).

The model runners live in ``code_agent.py`` (``run_ponytail_review_agent``
/ ``run_ponytail_audit_agent`` reuse the P3-4 review/audit machinery);
the registry skill lives in ``skills/packs/engineering/skills/ponytail/``.
"""

from __future__ import annotations

import os
import re
from contextlib import suppress
from pathlib import Path

# --------------------------------------------------------------------------
# Modes (D-P56-3)
# --------------------------------------------------------------------------

PONYTAIL_MODES = ("off", "lite", "full", "ultra")

_NON_NEGOTIABLES = ("validation", "error handling", "security", "accessibility")


def validate_ponytail_mode(mode: str | None) -> str:
    """Normalise a ponytail mode string; unknown modes are a 422, not a guess."""
    mode = {"none": "off", "light": "lite"}.get(
        (mode or "off").strip().lower(),
        (mode or "off").strip().lower())
    if mode not in PONYTAIL_MODES:
        raise ValueError(
            "Unknown ponytail mode. Choose how strongly to reuse "
            "existing code: off, lite, full or ultra.")
    return mode


def mode_capabilities(mode: str) -> dict:
    """What a mode turns on. off = current behaviour (nothing extra)."""
    mode = validate_ponytail_mode(mode)
    return {
        "ladder": mode in ("lite", "full", "ultra"),
        "review": mode in ("full", "ultra"),
        "audit_hooks": mode == "ultra",
    }


_MODE_NOTES = {
    "lite": (
        "Ponytail mode lite: apply the reuse ladder before writing "
        "code, and record the rung you stopped at in your reply."
    ),
    "full": (
        "Ponytail mode full: apply the reuse ladder before writing "
        "code and record the rung you stopped at. After the build, "
        "review the change in the ponytail shape — for each finding "
        "state what the code does, what goes wrong, the fix, and "
        "what happens if it is skipped."
    ),
    "ultra": (
        "Ponytail mode ultra: as full, plus audit hooks — flag "
        "whole-repo issues you notice while working (duplication, "
        "dead code, missing tests) as ranked audit notes, "
        "most-important-first."
    ),
}


def mode_prompt_note(mode: str) -> str:
    """Extra system text for a mode ("" for off — current behaviour)."""
    mode = validate_ponytail_mode(mode)
    return _MODE_NOTES.get(mode, "")


# --------------------------------------------------------------------------
# The reuse ladder (D-P56-1, D-P56-2)
# --------------------------------------------------------------------------

LADDER_RUNGS = (
    {"rung": 1, "name": "need", "question": "Does this need to exist at all?"},
    {"rung": 2, "name": "codebase", "question": "Is it already in this codebase?"},
    {"rung": 3, "name": "stdlib", "question": "Is it in the standard library?"},
    {"rung": 4, "name": "platform", "question": "Is it a native platform feature?"},
    {"rung": 5, "name": "dependency", "question": "Is it in an installed dependency?"},
    {"rung": 6, "name": "one-liner", "question": "Can it be one line?"},
    {"rung": 7, "name": "minimum", "question": "Only then write the minimum that works."},
)

_RUNG_ACTIONS = {
    1: "Do not build it — the goal is already met.",
    2: "Use the existing code, helper, or pattern.",
    3: "Use the standard library instead of writing your own.",
    4: "Use the native platform feature, not a workaround.",
    5: "Use the installed dependency.",
    6: "Write the one line, not a helper.",
    7: "Write the minimum that works.",
}


def decide_rung(  # noqa: PLR0913 — the ladder's inputs are its eight named options; a dict would hide them
    *,
    needed: bool = True,
    codebase_hits: list[dict] | None = None,
    stdlib_candidate: str | None = None,
    platform_candidate: str | None = None,
    dependency_candidate: str | None = None,
    one_liner: bool = False,
    has_logic: bool = False,
    cuts_non_negotiable: str | None = None,
) -> dict:
    """Decide the first ladder rung that holds (D-P56-1, D-P56-2).

    ``cuts_non_negotiable`` names a non-negotiable area
    (validation / error handling / security / accessibility) the
    cheap rung would cut. A rung that would cut one is NOT a valid
    stop: it is recorded as ``rejected_rung`` with the reason, and
    the decision falls through to rung 7 — the minimum that works
    WITH the safeguard kept. Rung 7 adds a test when the new code
    has logic (``has_logic``).
    """
    if cuts_non_negotiable is not None:
        area = cuts_non_negotiable.strip().lower()
        if area not in _NON_NEGOTIABLES:
            raise ValueError(
                "Choose which safeguard must be kept: checking "
                "inputs, handling errors, security or "
                "accessibility.")
    held: int | None = None
    evidence = ""
    if not needed:
        held, evidence = 1, "the goal is already met"
    elif codebase_hits:
        held = 2
        first = codebase_hits[0]
        evidence = f"{first.get('file')}:{first.get('line')} — {first.get('symbol')}"
    elif stdlib_candidate:
        held, evidence = 3, str(stdlib_candidate)
    elif platform_candidate:
        held, evidence = 4, str(platform_candidate)
    elif dependency_candidate:
        held, evidence = 5, str(dependency_candidate)
    elif one_liner:
        held, evidence = 6, "one clear expression"
    if held is not None and 2 <= held < 7 and cuts_non_negotiable:
        return {
            "rung": 7,
            "name": "minimum",
            "action": (f"Write the minimum that works — WITH {cuts_non_negotiable} kept."),
            "needs_test": bool(has_logic),
            "evidence": evidence,
            "rejected_rung": held,
            "rejection_reason": (
                f"Rung {held} would cut {cuts_non_negotiable}, which the "
                "ladder never cuts; that rung is not a valid stop."
            ),
        }
    rung = held if held is not None else 7
    return {
        "rung": rung,
        "name": LADDER_RUNGS[rung - 1]["name"],
        "action": _RUNG_ACTIONS[rung],
        "needs_test": bool(rung == 7 and has_logic),
        "evidence": evidence,
        "rejected_rung": None,
        "rejection_reason": "",
    }


# --------------------------------------------------------------------------
# Deterministic pre-check (D-P56-5): rung 2 by workspace grep
# --------------------------------------------------------------------------

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "into",
        "using",
        "use",
        "add",
        "make",
        "write",
        "code",
        "file",
        "files",
        "function",
        "helper",
        "review",
        "audit",
        "task",
        "please",
        "should",
        "would",
        "there",
        "which",
        "when",
        "then",
        "than",
        "also",
        "your",
        "have",
        "been",
        "does",
        "what",
        "about",
        "after",
        "before",
        "small",
    }
)

_SCAN_SUFFIXES = (".py", ".js", ".ts", ".tsx")
_SKIP_DIRS = frozenset(
    {
        "__pycache__",
        ".venv",
        ".venv-linux",
        "node_modules",
        ".git",
        ".mypy_cache",
        ".pytest_cache",
    }
)


def task_keywords(task: str) -> list[str]:
    """Code-like identifiers pulled from a task (for the rung-2 grep)."""
    found: list[str] = []
    for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", task or ""):
        lowered = token.lower()
        if lowered in _STOPWORDS or lowered in found:
            continue
        found.append(token)
        if len(found) >= 12:
            break
    return found


def _scan_files(root: Path) -> list[Path]:
    """Candidate scan files in the old sorted-rglob order.

    FIX26-B: ``sorted(root.rglob("*"))`` materialised every path in
    the tree — including .venv/node_modules/.git, which were only
    skipped AFTER enumeration — and each candidate was then read
    whole. Prune skip-dirs during the walk, collect only scan
    suffixes, sort those (identical candidate set and order), and
    let callers stream lines instead of holding whole files.
    """
    if _SKIP_DIRS.intersection(root.parts):
        return []
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS]
        for name in filenames:
            path = Path(dirpath) / name
            if path.suffix in _SCAN_SUFFIXES and path.is_file():
                found.append(path)
    found.sort()
    return found


def find_codebase_reuse(root: str | Path, keywords: list[str] | None) -> list[dict]:
    """Grep the workspace for the keywords; each hit is rung-2 evidence.

    Read-only. Skips virtualenvs, caches and node_modules. A hit is a
    file + line where the identifier actually appears.
    """
    root = Path(root)
    hits: list[dict] = []
    keywords = [k for k in (keywords or []) if len(k) >= 3]
    if not keywords or not root.is_dir():
        return hits
    patterns = [(kw, re.compile(r"\b" + re.escape(kw) + r"\b")) for kw in keywords]
    for path in _scan_files(root):
        if len(hits) >= 20:
            break
        try:
            handle = path.open(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        with handle:
            lines = enumerate(handle, start=1)
            for lineno, raw_line in lines:
                line = raw_line.rstrip("\r\n")
                for kw, pattern in patterns:
                    # Word-boundary hit implies the literal keyword
                    # is present; the substring gate skips most
                    # regex searches on most lines.
                    if kw in line and pattern.search(line):
                        hits.append(
                            {
                                "file": str(path.relative_to(root)),
                                "line": lineno,
                                "symbol": kw,
                                "text": line.strip()[:160],
                            }
                        )
                        if len(hits) >= 20:
                            break
                if len(hits) >= 20:
                    break
    return hits


def ladder_precheck(task: str, workspace_root: str | Path | None) -> dict:
    """The deterministic part of the ladder for one task (D-P56-5).

    Returns the ``decide_rung`` decision when the grep finds the code
    already in the workspace (rung 2), else an undecided decision:
    rung None, with the honest note that rungs 3-7 are the model's
    job inside the run. The pre-check never claims a rung it cannot
    know, and never decides rung 1 — "does this need to exist" needs
    judgement, not a grep.
    """
    if workspace_root is None:
        return {
            "rung": None,
            "name": "undecided",
            "action": "No workspace to pre-check; the model applies rungs 1-7 inside the run.",
            "needs_test": False,
            "evidence": "",
            "rejected_rung": None,
            "rejection_reason": "",
        }
    hits = find_codebase_reuse(workspace_root, task_keywords(task))
    if hits:
        decision = decide_rung(codebase_hits=hits)
        decision["evidence"] = f"already in this codebase: {decision['evidence']}"
        return decision
    return {
        "rung": None,
        "name": "undecided",
        "action": "No existing code found by the pre-check; the model "
        "applies rungs 3-7 inside the run.",
        "needs_test": False,
        "evidence": "",
        "rejected_rung": None,
        "rejection_reason": "",
    }


def ladder_step_content(mode: str, decision: dict) -> str:
    """Text for the recorded ``reuse_ladder`` run step (D-P56-5)."""
    rung = decision.get("rung")
    if rung is None:
        return (
            f"Reuse ladder (mode {mode}): pre-check found no existing "
            "code for this task — the run applies rungs 3-7 (stdlib, "
            "platform, installed dependency, one-liner, then the "
            "minimum that works). The ladder never cuts validation, "
            "error handling, security, or accessibility."
        )
    line = (
        f"Reuse ladder (mode {mode}): stopped at rung {rung} "
        f"({decision.get('name')}) — {decision.get('action')} "
        f"Evidence: {decision.get('evidence') or 'none recorded'}."
    )
    if decision.get("rejected_rung"):
        line += f" Rejected rung {decision['rejected_rung']}: {decision['rejection_reason']}"
    if decision.get("needs_test"):
        line += " One small test is required: the new code has logic."
    return line


# --------------------------------------------------------------------------
# Review / audit findings — what / what goes wrong / fix / if skipped
# --------------------------------------------------------------------------

_SEVERITY_RANK = {"critical": 0, "major": 1, "minor": 2}
_SEVERITY_ALIASES = {"must": "critical", "should": "major", "nice": "minor"}


def normalize_severity(severity: str) -> str:
    """critical/major/minor, accepting the Must/Should/Nice aliases."""
    key = (severity or "").strip().lower()
    if key in _SEVERITY_RANK:
        return key
    if key in _SEVERITY_ALIASES:
        return _SEVERITY_ALIASES[key]
    raise ValueError(
        "Choose how serious this finding is: critical, major "
        "or minor.")


def ponytail_finding(
    *, what: str, problem: str, fix: str, if_skipped: str, severity: str = "major"
) -> dict:
    """One review finding. Every field is required — a finding without
    a fix, or without what happens if it is skipped, is not a finding."""
    fields = {"what": what, "problem": problem, "fix": fix, "if_skipped": if_skipped}
    for _name, value in fields.items():
        if not str(value or "").strip():
            raise ValueError(
                "Write every part of the review finding: what it "
                "is, what goes wrong, the fix, and what happens "
                "if it is skipped.")
    return {
        "severity": normalize_severity(severity),
        **{k: str(v).strip() for k, v in fields.items()},
    }


def rank_findings(findings: list[dict] | None) -> list[dict]:
    """Most-important-first: critical, then major, then minor; stable
    within a severity (the order the reviewer wrote them)."""
    ordered = sorted(
        (f for f in (findings or [])),
        key=lambda f: _SEVERITY_RANK.get(normalize_severity(str(f.get("severity", "major"))), 1),
    )
    return ordered


def format_ponytail_finding(finding: dict) -> str:
    """One finding as a line: what it does, what goes wrong, the fix,
    and what happens if it is skipped."""
    return (
        f"- [{finding['severity']}] {finding['what']}: "
        f"{finding['problem']} Fix: {finding['fix']} "
        f"If skipped: {finding['if_skipped']}"
    )


def format_ponytail_review(findings: list[dict], verdict: str) -> str:
    """Render ranked findings + verdict for a review step."""
    ranked = rank_findings(findings)
    lines = [
        f"Ponytail review — verdict: {verdict} ({len(ranked)} finding(s), most-important-first)"
    ]
    lines.extend(format_ponytail_finding(f) for f in ranked)
    if not ranked:
        lines.append(
            "No structured findings were parsed from the review "
            "text — the full review text is in the run's done step."
        )
    return "\n".join(lines)


def audit_top_actions(findings: list[dict] | None, n: int = 3) -> list[str]:
    """The audit's short verdict: the fixes of the top-N ranked findings."""
    return [f["fix"] for f in rank_findings(findings)[: max(1, n)]]


_LABEL_RE = re.compile(
    r"^(what|problem|what goes wrong|fix|if skipped|if we skip it)"
    r"\s*:\s*(.*)$",
    re.IGNORECASE,
)
_SEVERITY_RE = re.compile(r"\b(critical|major|minor|must|should|nice)\b", re.IGNORECASE)
_BULLET_RE = re.compile(r"^[-*•\d.)\s]+")
_BRACKET_SEVERITY_RE = re.compile(r"^\[(critical|major|minor|must|should|nice)\]\s*", re.IGNORECASE)
_SCOPE_PREFIX_RE = re.compile(
    r"^[A-Za-z_][\w.]*\s*:\s*(?=(what|problem|what goes wrong|fix|"
    r"if skipped|if we skip it)\b)",
    re.IGNORECASE,
)


def _label_match(raw: str) -> tuple[str, str, str | None] | None:
    """Match a ``Label: value`` line, tolerating review-text prefixes.

    Real model output prefixes findings with a bullet, a severity
    bracket (``[critical]``) and/or a scope (``save_user:``) before
    the label — ``- [critical] save_user: What: ...``. All three are
    stripped before the label is read; the bracket severity is
    returned when present.
    """
    line = _BULLET_RE.sub("", (raw or "").strip())
    severity: str | None = None
    bracket = _BRACKET_SEVERITY_RE.match(line)
    if bracket:
        severity = normalize_severity(bracket.group(1))
        line = line[bracket.end() :]
    line = _SCOPE_PREFIX_RE.sub("", line)
    match = _LABEL_RE.match(line)
    if match is None:
        return None
    return match.group(1).lower(), match.group(2).strip(), severity


def parse_review_findings(text: str) -> list[dict]:
    """Parse model review text written in the ponytail shape into findings.

    A finding starts at a ``What:`` line; ``Problem:`` / ``What goes
    wrong:``, ``Fix:`` and ``If skipped:`` / ``If we skip it:`` fill
    it in. Severity is read from the What line when present
    (``[critical]`` / ``critical:``), else ``major``. Text with no
    labelled blocks parses to [] — the caller says so honestly
    instead of inventing findings.
    """
    findings: list[dict] = []
    current: dict[str, str] | None = None
    severity = "major"

    def _flush() -> None:
        nonlocal current
        if current is None:
            return
        # Incomplete block: not a finding, dropped honestly.
        with suppress(ValueError):
            findings.append(ponytail_finding(severity=severity, **current))
        current = None

    for raw in (text or "").splitlines():
        matched = _label_match(raw)
        if matched is None:
            if current is not None and raw.strip():
                current["problem"] += " " + raw.strip()
            continue
        label, value, bracket_severity = matched
        if label == "what":
            _flush()
            current = {"what": value, "problem": "", "fix": "", "if_skipped": ""}
            if bracket_severity is not None:
                severity = bracket_severity
            else:
                found = _SEVERITY_RE.search(value)
                severity = normalize_severity(found.group(1)) if found else "major"
            current["what"] = _SEVERITY_RE.sub("", current["what"]).strip(" []:").strip()
        elif current is not None:
            if label in ("problem", "what goes wrong"):
                current["problem"] = value
            elif label == "fix":
                current["fix"] = value
            elif label in ("if skipped", "if we skip it"):
                current["if_skipped"] = value
    _flush()
    return rank_findings(findings)


# --------------------------------------------------------------------------
# Debt harvest — `shortcut:` comments into a ranked ledger
# --------------------------------------------------------------------------

_SHORTCUT_RE = re.compile(r"shortcut:\s*(?P<ceiling>[^,]+?)\s*,\s*(?P<trigger>.*)$")


def debt_resolve_task(item: dict) -> str:
    """The resolve action for a debt item: a code-agent task that links
    straight to the fix (file + line + ceiling + trigger)."""
    return (
        f"Resolve the shortcut debt in {item['file']}:{item['line']} — "
        f"ceiling: {item['ceiling']}; upgrade when: {item['trigger']}. "
        "Replace the shortcut with the proper implementation and remove "
        "the `shortcut:` comment, then add or update a test if the new "
        "logic has any."
    )


def rank_debt(items: list[dict] | None) -> list[dict]:
    """Rot first (debt with no upgrade trigger), then file, then line."""
    return sorted(
        (i for i in (items or [])),
        key=lambda i: (0 if i.get("rot") else 1, str(i.get("file", "")), int(i.get("line", 0))),
    )


def harvest_debt(workspace_root: str | Path) -> dict:
    """Scan the tree for ``shortcut:`` comments (read-only grep).

    Same marker semantics as ``skills.minimalism.scan_shortcuts``
    (``shortcut: <ceiling>, <upgrade trigger>``; rot when the trigger
    is empty or the literal ``no-trigger``), extended to ``.js`` /
    ``.ts`` / ``.tsx`` as well as ``.py``. Returns ranked items
    (rot-first), each carrying its resolve task, plus counts.
    """
    root = Path(workspace_root)
    found: list[dict] = []
    if not root.is_dir():
        return {"items": [], "count": 0, "rot_count": 0}
    for path in _scan_files(root):
        try:
            handle = path.open(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        with handle:
            for lineno, raw_line in enumerate(handle, start=1):
                line = raw_line.rstrip("\r\n")
                if "shortcut:" not in line:
                    continue
                match = _SHORTCUT_RE.search(line)
                if not match:
                    continue
                trigger = match.group("trigger").strip()
                item = {
                    "file": str(path.relative_to(root)),
                    "line": lineno,
                    "ceiling": match.group("ceiling").strip(),
                    "trigger": trigger,
                    "rot": (not trigger) or trigger.lower() == "no-trigger",
                }
                item["resolve_task"] = debt_resolve_task(item)
                found.append(item)
    ranked = rank_debt(found)
    return {
        "items": ranked,
        "count": len(ranked),
        "rot_count": sum(1 for item in ranked if item["rot"]),
    }
