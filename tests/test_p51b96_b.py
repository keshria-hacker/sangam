"""P51B96-B: Hinglish everyday verb forms, split twins,
mujhe/baad/kal reminders, convert-into + saal/din, and the
dictated sau-compound corruption.

Probed before fix: "500 me 200 jodo", "500 me 18 percent
jodo", "500 ko 10 percent badha do", "500 me 10 percent ki
chhoot", "500 ka teen guna", "500 ko double karo", "500
chaar logo me baant do", "1200 bill split 3 ways", "mujhe
kal 5 baje yaad dilana call", "2 ghante baad yaad dilana
paani", "convert 5 feet into cm" and "ek saal me kitne din"
fell through while their twins answered; "remind me kal 5
baje call" saved a due-less reminder titled with the stated
day/clock; dictated "paanch sau ka dugna" was corrupted to
"Paanch 2x100" (200, not 1000).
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


def test_hinglish_money_verbs_and_multiples():
    for text, expr in (
            ("500 me 200 jodo", "(500)+(200)"),
            ("paanch sau me do sau jodo", "(500)+(200)"),
            ("500 me 200 kam karo", "(500)-(200)"),
            ("500 me 200 kam kitna", "(500)-(200)"),
            ("500 me 18 percent jodo", "(500)+((18/100)*(500))"),
            ("500 me 10 percent badhao", "(500)+((10/100)*(500))"),
            ("500 ko 10 percent badha do", "(500)+((10/100)*(500))"),
            ("500 me se 10 percent kam karo",
             "(500)-((10/100)*(500))"),
            ("500 me 10 percent ki chhoot",
             "(500)-((10/100)*(500))"),
            ("500 ka teen guna", "(500)*(3)"),
            ("500 ka chaar guna", "(500)*(4)"),
            ("500 ko double karo", "(500)*(2)"),
            ("500 ko triple karo", "(500)*(3)")):
        assert p(text) == {"command": "calculate",
                           "expression": expr}, text
    assert p("500 ka chauguna") == {"command": "calculate",
                                    "expression": "(500)*4"}
    assert p("500 ka dugna karo") == {"command": "calculate",
                                      "expression": "(500)*2"}
    run = asyncio.run(run_instant_command(
        None, user_id="probe", text="500 me 18 percent jodo"))
    assert "590" in run["message"], run
    # Look-alikes still route onward, never guessed.
    assert p("500 me kahani jodo") is None
    assert p("10000 ka 12 percent byaj") is None  # no period


def test_split_word_people_ways_bill():
    for text, amount, people in (
            ("500 ko 4 logo me baanto", 500.0, 4),
            ("500 chaar logo me baant do", 500.0, 4),
            ("baarah sau ko teen logo me baanto", 1200.0, 3),
            ("500 ko 4 logo me barabar baanto", 500.0, 4),
            ("1200 ko 3 logo me baanto har ek ko kitna",
             1200.0, 3),
            ("bill 1200 hai 3 log hain har ek ko kitna "
             "dena hoga", 1200.0, 3),
            ("1200 bill split 3 ways", 1200.0, 3),
            ("split 1200 3 ways", 1200.0, 3),
            ("divide 1200 3 ways", 1200.0, 3)):
        assert p(text) == {"command": "divided_among",
                           "amount": amount,
                           "people": people}, text
    assert p("kahani logo me baanto") is None
    assert p("500 into 4") == {"command": "calculate",
                               "expression": "(500)*(4)"}


def test_reminder_mujhe_baad_kal():
    for text in ("mujhe kal 5 baje yaad dilana call karna hai",
                 "kal 5 baje mujhe yaad dilana call",
                 "remind me kal 5 baje call",
                 "remind me tomorrow 5 baje call"):
        got = p(text)
        assert got["command"] == "reminder", text
        assert got["due"] == {"kind": "day_at", "day": "tomorrow",
                              "hour": 5, "minute": 0}, text
        assert "kal" not in got["title"], text
    assert p("remind me kal 5 pm call")["due"]["hour"] == 17
    assert p("remind me kal call karna")["due"]["day"] == "tomorrow"
    for text, minutes in (
            ("2 ghante baad yaad dilana paani peena hai", 120),
            ("yaad dilao 10 minute baad call", 10),
            ("mujhe do ghante baad yaad dilana dawai", 120),
            ("aadhe ghante baad yaad dilana dawai", 30),
            ("parso yaad dilana dawai", 2880)):
        got = p(text)
        assert got["due"] == {"kind": "in_minutes",
                              "minutes": minutes}, text
    assert p("kal yaad dilana dawai")["due"]["day"] == "tomorrow"
    # Dictated forms land the same.
    dictated = clean_dictation(
        "mujhe kal paanch baje yaad dilana call karna hai")["text"]
    assert p(dictated)["due"]["hour"] == 5
    dictated = clean_dictation(
        "do ghante baad yaad dilana paani peena hai")["text"]
    assert p(dictated)["due"] == {"kind": "in_minutes",
                                  "minutes": 120}


def test_convert_into_and_saal_din():
    assert p("convert 5 feet into cm") == {
        "command": "convert", "explicit": True,
        "text": "5 feet to cm"}
    assert p("convert 5 kg into grams")["text"] == "5 kg to grams"
    assert p("ek saal me kitne din hote hain") == {
        "command": "convert", "explicit": True,
        "text": "1 year to day"}
    assert p("ek hafte me kitne din")["text"] == "1 week to day"
    # A month's day count varies: still unguessed.
    assert p("ek mahine me kitne din") is None
    for text, want in (("convert 1 year to days", "365"),
                       ("ek saal me kitne din", "365"),
                       ("convert 5 feet into cm", "152.4")):
        run = asyncio.run(run_instant_command(
            None, user_id="probe", text=text))
        assert want in run["message"], run


def test_dictated_sau_compound_not_corrupted():
    for spoken, text in (
            ("paanch sau ka dugna", "500 ka dugna"),
            ("paanch sau ka aadha", "500 ka aadha"),
            ("paanch sau ka varg", "500 ka varg"),
            ("paanch sau ka square root", "500 ka square root"),
            ("log paanch sau", "Log 500"),
            ("paanch sau rupaye", "Paanch sau rupaye"),
            ("sau ka dugna", "2×100"),
            ("paanch ka dugna", "2×5")):
        assert clean_dictation(spoken)["text"] == text, spoken
    dictated = clean_dictation("paanch sau ka dugna kitna hoga")
    assert p(dictated["text"]) == {"command": "calculate",
                                   "expression": "(500)*2"}


def test_js_mirrors():
    script = """
const fs = require('fs');
const src = fs.readFileSync(
  'mainfiles/frontend/js/features/voice/controller.js', 'utf8');
const start = src.indexOf('function cleanBrowserDictation');
const end = src.indexOf('\\nfunction startBrowserDictation');
eval(src.slice(start, end));
const cases = ['paanch sau ka dugna', 'paanch sau ka aadha',
  'log paanch sau', 'paanch sau rupaye', 'sau ka dugna'];
console.log(JSON.stringify(cases.map(
  (c) => cleanBrowserDictation(c))));
"""
    out = subprocess.run(["node", "-e", script], cwd=_ROOT,
                         capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == [
        "500 ka dugna", "500 ka aadha", "Log 500",
        "Paanch sau rupaye", "2×100"]
    stubs = """
globalThis.localStorage = { getItem: () => null, setItem: () => {},
  removeItem: () => {} };
globalThis.window = { addEventListener() {}, location: { hostname: 'localhost', port: '8001' } };
globalThis.document = { dispatchEvent: () => {}, addEventListener: () => {},
  createElement: () => ({ set innerHTML(v) { this.value = v; }, value: '' }),
  getElementById: () => null, querySelector: () => null };
"""
    script = stubs + """
const m = await import('./mainfiles/frontend/js/features/chat/instant_commands.js');
console.log(JSON.stringify([
  '500 me 200 jodo', '500 me 18 percent jodo',
  '500 ko 10 percent badha do', '500 ka teen guna',
  '500 chaar logo me baant do', '1200 bill split 3 ways',
  'mujhe kal 5 baje yaad dilana call',
  '2 ghante baad yaad dilana paani', 'kal yaad dilana dawai',
  'ek saal me kitne din', 'explain gravity']
  .map((t) => m.isInstantCandidate(t))));
"""
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script], cwd=_ROOT,
        capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == \
        [True] * 10 + [False]
