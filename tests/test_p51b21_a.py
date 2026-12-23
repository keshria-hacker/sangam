"""P51B21-A chat depth: dictation short number spellings,
ek sau, fathom/micron/mega-micro/terahertz/gauss/darjan/
rpm units, per-minute/per-second/square-mile compounds,
row-number/flat/bed/verse/shloka sections, varg/dugna/
aadha/anupaat/log/power/root maths; saral/sankshep/key-
points/example-de-kar transform chips, generic headings;
Continue Reason/Benefits/Old/Myth/Day/Phase labels;
GoogleDocs/MicrosoftWord/LIC/UMANG Thinking labels. Mic
beside Send and transparent output verified.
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


def test_dictation_short_spellings_ek_sau():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Short STT spellings stayed words beside gyaarah/
    # baraah/chaalees/paitaalees; "tera kaam" stays content.
    assert text("gyaara minute") == "11 minute"
    assert text("bara minute") == "12 minute"
    assert text("tera minute") == "13 minute"
    assert text("chauda minute") == "14 minute"
    assert text("pandra minute") == "15 minute"
    assert text("sola minute") == "16 minute"
    assert text("satra minute") == "17 minute"
    assert text("athaara minute") == "18 minute"
    assert text("unees minute") == "19 minute"
    assert text("teees minute") == "23 minute"
    assert text("pachees minute") == "25 minute"
    assert text("athaees minute") == "28 minute"
    assert text("iktees minute") == "31 minute"
    assert text("paitaalees minute") == "45 minute"
    assert text("saitaalees minute") == "47 minute"
    assert text("athaavan minute") == "58 minute"
    assert text("naasi minute") == "89 minute"
    assert text("tera kaam") == "Tera kaam"
    # "ek sau minute" landed "ek 100 minute" beside do sau.
    assert text("ek sau minute") == "100 minute"
    assert "naasi:89" in CTRL  # browser mirror


def test_dictation_units_compounds_sections_maths():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Fathom/micron/mega-micro/terahertz/gauss/darjan/rpm
    # units and per-compounds stayed words or split beside
    # chain/micrometre/kilolitre/ppi and metre-per-second.
    assert text("teen fathom") == "3 fathom"
    assert text("paanch cubit") == "5 cubit"
    assert text("teen span") == "3 span"
    assert text("paanch micron") == "5 µm"
    assert text("teen megalitre") == "3 ML"
    assert text("paanch microlitre") == "5 µL"
    assert text("teen megajoule") == "3 MJ"
    assert text("paanch kilovolt") == "5 kV"
    assert text("teen millivolt") == "3 mV"
    assert text("paanch microampere") == "5 µA"
    assert text("teen kiloohm") == "3 kΩ"
    assert text("paanch megaohm") == "5 MΩ"
    assert text("teen terahertz") == "3 THz"
    assert text("paanch millibar") == "5 mbar"
    assert text("teen hectopascal") == "3 hPa"
    assert text("paanch gauss") == "5 G"
    assert text("teen darjan") == "3 dozen"
    assert text("paanch dozen") == "5 dozen"
    assert text("teen gross") == "3 gross"
    assert text("paanch rpm") == "5 rpm"
    assert text("teen kbps") == "3 kbps"
    assert text("paanch mbps") == "5 Mbps"
    assert text("teen newton per square metre") == "3 N/m²"
    assert text("paanch joule per second") == "5 J/s"
    assert text("teen metre per minute") == "3 m/min"
    assert text("paanch kilometre per minute") == "5 km/min"
    assert text("teen feet per minute") == "3 ft/min"
    assert text("paanch inch per second") == "5 in/s"
    assert text("teen degree per second") == "3 °/s"
    assert text("paanch radian per second") == "5 rad/s"
    assert text("teen litre per minute") == "3 L/min"
    assert text("paanch gallon per minute") == "5 gal/min"
    assert text("teen cubic metre per second") == "3 m³/s"
    assert text("paanch square mile") == "5 mi²"
    assert text("teen square yard") == "3 yd²"
    assert text("paanch cubic inch") == "5 in³"
    assert text("five fathom") == "5 fathom"
    assert text("five square mile") == "5 mi²"
    assert text("five rpm") == "5 rpm"
    # Row/column/window/chapter-number, flat/bed/cabin/
    # shelf/locker and verse/shloka/adhyaya sections stayed
    # words beside "row five"/"counter number five".
    assert text("row number five") == "Row number 5"
    assert text("column number five") == "Column number 5"
    assert text("flat five") == "Flat 5"
    assert text("plot five") == "Plot 5"
    assert text("bed five") == "Bed 5"
    assert text("cabin five") == "Cabin 5"
    assert text("desk five") == "Desk 5"
    assert text("shelf five") == "Shelf 5"
    assert text("locker five") == "Locker 5"
    assert text("window number five") == "Window number 5"
    assert text("chapter number five") == "Chapter number 5"
    assert text("verse five") == "Verse 5"
    assert text("shloka five") == "Shloka 5"
    assert text("mantra five") == "Mantra 5"
    assert text("adhyaya five") == "Adhyaya 5"
    assert text("track five") == "Track 5"
    assert text("bay five") == "Bay 5"
    # "paanch ka square root" landed "5² root"; varg/dugna/
    # aadha/anupaat/log/power stayed words beside ka-varg.
    assert text("paanch varg") == "5²"
    assert text("paanch ghan") == "5³"
    assert text("paanch ka dugna") == "2×5"
    assert text("paanch ka tiguna") == "3×5"
    assert text("paanch ka aadha") == "5/2"
    assert text("paanch ka tihai") == "5/3"
    assert text("teen anupaat paanch") == "3:5"
    assert text("log paanch") == "Log 5"
    assert text("ln paanch") == "Ln 5"
    assert text("paanch ki power teen") == "5^3"
    assert text("e ki power paanch") == "e^5"
    assert text("square root paanch") == "√5"
    assert text("cube root paanch") == "∛5"
    assert text("paanch ka square root") == "√5"
    assert text("paanch ka cube root") == "∛5"
    assert text("paanch bata do") == "Paanch bata do"
    assert "fathoms?=fathom" in CTRL  # browser mirror
    assert "row number|column number" in CTRL


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Saral shabdon mein batao",
                 "Sankshep mein batao", "Mukhya bindu batao",
                 "Key points do", "Example de kar batao",
                 "Udaharan de kar batao", "Samaanta batao",
                 "Paper ke liye batao", "Test ke liye batao",
                 "Notes bana do", "Formulae batao",
                 "Paribhasha batao", "Definition batao",
                 "Aur detail batao", "Phir kya hua",
                 "Kyun hota hai", "Galti sudharo",
                 "सरल शब्दों में बताओ", "हिंदी में बताओ",
                 "एक लाइन में बताओ", "उदाहरण देकर बताओ",
                 "फायदे बताओ", "नोट्स बना दो"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Problems", "# Methods", "# Future",
                    "# Challenges", "# Trends",
                    "# Statistics", "# Myths", "# Basics",
                    "# Fundamentals", "# Concepts",
                    "# Theories", "# Guidelines",
                    "# Warnings", "# Precautions",
                    "# Ingredients", "# Instructions",
                    "# Directions", "# Preparation",
                    "# Timeline", "# Schedule", "# Pricing",
                    "# Reviews"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_labelled_sections():
    from backend.continuation import join_continuation

    # Reason/Benefits/Old/Known/Start/Myth/Right/Day/Theory/
    # Hindi/Singular and समस्या/सही/दिन label pairs glued
    # while Cause/Effect took their own line; Phase/Round/
    # Verse numbered sections likewise.
    assert join_continuation("Reason: this",
                             "Result: that") == \
        "Reason: this\nResult: that"
    assert join_continuation("Benefits: this",
                             "Drawbacks: that") == \
        "Benefits: this\nDrawbacks: that"
    assert join_continuation("Old: this", "New: that") == \
        "Old: this\nNew: that"
    assert join_continuation("Known: this",
                             "Unknown: that") == \
        "Known: this\nUnknown: that"
    assert join_continuation("Start: this", "End: that") == \
        "Start: this\nEnd: that"
    assert join_continuation("Myth: this", "Fact: that") == \
        "Myth: this\nFact: that"
    assert join_continuation("Right: this",
                             "Wrong: that") == \
        "Right: this\nWrong: that"
    assert join_continuation("Day: this", "Night: that") == \
        "Day: this\nNight: that"
    assert join_continuation("Theory: this",
                             "Practice: that") == \
        "Theory: this\nPractice: that"
    assert join_continuation("Hindi: this",
                             "English: that") == \
        "Hindi: this\nEnglish: that"
    assert join_continuation("Singular: this",
                             "Plural: that") == \
        "Singular: this\nPlural: that"
    assert join_continuation("Phase 1: this",
                             "Phase 2: that") == \
        "Phase 1: this\nPhase 2: that"
    assert join_continuation("Round 1: this",
                             "Round 2: that") == \
        "Round 1: this\nRound 2: that"
    assert join_continuation("Verse 1: this",
                             "Verse 2: that") == \
        "Verse 1: this\nVerse 2: that"
    assert join_continuation("समस्या: यह", "समाधान: वह") == \
        "समस्या: यह\nसमाधान: वह"
    assert join_continuation("सही: यह", "गलत: वह") == \
        "सही: यह\nगलत: वह"
    assert join_continuation("दिन: यह", "रात: वह") == \
        "दिन: यह\nरात: वह"
    # Split words still glue exactly.
    assert join_continuation("```python\npri",
                             "nt(1)\n```") == \
        "```python\nprint(1)\n```"
    assert "P51B21-A" in JOIN_JS  # JS mirror, display = saved


def test_thinking_brand_acronym_labels_owner_law():
    # Brand/acronym tools read split or lowercase ("Open
    # google docs", "Check lic portal", "Open mca21").
    assert "lic|esic|umang|abha|ntes" in VIEW
    assert "google docs|google sheets|google slides" in VIEW
    assert "'microsoft power point': 'Microsoft PowerPoint'" in VIEW
    assert "'pm kisan': 'PM-KISAN'" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
