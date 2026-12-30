"""P51B11-A chat depth: dictation fractions/letter maths/signs
half-converted, sensible transform chips dropped, generic
headings earning chips, Continue dash/list/filename glue, and
jargon tool names raw in Thinking steps. Mic beside Send and
transparent output verified in place, untouched.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
JOIN_JS = (ROOT / "mainfiles/frontend/js/features/chat"
           / "continuation_join.js").read_text(encoding="utf-8")  # P51B119-A: join split out in P51B118-A
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_dictation_fractions_letter_maths_signs():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Fractions half-converted ("One half plus 1 fourth").
    assert text("one half plus one fourth") == "½+¼"
    assert text("half plus half equals one") == "½+½ = 1"
    assert text("three fourth of 100") == "¾ of 100"
    assert text("half hour mein aao") == "Half hour mein aao"
    # Letter-variable maths stayed words beside a converted =.
    assert text("x squared plus y squared equals r squared") == \
        "X² + y² = r²"
    assert text("a cubed minus b cubed") == "A³ - b³"
    assert text("speed equals distance divided by time") == \
        "Speed = distance ÷ time"
    assert text("x plus 2") == "X + 2"
    assert text("2 plus x") == "2 + x"
    # Signs stayed words ("Negative 5+3", "Minus 10°").
    assert text("negative five plus three") == "-5+3"
    assert text("minus 10 degrees") == "-10°"
    assert text("temperature minus 5 degrees celsius") == \
        "Temperature -5°C"
    assert text("x minus negative y") == "X - -y"
    assert text("ten to the power minus 3") == "10 ^ -3"
    assert text("point five plus point five") == "0.5+0.5"
    assert text("point 5 batao") == "Point 5 batao"
    assert text("hundred percent sure") == "100% sure"
    assert text("one hundred percent sure") == "100% sure"
    assert "P51B11-A" in CTRL  # browser mirror, node-exercised


def test_dictation_code_marks_email_dates():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    assert text("std double colon cout") == "Std::cout"
    assert text("x arrow y") == "X → y"
    assert text("a arrow b arrow c") == "A → b → c"
    assert text("press arrow key") == "Press arrow key"
    assert text("5 mod 2") == "5 % 2"
    assert text("x mod y") == "X % y"
    assert text("god mod apk download") == "God mod apk download"
    assert text("underscore underscore init underscore "
                "underscore") == "__init__"
    assert text("quote hello unquote") == "“Hello”"
    # Plain "at" before a dotted domain is the email @; the
    # sentence capital must not land inside the address.
    assert text("send email to rahul at gmail dot com") == \
        "Send email to rahul@gmail.com"
    assert text("example at gmail dot com") == "example@gmail.com"
    assert text("https colon slash slash example dot com") == \
        "https://example.com"
    # Month/weekday names lowercase mid-sentence.
    assert text("meeting on 5 january") == "Meeting on 5 January"
    assert text("school monday ko hai") == "School Monday ko hai"


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Graph banao", "Ek line mein batao",
                 "Short mein batao", "Points mein batao",
                 "Example daily life se do",
                 "Important questions batao", "Test lo mera",
                 "Homework do", "Assignment likho",
                 "Audio mein batao", "Video script banao",
                 "Reel script banao", "Poster banao",
                 "Image banao iski", "Code mein dikhao",
                 "Python mein likho", "Formula derive karo",
                 "Derivation batao", "Proof batao",
                 "Theorem prove karo", "Doubt clear karo",
                 "Mera doubt hai", "Hindi mein batao",
                 "English mein batao", "Hinglish mein batao",
                 "Baccho ko kaise samjhau",
                 "Viva questions batao", "One liner batao",
                 "Tips do", "Shortcuts batao"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Sing a song", "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Important Points", "# Definition",
                    "# Meaning", "# Types", "# Advantages",
                    "# Disadvantages", "# Applications",
                    "# Questions", "# Exercise", "# Practice",
                    "# Homework", "# Activity", "# Objective",
                    "# Learning Outcomes", "# परिभाषा",
                    "# प्रकार", "# लाभ", "# हानि", "# उपयोग",
                    "# अभ्यास", "# प्रश्नावली"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_dash_list_filename_fence():
    from backend.continuation import join_continuation

    assert join_continuation("Hello —", "world") == "Hello — world"
    assert join_continuation("- First item", "- Second item") == \
        "- First item\n- Second item"
    assert join_continuation("1. First", "2. Second") == \
        "1. First\n2. Second"
    assert join_continuation("Steps:\n-", "Do this") == \
        "Steps:\n- Do this"
    assert join_continuation("Open file.txt", "now") == \
        "Open file.txt now"
    assert join_continuation("x = [1, 2,", "3]") == "x = [1, 2, 3]"
    assert join_continuation("Total 1,", "00,000") == "Total 1,00,000"
    assert join_continuation("x &", "y") == "x & y"
    assert join_continuation("x |", "y") == "x | y"
    assert join_continuation("x ^", "y") == "x ^ y"
    assert join_continuation("a &&", "b") == "a && b"
    assert join_continuation("```python\nprint(1)", "```") == \
        "```python\nprint(1)\n```"
    # Split words and real paragraphs still join as before.
    assert join_continuation("Hello wor", "ld again") == \
        "Hello world again"
    assert join_continuation("First.", "Second sentence.") == \
        "First.\n\nSecond sentence."
    assert join_continuation("well", "-known") == "well-known"
    assert "P51B11-A" in JOIN_JS  # JS mirror, node-exercised


def test_thinking_plain_tool_labels_owner_law():
    # Jargon tools read raw in Thinking steps.
    for label in ("Running a command", "Doing those steps together",
                  "Running your code", "Working out the maths",
                  "Checking what you can undo",
                  "Undoing that for you"):
        assert label in VIEW, label
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
