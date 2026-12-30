"""P51B7-B chat depth: Thinking Connected name fallback,
Continue decimal/version restart + colon list, spoken-symbol
dictation (at-the-rate/dot/underscore/hyphen/slash/hash),
chart/practice chips in English/Hindi/Hinglish, Hinglish
heuristic chips, mic insert hugging + contentEditable trail.
Transparent output and mic beside Send verified in place.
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
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_thinking_connected_step_never_undefined():
    # Both lanes (saved + Temporary) interpolated model.name raw;
    # a nameless row read "Connected — undefined is working…".
    assert "Connected — ${model.name}" not in CHAT
    assert CHAT.count(
        "Connected — ${model.name || model.id || 'the model'}") == 2
    # Mic sits immediately before Send in the composer cluster,
    # and assistant output stays transparent (owner law).
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS


def test_continue_decimal_restart_and_colon_list():
    from backend.continuation import join_continuation

    assert join_continuation("Pi is 3.1", "3.14159 approx") == \
        "Pi is 3.14159 approx"
    assert join_continuation("Version 1.2", "1.2.3 released") == \
        "Version 1.2.3 released"
    assert join_continuation(
        "```python\nx = 3.1", "3.14159\n```") == \
        "```python\nx = 3.14159\n```"
    # A bare shared number is never eaten.
    assert join_continuation("Pi 3.14", "3.14 is pi") == \
        "Pi 3.14 is pi"
    # A list after a colon cut starts on its own line.
    assert join_continuation("Items:", "- one\n- two") == \
        "Items:\n- one\n- two"
    assert join_continuation("Steps:", "1. First") == \
        "Steps:\n1. First"
    # JS mirror carries both rules (display == saved).
    assert "(?<![\\d.])(\\d+(?:\\.\\d+)+)$" in CHAT  # P51B87-B
    assert "tail.endsWith(':')" in CHAT  # P51B87-B colon list


def test_dictation_spoken_symbols():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    assert text("email me at a at the rate gmail dot com") == \
        "Email me at a@gmail.com"
    assert text("snake underscore game dot py") == "Snake_game.py"
    assert text("well hyphen known and slash or") == \
        "Well-known and/or"
    assert text("path back slash folder") == "Path\\folder"
    assert text("use hash sign sangam") == "Use #sangam"
    assert text("2 plus sign 2") == "2+2"
    # The words as content stay words.
    assert text("slash command kholo") == "Slash command kholo"
    assert text("wait dot dot dot then go") == \
        "Wait dot dot dot then go"


def test_chart_practice_chips_all_languages():
    from backend.chat_depth import clean_followups, parse_followups

    chips = parse_followups(
        "Draw a diagram of this\nAsk me questions\n"
        "Practice with me")
    assert chips == ["Draw a diagram of this", "Ask me questions",
                     "Practice with me"]
    for chip in ("Make a chart of this", "एक चार्ट बनाओ",
                 "इसका सारांश दो", "और बताओ", "Short answer do",
                 "Mock test lo", "Revision karwao",
                 "Simple bhasha me batao"):
        assert clean_followups(
            [chip], "gravity samjhao",
            "Gravity is a force. " * 20) == [chip], chip


def test_heuristic_chips_speak_users_language():
    from backend.chat_depth import heuristic_followups

    # Hinglish code ask earned English chips; Hindi twin Hindi.
    assert heuristic_followups(
        "snake game ka code likho", "```python\nx=1\n```") == \
        ["Code samjhao", "Run karke dikhao", "Example do"]
    assert heuristic_followups(
        "गुरुत्वाकर्षण समझाओ",
        "# गुरुत्वाकर्षण\n" + "यह एक बल है। " * 30) == \
        ["गुरुत्वाकर्षण के बारे में और बताओ"]
    assert heuristic_followups(
        "gravity samjhao",
        "# Gravity\n" + "Gravity pulls objects. " * 10) == \
        ["Gravity ke baare me aur batao"]


def test_mic_insert_hugs_symbols_and_trail():
    # "@/-/_/#" hug dictated words; contentEditable lane glued
    # onto the word after the caret ("braveworld").
    assert CTRL.count("P51B7-B") >= 2
    assert "const trail = after" in CTRL
    # P51B8-A: hug class widened (currency/markdown) — superset.
    assert CTRL.count("@\\-_#/$₹£€") >= 2
