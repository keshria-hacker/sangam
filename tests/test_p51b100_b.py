"""P51B100-B: P51B99-B remainders + fresh sweep twins.

Remainders fixed: ratio ("500 aur 300 ka ratio kitna"), area
("10 by 5 kamre ka area", "circle radius 7 area"), age
("meri umar 20 hai 5 saal baad kitni hogi"), number words
("500 ko shabdon me likho"), chain-add ("10 aur 20 aur 30
jodo"), day-part reminder with no clock ("kal subah yaad
dilana dawai" — English day-part hours 9/15/18/20 already
existed, Hinglish now maps to the same grammar; the reply
states the hour). Fresh: table-sunao, chhoot, gst-order,
compound duration, Hinglish relative date, prime twins,
2^10, lakh zeros, labelled speed/time/distance, byaj
labels, reverse becha-kharida. Year-only age ("janm saal
2000 umar kitni") and bare day-part ("subah yaad dilana
gym", no day stated) still route onward — not guessed.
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


def test_ratio_and_area_remainders():
    assert p("500 aur 300 ka ratio kitna") == {
        "command": "ratio_calc", "a": 500, "b": 300}
    assert p("500:300 ratio simplify karo") == {
        "command": "ratio_calc", "a": 500, "b": 300}
    assert p("4 aur 6 ka anupaat saral karo") == {
        "command": "ratio_calc", "a": 4, "b": 6}
    assert "5:3" in _run("500 aur 300 ka ratio kitna")
    for text, kind, a, b in (
            ("10 by 5 kamre ka area kitna",
             "area_rectangle", 10.0, 5.0),
            ("10 by 5 kamre ka parimaap",
             "perimeter_rectangle", 10.0, 5.0),
            ("rectangle length 10 breadth 5 area",
             "area_rectangle", 10.0, 5.0),
            ("lambai 10 chaudai 5 area kitna",
             "area_rectangle", 10.0, 5.0),
            ("circle radius 7 area kitna",
             "area_circle", 7.0, None),
            ("vritt ki trijya 7 kshetrafal kitna",
             "area_circle", 7.0, None),
            ("circle circumference radius 7",
             "circumference", 7.0, None),
            ("square side 5 area", "area_square", 5.0, None),
            ("varg ki bhuja 5 kshetrafal",
             "area_square", 5.0, None),
            ("triangle base 10 height 5 area",
             "area_triangle", 10.0, 5.0),
            ("tribhuj aadhar 10 unchai 5 kshetrafal",
             "area_triangle", 10.0, 5.0),
            ("ghan ka aayatan bhuja 3",
             "volume_cube", 3.0, None)):
        assert p(text) == {"command": "geometry", "kind": kind,
                           "a": a, "b": b}, text
    assert "is 50" in _run("10 by 5 kamre ka area kitna")
    assert p("ratio kahani likho") is None
    assert p("area kahani likho") is None


def test_age_and_words_remainders():
    assert p("meri umar 20 hai 5 saal baad kitni hogi") == {
        "command": "age_calc", "age": 20.0, "span": 5.0,
        "past": False}
    assert p("umar 20 hai 5 saal pehle kitni thi")["past"]
    assert p("my age is 20 after 5 years how old") == {
        "command": "age_calc", "age": 20.0, "span": 5.0,
        "past": False}
    assert p("20 saal ka hun 10 saal baad umar kitni hogi")[
        "age"] == 20.0
    assert "will be 25" in _run(
        "meri umar 20 hai 5 saal baad kitni hogi")
    assert "before birth" in _run(
        "umar 5 hai 10 saal pehle kitni thi")
    # Year-only age: P51B101-B answers an honest two-year
    # range (birthday may or may not have passed), never
    # one invented exact age.
    assert p("janm saal 2000 umar kitni hai") == {
        "command": "age_year", "year": 2000}
    for text in ("500 ko shabdon me likho",
                 "1234 ko words me likho",
                 "paanch sau ko shabdon me",
                 "500 shabdon me kya hoga", "500 words me"):
        assert p(text)["command"] == "number_words", text
    assert p("shabdon me 1000") == {
        "command": "number_words", "value": 1000}
    assert p("do sau number me likho") == {
        "command": "words_number", "value": 200}
    assert "five hundred" in _run("500 ko shabdon me likho")
    assert p("umar kahani likho") is None
    assert p("500 ko shabdon me likho kahani") is None


def test_chain_add_remainder():
    for text in ("10 aur 20 aur 30 jodo",
                 "das aur bees aur tees jodo",
                 "10, 20, 30 jodo", "10 20 30 jodo",
                 "10 aur 20 aur 30 jod do"):
        assert p(text) == {"command": "calculate",
                           "expression": "(10)+(20)+(30)"}, text
    assert p("1/2 aur 1/4 jodo") == {
        "command": "calculate", "expression": "(1/2)+(1/4)"}
    assert p("100 me se 20 aur 30 ghatao") == {
        "command": "calculate",
        "expression": "(100)-(20)-(30)"}
    assert "= 60" in _run("10 aur 20 aur 30 jodo")
    assert p("10 aur 20 kahani jodo") is None
    dictated = clean_dictation("das aur bees aur tees jodo")["text"]
    assert p(dictated) == {"command": "calculate",
                           "expression": "(10)+(20)+(30)"}


def test_daypart_reminder_no_clock():
    # Same plain hours the English day-part twin already used.
    for text, day, hour in (
            ("kal subah yaad dilana dawai", "tomorrow", 9),
            ("kal dopahar yaad dilana dawai", "tomorrow", 15),
            ("kal shaam yaad dilana call", "tomorrow", 18),
            ("kal raat yaad dilana dawai", "tomorrow", 20),
            ("aaj shaam yaad dilana dawai", "today", 18)):
        got = p(text)
        assert got["command"] == "reminder", text
        assert got["due"] == {"kind": "day_at", "day": day,
                              "hour": hour, "minute": 0}, text
    assert p("parso subah yaad dilana dawai")["due"] == {
        "kind": "in_days_at", "days": 2, "hour": 9, "minute": 0}
    assert p("yaad dilao kal shaam call karna")["title"] == \
        "call karna"
    assert p("kal subah ko dawai yaad dilana")["title"] == "dawai"
    # "remind me kal subah dawai" no longer titles it "subah …".
    assert p("remind me kal subah dawai")["title"] == "dawai"
    # With a clock it still answers exactly as before.
    assert p("kal subah 9 baje yaad dilana dawai")["due"] == {
        "kind": "day_at", "day": "tomorrow", "hour": 9,
        "minute": 0}
    # No day stated: P51B101-B uses next occurrence of the
    # day part (next_at, as "subah 7 baje yaad dilana" did).
    assert p("subah yaad dilana gym")["due"] == {
        "kind": "next_at", "hour": 9, "minute": 0}
    assert p("kal subah kahani likho") is None
    dictated = clean_dictation("kal subah yaad dilana dawai")["text"]
    assert p(dictated)["due"]["hour"] == 9


def test_fresh_sweep_twins():
    assert p("15 ka table sunao") == {
        "command": "times_table", "value": 15}
    assert p("100 rupaye me 10 percent chhoot kitna dena") == {
        "command": "calculate",
        "expression": "(100)-((10/100)*(100))"}
    assert p("gst 18% on 1000 total") == {
        "command": "gst_calc", "rate": 18.0, "amount": 1000.0}
    assert p("1 ghanta 30 minute kitne second") == {
        "command": "calculate",
        "expression": "(1*3600)+(30*60)"}
    assert p("aaj se 10 din baad date kya hogi") == {
        "command": "relative_date", "days": 10}
    assert p("10 din pehle date kya thi") == {
        "command": "relative_date", "days": -10}
    assert p("kal ki date kya hai") == {
        "command": "date", "offset_days": 1}
    assert p("prime hai kya 17") == {
        "command": "prime_check", "value": 17}
    assert p("17 prime hai ya nahi") == {
        "command": "prime_check", "value": 17}
    assert p("100 tak prime number") == {
        "command": "prime_list", "value": 100}
    assert p("2^10 kitna") == {
        "command": "calculate", "expression": "(2)**(10)"}
    assert p("ek lakh me kitne zero") == {
        "command": "zeros_calc", "value": 100000}
    assert "5 zeros" in _run("ek lakh me kitne zero")
    assert p("speed 60 time 2 distance kitna")["kind"] == \
        "distance"
    assert p("distance 120 speed 60 time kitna")["kind"] == "time"
    assert p("distance 120 time 2 speed kitni")["kind"] == "speed"
    assert p("byaj 1000 dar 10 samay 2 saal") == {
        "command": "interest_calc", "kind": "simple",
        "principal": 1000.0, "rate": 10.0, "years": 2.0}
    assert p("600 me becha 500 me kharida munafa percent") == {
        "command": "profit_calc", "kind": "profit",
        "cost": 500.0, "selling": 600.0}
    assert p("table kahani likho") is None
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
        '500 aur 300 ka ratio kitna', '500:300 ratio simplify karo',
        '10 by 5 kamre ka area kitna',
        'rectangle length 10 breadth 5 area',
        'lambai 10 chaudai 5 area kitna',
        'circle radius 7 area kitna',
        'vritt ki trijya 7 kshetrafal kitna',
        'circle circumference radius 7', 'square side 5 area',
        'varg ki bhuja 5 kshetrafal',
        'triangle base 10 height 5 area',
        'ghan ka aayatan bhuja 3',
        'meri umar 20 hai 5 saal baad kitni hogi',
        'my age is 20 after 5 years how old',
        '500 ko shabdon me likho', 'shabdon me 1000',
        'do sau number me likho', '10 aur 20 aur 30 jodo',
        '10, 20, 30 jodo', '100 me se 20 aur 30 ghatao',
        'kal subah yaad dilana dawai',
        'aaj shaam yaad dilana dawai',
        'yaad dilao kal shaam call karna',
        'kal subah ko dawai yaad dilana',
        'remind me kal subah dawai', '15 ka table sunao',
        '100 rupaye me 10 percent chhoot kitna dena',
        'gst 18% on 1000 total',
        '1 ghanta 30 minute kitne second',
        'aaj se 10 din baad date kya hogi',
        'kal ki date kya hai', 'prime hai kya 17',
        '100 tak prime number', '2^10 kitna',
        'ek lakh me kitne zero',
        'speed 60 time 2 distance kitna',
        'distance 120 speed 60 time kitna',
        'byaj 1000 dar 10 samay 2 saal',
        '600 me becha 500 me kharida munafa percent',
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
