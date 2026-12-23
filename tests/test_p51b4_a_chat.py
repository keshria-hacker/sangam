"""P51B4-A chat depth: honest Connecting step (local/virtual),
Temporary-chat reasoning/effort/thought-time/length-cut, Hindi
Continue restart, Hinglish suggestion asks + numbered chips,
dictation punctuation joining.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8") + (ROOT / "mainfiles/frontend/js/features/chat/continuation_join.js").read_text(encoding="utf-8")  # Suite Y1: join logic moved here
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
STREAM = (ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(encoding="utf-8")


def test_connecting_step_says_where_the_model_really_is():
    # Only Ollama counted as local: a local gateway/custom provider
    # and the built-in test model read "online", and Auto (a
    # selector, not a provider) read "Connecting to Auto online".
    assert "export function connectingStep(model)" in CHAT
    assert "getProviderDisplayInfo(model?.provider).state === 'local'" in CHAT
    assert "Asking Sangam to pick a model for this reply" in CHAT
    assert CHAT.count("connectingStep(model)") >= 3  # def + both lanes
    assert "model.provider === 'ollama'\n      ? `Connecting" not in CHAT


def test_temporary_chat_shows_real_reasoning_and_length_cut():
    # Reasoning chunks were dropped and Tune's effort never sent,
    # so Thinking showed only Connecting/Writing; a length cut
    # looked complete; "Thought for Xs" counted writing time.
    assert "reasoning_effort: getModelReasoningEfforts(model)" in CHAT
    assert "event === 'reasoning'" in CHAT
    assert "showReasoningInNode(node, reasoningText" in CHAT
    assert "event === 'truncated'" in CHAT
    assert "Stopped at the length limit" in CHAT
    assert "(firstTokenAt ?? Date.now()) - startedAt" in CHAT
    from backend.api_routes.chat_stream_routes import TemporaryChatIn

    payload = TemporaryChatIn(
        model="m", messages=[{"role": "user", "content": "hi"}],
        reasoning_effort="high")
    assert payload.reasoning_effort == "high"
    assert "reasoning_effort=payload.reasoning_effort" in STREAM
    assert 'event="reasoning"' in STREAM
    assert 'event="truncated"' in STREAM


def test_hindi_continue_restart_does_not_duplicate_fragment():
    from backend.continuation import join_continuation

    joined = join_continuation(
        "गुरुत्वाकर्षण वह बल है जो वस्तुओं को पृथ्वी की ओर खीं",
        "खींचता है।")
    assert joined.endswith("ओर खींचता है।")
    assert "खींखींचता" not in joined
    # English restart and whole-word guard unchanged.
    assert join_continuation("HELLO WOR", "world again") == "HELLO world again"
    # JS mirror carries the same Devanagari fragment rule.
    assert "[\\u0900-\\u097f]{2,}" in CHAT


def test_hinglish_explain_ask_earns_suggestion_chips():
    from backend.chat_depth import heuristic_followups

    long_reply = ("Gravity is a force that pulls objects toward "
                  "Earth and keeps us on the ground every day. " * 6)
    for ask in ("gravity samjha do", "gravity bata do",
                "gravity samjhaiye"):
        # P51B7-B: Hinglish ask earns Hinglish chips.
        assert heuristic_followups(ask, long_reply) == [
            "Example do", "Simple me samjhao"], ask


def test_numbered_model_chips_lose_the_number():
    from backend.chat_depth import clean_followups, parse_followups

    long_reply = "Gravity pulls objects toward Earth. " * 10
    assert clean_followups(
        ["1. Explain gravity simply", "(2) Give a gravity example"],
        "what is gravity", long_reply) == [
        "Explain gravity simply", "Give a gravity example"]
    assert parse_followups(
        "(1) Explain gravity simply\n(2) Give a gravity example") == [
        "Explain gravity simply", "Give a gravity example"]


def test_dictation_punctuation_hugs_the_word_before_it():
    # "hello" + ", world" became "hello , world" in the prompt.
    assert "/^[.,!?;:।%)\\]]/.test(b)" in CTRL
    # P51B8-A: closing-brace/quote marks added — superset pin.
    assert "!/^[.,!?;:।%)\\]}”’]/.test(text)" in CTRL
