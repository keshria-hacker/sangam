"""P51B108-B: fresh chat/voice sweep twins.

Probe (152 phrases, Hinglish + English, typed and
dictated-then-chat) found fresh money/study/date/unit/
text/voice forms falling through while twins answered,
plus hijacks: "note ginno 200 ke 7 note kul kitna" saved
a note, "reminder kitne baje hai mera" created a due-less
reminder titled with the question, "title case me likho
mera naam sangam hai" title-cased the filler, "uppercase
sangam likho" uppercased the trailing verb, and "akshar
ginno sangam shabd ke" / "ulta likho namaste shabd ko"
counted/reversed the filler. Ambiguous forms stay
unanswered: live price/weather, vessel size, month
day-count unstated, advice/prose, timer-remaining and
alarm-cancel with no live state in the instant path.
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.instant_commands import (  # noqa: E402
    parse_instant_command as p,
)
from backend.instant_commands import (
    run_instant_command,
)
from backend.voice.dictation_cleanup import clean_dictation  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]


def _run(text):
    return asyncio.run(run_instant_command(
        None, user_id="probe", text=text))["message"]


def test_money_twins_and_note_ginno_hijack():
    # Root: note-ginno is a note-count ask, not a saved note.
    assert p("note ginno 200 ke 7 note kul kitna") == {
        "command": "calculate", "expression": "(200)*(7)"}
    assert "= 1400" in _run("note ginno 200 ke 7 note kul kitna")
    assert p("note karo doodh aur bread lana hai")["command"] == "note"
    assert p("hostel fees 8500 mahina 10 mahine kul kitna")[
        "expression"] == "(8500)*(10)"
    assert p("canteen kharcha roz 120 6 din kul kitna")[
        "expression"] == "(120)*(6)"
    assert p("bike petrol 2 litre 105 litre kul paisa")[
        "expression"] == "(105)*(2)"
    assert p("doodh 60 litre roz 1 litre 30 din kul kitna")[
        "expression"] == "(60)*(1)*(30)"
    assert "= 1800" in _run(
        "doodh 60 litre roz 1 litre 30 din kul kitna")
    assert p("sabzi 250 hafte me 4 hafte kul kitna")[
        "expression"] == "(250)*(4)"
    assert p("ghar kharcha 20000 mahina saal ka budget kitna")[
        "expression"] == "(20000)*12"
    assert p("mobile 15000 12 mahine emi har mahina kitna")[
        "expression"] == "(15000)/(12)"
    assert p("laptop 60000 par 15 percent chhoot ke baad daam")[
        "expression"] == "(60000)-((15/100)*(60000))"
    assert "= 51000" in _run(
        "laptop 60000 par 15 percent chhoot ke baad daam")
    assert p("shoes 2000 par 40 percent off final daam kitna")[
        "expression"] == "(2000)-((40/100)*(2000))"
    assert p("khana bill 900 tip 10 percent kul dena kitna")[
        "expression"] == "(900)+((10/100)*(900))"
    assert p("delivery charge 40 khana 350 kul kitna hua")[
        "expression"] == "(40)+(350)"
    assert p("auto bhada 80 aana jaana dono kul kitna")[
        "expression"] == "(80)*2"
    assert p("rickshaw 30 roz college 20 din kul kitna")[
        "expression"] == "(30)*(20)"
    assert p("sikkon me 500 ke 10 wale kitne sikke honge")[
        "expression"] == "(500)/(10)"
    assert p("1000 me 350 kharch baki paisa kitna")[
        "expression"] == "(1000)-(350)"
    assert p("party kharcha 2400 chaar dost har ek hissa kitna") == {
        "command": "divided_among", "amount": 2400.0, "people": 4}
    assert "600 each" in _run(
        "party kharcha 2400 chaar dost har ek hissa kitna")
    assert p("bijli bill 1800 do bhai barabar hissa kitna") == {
        "command": "divided_among", "amount": 1800.0, "people": 2}
    assert p("kiraya 9000 teen dost hissa kitna kitna") == {
        "command": "divided_among", "amount": 9000.0, "people": 3}
    assert p("teen dost khana 1050 barabar baanto har ek kitna") == {
        "command": "divided_among", "amount": 1050.0, "people": 3}
    assert p("aalu 35 kilo dhai kilo kitne ke honge")[
        "expression"] == "(35)*(2.5)"
    assert p("tamatar 40 kilo aadha kilo kitna paisa")[
        "expression"] == "(40)*(0.5)"
    assert p("ande 6 rupaye ek 30 ande kitna paisa")[
        "expression"] == "(6)*(30)"
    assert p("copy 50 ki 7 copy kul kitna")["expression"] == "(50)*(7)"
    assert p("pen 20 ka 5 pen kitna paisa hua")[
        "expression"] == "(20)*(5)"
    assert p("recharge 239 28 din roz ka kharcha kitna")[
        "expression"] == "(239)/(28)"
    assert p("data pack 299 mahina 6 mahine kul kitna")[
        "expression"] == "(299)*(6)"
    assert p("gym fees 1000 mahina 3 mahine kul kitna")[
        "expression"] == "(1000)*(3)"
    assert p("library fees 500 saal mahina average kitna")[
        "expression"] == "(500)/12"
    assert p("cheeni 45 kilo 2 kilo aur aata 38 kilo 3 kilo kul bill")[
        "expression"] == "((45)*(2))+((38)*(3))"
    for spoken in ("bike petrol 2 litre 105 litre kul paisa",
                   "doodh 60 litre roz 1 litre 30 din kul kitna",
                   "laptop 60000 par 15 percent chhoot ke baad daam",
                   "shoes 2000 par 40 percent off final daam kitna",
                   "khana bill 900 tip 10 percent kul dena kitna",
                   "aalu 35 kilo dhai kilo kitne ke honge",
                   "tamatar 40 kilo aadha kilo kitna paisa",
                   "cheeni 45 kilo 2 kilo aur aata 38 kilo 3 kilo "
                   "kul bill"):
        dictated = clean_dictation(spoken)["text"]
        assert p(dictated) == p(spoken), (spoken, dictated)


def test_study_twins():
    assert p("27 ka ghanmul nikalo") == {
        "command": "cube_root", "value": "27"}
    assert "cube root of 27 is 3" in _run("27 ka ghanmul nikalo")
    assert p("7 ki power 3 kitna hoga")["expression"] == "(7)**(3)"
    assert "= 343" in _run("7 ki power 3 kitna hoga")
    assert p("2 power 8 kitna hota hai")["expression"] == "(2)**(8)"
    for spoken in ("7 ki power 3 kitna hoga",
                   "2 power 8 kitna hota hai"):
        dictated = clean_dictation(spoken)["text"]
        assert p(dictated) == p(spoken), (spoken, dictated)
    assert p("marks 450 me se 360 percentage nikalo") == {
        "command": "marks_percent", "got": 360.0, "total": 450.0}
    assert "80 percent" in _run("marks 450 me se 360 percentage nikalo")
    assert p("percentage nikalo 360 450 me se") == {
        "command": "marks_percent", "got": 360.0, "total": 450.0}
    assert p("sabse bada number 45 78 23 90 konsa") == {
        "command": "extreme", "kind": "largest",
        "values": [45.0, 78.0, 23.0, 90.0]}
    assert "is 90" in _run("sabse bada number 45 78 23 90 konsa")
    assert p("sabse chhota number 45 78 23 konsa hai") == {
        "command": "extreme", "kind": "smallest",
        "values": [45.0, 78.0, 23.0]}
    assert p("48 even hai ya odd batao") == {
        "command": "even_odd", "value": 48}
    assert "48 is even" in _run("48 even hai ya odd batao")
    assert p("bhajya sankhya hai kya 21") == {
        "command": "prime_check", "kind": "composite", "value": 21}
    assert "composite (bhajya)" in _run("bhajya sankhya hai kya 21")
    assert "not a composite" in _run("bhajya sankhya hai kya 29")
    assert p("gunankhand nikalo 36 ke") == {
        "command": "factors", "value": 36}
    assert p("lcm nikalo 12 aur 18 ka") == {
        "command": "gcd_lcm", "kind": "lcm", "a": 12, "b": 18}
    assert "LCM of 12 and 18 is 36" in _run("lcm nikalo 12 aur 18 ka")
    assert p("hcf nikalo 24 aur 36 ka") == {
        "command": "gcd_lcm", "kind": "gcd", "a": 24, "b": 36}
    assert p("bhinn jodo 1/2 aur 1/4")["expression"] == "(1/2)+(1/4)"
    assert p("1/2 plus 1/3 kitna hoga")["expression"] == "(1/2)+(1/3)"
    assert p("3/4 minus 1/4 kitna hoga")["expression"] == "(3/4)-(1/4)"
    for spoken in ("1/2 plus 1/3 kitna hoga",
                   "3/4 minus 1/4 kitna hoga"):
        dictated = clean_dictation(spoken)["text"]
        # Dictation writes the symbol sum; it must still answer.
        assert p(dictated)["command"] == "calculate", (spoken, dictated)
    assert p("dasamlav me badlo 3/5 ko")["expression"] == "(3)/(5)"
    assert p("roman ank me 49 likho") == {
        "command": "roman", "value": 49}
    assert "XLIX" in _run("roman ank me 49 likho")
    assert p("xlix roman kitna hota hai") == {
        "command": "roman_value", "text": "XLIX"}
    assert "is 49" in _run("xlix roman kitna hota hai")
    assert "not a standard Roman numeral" in _run(
        "iiii roman kitna hota hai")
    assert p("sin 30 degree ka maan kitna") == {
        "command": "trig", "kind": "sin", "degrees": 30.0}
    assert "0.5" in _run("sin 30 degree ka maan kitna")
    assert p("cos 60 degree value kitni hai") == {
        "command": "trig", "kind": "cos", "degrees": 60.0}
    assert p("trikon kshetraphal aadhar 10 unchai 6 kitna") == {
        "command": "geometry", "kind": "area_triangle",
        "a": 10.0, "b": 6.0}
    assert "is 30" in _run("trikon kshetraphal aadhar 10 unchai 6 kitna")
    assert p("varg kshetraphal bhuja 9 kitna hoga")["kind"] == \
        "area_square"
    assert p("ayat kshetraphal lambai 12 chaudai 5 kitna") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 12.0, "b": 5.0}
    assert p("vrit paridhi trijya 7 kitni hogi")["kind"] == \
        "circumference"
    assert p("x plus 7 barabar 15 x kitna hoga")[
        "expression"] == "(15)-(7)"
    assert "= 8" in _run("x plus 7 barabar 15 x kitna hoga")
    assert p("2x minus 4 barabar 10 x kitna")[
        "expression"] == "((10)+(4))/(2)"


def test_date_time_unit_twins():
    assert p("aaj konsa din padta hai") == {
        "command": "date", "offset_days": 0}
    assert p("kal konsi tarikh padegi") == {
        "command": "date", "offset_days": 1}
    assert p("parso kya din hoga batao") == {
        "command": "date", "offset_days": 2}
    assert p("date batao kal ki") == {
        "command": "date", "offset_days": 1}
    assert p("din batao aaj ka") == {
        "command": "date", "offset_days": 0}
    assert "7 days" in _run("hafte me kitne din hote hai")
    assert "52 weeks and 1 day" in _run("saal me kitne hafte hote hai")
    assert "12 months" in _run("saal me kitne mahine hote hai")
    assert "3600 seconds" in _run("ek ghante me kitne second hote hai")
    assert "24 hours" in _run("ek din me kitne ghante hote hai")
    assert p("2 ghante 15 minute kul minute kitne")[
        "expression"] == "(2)*60+(15)"
    assert p("90 minute kitne ghante minute honge") == {
        "command": "duration_split", "kind": "minute", "value": 90}
    assert "1 hour and 30 minutes" in _run(
        "90 minute kitne ghante minute honge")
    assert "2 minutes and 30 seconds" in _run(
        "150 second kitne minute second honge")
    assert p("subah 6 se dopahar 2 kitne ghante kaam hua") == {
        "command": "time_diff", "start": 360, "end": 840}
    assert "8 hours" in _run("subah 6 se dopahar 2 kitne ghante kaam hua")
    assert p("meri janm tarikh 2004 umar kitni hogi") == {
        "command": "age_year", "year": 2004}
    assert p("january ke baad konsa mahina aata hai") == {
        "command": "cycle_next", "kind": "month",
        "value": "january", "direction": 1}
    assert "February" in _run("january ke baad konsa mahina aata hai")
    assert p("march se pehle konsa mahina hota hai")["direction"] == -1
    assert p("shukravar ke baad konsa din aata hai") == {
        "command": "cycle_next", "kind": "weekday",
        "value": "Friday", "direction": 1}
    assert "Saturday" in _run("shukravar ke baad konsa din aata hai")
    assert p("somvaar se pehle konsa din aata hai")["direction"] == -1
    assert p("february 2024 me kitne din the") == {
        "command": "month_days", "month": "february", "year": 2024}
    assert "29 days" in _run("february 2024 me kitne din the")
    assert p("2025 leap year hai kya batao") == {
        "command": "leap_year", "year": 2025}
    assert "not a leap year" in _run("2025 leap year hai kya batao")
    assert p("5 feet 6 inch kitne cm hote hai")[
        "expression"] == "((5)*12+(6))*2.54"
    assert p("170 cm kitne feet inch hoga") == {
        "command": "feet_inch", "cm": 170.0}
    assert p("70 kilo kitne pound hote hai")["command"] == "convert"
    assert p("150 pound kitne kilo hoga")["command"] == "convert"
    assert p("10 km kitne mile hote hai")["command"] == "convert"
    assert p("5 mile kitne km hote hai")["command"] == "convert"
    assert p("2 litre kitne ml hote hai")["expression"] == "(2)*1000"
    assert p("500 ml kitne litre hoga")["expression"] == "(500)/1000"
    assert p("3 kilo kitne gram hote hai")["expression"] == "(3)*1000"
    assert p("250 gram kitne kilo hoga")["expression"] == "(250)/1000"
    assert p("speed 60 km per ghanta 3 ghante doori kitni") == {
        "command": "sdt_calc", "kind": "distance", "a": 60.0, "b": 3.0}
    assert "180 km" in _run("speed 60 km per ghanta 3 ghante doori kitni")
    assert p("120 km 2 ghante speed kitni hogi") == {
        "command": "sdt_calc", "kind": "speed", "a": 120.0, "b": 2.0}
    assert p("kamra 12 feet 10 feet kshetraphal kitna") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 12.0, "b": 10.0}
    assert p("plot 30 by 40 feet square feet kitna hoga") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 30.0, "b": 40.0}
    assert p("hectare me 2 acre kitna hoga")["command"] == "convert"
    assert p("2 acre hectare me kitna hoga")["command"] == "convert"
    for spoken in ("2 litre kitne ml hote hai",
                   "70 kilo kitne pound hote hai",
                   "3 kilo kitne gram hote hai"):
        dictated = clean_dictation(spoken)["text"]
        assert p(dictated) == p(spoken), (spoken, dictated)


def test_text_voice_twins_roots_and_blocked():
    # Roots: filler/verb is grammar, not the text itself.
    assert p("title case me likho mera naam sangam hai") == {
        "command": "case_text", "kind": "capitalise",
        "text": "mera naam sangam hai"}
    assert _run("title case me likho mera naam sangam hai") == \
        "Mera Naam Sangam Hai"
    assert p("uppercase sangam likho") == {
        "command": "case_text", "kind": "uppercase", "text": "sangam"}
    assert _run("uppercase sangam likho") == "SANGAM"
    assert p("akshar ginno sangam shabd ke") == {
        "command": "char_count", "text": "sangam"}
    assert "6 characters" in _run("akshar ginno sangam shabd ke")
    assert p("ulta likho namaste shabd ko") == {
        "command": "reverse_text", "text": "namaste"}
    # Root: a reminder question creates nothing.
    assert p("reminder kitne baje hai mera") is None
    assert p("reminder kal shaam 6 baje dawa lena hai")["command"] == \
        "reminder"
    assert p("chhote akshar me badlo SANGAM") == {
        "command": "case_text", "kind": "lowercase", "text": "sangam"}
    assert p("sikka uchhalo heads ya tails") == {"command": "coin_flip"}
    assert p("coin toss karo ek baar") == {"command": "coin_flip"}
    assert p("pasa phenko ek baar sangam") == {"command": "dice_roll"}
    assert p("random number do 1 se 100 tak") == {
        "command": "random_number", "lo": 1, "hi": 100}
    assert p("koi number chuno 10 se 20 ke beech") == {
        "command": "random_number", "lo": 10, "hi": 20}
    assert p("namaste sangam kaise ho tum")["kind"] == "status"
    assert p("shubh prabhat sangam")["kind"] == "hello"
    assert p("good evening sangam")["kind"] == "hello"
    assert p("dhanyavaad tumhara sangam")["kind"] == "thanks"
    assert p("alvida sangam phir milenge")["kind"] == "bye"
    assert p("timer lagao 10 minute ka chai ke liye") == {
        "command": "reminder", "title": "chai",
        "due": {"kind": "in_seconds", "seconds": 600},
        "timer_seconds": 600}
    assert p("10 minute ka timer lagao chai ke liye")[
        "timer_seconds"] == 600
    assert p("alarm kal subah 7 baje lagao uthna hai") == {
        "command": "reminder", "title": "uthna",
        "due": {"kind": "day_at", "day": "tomorrow",
                "hour": 7, "minute": 0}}
    assert p("awaz badhao thodi si sangam") == {
        "command": "os_unavailable"}
    assert p("volume badha do sangam") == {"command": "os_unavailable"}
    assert p("dark mode lagao abhi sangam") == {
        "command": "theme", "value": "dark"}
    assert p("light mode kar do sangam") == {
        "command": "theme", "value": "light"}
    assert p("bolna band karo sangam") == {"command": "stop"}
    assert p("chup ho jao sangam") == {"command": "stop"}
    assert p("mic on hai kya sangam") == {
        "command": "listening_status"}
    assert p("jawab bol kar sunao sangam") == {
        "command": "spoken_replies", "value": True}
    assert p("bol kar jawab do sangam") == {
        "command": "spoken_replies", "value": True}
    # Blocked exact / prose guards stay unanswered.
    assert p("timer kitna bacha hai sangam") is None
    assert p("alarm band karo kal wala") is None
    assert p("aaj sona ka bhaav kya hai") is None
    assert p("kal baarish hogi kya batao") is None
    assert p("ek mutthi chawal kitne gram hota hai") is None
    assert p("boss ko salary badhane ke liye kya bolu") is None
    assert p("mahina kharcha 15000 roz ka average kitna") is None
    assert p("train ticket kal ki price kya hai") is None
    assert p("1 acre kitne bigha hota hai") is None
    assert p("explain gravity") is None


def test_js_candidate_parity():
    stubs = """
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {},
  createElement: () => ({ set innerHTML(v) { this.value = v; }, value: '' }),
  getElementById: () => null, querySelector: () => null };
"""
    cases = [
        'hostel fees 8500 mahina 10 mahine kul kitna',
        'canteen kharcha roz 120 6 din kul kitna',
        'bike petrol 2 litre 105 litre kul paisa',
        'bike petrol 2 L 105 L kul paisa',
        'doodh 60 litre roz 1 litre 30 din kul kitna',
        'sabzi 250 hafte me 4 hafte kul kitna',
        'ghar kharcha 20000 mahina saal ka budget kitna',
        'mobile 15000 12 mahine emi har mahina kitna',
        'laptop 60000 par 15 percent chhoot ke baad daam',
        'laptop 60000 par 15% chhoot ke baad daam',
        'shoes 2000 par 40 percent off final daam kitna',
        'khana bill 900 tip 10 percent kul dena kitna',
        'delivery charge 40 khana 350 kul kitna hua',
        'auto bhada 80 aana jaana dono kul kitna',
        'rickshaw 30 roz college 20 din kul kitna',
        'note ginno 200 ke 7 note kul kitna',
        'sikkon me 500 ke 10 wale kitne sikke honge',
        '1000 me 350 kharch baki paisa kitna',
        'party kharcha 2400 chaar dost har ek hissa kitna',
        'bijli bill 1800 do bhai barabar hissa kitna',
        'kiraya 9000 teen dost hissa kitna kitna',
        'teen dost khana 1050 barabar baanto har ek kitna',
        'aalu 35 kilo dhai kilo kitne ke honge',
        'aalu 35 kg 2.5 kilo kitne ke honge',
        'tamatar 40 kilo aadha kilo kitna paisa',
        'ande 6 rupaye ek 30 ande kitna paisa',
        'copy 50 ki 7 copy kul kitna',
        'pen 20 ka 5 pen kitna paisa hua',
        'recharge 239 28 din roz ka kharcha kitna',
        'data pack 299 mahina 6 mahine kul kitna',
        'gym fees 1000 mahina 3 mahine kul kitna',
        'library fees 500 saal mahina average kitna',
        'cheeni 45 kilo 2 kilo aur aata 38 kilo 3 kilo kul bill',
        'cheeni 45 kg 2 kg aur aata 38 kg 3 kg kul bill',
        '27 ka ghanmul nikalo',
        '7 ki power 3 kitna hoga', '7 ki ^ 3 kitna hoga',
        '2 power 8 kitna hota hai', '2 ^ 8 kitna hota hai',
        'marks 450 me se 360 percentage nikalo',
        'percentage nikalo 360 450 me se',
        'sabse bada number 45 78 23 90 konsa',
        'sabse chhota number 45 78 23 konsa hai',
        '48 even hai ya odd batao',
        'bhajya sankhya hai kya 21',
        'gunankhand nikalo 36 ke',
        'lcm nikalo 12 aur 18 ka', 'hcf nikalo 24 aur 36 ka',
        'bhinn jodo 1/2 aur 1/4',
        '1/2 plus 1/3 kitna hoga', '3/4 minus 1/4 kitna hoga',
        'dasamlav me badlo 3/5 ko',
        'roman ank me 49 likho', 'xlix roman kitna hota hai',
        'sin 30 degree ka maan kitna',
        'cos 60 degree value kitni hai',
        'trikon kshetraphal aadhar 10 unchai 6 kitna',
        'varg kshetraphal bhuja 9 kitna hoga',
        'ayat kshetraphal lambai 12 chaudai 5 kitna',
        'vrit paridhi trijya 7 kitni hogi',
        'x plus 7 barabar 15 x kitna hoga',
        '2x minus 4 barabar 10 x kitna',
        'aaj konsa din padta hai', 'kal konsi tarikh padegi',
        'parso kya din hoga batao', 'date batao kal ki',
        'din batao aaj ka',
        'hafte me kitne din hote hai',
        'saal me kitne hafte hote hai',
        'saal me kitne mahine hote hai',
        'ek ghante me kitne second hote hai',
        'ek din me kitne ghante hote hai',
        '2 ghante 15 minute kul minute kitne',
        '90 minute kitne ghante minute honge',
        '150 second kitne minute second honge',
        'subah 6 se dopahar 2 kitne ghante kaam hua',
        'meri janm tarikh 2004 umar kitni hogi',
        'january ke baad konsa mahina aata hai',
        'march se pehle konsa mahina hota hai',
        'shukravar ke baad konsa din aata hai',
        'somvaar se pehle konsa din aata hai',
        'february 2024 me kitne din the',
        '2025 leap year hai kya batao',
        '5 feet 6 inch kitne cm hote hai',
        '170 cm kitne feet inch hoga',
        '70 kilo kitne pound hote hai',
        '150 pound kitne kilo hoga',
        '10 km kitne mile hote hai', '5 mile kitne km hote hai',
        '2 litre kitne ml hote hai', '2 L kitne ml hote hai',
        '500 ml kitne litre hoga',
        '3 kilo kitne gram hote hai', '250 gram kitne kilo hoga',
        'speed 60 km per ghanta 3 ghante doori kitni',
        '120 km 2 ghante speed kitni hogi',
        'kamra 12 feet 10 feet kshetraphal kitna',
        'plot 30 by 40 feet square feet kitna hoga',
        'hectare me 2 acre kitna hoga',
        '2 acre hectare me kitna hoga',
        'akshar ginno sangam shabd ke',
        'ulta likho namaste shabd ko',
        'chhote akshar me badlo SANGAM',
        'title case me likho mera naam sangam hai',
        'uppercase sangam likho',
        'sikka uchhalo heads ya tails',
        'coin toss karo ek baar',
        'pasa phenko ek baar sangam',
        'random number do 1 se 100 tak',
        'koi number chuno 10 se 20 ke beech',
        'namaste sangam kaise ho tum',
        'shubh prabhat sangam', 'good evening sangam',
        'dhanyavaad tumhara sangam',
        'alvida sangam phir milenge',
        'timer lagao 10 minute ka chai ke liye',
        '10 minute ka timer lagao chai ke liye',
        'alarm kal subah 7 baje lagao uthna hai',
        'awaz badhao thodi si sangam',
        'volume badha do sangam',
        'dark mode lagao abhi sangam',
        'light mode kar do sangam',
        'bolna band karo sangam', 'chup ho jao sangam',
        'mic on hai kya sangam',
        'jawab bol kar sunao sangam',
        'bol kar jawab do sangam',
        'explain gravity']
    script = stubs + """
const m = await import('./mainfiles/frontend/js/features/chat/instant_commands.js');
console.log(JSON.stringify(""" + (json.dumps(cases)) + """
  .map((t) => m.isInstantCandidate(t))));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script], cwd=_ROOT,
        capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == \
        [True] * (len(cases) - 1) + [False]
