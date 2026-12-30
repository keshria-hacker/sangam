"""P51B105-B: fresh chat/voice sweep twins.

Probe (~110 phrases, Hinglish + English, typed and
dictated-then-chat) found: note-money hijack ("note 100
ke 7 note kul kitne rupaye" saved a note), day-part
reminder swallowing a stated clock ("yaad dilao kal
subah 8 baje dawai" saved 9am titled "8 baje dawai"),
and fresh money/study/date/unit/text/timer/alarm forms
falling through while their twins answered. Ambiguous
forms stay unanswered: cup/chammach/katori/glass sizes,
font/screenshot/new-chat/chat-clear surfaces, stopwatch,
reply-style asks.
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


def test_hijacks_and_reminder_orders():
    # Note-money question answers, never saves a note.
    assert p("note 100 ke 7 note kul kitne rupaye") == {
        "command": "calculate", "expression": "(100)*(7)"}
    assert "= 700" in _run("note 100 ke 7 note kul kitne rupaye")
    assert p("100 ke 7 note kitne rupaye") is not None
    assert p("7 note 100 ke kul kitne") is not None
    assert p("note likho kal bazaar jana hai") == {
        "command": "note", "text": "kal bazaar jana hai"}
    # Stated clock wins over the day-part default hour.
    assert p("yaad dilao kal subah 8 baje dawai") == {
        "command": "reminder", "title": "dawai",
        "due": {"kind": "day_at", "day": "tomorrow",
                "hour": 8, "minute": 0}}
    assert p("yaad dilao subah 8 baje dawai")["due"]["hour"] == 8
    assert p("yaad dilao dawai kal subah 8 baje") == {
        "command": "reminder", "title": "dawai",
        "due": {"kind": "day_at", "day": "tomorrow",
                "hour": 8, "minute": 0}}
    assert p("reminder kal subah 8 baje dawai") == {
        "command": "reminder", "title": "dawai",
        "due": {"kind": "day_at", "day": "tomorrow",
                "hour": 8, "minute": 0}}
    # Day-part with no clock keeps its plain hour.
    assert p("yaad dilao kal subah dawai")["due"]["hour"] == 9
    # Timer/alarm lagao orders.
    assert p("timer 5 minute lagao")["timer_seconds"] == 300
    assert p("5 minute ka timer lagao")["timer_seconds"] == 300
    assert p("timer lagao 5 minute")["timer_seconds"] == 300
    assert p("alarm kal subah 6 baje lagao") == {
        "command": "reminder", "title": "Alarm",
        "due": {"kind": "day_at", "day": "tomorrow",
                "hour": 6, "minute": 0}}
    assert p("subah 6 baje alarm lagao")["due"] == {
        "kind": "next_at", "hour": 6, "minute": 0}
    assert p("alarm 6 baje lagao")["due"] == {
        "kind": "next_at", "hour": 6, "minute": 0}


def test_everyday_money_twins():
    assert p("ek kilo aalu 40 rupaye aadha kilo kitne rupaye") == {
        "command": "calculate",
        "expression": "((40)/(1))*(0.5)"}
    assert p("40 rupaye kilo aadha kilo kitne rupaye") is not None
    # Dictated ½ twin answers exactly like typed aadha.
    dictated = clean_dictation(
        "ek kilo aalu 40 rupaye aadha kilo kitne rupaye")["text"]
    assert p(dictated) == p(
        "ek kilo aalu 40 rupaye aadha kilo kitne rupaye")
    assert p("2 dozen kele 120 rupaye ek kela kitne ka") == {
        "command": "calculate", "expression": "(120)/(2*12)"}
    assert "= 5" in _run("2 dozen kele 120 rupaye ek kela kitne ka")
    assert p("shirt 999 par 20 percent off final price kitna") == {
        "command": "calculate",
        "expression": "(999)-((20/100)*(999))"}
    assert p("mobile 15000 ka 10 percent down payment kitna") == {
        "command": "calculate", "expression": "(10/100)*(15000)"}
    assert p("100 rupaye me 4 samose ek samosa kitne ka") == {
        "command": "calculate", "expression": "(100)/(4)"}
    assert p("train ticket 450 do log ka total kitna") == {
        "command": "calculate", "expression": "(450)*(2)"}
    assert p("bus kiraya 25 rupaye roz 20 din ka kitna") == {
        "command": "calculate", "expression": "(25)*(20)"}
    assert p("5000 par 12 percent saal ka byaj kitna simple") == {
        "command": "interest_calc", "kind": "simple",
        "principal": 5000.0, "rate": 12.0, "years": 1.0}
    assert "600" in _run(
        "5000 par 12 percent saal ka byaj kitna simple")
    assert p("udhaar 2000 liya 500 wapas diye baki kitna") == {
        "command": "calculate", "expression": "(2000)-(500)"}
    assert p("teeno doston ne 900 ka khana khaya per head kitna") == {
        "command": "divided_among", "amount": 900.0, "people": 3}
    assert p("1 litre doodh 66 rupaye 250 ml kitne ka") == {
        "command": "calculate",
        "expression": "((66)/(1*1000))*(250)"}
    assert p("petrol tank 40 litre 95 rupaye litre "
             "full tank kitna") == {
        "command": "calculate", "expression": "(40)*(95)"}
    assert p("emi 5000 mahina 12 mahine total kitna diya") == {
        "command": "calculate", "expression": "(5000)*(12)"}
    assert p("discount ke baad 800 ka 25 percent kam "
             "kitna bacha") == {
        "command": "calculate",
        "expression": "(800)-((25/100)*(800))"}
    assert p("sikka uchalo heads ya tails") == {
        "command": "coin_flip"}
    assert _run("sikka uchalo") in ("Heads.", "Tails.")
    assert p("petrol par nibandh likho") is None
    assert p("salary par kavita likho") is None


def test_study_twins():
    assert p("triangle ke do kon 50 aur 60 teesra kon kitna") == {
        "command": "calculate", "expression": "(180)-(50)-(60)"}
    assert "= 70" in _run(
        "triangle ke do kon 50 aur 60 teesra kon kitna")
    assert p("varg ka parimap bhujha 9 cm kitna") == {
        "command": "geometry", "kind": "perimeter_square",
        "a": 9.0, "b": None}
    assert p("ayat lambai 8 chaudai 5 kshetrafal kitna") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 8.0, "b": 5.0}
    assert p("25 ka vargmul aur 25 ka varg jodo") == {
        "command": "calculate",
        "expression": "(25)**0.5+(25)**2"}
    assert p("7 ki ghaat 2 kitna hota hai") == {
        "command": "calculate", "expression": "(7)**(2)"}
    assert p("100 me se 37 ghataya kitna bacha") == {
        "command": "calculate", "expression": "(100)-(37)"}
    assert p("9 guna 8 jama 5 kitna") == {
        "command": "calculate", "expression": "(9)*(8)+(5)"}
    assert p("marks 450 out of 600 percent kitna") == {
        "command": "marks_percent", "got": 450.0, "total": 600.0}
    assert p("600 me 450 marks percent kitna") == {
        "command": "marks_percent", "got": 450.0, "total": 600.0}
    assert "75" in _run("marks 450 out of 600 percent kitna")
    assert p("average 10 20 30 ka kitna") == {
        "command": "calculate",
        "expression": "((10)+(20)+(30))/3"}
    assert p("median 3 7 9 ka kitna") == {
        "command": "stats_list", "kind": "median",
        "values": [3.0, 7.0, 9.0]}
    assert p("mode 2 2 3 4 ka kitna") == {
        "command": "stats_list", "kind": "mode",
        "values": [2.0, 2.0, 3.0, 4.0]}
    assert p("1 4 9 16 agla number kya") == {
        "command": "calculate", "expression": "(5)**2"}
    assert p("x plus 5 barabar 12 x kitna") == {
        "command": "calculate", "expression": "(12)-(5)"}
    assert p("2 x barabar 18 x ki value kitni") == {
        "command": "calculate", "expression": "(18)/(2)"}
    assert p("2x=18") == {
        "command": "calculate", "expression": "(18)/(2)"}
    assert p("hcf 12 aur 18 ka kitna") == {
        "command": "gcd_lcm", "kind": "gcd", "a": 12, "b": 18}
    assert p("lcm 4 aur 6 ka kitna") == {
        "command": "gcd_lcm", "kind": "lcm", "a": 4, "b": 6}
    assert p("roman me 49 kaise likhte hain") == {
        "command": "roman", "value": 49}
    assert "XLIX" in _run("roman me 49 kaise likhte hain")
    assert p("binary me 10 kitna hota hai") == {
        "command": "base_convert", "kind": "binary", "value": 10}
    assert p("255 hex me") == {
        "command": "base_convert", "kind": "hex", "value": 255}
    assert "FF" in _run("255 hex me")
    assert p("angle 90 degree kaisa kon hota hai") == {
        "command": "angle_kind", "value": 90.0}
    assert "right angle" in _run(
        "angle 90 degree kaisa kon hota hai")
    assert p("triangle par kahani likho") is None


def test_date_unit_text_twins():
    assert p("aaj mahine ki kaun si tarikh hai") == {
        "command": "date"}
    assert p("aaj tarikh kya hai") == {"command": "date"}
    assert p("is saal kitne din hain") == {"command": "year_days"}
    assert "days" in _run("is saal kitne din hain")
    assert p("january me kitne din hote hain") == {
        "command": "month_days", "month": "january", "year": None}
    assert p("january kitne din") == {
        "command": "month_days", "month": "january", "year": None}
    assert p("mera janm 2005 me hua umr kitni") == {
        "command": "age_year", "year": 2005}
    assert p("2005 me paida hua umr kitni") == {
        "command": "age_year", "year": 2005}
    assert p("janm 15 august 2000 umr kitni") == {
        "command": "age_born", "date": "2000-08-15"}
    assert p("5 feet 6 inch cm me kitna") == {
        "command": "calculate",
        "expression": "((5)*12+(6))*2.54"}
    assert p("bmi weight 70 height 1.75 kitna") == {
        "command": "bmi", "weight_kg": 70.0, "height_m": 1.75}
    assert p("bmi height 175 cm weight 70") == {
        "command": "bmi", "weight_kg": 70.0, "height_m": 1.75}
    assert p("aata 2 kilo roti 50 gram ki kitni roti") == {
        "command": "calculate", "expression": "(2*1000)/(50)"}
    assert p("speed 60 km per ghanta 2 ghante me kitni door") == {
        "command": "sdt_calc", "kind": "distance",
        "a": 60.0, "b": 2.0}
    assert p("area 20 feet by 15 feet square feet kitna") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 20.0, "b": 15.0}
    assert p("ek acre me kitne square feet") == {
        "command": "calculate", "expression": "(43560)"}
    assert p("shukriya sangam") == {
        "command": "greeting", "kind": "thanks"}
    assert p("thanks sangam") == {
        "command": "greeting", "kind": "thanks"}
    assert p("help karo") == {"command": "help"}
    assert p("madad karo") == {"command": "help"}
    assert p("kya kar sakte ho") == {"command": "help"}
    assert p("awaz band karo") == {"command": "os_unavailable"}
    assert p("volume badhao") == {"command": "os_unavailable"}
    # Ambiguous/blocked exact: never guessed.
    assert p("ek cup me kitne ml") is None
    assert p("chammach me kitne ml hota hai") is None
    assert p("chawal ek katori kitne gram") is None
    assert p("paani 2 litre glass me kitne glass") is None
    assert p("font bada karo") is None
    assert p("screenshot lo") is None
    assert p("naya chat kholo") is None
    assert p("chat saaf karo") is None
    assert p("stopwatch shuru karo") is None
    assert p("hindi me bolo") is None
    assert p("mera dost bahut achha hai") is None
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
        'note 100 ke 7 note kul kitne rupaye',
        'ek kilo aalu 40 rupaye aadha kilo kitne rupaye',
        '40 rupaye kilo aadha kilo kitne rupaye',
        '2 dozen kele 120 rupaye ek kela kitne ka',
        'shirt 999 par 20 percent off final price kitna',
        'mobile 15000 ka 10 percent down payment kitna',
        '100 rupaye me 4 samose ek samosa kitne ka',
        'train ticket 450 do log ka total kitna',
        'bus kiraya 25 rupaye roz 20 din ka kitna',
        '5000 par 12 percent saal ka byaj kitna simple',
        'udhaar 2000 liya 500 wapas diye baki kitna',
        'teeno doston ne 900 ka khana khaya per head kitna',
        '1 litre doodh 66 rupaye 250 ml kitne ka',
        'petrol tank 40 litre 95 rupaye litre full tank kitna',
        'emi 5000 mahina 12 mahine total kitna diya',
        'discount ke baad 800 ka 25 percent kam kitna bacha',
        'sikka uchalo heads ya tails',
        'triangle ke do kon 50 aur 60 teesra kon kitna',
        'varg ka parimap bhujha 9 cm kitna',
        'ayat lambai 8 chaudai 5 kshetrafal kitna',
        '25 ka vargmul aur 25 ka varg jodo',
        '7 ki ghaat 2 kitna hota hai',
        '100 me se 37 ghataya kitna bacha',
        '9 guna 8 jama 5 kitna',
        'marks 450 out of 600 percent kitna',
        'average 10 20 30 ka kitna',
        'median 3 7 9 ka kitna', 'mode 2 2 3 4 ka kitna',
        '1 4 9 16 agla number kya',
        'x plus 5 barabar 12 x kitna',
        '2 x barabar 18 x ki value kitni', '2x=18',
        'hcf 12 aur 18 ka kitna',
        'roman me 49 kaise likhte hain',
        'binary me 10 kitna hota hai', '255 hex me',
        'angle 90 degree kaisa kon hota hai',
        'aaj mahine ki kaun si tarikh hai',
        'is saal kitne din hain',
        'january me kitne din hote hain', 'january kitne din',
        'mera janm 2005 me hua umr kitni',
        'janm 15 august 2000 umr kitni',
        '5 feet 6 inch cm me kitna',
        'bmi weight 70 height 1.75 kitna',
        'aata 2 kilo roti 50 gram ki kitni roti',
        'speed 60 km per ghanta 2 ghante me kitni door',
        'area 20 feet by 15 feet square feet kitna',
        'ek acre me kitne square feet',
        'shukriya sangam', 'help karo', 'kya kar sakte ho',
        'awaz band karo', 'volume badhao',
        'timer 5 minute lagao', '5 minute ka timer lagao',
        'alarm kal subah 6 baje lagao',
        'subah 6 baje alarm lagao',
        'reminder kal subah 8 baje dawai',
        'yaad dilao dawai kal subah 8 baje',
        'yaad dilao kal subah 8 baje dawai',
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
