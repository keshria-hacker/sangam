"""Corrective-reference-resolution eval (SG-0183).

Scores the real resolver in
``backend.response_intelligence.corrective_resolution`` against the
labelled cases in ``corrective_resolution_eval``. Thresholds are
recorded in RESUME.md (D-RQ2-3): resolution accuracy >= 90%, 0
false resolutions on the ambiguous slice (an ambiguous case must
never expand to a guessed target; it must carry the unclear flag).
The resolver scored 20/20 with 0 false resolutions on its first
run — these tests pin that, plus the unit-splitting rules and the
guarantee that an expansion never rewrites the user's words.
"""
from __future__ import annotations

from backend.response_intelligence.corrective_resolution import (
    expand_corrective_reference,
    is_corrective_followup,
    resolve_corrective_reference,
)
from backend.response_intelligence.corrective_resolution_eval import (
    EVAL_CASES,
    evaluate_corrective_resolution,
)


def test_eval_clears_all_thresholds():
    result = evaluate_corrective_resolution()
    assert result["accuracy"] >= 0.90, (
        f"resolution accuracy {result['accuracy']:.3f} "
        f"({result['correct']}/{result['total']}) below 0.90; "
        f"failures: {[r['message'] for r in result['rows'] if not r['ok']]}"
    )
    assert result["false_resolutions"] == 0, (
        "false resolutions on the ambiguous slice: "
        f"{[r['message'] for r in result['rows'] if '[correcting: ' in r['got'] and '[correcting: ' not in r['expected']]}"
    )
    assert result["false_negatives"] == 0, (
        "missed resolutions: "
        f"{[r['message'] for r in result['rows'] if '[correcting: ' in r['expected'] and '[correcting: ' not in r['got']]}"
    )
    assert result["ok"] is True


def test_eval_covers_the_whole_set():
    assert len(EVAL_CASES) == 20
    result = evaluate_corrective_resolution()
    assert result["total"] == 20
    assert len(result["rows"]) == 20
    # 11 cases expect a resolved target, 5 expect the unclear flag,
    # 4 expect the message unchanged.
    assert sum(1 for c in EVAL_CASES if "[correcting: " in c.expected) == 11
    assert sum(1 for c in EVAL_CASES if "corrective reference unresolved" in c.expected) == 5
    assert sum(1 for c in EVAL_CASES if c.expected == c.message) == 4


def test_ambiguous_slice_never_resolves_to_a_guess():
    result = evaluate_corrective_resolution()
    ambiguous = [r for r in result["rows"] if "corrective reference unresolved" in r["expected"]]
    assert len(ambiguous) == 5
    assert all("corrective reference unresolved" in r["got"] for r in ambiguous)
    assert all("[correcting: " not in r["got"] for r in ambiguous)


def test_expansion_never_rewrites_user_words():
    result = evaluate_corrective_resolution()
    for row in result["rows"]:
        if row["got"] != row["message"]:
            assert row["got"].startswith(row["message"] + " [")
            assert row["got"].endswith("]")


def test_resolve_reports_status_kind_and_excerpt():
    history = [
        {"role": "user", "content": "How do I install the package?"},
        {"role": "assistant", "content": "1. Install the package.\n2. Import the module.\n3. Call the function."},
    ]
    resolved = resolve_corrective_reference("Step 2 is wrong", history)
    assert resolved.status == "resolved"
    assert resolved.kind == "step"
    assert resolved.index == 1
    assert resolved.excerpt == "Import the module."

    ambiguous = resolve_corrective_reference("That's wrong", history)
    assert ambiguous.status == "ambiguous"
    assert ambiguous.kind is None
    assert "3 parts" in ambiguous.reason

    assert resolve_corrective_reference("Explain that", history).status == "not_corrective"
    assert resolve_corrective_reference("fix it", []).status == "no_target"


def test_corrective_shape_detection():
    assert is_corrective_followup("fix it") is True
    assert is_corrective_followup("Step 2 is wrong") is True
    assert is_corrective_followup("The second code block is wrong") is True
    assert is_corrective_followup("that's not right") is True
    assert is_corrective_followup("Explain that") is False
    assert is_corrective_followup("Why?") is False
    assert is_corrective_followup("What is step 2?") is False
    assert is_corrective_followup("") is False


def test_unit_numbering_is_within_kind():
    # "The second one" is the second unit overall but the FIRST code
    # block — the expansion prints the within-kind number.
    history = [
        {"role": "user", "content": "Fix the assignment"},
        {"role": "assistant", "content": "Here is the fix:\n```python\nx = 1\n```\nThis sets x to one."},
    ]
    assert expand_corrective_reference("The second one is wrong", history) == (
        "The second one is wrong [correcting: code block 1: x = 1]")
    assert expand_corrective_reference("The third one is wrong", history) == (
        "The third one is wrong [correcting: paragraph 2: This sets x to one.]")
