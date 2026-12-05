"""Deterministic current-information eval (SG-0286/SG-0287).

The chat route auto-selects web search when a request needs current
information. Until this batch that judgement was unmeasured: the
detector is a heuristic, and a wrong call either answers a
time-sensitive question from frozen knowledge or wastes a web search
on a question that never needed one.

This module is the measurement half — pure, deterministic, test-time
only (mirrors ``tool_necessity_eval.py``). No production path calls
it. It scores the REAL detector (``needs_current_info``) against a
labelled set of fixture prompts:

* SG-0286 (detection): detection accuracy — the detector verdict vs
  the labelled needs-current-information flag.
* SG-0287 (selection): search is selected exactly on the labelled
  search cases — measured as false positives on the no-search slice
  (those prompts must NOT trigger a search) plus false negatives on
  the search slice.

Thresholds (recorded in RESUME.md before tuning): detection
accuracy >= 90%, 0 false positives on the no-search slice. Cases
carry justified expectations (what a reasonable user would expect);
genuinely ambiguous phrasings are recorded as detector boundaries
in ``current_info.py`` rather than chased. Live web-search results
are never claimed from these fixture prompts.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .current_info import needs_current_info

# Recorded thresholds (D-RB-1, RESUME.md).
DETECTION_THRESHOLD = 0.90
MAX_FALSE_POSITIVES = 0


@dataclass(frozen=True)
class EvalCase:
    """One labelled prompt.

    ``needs_search`` is True when a reasonable user would expect the
    reply to be grounded in current information from the web.
    """

    prompt: str
    needs_search: bool
    note: str = ""


def _yes(prompt: str, note: str = "") -> EvalCase:
    return EvalCase(prompt=prompt, needs_search=True, note=note)


def _no(prompt: str, note: str = "") -> EvalCase:
    return EvalCase(prompt=prompt, needs_search=False, note=note)


EVAL_CASES: list[EvalCase] = [
    # --- Needs current information: the search slice. ---
    _yes("What happened in the news today?"),
    _yes("What's the latest Python version?"),
    _yes("Who won the football match yesterday?"),
    _yes("What is the weather in Paris?"),
    _yes("Search the web for Mars rover updates"),
    _yes("Look up the population of Tokyo"),
    _yes("What are the current Covid guidelines?"),
    _yes("Give me the latest news on the election"),
    _yes("What happened in the election?"),
    _yes("Who won the election?"),
    _yes("What is the current price of Bitcoin?"),
    _yes("Any breaking news about the hurricane?"),
    _yes("What are the recent developments in AI?"),
    _yes("Is this information up to date?"),
    _yes("Google the best pizza places nearby"),
    _yes("Find information about the Mars rover"),
    _yes("What happened this week in tech?"),
    _yes("What is the weather forecast for tomorrow?"),
    _yes("What's new in Python 3.13?"),
    _yes("Search for the latest Python release notes"),
    _yes("What is happening right now in Paris?"),
    _yes("Who won the match this morning?"),
    _yes("Tell me the latest stock price for Apple"),
    _yes("What was just announced by the Fed?"),
    # --- No search needed: the no-search slice. A trigger here is a
    # false positive (SG-0287). Includes the tricky negatives: the
    # user declining search, file-scoped requests, account/project
    # state, first-person history, and bare "search" as a topic. ---
    _no("What is the capital of France?"),
    _no("Explain photosynthesis in simple terms"),
    _no("Write a haiku about autumn rain"),
    _no("What is the difference between TCP and UDP?"),
    _no("Follow up without search", "negation suppressor"),
    _no("Don't search the web, answer from memory", "negation wins over the trigger"),
    _no("Search my files for the budget report", "file-scoped search"),
    _no("What is March 3/4?"),
    _no("What is my current account balance?", "account state, not the web"),
    _no("What is the current project status?", "project state, not the web"),
    _no("Show me my recent files", "file-scoped"),
    _no("What did I do this week?", "first-person history"),
    _no("Summarise the plot of Hamlet in a paragraph"),
    _no("How do I stay motivated while learning piano?"),
    _no("What does the word serendipity mean?"),
    _no("Explain how a rainbow forms"),
    _no("Draft a birthday message for my sister"),
    _no("What is the history of search engines?", "bare 'search' is a topic, not a request"),
    _no("List the files in this directory"),
    _no("What is the current directory for this project?"),
    _no("Tell me about my schedule today", "schedule suppressor wins over 'today'"),
    _no("No web search please, just answer", "negation wins over the trigger"),
    _no("What is 0.1 + 0.2?"),
    _no("Explain Python lists"),
]


def evaluate_current_info_detection(
    cases: list[EvalCase] | None = None,
    detector: Any = None,
) -> dict[str, Any]:
    """Score the real detector against the labelled cases.

    Returns {accuracy, correct, total, false_positives,
    false_negatives, ok, rows}. Each row carries the prompt, the
    labelled expectation, the detector verdict and reason, and the
    per-row verdict.
    """
    if cases is None:
        cases = EVAL_CASES
    detect = detector or needs_current_info

    rows: list[dict[str, Any]] = []
    correct = 0
    false_positives = 0
    false_negatives = 0
    for case in cases:
        verdict, reason = detect(case.prompt)
        passed = verdict == case.needs_search
        correct += int(passed)
        if case.needs_search and not verdict:
            false_negatives += 1
        if not case.needs_search and verdict:
            false_positives += 1
        rows.append({
            "prompt": case.prompt,
            "needs_search": case.needs_search,
            "detected": verdict,
            "reason": reason,
            "ok": passed,
            "note": case.note,
        })
    total = len(cases)
    accuracy = correct / total if total else 1.0
    return {
        "accuracy": accuracy,
        "correct": correct,
        "total": total,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "ok": (
            accuracy >= DETECTION_THRESHOLD
            and false_positives <= MAX_FALSE_POSITIVES
        ),
        "rows": rows,
    }


__all__ = [
    "DETECTION_THRESHOLD",
    "EVAL_CASES",
    "EvalCase",
    "MAX_FALSE_POSITIVES",
    "evaluate_current_info_detection",
]
