"""P51B10-A chat depth: dictation code operators/spelled maths
half-converted, transform chips dropped in three languages,
Continue operator/list/mailto/filename glue, Temporary Thinking
frozen (no live timer/wait notes) and raw tool names in steps.
Mic beside Send and transparent output verified in place.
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
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_dictation_code_operators_power_root_factorial():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Half-converted operators were worse than words.
    assert text("if x double equals 5 colon print x") == \
        "If x == 5: print x"
    assert text("x not equals 5") == "X != 5"
    assert text("a is not equal b") == "A ≠ b"
    assert text("x plus equals 1") == "X += 1"
    assert text("x minus equals 2 times equals 3") == \
        "X -= 2 *= 3"
    assert text("loop mein count plus plus karo") == \
        "Loop mein count++ karo"
    assert text("loop mein i plus plus karo") == \
        "Loop mein i++ karo"
    assert text("x greater than equal to 5") == "X ≥ 5"
    assert text("y less than equal to 3") == "Y ≤ 3"
    assert text("pi approximately equal to 3 point 14") == \
        "Pi ≈ 3.14"
    assert text("plus minus 5") == "±5"
    assert text("2 to the power of 10") == "2 ^ 10"
    assert text("square root of 16") == "√16"
    assert text("cube root of 27") == "∛27"
    assert text("5 factorial") == "5!"
    assert text("open bracket a plus b close bracket squared") == \
        "(a + b)²"
    # Code variable i after print/return/= is not the pronoun.
    assert text("for i in range 10 colon print i") == \
        "For i in range 10: print i"
    assert text("return i") == "Return i"
    assert text("x equals i") == "X = i"
    assert text("and i am happy") == "And I am happy"
    # Browser mirror carries the same forms (exercised in node).
    assert "P51B10-A" in CTRL
    assert "double equals" in CTRL and "square root of" in CTRL


def test_dictation_spelled_maths_and_spoken_marks():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # "two plus two = four" was half writing, half words.
    assert text("two plus two equals four") == "2+2 = 4"
    assert text("five into four equals twenty") == "5×4 = 20"
    assert text("three point one four") == "3.14"
    assert text("ten divided by two") == "10÷2"
    assert text("hash tag sangam") == "#sangam"
    assert text("wait ellipsis world") == "Wait… world"
    assert text("hello em dash world") == "Hello — world"
    assert text("ruko vismay chinh") == "Ruko!"
    assert text("aage badho ardh viram") == "Aage badho;"
    # Content phrases stay words.
    assert text("one day plus points batao") == \
        "One day plus points batao"
    assert text("temperature minus minus 5 hai") == \
        "Temperature minus minus 5 hai"


def test_transform_chips_three_languages_offtopic_dropped():
    from backend.chat_depth import clean_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Explain with a diagram", "Diagram se samjhao",
                 "MCQ banao", "One word answers do",
                 "Formula sheet banao", "Numerical solve karo",
                 "बच्चों की तरह समझाओ", "आसान भाषा में समझाओ",
                 "उदाहरण दो", "तालिका बनाओ", "नोट्स बनाओ",
                 "प्रश्न बनाओ", "रटने की ट्रिक बताओ",
                 "Revision plan banao", "Study plan banao 7 din ka",
                 "Check my understanding", "Meri samajh check karo",
                 "Ask me one question", "Ek sawal pucho mujhse",
                 "What next should I learn", "Aage kya seekhu",
                 "Iske baad kya padhu", "Compare with friction",
                 "Friction se compare karo",
                 "Difference batao dono mein",
                 "Advantages disadvantages batao",
                 "Labh aur haani batao", "लाभ और हानि बताओ",
                 "Case study do", "Analogy do", "Translate to Hindi",
                 "Hindi anuvaad karo", "अंग्रेजी में अनुवाद करो",
                 "Pronounce karo isko", "Spelling batao",
                 "Synonyms antonyms batao", "Make it shorter",
                 "Chota karo isko", "Expand this",
                 "Vistaar se batao", "विस्तार से बताओ",
                 "Make a presentation", "Slides banao",
                 "PPT banao is par", "PDF banao",
                 "Cheat sheet banao"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    assert clean_followups(["Write a poem about cats"],
                           "gravity samjhao", answer) == []
    assert clean_followups(["Tell me about cricket"],
                           "gravity samjhao", answer) == []
    assert clean_followups(["Debug this code"],
                           "gravity samjhao", answer) == []


def test_generic_headings_formula_chapter():
    from backend.chat_depth import heuristic_followups

    for heading in ("# Formula", "# सूत्र", "# चरण",
                    "# Chapter 5", "# Unit 3"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_operator_list_mailto_filename():
    from backend.continuation import join_continuation

    assert join_continuation("a ==", "b") == "a == b"
    assert join_continuation("a !=", "b") == "a != b"
    assert join_continuation("x +=", "1") == "x += 1"
    assert join_continuation("x **", "2") == "x ** 2"
    assert join_continuation("x //", "2") == "x // 2"
    assert join_continuation("1.", "First point") == \
        "1. First point"
    assert join_continuation("Steps:\n2.", "Second") == \
        "Steps:\n2. Second"
    assert join_continuation("mailto:", "a@b.com") == \
        "mailto:a@b.com"
    assert join_continuation("file.", "txt kholo") == \
        "file.txt kholo"
    # Real sentence paragraphs and split words still join as before.
    assert join_continuation("First.", "Second sentence.") == \
        "First.\n\nSecond sentence."
    assert join_continuation("Hello wor", "ld again") == \
        "Hello world again"
    assert "P51B10-A" in CHAT  # JS mirror


def test_thinking_temporary_timer_tool_labels_owner_law():
    # Temporary Thinking had no live counter/wait notes; tool
    # steps spoke raw tool names while the card said them plainly.
    assert "tempTimer" in CHAT and "clearInterval(tempTimer)" in CHAT
    assert "Still waiting for the model" in CHAT
    assert "toolActivityLabel(tool.name)" in CHAT
    assert "Using a tool:" not in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
