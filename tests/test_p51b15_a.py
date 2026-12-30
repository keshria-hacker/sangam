"""P51B15-A chat depth: dictation durations/Hindi units/
percent/month dates/sections, "first period" eaten as
punctuation, transform chips dropped, generic headings
earning chips, Continue labelled-section glue, and acronym
tool names glued in Thinking. Mic beside Send and
transparent output verified in place.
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


def test_dictation_duration_hour_period():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # The chhah spelling of six stayed words beside chhe.
    assert text("subah chhah baje") == "Subah 6:00 baje"
    assert text("shaam cheh baje") == "Shaam 6:00 baje"
    # Durations stayed words while clock times converted.
    assert text("paanch minute ruko") == "5 minute ruko"
    assert text("das minute mein aao") == "10 minute mein aao"
    assert text("chaalis minute") == "40 minute"
    assert text("do ghante lagega") == "2 ghante lagega"
    assert text("aadhe ghante mein") == "½ ghante mein"
    assert text("pauna ghanta") == "¾ ghanta"
    assert text("fifteen minutes") == "15 minutes"
    assert text("thirty seconds") == "30 seconds"
    assert text("twenty four hours") == "24 hours"
    assert text("five days") == "5 days"
    assert text("do din lagega") == "2 din lagega"
    assert text("paanch saal pehle") == "5 saal pehle"
    # Idioms stay words.
    assert text("one day I went to school") == \
        "One day I went to school"
    assert text("ek din ek raja tha") == "Ek din ek raja tha"
    # A school period was eaten as spoken punctuation.
    assert text("first period") == "First period"
    assert text("second period mein maths hai") == \
        "Second period mein maths hai"
    assert text("hello period") == "Hello."
    assert "hiH.chhah=6" in CTRL  # browser mirror
    assert "(?<!first)" in CTRL


def test_dictation_hindi_units_percent_month_section():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Hindi number + plain unit/percent stayed words.
    assert text("das kilometre door hai") == "10 km door hai"
    assert text("bees kilometer per hour") == "20 km/h"
    assert text("paanch meter lamba") == "5 m lamba"
    assert text("do feet uncha") == "2 ft uncha"
    assert text("pachaas percent marks") == "50% marks"
    assert text("sau percent") == "100%"
    # Hindi number + month stayed words.
    assert text("pandrah august ko chhutti hai") == \
        "15 August ko chhutti hai"
    assert text("do october") == "2 October"
    # Bare section numbers stayed words.
    assert text("page five kholo") == "Page 5 kholo"
    assert text("question three ka answer") == \
        "Question 3 ka answer"
    assert text("section five") == "Section 5"
    assert text("step three") == "Step 3"
    assert text("roll number fifteen hai") == \
        "Roll number 15 hai"
    assert text("seat number ten") == "Seat number 10"
    # Hundred + unit stayed words.
    assert text("hundred grams") == "100 g"
    assert text("five hundred ml") == "500 ml"
    # Singular fractions and half/quarter quantities.
    assert text("two third") == "⅔"
    assert text("three fifth") == "⅗"
    assert text("half kilo") == "½ kilo"
    assert text("quarter litre") == "¼ litre"
    # Log/trig/power number words stayed words.
    assert text("log ten") == "Log 10"
    assert text("cos sixty") == "Cos 60"
    assert text("tan forty five") == "Tan 45"
    assert text("ten power three") == "10 ^ 3"
    assert text("power bank kharab hai") == \
        "Power bank kharab hai"
    assert "roll number" in CTRL  # browser mirror


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Points mein likho", "Example ke saath batao",
                 "Very short answer", "Long answer likho",
                 "Speech English mein do", "Debate English mein",
                 "Project file banao", "PPT points do",
                 "Map work batao", "Label diagram",
                 "Steps batao", "Simple English mein",
                 "Class 10 level par batao", "Board exam style",
                 "CBSE pattern", "NCERT ke hisaab se",
                 "Sample paper banao", "माइंड मैप बनाओ",
                 "तालिका में बताओ"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Sing a song", "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Index", "# Takeaway", "# Recap",
                    "# Wrap Up", "# At a Glance",
                    "# Quick Summary", "# Description",
                    "# Kinds", "# Merits", "# Demerits",
                    "# Causes", "# Effects", "# Reasons",
                    "# Importance", "# Role", "# Function",
                    "# Components", "# Parts", "# Procedure",
                    "# Method", "# Theorem", "# Law",
                    "# Theory", "# Concept", "# Topic",
                    "# Chapter", "# Unit", "# Lesson",
                    "# कारण", "# प्रभाव", "# महत्व"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_labelled_sections():
    from backend.continuation import join_continuation

    assert join_continuation(
        "Step 1: Open it", "Step 2: Close it") == \
        "Step 1: Open it\nStep 2: Close it"
    assert join_continuation(
        "Chapter 1: Intro", "Chapter 2: Body") == \
        "Chapter 1: Intro\nChapter 2: Body"
    assert join_continuation("Q1. What is", "Q2. Why is") == \
        "Q1. What is\nQ2. Why is"
    assert join_continuation(
        "**Step 1:** do", "**Step 2:** do") == \
        "**Step 1:** do\n**Step 2:** do"
    assert join_continuation("**Q:** What", "**A:** This") == \
        "**Q:** What\n**A:** This"
    assert join_continuation("Pros: good", "Cons: bad") == \
        "Pros: good\nCons: bad"
    assert join_continuation(
        "प्रश्न 1: क्या", "प्रश्न 2: क्यों") == \
        "प्रश्न 1: क्या\nप्रश्न 2: क्यों"
    # Split words still glue; a different label is prose.
    assert join_continuation("Hello wor", "ld again") == \
        "Hello world again"
    assert "P51B15-A mirror" in JOIN_JS  # JS mirror


def test_thinking_acronym_labels_owner_law():
    # Acronym tools read glued ("Get pdffile").
    assert "([A-Z]+)([A-Z][a-z])" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
