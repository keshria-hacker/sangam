"""P51B104-B: P51B101-B remainders + fresh sweep twins.

Remainders fixed: bare fraction ("aadha kitna hota hai"),
compound fraction duration ("ek ghanta aadha ghanta jodo
minute me"), and dictated fraction symbols (cleanup writes
aadha as ½, which then fell through while the typed twin
answered). Fresh: everyday money (change rupaye tail,
grocery total, notes, rent split, proportion, ratio share,
petrol litres/mileage, electricity, salary yearly,
chakravriddhi), study (attendance days, CGPA, marks
needed, ghanmul/vyutkram tails, round, saral, gunankhand,
fibonacci, next/between primes, divisible, shesh, linear
equation, sequence, alphabet, polygon, paridhi, karn,
Indian scale steps), date/time (year-end, month days,
leap order, day-part clock span, named-date span, birthday
countdown, saal-mahine), units (cm-feet, kilo-pound,
gb-mb, bukhar, plot square feet), text (random beech,
ulta, spelling, kaise ho, task add, dark mode karo).
Ambiguous forms stay unanswered: bare baje span (am/pm
unstated), roz salary (month length), plot gaj (feet
assumed), har-roz recurring (one-shot entries cannot
honour it). Prose look-alikes still route onward.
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


def test_remainders_and_dictated_fraction():
    assert p("aadha kitna hota hai") == {
        "command": "calculate", "expression": "(0.5)"}
    assert p("ek ghanta aadha ghanta jodo minute me") == {
        "command": "calculate",
        "expression": "(1*60)+(0.5*60)"}
    assert "= 90" in _run(
        "ek ghanta aadha ghanta jodo minute me")
    assert p("film 2 ghante 30 minute kitne minute ki") == {
        "command": "calculate", "expression": "(2*60)+(30)"}
    # Dictated: cleanup turns aadha into ½; chat must still
    # answer exactly like the typed twin.
    dictated = clean_dictation("aadha ghanta kitne minute")["text"]
    assert "½" in dictated
    assert p(dictated) == p("aadha ghanta kitne minute")
    assert p("½ ghanta kitne minute") is not None
    assert p("1½ ghanta kitne minute") is not None
    assert p("aadha kahani likho") is None


def test_everyday_money_twins():
    assert p("500 diye 320 ka saaman baki kitne rupaye") == {
        "command": "calculate", "expression": "(500)-(320)"}
    assert p("doodh 60 bread 40 ande 70 total kitna") == {
        "command": "calculate",
        "expression": "(60)+(40)+(70)"}
    assert "= 170" in _run("doodh 60 bread 40 ande 70 total kitna")
    assert p("2000 rupaye me 500 ke kitne note") == {
        "command": "calculate", "expression": "(2000)/(500)"}
    assert p("kiraya 12000 teen log barabar kitna dena") == {
        "command": "divided_among", "amount": 12000.0,
        "people": 3}
    assert p("3 kilo 150 rupaye 5 kilo kitne rupaye") == {
        "command": "calculate",
        "expression": "((150)/(3))*(5)"}
    assert p("1000 ko 2:3 ratio me baanto") == {
        "command": "ratio_share", "amount": 1000.0,
        "a": 2, "b": 3}
    assert "400 and 600" in _run("1000 ko 2:3 ratio me baanto")
    assert p("petrol 100 rupaye litre 500 rupaye me "
             "kitna litre") == {
        "command": "calculate", "expression": "(500)/(100)"}
    assert p("car 15 km per litre 300 km kitna petrol "
             "lagega") == {
        "command": "calculate", "expression": "(300)/(15)"}
    assert p("100 unit bijli 5 rupaye per unit bill kitna") == {
        "command": "electricity_calc", "units": 100.0,
        "rate": 5.0}
    assert p("mahina salary 30000 saal ki kitni") == {
        "command": "salary_calc", "amount": 30000.0,
        "to_monthly": False}
    assert p("chakravriddhi byaj 10000 dar 10 samay 2 saal") == {
        "command": "interest_calc", "kind": "compound",
        "principal": 10000.0, "rate": 10.0, "years": 2.0}
    assert "2100" in _run(
        "chakravriddhi byaj 10000 dar 10 samay 2 saal")
    assert p("salary par kahani likho") is None
    assert p("bijli par nibandh likho") is None


def test_study_twins():
    assert p("college 20 din me 15 din gaya attendance "
             "percent kitna") == {
        "command": "attendance_pct", "present": 15.0,
        "total": 20.0}
    assert p("cgpa 8.5 percentage kitna hota hai") == {
        "command": "cgpa_calc", "value": 8.5,
        "to_percent": True}
    assert p("500 me 60 percent ke liye kitne marks "
             "chahiye") == {
        "command": "calculate",
        "expression": "((60/100))*(500)"}
    assert p("27 ka ghanmul kitna") == {
        "command": "cube_root", "value": "27"}
    assert "is 3" in _run("27 ka ghanmul kitna")
    assert p("5 ka vyutkram kitna") == {
        "command": "reciprocal", "value": 5.0}
    assert p("3.14159 ko 2 decimal tak round karo") == {
        "command": "round_number", "value": 3.14159,
        "places": 2}
    assert p("12/18 saral karo") == {
        "command": "simplify", "kind": "fraction",
        "a": 12, "b": 18}
    assert p("24 ke gunankhand batao") == {
        "command": "factors", "value": 24}
    assert p("fibonacci ke pehle 10 number") == {
        "command": "fibonacci", "count": 10}
    assert p("50 ke baad agla prime number kaun sa") == {
        "command": "next_prime", "value": 50}
    assert p("10 aur 30 ke beech prime number batao") == {
        "command": "prime_between", "lo": 10, "hi": 30}
    assert p("144 12 se kat-ta hai kya") == {
        "command": "divisible_check", "value": 144,
        "divisor": 12}
    assert _run("144 12 se kat-ta hai kya").startswith("Yes")
    assert _run("100 7 se kat-ta hai kya").startswith("No")
    assert p("100 ko 7 se bhaag do shesh kitna") == {
        "command": "calculate", "expression": "(100)%(7)"}
    assert "= 3" in _run("2x+4=10 x kitna")
    assert "= 10" in _run("2 4 6 8 agla number kya")
    assert "= 81" in _run("3 9 27 agla number kya")
    assert p("k alphabet me kaun sa number hai") == {
        "command": "calculate", "expression": "(11)"}
    assert p("panchbhuj ke kitne kone hote hai") == {
        "command": "calculate", "expression": "(5)"}
    assert "= 180" in _run("tribhuj ke kono ka yog kitna")
    assert p("circle radius 7 paridhi kitni") == {
        "command": "geometry", "kind": "circumference",
        "a": 7.0, "b": None}
    assert p("tribhuj 3 4 karn kitna") == {
        "command": "geometry", "kind": "hypotenuse",
        "a": 3.0, "b": 4.0}
    assert "= 100" in _run("1 arab kitne karod")
    assert "= 10" in _run("1 karod kitne million")
    assert "= 500" in _run("5 lakh kitne hazar")


def test_date_time_unit_text_twins():
    assert p("saal khatam hone me kitne din bache") == {
        "command": "days_left_year", "year": None}
    assert p("february me kitne din hote hai") == {
        "command": "month_days", "month": "february",
        "year": None}
    assert p("is saal february kitne din") == {
        "command": "month_days", "month": "february",
        "year": None}
    assert "February" in _run("february me kitne din hote hai")
    assert p("kya 2028 leap year hai") == {
        "command": "leap_year", "year": 2028}
    assert p("2028 leap year hai kya") == {
        "command": "leap_year", "year": 2028}
    assert p("subah 9 baje se shaam 5 baje tak kitne "
             "ghante") == {
        "command": "time_diff", "start": 540, "end": 1020}
    assert "8 hours" in _run(
        "subah 9 baje se shaam 5 baje tak kitne ghante")
    span = p("1 january se 31 january kitne din")
    assert span["command"] == "days_between"
    assert span["start"].endswith("-01-01")
    assert span["end"].endswith("-01-31")
    assert p("mera birthday 15 august kitne din bache") == {
        "command": "birthday_countdown", "month": 8, "day": 15}
    assert "15 August" in _run(
        "mera birthday 15 august kitne din bache")
    assert p("2 saal kitne mahine") == {
        "command": "calculate", "expression": "(2)*(12)"}
    assert "24" in _run("2 saal kitne mahine")
    for text in ("170 cm feet me kitna",
                 "70 kilo pound me kitna",
                 "1 gb kitne mb", "2048 mb kitne gb",
                 "bukhar 101 fahrenheit celsius me kitna"):
        assert p(text)["command"] == "convert", text
        assert _run(text), text
    assert p("30 by 40 plot square feet kitna") == {
        "command": "geometry", "kind": "area_rectangle",
        "a": 30.0, "b": 40.0}
    assert p("1 se 100 ke beech koi number bolo") == {
        "command": "random_number", "lo": 1, "hi": 100}
    assert p("computer ulta likho") == {
        "command": "reverse_text", "text": "computer"}
    assert p("computer ki spelling batao") == {
        "command": "spell_word", "word": "computer"}
    assert p("kaise ho") == {
        "command": "greeting", "kind": "status"}
    assert p("task add karo doodh lana") == {
        "command": "task", "title": "doodh lana"}
    assert p("dark mode karo") == {
        "command": "theme", "value": "dark"}
    # Ambiguous/blocked exact: never guessed.
    assert p("9 baje se 5 baje tak kitne ghante") is None
    assert p("roz 500 kamata hun mahine ka kitna") is None
    assert p("plot 30 by 40 kitne gaj") is None
    assert p("har roz subah 7 baje yaad dilana dawai") is None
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
        'aadha kitna hota hai',
        'ek ghanta aadha ghanta jodo minute me',
        'film 2 ghante 30 minute kitne minute ki',
        '½ ghanta kitne minute',
        '500 diye 320 ka saaman baki kitne rupaye',
        'doodh 60 bread 40 ande 70 total kitna',
        '2000 rupaye me 500 ke kitne note',
        'kiraya 12000 teen log barabar kitna dena',
        '3 kilo 150 rupaye 5 kilo kitne rupaye',
        '1000 ko 2:3 ratio me baanto',
        'petrol 100 rupaye litre 500 rupaye me kitna litre',
        'car 15 km per litre 300 km kitna petrol lagega',
        '100 unit bijli 5 rupaye per unit bill kitna',
        'mahina salary 30000 saal ki kitni',
        'chakravriddhi byaj 10000 dar 10 samay 2 saal',
        'college 20 din me 15 din gaya attendance percent kitna',
        'cgpa 8.5 percentage kitna hota hai',
        '500 me 60 percent ke liye kitne marks chahiye',
        '27 ka ghanmul kitna', '5 ka vyutkram kitna',
        '3.14159 ko 2 decimal tak round karo',
        '12/18 saral karo', '24 ke gunankhand batao',
        'fibonacci ke pehle 10 number',
        '50 ke baad agla prime number kaun sa',
        '10 aur 30 ke beech prime number batao',
        '144 12 se kat-ta hai kya',
        '100 ko 7 se bhaag do shesh kitna',
        '2x+4=10 x kitna', '2 4 6 8 agla number kya',
        'k alphabet me kaun sa number hai',
        'panchbhuj ke kitne kone hote hai',
        'tribhuj ke kono ka yog kitna',
        'circle radius 7 paridhi kitni',
        'tribhuj 3 4 karn kitna',
        '1 arab kitne karod', '1 karod kitne million',
        'saal khatam hone me kitne din bache',
        'february me kitne din hote hai',
        'is saal february kitne din',
        'kya 2028 leap year hai',
        'subah 9 baje se shaam 5 baje tak kitne ghante',
        '1 january se 31 january kitne din',
        'mera birthday 15 august kitne din bache',
        '2 saal kitne mahine',
        '170 cm feet me kitna', '70 kilo pound me kitna',
        '1 gb kitne mb', '2048 mb kitne gb',
        'bukhar 101 fahrenheit celsius me kitna',
        '30 by 40 plot square feet kitna',
        '1 se 100 ke beech koi number bolo',
        'computer ulta likho', 'computer ki spelling batao',
        'kaise ho', 'task add karo doodh lana',
        'dark mode karo', 'explain gravity']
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
