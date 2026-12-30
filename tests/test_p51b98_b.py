"""P51B98-B: bare-kam / price-discount remainders + fresh
customer-phrase twins (jodkar/plus-minus kitna, ko-se-guna,
bill tip, doston/friends split, space-list average, taarikh
spelling, ghante-me reminder, vargmool prefix).

Probed before fix: "500 rupaye me 200 rupaye kam" and
"price 500 discount 10%" (the P51B96-B remainders) plus
"500 me 50 jodkar kitna", "500 plus 200 kitna hoga",
"500 ko 3 se guna karo", "mera bill 850 hai 15 percent tip
kitna", "900 teen doston me baanto", "10 20 30 ka average
kitna", "aaj ki taarikh kya hai", "2 ghante me yaad dilana
call" and "vargmool 900" fell through while their twins
answered; "price 500 se 600 ho gaya kitne percent badha"
matched the percent-change grammar with a non-numeric base
and refused whole.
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


def test_bare_kam_and_price_discount_remainders():
    for text, expr in (
            ("500 rupaye me 200 rupaye kam", "(500)-(200)"),
            ("500 me 200 kam", "(500)-(200)"),
            ("500 rupaye me 200 kam", "(500)-(200)"),
            ("500 me se 200 kam", "(500)-(200)"),
            ("paanch sau me do sau kam", "(500)-(200)"),
            ("price 500 discount 10%",
             "(500)-((10/100)*(500))"),
            ("price 500 discount 10 percent",
             "(500)-((10/100)*(500))"),
            ("500 price discount 10%",
             "(500)-((10/100)*(500))"),
            ("500 wali cheez 10 percent chhoot ke baad kitne ki",
             "(500)-((10/100)*(500))")):
        assert p(text) == {"command": "calculate",
                           "expression": expr}, text
    run = asyncio.run(run_instant_command(
        None, user_id="probe",
        text="500 rupaye me 200 rupaye kam"))
    assert "300" in run["message"], run
    run = asyncio.run(run_instant_command(
        None, user_id="probe", text="price 500 discount 10%"))
    assert "450" in run["message"], run
    # Look-alikes still route onward, never guessed.
    assert p("500 me kahani kam hai") is None
    assert p("price of 500 discount code") is None


def test_fresh_money_twins():
    for text, expr in (
            ("500 me 50 jodkar kitna", "(500)+(50)"),
            ("500 me 50 jodne par kitna hoga", "(500)+(50)"),
            ("500 me se 50 ghatakar kitna", "(500)-(50)"),
            ("500 me se 50 ghataane par kitna bachega",
             "(500)-(50)"),
            ("500 plus 200 kitna hoga", "(500)+(200)"),
            ("500 minus 200 kitna", "(500)-(200)"),
            ("500 ko 3 se guna karo", "(500)*(3)"),
            ("500 ko teen se guna karo", "(500)*(3)"),
            ("price 500 se 600 ho gaya kitne percent badha",
             "((600)-(500))/(500)*100"),
            ("500 se 600 kitne percent badha",
             "((600)-(500))/(500)*100")):
        assert p(text) == {"command": "calculate",
                           "expression": expr}, text
    assert p("500 plus kahani") is None


def test_bill_tip_forms():
    for text, expr in (
            ("mera bill 850 hai 15 percent tip kitna",
             "(15/100)*(850)"),
            ("850 bill par 15% tip kitna hoga",
             "(15/100)*(850)"),
            ("850 ka 15 percent tip", "(15/100)*(850)"),
            ("15 percent tip on 850 bill", "(15/100)*(850)"),
            ("850 par 15 percent tip jodkar kitna",
             "(850)+((15/100)*(850))"),
            ("850 bill 15 percent tip ke saath kitna",
             "(850)+((15/100)*(850))")):
        assert p(text) == {"command": "calculate",
                           "expression": expr}, text
    run = asyncio.run(run_instant_command(
        None, user_id="probe",
        text="850 par 15 percent tip jodkar kitna"))
    assert "977.5" in run["message"], run


def test_split_doston_friends_bare():
    for text, amount, people in (
            ("900 teen doston me baanto", 900.0, 3),
            ("900 ko teen doston me baanto", 900.0, 3),
            ("500 ko 4 me baanto", 500.0, 4),
            ("500 ko 4 se baanto", 500.0, 4),
            ("500 chaar me baanto", 500.0, 4),
            ("split the bill 900 among 3 friends", 900.0, 3),
            ("bill 900 hai hum 3 dost hain kitna kitna",
             900.0, 3)):
        assert p(text) == {"command": "divided_among",
                           "amount": amount,
                           "people": people}, text
    assert p("900 doston me kahani baanto") is None
    assert p("bill 900 hai dost achhe hain") is None


def test_average_space_list_kitna():
    for text in ("10 20 30 ka average kitna",
                 "average 10 20 30",
                 "10 20 aur 30 ka average kitna"):
        assert p(text) == {
            "command": "calculate",
            "expression": "((10)+(20)+(30))/3"}, text


def test_taarikh_spelling_and_time_tail():
    assert p("aaj ki taarikh kya hai") == {"command": "date"}
    assert p("aaj taarikh kya hai") == {"command": "date"}
    assert p("kal kaun si taarikh hogi") == {
        "command": "date", "offset_days": 1}
    assert p("kal ki taarikh kya hogi") == {
        "command": "date", "offset_days": 1}
    assert p("kitne baje hain abhi") == {"command": "time"}
    assert p("aaj ki taarikh par kahani likho") is None
    assert p("kitne baje train hai") is None


def test_ghante_me_reminder_and_vargmool():
    for text, minutes in (
            ("2 ghante me yaad dilana call", 120),
            ("do ghante me yaad dilana call", 120),
            ("10 minute me yaad dilana call", 10),
            ("yaad dilana 2 ghante me call", 120)):
        got = p(text)
        assert got["command"] == "reminder", text
        assert got["due"] == {"kind": "in_minutes",
                              "minutes": minutes}, text
    assert p("2 ghante me kahani yaad dilana") is None
    # Dictated form lands the same.
    dictated = clean_dictation(
        "do ghante me yaad dilana paani peena hai")["text"]
    assert p(dictated)["due"] == {"kind": "in_minutes",
                                  "minutes": 120}
    assert p("vargmool 900") == {"command": "square_root",
                                 "value": "900"}
    assert p("900 ka vargmool") == {"command": "square_root",
                                    "value": "900"}
    dictated = clean_dictation("vargmool nau sau")["text"]
    assert p(dictated) == {"command": "square_root",
                           "value": "900"}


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
        '500 rupaye me 200 rupaye kam', 'price 500 discount 10%',
        '500 price discount 10%', '500 me 50 jodkar kitna',
        '500 plus 200 kitna hoga', '500 ko 3 se guna karo',
        'mera bill 850 hai 15 percent tip kitna',
        '850 par 15 percent tip jodkar kitna',
        '900 teen doston me baanto', '500 ko 4 me baanto',
        'split the bill 900 among 3 friends',
        '10 20 30 ka average kitna', 'average 10 20 30',
        'aaj ki taarikh kya hai', 'kal kaun si taarikh hogi',
        'kitne baje hain abhi', '2 ghante me yaad dilana call',
        'vargmool 900', 'explain gravity']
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
