"""User-language eval (SG-0187).

Scores the real detection in ``backend.response_intelligence.language``
against the labelled cases in ``language_eval``. Thresholds are
recorded in RESUME.md (D-RQ3-2): accuracy >= 90%, 0 false confident
calls on the ambiguous slice — a false confident call is a
NON-ENGLISH verdict on a case whose expected language is "" (English,
too short, ambiguous, or outside the detector's seven languages),
because that is the error that would put a wrong-language instruction
in the prompt. The detection scored 18/18 with 0 false confident
calls on its first run — these tests pin that, plus the
``analyze_request`` wiring that turns the detection into a
reply-in-that-language prompt line.
"""
from __future__ import annotations

import pytest

from backend.response_intelligence.classification import analyze_request
from backend.response_intelligence.language import detect_user_language
from backend.response_intelligence.language_eval import (
    EVAL_CASES,
    evaluate_language,
)


def test_eval_clears_all_thresholds():
    result = evaluate_language()
    assert result["accuracy"] >= 0.90, (
        f"language accuracy {result['accuracy']:.3f} "
        f"({result['correct']}/{result['total']}) below 0.90; "
        f"failures: {[r['message'] for r in result['rows'] if not r['ok']]}"
    )
    assert result["false_confident"] == 0, (
        "false confident (non-English) calls on the ambiguous slice: "
        f"{[r['message'] for r in result['rows'] if r['expected'] == '' and r['got'] != '']}"
    )
    assert result["ok"] is True


def test_eval_covers_the_whole_set():
    assert len(EVAL_CASES) == 18
    result = evaluate_language()
    assert result["total"] == 18
    assert len(result["rows"]) == 18
    # 8 non-English (one per detector language + a French and a
    # Spanish variant) + 4 English + 6 ambiguous.
    assert sum(1 for c in EVAL_CASES if c.expected != "") == 8
    assert sum(1 for c in EVAL_CASES if c.expected == "") == 10
    assert {c.expected for c in EVAL_CASES if c.expected} == {
        "fr", "es", "de", "it", "pt", "nl",
    }


def test_ambiguous_slice_never_confident():
    result = evaluate_language()
    ambiguous = [r for r in result["rows"] if r["expected"] == ""]
    assert len(ambiguous) == 10
    assert all(r["got"] == "" for r in ambiguous)


def test_english_and_unknown_yield_no_language():
    assert detect_user_language("What is the capital of France?") == ""
    assert detect_user_language("How do I reset my password for this account") == ""
    assert detect_user_language("") == ""
    assert detect_user_language("Bonjour") == ""
    assert detect_user_language("Namaste, aap kaise hain, mujhe madad chahiye") == ""
    assert detect_user_language("def sort_items(items): return sorted(items)") == ""


def test_non_english_detection_names_the_language():
    assert detect_user_language(
        "Bonjour, je voudrais savoir comment fonctionne ce systeme "
        "avec les donnees et les utilisateurs de notre entreprise") == "fr"
    assert detect_user_language(
        "Hola, me gustaria saber como funciona este sistema con los "
        "datos y los usuarios de la empresa") == "es"
    assert detect_user_language(
        "Wie funktioniert dieses System mit den Daten und den "
        "Benutzern in unserer Firma genau") == "de"


@pytest.mark.asyncio
async def test_analyze_request_adds_reply_in_language_line():
    guidance = await analyze_request(
        messages=[{
            "role": "user",
            "content": "Bonjour, je voudrais savoir comment fonctionne ce systeme "
                       "avec les donnees et les utilisateurs de notre entreprise",
        }],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.user_language == "fr"
    assert any("Reply in French" in line for line in guidance.system_prompt_additions)


@pytest.mark.asyncio
async def test_analyze_request_adds_no_language_line_for_english():
    guidance = await analyze_request(
        messages=[{"role": "user", "content": "What is the capital of France?"}],
        model_id="ollama::test-model",
        temperature=None,
        chat_id=None,
        db=None,
    )
    assert guidance.intent.user_language == ""
    assert not any("Reply in " in line for line in guidance.system_prompt_additions)


@pytest.mark.asyncio
async def test_analyze_request_adds_no_language_line_for_short_or_hindi():
    for message in ["Bonjour", "Namaste, aap kaise hain, mujhe madad chahiye"]:
        guidance = await analyze_request(
            messages=[{"role": "user", "content": message}],
            model_id="ollama::test-model",
            temperature=None,
            chat_id=None,
            db=None,
        )
        assert guidance.intent.user_language == ""
        assert not any("Reply in " in line for line in guidance.system_prompt_additions)
