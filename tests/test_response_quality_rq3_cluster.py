"""Response-quality stragglers cluster, third round (SG-0185/0186/0192/0362).

Deterministic, locally-verifiable portions decided in RESUME.md
(D-RQ3-3–D-RQ3-5) — every test here is about what Sangam does with
its own signals and fixture replies, never about live-model quality:

- SG-0186/SG-0362: quoted/coined-term extraction
  (``terminology.py``), the ``needs_terminology_preservation``
  signal from the current message and from history, the generic
  preserve-terms prompt line (terms are never echoed into the
  prompt), and the ``check_terminology_preservation`` checker —
  including the two-reply pair that pins SG-0362 consistency.
- SG-0185: no-preamble triggers routing long explicit requests to
  the concise line, with the "introduction to" non-fire.
- SG-0192: the headings prompt line on detailed answers and the
  ``check_headings`` checker (long replies need a heading).
"""
from __future__ import annotations

import pytest

from backend.response_intelligence.classification import (
    analyze_request,
    detect_intent_signals,
)
from backend.response_intelligence.output_eval import (
    check_headings,
    check_terminology_preservation,
)
from backend.response_intelligence.terminology import extract_user_terms


# ---------------------------------------------------------------------------
# SG-0186/SG-0362 — terminology extraction
# ---------------------------------------------------------------------------

def test_extracts_double_quoted_terms():
    assert extract_user_terms('Please call the database "LedgerDB" from now on.') == ["LedgerDB"]


def test_extracts_single_quoted_terms():
    assert extract_user_terms("In this project, call the cache layer 'Zorb'.") == ["Zorb"]


def test_extracts_unquoted_coinage():
    assert extract_user_terms("Let's call the cache Zorb.") == ["Zorb"]
    assert extract_user_terms("Call the queue Q9 for this job.") == ["Q9"]


def test_coinage_idiom_yields_nothing():
    assert extract_user_terms("Let's call it a day.") == []
    assert extract_user_terms("Call me when you are done.") == []


def test_contractions_and_possessives_yield_nothing():
    assert extract_user_terms("it's the user's data") == []
    assert extract_user_terms("I don't know what that means") == []
    assert extract_user_terms("What is the capital of France?") == []


def test_history_terms_are_found_but_assistant_turns_are_not():
    history = [
        {"role": "user", "content": "Call the queue 'Q9'."},
        {"role": "assistant", "content": "The 'AssistantTerm' is ready."},
    ]
    assert extract_user_terms("And now use it.", history) == ["Q9"]


def test_terms_deduplicated_and_capped():
    message = 'Use "Alpha" and "Beta" and "Gamma" and "Delta" and "Epsilon" and "Zeta".'
    terms = extract_user_terms(message)
    assert terms == ["Alpha", "Beta", "Gamma", "Delta", "Epsilon"]
    assert extract_user_terms('"Zorb" and "zorb" and \'Zorb\'') == ["Zorb"]


# ---------------------------------------------------------------------------
# SG-0186/SG-0362 — signal + prompt line
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_terminology_signal_and_generic_prompt_line():
    guidance = await analyze_request(
        messages=[{"role": "user", "content": "In this project, call the cache layer 'Zorb'."}],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.needs_terminology_preservation is True
    assert any("exactly as they wrote them" in line for line in guidance.system_prompt_additions)
    # The terms themselves are never echoed into the prompt.
    assert not any("Zorb" in line for line in guidance.system_prompt_additions)


@pytest.mark.asyncio
async def test_terminology_signal_fires_from_history_terms():
    guidance = await analyze_request(
        messages=[
            {"role": "user", "content": "Call the queue 'Q9'."},
            {"role": "assistant", "content": "Done."},
            {"role": "user", "content": "And now use it for the next job."},
        ],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.needs_terminology_preservation is True
    assert any("exactly as they wrote them" in line for line in guidance.system_prompt_additions)


@pytest.mark.asyncio
async def test_no_terminology_signal_without_terms():
    guidance = await analyze_request(
        messages=[{"role": "user", "content": "What is the capital of France?"}],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.needs_terminology_preservation is False
    assert not any("exactly as they wrote them" in line for line in guidance.system_prompt_additions)


# ---------------------------------------------------------------------------
# SG-0186/SG-0362 — term-preservation checker
# ---------------------------------------------------------------------------

def test_terminology_checker_good_and_degraded():
    assert check_terminology_preservation(
        "Zorb caches the result for the next run.", ["Zorb"])["passed"] is True
    assert check_terminology_preservation(
        "The cache caches the result for the next run.", ["Zorb"])["passed"] is False
    # Case-insensitive: sentence-initial capitalisation is not a rename.
    assert check_terminology_preservation(
        "zorb caches the result.", ["Zorb"])["passed"] is True
    # No terms: nothing to preserve, passes vacuously.
    assert check_terminology_preservation("Any reply at all.", [])["passed"] is True


def test_terminology_checker_across_two_replies():
    # SG-0362: consistent iff BOTH replies preserve the term.
    reply_a = "Zorb caches the result for the next run."
    reply_b_same = "Zorb also handles the retry queue."
    reply_b_renamed = "The cache also handles the retry queue."
    assert check_terminology_preservation(reply_a, ["Zorb"])["passed"] is True
    assert check_terminology_preservation(reply_b_same, ["Zorb"])["passed"] is True
    assert check_terminology_preservation(reply_b_renamed, ["Zorb"])["passed"] is False


# ---------------------------------------------------------------------------
# SG-0185 — no-preamble triggers
# ---------------------------------------------------------------------------

def test_long_no_preamble_request_is_concise():
    signals = detect_intent_signals(
        "No preamble please, just explain in full how the whole authentication "
        "flow works from login through token refresh to logout",
        [],
    )
    assert signals.wants_concise is True
    assert signals.wants_detailed is False


def test_no_preamble_variants_fire():
    for message in [
        "Skip the intro and get to the point about how refunds work for annual plans",
        "Straight to the point please, I need the full list of supported regions",
        "Without the intro, tell me everything about the new pricing tiers",
    ]:
        assert detect_intent_signals(message, []).wants_concise is True, message


def test_requests_for_an_introduction_do_not_fire():
    # "Give me an introduction to …" asks FOR an introduction; the
    # triggers require the no/skip/without qualifier, so these long
    # requests stay non-concise.
    for message in [
        "Give me an introduction to quantum physics that covers waves, particles, "
        "measurement and the history of the field",
        "Write an intro for my essay about my summer holiday and what I learned "
        "from travelling abroad",
    ]:
        signals = detect_intent_signals(message, [])
        assert signals.wants_concise is False, message


@pytest.mark.asyncio
async def test_no_preamble_request_gets_concise_prompt_line():
    guidance = await analyze_request(
        messages=[{"role": "user", "content":
                   "No preamble please, just explain in full how the whole authentication "
                   "flow works from login through token refresh to logout"}],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.wants_concise is True
    assert any("No fluff or preamble" in line for line in guidance.system_prompt_additions)


# ---------------------------------------------------------------------------
# SG-0192 — headings prompt line + checker
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_detailed_answer_gets_headings_prompt_line():
    guidance = await analyze_request(
        messages=[{"role": "user", "content": "Explain quantum entanglement in depth"}],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.wants_detailed is True
    assert any("headings and subheadings" in line for line in guidance.system_prompt_additions)


@pytest.mark.asyncio
async def test_short_answer_gets_no_headings_prompt_line():
    guidance = await analyze_request(
        messages=[{"role": "user", "content": "What is the capital of France?"}],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.wants_detailed is False
    assert not any("headings and subheadings" in line for line in guidance.system_prompt_additions)


def test_headings_checker_good_and_degraded():
    long_plain = " ".join(["word"] * 350)
    long_headed = "# Overview\n" + " ".join(["word"] * 350)
    assert check_headings(long_plain)["passed"] is False
    assert check_headings(long_headed)["passed"] is True
    # Short replies pass vacuously — headings are for long answers.
    assert check_headings("A short reply with no headings.")["passed"] is True
    assert check_headings(" ".join(["word"] * 299))["passed"] is True
    assert check_headings(" ".join(["word"] * 300))["passed"] is False
