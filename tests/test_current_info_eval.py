"""Current-information eval (SG-0286/SG-0287).

Scores the real detector in ``backend.response_intelligence.current_info``
against the labelled cases in ``current_info_eval``. Thresholds are
recorded in RESUME.md (D-RB-1): detection accuracy >= 90%, 0 false
positives on the no-search slice. The detector scored 48/48 with 0
false positives on its first run — these tests pin that, plus the
auto-search gating (manual requests and audio turns never
auto-search) and the smoke-test negative prompts.
"""
from __future__ import annotations

from backend.response_intelligence.current_info import (
    decide_auto_search,
    needs_current_info,
)
from backend.response_intelligence.current_info_eval import (
    EVAL_CASES,
    evaluate_current_info_detection,
)


def test_eval_clears_all_thresholds():
    result = evaluate_current_info_detection()
    assert result["accuracy"] >= 0.90, (
        f"detection accuracy {result['accuracy']:.3f} "
        f"({result['correct']}/{result['total']}) below 0.90; "
        f"failures: {[r['prompt'] for r in result['rows'] if not r['ok']]}"
    )
    assert result["false_positives"] == 0, (
        "false positives on the no-search slice: "
        f"{[r['prompt'] for r in result['rows'] if not r['needs_search'] and r['detected']]}"
    )
    assert result["false_negatives"] == 0, (
        "false negatives on the search slice: "
        f"{[r['prompt'] for r in result['rows'] if r['needs_search'] and not r['detected']]}"
    )
    assert result["ok"] is True


def test_eval_covers_the_whole_set():
    assert len(EVAL_CASES) == 48
    result = evaluate_current_info_detection()
    assert result["total"] == 48
    assert len(result["rows"]) == 48
    assert sum(1 for c in EVAL_CASES if c.needs_search) == 24
    assert sum(1 for c in EVAL_CASES if not c.needs_search) == 24


def test_no_search_slice_never_triggers():
    result = evaluate_current_info_detection()
    no_search = [r for r in result["rows"] if not r["needs_search"]]
    assert len(no_search) == 24
    assert all(r["detected"] is False for r in no_search)


def test_detector_names_the_trigger():
    detected, reason = needs_current_info("What happened in the news today?")
    assert detected is True
    assert "news" in reason or "today" in reason
    detected, reason = needs_current_info("What is the capital of France?")
    assert detected is False
    assert reason == ""


def test_decide_auto_search_gating():
    # SB-08: recency alone is not consent; opt-in makes it search.
    assert decide_auto_search(
        "What happened in the news today?") == (False, "")
    detected, reason = decide_auto_search(
        "What happened in the news today?", auto_consent=True)
    assert detected is True
    assert reason
    # Explicit search request is its own consent.
    assert decide_auto_search("Search for news")[0] is True
    # Detector-negative: no auto-search.
    assert decide_auto_search("Explain photosynthesis") == (False, "")
    # Manual request: the manual path owns the turn, auto stays off.
    assert decide_auto_search(
        "What happened in the news today?", manual_search=True) == (False, "")
    # Audio input: the audio contract forbids web search on the turn.
    assert decide_auto_search(
        "What happened in the news today?",
        has_audio_input=True) == (False, "")
    # Empty message: nothing to detect.
    assert decide_auto_search("") == (False, "")
    assert decide_auto_search("   ") == (False, "")


def test_smoke_negative_prompts_stay_negative():
    """The existing smoke checks rely on these prompts NOT searching:
    "Follow up without search" is the toggle-off follow-up, and
    "Forbidden smoke search" is sent with webSearchEnabled off — but
    the detector itself must not fire on either, so a future change
    to the account gate cannot silently start searching them."""
    assert needs_current_info("Follow up without search") == (False, "")
    assert needs_current_info("Forbidden smoke search") == (False, "")
    assert needs_current_info("Search this smoke turn") == (False, "")


def test_negation_beats_the_trigger():
    # The trigger phrase is present, but the user declined search.
    assert needs_current_info("Don't search the web, answer from memory") == (False, "")
    assert needs_current_info("No web search please, just answer") == (False, "")
    assert needs_current_info("Tell me about my schedule today") == (False, "")
