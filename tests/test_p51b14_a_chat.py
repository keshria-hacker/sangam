"""P51B14-A chat depth: plain Hindi hour, fraction quantities,
chemistry/pi dictation, spelled abbreviated units, class
ordinals, transform chips dropped, generic headings earning
chips, Continue roman/Devanagari/setext/footnote/degree glue,
and namespaced tool names raw in Thinking. Mic beside Send
and transparent output verified in place.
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
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_dictation_plain_hour_quantity_chem_pi():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # A plain Hindi hour stayed words beside saadhe/dhai.
    assert text("kal subah saat baje uthna hai") == \
        "Kal subah 7:00 baje uthna hai"
    assert text("ek baje class hai") == "1:00 baje class hai"
    assert text("सात बजे आना") == "7:00 बजे आना"
    assert text("kitne baje hain") == "Kitne baje hain"
    # Hindi fraction quantities stayed words.
    assert text("aadha kilo cheeni") == "½ kilo cheeni"
    assert text("paav kilo") == "¼ kilo"
    assert text("sava kilo aata") == "1¼ kilo aata"
    assert text("dedh kilo") == "1½ kilo"
    assert text("dhai kilo") == "2½ kilo"
    assert text("paune do kilo") == "1¾ kilo"
    assert text("sava do kilo") == "2¼ kilo"
    assert text("dhai sau gram") == "250 g"
    assert text("sava sau") == "125"
    assert text("aadha ghanta lagega") == "½ ghanta lagega"
    assert text("आधा किलो चीनी") == "½ किलो चीनी"
    assert text("ढाई सौ") == "250"
    assert text("aadha kaam ho gaya") == "Aadha kaam ho gaya"
    # Chemistry formulas landed lowercase / half words.
    assert text("h two o ka formula") == "H₂O ka formula"
    assert text("h2o ka formula") == "H₂O ka formula"
    assert text("co two gas") == "CO₂ gas"
    assert text("hcl") == "HCl"
    assert text("c6h12o6") == "C₆H₁₂O₆"
    # Pi forms stayed words beside pi r square.
    assert text("two pi r") == "2πr"
    assert text("circumference two pi r hai") == \
        "Circumference 2πr hai"
    assert text("pi into r") == "π × r"
    assert text("pi r batao") == "πr batao"
    assert "qU" in CTRL  # browser mirror


def test_dictation_abbrev_units_class_ordinal():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Spelled number + abbreviated unit stayed words.
    assert text("ten cm") == "10 cm"
    assert text("diameter ten cm") == "Diameter 10 cm"
    assert text("ten km per hour") == "10 km/h"
    assert text("ten kilometer per hour") == "10 km/h"
    assert text("speed ten meter per second") == "Speed 10 m/s"
    assert text("five kg") == "5 kg"
    assert text("paanch kilo aata") == "5 kg aata"
    assert text("do litre doodh") == "2 L doodh"
    assert text("5 kilo") == "5 kg"
    # Class ordinals stayed words while class ten converted.
    assert text("class twelfth ka syllabus") == \
        "Class 12 ka syllabus"
    assert text("twelfth class") == "Class 12"
    assert text("tenth board exam") == "10th board exam"
    assert text("first rank") == "First rank"
    assert "km per hour=km/h" in CTRL  # browser mirror


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Compare karo", "Pros cons batao",
                 "Board pattern batao",
                 "Handwritten notes style mein do",
                 "Speech likho", "Debate points do",
                 "Letter likho", "Notice likho",
                 "Summary Hindi mein do",
                 "Simple bhasha mein batao",
                 "Mock test banao", "Solutions batao",
                 "Infographic banao", "अंतर बताओ"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Sing a song", "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Contents", "# Preface", "# Abstract",
                    "# Methodology", "# Findings",
                    "# Limitations", "# Future Work",
                    "# Final Answer", "# Solution",
                    "# Process", "# Benefits", "# Uses",
                    "# Classification", "# सार", "# प्रस्तावना"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_roman_setext_footnote_degree():
    from backend.continuation import join_continuation

    assert join_continuation("i. First", "ii. Second") == \
        "i. First\nii. Second"
    assert join_continuation("iv. Fourth", "v. Fifth") == \
        "iv. Fourth\nv. Fifth"
    assert join_continuation("क) पहला", "ख) दूसरा") == \
        "क) पहला\nख) दूसरा"
    assert join_continuation("Title\n===", "body text") == \
        "Title\n===\n\nbody text"
    # The footnote label was eaten as a repeated tail.
    assert join_continuation("Text [^1]", "[^1]: footnote") == \
        "Text [^1]\n\n[^1]: footnote"
    assert join_continuation("Angle 90°", "is right") == \
        "Angle 90° is right"
    assert join_continuation("Temperature 30°C", "today") == \
        "Temperature 30°C today"
    assert join_continuation("H₂O", "is water") == "H₂O is water"
    assert join_continuation("**Step 1**", "**Step 2**") == \
        "**Step 1** **Step 2**"
    # Split words / mid-word heading cuts still glue.
    assert join_continuation("Hello wor", "ld again") == \
        "Hello world again"
    assert join_continuation("# Grav", "ity is a force") == \
        "# Gravity is a force"
    assert "[^" in CHAT  # JS mirror


def test_thinking_plain_tool_labels_owner_law():
    # Namespaced/camelCase external tools read raw.
    assert "split(/[./:]/)" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
