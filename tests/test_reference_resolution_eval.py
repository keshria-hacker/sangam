"""Reference-resolution eval (SG-0352/SG-0353).

Scores the real resolver in
``backend.response_intelligence.reference_resolution`` against the
labelled cases in ``reference_resolution_eval``. Thresholds are
recorded in RESUME.md (D-CB-3): expansion accuracy >= 90%, 0 false
expansions on the no-deictic / no-history slice. The resolver scored
24/24 with 0 false expansions on its first run — these tests pin
that, plus the clarification options naming the antecedent and the
guarantee that an expansion never rewrites the user's words.
"""
from __future__ import annotations

from backend.capability_orchestration import derive_interpretations
from backend.response_intelligence.reference_resolution import (
    expand_followup_reference,
    find_antecedent,
    is_deictic_followup,
)
from backend.response_intelligence.reference_resolution_eval import (
    EVAL_CASES,
    evaluate_reference_resolution,
)
from backend.response_intelligence.schema import (
    IntentSignal,
    QueryMode,
    ResponseGuidance,
)


def test_eval_clears_all_thresholds():
    result = evaluate_reference_resolution()
    assert result["accuracy"] >= 0.90, (
        f"expansion accuracy {result['accuracy']:.3f} "
        f"({result['correct']}/{result['total']}) below 0.90; "
        f"failures: {[r['message'] for r in result['rows'] if not r['ok']]}"
    )
    assert result["false_expansions"] == 0, (
        "false expansions on the no-deictic / no-history slice: "
        f"{[r['message'] for r in result['rows'] if r['expected'] == r['message'] and r['got'] != r['message']]}"
    )
    assert result["false_negatives"] == 0, (
        "missed expansions: "
        f"{[r['message'] for r in result['rows'] if r['expected'] != r['message'] and r['got'] == r['message']]}"
    )
    assert result["ok"] is True


def test_eval_covers_the_whole_set():
    assert len(EVAL_CASES) == 24
    result = evaluate_reference_resolution()
    assert result["total"] == 24
    assert len(result["rows"]) == 24
    # 13 cases expect an expansion (8 pronoun + 5 deictic-phrase);
    # 11 expect the message unchanged.
    assert sum(1 for c in EVAL_CASES if c.expected != c.message) == 13
    assert sum(1 for c in EVAL_CASES if c.expected == c.message) == 11


def test_no_expansion_slice_never_expands():
    result = evaluate_reference_resolution()
    unchanged = [r for r in result["rows"] if r["expected"] == r["message"]]
    assert len(unchanged) == 11
    assert all(r["got"] == r["message"] for r in unchanged)


def test_expansion_never_rewrites_user_words():
    result = evaluate_reference_resolution()
    for row in result["rows"]:
        if row["got"] != row["message"]:
            assert row["got"].startswith(row["message"] + " [referring to: ")
            assert row["got"].endswith("]")


def test_find_antecedent_prefers_the_users_latest_substantive_turn():
    history = [
        {"role": "user", "content": "What is the Mars rover doing right now?"},
        {"role": "assistant", "content": "The rover is drilling rock samples in Jezero crater."},
        {"role": "user", "content": "How long has it been there?"},
        {"role": "assistant", "content": "It landed in February 2021."},
    ]
    # The later follow-up is skipped; the antecedent is the user's
    # own substantive question, not the assistant's reply.
    assert find_antecedent(history) == "the Mars rover doing right now"


def test_find_antecedent_returns_none_without_a_substantive_user_turn():
    assert find_antecedent([]) is None
    assert find_antecedent(None) is None
    assert find_antecedent([
        {"role": "user", "content": "Explain that"},
        {"role": "assistant", "content": "Sure — what would you like explained?"},
    ]) is None
    assert find_antecedent([{"role": "assistant", "content": "Hello there."}]) is None


def test_complementizer_and_expletive_never_expand():
    history = [{"role": "user", "content": "Explain photosynthesis in simple terms"}]
    assert is_deictic_followup("I think that Python is great") is False
    assert is_deictic_followup("Is it raining?") is False
    assert expand_followup_reference("I think that Python is great", history) == (
        "I think that Python is great")
    assert expand_followup_reference("Is it raining?", history) == "Is it raining?"


def test_clarification_options_name_the_antecedent():
    """SG-0352: the clarification card names the referent instead of
    the bare pronoun — the user picks what they meant."""
    guidance = ResponseGuidance(
        mode=QueryMode.CONVERSATIONAL, intent=IntentSignal(is_ambiguous=True))
    history = [{"role": "user", "content": "Explain photosynthesis in simple terms"}]
    options = derive_interpretations("explain it", guidance, history=history)
    assert 2 <= len(options) <= 3
    assert any("photosynthesis in simple terms" in o for o in options)
    assert not any(o.startswith("Explain it") for o in options)


def test_clarification_options_stay_generic_without_history():
    """Without history there is nothing to name — the generic options
    stand (the pre-batch behaviour, pinned)."""
    guidance = ResponseGuidance(
        mode=QueryMode.CONVERSATIONAL, intent=IntentSignal(is_ambiguous=True))
    options = derive_interpretations("explain it", guidance)
    assert any("Explain it in more depth" in o for o in options)
    options_no_history = derive_interpretations("explain it", guidance, history=[])
    assert options_no_history == options
