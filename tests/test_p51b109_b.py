"""P51B109-B: fresh chat/voice sweep twins.

Probe (157 phrases, Hinglish + English, typed and
dictated-then-chat) found 69 answered and 88 falling
through; 78 were fresh twins of answered forms
(tuition/bus-pass monthly, chai/parking daily, scooter
petrol, loan/FD interest, bhajya/gunankhand number-first,
decimal-to-bhinn, roman/trig short orders, calendar
hain/tha orders, me-kitna units, timer/alarm lagao
orders, bare voice orders). The 10 remaining are the
blocked list: live price/weather, vessel/bigha size,
month day-count unstated, timer-remaining/alarm-cancel
with no live state, advice/prose, reminder-which.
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


def test_money_twins_and_interest():
    cases = {
        "tuition fees 4000 mahina 12 mahine kul kitna":
            "(4000)*(12)",
        "bus pass 800 mahina 6 mahine kul kitna": "(800)*(6)",
        "chai kharcha roz 40 25 din kul kitna": "(40)*(25)",
        "parking charge roz 50 20 din kul kitna": "(50)*(20)",
        "phal 300 hafte me 8 hafte kul kitna": "(300)*(8)",
        "metro card 60 roz office 22 din kul kitna": "(60)*(22)",
        "scooter petrol 3 litre 102 litre kul paisa":
            "(102)*(3)",
        "dahi 80 litre roz aadha litre 30 din kul kitna":
            "(80)*(0.5)*(30)",
        "bijli kharcha 1500 mahina saal ka budget kitna":
            "(1500)*12",
        "course fees 12000 saal mahina average kitna":
            "(12000)/12",
        "fridge 36000 18 mahine emi har mahina kitna":
            "(36000)/(18)",
        "restaurant bill 1200 tip 5 percent kul dena kitna":
            "(1200)+((5/100)*(1200))",
        "courier charge 120 parcel 450 kul kitna hua":
            "(120)+(450)",
        "taxi bhada 250 aana jaana dono kul kitna": "(250)*2",
        "bus bhada 25 roz college 24 din kul kitna": "(25)*(24)",
        "nimbu 5 rupaye ek 20 nimbu kitna paisa": "(5)*(20)",
        "notebook 80 ki 6 notebook kul kitna": "(80)*(6)",
        "pencil 10 ka 12 pencil kitna paisa hua": "(10)*(12)",
        "OTT pack 149 mahina 12 mahine kul kitna": "(149)*(12)",
        "yoga fees 800 mahina 6 mahine kul kitna": "(800)*(6)",
        "samosa 15 ka ek 8 samosa kul kitna": "(15)*(8)",
        "salary 45000 mahina saal kul kitna": "(45000)*12",
        "bachat roz 200 365 din kul kitna": "(200)*(365)",
        "loan 100000 byaaj 10 percent saal ka byaaj kitna":
            "(100000)*(10/100)",
        "fixed deposit 50000 byaaj 7 percent 2 saal kul "
        "byaaj kitna": "(50000)*(7/100)*(2)",
    }
    for text, expression in cases.items():
        assert p(text) == {"command": "calculate",
                           "expression": expression}, text
    assert "= 48000" in _run(
        "tuition fees 4000 mahina 12 mahine kul kitna")
    assert "= 7000" in _run(
        "fixed deposit 50000 byaaj 7 percent 2 saal kul "
        "byaaj kitna")
    splits = {
        "dinner kharcha 1800 teen dost har ek hissa kitna":
            (1800.0, 3),
        "paani bill 900 teen bhai barabar hissa kitna":
            (900.0, 3),
        "hostel kiraya 12000 chaar dost hissa kitna kitna":
            (12000.0, 4),
        "paanch dost pizza 1500 barabar baanto har ek kitna":
            (1500.0, 5),
    }
    for text, (amount, people) in splits.items():
        assert p(text) == {"command": "divided_among",
                           "amount": amount,
                           "people": people}, text
    assert "600 each" in _run(
        "dinner kharcha 1800 teen dost har ek hissa kitna")
    for spoken in ("scooter petrol 3 litre 102 litre kul paisa",
                   "dahi 80 litre roz aadha litre 30 din kul "
                   "kitna",
                   "restaurant bill 1200 tip 5 percent kul dena "
                   "kitna",
                   "loan 100000 byaaj 10 percent saal ka byaaj "
                   "kitna"):
        dictated = clean_dictation(spoken)["text"]
        assert p(dictated) == p(spoken), (spoken, dictated)


def test_study_twins():
    assert p("21 bhajya sankhya hai kya") == {
        "command": "prime_check", "kind": "composite",
        "value": 21}
    assert p("36 ke gunankhand nikalo") == {
        "command": "factors", "value": 36}
    assert p("0.75 ko bhinn me badlo") == {
        "command": "simplify", "kind": "fraction",
        "a": 3, "b": 4}
    assert "3/4" in _run("0.75 ko bhinn me badlo")
    assert p("dasamlav badlo 3/4 ko")["expression"] == "(3)/(4)"
    assert p("roman ank 49 kya hoga") == {
        "command": "roman", "value": 49}
    assert p("XLIX ka matlab number kitna") == {
        "command": "roman_value", "text": "XLIX"}
    assert "49" in _run("XLIX ka matlab number kitna")
    assert p("sin 30 ka maan kitna") == {
        "command": "trig", "kind": "sin", "degrees": 30.0}
    assert p("cos 60 value kitna") == {
        "command": "trig", "kind": "cos", "degrees": 60.0}
    assert p("trikon kshetraphal aadhar 10 unchai 6") == {
        "command": "geometry", "kind": "area_triangle",
        "a": 10.0, "b": 6.0}
    assert p("varg kshetraphal bhuja 9") == {
        "command": "geometry", "kind": "area_square",
        "a": 9.0, "b": None}
    assert p("ayat kshetraphal lambai 12 chaudai 5") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 12.0, "b": 5.0}
    assert p("table batao 7 ka") == {
        "command": "times_table", "value": 7}


def test_date_unit_twins():
    assert p("parso konsa din batao") == {
        "command": "date", "offset_days": 2}
    assert p("aaj date aur din batao") == {
        "command": "date", "offset_days": 0}
    assert p("abhi time batao") == {"command": "time"}
    assert p("hafte me kitne din hote hain") == {
        "command": "calendar_fact", "kind": "week_days"}
    assert p("saal me kitne hafte hote hain") == {
        "command": "calendar_fact", "kind": "year_weeks"}
    assert p("saal me kitne mahine hote hain") == {
        "command": "calendar_fact", "kind": "year_months"}
    assert p("90 minute kitne ghante minute") == {
        "command": "duration_split", "kind": "minute",
        "value": 90}
    assert p("150 second kitne minute second") == {
        "command": "duration_split", "kind": "second",
        "value": 150}
    assert p("subah 9 se dopahar 2 tak kitne ghante kaam") == {
        "command": "time_diff", "start": 540, "end": 840}
    assert p("march se pehle konsa mahina tha") == {
        "command": "cycle_next", "kind": "month",
        "value": "march", "direction": -1}
    assert p("somvaar se pehle konsa din tha") == {
        "command": "cycle_next", "kind": "weekday",
        "value": "Monday", "direction": -1}
    assert p("february 2024 me kitne din") == {
        "command": "month_days", "month": "february",
        "year": 2024}
    assert p("5 feet 6 inch cm me kitne hote")[
        "expression"] == "((5)*12+(6))*2.54"
    assert p("170 cm feet inch me kitna hoga") == {
        "command": "feet_inch", "cm": 170.0}
    converts = {
        "10 kilo pound me kitna hoga": "10 kg to pound",
        "22 pound kilo me kitna hoga": "22 pound to kg",
        "100 km mile me kitna hoga": "100 km to mile",
        "60 mile km me kitna hoga": "60 mile to km",
        "1 hectare acre me kitna hoga": "1 hectare to acre",
    }
    for text, converted in converts.items():
        assert p(text) == {"command": "convert",
                           "explicit": True,
                           "text": converted}, text
    assert p("2 litre ml me kitna hoga")["expression"] == \
        "(2)*1000"
    assert p("500 gram kilo me kitna hoga")["expression"] == \
        "(500)/1000"
    assert p("speed 60 km ghante 2 ghante doori kitni") == {
        "command": "sdt_calc", "kind": "distance",
        "a": 60.0, "b": 2.0}
    assert p("doori 240 km samay 4 ghante speed kitni") == {
        "command": "sdt_calc", "kind": "speed",
        "a": 240.0, "b": 4.0}
    assert p("kamra kshetraphal 12 feet 10 feet") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 12.0, "b": 10.0}
    assert p("plot kshetraphal 30 feet 40 feet") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 30.0, "b": 40.0}
    for spoken in ("10 kilo pound me kitna hoga",
                   "22 pound kilo me kitna hoga",
                   "2 litre ml me kitna hoga",
                   "500 gram kilo me kitna hoga"):
        dictated = clean_dictation(spoken)["text"]
        assert p(dictated) == p(spoken), (spoken, dictated)


def test_text_voice_twins_and_blocked():
    assert p("pasa phenko sangam") == {"command": "dice_roll"}
    assert p("ek number chuno 1 se 10") == {
        "command": "random_number", "lo": 1, "hi": 10}
    assert p("namaste kaise ho sangam") == {
        "command": "greeting", "kind": "status"}
    assert p("alvida sangam") == {
        "command": "greeting", "kind": "bye"}
    timer = {"command": "reminder", "title": "chai",
             "due": {"kind": "in_seconds", "seconds": 300},
             "timer_seconds": 300}
    assert p("5 minute timer lagao chai ke liye") == timer
    assert p("chai ke liye 5 minute timer lagao") == timer
    assert p("alarm lagao kal subah 6 baje uthna hai") == {
        "command": "reminder", "title": "uthna",
        "due": {"kind": "day_at", "day": "tomorrow",
                "hour": 6, "minute": 0}}
    assert p("awaz badhao sangam") == {
        "command": "os_unavailable"}
    assert p("dark mode karo sangam") == {
        "command": "theme", "value": "dark"}
    assert p("light mode karo sangam") == {
        "command": "theme", "value": "light"}
    assert p("bolna band karo") == {"command": "stop"}
    assert p("mic on hai kya") == {
        "command": "listening_status"}
    # Blocked exact / prose guards stay unanswered.
    for text in ("reminder kitne baje hai mera",
                 "timer kitna bacha hai sangam",
                 "alarm band karo kal wala",
                 "aaj sona ka bhaav kya hai",
                 "kal baarish hogi kya",
                 "ek mutthi chawal kitne gram",
                 "1 acre kitne bigha",
                 "mahina kharcha 15000 roz ka average kitna",
                 "boss ko salary badhane ke liye kya bolu",
                 "mujhe ek kahani sunao lambi wali",
                 "explain gravity"):
        assert p(text) is None, text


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
        'tuition fees 4000 mahina 12 mahine kul kitna',
        'bus pass 800 mahina 6 mahine kul kitna',
        'chai kharcha roz 40 25 din kul kitna',
        'parking charge roz 50 20 din kul kitna',
        'phal 300 hafte me 8 hafte kul kitna',
        'metro card 60 roz office 22 din kul kitna',
        'scooter petrol 3 litre 102 litre kul paisa',
        'scooter petrol 3 L 102 L kul paisa',
        'dahi 80 litre roz aadha litre 30 din kul kitna',
        'bijli kharcha 1500 mahina saal ka budget kitna',
        'course fees 12000 saal mahina average kitna',
        'fridge 36000 18 mahine emi har mahina kitna',
        'restaurant bill 1200 tip 5 percent kul dena kitna',
        'restaurant bill 1200 tip 5% kul dena kitna',
        'courier charge 120 parcel 450 kul kitna hua',
        'taxi bhada 250 aana jaana dono kul kitna',
        'bus bhada 25 roz college 24 din kul kitna',
        'dinner kharcha 1800 teen dost har ek hissa kitna',
        'paani bill 900 teen bhai barabar hissa kitna',
        'hostel kiraya 12000 chaar dost hissa kitna kitna',
        'paanch dost pizza 1500 barabar baanto har ek kitna',
        'nimbu 5 rupaye ek 20 nimbu kitna paisa',
        'notebook 80 ki 6 notebook kul kitna',
        'pencil 10 ka 12 pencil kitna paisa hua',
        'OTT pack 149 mahina 12 mahine kul kitna',
        'yoga fees 800 mahina 6 mahine kul kitna',
        'samosa 15 ka ek 8 samosa kul kitna',
        'salary 45000 mahina saal kul kitna',
        'bachat roz 200 365 din kul kitna',
        'loan 100000 byaaj 10 percent saal ka byaaj kitna',
        'fixed deposit 50000 byaaj 7 percent 2 saal kul byaaj kitna',
        '21 bhajya sankhya hai kya',
        '36 ke gunankhand nikalo',
        '0.75 ko bhinn me badlo',
        'dasamlav badlo 3/4 ko',
        'roman ank 49 kya hoga',
        'XLIX ka matlab number kitna',
        'sin 30 ka maan kitna', 'cos 60 value kitna',
        'trikon kshetraphal aadhar 10 unchai 6',
        'varg kshetraphal bhuja 9',
        'ayat kshetraphal lambai 12 chaudai 5',
        'table batao 7 ka',
        'parso konsa din batao', 'aaj date aur din batao',
        'abhi time batao',
        'hafte me kitne din hote hain',
        'saal me kitne hafte hote hain',
        'saal me kitne mahine hote hain',
        '90 minute kitne ghante minute',
        '150 second kitne minute second',
        'subah 9 se dopahar 2 tak kitne ghante kaam',
        'march se pehle konsa mahina tha',
        'somvaar se pehle konsa din tha',
        'february 2024 me kitne din',
        '5 feet 6 inch cm me kitne hote',
        '170 cm feet inch me kitna hoga',
        '10 kilo pound me kitna hoga',
        '10 kg pound me kitna hoga',
        '22 pound kilo me kitna hoga',
        '100 km mile me kitna hoga',
        '60 mile km me kitna hoga',
        '2 litre ml me kitna hoga', '2 L ml me kitna hoga',
        '500 gram kilo me kitna hoga', '500 g kilo me kitna hoga',
        'speed 60 km ghante 2 ghante doori kitni',
        'doori 240 km samay 4 ghante speed kitni',
        'kamra kshetraphal 12 feet 10 feet',
        'plot kshetraphal 30 feet 40 feet',
        '1 hectare acre me kitna hoga',
        'pasa phenko sangam',
        'ek number chuno 1 se 10',
        'namaste kaise ho sangam', 'alvida sangam',
        '5 minute timer lagao chai ke liye',
        'chai ke liye 5 minute timer lagao',
        'alarm lagao kal subah 6 baje uthna hai',
        'awaz badhao sangam',
        'dark mode karo sangam', 'light mode karo sangam',
        'bolna band karo', 'mic on hai kya',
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
