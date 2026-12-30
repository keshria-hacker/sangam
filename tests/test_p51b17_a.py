"""P51B17-A chat depth: Hindi numbers 21-99, bajkar time,
sub-second/data/SI units, row/coach sections, month+Hindi
dates, Hindi ratio, aadha percent, inverse trig, cube root,
next line, transform chips, generic headings, Continue
import/let/return + dash/Ans/numbered-colon/First-Second
joins, and brand/acronym Thinking labels. Mic beside Send
and transparent output verified.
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


def test_dictation_hindi_numbers_bajkar_ratio():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Hindi 21-99 stayed words beside tees/chaalis/pachaas;
    # "saath" (60, also "with") stays words.
    assert text("ikkees minute") == "21 minute"
    assert text("baees minute") == "22 minute"
    assert text("pachchees kilo") == "25 kg"
    assert text("ikkaavan kilo") == "51 kg"
    assert text("ninyaanve percent") == "99%"
    assert text("saath minute") == "Saath minute"
    # Bajkar clock stayed words beside saadhe baje.
    assert text("paanch bajkar dus minute") == "5:10"
    assert text("paanch baj ke pandrah minute") == "5:15"
    # Hindi ratio stayed words beside English is-to.
    assert text("teen ratio chaar") == "3:4"
    assert text("do is to teen") == "2:3"
    assert "ikkees:21" in CTRL  # browser mirror
    assert "baj(?:kar" in CTRL


def test_dictation_units_sections_dates_maths():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Sub-second/data/SI units stayed words, both lanes.
    assert text("paanch millisecond") == "5 ms"
    assert text("five gigabyte") == "5 GB"
    assert text("do terabyte") == "2 TB"
    assert text("teen pascal") == "3 Pa"
    assert text("paanch ohm") == "5 \u03a9"
    assert text("do kelvin") == "2 K"
    assert text("das millilitre") == "10 ml"
    assert text("teen square metre") == "3 m\u00b2"
    assert text("paanch cubic metre") == "5 m\u00b3"
    assert text("paanch degree fahrenheit") == "5\u00b0F"
    # Row/coach/graph/ward sections stayed words.
    assert text("row five") == "Row 5"
    assert text("seat five") == "Seat 5"
    assert text("coach five") == "Coach 5"
    assert text("division two") == "Division 2"
    assert text("graph three") == "Graph 3"
    assert text("house number ten") == "House number 10"
    # Month-first Hindi date stayed words.
    assert text("august pandrah ko") == "August 15 ko"
    assert text("january do ko") == "January 2 ko"
    # Aadha percent, inverse trig, cube root, next line.
    assert text("aadha percent") == "\u00bd%"
    assert text("tan inverse x") == "Tan\u207b\u00b9 x"
    assert text("cube root eight") == "\u221b8"
    assert text("hello next line world") == "Hello\nWorld"
    assert "house number|row|seat" in CTRL  # browser mirror
    assert "milliseconds?=ms" in CTRL


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Assamese mein batao", "Two lines mein batao",
                 "Three lines mein batao",
                 "Flowchart bana kar do", "Diagram bana kar do",
                 "Chart bana kar do", "Comparison batao",
                 "Beginner level par batao",
                 "Advanced level par batao",
                 "Exam point of view se batao",
                 "Practical mein batao", "सारांश बताओ",
                 "लाभ हानि बताओ", "चित्र बनाकर समझाओ"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Answers", "# Materials", "# Safety",
                    "# Warning", "# Tips", "# Tricks",
                    "# Facts", "# Information", "# Data",
                    "# Vocabulary", "# Grammar",
                    "# Translation"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_import_let_return_labels():
    from backend.continuation import join_continuation

    # Import/JS-declaration statements glued inside the fence.
    assert join_continuation(
        "```python\nimport os", "import sys\n```") == \
        "```python\nimport os\nimport sys\n```"
    assert join_continuation(
        "```js\nlet x = 1", "let y = 2\n```") == \
        "```js\nlet x = 1\nlet y = 2\n```"
    # Return/pass tail glued the next statement.
    assert join_continuation(
        "```python\nreturn x", "y = 2\n```") == \
        "```python\nreturn x\ny = 2\n```"
    assert join_continuation(
        "```python\npass", "x = 1\n```") == \
        "```python\npass\nx = 1\n```"
    # Dash/Ans/numbered-colon/First-Second sections glued.
    assert join_continuation("Step 1 - open", "Step 2 - close") == \
        "Step 1 - open\nStep 2 - close"
    assert join_continuation("Ans: this", "Ans: that") == \
        "Ans: this\nAns: that"
    assert join_continuation("1: open", "2: close") == \
        "1: open\n2: close"
    assert join_continuation("First, do this", "Second, do that") == \
        "First, do this\nSecond, do that"
    assert join_continuation("Firstly this", "Secondly that") == \
        "Firstly this\nSecondly that"
    # Split words still glue exactly.
    assert join_continuation("```python\npri", "nt(1)\n```") == \
        "```python\nprint(1)\n```"
    assert join_continuation("Hello wor", "ld again") == \
        "Hello world again"
    assert "P51B17-A labels" in JOIN_JS  # JS mirror


def test_thinking_brand_acronym_labels_owner_law():
    # Brand/acronym tools read split or lowercase ("Open git
    # hub", "Check aws status", "Get2 fa status").
    assert "git hub|chat gpt" in VIEW
    assert "aws|gps|ios|rss|pin|sim|upi" in VIEW
    assert "IPv6" in VIEW and "2FA" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
