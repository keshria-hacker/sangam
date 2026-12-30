"""P51B12-A chat depth: dictation fifths/compound-percent/ratio/
spoken-time/Hindi-maths/Greek/units half-converted, sensible
transform chips dropped, generic headings earning chips,
Continue table/quote/heading/rule/emphasis/emoji glue, and
file/git tool names raw in Thinking steps. Mic beside Send and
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


def test_dictation_fractions_percent_ratio_time_units():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Fifths/sixths/eighths stayed words beside converted thirds.
    assert text("one fifth of 100") == "⅕ of 100"
    assert text("two fifths") == "⅖"
    assert text("five eighths") == "⅝"
    assert text("seven tenths") == "7/10"
    # Compound spelled numbers half-converted ("Twenty 5%").
    assert text("twenty five percent discount") == "25% discount"
    assert text("ninety nine percent") == "99%"
    assert text("one twenty five percent") == "125%"
    # Ratio stayed words.
    assert text("ratio 3 is to 4") == "Ratio 3:4"
    assert text("ratio three is to four") == "Ratio 3:4"
    assert text("3 is to 4 is to 5") == "3:4:5"
    # am/pm-anchored spoken times stayed words.
    assert text("five thirty pm ko aana") == "5:30 pm ko aana"
    assert text("ten thirty am class hai") == "10:30 am class hai"
    assert text("six forty five pm") == "6:45 pm"
    assert text("five pm ko aana") == "5 pm ko aana"
    assert text("5 30 pm") == "5:30 pm"
    assert text("seven o clock") == "7:00"
    # Units and singular degree stayed words.
    assert text("speed 60 km per hour") == "Speed 60 km/h"
    assert text("10 meters per second") == "10 m/s"
    assert text("5 meter per second square") == "5 m/s²"
    assert text("speed limit 40 kmph") == "Speed limit 40 km/h"
    assert text("angle 90 degree") == "Angle 90°"
    assert text("temperature 37 degree") == "Temperature 37°"
    assert "one fifth" in CTRL  # browser mirror, node-exercised


def test_dictation_hindi_maths_greek_letters():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Hindi maths stayed words while English twins converted.
    assert text("paanch jod teen barabar aath") == "5+3 = 8"
    assert text("das guna paanch") == "10×5"
    assert text("bees ghata paanch") == "20-5"
    assert text("solah bhaag chaar") == "16÷4"
    assert text("do upon teen") == "2/3"
    assert text("do plus do barabar chaar") == "2+2 = 4"
    assert text("two upon three") == "2/3"
    assert text("one by two plus one by three") == "1/2+1/3"
    assert text("volume 4 by 3 pi r cube") == "Volume 4/3 π r³"
    # Content phrases stay words.
    assert text("photo 4 by 6 print karo") == "Photo 4 by 6 print karo"
    assert text("ek lakh rupaye") == "Ek lakh rupaye"
    # Greek/trig stayed words beside converted equals/degrees.
    assert text("sin theta plus cos theta") == "Sin θ + cos θ"
    assert text("alpha plus beta") == "α + β"
    assert text("delta plus theta") == "δ + θ"
    assert text("mu equals 5") == "μ = 5"
    assert text("theta equals 30 degree") == "θ = 30°"
    assert text("alpha beta gamma") == "Alpha beta gamma"
    # Letter square/cube words and the whole-square form.
    assert text("a square plus b square") == "A² + b²"
    assert text("area equals pi r square") == "Area = π r²"
    assert text("formula a plus b whole square") == \
        "Formula (a + b)²"
    assert text("draw a square") == "Draw a square"
    # Reversed brackets, capital/small letter, leading dash dash.
    assert text("bracket open x plus 1 bracket close") == "(x + 1)"
    assert text("likho small b aur capital c") == "Likho b aur C"
    assert text("dash dash help chalao") == "--help chalao"


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Answer key do", "Solution batao", "Trick batao",
                 "Yaad kaise karu", "Exam mein kaise likhu",
                 "One page notes", "Doubt session karo",
                 "चित्र बनाओ", "परीक्षा में कैसे लिखूं",
                 "Derivation yaad kaise karu"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Sing a song", "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Background", "# History", "# Features",
                    "# Characteristics", "# Properties",
                    "# Structure", "# Working", "# Principle",
                    "# Laws", "# Rules", "# Units", "# Diagram",
                    "# विशेषताएं", "# संरचना", "# कार्यविधि",
                    "# नियम", "# इकाई"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_table_quote_heading_rule_emphasis():
    from backend.continuation import join_continuation

    assert join_continuation("| Name | Age |", "| Ram | 20 |") == \
        "| Name | Age |\n| Ram | 20 |"
    assert join_continuation("| A | B |\n|---|---|", "| 1 | 2 |") == \
        "| A | B |\n|---|---|\n| 1 | 2 |"
    assert join_continuation("> Quote line", "> more quote") == \
        "> Quote line\n> more quote"
    assert join_continuation("# Heading", "Body text here") == \
        "# Heading\n\nBody text here"
    assert join_continuation("---", "Next section") == \
        "---\n\nNext section"
    assert join_continuation("**Bold**", "next word") == \
        "**Bold** next word"
    assert join_continuation("*italic*", "next") == "*italic* next"
    assert join_continuation("`code`", "next word") == \
        "`code` next word"
    assert join_continuation("Hello 😀", "world") == "Hello 😀 world"
    # Split words and real paragraphs still join as before.
    assert join_continuation("# Grav", "ity") == "# Gravity"
    assert join_continuation("Hello wor", "ld again") == \
        "Hello world again"
    assert join_continuation("First.", "Second sentence.") == \
        "First.\n\nSecond sentence."
    assert "lastLine.startsWith('|')" in JOIN_JS  # JS mirror


def test_thinking_plain_tool_labels_owner_law():
    # File/git tools read raw in Thinking steps.
    for label in ("Reading that file", "Writing that file",
                  "Editing that file", "Looking at your files",
                  "Checking what changed in your project",
                  "Saving a checkpoint of your project",
                  "Updating your automation"):
        assert label in VIEW, label
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
