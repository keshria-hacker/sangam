"""Deterministic reference-resolution eval (SG-0352/SG-0353).

Chat follow-ups lean on pronouns and deictic phrases, and until this
batch the app left that resolution entirely to the provider. The
resolver in ``reference_resolution.py`` is the provider-independent
half — this module is its measurement half: pure, deterministic,
test-time only (mirrors ``current_info_eval.py``). No production
path calls it. It scores the REAL resolver against a labelled set
of fixture follow-ups:

* SG-0352 (pronouns): pronoun cases (it/that/this/them/those/he/she/
  they + possessives his/her/their/its) across multi-turn antecedents.
* SG-0353 (deictic phrases): "that", "the previous one", "same
  thing", "the same" expand to the antecedent in the provider-bound
  message.

Thresholds (recorded in RESUME.md before tuning): expansion
accuracy >= 90%, 0 false expansions on the no-deictic / no-history
slice (a case there must come back unchanged). Cases carry justified
expectations (what a reasonable reader would take the reference to
be); genuinely ambiguous phrasings are recorded as resolver
boundaries in ``reference_resolution.py`` rather than chased. Live
provider resolution is never claimed from these fixture prompts.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .reference_resolution import expand_followup_reference

# Recorded thresholds (D-CB-3, RESUME.md).
EXPANSION_THRESHOLD = 0.90
MAX_FALSE_EXPANSIONS = 0


@dataclass(frozen=True)
class EvalCase:
    """One labelled follow-up.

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


_PHOTOSYNTHESIS = _history(
    ("user", "Explain photosynthesis in simple terms"),
    ("assistant", "Photosynthesis is how plants convert sunlight into energy."),
)
_MARS = _history(
    ("user", "What is the Mars rover doing right now?"),
    ("assistant", "The rover is drilling rock samples in Jezero crater."),
    ("user", "How long has it been there?"),
    ("assistant", "It landed in February 2021."),
)
_SORT = _history(
    ("user", "Write a Python function to sort a list"),
    ("assistant", "Here is a quicksort implementation."),
)

EVAL_CASES: list[EvalCase] = [
    # --- SG-0352: pronoun cases, multi-turn antecedents. ---
    _exp("Explain that", _PHOTOSYNTHESIS,
         "Explain that [referring to: photosynthesis in simple terms]"),
    _exp("Summarize it", _PHOTOSYNTHESIS,
         "Summarize it [referring to: photosynthesis in simple terms]"),
    _exp("Explain this in more depth", _PHOTOSYNTHESIS,
         "Explain this in more depth [referring to: photosynthesis in simple terms]"),
    _exp("Compare them", _history(
        ("user", "What is the difference between TCP and UDP?"),
        ("assistant", "TCP is reliable and ordered; UDP is fast and unordered."),
    ), "Compare them [referring to: the difference between TCP and UDP]"),
    _exp("Why does he do that?", _history(
        ("user", "Tell me about Ada Lovelace"),
        ("assistant", "Ada Lovelace wrote the first algorithm."),
    ), "Why does he do that? [referring to: Ada Lovelace]",
     "he/his resolve to the person under discussion"),
    _exp("What is its capital?", _history(
        ("user", "Tell me about France"),
        ("assistant", "France is a country in Western Europe."),
    ), "What is its capital? [referring to: France]"),
    _exp("And their history?", _history(
        ("user", "Tell me about the Romans"),
        ("assistant", "The Romans built an empire across Europe."),
    ), "And their history? [referring to: the Romans]"),
    _exp("Explain that", _MARS,
         "Explain that [referring to: the Mars rover doing right now]",
         "the most recent substantive USER turn is the antecedent; the later follow-up 'How long has it been there?' is skipped"),
    _exp("Show a practical example", _SORT,
         "Show a practical example",
         "no deictic at all — the provider resolves it from the transcript"),
    # --- SG-0353: deictic phrases. ---
    _exp("Summarize the previous one", _PHOTOSYNTHESIS,
         "Summarize the previous one [referring to: photosynthesis in simple terms]"),
    _exp("Do the same thing again", _SORT,
         "Do the same thing again [referring to: a Python function to sort a list]"),
    _exp("What about the same?", _PHOTOSYNTHESIS,
         "What about the same? [referring to: photosynthesis in simple terms]"),
    _exp("Explain the previous", _PHOTOSYNTHESIS,
         "Explain the previous [referring to: photosynthesis in simple terms]"),
    _exp("That makes sense, thanks", _PHOTOSYNTHESIS,
         "That makes sense, thanks [referring to: photosynthesis in simple terms]"),
    _exp("Why?", _PHOTOSYNTHESIS, "Why?",
         "no deictic — not expanded"),
    # --- No expansion: the false-expansion slice. A trigger here is
    # a false positive (SG-0352/SG-0353). Includes the tricky
    # negatives: complementizer "that", expletive "it", no history,
    # long messages, and messages that already name their topic. ---
    _exp("I think that Python is great", _PHOTOSYNTHESIS,
         "I think that Python is great", "complementizer 'that'"),
    _exp("I believe that the plan will work", _PHOTOSYNTHESIS,
         "I believe that the plan will work", "complementizer 'that'"),
    _exp("Is it raining?", _PHOTOSYNTHESIS,
         "Is it raining?", "expletive 'it'"),
    _exp("Explain that", [], "Explain that", "no history, nothing to resolve"),
    _exp("Summarize it", [], "Summarize it", "no history"),
    _exp("What is the capital of France?", _PHOTOSYNTHESIS,
         "What is the capital of France?", "no deictic"),
    _exp("Explain photosynthesis in more depth for a beginner", _PHOTOSYNTHESIS,
         "Explain photosynthesis in more depth for a beginner",
         "already names its topic"),
    _exp("Explain that in more depth for a beginner " + "and " * 30 + "a lot more detail please", _PHOTOSYNTHESIS,
         "Explain that in more depth for a beginner " + "and " * 30 + "a lot more detail please",
         "over the 140-char follow-up bound"),
    _exp("Explain that", _history(
        ("user", "Explain that"),
        ("assistant", "Sure — what would you like explained?"),
    ), "Explain that", "the only prior turn is itself a deictic follow-up"),
]


def evaluate_reference_resolution(
    cases: list[EvalCase] | None = None,
    expander: Any = None,
) -> dict[str, Any]:
    """Score the real resolver against the labelled cases.

    Returns {accuracy, correct, total, false_expansions,
    false_negatives, ok, rows}. Each row carries the message, the
    history length, the labelled expectation, the resolver output,
    and the per-row verdict. A false expansion is an expansion on a
    case whose expected output is the message unchanged.
    """
    if cases is None:
        cases = EVAL_CASES
    expand = expander or expand_followup_reference

    rows: list[dict[str, Any]] = []
    correct = 0
    false_expansions = 0
    false_negatives = 0
    for case in cases:
        got = expand(case.message, case.history)
        passed = got == case.expected
        correct += int(passed)
        if case.expected == case.message and got != case.message:
            false_expansions += 1
        if case.expected != case.message and got == case.message:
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
        "false_expansions": false_expansions,
        "false_negatives": false_negatives,
        "ok": (
            accuracy >= EXPANSION_THRESHOLD
            and false_expansions <= MAX_FALSE_EXPANSIONS
        ),
        "rows": rows,
    }


__all__ = [
    "EVAL_CASES",
    "EXPANSION_THRESHOLD",
    "EvalCase",
    "MAX_FALSE_EXPANSIONS",
    "evaluate_reference_resolution",
]
