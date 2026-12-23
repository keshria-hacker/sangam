"""P51B22-A chat depth: dictation giyarah/baara/bais/
ikattis spellings, deci/hecto/mega/giga and pair/jodi/
score/quart units, per-hour/per-second/per-litre
compounds, gate/door/lab/line/scene/stanza sections,
vargmool-first/trig/ghaat/power-minus/guna/factorial
maths; aasan-shabdon/tulna/kaaran/board/practice
transform chips, generic headings; Continue Good/
Online/Strength/Profit/Teacher/Stanza labels;
GooglePhotos/MicrosoftEdge/NCERT/ISRO Thinking labels.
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


def test_dictation_spellings():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # giyarah/baara/teraa/chaudaa/bais/ikattis spellings
    # stayed words beside gyaarah/baraah/paintis;
    # "tera kaam" stays content.
    assert text("giyarah minute") == "11 minute"
    assert text("giyara minute") == "11 minute"
    assert text("baara minute") == "12 minute"
    assert text("teraa minute") == "13 minute"
    assert text("chaudaa minute") == "14 minute"
    assert text("pandraa minute") == "15 minute"
    assert text("solaa minute") == "16 minute"
    assert text("satraa minute") == "17 minute"
    assert text("bais minute") == "22 minute"
    assert text("ikattis minute") == "31 minute"
    assert text("battis minute") == "32 minute"
    assert text("taintis minute") == "33 minute"
    assert text("chauntis minute") == "34 minute"
    assert text("tera kaam") == "Tera kaam"
    assert "giyarah:11" in CTRL  # browser mirror
    # ~1,600 f-string patterns recompiled per utterance past
    # re's 512-entry cache; compiled patterns are cached now.
    from backend.voice import dictation_cleanup as dc

    dc.clean_dictation("paanch minute")
    assert dc._compiled.cache_info().hits > 0


def test_dictation_units_compounds_sections_maths():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Deci/hecto/deca/mega/giga, hecto/deca-litre, centi..
    # giga-gram, kilo/milli-newton, gigapascal/bar, milli..
    # tera-joule/watt, milli-hertz, giga/micro-volt, nano/
    # pico/kilo-ampere, milli/micro/giga-ohm, milli/pico/
    # nano-farad, milli/micro-henry/tesla, kilo-lumen/lux,
    # milli/micro/nano-mole, milli/micro-kelvin and pair/
    # jodi/score/ream/quart/bushel/barrel/grain units and
    # per-hour/per-second/per-litre compounds stayed words
    # or split beside millimetre/kilojoule/metre-per-second.
    assert text("teen decimetre") == "3 dm"
    assert text("paanch hectometre") == "5 hm"
    assert text("teen decametre") == "3 dam"
    assert text("paanch megametre") == "5 Mm"
    assert text("teen gigametre") == "3 Gm"
    assert text("teen hectolitre") == "3 hL"
    assert text("paanch decalitre") == "5 daL"
    assert text("teen centigram") == "3 cg"
    assert text("paanch decigram") == "5 dg"
    assert text("teen hectogram") == "3 hg"
    assert text("paanch decagram") == "5 dag"
    assert text("teen megagram") == "3 Mg"
    assert text("paanch gigagram") == "5 Gg"
    assert text("teen kilonewton") == "3 kN"
    assert text("paanch millinewton") == "5 mN"
    assert text("paanch gigapascal") == "5 GPa"
    assert text("teen bar") == "3 bar"
    assert text("paanch millijoule") == "5 mJ"
    assert text("teen gigajoule") == "3 GJ"
    assert text("paanch terajoule") == "5 TJ"
    assert text("paanch milliwatt") == "5 mW"
    assert text("paanch terawatt") == "5 TW"
    assert text("paanch millihertz") == "5 mHz"
    assert text("paanch gigavolt") == "5 GV"
    assert text("teen microvolt") == "3 µV"
    assert text("paanch nanoampere") == "5 nA"
    assert text("teen picoampere") == "3 pA"
    assert text("paanch kiloampere") == "5 kA"
    assert text("teen milliohm") == "3 mΩ"
    assert text("paanch microohm") == "5 µΩ"
    assert text("teen gigaohm") == "3 GΩ"
    assert text("paanch millifarad") == "5 mF"
    assert text("teen picofarad") == "3 pF"
    assert text("paanch nanofarad") == "5 nF"
    assert text("teen millihenry") == "3 mH"
    assert text("paanch microhenry") == "5 µH"
    assert text("teen millitesla") == "3 mT"
    assert text("paanch microtesla") == "5 µT"
    assert text("paanch kilolumen") == "5 klm"
    assert text("paanch kilolux") == "5 klx"
    assert text("teen millimole") == "3 mmol"
    assert text("paanch micromole") == "5 µmol"
    assert text("teen nanomole") == "3 nmol"
    assert text("paanch millikelvin") == "5 mK"
    assert text("teen microkelvin") == "3 µK"
    assert text("teen pair") == "3 pair"
    assert text("paanch jodi") == "5 jodi"
    assert text("teen score") == "3 score"
    assert text("teen ream") == "3 ream"
    assert text("teen quart") == "3 quart"
    assert text("paanch bushel") == "5 bushel"
    assert text("paanch barrel") == "5 barrel"
    assert text("teen grain") == "3 grain"
    assert text("teen metre per hour") == "3 m/h"
    assert text("paanch kilometre per second") == "5 km/s"
    assert text("teen centimetre per second") == "3 cm/s"
    assert text("paanch millimetre per second") == "5 mm/s"
    assert text("teen mile per minute") == "3 mi/min"
    assert text("paanch yard per second") == "5 yd/s"
    assert text("paanch degree per minute") == "5 °/min"
    assert text("teen radian per minute") == "3 rad/min"
    assert text("paanch revolution per second") == "5 rps"
    assert text("teen litre per second") == "3 L/s"
    assert text("paanch millilitre per minute") == "5 ml/min"
    assert text("teen cubic metre per minute") == "3 m³/min"
    assert text("teen square millimetre") == "3 mm²"
    assert text("paanch square inch") == "5 in²"
    assert text("teen cubic millimetre") == "3 mm³"
    assert text("paanch cubic yard") == "5 yd³"
    assert text("teen cubic mile") == "3 mi³"
    assert text("paanch newton per metre") == "5 N/m"
    assert text("teen joule per metre") == "3 J/m"
    assert text("paanch watt per metre") == "5 W/m"
    assert text("paanch ohm per metre") == "5 Ω/m"
    assert text("teen kilogram per metre") == "3 kg/m"
    assert text("paanch gram per litre") == "5 g/L"
    assert text("teen milligram per litre") == "3 mg/L"
    assert text("paanch mole per litre") == "5 mol/L"
    assert text("teen candela per metre") == "3 cd/m"
    assert text("paanch lumen per watt") == "5 lm/W"
    assert text("teen decibel per metre") == "3 dB/m"
    assert text("five decimetre") == "5 dm"
    assert text("five metre per hour") == "5 m/h"
    assert text("five gram per litre") == "5 g/L"
    assert text("five square inch") == "5 in²"
    # Gate/door/lift/hall/lab/office/shop/line/scene/
    # round/match/game/set/tip/case/method/stanza/couplet/
    # hymn/psalm/gatha and floor/cubicle/desk/shelf/rack/
    # drawer/locker/cabin/bench/shloka/mantra/track/bay/
    # aisle/sutra/doha/adhyaya-number sections stayed
    # words beside "gate number five"/"row five".
    assert text("gate five") == "Gate 5"
    assert text("door five") == "Door 5"
    assert text("lift five") == "Lift 5"
    assert text("floor number five") == "Floor number 5"
    assert text("hall five") == "Hall 5"
    assert text("lab five") == "Lab 5"
    assert text("classroom five") == "Classroom 5"
    assert text("office five") == "Office 5"
    assert text("shop five") == "Shop 5"
    assert text("stall five") == "Stall 5"
    assert text("kiosk five") == "Kiosk 5"
    assert text("booth five") == "Booth 5"
    assert text("cubicle number five") == "Cubicle number 5"
    assert text("desk number five") == "Desk number 5"
    assert text("shelf number five") == "Shelf number 5"
    assert text("rack number five") == "Rack number 5"
    assert text("drawer number five") == "Drawer number 5"
    assert text("locker number five") == "Locker number 5"
    assert text("cabin number five") == "Cabin number 5"
    assert text("bench number five") == "Bench number 5"
    assert text("shloka number five") == "Shloka number 5"
    assert text("mantra number five") == "Mantra number 5"
    assert text("track number five") == "Track number 5"
    assert text("bay number five") == "Bay number 5"
    assert text("aisle number five") == "Aisle number 5"
    assert text("line five") == "Line 5"
    assert text("scene five") == "Scene 5"
    assert text("round five") == "Round 5"
    assert text("match five") == "Match 5"
    assert text("game five") == "Game 5"
    assert text("set five") == "Set 5"
    assert text("tip five") == "Tip 5"
    assert text("case five") == "Case 5"
    assert text("method five") == "Method 5"
    assert text("stanza five") == "Stanza 5"
    assert text("couplet five") == "Couplet 5"
    assert text("hymn five") == "Hymn 5"
    assert text("psalm five") == "Psalm 5"
    assert text("sutra number five") == "Sutra number 5"
    assert text("doha number five") == "Doha number 5"
    assert text("adhyaya number five") == "Adhyaya number 5"
    assert text("gatha five") == "Gatha 5"
    # Vargmool-first, antilog/sin/cos/tan + Hindi number,
    # ki ghaat, power minus, panchguna..dasguna and
    # ka-factorial stayed words beside ka-vargmool/log/
    # ki-power/dugna/paanch-factorial.
    assert text("vargmool paanch") == "√5"
    assert text("ghanmool paanch") == "∛5"
    assert text("antilog paanch") == "Antilog 5"
    assert text("sin paanch") == "Sin 5"
    assert text("cos paanch") == "Cos 5"
    assert text("tan paanch") == "Tan 5"
    assert text("paanch ki ghaat teen") == "5^3"
    assert text("e ki ghaat paanch") == "e^5"
    assert text("paanch ki power minus teen") == "5^-3"
    assert text("paanch ki ghaat minus teen") == "5^-3"
    assert text("paanch ka panchguna") == "5×5"
    assert text("paanch ka chhahguna") == "6×5"
    assert text("paanch ka saatguna") == "7×5"
    assert text("paanch ka aathguna") == "8×5"
    assert text("paanch ka nauguna") == "9×5"
    assert text("paanch ka dasguna") == "10×5"
    assert text("paanch ka factorial") == "5!"
    assert text("factorial paanch") == "5!"
    assert text("paanch bata do") == "Paanch bata do"
    assert "decimet(?:er|re)s?=dm" in CTRL  # browser mirror
    assert "floor number|cubicle number" in CTRL


def test_transform_chips_and_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Aasan shabdon mein batao",
                 "Chhota karke batao", "Tulna batao",
                 "Kaaran batao", "Prabhaav batao",
                 "Application batao", "Board ke liye batao",
                 "Practice karao", "Sawaal do",
                 "Questions do", "Table bana do",
                 "Chart bana do", "Flowchart bana do",
                 "आसान शब्दों में बताओ", "तुलना बताओ",
                 "कारण बताओ", "महत्व बताओ", "उपयोग बताओ",
                 "परीक्षा के लिए बताओ", "अभ्यास कराओ",
                 "सवाल दो", "याद कैसे करूं", "ट्रिक बताओ",
                 "तालिका बना दो", "चरण दर चरण बताओ"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
    for chip in ("Write a poem about cats", "Tell me a joke",
                 "Debug this code"):
        assert clean_followups([chip], "gravity samjhao",
                               answer) == [], chip
    for heading in ("# Sources", "# Resources", "# Care",
                    "# Maintenance", "# Troubleshooting",
                    "# Ideas", "# Options", "# Alternatives"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading
    assert heuristic_followups(
        "explain", "# Gravity\n" + "word " * 80) == [
        "Tell me more about Gravity"]


def test_continue_labelled_sections():
    from backend.continuation import join_continuation

    # Good/Bad, Hot/Cold, Fast/Slow, Public/Private,
    # Online/Offline, Strength/Weakness, Demand/Supply,
    # Profit/Loss, Teacher/Student and अच्छा/बुरा label
    # pairs glued while Day/Night took their own line;
    # Stanza/Couplet/Hymn/Psalm/Module/Lecture/Session
    # numbered sections likewise.
    for tail, head in (
            ("Good: this", "Bad: that"),
            ("Hot: this", "Cold: that"),
            ("Fast: this", "Slow: that"),
            ("High: this", "Low: that"),
            ("Big: this", "Small: that"),
            ("Easy: this", "Hard: that"),
            ("Simple: this", "Complex: that"),
            ("Safe: this", "Unsafe: that"),
            ("Legal: this", "Illegal: that"),
            ("Public: this", "Private: that"),
            ("Local: this", "Global: that"),
            ("Online: this", "Offline: that"),
            ("Digital: this", "Analog: that"),
            ("Manual: this", "Automatic: that"),
            ("Free: this", "Paid: that"),
            ("Open: this", "Closed: that"),
            ("Full: this", "Empty: that"),
            ("First: this", "Last: that"),
            ("Top: this", "Bottom: that"),
            ("Left: this", "Right: that"),
            ("North: this", "South: that"),
            ("East: this", "West: that"),
            ("Urban: this", "Rural: that"),
            ("Modern: this", "Traditional: that"),
            ("Natural: this", "Artificial: that"),
            ("Positive: this", "Negative: that"),
            ("Strength: this", "Weakness: that"),
            ("Strengths: this", "Weaknesses: that"),
            ("Opportunity: this", "Threat: that"),
            ("Opportunities: this", "Threats: that"),
            ("Demand: this", "Supply: that"),
            ("Income: this", "Expense: that"),
            ("Revenue: this", "Cost: that"),
            ("Profit: this", "Loss: that"),
            ("Assets: this", "Liabilities: that"),
            ("Debit: this", "Credit: that"),
            ("Import: this", "Export: that"),
            ("Buyer: this", "Seller: that"),
            ("Teacher: this", "Student: that"),
            ("Doctor: this", "Patient: that"),
            ("Father: this", "Mother: that"),
            ("Brother: this", "Sister: that"),
            ("Husband: this", "Wife: that"),
            ("King: this", "Queen: that"),
            ("अच्छा: यह", "बुरा: वह"),
            ("गर्म: यह", "ठंडा: वह"),
            ("तेज़: यह", "धीमा: वह"),
            ("Stanza 1: this", "Stanza 2: that"),
            ("Couplet 1: this", "Couplet 2: that"),
            ("Hymn 1: this", "Hymn 2: that"),
            ("Psalm 1: this", "Psalm 2: that"),
            ("Module 1: this", "Module 2: that"),
            ("Lecture 1: this", "Lecture 2: that"),
            ("Session 1: this", "Session 2: that")):
        assert join_continuation(tail, head) == \
            tail + "\n" + head, (tail, head)
    # Split words still glue exactly.
    assert join_continuation("```python\npri",
                             "nt(1)\n```") == \
        "```python\nprint(1)\n```"
    assert "P51B22-A" in JOIN_JS  # JS mirror, display = saved


def test_thinking_brand_acronym_labels_owner_law():
    # Brand/acronym tools read split or lowercase ("Open
    # google photos", "Check ncert", "Open microsoft
    # one note").
    assert "ncert|cbse|icse|ugc|aicte|iit|iim|aiims" in VIEW
    assert "google photos|google meet|google classroom" in VIEW
    assert "'microsoft one note': 'Microsoft OneNote'" in VIEW
    assert "'disney hotstar': 'Disney+ Hotstar'" in VIEW
    assert "toolActivityLabel(tool.name)" in CHAT
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
