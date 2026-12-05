"""Proficiency-inference eval (SG-0178).

Scores the real inference in
``backend.response_intelligence.proficiency`` against the labelled
cases in ``proficiency_eval``. Thresholds are recorded in RESUME.md
(D-RQ2-2): inference accuracy >= 90%, 0 false confident calls on
the ambiguous slice (a mixed-signal or too-little-signal case must
land intermediate, never beginner/expert). The inference scored
17/17 with 0 false confident calls on its first run — these tests
pin that, plus the explicit-level precedence rules and the
``analyze_request`` wiring that turns the inference into depth
guidance.
"""
from __future__ import annotations

import pytest

from backend.response_intelligence.classification import (
    analyze_request,
    build_conversation_profile,
)
from backend.response_intelligence.proficiency import infer_proficiency
from backend.response_intelligence.proficiency_eval import (
    EVAL_CASES,
    evaluate_proficiency,
)


def test_eval_clears_all_thresholds():
    result = evaluate_proficiency()
    assert result["accuracy"] >= 0.90, (
        f"inference accuracy {result['accuracy']:.3f} "
        f"({result['correct']}/{result['total']}) below 0.90; "
        f"failures: {[r['message'] for r in result['rows'] if not r['ok']]}"
    )
    assert result["false_confident"] == 0, (
        "false confident calls on the ambiguous slice: "
        f"{[r['message'] for r in result['rows'] if r['expected'] == 'intermediate' and r['got'] != 'intermediate']}"
    )
    assert result["ok"] is True


def test_eval_covers_the_whole_set():
    assert len(EVAL_CASES) == 17
    result = evaluate_proficiency()
    assert result["total"] == 17
    assert len(result["rows"]) == 17
    # 6 beginner + 6 expert + 5 intermediate (ambiguous slice).
    assert sum(1 for c in EVAL_CASES if c.expected == "beginner") == 6
    assert sum(1 for c in EVAL_CASES if c.expected == "expert") == 6
    assert sum(1 for c in EVAL_CASES if c.expected == "intermediate") == 5


def test_ambiguous_slice_never_confident():
    result = evaluate_proficiency()
    ambiguous = [r for r in result["rows"] if r["expected"] == "intermediate"]
    assert len(ambiguous) == 5
    assert all(r["got"] == "intermediate" for r in ambiguous)


def test_explicit_level_decides_outright():
    # An explicit statement beats whatever the density/depth signals
    # say: beginner words plus expert terminology still land beginner.
    assert infer_proficiency(
        [{"role": "user", "content": "I'm a beginner, but I keep hearing about async functions and recursion and polymorphism"}],
        "What do those words mean?",
    ).level == "beginner"
    # Most recent explicit statement wins over an earlier one.
    assert infer_proficiency(
        [{"role": "user", "content": "I'm a beginner with Python"},
         {"role": "user", "content": "Actually I've been doing this for years now"}],
        "How do I optimise this?",
    ).level == "expert"


def test_inference_is_per_conversation_only():
    # No user turns at all, and a bare greeting, carry no signal —
    # both land intermediate rather than a guessed level.
    assert infer_proficiency([], "").level == "intermediate"
    assert infer_proficiency([], "Hello").level == "intermediate"
    # Assistant turns are never read: an expert-sounding assistant
    # reply must not make the user look expert.
    assert infer_proficiency(
        [{"role": "assistant", "content": "The garbage collector handles cyclic references in a concurrent runtime with generational latency trade-offs"}],
        "What does that mean?",
    ).level == "intermediate"


def test_profile_carries_level_and_evidence():
    profile = build_conversation_profile(
        [{"role": "user", "content": "I've never programmed before"}],
        "What is a variable?",
    )
    assert profile.proficiency_level == "beginner"
    assert profile.proficiency_evidence
    assert any("explicit" in e for e in profile.proficiency_evidence)


@pytest.mark.asyncio
async def test_analyze_request_drives_depth_from_proficiency():
    # Beginner history → low depth guidance (ELI5 line).
    guidance = await analyze_request(
        messages=[
            {"role": "user", "content": "What is a computer?"},
            {"role": "user", "content": "What is the internet?"},
            {"role": "user", "content": "What is a website?"},
        ],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.technical_depth == "low"
    assert any("simple terms" in line for line in guidance.system_prompt_additions)

    # Expert history → high depth guidance (precise terminology line).
    guidance = await analyze_request(
        messages=[
            {"role": "user", "content": "How does the garbage collector handle cyclic references in a concurrent runtime, and what are the latency trade-offs of a generational design in production?"},
        ],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.technical_depth == "high"
    assert any("precise technical terminology" in line for line in guidance.system_prompt_additions)

    # Intermediate → auto: no depth line at all.
    guidance = await analyze_request(
        messages=[{"role": "user", "content": "What is an API?"}],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.technical_depth == "auto"
    assert not any("simple terms" in line or "precise technical terminology" in line
                    for line in guidance.system_prompt_additions)


@pytest.mark.asyncio
async def test_explicit_trigger_wins_over_inferred_proficiency():
    # An expert-sounding history must not override an explicit
    # "explain simply" in the current message.
    guidance = await analyze_request(
        messages=[
            {"role": "user", "content": "How does the garbage collector handle cyclic references in a concurrent runtime, and what are the latency trade-offs of a generational design in production?"},
        ],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.technical_depth == "high"
    guidance = await analyze_request(
        messages=[
            {"role": "user", "content": "How does the garbage collector handle cyclic references in a concurrent runtime, and what are the latency trade-offs of a generational design in production?"},
            {"role": "user", "content": "Explain it in simple terms"},
        ],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.technical_depth == "low"
