"""P51B99-B: log/ln remainder + fresh customer-phrase twins.

Probed before fix: "log 100" / "ln 10" (P51B98-B remainder;
exact calculator has no log, runner math path does roots),
"cube root 27" / "ghanmool 27" / dictated "∛27" / "√144" /
"12²", "500 me kharida 600 me becha munafa kitna",
"1000 diye 650 ka saaman baki kitna", "12 ande 72 rupaye ek
anda kitna", Hinglish speed, "47 sam hai ya visham" /
"47 sam hai", "14 roman me", "12 ke factors",
"10 20 30 ka median/yog kitna", "ghadi me kitne baje hain",
"aaj din kya hai", "parso ki tareekh kya hai" fell through
while their twins answered. "kal subah yaad dilana dawai"
(no clock) still routes onward — no hour is invented.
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


def test_log_ln_antilog_safe_evaluator():
    for text, value, base in (
            ("log 100", "100", "10"),
            ("log of 100", "100", "10"),
            ("what is log 100", "100", "10"),
            ("log 100 kitna", "100", "10"),
            ("100 ka log", "100", "10"),
            ("log10 100", "100", "10"),
            ("logarithm of 100", "100", "10"),
            ("log sau", "100", "10"),
            ("ln 10", "10", "e"),
            ("natural log of 10", "10", "e"),
            ("ln of e", "e", "e"),
            ("log base 2 of 8", "8", "2")):
        assert p(text) == {"command": "logarithm",
                           "value": value, "base": base}, text
    assert p("antilog 2") == {"command": "antilog", "value": "2"}
    # Base is stated, never silently assumed in the answer.
    assert _run("log 100") == "Log base 10 of 100 is 2."
    assert "Natural log (ln) of 10 is 2.3026" in _run("ln 10")
    assert _run("log base 2 of 8") == "Log base 2 of 8 is 3."
    assert "is 100" in _run("antilog 2")
    # Domain refusals are plain, like negative square root.
    assert "no real logarithm" in _run("log 0")
    assert "no real logarithm" in _run("log -5")
    assert "base must be positive" in _run("log base 1 of 8")
    # Look-alikes still route onward, never guessed.
    assert p("log file kholo") is None
    assert p("log in karo") is None
    assert p("log kahani") is None
    # Dictated form lands the same.
    dictated = clean_dictation("log sau")["text"]
    assert p(dictated) == {"command": "logarithm",
                           "value": "100", "base": "10"}


def test_cube_root_and_symbol_twins():
    for text in ("cube root 27", "cube root of 27",
                 "ghanmool 27", "27 ka ghanmool",
                 "27 ka cube root", "∛27", "∛27 kitna"):
        assert p(text) == {"command": "cube_root",
                           "value": "27"}, text
    assert p("√144") == {"command": "square_root", "value": "144"}
    assert p("√144 kitna") == {"command": "square_root",
                               "value": "144"}
    assert p("varg 12") == {"command": "calculate",
                            "expression": "(12)*(12)"}
    assert p("ghan 3") == {"command": "calculate",
                           "expression": "(3)*(3)*(3)"}
    assert p("12²") == {"command": "calculate",
                        "expression": "(12)*(12)"}
    assert p("3³") == {"command": "calculate",
                       "expression": "(3)*(3)*(3)"}
    assert "cube root of 27 is 3" in _run("ghanmool 27")
    # Dictated ghanmool lands as the symbol; chat must read it.
    dictated = clean_dictation("ghanmool sattais")["text"]
    assert p(dictated) == {"command": "cube_root", "value": "27"}


def test_profit_change_unit_price_speed():
    assert p("500 me kharida 600 me becha munafa kitna") == {
        "command": "profit_calc", "kind": "profit",
        "cost": 500.0, "selling": 600.0}
    assert p("500 me kharida 400 me becha ghata kitna") == {
        "command": "profit_calc", "kind": "loss",
        "cost": 500.0, "selling": 400.0}
    assert p("paanch sau me kharida chhah sau me becha "
             "munafa percent kitna")["cost"] == 500.0
    assert p("cost price 500 selling price 600 profit") == {
        "command": "profit_calc", "kind": "profit",
        "cost": 500.0, "selling": 600.0}
    assert p("selling price 600 cost price 500 profit") == {
        "command": "profit_calc", "kind": "profit",
        "cost": 500.0, "selling": 600.0}
    assert "Profit is 100" in _run(
        "500 me kharida 600 me becha munafa kitna")
    for text, expr in (
            ("1000 diye 650 ka saaman baki kitna",
             "(1000)-(650)"),
            ("500 ka note diya 320 kharcha baki kitna",
             "(500)-(320)"),
            ("650 ka saaman 1000 diye baki kitna",
             "(1000)-(650)"),
            ("12 ande 72 rupaye ek anda kitna", "(72)/(12)"),
            ("5 pen 100 rupaye ek pen kitna", "(100)/(5)"),
            ("2 kilo aalu 80 rupaye 1 kilo kitna", "(80)/(2)"),
            ("80 rupees for 2 kg per kg", "(80)/(2)")):
        assert p(text) == {"command": "calculate",
                           "expression": expr}, text
    assert p("60 km per hour se 2 ghante me kitna distance") == {
        "command": "sdt_calc", "kind": "distance",
        "a": 60.0, "b": 2.0}
    assert p("120 km 2 ghante me speed kitni") == {
        "command": "sdt_calc", "kind": "speed",
        "a": 120.0, "b": 2.0}
    assert p("munafa kahani likho") is None
    assert p("500 me kahani kharida") is None


def test_parity_roman_factors_median_yog():
    assert p("47 sam hai ya visham") == {
        "command": "even_odd", "value": 47}
    assert p("47 even hai ya odd") == {
        "command": "even_odd", "value": 47}
    assert p("47 sam hai") == {"command": "parity_check",
                               "kind": "even", "value": 47}
    assert p("48 even hai") == {"command": "parity_check",
                                "kind": "even", "value": 48}
    assert p("14 roman me kya hoga") == {"command": "roman",
                                         "value": 14}
    assert p("roman me 14") == {"command": "roman", "value": 14}
    assert p("12 ke factors kya hain") == {"command": "factors",
                                           "value": 12}
    assert p("factors 12") == {"command": "factors", "value": 12}
    assert p("10 20 30 ka median kitna") == {
        "command": "stats_list", "kind": "median",
        "values": [10.0, 20.0, 30.0]}
    assert p("median 10 20 30") == {
        "command": "stats_list", "kind": "median",
        "values": [10.0, 20.0, 30.0]}
    assert p("10 20 30 ka yog kitna") == {
        "command": "calculate",
        "expression": "(10)+(20)+(30)"}
    assert p("yog 10 20 30") == {
        "command": "calculate",
        "expression": "(10)+(20)+(30)"}
    assert p("roman kahani likho") is None


def test_date_time_twins_and_kal_subah_no_clock():
    assert p("ghadi me kitne baje hain") == {"command": "time"}
    assert p("aaj din kya hai") == {"command": "date"}
    assert p("kal din kya hoga") == {"command": "date",
                                     "offset_days": 1}
    assert p("parso ki tareekh kya hai") == {
        "command": "date", "offset_days": 2}
    assert p("parso ki taarikh kya hai") == {
        "command": "date", "offset_days": 2}
    # Day-part with no clock: P51B100-B superseded the b99
    # route-onward pin — English day-part hours (9/15/18/20)
    # already existed, Hinglish now maps to the same grammar.
    for text, hour in (("kal subah yaad dilana dawai", 9),
                       ("kal shaam yaad dilana call", 18),
                       ("kal dopahar yaad dilana dawai", 15),
                       ("kal raat yaad dilana dawai", 20),
                       ("aaj shaam yaad dilana dawai", 18),
                       ("parso subah yaad dilana dawai", 9)):
        assert p(text)["due"]["hour"] == hour, text
    # With a clock it answers, as before.
    got = p("kal subah 9 baje yaad dilana dawai")
    assert got["due"] == {"kind": "day_at", "day": "tomorrow",
                          "hour": 9, "minute": 0}
    assert p("kal subah kahani likho") is None
    assert p("ghadi me kahani hai") is None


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
        'log 100', 'ln 10', 'log base 2 of 8', 'antilog 2',
        '100 ka log', 'cube root 27', 'ghanmool 27',
        '27 ka ghanmool', '∛27', '√144', '12²', 'varg 12',
        '500 me kharida 600 me becha munafa kitna',
        'cost price 500 selling price 600 profit',
        '1000 diye 650 ka saaman baki kitna',
        '500 ka note diya 320 kharcha baki kitna',
        '12 ande 72 rupaye ek anda kitna',
        '2 kilo aalu 80 rupaye 1 kilo kitna',
        '80 rupees for 2 kg per kg',
        '60 km per hour se 2 ghante me kitna distance',
        '120 km 2 ghante me speed kitni',
        '47 sam hai ya visham', '47 sam hai',
        '14 roman me kya hoga', '12 ke factors kya hain',
        '10 20 30 ka median kitna', '10 20 30 ka yog kitna',
        'ghadi me kitne baje hain', 'aaj din kya hai',
        'kal din kya hoga', 'parso ki tareekh kya hai',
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
