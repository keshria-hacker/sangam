"""P51B6-A chat depth: Hindi danda chips, quiz/test chips,
Continue Hindi/digit restarts + spacing, spoken brackets/
semicolon dictation, mic insert hugging + timer minutes,
Thinking step-time minutes, Connecting name fallback.
Transparent output and mic beside Send verified earlier.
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
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")


def test_hindi_danda_chip_is_plain_and_dedupes():
    from backend.chat_depth import clean_followups, parse_followups

    # "समझाओ।" — the danda is in the Devanagari block, so the
    # last word never matched the request-verb set.
    chips = parse_followups(
        "गुरुत्वाकर्षण आसान भाषा में समझाओ।\nएक उदाहरण दो।")
    assert chips == ["गुरुत्वाकर्षण आसान भाषा में समझाओ।",
                     "एक उदाहरण दो।"]
    assert clean_followups(
        ["एक आसान उदाहरण दो।", "एक आसान उदाहरण दो"],
        "गुरुत्वाकर्षण समझाओ", "गुरुत्वाकर्षण एक बल है। " * 10,
    ) == ["एक आसान उदाहरण दो।"]


def test_quiz_and_test_chips_are_plain_next_steps():
    from backend.chat_depth import clean_followups, parse_followups

    chips = parse_followups(
        "Quiz me on this\nTest my understanding\nक्विज़ लो")
    assert chips == ["Quiz me on this", "Test my understanding",
                     "क्विज़ लो"]
    assert parse_followups("टेस्ट करो मुझे") == ["टेस्ट करो मुझे"]
    # Relevance gate keeps them too (no topic word overlaps).
    assert clean_followups(
        ["Quiz me on this", "क्विज़ लो"], "gravity samjhao",
        "Gravity is a force. " * 20,
    ) == ["Quiz me on this", "क्विज़ लो"]


def test_continue_hindi_and_digit_restarts():
    from backend.continuation import join_continuation

    assert join_continuation(
        "गुरुत्वाकर्षण एक ब", "बल है।") == "गुरुत्वाकर्षण एक बल है।"
    assert join_continuation("Year 202", "2026 plan") == "Year 2026 plan"
    assert join_continuation(
        "HTTPS status 20", "200 OK") == "HTTPS status 200 OK"
    # A plain digit cut still glues; bare shared number kept.
    assert join_continuation("The total is 12", "34 rupees") == \
        "The total is 1234 rupees"
    assert join_continuation("Hello ", " world") == "Hello world"
    assert join_continuation("Wait…", "then go") == "Wait… then go"
    # JS mirror carries the same rules (display == saved).
    assert "(?<![\\d.,])(\\d{2,})$" in CHAT  # P51B87-B re-pin
    assert r"(?<=\s)[\u0900-\u097f]" in CHAT  # P51B87-B
    assert "prefix.endsWith(' ') && text.startsWith(' ')" in CHAT
    assert "tail.endsWith('…')" in CHAT  # P51B87-B


def test_dictation_spoken_brackets_semicolon_and_time():
    from backend.voice.dictation_cleanup import clean_dictation

    assert clean_dictation("hello semicolon world")["text"] == \
        "Hello; world"
    assert clean_dictation("hello semi colon world")["text"] == \
        "Hello; world"
    assert clean_dictation(
        "open bracket hello close bracket")["text"] == "(hello)"
    assert clean_dictation(
        "open square bracket x close square bracket")["text"] == "[x]"
    assert clean_dictation("time is 5 colon 30")["text"] == \
        "Time is 5:30"
    assert clean_dictation("मुझे समझाओ पूर्ण विराम")["text"] == \
        "मुझे समझाओ।"


def test_mic_insert_hugs_brackets_and_timer_minutes():
    # Dictating inside "(…)" gained "( hello )".
    assert CTRL.count("P51B6-A") >= 3
    assert "%)\\]}@\\-_/" in CTRL  # P51B7-B: symbols hug too
    # Both dictation lanes read minutes past a minute.
    assert CTRL.count("Math.floor(secs / 60)") >= 2


def test_thinking_step_time_and_connecting_name():
    # Step times read "+125s" past a minute.
    assert "Math.round(at) % 60" in VIEW
    # A nameless model row read "Connecting to undefined online…".
    assert "model?.name || model?.id || 'the model'" in CHAT
    assert "Connecting to ${model.name}" not in CHAT
