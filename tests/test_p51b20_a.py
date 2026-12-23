"""P51B20-A chat depth: dictation double-a number spellings,
STT month spellings + मई, astro/nautical/data/pressure/
kitchen/Indian units, per-compounds, counter/token/column/
theorem sections, ghanmool/feesadi/baten/savaa; step-by-step/
siddh/hal/board-exam transform chips, generic headings;
Continue Advantage/Definition/Given/Theorem/Do/Week labels;
acronym/brand Thinking labels. Mic beside Send and
transparent output verified.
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
    # Double-a/short STT spellings stayed words beside
    # gyarah/ikkis/chaalis/pachaas.
    assert text("gyaarah minute") == "11 minute"
    assert text("baraah minute") == "12 minute"
    assert text("unnis minute") == "19 minute"
    assert text("ikatis minute") == "31 minute"
    assert text("chautees minute") == "34 minute"
    assert text("chaalees minute") == "40 minute"
    assert text("paintalees minute") == "45 minute"
    assert text("sattaavan minute") == "57 minute"
    assert text("chausath minute") == "64 minute"
    assert text("sadsath minute") == "67 minute"
    assert text("athattar minute") == "78 minute"
    assert text("nauvaasi minute") == "89 minute"
    # STT month spellings + मई stayed Hinglish beside
    # janvari/मार्च; a bare name stays.
    assert text("janwary mein") == "January mein"
    assert text("februry mein") == "February mein"
    assert text("maarch mein") == "March mein"
    assert text("septembar mein") == "September mein"
    assert text("octobar mein") == "October mein"
    assert text("decembar mein") == "December mein"
    assert text("मई में") == "May में"
    assert text("Jun is my friend") == "Jun is my friend"
    assert "nauvaasi:89" in CTRL  # browser mirror
    assert "janwary:'January'" in CTRL


def test_dictation_units_compounds_sections_maths():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Astro/nautical/data/pressure/kitchen/Indian units and
    # per-compounds stayed words or split beside angstrom/
    # kilobyte/pascal/gallon/kos and km/h.
    assert text("teen parsec") == "3 pc"
    assert text("paanch light year") == "5 ly"
    assert text("teen astronomical unit") == "3 au"
    assert text("paanch nautical mile") == "5 nmi"
    assert text("teen knot") == "3 kn"
    assert text("paanch mach") == "5 Mach"
    assert text("teen neper") == "3 Np"
    assert text("paanch byte") == "5 byte"
    assert text("teen bit") == "3 bit"
    assert text("paanch dpi") == "5 DPI"
    assert text("teen kilocalorie") == "3 kcal"
    assert text("paanch electron volt") == "5 eV"
    assert text("paanch atmosphere") == "5 atm"
    assert text("teen torr") == "3 Torr"
    assert text("paanch mmhg") == "5 mmHg"
    assert text("teen fluid ounce") == "3 fl oz"
    assert text("paanch tablespoon") == "5 tbsp"
    assert text("teen teaspoon") == "3 tsp"
    assert text("paanch cup") == "5 cup"
    assert text("paanch seer") == "5 seer"
    assert text("teen maund") == "3 maund"
    assert text("paanch ohm metre") == "5 Ω·m"
    assert text("teen volt per metre") == "3 V/m"
    assert text("paanch watt per square metre") == "5 W/m²"
    assert text("paanch newton metre") == "5 N·m"
    assert text("paanch kilogram per cubic metre") == "5 kg/m³"
    assert text("teen metre per second") == "3 m/s"
    assert text("teen mile per hour") == "3 mph"
    assert text("teen revolution per minute") == "3 rpm"
    assert text("five parsec") == "5 pc"
    assert text("five ohm metre") == "5 Ω·m"
    # Counter/token/pnr-number and column/room/option/
    # theorem/definition sections stayed words beside
    # "gate number five"/"row five".
    assert text("column five") == "Column 5"
    assert text("aisle five") == "Aisle 5"
    assert text("counter number five") == "Counter number 5"
    assert text("token number five") == "Token number 5"
    assert text("ticket number five") == "Ticket number 5"
    assert text("pnr number five") == "Pnr number 5"
    assert text("room five") == "Room 5"
    assert text("building five") == "Building 5"
    assert text("option five") == "Option 5"
    assert text("edition five") == "Edition 5"
    assert text("chart five") == "Chart 5"
    assert text("theorem five") == "Theorem 5"
    assert text("definition five") == "Definition 5"
    assert text("subsection five") == "Subsection 5"
    assert text("section number five") == "Section number 5"
    # Ghanmool/feesadi/baten/savaa stayed words beside
    # vargmool/pratishat/bata/sava; "bata do" stays a verb.
    assert text("paanch ka ghanmool") == "∛5"
    assert text("paanch feesadi") == "5%"
    assert text("teen baten paanch") == "3/5"
    assert text("savaa paanch baje") == "5:15 baje"
    assert text("paanch bata do") == "Paanch bata do"
    assert "parsecs?=pc" in CTRL  # browser mirror
    assert "counter number|token number" in CTRL


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Step-by-step batao", "Siddh karo",
                 "Hal karo", "Solve karo",
                 "Abhyaas prashn do", "Revision karao",
                 "Galti kahan hai batao",
                 "Board exam ke liye batao",
                 "Project ke liye batao",
                 "Presentation ke liye batao",
                 "चित्र बना कर बताओ", "तालिका बना कर बताओ"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Mechanism", "# FAQs", "# Terminology",
                    "# Forms", "# Elements", "# Factors",
                    "# Evaluation"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_labelled_sections():
    from backend.continuation import join_continuation

    # Advantage/Definition/Formula/Given/Theorem/Claim/Do/
    # True/Morning and फायदा/कारण/उदाहरण label pairs glued
    # while Pros/Cons took their own line; Week/Option
    # numbered sections likewise.
    assert join_continuation("Advantage: this",
                             "Disadvantage: that") == \
        "Advantage: this\nDisadvantage: that"
    assert join_continuation("Definition: this",
                             "Example: that") == \
        "Definition: this\nExample: that"
    assert join_continuation("Formula: this",
                             "Solution: that") == \
        "Formula: this\nSolution: that"
    assert join_continuation("Given: this", "Find: that") == \
        "Given: this\nFind: that"
    assert join_continuation("Theorem: this",
                             "Proof: that") == \
        "Theorem: this\nProof: that"
    assert join_continuation("Claim: this",
                             "Evidence: that") == \
        "Claim: this\nEvidence: that"
    assert join_continuation("Hypothesis: this",
                             "Observation: that") == \
        "Hypothesis: this\nObservation: that"
    assert join_continuation("Do: this", "Don't: that") == \
        "Do: this\nDon't: that"
    assert join_continuation("True: this", "False: that") == \
        "True: this\nFalse: that"
    assert join_continuation("Morning: this",
                             "Evening: that") == \
        "Morning: this\nEvening: that"
    assert join_continuation("Week 1: this", "Week 2: that") == \
        "Week 1: this\nWeek 2: that"
    assert join_continuation("Option A: this",
                             "Option B: that") == \
        "Option A: this\nOption B: that"
    assert join_continuation("फायदा: यह", "नुकसान: वह") == \
        "फायदा: यह\nनुकसान: वह"
    assert join_continuation("कारण: यह", "परिणाम: वह") == \
        "कारण: यह\nपरिणाम: वह"
    assert join_continuation("उदाहरण: यह", "व्याख्या: वह") == \
        "उदाहरण: यह\nव्याख्या: वह"
    # Split words still glue exactly.
    assert join_continuation("```python\npri",
                             "nt(1)\n```") == \
        "```python\nprint(1)\n```"
    assert "P51B20-A" in JOIN_JS  # JS mirror, display = saved


def test_thinking_brand_acronym_labels_owner_law():
    # Brand/acronym tools read split or lowercase ("Open
    # Google drive", "Check uidai status", "Check fas tag
    # balance").
    assert "uidai|npci|rbi|sebi|nse|bse" in VIEW
    assert "google drive|google maps|microsoft teams" in VIEW
    assert "'fas tag': 'FASTag'" in VIEW
    assert "digilocker: 'DigiLocker'" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
