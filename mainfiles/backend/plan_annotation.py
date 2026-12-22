"""plan_annotation.py — inline plan annotation (Phase 17 P17-PLAN).

Plan mode (P8-CODE-1) explores read-only and ends with a written
plan. Until now that plan was free text the user could only read:
approve meant re-typing the task, and "skip step 3" meant hoping the
model remembered. This module makes the plan annotatable:

* :func:`parse_plan_steps` turns the plan-mode answer into ordered
  steps (the ``## Plan`` section when present, else the first list).
* :func:`apply_annotations` applies the user's per-step marks —
  edited text, a comment, skip — plus the overall decision
  (approve / reject), and builds the execution task the build run
  actually receives. Edited steps replace the originals, comments
  ride along as guidance, skipped steps become explicit do-not-do
  items. Nothing is silently dropped: unknown or duplicate step
  ids, empty edits, and approving with every step skipped are
  honest errors, not guesses.

Mechanism idea (comment on a plan step, send the feedback back into
execution) credited in docs/planning/ADAPTED_CODE_REGISTER.md A128.
Sangam's own code; no names or branding in the product.
"""
from __future__ import annotations

import re

MAX_STEPS = 30
MAX_STEP_CHARS = 500
MAX_COMMENT_CHARS = 500
MAX_TASK_CHARS = 2000

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s*(.*?)\s*$")
_PLAN_LABEL_RE = re.compile(r"^\s{0,3}(?:\*\*)?plan(?:\*\*)?\s*:\s*$",
                            re.IGNORECASE)
_NUMBERED_RE = re.compile(
    r"^\s{0,3}(?:step\s+)?\d{1,2}\s*[.)\]:]\s+(.+?)\s*$", re.IGNORECASE)
_BULLET_RE = re.compile(r"^\s{0,3}[-*•]\s+(.+?)\s*$")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
# Whole-word only: "Explanation" contains "plan" but is not a plan
# heading, and picking its list annotates the wrong steps (B98).
_PLAN_WORD_RE = re.compile(r"\bplans?\b|\bplanning\b", re.IGNORECASE)
_CHECKBOX_RE = re.compile(r"^\[[ xX]\]\s+")


def _clean(text: str) -> str:
    text = _CHECKBOX_RE.sub("", text.strip())
    text = _BOLD_RE.sub(r"\1", text).strip().strip("`").strip()
    return text[:MAX_STEP_CHARS]


def parse_plan_steps(text: str) -> list[dict]:
    """Ordered steps from a plan-mode answer; [] when there is no list.

    Prefers the list under a Plan heading/label; otherwise the first
    list in the text. Indented continuation lines fold into the step
    above them. Capped at MAX_STEPS so a runaway list stays reviewable.
    """
    lines = (text or "").splitlines()
    # Find the plan section start, if the answer has one.
    start = 0
    for i, line in enumerate(lines):
        heading = _HEADING_RE.match(line)
        if (heading and _PLAN_WORD_RE.search(heading.group(1))) \
                or _PLAN_LABEL_RE.match(line):
            start = i + 1
            break
    steps: list[str] = []
    in_list = False
    body = lines[start:]
    for idx, line in enumerate(body):
        match = _NUMBERED_RE.match(line) or _BULLET_RE.match(line)
        if match:
            in_list = True
            steps.append(_clean(match.group(1)))
            if len(steps) >= MAX_STEPS:
                break
            continue
        if in_list:
            if line.strip() and (line.startswith(("  ", "\t"))):
                # Continuation of the step above.
                steps[-1] = _clean(f"{steps[-1]} {line.strip()}")
                continue
            if not line.strip() and steps:
                # Loose list: blank lines between items are normal
                # Markdown; the list ends only when prose follows.
                nxt = next((ln for ln in body[idx + 1:] if ln.strip()),
                           "")
                if _NUMBERED_RE.match(nxt) or _BULLET_RE.match(nxt):
                    continue
            if steps:
                break  # first list ended; later lists are not the plan
    return [{"id": f"step-{i + 1}", "text": t}
            for i, t in enumerate(steps) if t]


def apply_annotations(*, task: str, steps: list[dict], decision: str,
                      annotations: list[dict] | None) -> dict:
    """Apply per-step annotations + the decision. Raises ValueError.

    Returns {status, steps, execution_task}. ``status`` is
    ``approved`` (no changes), ``approved_with_changes`` (any edit,
    skip, or comment — computed from what actually changed, never
    from the client's label), or ``rejected`` (execution_task None:
    nothing runs).
    """
    decision = {"accept": "approve", "approved": "approve",
                "yes": "approve", "decline": "reject",
                "rejected": "reject", "no": "reject"}.get(
        (decision or "").strip().lower(),
        (decision or "").strip().lower())
    if decision not in ("approve", "reject"):
        raise ValueError(
            "Choose approve to go ahead with this plan, or "
            "reject to stop it.")
    if not steps:
        raise ValueError(
            "This plan has no steps to check. Make a new plan "
            "first.")
    by_id = {s["id"]: s for s in steps}
    marks: dict[str, dict] = {}
    for ann in annotations or []:
        step_id = str((ann or {}).get("step_id") or "")
        if step_id not in by_id:
            raise ValueError(
                "That is an unknown step in this plan. Refresh "
                "the plan and try again.")
        if step_id in marks:
            raise ValueError(
                "One step was marked twice. Keep one mark for "
                "each step.")
        marks[step_id] = ann

    resolved = []
    changed = False
    for step in steps:
        ann = marks.get(step["id"], {})
        skipped = bool(ann.get("skipped"))
        text = step["text"]
        if ann.get("text") is not None:
            text = _clean(str(ann["text"]))
            if not text and not skipped:
                raise ValueError(
                    "One step was emptied. Skip that step "
                    "instead, or write what should happen.")
            if not text:
                text = step["text"]
        comment = str(ann.get("comment") or "").strip()[:MAX_COMMENT_CHARS]
        edited = text != step["text"]
        changed = changed or edited or skipped or bool(comment)
        resolved.append({
            "id": step["id"], "original_text": step["text"],
            "text": text, "comment": comment,
            "skipped": skipped, "edited": edited,
        })

    if decision == "reject":
        return {"status": "rejected", "steps": resolved,
                "execution_task": None}
    kept = [s for s in resolved if not s["skipped"]]
    if not kept:
        raise ValueError(
            "Every step is skipped, so there is nothing to do. "
            "Reject the plan instead, or keep at least one "
            "step.")
    status = "approved_with_changes" if changed else "approved"
    return {"status": status, "steps": resolved,
            "execution_task": _execution_task(task, resolved)}


def _execution_task(task: str, resolved: list[dict]) -> str:
    """The task text the build run receives — the annotated plan itself."""
    lines = [
        "Carry out this approved plan, in order. The user reviewed "
        "every step before approving; follow the steps as written "
        "here, including their guidance notes.",
        "",
        f"Original task: {(task or '').strip()[:MAX_TASK_CHARS]}",
        "",
        "Approved steps:",
    ]
    kept = [s for s in resolved if not s["skipped"]]
    for i, step in enumerate(kept, 1):
        lines.append(f"{i}. {step['text']}")
        if step["comment"]:
            lines.append(f"   Guidance from the user: {step['comment']}")
    skipped = [s for s in resolved if s["skipped"]]
    if skipped:
        lines += ["", "Do not do these skipped steps:"]
        for step in skipped:
            note = f" (user note: {step['comment']})" if step["comment"] \
                else ""
            lines.append(f"- {step['original_text']}{note}")
    lines += ["", "If a step turns out to be impossible, stop and say "
                  "why instead of silently substituting another plan."]
    return "\n".join(lines)
