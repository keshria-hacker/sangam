"""Deterministic corrective-reference-resolution eval (SG-0183).

The corrective resolver in ``corrective_resolution.py`` is the
provider-independent half of follow-up understanding for
corrections — this module is its measurement half: pure,
deterministic, test-time only (mirrors
``reference_resolution_eval.py``). No production path calls it. It
scores the REAL resolver against a labelled set of fixture
corrections:

* Bare corrections ("fix it", "that's wrong") against a
  single-unit reply (resolves) and a multi-unit reply (ambiguous).
* Ordinal corrections ("step 2 is wrong", "the second code block
  is wrong", "the last part is wrong") against multi-unit replies.
* Out-of-range ordinals, which must flag rather than clamp.
* The no-target and not-corrective slices, which must come back
  unchanged.

Thresholds (recorded in RESUME.md, D-RQ2-3): resolution accuracy
>= 90%, 0 false resolutions on the ambiguous slice (an ambiguous
case must never expand to a guessed target; it must carry the
unclear flag). Live provider correction behaviour is never claimed
from these fixture prompts.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .corrective_resolution import expand_corrective_reference

# Recorded thresholds (D-RQ2-3, RESUME.md).
ACCURACY_THRESHOLD = 0.90
MAX_FALSE_RESOLUTIONS = 0

_UNCLEAR = (
    " [corrective reference unresolved: {reason} — ask the user which part "
    "they mean before changing anything]"
)


@dataclass(frozen=True)
class EvalCase:
    """One labelled correction.

    ``history`` is the prior transcript (most recent last).
    ``expected`` is the exact expanded message, or the original
    message when no expansion is expected.
    """

    message: str
    history: list[dict]
    expected: str
    note: str = ""


def _history(*turns: tuple[str, str]) -> list[dict]:
    return [{"role": role, "content": content} for role, content in turns]


def _exp(message: str, history: list[dict], expected: str, note: str = "") -> EvalCase:
    return EvalCase(message=message, history=history, expected=expected, note=note)


_CODE_BLOCK = _history(
    ("user", "Write a Python function to sort a list"),
    ("assistant", "```python\ndef sort_items(items):\n    return sorted(items)\n```"),
)
_SINGLE_PARAGRAPH = _history(
    ("user", "What is the capital of France?"),
    ("assistant", "The capital of France is Paris."),
)
_THREE_STEPS = _history(
    ("user", "How do I install the package?"),
    ("assistant", "1. Install the package.\n2. Import the module.\n3. Call the function."),
)
_THREE_PARAGRAPHS = _history(
    ("user", "Explain photosynthesis"),
    ("assistant", "Photosynthesis is how plants convert sunlight into energy.\n\nIt happens in the chloroplasts of plant cells.\n\nThe process produces oxygen as a byproduct."),
)
_TWO_CODE_BLOCKS = _history(
    ("user", "Show me two versions"),
    ("assistant", "First version:\n```python\ndef a():\n    return 1\n```\nSecond version:\n```python\ndef b():\n    return 2\n```"),
)
_CODE_AND_PROSE = _history(
    ("user", "Fix the assignment"),
    ("assistant", "Here is the fix:\n```python\nx = 1\n```\nThis sets x to one."),
)

EVAL_CASES: list[EvalCase] = [
    # --- Bare corrections that resolve (single-unit reply). ---
    _exp("fix it", _CODE_BLOCK,
         "fix it [correcting: code block 1: def sort_items(items): return sorted(items)]",
         "one code block — the only possible target"),
    _exp("That's wrong", _SINGLE_PARAGRAPH,
         "That's wrong [correcting: paragraph 1: The capital of France is Paris.]",
         "one paragraph — the only possible target"),
    # --- Ordinal corrections that resolve. ---
    _exp("Step 2 is wrong", _THREE_STEPS,
         "Step 2 is wrong [correcting: step 2: Import the module.]"),
    _exp("The second step is wrong", _THREE_STEPS,
         "The second step is wrong [correcting: step 2: Import the module.]"),
    _exp("The first paragraph is wrong", _THREE_PARAGRAPHS,
         "The first paragraph is wrong [correcting: paragraph 1: Photosynthesis is how plants convert sunlight into energy.]"),
    _exp("The last part is wrong", _THREE_STEPS,
         "The last part is wrong [correcting: step 3: Call the function.]",
         "'last part' is the last unit overall"),
    _exp("The last step is wrong", _THREE_STEPS,
         "The last step is wrong [correcting: step 3: Call the function.]"),
    _exp("The second code block is wrong", _TWO_CODE_BLOCKS,
         "The second code block is wrong [correcting: code block 2: def b(): return 2]"),
    _exp("The second one is wrong", _CODE_AND_PROSE,
         "The second one is wrong [correcting: code block 1: x = 1]",
         "'second one' is the second unit overall — the first code block"),
    _exp("The third one is wrong", _CODE_AND_PROSE,
         "The third one is wrong [correcting: paragraph 2: This sets x to one.]",
         "'third one' is the third unit overall — the second paragraph"),
    _exp("Part 1 is wrong", _THREE_STEPS,
         "Part 1 is wrong [correcting: step 1: Install the package.]"),
    # --- Ambiguous slice: flag, never guess. ---
    _exp("That's wrong", _THREE_STEPS,
         "That's wrong" + _UNCLEAR.format(
             reason="the previous reply has 3 parts and the correction does not say which one"),
         "bare correction, three steps — no ordinal to disambiguate"),
    _exp("That's wrong", _THREE_PARAGRAPHS,
         "That's wrong" + _UNCLEAR.format(
             reason="the previous reply has 3 parts and the correction does not say which one"),
         "bare correction, three paragraphs"),
    _exp("fix it", _TWO_CODE_BLOCKS,
         "fix it" + _UNCLEAR.format(
             reason="the previous reply has 4 parts and the correction does not say which one"),
         "bare correction, two code blocks plus two intro paragraphs"),
    _exp("Step 5 is wrong", _THREE_STEPS,
         "Step 5 is wrong" + _UNCLEAR.format(
             reason="there is no step 5 to correct — the previous reply has 3 steps"),
         "out-of-range ordinal — never clamped to the nearest step"),
    _exp("The fourth paragraph is wrong", _THREE_PARAGRAPHS,
         "The fourth paragraph is wrong" + _UNCLEAR.format(
             reason="there is no paragraph 4 to correct — the previous reply has 3 paragraphs"),
         "out-of-range ordinal, paragraphs"),
    # --- No target / not corrective: unchanged. ---
    _exp("fix it", [], "fix it", "no history, nothing to correct"),
    _exp("fix it", _history(
        ("user", "Write a Python function to sort a list"),
    ), "fix it", "no assistant turn to correct"),
    _exp("Explain that", _CODE_BLOCK, "Explain that",
         "not a correction — the deictic expander's job, not this one's"),
    _exp("Why?", _THREE_STEPS, "Why?", "not a correction"),
]


def evaluate_corrective_resolution(
    cases: list[EvalCase] | None = None,
    expander: Any = None,
) -> dict[str, Any]:
    """Score the real resolver against the labelled cases.

    Returns {accuracy, correct, total, false_resolutions,
    false_negatives, ok, rows}. A false resolution is an expansion
    carrying a ``[correcting: ...]`` target on a case whose expected
    output is the message unchanged or the unclear flag.
    """
    if cases is None:
        cases = EVAL_CASES
    expand = expander or expand_corrective_reference

    rows: list[dict[str, Any]] = []
    correct = 0
    false_resolutions = 0
    false_negatives = 0
    for case in cases:
        got = expand(case.message, case.history)
        passed = got == case.expected
        correct += int(passed)
        if "[correcting: " in got and "[correcting: " not in case.expected:
            false_resolutions += 1
        if "[correcting: " in case.expected and "[correcting: " not in got:
            false_negatives += 1
        rows.append({
            "message": case.message,
            "history_turns": len(case.history),
            "expected": case.expected,
            "got": got,
            "ok": passed,
            "note": case.note,
        })
    total = len(cases)
    accuracy = correct / total if total else 1.0
    return {
        "accuracy": accuracy,
        "correct": correct,
        "total": total,
        "false_resolutions": false_resolutions,
        "false_negatives": false_negatives,
        "ok": (
            accuracy >= ACCURACY_THRESHOLD
            and false_resolutions <= MAX_FALSE_RESOLUTIONS
        ),
        "rows": rows,
    }


__all__ = [
    "ACCURACY_THRESHOLD",
    "EVAL_CASES",
    "EvalCase",
    "MAX_FALSE_RESOLUTIONS",
    "evaluate_corrective_resolution",
]
