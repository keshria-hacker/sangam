"""P51B16-A chat depth: dictation sade/second/units/sections/
trig/cardinal dates/bata fraction, transform chips dropped,
generic headings earning chips, Continue bullet/Q-A/word-label/
complete-code-statement glue, and acronym/brand tool names in
Thinking. Mic beside Send and transparent output verified.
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


def test_dictation_sade_second_units_degree():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # "sade" spelling lost the half beside "saadhe".
    assert text("sade paanch baje") == "5:30 baje"
    assert text("subah sade nau baje") == "Subah 9:30 baje"
    # Hindi number + second stayed words beside minute.
    assert text("paanch second ruko") == "5 second ruko"
    assert text("teen seconds") == "3 seconds"
    # Hindi/English heavy, electrical and land units.
    assert text("das milligram") == "10 mg"
    assert text("teen millimetre") == "3 mm"
    assert text("do ton") == "2 tonne"
    assert text("paanch quintal") == "5 quintal"
    assert text("five volt") == "5 V"
    assert text("two kilowatt") == "2 kW"
    assert text("paanch volt") == "5 V"
    assert text("sau watt") == "100 W"
    assert text("do calorie") == "2 cal"
    assert text("paanch acre") == "5 acre"
    assert text("two hectare") == "2 ha"
    # Hindi number + degree stayed words.
    assert text("paanch degree celsius") == "5°C"
    assert text("paanch degree") == "5°"
    assert "sadhe|sade" in CTRL  # browser mirror
    assert "seconds?|ghanta" in CTRL


def test_dictation_sections_trig_dates_bata():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Section nouns stayed words beside "chapter three".
    assert text("volume three kholo") == "Volume 3 kholo"
    assert text("formula five likho") == "Formula 5 likho"
    assert text("standard ten") == "Standard 10"
    assert text("grade ten") == "Grade 10"
    assert text("level five") == "Level 5"
    assert text("stage three") == "Stage 3"
    assert text("phase two") == "Phase 2"
    assert text("platform three") == "Platform 3"
    assert text("gate number two") == "Gate number 2"
    assert text("floor three") == "Floor 3"
    assert text("rank five aaya") == "Rank 5 aaya"
    assert text("chapter twenty six") == "Chapter 26"
    # sec/cot/cosec stayed words beside sin/cos/tan.
    assert text("sec sixty") == "Sec 60"
    assert text("cot forty five") == "Cot 45"
    assert text("cosec thirty") == "Cosec 30"
    assert text("secant sixty") == "Secant 60"
    # English cardinal dates stayed words; invalid/modal stay.
    assert text("fifteen august ko") == "15 August ko"
    assert text("august fifteen ko") == "August 15 ko"
    assert text("twenty six january") == "26 January"
    assert text("january twenty six") == "January 26"
    assert text("thirty one december") == "31 December"
    assert text("thirty two january") == "Thirty two January"
    assert text("january thirty two") == "January thirty two"
    assert text("five may go") == "Five May go"
    # Hindi bata fraction; "bata do" the verb stays words.
    assert text("teen bata chaar hissa") == "3/4 hissa"
    assert text("chaar bata paanch") == "4/5"
    assert text("ek bata do hissa") == "1/2 hissa"
    assert text("paanch bata do") == "Paanch bata do"
    assert text("mujhe bata do") == "Mujhe bata do"
    assert "gate number" in CTRL  # browser mirror
    assert "bata" in CTRL


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Marathi mein batao", "Tamil mein batao",
                 "One line mein batao", "Ek line mein jawab do",
                 "Table bana kar do", "Formula list do",
                 "Interview style mein batao", "PhD level par batao",
                 "Research style mein likho", "Similarities batao",
                 "Cause effect batao", "Saransh do",
                 "निष्कर्ष बताओ", "परिभाषा बताओ",
                 "महत्वपूर्ण बिंदु बताओ", "संक्षेप में बताओ",
                 "सरल भाषा में बताओ", "कठिन शब्द समझाओ"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Sing a song", "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Analysis", "# Exercises", "# Revision",
                    "# विशेषताएँ"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_bullet_labels_code_statement():
    from backend.continuation import join_continuation

    assert join_continuation("• apple", "• banana") == \
        "• apple\n• banana"
    assert join_continuation("Q: What is it", "A: It is this") == \
        "Q: What is it\nA: It is this"
    assert join_continuation("Question: What", "Answer: This") == \
        "Question: What\nAnswer: This"
    assert join_continuation("Note: remember", "Warning: careful") == \
        "Note: remember\nWarning: careful"
    assert join_continuation("Step one: do", "Step two: do") == \
        "Step one: do\nStep two: do"
    assert join_continuation("Section A: x", "Section B: y") == \
        "Section A: x\nSection B: y"
    # Complete code statements took no line inside the fence.
    assert join_continuation(
        "```python\nprint(1)", "print(2)\n```") == \
        "```python\nprint(1)\nprint(2)\n```"
    assert join_continuation(
        "```python\nx = 5", "y = 6\n```") == \
        "```python\nx = 5\ny = 6\n```"
    # Split words/expressions still glue exactly.
    assert join_continuation("```python\npri", "nt(1)\n```") == \
        "```python\nprint(1)\n```"
    assert join_continuation("```python\nx = foo(", "bar)\n```") == \
        "```python\nx = foo(bar)\n```"
    assert join_continuation("Hello wor", "ld again") == \
        "Hello world again"
    assert "P51B16-A complete statement" in JOIN_JS  # JS mirror


def test_thinking_acronym_brand_labels_owner_law():
    # Acronym/brand tools read glued or split ("Get https
    # connection", "Search you tube", "Get3 d model").
    assert "https|http" in VIEW
    assert "you tube|whats app" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
