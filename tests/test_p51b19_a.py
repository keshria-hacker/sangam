"""P51B19-A chat depth: dictation number spellings, Hindi
months, pico/pressure/temperature/radiation/Indian units,
watt-hour compounds, lecture/berth-number sections, Hindi
varg/ghan/vargmool/pratishat; example-dekar/antar/types
transform chips, generic headings; Continue labelled
sections; brand/acronym Thinking labels. Mic beside Send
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


def test_dictation_spellings_months():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # STT spellings stayed words beside gyarah/atharah.
    assert text("gyaaraah minute") == "11 minute"
    assert text("athaarah minute") == "18 minute"
    assert text("unchaalees minute") == "39 minute"
    assert text("bahaattar minute") == "72 minute"
    assert text("tihaattar minute") == "73 minute"
    assert text("athahattar minute") == "78 minute"
    assert text("unaasi minute") == "79 minute"
    assert text("atthaasi minute") == "88 minute"
    assert text("navaasi minute") == "89 minute"
    assert text("atthaanve minute") == "98 minute"
    assert text("ninnyaanve minute") == "99 minute"
    # Hindi months stayed Hinglish beside January; a day
    # number or mein/ko anchors it, a bare name stays.
    assert text("janvari mein exam hai") == "January mein exam hai"
    assert text("farvari mein") == "February mein"
    assert text("aprail mein") == "April mein"
    assert text("jun mein") == "June mein"
    assert text("julaai mein") == "July mein"
    assert text("agast mein") == "August mein"
    assert text("sitambar mein") == "September mein"
    assert text("aktoobar mein") == "October mein"
    assert text("navambar mein") == "November mein"
    assert text("disambar mein") == "December mein"
    assert text("जनवरी में") == "January में"
    assert text("दिसंबर में") == "December में"
    assert text("paanch janvari") == "5 January"
    assert text("pandrah agast") == "15 August"
    assert text("Jun is my friend") == "Jun is my friend"
    assert "ninnyaanve:99" in CTRL  # browser mirror
    assert "janvari:'January'" in CTRL


def test_dictation_units_sections_maths():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Pico/pressure/temperature/radiation/Indian units and
    # watt-hour compounds stayed words or split.
    assert text("paanch picometre") == "5 pm"
    assert text("teen femtometre") == "3 fm"
    assert text("paanch kilopascal") == "5 kPa"
    assert text("teen megapascal") == "3 MPa"
    assert text("paanch watt hour") == "5 Wh"
    assert text("teen kilowatt hour") == "3 kWh"
    assert text("five watt hour") == "5 Wh"
    assert text("teen celsius") == "3 °C"
    assert text("paanch fahrenheit") == "5 °F"
    assert text("teen radian") == "3 rad"
    assert text("paanch steradian") == "5 sr"
    assert text("paanch becquerel") == "5 Bq"
    assert text("teen gray") == "3 Gy"
    assert text("paanch sievert") == "5 Sv"
    assert text("teen katal") == "3 kat"
    assert text("teen siemens") == "3 S"
    assert text("paanch farad") == "5 F"
    assert text("teen ampere hour") == "3 Ah"
    assert text("paanch volt ampere") == "5 VA"
    assert text("paanch varg metre") == "5 m²"
    assert text("teen ghan metre") == "3 m³"
    assert text("teen square feet") == "3 ft²"
    assert text("paanch tola") == "5 tola"
    assert text("teen carat") == "3 carat"
    assert text("teen microgram") == "3 µg"
    assert text("teen kilolitre") == "3 kL"
    assert text("paanch gallon") == "5 gallon"
    # Lecture/semester/berth-number/clause sections stayed
    # words beside "class five".
    assert text("lecture five") == "Lecture 5"
    assert text("session five") == "Session 5"
    assert text("semester five") == "Semester 5"
    assert text("berth number five") == "Berth number 5"
    assert text("coach number five") == "Coach number 5"
    assert text("platform number five") == "Platform number 5"
    assert text("terminal five") == "Terminal 5"
    assert text("ward number five") == "Ward number 5"
    assert text("paragraph five") == "Paragraph 5"
    assert text("appendix five") == "Appendix 5"
    assert text("clause five") == "Clause 5"
    assert text("amendment five") == "Amendment 5"
    # Hindi varg/ghan/vargmool/pratishat stayed words beside
    # "paanch ka square" / "five percent".
    assert text("paanch ka varg") == "5²"
    assert text("teen ka ghan") == "3³"
    assert text("paanch ka vargmool") == "√5"
    assert text("paanch pratishat") == "5%"
    assert text("five per cent") == "5%"
    assert "picomet(?:er|re)s?=pm" in CTRL  # browser mirror
    assert "berth number|coach number" in CTRL


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Example dekar batao", "Udaharan do",
                 "Saral bhasha mein batao", "Sankshep do",
                 "Interview ke liye batao",
                 "Bachchon ke liye batao",
                 "Beginner ke liye batao", "Point wise batao",
                 "Antar batao", "Karan batao", "Parinaam batao",
                 "Upyogita batao", "Prayog batao",
                 "Visheshata batao", "Prakar batao",
                 "Types batao", "Itihaas batao",
                 "Bhavishya batao", "Rozmarra ka udaharan do",
                 "प्रकार बताओ", "विशेषता बताओ"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Categories", "# Significance",
                    "# Aim", "# Scope", "# Interpretation",
                    "# Recommendation", "# Suggestions"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_labelled_sections():
    from backend.continuation import join_continuation

    # Labelled sections glued onto one line while
    # Note->Warning took their own line.
    assert join_continuation("Problem: this",
                             "Solution: that") == \
        "Problem: this\nSolution: that"
    assert join_continuation("Cause: this", "Effect: that") == \
        "Cause: this\nEffect: that"
    assert join_continuation("Before: this", "After: that") == \
        "Before: this\nAfter: that"
    assert join_continuation("Input: this", "Output: that") == \
        "Input: this\nOutput: that"
    assert join_continuation("Summary: this",
                             "Conclusion: that") == \
        "Summary: this\nConclusion: that"
    assert join_continuation("Tip: this", "Note: that") == \
        "Tip: this\nNote: that"
    assert join_continuation("Pehla: ye", "Doosra: vo") == \
        "Pehla: ye\nDoosra: vo"
    assert join_continuation("सारांश: यह", "निष्कर्ष: वह") == \
        "सारांश: यह\nनिष्कर्ष: वह"
    assert join_continuation("प्रश्न: यह", "उत्तर: वह") == \
        "प्रश्न: यह\nउत्तर: वह"
    # Split words still glue exactly.
    assert join_continuation("```python\npri",
                             "nt(1)\n```") == \
        "```python\nprint(1)\n```"
    assert "P51B19-A" in JOIN_JS  # JS mirror, display = saved


def test_thinking_brand_acronym_labels_owner_law():
    # Brand/acronym tools read split or lowercase ("Open
    # stack overflow", "Run node JS", "Check epfo account").
    assert "epfo|bsnl|sbi|hdfc|icici" in VIEW
    assert "stack overflow|tensor flow|web assembly" in VIEW
    assert "'node JS': 'Node.js'" in VIEW
    assert "'py torch': 'PyTorch'" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
