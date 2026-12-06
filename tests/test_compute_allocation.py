"""Adaptive compute allocation (SG-0227, D-VC-6/D-VC-7).

Pins the deterministic difficulty signal and the bounded per-provider
allocation in ``backend/compute_allocation.py``. The eval set proves
easy and hard prompts get different (bounded) allocations and that no
allocation ever exceeds the model's allowed efforts. Live-model
quality — whether extra effort actually helps — is BLOCKED and is
never claimed from these tests.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.compute_allocation import allocate_compute, assess_difficulty  # noqa: E402

# (prompt, expected difficulty level). The eval set: a greeting, a
# short factual question, a simple explanation, a bounded coding task,
# a multi-part proof, a debugging traceback, and an architecture
# trade-off analysis — easy and hard must land apart.
EVAL_SET: list[tuple[str, str]] = [
    ("hi", "trivial"),
    ("What is the capital of France?", "trivial"),
    ("Explain how photosynthesis works in simple terms", "easy"),
    (
        "Write a Python function that parses a CSV file, handling quoted "
        "fields and embedded newlines, and include unit tests for the edge cases.",
        "medium",
    ),
    (
        "Prove by induction that the sum of the first n odd numbers equals "
        "n squared, then use that result to derive a closed-form expression "
        "for the sum of the first n even numbers, and explain why the "
        "induction hypothesis is valid at each stage. Show each step of your work.",
        "hard",
    ),
    (
        "My Python script crashes with this traceback: Traceback (most recent "
        "call last): File \"app.py\", line 42, in main KeyError: user_id. "
        "Please debug it step by step and explain what caused the error and how to fix it.",
        "hard",
    ),
    (
        "Compare the trade-offs between a microservices architecture and a "
        "modular monolith for a team of 20 engineers, considering deployment "
        "complexity, correctness guarantees, and long-term maintenance. Give a "
        "detailed analysis with concrete examples.",
        "hard",
    ),
]


def test_eval_set_difficulty_levels():
    for prompt, expected in EVAL_SET:
        result = assess_difficulty(prompt)
        assert result["level"] == expected, (
            f"{prompt[:60]!r}: got {result['level']} (score {result['score']}, "
            f"{result['reasons']}), expected {expected}"
        )
        assert result["reasons"], "a level without reasons is unexplained"


def test_eval_set_easy_vs_hard_allocations_differ_and_stay_bounded():
    allowed = ["low", "medium", "high"]
    easy = allocate_compute("easy", provider_id="openai", allowed_efforts=allowed)
    hard = allocate_compute("hard", provider_id="openai", allowed_efforts=allowed)
    assert easy["effort"] == "low"
    assert hard["effort"] == "high"
    assert easy["effort"] != hard["effort"]
    assert easy["source"] == "auto" and hard["source"] == "auto"
    trivial = allocate_compute("trivial", provider_id="openai", allowed_efforts=[*allowed, "off"])
    assert trivial["effort"] == "off"  # a greeting must not burn a reasoning budget
    medium = allocate_compute("medium", provider_id="openai", allowed_efforts=allowed)
    assert medium["effort"] == "medium"
    for allocation in (easy, medium, hard, trivial):
        assert allocation["effort"] in allowed + ["off"]


def test_allocation_never_invents_an_effort_outside_the_allowed_list():
    # A model that only supports low/medium never gets high, however hard the prompt.
    # Hard asks for "the most available", which is medium here — so the
    # allocation is bounded, not capped (capped means lowered below what
    # the difficulty asked for; medium asked for rank 3 on a low-only
    # model is the capped case).
    result = allocate_compute("hard", provider_id="openai", allowed_efforts=["low", "medium"])
    assert result["effort"] == "medium"
    assert result["capped"] is False
    result = allocate_compute("medium", provider_id="openai", allowed_efforts=["low"])
    assert result["effort"] == "low"
    assert result["capped"] is True
    # A model with no reasoning efforts gets no effort — the difficulty is still recorded.
    result = allocate_compute("hard", provider_id="ollama", allowed_efforts=None)
    assert result["effort"] is None
    assert result["difficulty"] == "hard"
    result = allocate_compute("hard", provider_id="ollama", allowed_efforts=[])
    assert result["effort"] is None


def test_deepseek_auto_never_takes_max():
    allowed = ["low", "high", "max", "off"]
    result = allocate_compute("hard", provider_id="deepseek", allowed_efforts=allowed)
    assert result["effort"] == "high"
    assert result["capped"] is True
    # The same allowed list on another provider takes the highest.
    result = allocate_compute("hard", provider_id="openai", allowed_efforts=allowed)
    assert result["effort"] == "max"


def test_explicit_user_choice_always_wins():
    result = allocate_compute(
        "hard", provider_id="openai", allowed_efforts=["low", "medium", "high"],
        requested_effort="low",
    )
    assert result["effort"] == "low"
    assert result["source"] == "explicit"
    assert result["difficulty"] == "hard"


def test_assess_difficulty_uses_the_classifier_not_proficiency():
    # A beginner-style phrasing of a hard problem is still hard: the
    # difficulty is about the problem, not the user.
    result = assess_difficulty(
        "I am a total beginner and I do not understand any of this, but please "
        "prove by induction that the sum of the first n odd numbers equals n "
        "squared and derive the closed form for the even numbers too. "
        "Show each step of your work."
    )
    assert result["level"] == "hard"


def test_assess_difficulty_never_raises_on_odd_input():
    assert assess_difficulty("")["level"] in ("trivial", "easy", "medium", "hard")
    assert assess_difficulty("???")["level"] in ("trivial", "easy", "medium", "hard")
    assert allocate_compute("nonsense", provider_id="openai", allowed_efforts=["low"])["effort"] == "low"
