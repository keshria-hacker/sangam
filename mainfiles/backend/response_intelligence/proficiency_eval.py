"""Deterministic proficiency-inference eval (SG-0178).

The proficiency signal in ``proficiency.py`` is the
provider-independent half of adaptive technical depth — this module
is its measurement half: pure, deterministic, test-time only
(mirrors ``reference_resolution_eval.py``). No production path
calls it. It scores the REAL inference against a labelled set of
fixture conversations:

* Explicit self-stated level (beginner / expert), current turn and
  history, including most-recent-wins and explicit-beats-density.
* Inferred level from terminology density + prior topic depth
  (code fences, long detailed questions, repeated topics).
* The ambiguous slice: mixed-signal and too-little-signal cases
  that must land intermediate — never a confident beginner/expert
  call on a guess.

Thresholds (recorded in RESUME.md, D-RQ2-2): inference accuracy
>= 90%, 0 false confident calls on the ambiguous slice. Live
provider depth adaptation is never claimed from these fixture
conversations.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .proficiency import Proficiency, infer_proficiency

# Recorded thresholds (D-RQ2-2, RESUME.md).
ACCURACY_THRESHOLD = 0.90
MAX_FALSE_CONFIDENT = 0


@dataclass(frozen=True)
class EvalCase:
    """One labelled conversation.

    ``history`` is the prior transcript (most recent last);
    ``message`` is the current user message. ``expected`` is the
    proficiency level a reasonable reader would infer.
    """

    message: str
    history: list[dict]
    expected: str
    note: str = ""


def _history(*turns: tuple[str, str]) -> list[dict]:
    return [{"role": role, "content": content} for role, content in turns]


def _case(message: str, history: list[dict], expected: str, note: str = "") -> EvalCase:
    return EvalCase(message=message, history=history, expected=expected, note=note)


EVAL_CASES: list[EvalCase] = [
    # --- Explicit self-stated level: beginner. ---
    _case("I'm a beginner, how do I start with Python?", [],
          "beginner", "explicit beginner in the current turn"),
    _case("What is a variable?", _history(
        ("user", "I've never programmed before"),
    ), "beginner", "explicit beginner in history"),
    _case("I'm new to Docker, can you explain containers?", [],
          "beginner", "explicit 'new to'"),
    # --- Inferred beginner: short simple questions, no terminology. ---
    _case("What is a website?", _history(
        ("user", "What is a computer?"),
        ("user", "What is the internet?"),
    ), "beginner", "short simple questions, zero terminology density"),
    _case("Explain photosynthesis in simple terms", [],
          "beginner", "short simple question, zero terminology density"),
    # --- Explicit self-stated level: expert. ---
    _case("I'm an expert in distributed systems, how do I tune consensus timeouts?", [],
          "expert", "explicit expert in the current turn"),
    _case("How do I tune the scheduler?", _history(
        ("user", "I have years of experience with Kubernetes"),
    ), "expert", "explicit expert in history"),
    # --- Inferred expert: terminology density + topic depth. ---
    _case("How do I fix the recursion limit?", _history(
        ("user", "Here is my function:\n```python\ndef sort_items(items):\n    return sorted(items)\n```\nWhy is the quicksort recursion depth blowing the stack?"),
    ), "expert", "code fence + dense terminology (quicksort, recursion, stack)"),
    _case("How does the garbage collector handle cyclic references in a concurrent runtime, and what are the latency trade-offs of a generational design in production?", [],
          "expert", "long detailed question, dense terminology"),
    _case("Can you go deeper on TCP retransmission?", _history(
        ("user", "Explain TCP congestion control in depth"),
        ("user", "How does TCP handle congestion?"),
        ("user", "What is congestion control?"),
    ), "expert", "repeated topic + detail trigger + terminology density"),
    # --- Explicit precedence: most recent statement wins; explicit
    # beats density. ---
    _case("How do I optimise this?", _history(
        ("user", "I'm a beginner with Python"),
        ("user", "Actually I've been doing this for years now"),
    ), "expert", "most recent explicit statement wins"),
    _case("What do those words mean?", _history(
        ("user", "I'm a beginner, but I keep hearing about async functions and recursion and polymorphism"),
    ), "beginner", "explicit beginner beats expert-looking terminology"),
    # --- Ambiguous slice: mixed or too little signal — must land
    # intermediate, never a confident call. ---
    _case("What is an API?", [], "intermediate",
          "one technical word in a four-word question — not expertise"),
    _case("How do I implement a recursive descent parser with memoization?", _history(
        ("user", "What is Python?"),
    ), "intermediate",
     "dense current question over a beginner history — mixed signals"),
    _case("Hello", [], "intermediate", "too little signal"),
    _case("How do I deploy a web app?", [], "intermediate",
          "one technical word, short question — neither shallow nor deep"),
    _case("Can you explain in detail how photosynthesis works and why plants need sunlight, water and carbon dioxide to grow and produce oxygen for us to breathe every day?", [],
          "intermediate", "long question, zero terminology — length alone is not expertise"),
]


def evaluate_proficiency(
    cases: list[EvalCase] | None = None,
    inferrer: Any = None,
) -> dict[str, Any]:
    """Score the real inference against the labelled cases.

    Returns {accuracy, correct, total, false_confident, ok, rows}.
    A false confident call is a beginner/expert verdict on a case
    whose expected level is intermediate.
    """
    if cases is None:
        cases = EVAL_CASES
    infer = inferrer or infer_proficiency

    rows: list[dict[str, Any]] = []
    correct = 0
    false_confident = 0
    for case in cases:
        got: Proficiency = infer(case.history, case.message)
        passed = got.level == case.expected
        correct += int(passed)
        if case.expected == "intermediate" and got.level != "intermediate":
            false_confident += 1
        rows.append({
            "message": case.message,
            "history_turns": len(case.history),
            "expected": case.expected,
            "got": got.level,
            "score": got.score,
            "evidence": got.evidence,
            "ok": passed,
            "note": case.note,
        })
    total = len(cases)
    accuracy = correct / total if total else 1.0
    return {
        "accuracy": accuracy,
        "correct": correct,
        "total": total,
        "false_confident": false_confident,
        "ok": (
            accuracy >= ACCURACY_THRESHOLD
            and false_confident <= MAX_FALSE_CONFIDENT
        ),
        "rows": rows,
    }


__all__ = [
    "ACCURACY_THRESHOLD",
    "EVAL_CASES",
    "EvalCase",
    "MAX_FALSE_CONFIDENT",
    "evaluate_proficiency",
]
