"""P51B101-B: P51B100-B remainders + fresh sweep twins.

Remainders fixed: birth-year age ("janm saal 2000 umar
kitni hai" — honest two-year range, exact age depends on
whether this year's birthday passed; reverse "age 30 born
year kitna" likewise), bare day-part reminder ("subah
yaad dilana gym" — next occurrence at the plain day-part
hour, the next_at rule "subah 7 baje yaad dilana" already
used with no day stated; reply states the date), and
word-fraction chain ("aadha aur chauthai jodo"). Fresh:
unit price, named day no year (this year, stated), BMI
feet/inch, km-per-hour/kmph speed, loan-EMI order, marks
percent orders, 5!, first-N primes, parity range,
gunaank, range sum, chota number, temperature order,
aaj-ka-din/abhi-time/parso-date, into, percent-badha,
discount/mrp/tip label-first, doston split, dollar-hai.
Prose look-alikes still route onward.
"""
import asyncio
import json
import subprocess
import sys
from datetime import date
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


def test_birth_year_age_remainder():
    for text in ("janm saal 2000 umar kitni hai",
                 "mera janm 2000 me hua umar kitni",
                 "2000 me paida hua ab umar",
                 "born in 2000 how old am i"):
        assert p(text) == {"command": "age_year",
                           "year": 2000}, text
    year = date.today().year
    msg = _run("janm saal 2000 umar kitni hai")
    # Honest range, never one invented exact age.
    assert f"{year - 2001} or {year - 2000} years" in msg
    assert "birthday has passed" in msg
    assert "future" in _run(
        f"janm saal {year + 5} umar kitni hai")
    for text in ("age 30 born year kitna",
                 "meri umar 30 hai janm saal kitna",
                 "i am 30 years old born in which year"):
        assert p(text) == {"command": "born_year",
                           "age": 30}, text
    assert f"{year - 31} or {year - 30}" in _run(
        "age 30 born year kitna")
    assert p("janm kahani likho") is None
    dictated = clean_dictation(
        "janm saal 2000 umar kitni hai")["text"]
    assert p(dictated) == {"command": "age_year", "year": 2000}


def test_bare_daypart_reminder_remainder():
    for text, hour, title in (
            ("subah yaad dilana gym", 9, "gym"),
            ("shaam yaad dilana call", 18, "call"),
            ("dopahar yaad dilana dawai", 15, "dawai"),
            ("raat yaad dilana dawai", 20, "dawai"),
            ("yaad dilana subah gym", 9, "gym"),
            ("subah gym yaad dilana", 9, "gym"),
            ("remind me in the morning gym", 9, "gym"),
            ("remind me this evening call", 18, "call"),
            ("remind me morning gym", 9, "gym")):
        got = p(text)
        assert got["command"] == "reminder", text
        assert got["title"] == title, text
        assert got["due"] == {"kind": "next_at", "hour": hour,
                              "minute": 0}, text
    # Day stated still resolves exactly as before.
    assert p("kal subah yaad dilana dawai")["due"] == {
        "kind": "day_at", "day": "tomorrow", "hour": 9,
        "minute": 0}
    assert p("subah kahani likho") is None
    dictated = clean_dictation("subah yaad dilana gym")["text"]
    assert p(dictated)["due"]["hour"] == 9


def test_word_fraction_chain_remainder():
    assert p("aadha aur chauthai jodo") == {
        "command": "calculate", "expression": "(0.5)+(0.25)"}
    assert p("aadha aur paav jodo") == {
        "command": "calculate", "expression": "(0.5)+(0.25)"}
    assert p("teen chauthai aur aadha jodo") == {
        "command": "calculate", "expression": "(0.75)+(0.5)"}
    assert p("aadha me se chauthai ghatao") == {
        "command": "calculate", "expression": "(0.5)-(0.25)"}
    assert p("aadha guna chauthai") == {
        "command": "calculate", "expression": "(0.5)*(0.25)"}
    assert p("half plus quarter") == {
        "command": "calculate", "expression": "(0.5)+(0.25)"}
    assert "= 0.75" in _run("aadha aur chauthai jodo")
    assert p("kahani likho aadha") is None
    dictated = clean_dictation("aadha aur chauthai jodo")["text"]
    assert p(dictated)["expression"] == "(0.5)+(0.25)"


def test_fresh_sweep_twins():
    assert p("5 kilo aata 250 rupaye 1 kilo kitne ka") == {
        "command": "calculate", "expression": "(250)/(5)"}
    assert p("dozen kele 60 rupaye ek kela kitne ka") == {
        "command": "calculate", "expression": "(60)/(12)"}
    assert p("15 august ko kaun sa din hai") == {
        "command": "weekday", "month": 8, "day": 15}
    assert str(date.today().year) in _run(
        "15 august ko kaun sa din hai")
    bmi = p("mera bmi kitna height 5 feet 6 inch weight 70")
    assert bmi["command"] == "bmi" and bmi["weight_kg"] == 70.0
    assert abs(bmi["height_m"] - 1.6764) < 1e-9
    assert p("train 60 km per hour 120 km kitna time") == {
        "command": "sdt_calc", "kind": "time",
        "a": 120.0, "b": 60.0}
    assert p("car 40 kmph 2 ghante kitni door") == {
        "command": "sdt_calc", "kind": "distance",
        "a": 40.0, "b": 2.0}
    assert p("loan 100000 emi 12 percent 5 saal") == {
        "command": "emi_calc", "principal": 100000.0,
        "rate": 12.0, "months": 60}
    assert p("450/500 percentage kitna") == {
        "command": "marks_percent", "got": 450.0,
        "total": 500.0}
    assert p("80 me se 60 marks percent") == {
        "command": "marks_percent", "got": 60.0, "total": 80.0}
    assert p("5! kitna") == {
        "command": "calculate",
        "expression": "(1)*(2)*(3)*(4)*(5)"}
    assert p("pehle 10 prime number") == {
        "command": "prime_first", "count": 10}
    assert "2, 3, 5, 7, 11" in _run("pehle 10 prime number")
    assert p("even number 1 se 20 tak") == {
        "command": "parity_between", "kind": "even",
        "lo": 1, "hi": 20}
    assert p("2 ke gunaank 50 tak") == {
        "command": "multiples", "step": 2, "limit": 50}
    assert "= 5050" in _run("1 se 100 tak jodo")
    assert "= 5050" in _run("100 tak ke number ka yog")
    assert p("chota number 5 9 2") == {
        "command": "extreme", "kind": "smallest",
        "values": [5.0, 9.0, 2.0]}
    assert p("temperature 100 fahrenheit celsius me")[
        "command"] == "convert"
    assert p("aaj ka din kaun sa hai") == {
        "command": "date", "offset_days": 0}
    assert p("abhi time kitna hai") == {"command": "time"}
    assert p("parso date kya hogi") == {
        "command": "date", "offset_days": 2}
    assert p("7 into 8 kitna") == {
        "command": "calculate", "expression": "(7)*(8)"}
    assert p("10 percent badha do 500 ko") == {
        "command": "calculate",
        "expression": "(500)+((10/100)*(500))"}
    assert p("discount 20 percent 1000 par kitna dena") == {
        "command": "calculate",
        "expression": "(1000)-((20/100)*(1000))"}
    assert p("mrp 1000 discount 20% price kitna") == {
        "command": "calculate",
        "expression": "(1000)-((20/100)*(1000))"}
    assert p("tip 10 percent bill 500") == {
        "command": "calculate",
        "expression": "((10/100)*(500))"}
    assert p("bill 500 tip kitna 10 percent") == {
        "command": "calculate",
        "expression": "((10/100)*(500))"}
    assert p("900 rupaye 3 doston me baanto per person") == {
        "command": "divided_among", "amount": 900.0,
        "people": 3}
    assert p("1 dollar kitne rupaye hai") == {
        "command": "currency_live_rate", "amount": "1",
        "from": "dollar", "to": "rupees"}
    assert p("prime kahani") is None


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
        'janm saal 2000 umar kitni hai',
        'born in 2000 how old am i', 'age 30 born year kitna',
        'meri umar 30 hai janm saal kitna',
        'subah yaad dilana gym', 'yaad dilana subah gym',
        'subah gym yaad dilana', 'remind me in the morning gym',
        'aadha aur chauthai jodo', 'aadha guna chauthai',
        'half plus quarter',
        '5 kilo aata 250 rupaye 1 kilo kitne ka',
        'dozen kele 60 rupaye ek kela kitne ka',
        '15 august ko kaun sa din hai',
        'mera bmi kitna height 5 feet 6 inch weight 70',
        'train 60 km per hour 120 km kitna time',
        'car 40 kmph 2 ghante kitni door',
        'loan 100000 emi 12 percent 5 saal',
        '450/500 percentage kitna', '80 me se 60 marks percent',
        '5! kitna', 'pehle 10 prime number',
        'even number 1 se 20 tak', '2 ke gunaank 50 tak',
        '1 se 100 tak jodo', '100 tak ke number ka yog',
        'chota number 5 9 2',
        'temperature 100 fahrenheit celsius me',
        'aaj ka din kaun sa hai', 'abhi time kitna hai',
        'parso date kya hogi', '7 into 8 kitna',
        '10 percent badha do 500 ko',
        'discount 20 percent 1000 par kitna dena',
        'mrp 1000 discount 20% price kitna',
        'tip 10 percent bill 500',
        'bill 500 tip kitna 10 percent',
        '900 rupaye 3 doston me baanto per person',
        '1 dollar kitne rupaye hai', 'explain gravity']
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
