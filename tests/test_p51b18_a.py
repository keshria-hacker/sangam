"""P51B18-A chat depth: dictation baarah/-lis spellings, do-sau
multiplier, hissa fractions, nano/electrical/frequency/imperial
units, module/flight-number sections, Hindi square/factorial,
Hindi weekdays; paragraph/timeline/formula/uses transform chips,
generic headings; Continue Note/Tip/Laabh/Finally/Hindi-ordinal
labels and code colon-block body; brand/acronym Thinking labels.
Mic beside Send and transparent output verified.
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


def test_dictation_baarah_lis_sau_hissa():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # "baarah" (12) and -lis spellings stayed words.
    assert text("dopahar baarah baje") == "Dopahar 12:00 baje"
    assert text("paanch bajkar paintaalis minute") == "5:45"
    assert text("paintis minute") == "35 minute"
    # Multiplier before sau was dropped ("Do 100 minute").
    assert text("do sau minute") == "200 minute"
    assert text("teen sau kilo") == "300 kg"
    assert text("paanch sau rupaye") == "Paanch sau rupaye"
    # Hissa fractions stayed words beside aadha kilo.
    assert text("aadha hissa") == "½ hissa"
    assert text("chauthai hissa") == "¼ hissa"
    assert text("ek tihaai") == "⅓"
    assert text("do tihaai") == "⅔"
    assert "paintaalis:45" in CTRL  # browser mirror
    assert "baarah=12" in CTRL


def test_dictation_units_sections_maths_weekdays():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Nano/electrical/frequency/imperial units stayed words.
    assert text("das nanometre") == "10 nm"
    assert text("teen micrometre") == "3 µm"
    assert text("paanch angstrom") == "5 Å"
    assert text("paanch milliampere") == "5 mA"
    assert text("do microfarad") == "2 µF"
    assert text("paanch henry") == "5 H"
    assert text("teen tesla") == "3 T"
    assert text("paanch weber") == "5 Wb"
    assert text("teen kilojoule") == "3 kJ"
    assert text("paanch megawatt") == "5 MW"
    assert text("five gigahertz") == "5 GHz"
    assert text("paanch decibel") == "5 dB"
    assert text("five megapixel") == "5 MP"
    assert text("paanch yard") == "5 yard"
    assert text("teen mile") == "3 mile"
    assert text("five pound") == "5 pound"
    # Module/flight-number/counter/article sections stayed words.
    assert text("module three") == "Module 3"
    assert text("answer five") == "Answer 5"
    assert text("problem three") == "Problem 3"
    assert text("flight number five") == "Flight number 5"
    assert text("flat number five") == "Flat number 5"
    assert text("counter five") == "Counter 5"
    assert text("batch five") == "Batch 5"
    assert text("article five") == "Article 5"
    assert text("version five") == "Version 5"
    assert text("position five") == "Position 5"
    # Hindi square/cube/factorial/guna-zyada stayed words.
    assert text("paanch ka square") == "5²"
    assert text("teen ka cube") == "3³"
    assert text("paanch factorial") == "5!"
    assert text("teen guna zyada") == "3× zyada"
    # Hindi weekdays stayed Hinglish beside Monday.
    assert text("somvaar ko meeting hai") == "Monday ko meeting hai"
    assert text("shukravaar ko") == "Friday ko"
    assert text("रविवार को") == "Sunday को"
    assert "nanomet(?:er|re)s?=nm" in CTRL  # browser mirror
    assert "flight number|flat number" in CTRL
    assert "somvaar:'Monday'" in CTRL


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Ek paragraph mein batao",
                 "Do paragraph mein batao",
                 "Timeline bana kar do", "Graph bana kar do",
                 "Laabh haani batao", "College level par batao",
                 "Kids ke liye batao", "Teacher style mein batao",
                 "Questions bana kar do", "Notes bana kar do",
                 "Formula batao", "Daily life mein batao",
                 "Uses batao", "Upyog batao", "Mahatva batao",
                 "परिभाषा दो", "सूत्र बताओ"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Drawbacks", "# Outcome",
                    "# Prerequisites", "# Tools", "# Graph",
                    "# Table", "# Figure", "# Code", "# Output",
                    "# Error", "# Test", "# Quiz",
                    "# Comparison", "# Pros", "# Cons",
                    "# प्रयोग", "# विशेषता"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_labels_and_colon_block():
    from backend.continuation import join_continuation

    # Same-label sections glued onto one line.
    assert join_continuation("Note: this", "Note: that") == \
        "Note: this\nNote: that"
    assert join_continuation("Warning: this", "Warning: that") == \
        "Warning: this\nWarning: that"
    assert join_continuation("Tip: this", "Tip: that") == \
        "Tip: this\nTip: that"
    assert join_continuation("Example: this", "Example: that") == \
        "Example: this\nExample: that"
    # Laabh/Haani, Finally/In conclusion, Hindi ordinals glued.
    assert join_continuation("Laabh: ye", "Haani: vo") == \
        "Laabh: ye\nHaani: vo"
    assert join_continuation("Finally, this",
                             "In conclusion, that") == \
        "Finally, this\nIn conclusion, that"
    assert join_continuation("पहला बिंदु", "दूसरा बिंदु") == \
        "पहला बिंदु\nदूसरा बिंदु"
    # Block opener glued its body onto the opener line.
    assert join_continuation(
        "```python\ndef f():", "return 1\n```") == \
        "```python\ndef f():\n    return 1\n```"
    assert join_continuation(
        "```python\nwhile True:", "move()\n```") == \
        "```python\nwhile True:\n    move()\n```"
    assert join_continuation(
        "```python\nclass Snake:\n    def move(self):",
        "self.x += 1\n```") == \
        "```python\nclass Snake:\n    def move(self):\n" \
        "        self.x += 1\n```"
    # Split words still glue exactly.
    assert join_continuation("```python\npri", "nt(1)\n```") == \
        "```python\nprint(1)\n```"
    assert "P51B18-A" in JOIN_JS  # JS mirror, display = saved


def test_thinking_brand_acronym_labels_owner_law():
    # Brand/acronym tools read split or lowercase ("Open git
    # lab", "Check irctc status", "Open web p image").
    assert "irctc|ifsc|kyc|neft|rtgs|gstin" in VIEW
    assert "git lab|digi locker|deep seek" in VIEW
    assert "PyPI" in VIEW and "PostgreSQL" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
