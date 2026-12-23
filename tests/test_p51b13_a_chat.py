"""P51B13-A chat depth: Hindi/English clock phrases, spelled
units, ordinal dates, trig-square/set/log/root dictation,
transform chips dropped, generic headings earning chips,
Continue strike/math/quote/list/indented-code glue, and
search_tools/api_* tool names raw in Thinking steps. Mic
beside Send and transparent output verified in place.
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


def test_dictation_clock_units_dates():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Hindi clock phrases stayed words beside "5:30 pm".
    assert text("saadhe paanch baje aana") == "5:30 baje aana"
    assert text("dhai baje class hai") == "2:30 baje class hai"
    assert text("dedh baje aana") == "1:30 baje aana"
    assert text("sava paanch baje") == "5:15 baje"
    assert text("paune chhe baje") == "5:45 baje"
    assert text("साढ़े पांच बजे आना") == "5:30 बजे आना"
    assert text("ढाई बजे") == "2:30 बजे"
    assert text("पौने छह बजे") == "5:45 बजे"
    # English clock phrases likewise.
    assert text("half past five") == "5:30"
    assert text("quarter past five") == "5:15"
    assert text("quarter to six") == "5:45"
    assert text("ten minutes past five") == "5:10"
    assert text("five minutes to six") == "5:55"
    assert text("half hour") == "Half hour"
    # Spelled/digit units stayed words.
    assert text("five feet six inches") == "5 ft 6 in"
    assert text("height 5 feet 6 inch") == "Height 5 ft 6 in"
    assert text("weight 60 kilogram") == "Weight 60 kg"
    assert text("weight sixty kilogram") == "Weight 60 kg"
    assert text("area 5 square meter") == "Area 5 m²"
    assert text("volume 5 cubic meter") == "Volume 5 m³"
    # Ordinal dates and numbered sections stayed words.
    assert text("twenty first january") == "21 January"
    assert text("first january ko") == "1 January ko"
    assert text("january first") == "January 1"
    assert text("chapter five padho") == "Chapter 5 padho"
    assert text("page number five kholo") == "Page number 5 kholo"
    assert text("class ten ka syllabus") == "Class 10 ka syllabus"
    assert text("first rank") == "First rank"
    assert "saadhe|saade|sadhe" in CTRL  # browser mirror


def test_dictation_trig_set_log_root_letters():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Trig-square half-converted (second theta stayed a word).
    assert text("sin square theta plus cos square theta") == \
        "Sin² θ + cos² θ"
    assert text("log base ten of hundred") == "Log₁₀ of hundred"
    assert text("log base 2 of 8") == "Log₂ of 8"
    assert text("natural log of x") == "Ln x"
    assert text("integral of x dx") == "∫ x dx"
    assert text("d y by d x") == "dy/dx"
    assert text("a union b") == "A ∪ b"
    assert text("a intersection b") == "A ∩ b"
    assert text("x belongs to set a") == "X ∈ a"
    assert text("for all x") == "∀x"
    assert text("there exists x") == "∃x"
    assert text("infinity plus one") == "∞ + 1"
    assert text("root two plus root three") == "√2 + √3"
    assert text("square root of sixteen") == "√16"
    assert text("cube root of eight") == "∛8"
    assert text("ten raise to power two") == "10 ^ 2"
    assert text("ab parallel cd") == "Ab ∥ cd"
    assert text("ab perpendicular to cd") == "Ab ⊥ cd"
    assert text("x tends to zero") == "X → 0"
    # A small/variable letter earned a sentence capital.
    assert text("small b likho") == "b likho"
    assert text("small x plus capital y") == "x + Y"
    assert text("x plus y equals z") == "X + y = z"
    assert text("e to the power x") == "e ^ x"
    # Content phrases stay words.
    assert text("draw a square") == "Draw a square"
    assert text("alpha beta gamma") == "Alpha beta gamma"
    assert text("ek lakh rupaye") == "Ek lakh rupaye"
    assert "sin|cos|tan|cot|sec|cosec" in CTRL


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Revision karo", "Weightage batao",
                 "Syllabus batao", "Rapid fire karo",
                 "One word mein batao",
                 "Fill in the blanks banao", "True false banao",
                 "Match the following banao",
                 "Diagram label karo", "Practical file banao",
                 "Viva ke liye taiyaar karo", "Resume points banao",
                 "Caption likho", "Hashtags do",
                 "Thumbnail text batao", "Hook batao",
                 "Script likho", "Voiceover likho",
                 "Subtitles banao", "उदाहरण सहित समझाओ",
                 "रिवीजन कराओ"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Sing a song", "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Important", "# Remember", "# Derivation",
                    "# Proof", "# Explanation", "# Discussion",
                    "# Observation", "# Key Takeaways",
                    "# Highlights", "# Central Idea", "# Theme",
                    "# Moral", "# Chapter Summary", "# नोट",
                    "# महत्वपूर्ण बिंदु"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_strike_math_quote_list_indent():
    from backend.continuation import join_continuation

    assert join_continuation("~~strike~~", "next word") == \
        "~~strike~~ next word"
    assert join_continuation("$$x+1$$", "next") == "$$x+1$$ next"
    assert join_continuation("$x+1$", "next") == "$x+1$ next"
    assert join_continuation('"Hello"', "world") == '"Hello" world'
    assert join_continuation("'Hello'", "world") == "'Hello' world"
    assert join_continuation("a) First", "b) Second") == \
        "a) First\nb) Second"
    assert join_continuation("(1) First", "(2) Second") == \
        "(1) First\n(2) Second"
    assert join_continuation("  - nested", "  - next") == \
        "  - nested\n  - next"
    # An indented next code line glued onto the cut line.
    assert join_continuation("def f():", "    return 1") == \
        "def f():\n    return 1"
    assert join_continuation(
        "```python\ndef f():", "    return 1\n```") == \
        "```python\ndef f():\n    return 1\n```"
    assert join_continuation("Hello /", "world") == "Hello / world"
    # A bare decimal cut was read as a numbered list.
    assert join_continuation("3.", "14 is pi") == "3.14 is pi"
    assert join_continuation("1.", "First") == "1. First"
    # Split words and real paragraphs still join as before.
    assert join_continuation("Hello wor", "ld again") == \
        "Hello world again"
    assert join_continuation("First.", "Second sentence.") == \
        "First.\n\nSecond sentence."
    assert "~~[^~]+~~|" in JOIN_JS  # JS mirror


def test_thinking_plain_tool_labels_owner_law():
    # search_tools / connected-service tools read raw.
    assert "Finding the right tool" in VIEW
    assert "Using your connected service" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
